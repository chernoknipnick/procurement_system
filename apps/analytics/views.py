from datetime import timedelta

from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView
from django.db.models import Count, F, Q

from apps.nomenclature.models import Nomenclature
from apps.suppliers.models import Supplier, SupplierNomenclature
from apps.planning.models import PurchasePlan, PurchasePlanItem
from apps.requests.models import PurchaseRequest
from apps.forecasting.models import ForecastResult
from .services.abc_xyz import compute_abc_xyz


class DashboardView(LoginRequiredMixin, TemplateView):
    """Главная страница-витрина: сводка по всей системе одним экраном."""
    template_name = 'analytics/dashboard.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)

        ctx['nom_total'] = Nomenclature.objects.filter(is_active=True).count()
        ctx['sup_total'] = Supplier.objects.count()
        ctx['sup_blocked'] = Supplier.objects.filter(status=Supplier.STATUS_BLOCKED).count()
        ctx['sup_active'] = Supplier.objects.filter(status=Supplier.STATUS_ACTIVE).count()
        ctx['plans_total'] = PurchasePlan.objects.count()
        ctx['requests_pending'] = PurchaseRequest.objects.filter(
            status__in=[PurchaseRequest.STATUS_PENDING_FINANCE,
                        PurchaseRequest.STATUS_PENDING_HEAD]).count()

        # Позиции «к заказу» + сумма планируемых закупок — по свежей рекомендации
        # MRP на каждую номенклатуру (как в watchlist прогнозирования).
        qs = (PurchasePlanItem.objects
              .filter(plan__status__in=[PurchasePlan.STATUS_CALCULATED,
                                        PurchasePlan.STATUS_APPROVED])
              .select_related('nomenclature', 'recommended_supplier')
              .order_by('nomenclature_id', '-plan__created_at'))
        latest = {}
        for it in qs:
            latest.setdefault(it.nomenclature_id, it)
        to_order = [it for it in latest.values() if it.qty_to_order > 0]

        # Средняя цена для оценки суммы.
        price_map = {}
        for nid, price in SupplierNomenclature.objects.values_list('nomenclature_id', 'price'):
            price_map.setdefault(nid, []).append(price)
        planned_sum = 0.0
        for it in to_order:
            ps = price_map.get(it.nomenclature_id)
            avg = float(sum(ps) / len(ps)) if ps else 0.0
            planned_sum += float(it.qty_to_order) * avg

        ctx['to_order_count'] = len(to_order)
        ctx['planned_sum'] = planned_sum

        # Топ-5 позиций к заказу по сумме (для виджета).
        top = sorted(
            ({'item': it,
              'sum': float(it.qty_to_order) * (float(sum(price_map[it.nomenclature_id]) / len(price_map[it.nomenclature_id])) if price_map.get(it.nomenclature_id) else 0.0)}
             for it in to_order),
            key=lambda r: r['sum'], reverse=True)[:5]
        ctx['top_to_order'] = top

        ctx['recent_plans'] = PurchasePlan.objects.order_by('-created_at')[:5]
        ctx['recent_forecasts'] = (ForecastResult.objects
                                   .exclude(forecast_json=[])
                                   .select_related('nomenclature')
                                   .order_by('-calculated_at')[:5])

        # Мини-сводка ABC/XYZ (только распределение по классам ABC).
        try:
            _, matrix = compute_abc_xyz()
            ctx['abc_counts'] = {
                'A': sum(v for k, v in matrix.items() if k[0] == 'A'),
                'B': sum(v for k, v in matrix.items() if k[0] == 'B'),
                'C': sum(v for k, v in matrix.items() if k[0] == 'C'),
            }
        except Exception:
            ctx['abc_counts'] = None

        return ctx


class ABCXYZView(LoginRequiredMixin, TemplateView):
    """ABC/XYZ-анализ номенклатуры: матрица 3×3, Парето, таблица позиций."""
    template_name = 'analytics/abc_xyz.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        rows, matrix = compute_abc_xyz()
        ctx['rows'] = rows
        ctx['matrix'] = matrix
        ctx['total_value'] = sum(r['value'] for r in rows)

        # Данные для диаграммы Парето (накопленная доля по позициям со стоимостью).
        pareto = [r for r in rows if r['value'] > 0]
        ctx['pareto_labels'] = [r['nomenclature'].code for r in pareto]
        ctx['pareto_values'] = [round(r['value']) for r in pareto]
        ctx['pareto_cum'] = [round(r['cum_share'] * 100, 1) for r in pareto]

        # Краткая стратегия по классам совмещённой матрицы.
        ctx['strategy'] = {
            'AX': 'Жёсткий контроль, точный прогноз, минимум запаса',
            'AY': 'Контроль + умеренный страховой запас',
            'AZ': 'Индивидуальный подход, повышенный страховой запас',
            'BX': 'Автоматический заказ по точке',
            'BY': 'Периодический контроль',
            'BZ': 'Страховой запас, гибкие правила',
            'CX': 'Простые правила, большие партии',
            'CY': 'Минимум внимания',
            'CZ': 'Заказ под потребность / по запросу',
        }
        return ctx
