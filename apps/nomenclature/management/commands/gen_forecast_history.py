"""
python manage.py gen_forecast_history
Генерирует 36 месяцев чистой истории без выбросов.
"""
import random
import math
from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand
from dateutil.relativedelta import relativedelta


class Command(BaseCommand):
    help = 'Генерация реалистичной истории закупок для прогнозирования'

    def add_arguments(self, parser):
        parser.add_argument('--clean', action='store_true',
                            help='Удалить старые планы перед генерацией')

    def handle(self, *args, **options):
        from apps.planning.models import PurchasePlan, PurchasePlanItem
        from apps.nomenclature.models import Nomenclature
        from apps.suppliers.models import SupplierNomenclature
        from apps.users.models import User

        random.seed(99)

        if options['clean']:
            # Удаляем только исторические планы (до 2026-04-01)
            old = PurchasePlan.objects.filter(period_start__lt=date(2026, 4, 1))
            count = old.count()
            old.delete()
            self.stdout.write(f'Удалено старых планов: {count}')

        def demand(base, month, m_idx, pos_trend, noise=0.07):
            """
            Реалистичный спрос с двумя сезонными пиками:
            - весенний пик (март-апрель): плановые ремонты
            - осенний пик (сентябрь-октябрь): подготовка к зиме
            """
            spring = math.exp(-0.5 * ((month - 4) / 1.5) ** 2)  # пик апрель
            autumn = math.exp(-0.5 * ((month - 9) / 1.5) ** 2)  # пик сентябрь
            season = 1.0 + 0.35 * spring + 0.25 * autumn
            trend = 1.0 + m_idx * pos_trend
            n = 1.0 + random.gauss(0, noise)
            return max(1.0, base * season * trend * n)

        POSITIONS = [
            # код,   база/мес, тренд/мес, описание
            ('МТР-001', 75,  0.003,  'Подшипник шариковый'),
            ('МТР-002', 45,  0.002,  'Подшипник роликовый'),
            ('МТР-004', 550, 0.005,  'Сталь листовая'),
            ('МТР-008', 42,  -0.001, 'Масло индустриальное'),
            ('МТР-012', 360, 0.002,  'Болты М12'),
            ('МТР-016', 1.2, 0.008,  'Электродвигатель'),
        ]

        try:
            purchaser = User.objects.get(username='purchaser')
        except User.DoesNotExist:
            purchaser = User.objects.filter(is_active=True).first()

        start_date = date(2023, 3, 1)  # 3 года истории
        months = 36
        created_plans = 0
        created_items = 0

        self.stdout.write(f'Генерируем {months} месяцев истории с {start_date}...')

        for m in range(months):
            period_start = start_date + relativedelta(months=m)
            period_end = period_start + relativedelta(months=1) - relativedelta(days=1)

            plan, p_created = PurchasePlan.objects.get_or_create(
                period_start=period_start,
                period_end=period_end,
                defaults=dict(status='approved', created_by=purchaser)
            )
            if p_created:
                created_plans += 1

            for code, base, trend, _ in POSITIONS:
                try:
                    nom = Nomenclature.objects.get(code=code)
                except Nomenclature.DoesNotExist:
                    continue

                D = demand(base, period_start.month, m, trend)
                S = D * random.uniform(0.20, 0.30)
                O = D * random.uniform(0.08, 0.15) if random.random() < 0.25 else 0
                N = max(0, D - S - O)
                SS = D * 0.10
                ROP = (D / 30) * 14 + SS
                qty = max(0, N + SS)

                best = SupplierNomenclature.objects.filter(
                    nomenclature=nom, supplier__status='active'
                ).select_related('supplier__score').order_by(
                    '-supplier__score__f_score'
                ).first()

                _, i_created = PurchasePlanItem.objects.get_or_create(
                    plan=plan, nomenclature=nom,
                    defaults=dict(
                        D_i=Decimal(str(round(D, 2))),
                        S_i=Decimal(str(round(S, 2))),
                        O_i=Decimal(str(round(O, 2))),
                        N_i=Decimal(str(round(N, 2))),
                        SS_i=Decimal(str(round(SS, 2))),
                        ROP_i=Decimal(str(round(ROP, 2))),
                        qty_to_order=Decimal(str(round(qty, 2))),
                        order_date=period_start,
                        recommended_supplier=best.supplier if best else None,
                    )
                )
                if i_created:
                    created_items += 1

            if (m + 1) % 6 == 0:
                self.stdout.write(f'  {m+1}/{months} месяцев...')

        self.stdout.write(self.style.SUCCESS(
            f'\n✓ Готово! Планов: {created_plans}, позиций: {created_items}'
        ))
        self.stdout.write('Постройте прогноз для МТР-001, МТР-004, МТР-008')
