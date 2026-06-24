"""
Линейное программирование для распределения объёмов закупки между поставщиками.

Реализует второй расчётный блок математической модели (раздел 4.1.2 ПЗ) —
минимизацию совокупных затрат на закупку и потерь от дефицита:

    Z = ΣΣ c_ij · q_ij + Σ p_i · s_i  →  min                         (4.9)

при ограничениях:
    Σ_j q_ij + s_i ≥ N_i          — покрытие чистой потребности         (4.10)
    ΣΣ c_ij · q_ij ≤ B            — бюджет (если задан)                  (4.11)
    0 ≤ q_ij ≤ Q_ij^max           — мощность поставщика                 (4.12)
    q_ij ≥ 0, s_i ≥ 0             — неотрицательность                   (4.13)

где q_ij — объём закупки материала i у поставщика j; s_i — допускаемый дефицит
по материалу i (вводится как слэк-переменная, чтобы задача оставалась
разрешимой при жёстком ограничении бюджета); p_i — штраф за единицу дефицита.

Задача решается симплекс/внутриточечным методом из scipy (солвер HiGHS).
В отличие от «жадного» выбора одного лучшего поставщика, ЛП оптимально
распределяет объём между несколькими поставщиками, когда мощности отдельного
поставщика (Q_ij^max) не хватает для покрытия потребности, и рационально
выбирает, где допустить дефицит при нехватке бюджета.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# Во сколько раз штраф за дефицит превышает цену — чтобы солвер предпочитал
# закупку дефициту всюду, где это позволяет бюджет.
SHORTAGE_PENALTY_FACTOR = 5.0


@dataclass
class SupplierOption:
    supplier_id: int
    price: float
    max_qty: float | None = None  # None — мощность не ограничена


@dataclass
class ItemDemand:
    nomenclature_id: int
    net_requirement: float          # N_i > 0
    suppliers: list[SupplierOption] = field(default_factory=list)


def solve_procurement_lp(items: list[ItemDemand], budget: float | None = None):
    """
    Решает задачу ЛП распределения объёмов закупки.

    Возвращает dict:
        {
          'status': str,                # 'optimal' | 'infeasible' | 'no_variables' | ...
          'success': bool,
          'total_cost': float,          # суммарные затраты на закупку ΣΣ c_ij q_ij
          'total_penalty': float,       # суммарный штраф за дефицит Σ p_i s_i
          'objective': float,           # значение целевой функции Z
          'allocations': { nom_id: [ {supplier_id, qty, price, line_cost}, ... ] },
          'shortages':   { nom_id: qty_short },
        }
    """
    from scipy.optimize import linprog
    import numpy as np

    # --- Сборка переменных ---------------------------------------------------
    # Переменные закупки q_ij
    q_index = []          # список (item_idx, nom_id, SupplierOption)
    for it_idx, it in enumerate(items):
        if it.net_requirement <= 0:
            continue
        for sup in it.suppliers:
            q_index.append((it_idx, it.nomenclature_id, sup))

    active_items = [it for it in items if it.net_requirement > 0]
    if not q_index:
        return {
            'status': 'no_variables', 'success': False,
            'total_cost': 0.0, 'total_penalty': 0.0, 'objective': 0.0,
            'allocations': {}, 'shortages': {it.nomenclature_id: it.net_requirement
                                             for it in active_items},
        }

    n_q = len(q_index)
    n_s = len(active_items)               # по одной слэк-переменной дефицита на материал
    n_vars = n_q + n_s

    item_pos = {it.nomenclature_id: k for k, it in enumerate(active_items)}

    # --- Целевая функция -----------------------------------------------------
    c = np.zeros(n_vars)
    for v, (_, _, sup) in enumerate(q_index):
        c[v] = sup.price
    # штраф дефицита: кратно максимальной цене по данному материалу
    for it in active_items:
        prices = [s.price for s in it.suppliers] or [1.0]
        penalty = max(prices) * SHORTAGE_PENALTY_FACTOR
        c[n_q + item_pos[it.nomenclature_id]] = penalty

    # --- Ограничения-неравенства (A_ub x ≤ b_ub) -----------------------------
    A_ub, b_ub = [], []

    # Покрытие потребности: −Σ_j q_ij − s_i ≤ −N_i
    for it in active_items:
        row = np.zeros(n_vars)
        for v, (_, nom_id, _) in enumerate(q_index):
            if nom_id == it.nomenclature_id:
                row[v] = -1.0
        row[n_q + item_pos[it.nomenclature_id]] = -1.0
        A_ub.append(row)
        b_ub.append(-it.net_requirement)

    # Бюджет: Σ c_ij q_ij ≤ B
    if budget is not None:
        row = np.zeros(n_vars)
        for v, (_, _, sup) in enumerate(q_index):
            row[v] = sup.price
        A_ub.append(row)
        b_ub.append(float(budget))

    # --- Границы переменных --------------------------------------------------
    bounds = []
    for (_, _, sup) in q_index:
        ub = None if sup.max_qty is None else float(sup.max_qty)
        bounds.append((0.0, ub))
    for _ in range(n_s):
        bounds.append((0.0, None))        # дефицит не ограничен сверху

    # --- Решение -------------------------------------------------------------
    res = linprog(c, A_ub=np.array(A_ub), b_ub=np.array(b_ub),
                  bounds=bounds, method='highs')

    if not res.success:
        logger.warning('LP не решена: %s', res.message)
        return {
            'status': res.message, 'success': False,
            'total_cost': 0.0, 'total_penalty': 0.0, 'objective': 0.0,
            'allocations': {}, 'shortages': {it.nomenclature_id: it.net_requirement
                                             for it in active_items},
        }

    x = res.x
    allocations: dict[int, list] = {}
    total_cost = 0.0
    EPS = 1e-6
    for v, (_, nom_id, sup) in enumerate(q_index):
        qty = float(x[v])
        if qty <= EPS:
            continue
        line_cost = qty * sup.price
        total_cost += line_cost
        allocations.setdefault(nom_id, []).append({
            'supplier_id': sup.supplier_id,
            'qty': round(qty, 4),
            'price': round(sup.price, 2),
            'line_cost': round(line_cost, 2),
        })

    shortages = {}
    total_penalty = 0.0
    for it in active_items:
        s_val = float(x[n_q + item_pos[it.nomenclature_id]])
        if s_val > EPS:
            shortages[it.nomenclature_id] = round(s_val, 4)
            prices = [s.price for s in it.suppliers] or [1.0]
            total_penalty += s_val * max(prices) * SHORTAGE_PENALTY_FACTOR
    # упорядочим распределение по убыванию объёма
    for nom_id in allocations:
        allocations[nom_id].sort(key=lambda a: a['qty'], reverse=True)

    return {
        'status': 'optimal', 'success': True,
        'total_cost': round(total_cost, 2),
        'total_penalty': round(total_penalty, 2),
        'objective': round(float(res.fun), 2),
        'allocations': allocations,
        'shortages': shortages,
    }
