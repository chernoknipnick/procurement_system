from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.views.generic import TemplateView
from django.http import JsonResponse
from celery.result import AsyncResult

from apps.nomenclature.models import Nomenclature
from .models import ForecastResult
from .tasks import run_forecast, _load_history


class ForecastIndexView(LoginRequiredMixin, TemplateView):
    template_name = 'forecasting/index.html'

    def get_context_data(self, **kwargs):
        from datetime import timedelta
        from django.db.models import Count, F
        from apps.planning.models import PurchasePlan, PurchasePlanItem

        ctx = super().get_context_data(**kwargs)
        noms = list(Nomenclature.objects.filter(is_active=True).order_by('group', 'code'))

        # Сколько точек истории есть у каждой позиции (тем же фильтром, что и
        # _load_history: только полноценные месячные планы с D_i > 0) — чтобы в
        # выпадающем списке было видно, по каким позициям прогноз вообще построится.
        history_counts = dict(
            PurchasePlanItem.objects
            .filter(D_i__gt=0,
                    plan__period_end__gte=F('plan__period_start') + timedelta(days=25),
                    plan__period_end__lte=F('plan__period_start') + timedelta(days=35))
            .values('nomenclature_id')
            .annotate(c=Count('id'))
            .values_list('nomenclature_id', 'c')
        )
        for n in noms:
            n.history_points = history_counts.get(n.pk, 0)

        ctx['nomenclatures'] = noms
        ctx['horizon_choices'] = range(1, 13)
        ctx['watchlist'] = self._build_watchlist()
        ctx['plans_total'] = PurchasePlan.objects.filter(
            status__in=[PurchasePlan.STATUS_CALCULATED, PurchasePlan.STATUS_APPROVED]).count()
        return ctx

    def _build_watchlist(self):
        """Позиции, которые надо заказывать в ближайшее время.

        Для каждой номенклатуры берём её САМУЮ СВЕЖУЮ рекомендацию MRP (по дате
        плана) среди рассчитанных/утверждённых планов и оставляем те, где система
        рекомендовала заказ (qty_to_order > 0). Так список не зависит от того,
        что именно считали последним планом, и не пустеет, если последний прогон
        был по другим позициям. Обогащаем ожидаемым спросом из последнего прогноза.
        """
        from apps.planning.models import PurchasePlan, PurchasePlanItem

        # Все позиции активных планов, свежие — первыми; берём по одной на номенклатуру.
        qs = (PurchasePlanItem.objects
              .filter(plan__status__in=[PurchasePlan.STATUS_CALCULATED,
                                        PurchasePlan.STATUS_APPROVED])
              .select_related('nomenclature', 'recommended_supplier', 'plan')
              .order_by('nomenclature_id', '-plan__created_at'))

        latest_per_nom = {}
        for it in qs:
            latest_per_nom.setdefault(it.nomenclature_id, it)

        items = [it for it in latest_per_nom.values() if it.qty_to_order > 0]
        if not items:
            return []
        items.sort(key=lambda it: (it.order_date or it.plan.period_end, -float(it.N_i)))

        nom_ids = [it.nomenclature_id for it in items]
        latest_forecast = {}
        for fr in (ForecastResult.objects
                   .filter(nomenclature_id__in=nom_ids)
                   .exclude(forecast_json=[])
                   .order_by('nomenclature_id', '-calculated_at')):
            latest_forecast.setdefault(fr.nomenclature_id, fr)

        for it in items:
            fr = latest_forecast.get(it.nomenclature_id)
            it.expected_demand = fr.forecast_json[0]['value'] if fr and fr.forecast_json else None

        return {'items': items}


@login_required
def start_forecast_view(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    nom_id = request.POST.get('nomenclature_id')
    horizon = int(request.POST.get('horizon_months', 6))
    if not nom_id:
        return JsonResponse({'error': 'nomenclature_id required'}, status=400)
    task = run_forecast.delay(int(nom_id), horizon)
    return JsonResponse({'task_id': task.id, 'nomenclature_id': nom_id})


@login_required
def forecast_status_view(request, task_id):
    result = AsyncResult(task_id)
    data = {'task_id': task_id, 'status': result.status}
    if result.ready():
        r = result.result
        if isinstance(r, dict):
            data['result'] = r
        else:
            data['result'] = str(r)
    return JsonResponse(data)


@login_required
def forecast_result_view(request, nomenclature_id):
    horizon = int(request.GET.get('horizon', 6))
    try:
        fr = ForecastResult.objects.filter(
            nomenclature_id=nomenclature_id,
            horizon_months=horizon,
        ).latest()
    except ForecastResult.DoesNotExist:
        return JsonResponse({'error': 'Прогноз ещё не рассчитан'}, status=404)

    if not fr.forecast_json:
        return JsonResponse({'error': 'Недостаточно исторических данных. '
                             'Нужно минимум 2 плана закупок для данной позиции.'}, status=404)

    # Реальная история для отображения на графике
    real_df = _load_history(nomenclature_id)
    history_json = [
        {'ds': str(row['ds'].date()), 'value': round(float(row['y']))}
        for _, row in real_df.iterrows()
    ] if len(real_df) > 0 else []

    return JsonResponse({
        'nomenclature_id': nomenclature_id,
        'horizon_months': fr.horizon_months,
        'mape': float(fr.mape) if fr.mape is not None else None,
        'model_used': fr.model_used,
        'calculated_at': fr.calculated_at.isoformat(),
        'forecast': fr.forecast_json,
        'ci_lower': fr.ci_lower_json,
        'ci_upper': fr.ci_upper_json,
        'history': history_json,
        'real_data_points': len(real_df),
    })
