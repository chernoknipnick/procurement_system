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
from apps.nomenclature.models import Nomenclature
from apps.suppliers.models import SupplierNomenclature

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


@shared_task(bind=True, name='planning.run_mrp')
def run_mrp(self, plan_id: int, production_program: dict):
    """
    production_program: {nomenclature_id: {'D_i': float, 'S_i': float, 'O_i': float}}
    Формирует строки PurchasePlanItem и черновики заявок на закупку.
    """
    logger.info('MRP start: plan_id=%s, positions=%d', plan_id, len(production_program))

    try:
        plan = PurchasePlan.objects.get(pk=plan_id)
    except PurchasePlan.DoesNotExist:
        logger.error('Plan %s not found', plan_id)
        return {'error': f'Plan {plan_id} not found'}

    plan.celery_task_id = self.request.id
    plan.save(update_fields=['celery_task_id'])

    items_created = 0
    items_with_need = 0

    with transaction.atomic():
        # Очищаем предыдущий расчёт
        plan.items.all().delete()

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

            PurchasePlanItem.objects.create(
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
            items_created += 1
            if qty_to_order > 0:
                items_with_need += 1

        plan.status = PurchasePlan.STATUS_CALCULATED
        plan.save(update_fields=['status'])

    logger.info('MRP done: plan_id=%s, items=%d, need=%d',
                plan_id, items_created, items_with_need)
    return {
        'plan_id': plan_id,
        'items_calculated': items_created,
        'items_with_need': items_with_need,
    }
