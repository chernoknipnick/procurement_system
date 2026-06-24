"""
ABC/XYZ-анализ номенклатуры.

ABC — классификация по доле в суммарной стоимости закупок (правило Парето):
  A — позиции, дающие до 80% накопленной стоимости (самые важные);
  B — следующие до 95%;
  C — оставшиеся 5% (многочисленные, но дешёвые).
Стоимость позиции = годовое потребление × средняя цена.

XYZ — классификация по стабильности спроса (коэффициент вариации CV = σ/μ
помесячного потребления):
  X — CV ≤ 10%  (стабильный, легко прогнозируется);
  Y — 10% < CV ≤ 25% (колеблющийся);
  Z — CV > 25% (нерегулярный, прогноз ненадёжен).

Совмещённая матрица 3×3 (AX..CZ) подсказывает стратегию закупок: AX — жёсткий
контроль и точный прогноз; CZ — простые правила, страховой запас.
"""
from collections import defaultdict
from decimal import Decimal
from datetime import timedelta
import statistics

from django.db.models import F

from apps.nomenclature.models import Nomenclature
from apps.planning.models import PurchasePlanItem
from apps.suppliers.models import SupplierNomenclature

# Пороги (доли) — стандартные для ABC/XYZ.
ABC_A = Decimal('0.80')
ABC_B = Decimal('0.95')
XYZ_X = 0.10
XYZ_Y = 0.25


def _demand_series_by_nom():
    """Помесячные ряды потребления D_i по каждой номенклатуре.

    Берём только полноценные месячные планы (период ≥ 25 дней, D_i > 0) — тем же
    фильтром, что и прогнозирование, чтобы короткие тестовые планы не искажали.
    Возвращает {nomenclature_id: [значения D_i по месяцам]}.
    """
    rows = (PurchasePlanItem.objects
            .filter(D_i__gt=0,
                    plan__period_end__gte=F('plan__period_start') + timedelta(days=25),
                    plan__period_end__lte=F('plan__period_start') + timedelta(days=35))
            .values_list('nomenclature_id', 'plan__period_start', 'D_i'))

    by_nom_month = defaultdict(lambda: defaultdict(float))
    for nom_id, period_start, d_i in rows:
        key = (period_start.year, period_start.month)
        by_nom_month[nom_id][key] += float(d_i)

    return {nom_id: list(months.values()) for nom_id, months in by_nom_month.items()}


def _avg_prices():
    """Средняя цена поставщиков по каждой номенклатуре: {nomenclature_id: Decimal}."""
    prices = defaultdict(list)
    for nom_id, price in SupplierNomenclature.objects.values_list('nomenclature_id', 'price'):
        prices[nom_id].append(price)
    return {nid: (sum(ps) / len(ps)) for nid, ps in prices.items() if ps}


def _xyz_class(series):
    """Класс XYZ по коэффициенту вариации помесячного ряда."""
    if len(series) < 2:
        return 'Z', None  # недостаточно данных — считаем нерегулярным
    mean = statistics.mean(series)
    if mean == 0:
        return 'Z', None
    cv = statistics.pstdev(series) / mean
    if cv <= XYZ_X:
        return 'X', cv
    elif cv <= XYZ_Y:
        return 'Y', cv
    return 'Z', cv


def compute_abc_xyz():
    """Полный ABC/XYZ-расчёт по всей активной номенклатуре.

    Возвращает (items, matrix):
      items  — список dict по каждой позиции (отсортирован по стоимости убыв.);
      matrix — словарь {'AX': кол-во, ...} для сводной матрицы 3×3.
    """
    noms = list(Nomenclature.objects.filter(is_active=True))
    series_map = _demand_series_by_nom()
    price_map = _avg_prices()

    rows = []
    for n in noms:
        series = series_map.get(n.id, [])
        consumption = sum(series)
        avg_price = float(price_map.get(n.id, 0) or 0)
        value = consumption * avg_price
        xyz, cv = _xyz_class(series)
        rows.append({
            'nomenclature': n,
            'consumption': consumption,
            'avg_price': avg_price,
            'value': value,
            'cv': cv,
            'xyz': xyz,
        })

    # ABC — по накопленной доле стоимости.
    rows.sort(key=lambda r: r['value'], reverse=True)
    total_value = sum(r['value'] for r in rows) or 1.0
    cum = 0.0
    for r in rows:
        cum += r['value']
        share = cum / total_value
        r['value_share'] = r['value'] / total_value
        r['cum_share'] = share
        if share <= float(ABC_A):
            r['abc'] = 'A'
        elif share <= float(ABC_B):
            r['abc'] = 'B'
        else:
            r['abc'] = 'C'
        # Позиции без стоимости (нет цены/потребления) — в C.
        if r['value'] == 0:
            r['abc'] = 'C'
        r['group'] = r['abc'] + r['xyz']

    matrix = {a + x: 0 for a in 'ABC' for x in 'XYZ'}
    for r in rows:
        matrix[r['group']] += 1

    return rows, matrix
