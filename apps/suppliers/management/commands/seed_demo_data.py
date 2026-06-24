"""
Наполнение БД демонстрационными данными (для защиты ВКР).

Идемпотентно и безопасно: только ДОБАВЛЯЕТ недостающее (get_or_create),
ничего не удаляет. Можно запускать повторно.

Создаёт:
  * прайс-листы поставщиков (SupplierNomenclature) — 2-4 поставщика на позицию
    с реалистичными ценами и сроками поставки;
  * остатки по складам (StockBalance) — для каждой позиции;
  * историю заявок с указанием поставщика — чтобы работал критерий скоринга v5
    (история сотрудничества) и счётчик «прошлых заказов»;
  * пересчёт скоринга всех поставщиков.

Запуск:  python manage.py seed_demo_data
"""
import random
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.nomenclature.models import Nomenclature
from apps.suppliers.models import Supplier, SupplierNomenclature
from apps.suppliers.scoring import update_supplier_score
from apps.integration.models import StockBalance


# Базовая цена за единицу по группе (руб.) — нижняя граница, дальше разброс.
_BASE_PRICE = {
    'raw': 350,
    'component': 120,
    'consumable': 60,
    'equipment': 15000,
    'other': 200,
}

_WAREHOUSES = [('SK-01', 'Склад основной'), ('SK-02', 'Склад №2')]


class Command(BaseCommand):
    help = 'Наполнить БД демонстрационными данными (прайсы, остатки, история заявок).'

    def add_arguments(self, parser):
        parser.add_argument('--seed', type=int, default=42,
                            help='Seed генератора для воспроизводимости.')

    @transaction.atomic
    def handle(self, *args, **opts):
        rnd = random.Random(opts['seed'])

        noms = list(Nomenclature.objects.filter(is_active=True))
        suppliers = list(Supplier.objects.filter(status=Supplier.STATUS_ACTIVE))
        if not noms or not suppliers:
            self.stdout.write(self.style.WARNING('Нет активной номенклатуры или поставщиков — нечего наполнять.'))
            return

        fin_filled = self._fill_supplier_financials(rnd)
        prices_created = self._seed_prices(rnd, noms, suppliers)
        stock_created = self._seed_stock(rnd, noms)
        orders_created = self._seed_order_history(rnd, noms, suppliers)

        # Пересчёт скоринга — теперь есть финансы (v1-v3), цены (v4), история (v5).
        for s in Supplier.objects.prefetch_related('nomenclatures').all():
            update_supplier_score(s)

        self.stdout.write(self.style.SUCCESS(
            f'Готово: финансы заполнены у {fin_filled} поставщиков, прайсов {prices_created}, '
            f'остатков {stock_created}, позиций в истории {orders_created}. Скоринг пересчитан.'
        ))

    def _fill_supplier_financials(self, rnd):
        """Заполнить реалистичные финансы поставщикам, у которых они пустые.

        У части контрагентов (заведённых в 1С или с пробелами в checko.ru) нет
        выручки/численности/возраста — без них скоринг Q_j вырождается в ноль.
        Заполняем правдоподобными значениями (детерминированно по seed), не трогая
        тех, у кого данные уже есть. Все суммы — в тыс. руб., как в модели.
        """
        filled = 0
        for s in Supplier.objects.all():
            changed = False
            if not s.employee_count:
                s.employee_count = rnd.choice([8, 15, 25, 40, 60, 90, 120, 180, 250, 400])
                changed = True
            if not s.annual_revenue or float(s.annual_revenue) == 0:
                # тыс. руб.: от 12 млн до 850 млн
                s.annual_revenue = rnd.randint(12000, 850000)
                changed = True
            if not s.company_age_years or float(s.company_age_years) == 0:
                s.company_age_years = round(rnd.uniform(2.0, 22.0), 1)
                changed = True
            if changed:
                s.save(update_fields=['employee_count', 'annual_revenue', 'company_age_years'])
                filled += 1
        return filled

    def _seed_prices(self, rnd, noms, suppliers):
        created = 0
        for nom in noms:
            base = _BASE_PRICE.get(nom.group, 200)
            n_suppliers = rnd.randint(2, min(4, len(suppliers)))
            chosen = rnd.sample(suppliers, n_suppliers)
            for sup in chosen:
                # Разброс цены ±35% вокруг базовой по группе.
                price = Decimal(str(round(base * rnd.uniform(0.65, 1.35), 2)))
                _, is_new = SupplierNomenclature.objects.get_or_create(
                    supplier=sup, nomenclature=nom,
                    defaults={
                        'price': price,
                        'min_batch': rnd.choice([1, 5, 10, 50, 100]),
                        'lead_time_days': rnd.choice([7, 10, 14, 21, 30, 45]),
                        'max_qty': rnd.choice([None, 1000, 5000, 10000]),
                    },
                )
                created += int(is_new)
        return created

    def _seed_stock(self, rnd, noms):
        created = 0
        for nom in noms:
            wh_code, wh_name = rnd.choice(_WAREHOUSES)
            min_stock = float(nom.min_stock or 0)
            # Остаток от 0 до ~2x минимального запаса — часть позиций ниже нормы.
            qty = Decimal(str(round(rnd.uniform(0, max(min_stock * 2, 50)), 2)))
            _, is_new = StockBalance.objects.get_or_create(
                nomenclature=nom, warehouse_code=wh_code,
                defaults={
                    'warehouse_name': wh_name,
                    'quantity': qty,
                    'reserved': Decimal(str(round(float(qty) * rnd.uniform(0, 0.2), 2))),
                    'in_transit': Decimal('0'),
                },
            )
            created += int(is_new)
        return created

    def _seed_order_history(self, rnd, noms, suppliers):
        """Создаёт несколько утверждённых заявок с поставщиками — для истории v5.

        Только если таких заявок ещё нет (чтобы повторный запуск не плодил).
        """
        from apps.requests.models import PurchaseRequest, PurchaseRequestItem

        # Идемпотентность: демо-заявки — утверждённые, без инициатора-пользователя
        # и без GUID 1С (заявки из 1С имеют external_1c_ref). Если такие уже есть —
        # не плодим повторно.
        already = (PurchaseRequest.objects
                   .filter(status=PurchaseRequest.STATUS_APPROVED,
                           initiator__isnull=True, external_1c_ref='')
                   .exists())
        if already:
            return 0

        created = 0
        # 12 заявок, у части поставщиков — больше заказов (разная история).
        for _ in range(12):
            req = PurchaseRequest.objects.create(
                status=PurchaseRequest.STATUS_APPROVED,
                initiator=None,
            )
            for nom in rnd.sample(noms, rnd.randint(1, 4)):
                sn = SupplierNomenclature.objects.filter(nomenclature=nom).order_by('?').first()
                sup = sn.supplier if sn else rnd.choice(suppliers)
                price = sn.price if sn else Decimal('100')
                PurchaseRequestItem.objects.create(
                    request=req, nomenclature=nom,
                    qty=Decimal(str(rnd.randint(5, 200))),
                    price=price, supplier=sup,
                    lead_time_days=sn.lead_time_days if sn else 14,
                )
                created += 1
        return created
