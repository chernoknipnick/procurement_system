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
        ctx = super().get_context_data(**kwargs)
        # Группируем по категориям для Select2
        from itertools import groupby
        noms = list(Nomenclature.objects.filter(is_active=True).order_by('group', 'code'))
        ctx['nomenclatures'] = noms
        ctx['horizon_choices'] = range(1, 13)
        return ctx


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
        'calculated_at': fr.calculated_at.isoformat(),
        'forecast': fr.forecast_json,
        'ci_lower': fr.ci_lower_json,
        'ci_upper': fr.ci_upper_json,
        'history': history_json,
        'real_data_points': len(real_df),
    })
