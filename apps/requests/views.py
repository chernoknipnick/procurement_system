from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView, DetailView
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib import messages
from django.db import transaction

from .models import PurchaseRequest, PurchaseRequestItem, RequestStatusLog
from apps.planning.models import PurchasePlan, PurchasePlanItem
from apps.users.mixins import user_has_role


class RequestListView(LoginRequiredMixin, ListView):
    model = PurchaseRequest
    template_name = 'requests/list.html'
    context_object_name = 'requests'
    paginate_by = 20

    def get_queryset(self):
        qs = super().get_queryset().select_related('initiator', 'approver')
        status = self.request.GET.get('status', '')
        if status:
            qs = qs.filter(status=status)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['status_choices'] = PurchaseRequest.STATUS_CHOICES
        ctx['selected_status'] = self.request.GET.get('status', '')
        return ctx


class RequestDetailView(LoginRequiredMixin, DetailView):
    model = PurchaseRequest
    template_name = 'requests/detail.html'
    context_object_name = 'req'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['items'] = self.object.items.select_related('nomenclature', 'supplier')
        ctx['log'] = self.object.status_log.select_related('user').order_by('created_at')
        ctx['can_approve_finance'] = user_has_role(
            self.request.user, 'financier', 'head', 'admin'
        )
        ctx['can_approve_head'] = user_has_role(
            self.request.user, 'head', 'admin'
        )
        return ctx


@login_required
def create_from_plan_view(request, plan_id):
    """Формирует черновик заявки из результатов MRP-плана."""
    plan = get_object_or_404(PurchasePlan, pk=plan_id, status=PurchasePlan.STATUS_CALCULATED)

    with transaction.atomic():
        req = PurchaseRequest.objects.create(
            plan=plan,
            initiator=request.user,
            status=PurchaseRequest.STATUS_DRAFT,
        )
        items = PurchasePlanItem.objects.filter(
            plan=plan, qty_to_order__gt=0
        ).select_related('nomenclature', 'recommended_supplier')

        for item in items:
            price = 0
            lead_time = 30
            if item.recommended_supplier:
                sn = item.recommended_supplier.nomenclatures.filter(
                    nomenclature=item.nomenclature
                ).first()
                if sn:
                    price = sn.price
                    lead_time = sn.lead_time_days

            PurchaseRequestItem.objects.create(
                request=req,
                nomenclature=item.nomenclature,
                qty=item.qty_to_order,
                supplier=item.recommended_supplier,
                price=price,
                lead_time_days=lead_time,
            )

        RequestStatusLog.objects.create(
            request=req,
            user=request.user,
            old_status='',
            new_status=PurchaseRequest.STATUS_DRAFT,
            comment='Заявка сформирована автоматически из MRP-плана',
        )

    messages.success(request, f'Заявка №{req.pk} создана из плана.')
    return redirect('requests:detail', pk=req.pk)


@login_required
def submit_request_view(request, pk):
    """Снабженец отправляет заявку на согласование финансисту."""
    req = get_object_or_404(PurchaseRequest, pk=pk, initiator=request.user,
                             status=PurchaseRequest.STATUS_DRAFT)
    _change_status(req, PurchaseRequest.STATUS_PENDING_FINANCE, request.user,
                   'Отправлена на согласование финансисту')
    messages.success(request, 'Заявка отправлена на согласование.')
    return redirect('requests:detail', pk=pk)


@login_required
def approve_finance_view(request, pk):
    """Финансист согласует заявку."""
    if not user_has_role(request.user, 'financier', 'head', 'admin'):
        messages.error(request, 'Недостаточно прав.')
        return redirect('requests:detail', pk=pk)
    req = get_object_or_404(PurchaseRequest, pk=pk,
                             status=PurchaseRequest.STATUS_PENDING_FINANCE)
    _change_status(req, PurchaseRequest.STATUS_PENDING_HEAD, request.user,
                   'Бюджет согласован, передано руководителю ОМТС')
    messages.success(request, 'Заявка передана на утверждение руководителю.')
    return redirect('requests:detail', pk=pk)


@login_required
def approve_head_view(request, pk):
    """Руководитель ОМТС утверждает заявку."""
    if not user_has_role(request.user, 'head', 'admin'):
        messages.error(request, 'Недостаточно прав.')
        return redirect('requests:detail', pk=pk)
    req = get_object_or_404(PurchaseRequest, pk=pk,
                             status=PurchaseRequest.STATUS_PENDING_HEAD)
    req.approver = request.user
    req.save(update_fields=['approver'])
    _change_status(req, PurchaseRequest.STATUS_APPROVED, request.user, 'Заявка утверждена')
    messages.success(request, 'Заявка утверждена.')
    return redirect('requests:detail', pk=pk)


@login_required
def reject_request_view(request, pk):
    """Отклонение заявки с указанием причины."""
    req = get_object_or_404(
        PurchaseRequest, pk=pk,
        status__in=[PurchaseRequest.STATUS_PENDING_FINANCE,
                    PurchaseRequest.STATUS_PENDING_HEAD]
    )
    if not user_has_role(request.user, 'financier', 'head', 'admin'):
        messages.error(request, 'Недостаточно прав.')
        return redirect('requests:detail', pk=pk)

    if request.method == 'POST':
        reason = request.POST.get('reason', '').strip()
        if not reason:
            messages.error(request, 'Укажите причину отклонения.')
            return redirect('requests:detail', pk=pk)
        req.reject_reason = reason
        req.save(update_fields=['reject_reason'])
        _change_status(req, PurchaseRequest.STATUS_REJECTED, request.user, reason)
        messages.warning(request, 'Заявка отклонена.')
        return redirect('requests:detail', pk=pk)

    return render(request, 'requests/reject_modal.html', {'req': req})


def _change_status(req: PurchaseRequest, new_status: str, user, comment: str = ''):
    old_status = req.status
    req.status = new_status
    req.save(update_fields=['status', 'updated_at'])
    RequestStatusLog.objects.create(
        request=req,
        user=user,
        old_status=old_status,
        new_status=new_status,
        comment=comment,
    )
    # Выгрузка в 1С при утверждении — после успешного коммита транзакции.
    if new_status == PurchaseRequest.STATUS_APPROVED:
        from django.db import transaction
        from apps.integration.tasks import enqueue_request_to_1c
        transaction.on_commit(lambda: enqueue_request_to_1c.delay(req.pk))
