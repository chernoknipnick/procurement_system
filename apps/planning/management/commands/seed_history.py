"""
Генерация месячной истории потребления для ВСЕЙ номенклатуры (демо-данные).

В исходных демо-данных полноценную месячную историю имели лишь несколько
позиций — из-за этого прогнозировалось мало что, а ABC/XYZ и watchlist были
бедными. Команда создаёт правдоподобную месячную историю спроса за последние
N месяцев (по умолчанию 36) для каждой активной позиции: базовый уровень зависит
от позиции, добавляется годовая сезонность и случайный шум.

Идемпотентно: для месяца+позиции, где запись уже есть, ничего не меняется.

Запуск:  python manage.py seed_history        (36 мес. по умолчанию)
         python manage.py seed_history --months 24
"""
import math
import random
from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.nomenclature.models import Nomenclature
from apps.planning.models import PurchasePlan, PurchasePlanItem


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _prev_month(d: date) -> date:
    return date(d.year - 1, 12, 1) if d.month == 1 else date(d.year, d.month - 1, 1)


def _next_month(d: date) -> date:
    return date(d.year + 1, 1, 1) if d.month == 12 else date(d.year, d.month + 1, 1)


def _month_end(d: date) -> date:
    return _next_month(d) - timedelta(days=1)


class Command(BaseCommand):
    help = 'Сгенерировать месячную историю потребления для всей номенклатуры.'

    def add_arguments(self, parser):
        parser.add_argument('--months', type=int, default=36)
        parser.add_argument('--seed', type=int, default=2024)

    @transaction.atomic
    def handle(self, *args, **opts):
        rnd = random.Random(opts['seed'])
        n_months = opts['months']

        current = _month_start(timezone.localdate())
        # Список месяцев: последние n_months, заканчивая текущим.
        months = []
        m = current
        for _ in range(n_months):
            months.append(m)
            m = _prev_month(m)
        months.reverse()

        noms = list(Nomenclature.objects.filter(is_active=True))
        if not noms:
            self.stdout.write(self.style.WARNING('Нет активной номенклатуры.'))
            return

        # Базовый уровень и сезонная амплитуда — детерминированы по позиции.
        profile = {}
        for n in noms:
            r = random.Random(opts['seed'] + n.id)
            base = r.choice([60, 90, 120, 180, 250, 350, 500, 700])
            profile[n.id] = {
                'base': base,
                'amp': r.uniform(0.08, 0.30),     # сезонная амплитуда
                'phase': r.uniform(0, 2 * math.pi),
                'noise': r.uniform(0.04, 0.12),    # шум
                'trend': r.uniform(-0.002, 0.004), # лёгкий тренд в месяц
            }

        plans_created = items_created = 0
        for idx, mth in enumerate(months):
            plan = PurchasePlan.objects.filter(period_start=mth,
                                               period_end=_month_end(mth)).first()
            if plan is None:
                plan = PurchasePlan.objects.create(
                    period_start=mth, period_end=_month_end(mth),
                    status=PurchasePlan.STATUS_CALCULATED)
                plans_created += 1

            for n in noms:
                if PurchasePlanItem.objects.filter(plan=plan, nomenclature=n).exists():
                    continue
                p = profile[n.id]
                seasonal = 1 + p['amp'] * math.sin((mth.month / 12) * 2 * math.pi + p['phase'])
                trend = 1 + p['trend'] * idx
                val = p['base'] * seasonal * trend
                val = max(1.0, rnd.gauss(val, val * p['noise']))
                d_i = Decimal(str(round(val, 2)))
                PurchasePlanItem.objects.create(
                    plan=plan, nomenclature=n,
                    D_i=d_i, S_i=0, O_i=0, N_i=d_i,
                    SS_i=0, ROP_i=0, qty_to_order=0,
                )
                items_created += 1

        self.stdout.write(self.style.SUCCESS(
            f'Готово: месячных планов создано {plans_created}, точек истории {items_created}. '
            f'История ({n_months} мес.) есть теперь у всех {len(noms)} позиций.'))
