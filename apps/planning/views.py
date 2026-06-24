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
        from django.db.models import Count
        from apps.requests.models import PurchaseRequest, PurchaseRequestItem
        from apps.forecasting.models import ForecastResult

        ctx = super().get_context_data(**kwargs)
        items = list(self.object.items.select_related(
            'nomenclature', 'recommended_supplier'
        ).order_by('-N_i'))
        nom_ids = [it.nomenclature_id for it in items]

        order_counts = dict(
            PurchaseRequestItem.objects
            .filter(nomenclature_id__in=nom_ids)
            .exclude(request__status__in=[PurchaseRequest.STATUS_DRAFT,
                                           PurchaseRequest.STATUS_REJECTED])
            .values('nomenclature_id')
            .annotate(c=Count('id'))
            .values_list('nomenclature_id', 'c')
        )

        # Последний (по дате расчёта) прогноз с непустым forecast_json на позицию.
        latest_forecast = {}
        for fr in (ForecastResult.objects
                   .filter(nomenclature_id__in=nom_ids)
                   .exclude(forecast_json=[])
                   .order_by('nomenclature_id', '-calculated_at')):
            latest_forecast.setdefault(fr.nomenclature_id, fr)

        for it in items:
            it.order_count = order_counts.get(it.nomenclature_id, 0)
            fr = latest_forecast.get(it.nomenclature_id)
            it.expected_demand = fr.forecast_json[0]['value'] if fr and fr.forecast_json else None

        ctx['items'] = items
        return ctx


@login_required
def run_plan_view(request):
    """Принимает форму с производственной программой, запускает MRP."""
    if request.method == 'POST':
        period_start = request.POST.get('period_start')
        period_end = request.POST.get('period_end')
        program_json = request.POST.get('production_program', '{}')

        # Бюджет закупки B (ограничение 4.11) — необязательный
        budget_raw = (request.POST.get('budget') or '').replace(' ', '').replace(',', '.')
        try:
            budget = float(budget_raw) if budget_raw else None
        except ValueError:
            budget = None

        try:
            program = json.loads(program_json)
        except json.JSONDecodeError:
            messages.error(request, 'Неверный формат производственной программы')
            return redirect('planning:list')

        plan = PurchasePlan.objects.create(
            period_start=period_start,
            period_end=period_end,
            created_by=request.user,
            budget=budget,
        )
        task = run_mrp.delay(plan.id, program, budget=budget)
        plan.celery_task_id = task.id
        plan.save(update_fields=['celery_task_id'])

        messages.success(request, f'MRP-расчёт запущен (задача {task.id})')
        return redirect('planning:detail', pk=plan.pk)

    from apps.nomenclature.models import Nomenclature
    nomenclatures = Nomenclature.objects.filter(is_active=True).order_by("group", "code")
    return render(request, 'planning/run.html', {'nomenclatures': nomenclatures})


@login_required
def export_plan_excel_view(request, pk):
    """Выгрузка плана закупок в Excel (.xlsx)."""
    from django.http import HttpResponse
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill
    from openpyxl.utils import get_column_letter

    plan = get_object_or_404(PurchasePlan, pk=pk)
    items = plan.items.select_related('nomenclature', 'recommended_supplier').order_by('-N_i')

    wb = Workbook()
    ws = wb.active
    ws.title = f'План {plan.pk}'

    header_font = Font(bold=True, color='FFFFFF')
    header_fill = PatternFill('solid', fgColor='343A40')

    # Шапка документа
    ws['A1'] = f'План закупок №{plan.pk}'
    ws['A1'].font = Font(bold=True, size=14)
    ws['A2'] = f'Период: {plan.period_start} — {plan.period_end} · Статус: {plan.get_status_display()}'
    ws['A3'] = f'Создан: {plan.created_at:%d.%m.%Y %H:%M}'

    columns = ['Код', 'Наименование', 'Ед.', 'Валовая потреб. D_i', 'Запас S_i',
               'Открытые O_i', 'Чистая потреб. N_i', 'Страх. запас SS_i',
               'Точка заказа ROP_i', 'К заказу', 'Дата заказа', 'Поставщик']
    header_row = 5
    for col, title in enumerate(columns, start=1):
        c = ws.cell(row=header_row, column=col, value=title)
        c.font = header_font
        c.fill = header_fill
        c.alignment = Alignment(horizontal='center', wrap_text=True)

    r = header_row + 1
    for it in items:
        ws.cell(row=r, column=1, value=it.nomenclature.code)
        ws.cell(row=r, column=2, value=it.nomenclature.name)
        ws.cell(row=r, column=3, value=it.nomenclature.unit)
        ws.cell(row=r, column=4, value=float(it.D_i))
        ws.cell(row=r, column=5, value=float(it.S_i))
        ws.cell(row=r, column=6, value=float(it.O_i))
        ws.cell(row=r, column=7, value=float(it.N_i))
        ws.cell(row=r, column=8, value=float(it.SS_i))
        ws.cell(row=r, column=9, value=float(it.ROP_i))
        ws.cell(row=r, column=10, value=float(it.qty_to_order))
        ws.cell(row=r, column=11, value=it.order_date.strftime('%d.%m.%Y') if it.order_date else '')
        ws.cell(row=r, column=12,
                value=it.recommended_supplier.name if it.recommended_supplier else '')
        r += 1

    # Ширины колонок
    widths = [12, 34, 6, 14, 12, 12, 14, 14, 14, 12, 13, 30]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)

    resp = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename=plan_{plan.pk}.xlsx'
    wb.save(resp)
    return resp


@login_required
def approve_plan_view(request, pk):
    """Утвердить рассчитанный план закупок и поставить его в очередь выгрузки в 1С."""
    plan = get_object_or_404(PurchasePlan, pk=pk, status=PurchasePlan.STATUS_CALCULATED)

    from django.db import transaction
    from apps.integration.tasks import enqueue_plan_to_1c

    plan.status = PurchasePlan.STATUS_APPROVED
    plan.save(update_fields=['status'])
    transaction.on_commit(lambda: enqueue_plan_to_1c.delay(plan.pk))

    messages.success(request, f'План №{plan.pk} утверждён и поставлен в очередь выгрузки в 1С.')
    return redirect('planning:detail', pk=plan.pk)


@login_required
def task_status_view(request, task_id):
    """AJAX-эндпоинт: возвращает статус Celery-задачи."""
    result = AsyncResult(task_id)
    return JsonResponse({
        'task_id': task_id,
        'status': result.status,
        'result': result.result if result.ready() else None,
    })
