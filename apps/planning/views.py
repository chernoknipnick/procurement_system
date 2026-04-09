import json
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.views.generic import ListView, DetailView
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.contrib import messages
from celery.result import AsyncResult

from .models import PurchasePlan, PurchasePlanItem
from .tasks import run_mrp


class PlanListView(LoginRequiredMixin, ListView):
    model = PurchasePlan
    template_name = 'planning/list.html'
    context_object_name = 'plans'
    paginate_by = 10


class PlanDetailView(LoginRequiredMixin, DetailView):
    model = PurchasePlan
    template_name = 'planning/detail.html'
    context_object_name = 'plan'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['items'] = self.object.items.select_related(
            'nomenclature', 'recommended_supplier'
        ).order_by('-N_i')
        return ctx


@login_required
def run_plan_view(request):
    """Принимает форму с производственной программой, запускает MRP."""
    if request.method == 'POST':
        period_start = request.POST.get('period_start')
        period_end = request.POST.get('period_end')
        program_json = request.POST.get('production_program', '{}')

        try:
            program = json.loads(program_json)
        except json.JSONDecodeError:
            messages.error(request, 'Неверный формат производственной программы')
            return redirect('planning:list')

        plan = PurchasePlan.objects.create(
            period_start=period_start,
            period_end=period_end,
            created_by=request.user,
        )
        task = run_mrp.delay(plan.id, program)
        plan.celery_task_id = task.id
        plan.save(update_fields=['celery_task_id'])

        messages.success(request, f'MRP-расчёт запущен (задача {task.id})')
        return redirect('planning:detail', pk=plan.pk)

    from apps.nomenclature.models import Nomenclature
    nomenclatures = Nomenclature.objects.filter(is_active=True).order_by("group", "code")
    return render(request, 'planning/run.html', {'nomenclatures': nomenclatures})


@login_required
def task_status_view(request, task_id):
    """AJAX-эндпоинт: возвращает статус Celery-задачи."""
    result = AsyncResult(task_id)
    return JsonResponse({
        'task_id': task_id,
        'status': result.status,
        'result': result.result if result.ready() else None,
    })
