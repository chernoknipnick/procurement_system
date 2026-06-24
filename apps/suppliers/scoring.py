"""
Модуль скоринга поставщиков.

Формулы по ТЗ раздел 6.3 (расширено критерием v5 — история сотрудничества):
  Нормализация max-критериев: x̃_jk = x_jk / max(x_jk)
  Нормализация min-критериев: x̃_jk = min(x_jk) / x_jk
  Скоринг:       Q_j = Σ(w_k * x̃_jk)     веса: w1=0.30, w2=0.25, w3=0.15, w4=0.15, w5=0.15
  Индекс риска:  R_j = Σ(v_k * r_jk)      9 показателей
  Итог:          F_j = 0.6 * Q_j - 0.4 * R_j  → max
  Блокировка:    R_j == 1 или rnp_flag == True
"""
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db.models import Count

if TYPE_CHECKING:
    from .models import Supplier


# Веса скоринговых критериев (Q_j)
WEIGHTS = {
    'w1': Decimal('0.30'),  # годовая выручка
    'w2': Decimal('0.25'),  # возраст компании
    'w3': Decimal('0.15'),  # численность сотрудников
    'w4': Decimal('0.15'),  # минимальная цена по номенклатуре
    'w5': Decimal('0.15'),  # история сотрудничества (число прошлых заявок)
}

# Веса показателей риска (R_j) — равномерно по 9 показателям
RISK_WEIGHT = Decimal('1') / Decimal('9')

ALPHA = Decimal('0.6')   # вес Q в итоговой формуле
BETA = Decimal('0.4')    # вес R в итоговой формуле


def _safe_div(numerator: Decimal, denominator: Decimal) -> Decimal:
    if denominator == 0:
        return Decimal('0')
    return numerator / denominator


def _past_order_counts(suppliers: list) -> dict:
    """
    Сколько раз у поставщика реально заказывали (заявки не в статусе
    черновик/отклонена — т.е. поданные на согласование или утверждённые).
    Возвращает {supplier_id: count}.
    """
    from apps.requests.models import PurchaseRequestItem, PurchaseRequest

    ids = [s.id for s in suppliers]
    counts = (
        PurchaseRequestItem.objects
        .filter(supplier_id__in=ids)
        .exclude(request__status__in=[PurchaseRequest.STATUS_DRAFT,
                                       PurchaseRequest.STATUS_REJECTED])
        .values('supplier_id')
        .annotate(c=Count('id'))
    )
    return {row['supplier_id']: row['c'] for row in counts}


def calculate_normalized_scores(suppliers: list) -> dict:
    """
    Нормализует значения критериев по всем поставщикам.
    Возвращает dict: {supplier_id: {v1, v2, v3, v4, v5}}
    """
    if not suppliers:
        return {}

    revenues = [Decimal(str(s.annual_revenue)) for s in suppliers]
    ages = [Decimal(str(s.company_age_years)) for s in suppliers]
    employees = [Decimal(str(s.employee_count)) for s in suppliers]

    # Минимальная цена по всей номенклатуре поставщика
    avg_prices = []
    for s in suppliers:
        prices = list(s.nomenclatures.values_list('price', flat=True))
        avg_prices.append(Decimal(str(min(prices))) if prices else Decimal('0'))

    order_counts = _past_order_counts(suppliers)

    max_revenue = max(revenues) if max(revenues) > 0 else Decimal('1')
    max_age = max(ages) if max(ages) > 0 else Decimal('1')
    max_employees = max(employees) if max(employees) > 0 else Decimal('1')
    min_price = min(p for p in avg_prices if p > 0) if any(p > 0 for p in avg_prices) else Decimal('1')
    max_orders = max(order_counts.values()) if order_counts else 0

    result = {}
    for i, s in enumerate(suppliers):
        # max-критерии: нормализация вверх
        v1 = _safe_div(revenues[i], max_revenue)
        v2 = _safe_div(ages[i], max_age)
        v3 = _safe_div(employees[i], max_employees)
        # min-критерий: нормализация вниз (лучше — дешевле)
        v4 = _safe_div(min_price, avg_prices[i]) if avg_prices[i] > 0 else Decimal('0')
        # max-критерий: больше прошлых заказов — выше доверие
        v5 = _safe_div(Decimal(order_counts.get(s.id, 0)), Decimal(max_orders)) if max_orders else Decimal('0')

        result[s.id] = {
            'v1': v1, 'v2': v2, 'v3': v3, 'v4': v4, 'v5': v5,
        }
    return result


def calculate_risk_indicators(supplier: 'Supplier') -> dict:
    """
    Рассчитывает 9 бинарных/нормализованных показателей риска r1..r9.
    """
    r = {}
    r['r1'] = Decimal('1') if supplier.rnp_flag else Decimal('0')
    r['r2'] = Decimal('1') if supplier.fssp_flag else Decimal('0')
    r['r3'] = Decimal('1') if supplier.tax_debt_flag else Decimal('0')
    # r4: много арбитражей — нормализуем: >10 = 1, линейно
    arbitrage = supplier.arbitrage_count or 0
    r['r4'] = min(Decimal(str(arbitrage)) / Decimal('10'), Decimal('1'))
    # r5: компания моложе 1 года
    r['r5'] = Decimal('1') if supplier.company_age_years < 1 else Decimal('0')
    # r6: нет сотрудников
    r['r6'] = Decimal('1') if supplier.employee_count == 0 else Decimal('0')
    # r7: нет выручки
    r['r7'] = Decimal('1') if supplier.annual_revenue == 0 else Decimal('0')
    # r8: нет номенклатуры (не поставляет нужные позиции)
    r['r8'] = Decimal('1') if not supplier.nomenclatures.exists() else Decimal('0')
    # r9: отсутствует ОГРН
    r['r9'] = Decimal('1') if not supplier.ogrn else Decimal('0')
    return r


def calculate_q_score(v: dict) -> Decimal:
    """Q_j = Σ(w_k * v_k)"""
    return (
        WEIGHTS['w1'] * v['v1'] +
        WEIGHTS['w2'] * v['v2'] +
        WEIGHTS['w3'] * v['v3'] +
        WEIGHTS['w4'] * v['v4'] +
        WEIGHTS['w5'] * v['v5']
    )


def calculate_r_index(r: dict) -> Decimal:
    """R_j = Σ(v_k * r_jk) — равные веса 1/9"""
    total = sum(r.values(), Decimal('0'))
    return min(total * RISK_WEIGHT, Decimal('1'))


def calculate_f_score(q: Decimal, r: Decimal) -> Decimal:
    """F_j = 0.6 * Q_j - 0.4 * R_j"""
    return ALPHA * q - BETA * r


def score_single_supplier(supplier: 'Supplier',
                           all_suppliers: list | None = None) -> dict:
    """
    Полный расчёт скоринга для одного поставщика.
    all_suppliers нужен для нормализации (если None — берётся из БД).
    Возвращает dict с полями для сохранения в SupplierScore.
    """
    from .models import Supplier as SupplierModel

    if all_suppliers is None:
        all_suppliers = list(
            SupplierModel.objects.prefetch_related('nomenclatures').all()
        )

    normalized = calculate_normalized_scores(all_suppliers)
    v = normalized.get(supplier.id, {'v1': Decimal('0'), 'v2': Decimal('0'),
                                      'v3': Decimal('0'), 'v4': Decimal('0'),
                                      'v5': Decimal('0')})
    r = calculate_risk_indicators(supplier)

    q = calculate_q_score(v)
    r_idx = calculate_r_index(r)
    f = calculate_f_score(q, r_idx)

    return {
        'v1': v['v1'], 'v2': v['v2'], 'v3': v['v3'], 'v4': v['v4'], 'v5': v['v5'],
        'r1': r['r1'], 'r2': r['r2'], 'r3': r['r3'], 'r4': r['r4'],
        'r5': r['r5'], 'r6': r['r6'], 'r7': r['r7'], 'r8': r['r8'],
        'r9': r['r9'],
        'q_score': q,
        'r_index': r_idx,
        'f_score': f,
    }


def update_supplier_score(supplier: 'Supplier',
                           all_suppliers: list | None = None) -> 'SupplierScore':
    """
    Пересчитывает и сохраняет SupplierScore.
    При R_j=1 или rnp_flag — блокирует поставщика.
    """
    from .models import SupplierScore

    data = score_single_supplier(supplier, all_suppliers)
    score, _ = SupplierScore.objects.update_or_create(
        supplier=supplier,
        defaults=data,
    )

    # Автоматическая блокировка
    if data['r_index'] >= 1 or supplier.rnp_flag:
        supplier.status = supplier.STATUS_BLOCKED
        supplier.save(update_fields=['status'])

    return score
