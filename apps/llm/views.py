import json
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView
from django.shortcuts import render, get_object_or_404, redirect
from django.http import FileResponse, Http404, JsonResponse
from django.contrib import messages
from django.conf import settings
from pathlib import Path
from celery.result import AsyncResult

from apps.nomenclature.models import Nomenclature
from apps.planning.models import PurchasePlan, PurchasePlanItem
from apps.suppliers.models import SupplierNomenclature
from .models import GeneratedDocument
from .tasks import generate_tz


class DocumentListView(LoginRequiredMixin, ListView):
    model = GeneratedDocument
    template_name = 'llm/list.html'
    context_object_name = 'documents'
    paginate_by = 20

    def get_queryset(self):
        return super().get_queryset().select_related('nomenclature', 'created_by')


@login_required
def generate_view(request):
    """Форма генерации ТЗ — с возможностью подтянуть данные из плана."""
    nomenclatures = Nomenclature.objects.filter(is_active=True).order_by('group', 'code')
    plans = PurchasePlan.objects.filter(
        status='calculated'
    ).prefetch_related('items__nomenclature').order_by('-created_at')[:20]

    if request.method == 'POST':
        nom_id   = request.POST.get('nomenclature_id')
        plan_item_id = request.POST.get('plan_item_id') or None

        nomenclature = get_object_or_404(Nomenclature, pk=nom_id)

        doc = GeneratedDocument.objects.create(
            nomenclature    = nomenclature,
            qty             = request.POST.get('qty') or 1,
            unit            = request.POST.get('unit') or nomenclature.unit,
            lead_time       = request.POST.get('lead_time') or 30,
            delivery_place  = request.POST.get('delivery_place') or 'Склад предприятия',
            supplier_name   = request.POST.get('supplier_name') or '',
            price           = request.POST.get('price') or None,
            gost_requirements   = request.POST.get('gost_requirements') or '',
            special_requirements= request.POST.get('special_requirements') or '',
            plan_item_id    = plan_item_id,
            created_by      = request.user,
            status          = GeneratedDocument.STATUS_PENDING,
        )
        task = generate_tz.delay(doc.pk)
        doc.celery_task_id = task.id
        doc.save(update_fields=['celery_task_id'])

        return redirect('llm:detail', pk=doc.pk)

    # Если передан plan_item_id — предзаполняем форму
    prefill = {}
    plan_item_id = request.GET.get('plan_item_id')
    if plan_item_id:
        try:
            pi = PurchasePlanItem.objects.select_related(
                'nomenclature', 'recommended_supplier'
            ).get(pk=plan_item_id)
            prefill['nomenclature_id'] = pi.nomenclature_id
            prefill['nomenclature_name'] = f'{pi.nomenclature.code} — {pi.nomenclature.name}'
            prefill['qty'] = float(pi.qty_to_order)
            prefill['unit'] = pi.nomenclature.unit
            prefill['lead_time'] = 30
            prefill['plan_item_id'] = pi.pk
            if pi.recommended_supplier:
                prefill['supplier_name'] = pi.recommended_supplier.name
                sn = SupplierNomenclature.objects.filter(
                    supplier=pi.recommended_supplier,
                    nomenclature=pi.nomenclature
                ).first()
                if sn:
                    prefill['price'] = float(sn.price)
                    prefill['lead_time'] = sn.lead_time_days
        except PurchasePlanItem.DoesNotExist:
            pass

    return render(request, 'llm/generate.html', {
        'nomenclatures': nomenclatures,
        'plans': plans,
        'prefill': prefill,
    })


@login_required
def generate_for_plan_view(request, plan_id):
    """Запустить генерацию ТЗ сразу по всем позициям плана, требующим заказа."""
    plan = get_object_or_404(PurchasePlan, pk=plan_id)
    items = (plan.items.filter(qty_to_order__gt=0)
             .select_related('nomenclature', 'recommended_supplier'))

    created = 0
    for pi in items:
        sn = None
        if pi.recommended_supplier:
            sn = SupplierNomenclature.objects.filter(
                supplier=pi.recommended_supplier, nomenclature=pi.nomenclature
            ).first()
        doc = GeneratedDocument.objects.create(
            nomenclature=pi.nomenclature,
            qty=pi.qty_to_order,
            unit=pi.nomenclature.unit,
            lead_time=sn.lead_time_days if sn else 30,
            delivery_place='Склад предприятия',
            supplier_name=pi.recommended_supplier.name if pi.recommended_supplier else '',
            price=sn.price if sn else None,
            plan_item=pi,
            created_by=request.user,
            status=GeneratedDocument.STATUS_PENDING,
        )
        task = generate_tz.delay(doc.pk)
        doc.celery_task_id = task.id
        doc.save(update_fields=['celery_task_id'])
        created += 1

    if created:
        messages.success(request, f'Запущена генерация ТЗ для {created} позиций плана №{plan.pk}.')
    else:
        messages.warning(request, 'В этом плане нет позиций к заказу — нечего генерировать.')
    return redirect('llm:list')


@login_required
def get_plan_items_view(request):
    """AJAX — возвращает позиции плана для выбора в форме."""
    plan_id = request.GET.get('plan_id')
    if not plan_id:
        return JsonResponse({'items': []})
    items = PurchasePlanItem.objects.filter(
        plan_id=plan_id, qty_to_order__gt=0
    ).select_related('nomenclature', 'recommended_supplier')
    data = [{
        'id': i.pk,
        'code': i.nomenclature.code,
        'name': i.nomenclature.name,
        'unit': i.nomenclature.unit,
        'qty': float(i.qty_to_order),
        'nomenclature_id': i.nomenclature_id,
        'supplier': i.recommended_supplier.name if i.recommended_supplier else '',
    } for i in items]
    return JsonResponse({'items': data})


@login_required
def get_nomenclature_info_view(request):
    """AJAX — возвращает данные номенклатуры + лучшего поставщика."""
    nom_id = request.GET.get('nomenclature_id')
    if not nom_id:
        return JsonResponse({})
    try:
        nom = Nomenclature.objects.get(pk=nom_id)
        best_sn = SupplierNomenclature.objects.filter(
            nomenclature=nom, supplier__status='active'
        ).select_related('supplier__score').order_by('-supplier__score__f_score').first()
        return JsonResponse({
            'unit': nom.unit,
            'description': nom.description,
            'supplier_name': best_sn.supplier.name if best_sn else '',
            'price': float(best_sn.price) if best_sn else '',
            'lead_time': best_sn.lead_time_days if best_sn else 30,
        })
    except Nomenclature.DoesNotExist:
        return JsonResponse({})


@login_required
def document_detail_view(request, pk):
    doc = get_object_or_404(
        GeneratedDocument.objects.select_related('nomenclature', 'created_by'),
        pk=pk
    )
    if request.method == 'POST':
        doc.generated_text = request.POST.get('generated_text', doc.generated_text)
        doc.save(update_fields=['generated_text'])
        from .tasks import _save_docx
        doc.docx_filename = _save_docx(doc)
        doc.save(update_fields=['docx_filename'])
        messages.success(request, 'Текст ТЗ сохранён, DOCX пересформирован.')
        return redirect('llm:detail', pk=pk)
    return render(request, 'llm/detail.html', {'doc': doc})


@login_required
def task_status_view(request, task_id):
    result = AsyncResult(task_id)
    return JsonResponse({
        'status': result.status,
        'result': result.result if result.ready() else None,
    })


@login_required
def download_docx_view(request, pk):
    doc = get_object_or_404(GeneratedDocument, pk=pk)
    if not doc.docx_filename:
        raise Http404('Файл ещё не сформирован')
    filepath = Path(settings.MEDIA_ROOT) / doc.docx_filename
    if not filepath.exists():
        raise Http404('Файл не найден')
    return FileResponse(
        open(filepath, 'rb'),
        as_attachment=True,
        filename=filepath.name,
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    )
