"""
Сводный MRP-расчёт на текущий период по всей номенклатуре.

Watchlist на странице прогнозирования показывает по каждой позиции её самую
свежую рекомендацию MRP. Если последний план по позиции старый, в колонке
«Заказать до» появляется прошедшая дата. Команда создаёт один актуальный план
на текущий месяц, покрывающий всю номенклатуру с историей, — после него все
рекомендации становятся текущими.

Входные данные берутся из системы: валовая потребность D_i — средняя по
последним месяцам истории, складской запас S_i — из остатков StockBalance.

Запуск:  python manage.py current_mrp
"""
import statistics
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db.models import F, Sum
from django.utils import timezone

from apps.nomenclature.models import Nomenclature
from apps.planning.models import PurchasePlan, PurchasePlanItem
from apps.planning.tasks import run_mrp
from apps.integration.models import StockBalance


class Command(BaseCommand):
    help = 'Создать актуальный сводный MRP-план на текущий месяц по всей номенклатуре.'

    def handle(self, *args, **opts):
        today = timezone.localdate()
        # Целимся на СЛЕДУЮЩИЙ месяц как период потребности: тогда даты «заказать
        # до» (need_date − срок поставки) попадают в район «сегодня и позже»,
        # а не в прошлое (как было бы при потребности на текущий, уже идущий месяц).
        this_month = today.replace(day=1)
        period_start = (this_month.replace(year=this_month.year + 1, month=1)
                        if this_month.month == 12
                        else this_month.replace(month=this_month.month + 1))
        # Период — квартал (3 месяца), а НЕ один месяц: так план-расчёт не путается
        # с месячной историей потребления (history-фильтр берёт только 25–35 дней)
        # и не задваивает точки прогноза. На watchlist это не влияет — он берёт
        # рекомендации из всех планов независимо от длины периода.
        m = period_start
        for _ in range(3):
            m = (m.replace(year=m.year + 1, month=1) if m.month == 12
                 else m.replace(month=m.month + 1))
        period_end = m - timedelta(days=1)

        # Средняя потребность по истории (месячные планы), по позиции.
        rows = (PurchasePlanItem.objects
                .filter(D_i__gt=0,
                        plan__period_end__gte=F('plan__period_start') + timedelta(days=25),
                        plan__period_end__lte=F('plan__period_start') + timedelta(days=35))
                .values_list('nomenclature_id', 'D_i'))
        demand = defaultdict(list)
        for nid, d in rows:
            demand[nid].append(float(d))

        # Текущие остатки по позиции.
        stock = dict(StockBalance.objects
                     .values('nomenclature_id')
                     .annotate(q=Sum('quantity'))
                     .values_list('nomenclature_id', 'q'))

        program = {}
        for n in Nomenclature.objects.filter(is_active=True):
            hist = demand.get(n.id)
            if not hist:
                continue  # нет истории — в сводный план не включаем
            d_i = round(statistics.mean(hist[-6:]), 2)
            s_i = float(stock.get(n.id, 0) or 0)
            program[str(n.id)] = {'D_i': d_i, 'S_i': s_i, 'O_i': 0}

        if not program:
            self.stdout.write(self.style.WARNING('Нет позиций с историей — план не создан.'))
            return

        plan = PurchasePlan.objects.create(period_start=period_start, period_end=period_end)
        res = run_mrp.apply(args=(plan.id, program)).get()

        plan.refresh_from_db()
        to_order = plan.items.filter(qty_to_order__gt=0).count()
        self.stdout.write(self.style.SUCCESS(
            f'Создан актуальный план №{plan.pk} на {period_start:%Y-%m} '
            f'({res["items_calculated"]} позиций, к заказу {to_order}). '
            f'Watchlist теперь показывает свежие рекомендации.'))
