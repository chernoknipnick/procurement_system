"""
Продление истории потребления до текущего месяца (актуализация демо-данных).

Демо-история заканчивалась на январе 2026, а «сегодня» — июнь 2026, из-за чего
графики прогноза выглядели устаревшими. Команда добавляет недостающие месячные
планы от последнего месяца истории до текущего, продолжая для каждой позиции её
реальный паттерн потребления (среднее ± разброс по истории, с лёгкой
сезонностью). Идемпотентно: уже существующие месяцы не дублируются.

Запуск:  python manage.py extend_history
"""
import math
import random
import statistics
from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from datetime import timedelta

from apps.planning.models import PurchasePlan, PurchasePlanItem


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _next_month(d: date) -> date:
    return date(d.year + (d.month // 12), (d.month % 12) + 1, 1)


def _month_end(d: date) -> date:
    return _next_month(d) - timedelta(days=1)


class Command(BaseCommand):
    help = 'Продлить историю потребления до текущего месяца (актуализация дат).'

    def add_arguments(self, parser):
        parser.add_argument('--seed', type=int, default=7)

    @transaction.atomic
    def handle(self, *args, **opts):
        rnd = random.Random(opts['seed'])
        today = timezone.localdate()
        current_month = _month_start(today)

        # Помесячная история D_i по каждой позиции (только полные месячные планы).
        rows = (PurchasePlanItem.objects
                .filter(D_i__gt=0,
                        plan__period_end__gte=F('plan__period_start') + timedelta(days=25),
                        plan__period_end__lte=F('plan__period_start') + timedelta(days=35))
                .values_list('nomenclature_id', 'plan__period_start', 'D_i'))
        hist = defaultdict(dict)        # nom_id -> {month_start: D_i}
        for nom_id, ps, d_i in rows:
            hist[nom_id][_month_start(ps)] = float(d_i)

        if not hist:
            self.stdout.write(self.style.WARNING('Нет истории потребления — нечего продлевать.'))
            return

        # Последний месяц истории среди всех позиций.
        last_month = max(m for months in hist.values() for m in months)
        if last_month >= current_month:
            self.stdout.write(self.style.SUCCESS('История уже актуальна — продлевать не требуется.'))
            return

        # Список месяцев для добавления.
        months_to_add = []
        m = _next_month(last_month)
        while m <= current_month:
            months_to_add.append(m)
            m = _next_month(m)

        # Существующие планы по месяцам — чтобы не плодить дубль (идемпотентность).
        existing_months = set(
            _month_start(p.period_start) for p in
            PurchasePlan.objects.filter(period_start__gte=last_month))

        plans_created = items_created = 0
        for mth in months_to_add:
            plan = PurchasePlan.objects.filter(period_start=mth,
                                               period_end=_month_end(mth)).first()
            if plan is None:
                plan = PurchasePlan.objects.create(
                    period_start=mth, period_end=_month_end(mth),
                    status=PurchasePlan.STATUS_CALCULATED)
                plans_created += 1

            for nom_id, months in hist.items():
                if PurchasePlanItem.objects.filter(plan=plan, nomenclature_id=nom_id).exists():
                    continue
                vals = list(months.values())
                if not vals:
                    continue
                mean = statistics.mean(vals)
                sd = statistics.pstdev(vals) if len(vals) > 1 else mean * 0.1
                # Лёгкая сезонность: +до 8% к лету (демо-эффект), плюс шум.
                seasonal = 1 + 0.08 * math.sin((mth.month / 12) * 2 * math.pi)
                d_i = max(0.0, rnd.gauss(mean * seasonal, sd * 0.6))
                PurchasePlanItem.objects.create(
                    plan=plan, nomenclature_id=nom_id,
                    D_i=Decimal(str(round(d_i, 2))),
                    S_i=0, O_i=0, N_i=Decimal(str(round(d_i, 2))),
                    SS_i=0, ROP_i=0, qty_to_order=0,
                )
                # запоминаем в hist, чтобы следующий месяц учитывал свежие точки
                months[mth] = d_i
                items_created += 1

        self.stdout.write(self.style.SUCCESS(
            f'Готово: добавлено месяцев {plans_created}, точек истории {items_created}. '
            f'История продлена до {current_month:%Y-%m}.'))
