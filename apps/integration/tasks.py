"""
Celery-задачи обмена с 1С.

  process_outbox       — забирает PENDING-сообщения из OutboxMessage и шлёт в 1С;
                         регламентное задание (например, каждые 1–2 минуты).
  enqueue_request_to_1c — кладёт заявку в outbox (вызывается при утверждении).
"""
import logging

from celery import shared_task
from django.utils import timezone

from .client import OneCClient, OneCError
from .models import OutboxMessage, SyncLog, SyncDirection, SyncStatus
from . import services

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5

# operation -> метод клиента
_DISPATCH = {
    'request': 'push_request',
    'plan': 'push_plan',
    'forecast': 'push_forecast',
    'attachment': 'push_attachment',
}


@shared_task(name='integration.enqueue_request_to_1c')
def enqueue_request_to_1c(request_id: int):
    """Поставить утверждённую заявку в очередь на выгрузку в 1С."""
    from apps.requests.models import PurchaseRequest
    req = PurchaseRequest.objects.filter(pk=request_id).first()
    if not req:
        logger.warning('enqueue_request_to_1c: заявка %s не найдена', request_id)
        return
    payload = services.build_request_payload(req)
    OutboxMessage.objects.create(
        entity='request', operation='request',
        local_id=str(req.pk), payload=payload,
    )
    logger.info('Заявка %s поставлена в очередь выгрузки в 1С', request_id)


@shared_task(name='integration.enqueue_plan_to_1c')
def enqueue_plan_to_1c(plan_id: int):
    """Поставить утверждённый план закупок в очередь на выгрузку в 1С."""
    from apps.planning.models import PurchasePlan
    plan = PurchasePlan.objects.filter(pk=plan_id).first()
    if not plan:
        logger.warning('enqueue_plan_to_1c: план %s не найден', plan_id)
        return
    payload = services.build_plan_payload(plan)
    OutboxMessage.objects.create(
        entity='plan', operation='plan',
        local_id=str(plan.pk), payload=payload,
    )
    logger.info('План %s поставлен в очередь выгрузки в 1С', plan_id)


@shared_task(name='integration.enqueue_forecast_to_1c')
def enqueue_forecast_to_1c(forecast_id: int):
    """Поставить рассчитанный прогноз в очередь на выгрузку в 1С."""
    from apps.forecasting.models import ForecastResult
    forecast = ForecastResult.objects.filter(pk=forecast_id).first()
    if not forecast:
        logger.warning('enqueue_forecast_to_1c: прогноз %s не найден', forecast_id)
        return
    payload = services.build_forecast_payload(forecast)
    OutboxMessage.objects.create(
        entity='forecast', operation='forecast',
        local_id=str(forecast.pk), payload=payload,
    )
    logger.info('Прогноз %s поставлен в очередь выгрузки в 1С', forecast_id)


@shared_task(name='integration.process_outbox')
def process_outbox(batch_size: int = 50):
    """Отправить ожидающие сообщения из outbox в 1С."""
    client = OneCClient()
    if not client.configured:
        logger.info('process_outbox: ONEC_BASE_URL не задан, пропуск')
        return {'sent': 0, 'failed': 0, 'skipped': 'not_configured'}

    pending = (OutboxMessage.objects
               .filter(status=OutboxMessage.STATUS_PENDING)
               .order_by('created_at')[:batch_size])
    sent = failed = 0
    for msg in pending:
        method_name = _DISPATCH.get(msg.operation)
        if not method_name:
            msg.status = OutboxMessage.STATUS_FAILED
            msg.last_error = f'Неизвестная операция: {msg.operation}'
            msg.save(update_fields=['status', 'last_error'])
            continue
        try:
            resp = getattr(client, method_name)(msg.payload)
            msg.status = OutboxMessage.STATUS_SENT
            msg.external_ref = (resp or {}).get('ref', '')
            msg.sent_at = timezone.now()
            msg.attempts += 1
            msg.save(update_fields=['status', 'external_ref', 'sent_at', 'attempts'])
            SyncLog.objects.create(
                direction=SyncDirection.OUTBOUND, entity=msg.entity,
                external_ref=msg.external_ref, local_id=msg.local_id,
                status=SyncStatus.OK, payload=resp or {},
            )
            sent += 1
        except OneCError as exc:
            msg.attempts += 1
            msg.last_error = str(exc)
            if msg.attempts >= MAX_ATTEMPTS:
                msg.status = OutboxMessage.STATUS_FAILED
            msg.save(update_fields=['attempts', 'last_error', 'status'])
            SyncLog.objects.create(
                direction=SyncDirection.OUTBOUND, entity=msg.entity,
                local_id=msg.local_id, status=SyncStatus.ERROR, message=str(exc),
            )
            failed += 1
    logger.info('process_outbox: отправлено %d, ошибок %d', sent, failed)
    return {'sent': sent, 'failed': failed}
