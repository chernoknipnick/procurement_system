"""
Сервисный слой обмена: приём (upsert) и сборка исходящих сообщений.

Вся бизнес-логика синхронизации — здесь, чтобы вьюхи и Celery-задачи
оставались тонкими. Каждая операция логируется в SyncLog.
"""
import logging

from django.db import transaction
from django.utils import timezone

from apps.nomenclature.models import Nomenclature
from apps.suppliers.models import Supplier, SupplierNomenclature
from .models import StockBalance, SyncLog, SyncDirection, SyncStatus

REQUEST_STATUS_FROM_1C = 'pending_finance'

logger = logging.getLogger(__name__)


def _log(direction, entity, ref, status, message='', local_id='', payload=None):
    SyncLog.objects.create(
        direction=direction, entity=entity, external_ref=ref or '',
        local_id=str(local_id or ''), status=status, message=message or '',
        payload=payload or {},
    )


# --- group: маппинг строкового кода группы 1С на choices Django -------------
_GROUP_MAP = {
    'raw': 'raw', 'component': 'component', 'consumable': 'consumable',
    'equipment': 'equipment', 'other': 'other',
}


@transaction.atomic
def upsert_nomenclature(rows):
    """Принять номенклатуру из 1С. Сопоставление по external_1c_ref, затем по code.

    Возвращает {'created': int, 'updated': int, 'errors': int}.
    """
    created = updated = errors = 0
    for row in rows:
        ref = row['external_ref']
        try:
            obj = (Nomenclature.objects.filter(external_1c_ref=ref).first()
                   or Nomenclature.objects.filter(code=row['code']).first())
            is_new = obj is None
            if is_new:
                obj = Nomenclature(code=row['code'])
            obj.external_1c_ref = ref
            obj.code = row['code']
            obj.name = row['name']
            obj.unit = row.get('unit') or 'шт'
            obj.group = _GROUP_MAP.get(row.get('group', ''), obj.group or 'component')
            obj.norm_per_unit = row.get('norm_per_unit', obj.norm_per_unit)
            obj.min_stock = row.get('min_stock', obj.min_stock)
            obj.storage_days = row.get('storage_days', obj.storage_days)
            if row.get('description'):
                obj.description = row['description']
            obj.is_active = row.get('is_active', True)
            obj.synced_at = timezone.now()
            obj.save()
            created += int(is_new)
            updated += int(not is_new)
            _log(SyncDirection.INBOUND, 'nomenclature', ref, SyncStatus.OK,
                 local_id=obj.pk)
        except Exception as exc:
            errors += 1
            logger.exception('Ошибка приёма номенклатуры %s', ref)
            _log(SyncDirection.INBOUND, 'nomenclature', ref, SyncStatus.ERROR,
                 message=str(exc))
    return {'created': created, 'updated': updated, 'errors': errors}


@transaction.atomic
def upsert_stock(rows):
    """Принять остатки по складам из 1С (полная замена по паре номенклатура+склад)."""
    created = updated = errors = 0
    for row in rows:
        ref = row['nomenclature_ref']
        nom = Nomenclature.objects.filter(external_1c_ref=ref).first()
        if not nom:
            errors += 1
            _log(SyncDirection.INBOUND, 'stock', ref, SyncStatus.SKIPPED,
                 message='Номенклатура с таким external_ref не найдена')
            continue
        obj, is_new = StockBalance.objects.update_or_create(
            nomenclature=nom, warehouse_code=row['warehouse_code'],
            defaults={
                'warehouse_name': row.get('warehouse_name', ''),
                'quantity': row.get('quantity', 0),
                'reserved': row.get('reserved', 0),
                'in_transit': row.get('in_transit', 0),
            },
        )
        created += int(is_new)
        updated += int(not is_new)
    if errors == 0:
        _log(SyncDirection.INBOUND, 'stock', '', SyncStatus.OK,
             message=f'Принято строк: {created + updated}')
    return {'created': created, 'updated': updated, 'errors': errors}


@transaction.atomic
def upsert_suppliers(rows):
    """Принять контрагентов из 1С. Сопоставление по external_1c_ref, затем по ИНН."""
    created = updated = errors = 0
    for row in rows:
        ref = row['external_ref']
        try:
            obj = (Supplier.objects.filter(external_1c_ref=ref).first()
                   or Supplier.objects.filter(inn=row['inn']).first())
            is_new = obj is None
            if is_new:
                obj = Supplier(inn=row['inn'])
            obj.external_1c_ref = ref
            obj.name = row['name']
            obj.inn = row['inn']
            obj.ogrn = row.get('ogrn', obj.ogrn)
            if row.get('address'):
                obj.address = row['address']
            if row.get('contacts'):
                obj.contacts = row['contacts']
            obj.status = row.get('status', obj.status or 'active')
            obj.synced_at = timezone.now()
            obj.save()
            created += int(is_new)
            updated += int(not is_new)
            _log(SyncDirection.INBOUND, 'supplier', ref, SyncStatus.OK, local_id=obj.pk)
        except Exception as exc:
            errors += 1
            logger.exception('Ошибка приёма поставщика %s', ref)
            _log(SyncDirection.INBOUND, 'supplier', ref, SyncStatus.ERROR, message=str(exc))
    return {'created': created, 'updated': updated, 'errors': errors}


@transaction.atomic
def upsert_prices(rows):
    """Принять прайс/условия поставщиков (SupplierNomenclature)."""
    created = updated = errors = 0
    for row in rows:
        sup = Supplier.objects.filter(external_1c_ref=row['supplier_ref']).first()
        nom = Nomenclature.objects.filter(external_1c_ref=row['nomenclature_ref']).first()
        if not (sup and nom):
            errors += 1
            _log(SyncDirection.INBOUND, 'price', row.get('supplier_ref', ''),
                 SyncStatus.SKIPPED, message='Поставщик или номенклатура не найдены')
            continue
        _, is_new = SupplierNomenclature.objects.update_or_create(
            supplier=sup, nomenclature=nom,
            defaults={
                'price': row['price'],
                'min_batch': row.get('min_batch', 1),
                'lead_time_days': row.get('lead_time_days', 30),
                'max_qty': row.get('max_qty'),
            },
        )
        created += int(is_new)
        updated += int(not is_new)
    return {'created': created, 'updated': updated, 'errors': errors}


@transaction.atomic
def upsert_requests(rows):
    """Принять заявки на закупку, созданные в 1С. Сопоставление по external_1c_ref.

    Заявка из 1С приходит без инициатора-пользователя Django, поэтому сразу
    ставится в статус 'pending_finance' (как будто уже подана на согласование) —
    это уже совершённый в 1С документ, а не черновик Django.
    """
    from apps.requests.models import PurchaseRequest, PurchaseRequestItem

    created = updated = errors = 0
    for row in rows:
        ref = row['external_ref']
        try:
            req = PurchaseRequest.objects.filter(external_1c_ref=ref).first()
            is_new = req is None
            if is_new:
                req = PurchaseRequest(
                    external_1c_ref=ref,
                    initiator=None,
                    status=REQUEST_STATUS_FROM_1C,
                )
            req.external_1c_number = row.get('number', '') or req.external_1c_number
            req.save()

            req.items.all().delete() if not is_new else None
            for it in row.get('items', []):
                nom = (Nomenclature.objects.filter(external_1c_ref=it.get('nomenclature_ref')).first()
                       or Nomenclature.objects.filter(code=it.get('nomenclature_code')).first())
                if not nom:
                    errors += 1
                    continue
                sup = Supplier.objects.filter(external_1c_ref=it.get('supplier_ref')).first()
                PurchaseRequestItem.objects.create(
                    request=req, nomenclature=nom,
                    qty=it['qty'], price=it.get('price', 0),
                    supplier=sup, lead_time_days=it.get('lead_time_days', 0),
                )

            created += int(is_new)
            updated += int(not is_new)
            _log(SyncDirection.INBOUND, 'request', ref, SyncStatus.OK, local_id=req.pk)
        except Exception as exc:
            errors += 1
            logger.exception('Ошибка приёма заявки %s', ref)
            _log(SyncDirection.INBOUND, 'request', ref, SyncStatus.ERROR, message=str(exc))
    return {'created': created, 'updated': updated, 'errors': errors}


# ============================ Мастер-данные Django → 1С =====================

def build_master_nomenclature_payload():
    """Собрать мастер-данные номенклатуры для выгрузки Django → 1С (полное зеркало)."""
    items = []
    for n in Nomenclature.objects.all():
        items.append({
            'external_ref': n.external_1c_ref or '',
            'code': n.code,
            'name': n.name,
            'unit': n.unit or 'шт',
            'group': n.group or 'component',
            'min_stock': str(n.min_stock),
            'norm_per_unit': str(n.norm_per_unit),
            'is_active': n.is_active,
        })
    return {'items': items}


def build_master_suppliers_payload():
    """Собрать мастер-данные контрагентов для выгрузки Django → 1С (полное зеркало)."""
    items = []
    for s in Supplier.objects.all():
        items.append({
            'external_ref': s.external_1c_ref or '',
            'name': s.name,
            'inn': s.inn,
            'ogrn': s.ogrn or '',
            'address': s.address or '',
            'contacts': s.contacts or '',
        })
    return {'items': items}


@transaction.atomic
def apply_nomenclature_refs(mapping_items):
    """Записать GUID-ы, вернувшиеся из 1С, в external_1c_ref по коду номенклатуры."""
    updated = 0
    for row in mapping_items:
        ref = row.get('ref')
        code = row.get('code')
        if not (ref and code):
            continue
        n = Nomenclature.objects.filter(code=code).first()
        if n and n.external_1c_ref != ref:
            n.external_1c_ref = ref
            n.synced_at = timezone.now()
            n.save(update_fields=['external_1c_ref', 'synced_at'])
            updated += 1
    return updated


@transaction.atomic
def apply_supplier_refs(mapping_items):
    """Записать GUID-ы, вернувшиеся из 1С, в external_1c_ref по ИНН контрагента."""
    updated = 0
    for row in mapping_items:
        ref = row.get('ref')
        inn = row.get('inn')
        if not (ref and inn):
            continue
        s = Supplier.objects.filter(inn=inn).first()
        if s and s.external_1c_ref != ref:
            s.external_1c_ref = ref
            s.synced_at = timezone.now()
            s.save(update_fields=['external_1c_ref', 'synced_at'])
            updated += 1
    return updated


# ============================ Сборка исходящих ==============================

def build_request_payload(req):
    """Собрать JSON утверждённой заявки на закупку для 1С."""
    items = []
    for it in req.items.select_related('nomenclature', 'supplier').all():
        items.append({
            'nomenclature_ref': getattr(it.nomenclature, 'external_1c_ref', '') or '',
            'nomenclature_code': it.nomenclature.code,
            'nomenclature_name': it.nomenclature.name,
            'qty': str(it.qty),
            'price': str(it.price),
            'line_total': str(it.line_total()),
            'supplier_ref': getattr(it.supplier, 'external_1c_ref', '') or '' if it.supplier else '',
            'supplier_name': it.supplier.name if it.supplier else '',
            'lead_time_days': it.lead_time_days,
        })
    return {
        'local_id': req.pk,
        'number': f'RES-{req.created_at:%Y}-{req.pk:03d}',
        'date': req.created_at.isoformat(),
        'status': req.status,
        'initiator': req.initiator.get_full_name() if req.initiator else '',
        'approver': req.approver.get_full_name() if req.approver else '',
        'plan_ref': getattr(req.plan, 'external_1c_ref', '') or '' if req.plan else '',
        'total_amount': str(req.total_amount()),
        'items': items,
    }


def build_plan_payload(plan):
    """Собрать JSON утверждённого плана закупок (MRP) для 1С."""
    items = []
    for it in plan.items.select_related('nomenclature', 'recommended_supplier').all():
        items.append({
            'nomenclature_ref': getattr(it.nomenclature, 'external_1c_ref', '') or '',
            'nomenclature_code': it.nomenclature.code,
            'nomenclature_name': it.nomenclature.name,
            'gross_requirement': str(it.D_i),
            'stock': str(it.S_i),
            'open_orders': str(it.O_i),
            'net_requirement': str(it.N_i),
            'safety_stock': str(it.SS_i),
            'reorder_point': str(it.ROP_i),
            'qty_to_order': str(it.qty_to_order),
            'order_date': it.order_date.isoformat() if it.order_date else None,
            'supplier_ref': getattr(it.recommended_supplier, 'external_1c_ref', '') or '' if it.recommended_supplier else '',
            'supplier_name': it.recommended_supplier.name if it.recommended_supplier else '',
        })
    return {
        'local_id': plan.pk,
        'period_start': plan.period_start.isoformat(),
        'period_end': plan.period_end.isoformat(),
        'status': plan.status,
        'created_by': plan.created_by.get_full_name() if plan.created_by else '',
        'created_at': plan.created_at.isoformat(),
        'items': items,
    }


def build_forecast_payload(forecast):
    """Собрать JSON прогноза потребности для 1С (регистр сведений)."""
    return {
        'local_id': forecast.pk,
        'nomenclature_ref': getattr(forecast.nomenclature, 'external_1c_ref', '') or '',
        'nomenclature_code': forecast.nomenclature.code,
        'nomenclature_name': forecast.nomenclature.name,
        'horizon_months': forecast.horizon_months,
        'forecast': forecast.forecast_json,
        'ci_lower': forecast.ci_lower_json,
        'ci_upper': forecast.ci_upper_json,
        'mape': str(forecast.mape) if forecast.mape is not None else None,
        'model_used': forecast.model_used,
        'calculated_at': forecast.calculated_at.isoformat(),
    }
