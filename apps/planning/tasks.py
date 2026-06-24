"""
MRP-расчёт (Celery task).

Формулы по ТЗ раздел 6.1:
  Валовая потребность:  D_i = Σ(a_ij * Q_j)         из BOM и производственной программы
  Чистая потребность:   N_i = D_i - S_i - O_i
  Дефицит:              d_i = max(0, N_i)
  Страховой запас:      SS_i = z * σ_i * √L_i         z=1.65 при уровне сервиса 95%
  Точка заказа:         ROP_i = d_i * L_i + SS_i
  Дата заказа:          t_order = t_need - L_ij
"""
import math
import logging
from decimal import Decimal
from datetime import date, timedelta

from celery import shared_task
from django.db import transaction

from .models import PurchasePlan, PurchasePlanItem
from .optimization import solve_procurement_lp, ItemDemand, SupplierOption
from apps.nomenclature.models import Nomenclature
from apps.suppliers.models import SupplierNomenclature, Supplier

logger = logging.getLogger(__name__)

Z_95 = Decimal('1.65')   # z-score для уровня сервиса 95%


def _get_best_supplier(nomenclature_id: int):
    """
    Возвращает SupplierNomenclature с максимальным F_j среди
    активных (не заблокированных) поставщиков.
    """
    candidates = (
        SupplierNomenclature.objects
        .filter(
            nomenclature_id=nomenclature_id,
            supplier__status='active',
        )
        .select_related('supplier__score')
        .order_by('-supplier__score__f_score')
    )
    return candidates.first()


def _sigma_from_history(nomenclature_id: int) -> Decimal:
    """
    Среднеквадратическое отклонение спроса из истории планов.
    Если данных нет — возвращает 10% от средней потребности (консервативно).
    """
    from django.db.models import StdDev, Avg
    stats = (
        PurchasePlanItem.objects
        .filter(nomenclature_id=nomenclature_id)
        .aggregate(std=StdDev('D_i'), avg=Avg('D_i'))
    )
    sigma = stats['std']
    avg = stats['avg']
    if sigma is None or sigma == 0:
        sigma = float(avg or 0) * 0.1
    return Decimal(str(max(sigma, 0)))


def _candidate_suppliers(nom_id: int):
    """
    Активные (незаблокированные) поставщики материала с ценой и мощностью.
    Возвращает (список SupplierOption, словарь {supplier_id: name}).
    """
    qs = (
        SupplierNomenclature.objects
        .filter(nomenclature_id=nom_id, supplier__status=Supplier.STATUS_ACTIVE)
        .select_related('supplier')
    )
    options, names = [], {}
    for sn in qs:
        options.append(SupplierOption(
            supplier_id=sn.supplier_id,
            price=float(sn.price),
            max_qty=float(sn.max_qty) if sn.max_qty is not None else None,
        ))
        names[sn.supplier_id] = sn.supplier.name
    return options, names


@shared_task(bind=True, name='planning.run_mrp')
def run_mrp(self, plan_id: int, production_program: dict, budget=None):
    """
    Двухуровневый расчёт плана закупок.

    Уровень 1 (MRP): по каждой позиции вычисляется чистая потребность N_i,
    страховой запас SS_i и точка заказа ROP_i.
    Уровень 2 (оптимизация): объём закупки оптимально распределяется между
    поставщиками решением задачи линейного программирования (минимизация
    совокупных затрат при ограничениях покрытия, бюджета и мощности, см.
    apps/planning/optimization.py).

    production_program: {nomenclature_id: {'D_i': float, 'S_i': float, 'O_i': float}}
    budget: float | None — общий бюджет закупки B (ограничение 4.11).
    """
    logger.info('MRP start: plan_id=%s, positions=%d, budget=%s',
                plan_id, len(production_program), budget)

    try:
        plan = PurchasePlan.objects.get(pk=plan_id)
    except PurchasePlan.DoesNotExist:
        logger.error('Plan %s not found', plan_id)
        return {'error': f'Plan {plan_id} not found'}

    if budget is None and plan.budget is not None:
        budget = float(plan.budget)

    plan.celery_task_id = self.request.id
    plan.save(update_fields=['celery_task_id'])

    items_created = 0
    items_with_need = 0

    with transaction.atomic():
        # Очищаем предыдущий расчёт
        plan.items.all().delete()

        item_by_nom = {}          # nom_id -> PurchasePlanItem
        lp_items = []             # вход для ЛП (уровень 2)
        name_by_supplier = {}     # supplier_id -> name

        for nom_id_str, values in production_program.items():
            nom_id = int(nom_id_str)

            D_i = Decimal(str(values.get('D_i', 0)))
            S_i = Decimal(str(values.get('S_i', 0)))
            O_i = Decimal(str(values.get('O_i', 0)))

            # Чистая потребность
            N_i = D_i - S_i - O_i
            d_i = max(Decimal('0'), N_i)   # дефицит

            # Страховой запас
            # L_i в днях → переводим в доли месяца для расчёта SS и ROP
            sigma = _sigma_from_history(nom_id)
            best_sn = _get_best_supplier(nom_id)
            L_days = Decimal(str(best_sn.lead_time_days)) if best_sn else Decimal('30')
            L_i = L_days  # сохраняем в днях для отображения и даты заказа

            # Дневной спрос = месячная потребность / 30
            daily_demand = d_i / Decimal('30')
            # SS_i = z * σ_дн * √L_дн  (σ дневная ≈ σ_мес / √30)
            sigma_daily = sigma / Decimal(str(math.sqrt(30)))
            SS_i = Z_95 * sigma_daily * Decimal(str(math.sqrt(float(L_i))))
            # ROP = дневной_спрос * L_дн + SS
            ROP_i = daily_demand * L_i + SS_i

            qty_to_order = d_i + SS_i if d_i > 0 else Decimal('0')

            # Дата заказа
            need_date = plan.period_start
            order_date = need_date - timedelta(days=int(L_i)) if qty_to_order > 0 else None

            item = PurchasePlanItem.objects.create(
                plan=plan,
                nomenclature_id=nom_id,
                D_i=D_i,
                S_i=S_i,
                O_i=O_i,
                N_i=N_i,
                SS_i=SS_i,
                ROP_i=ROP_i,
                qty_to_order=qty_to_order,
                order_date=order_date,
                recommended_supplier=best_sn.supplier if best_sn else None,
            )
            item_by_nom[nom_id] = item
            items_created += 1

            # Готовим вход уровня 2: покрываем дефицит d_i (с учётом страхового запаса)
            if d_i > 0:
                items_with_need += 1
                options, names = _candidate_suppliers(nom_id)
                name_by_supplier.update(names)
                if options:
                    lp_items.append(ItemDemand(
                        nomenclature_id=nom_id,
                        net_requirement=float(d_i + SS_i),
                        suppliers=options,
                    ))

        # --- Уровень 2: оптимальное распределение объёмов (ЛП) ----------------
        lp = solve_procurement_lp(lp_items, budget=budget) if lp_items else None
        if lp:
            plan.total_cost = Decimal(str(lp['total_cost'])) if lp['success'] else None
            plan.lp_status = lp['status'][:64]
            for nom_id, alloc in lp['allocations'].items():
                item = item_by_nom.get(nom_id)
                if not item:
                    continue
                for a in alloc:
                    a['supplier_name'] = name_by_supplier.get(a['supplier_id'], '')
                item.supplier_allocation = alloc
                # рекомендуемый поставщик = доминирующий по объёму в решении ЛП
                top_sid = alloc[0]['supplier_id']
                item.recommended_supplier_id = top_sid
                item.save(update_fields=['supplier_allocation', 'recommended_supplier'])
            for nom_id, short in lp['shortages'].items():
                item = item_by_nom.get(nom_id)
                if item:
                    item.shortage = Decimal(str(short))
                    item.save(update_fields=['shortage'])

        plan.status = PurchasePlan.STATUS_CALCULATED
        plan.save(update_fields=['status', 'total_cost', 'lp_status'])

    result = {
        'plan_id': plan_id,
        'items_calculated': items_created,
        'items_with_need': items_with_need,
    }
    if lp:
        result.update({
            'lp_status': lp['status'],
            'total_cost': lp['total_cost'],
            'shortages': len(lp['shortages']),
        })
    logger.info('MRP done: plan_id=%s, items=%d, need=%d, lp=%s, cost=%s',
                plan_id, items_created, items_with_need,
                lp['status'] if lp else 'n/a', lp['total_cost'] if lp else 'n/a')
    return result
