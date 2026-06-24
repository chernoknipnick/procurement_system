"""
Сериализаторы — контракт обмена с 1С.

ВХОДЯЩИЕ (1С → Django): схемы приёма мастер-данных. Идемпотентны по external_ref.
ИСХОДЯЩИЕ (Django → 1С): схемы выгрузки результатов расчётов.

Имена полей в JSON намеренно простые (snake_case), чтобы их было удобно
формировать в 1С через ЗаписатьJSON / реквизиты объектов.
"""
from rest_framework import serializers


# ============================ ВХОДЯЩИЕ (приём из 1С) ========================

class InNomenclatureSerializer(serializers.Serializer):
    """Позиция номенклатуры из 1С."""
    external_ref = serializers.CharField(max_length=128)        # GUID 1С
    code = serializers.CharField(max_length=50)
    name = serializers.CharField(max_length=500)
    unit = serializers.CharField(max_length=20, default='шт')
    group = serializers.CharField(max_length=20, required=False, allow_blank=True)
    norm_per_unit = serializers.DecimalField(max_digits=12, decimal_places=4,
                                             required=False, default=0)
    min_stock = serializers.DecimalField(max_digits=12, decimal_places=2,
                                         required=False, default=0)
    storage_days = serializers.IntegerField(required=False, default=365)
    description = serializers.CharField(required=False, allow_blank=True, default='')
    is_active = serializers.BooleanField(required=False, default=True)


class InStockRowSerializer(serializers.Serializer):
    """Строка остатка по складу."""
    nomenclature_ref = serializers.CharField(max_length=128)    # GUID номенклатуры 1С
    warehouse_code = serializers.CharField(max_length=50)
    warehouse_name = serializers.CharField(max_length=255, required=False, allow_blank=True,
                                           default='')
    quantity = serializers.DecimalField(max_digits=16, decimal_places=4, default=0)
    reserved = serializers.DecimalField(max_digits=16, decimal_places=4,
                                        required=False, default=0)
    in_transit = serializers.DecimalField(max_digits=16, decimal_places=4,
                                          required=False, default=0)


class InSupplierSerializer(serializers.Serializer):
    """Контрагент-поставщик из 1С."""
    external_ref = serializers.CharField(max_length=128)
    name = serializers.CharField(max_length=500)
    inn = serializers.CharField(max_length=12)
    ogrn = serializers.CharField(max_length=15, required=False, allow_blank=True, default='')
    address = serializers.CharField(required=False, allow_blank=True, default='')
    contacts = serializers.CharField(required=False, allow_blank=True, default='')
    status = serializers.ChoiceField(choices=['active', 'blocked'],
                                     required=False, default='active')


class InPriceRowSerializer(serializers.Serializer):
    """Цена/условия поставщика по позиции (история поставок/прайс из 1С)."""
    supplier_ref = serializers.CharField(max_length=128)
    nomenclature_ref = serializers.CharField(max_length=128)
    price = serializers.DecimalField(max_digits=14, decimal_places=2)
    min_batch = serializers.DecimalField(max_digits=12, decimal_places=2,
                                         required=False, default=1)
    lead_time_days = serializers.IntegerField(default=30)
    max_qty = serializers.DecimalField(max_digits=12, decimal_places=2,
                                       required=False, allow_null=True, default=None)


class InRequestItemSerializer(serializers.Serializer):
    """Позиция заявки, созданной в 1С."""
    nomenclature_ref = serializers.CharField(max_length=128, required=False, allow_blank=True, default='')
    nomenclature_code = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    qty = serializers.DecimalField(max_digits=14, decimal_places=4)
    price = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=0)
    supplier_ref = serializers.CharField(max_length=128, required=False, allow_blank=True, default='')
    lead_time_days = serializers.IntegerField(required=False, default=0)


class InRequestSerializer(serializers.Serializer):
    """Заявка на закупку, созданная в 1С (документ ЗаявкаНаЗакупку)."""
    external_ref = serializers.CharField(max_length=128)         # GUID документа 1С
    number = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    items = InRequestItemSerializer(many=True)


class BatchSerializer(serializers.Serializer):
    """Обёртка пакетной загрузки: {'items': [...]}.

    Используется для всех входящих сущностей, чтобы 1С могла слать
    как одиночные записи, так и пачки за один HTTP-вызов.
    """
    items = serializers.ListField(child=serializers.DictField(), allow_empty=True)


# ============================ ИСХОДЯЩИЕ (выгрузка в 1С) =====================

class OutRequestItemSerializer(serializers.Serializer):
    nomenclature_ref = serializers.CharField(allow_blank=True)
    nomenclature_code = serializers.CharField()
    nomenclature_name = serializers.CharField()
    qty = serializers.DecimalField(max_digits=14, decimal_places=4)
    price = serializers.DecimalField(max_digits=14, decimal_places=2)
    line_total = serializers.DecimalField(max_digits=18, decimal_places=2)
    supplier_ref = serializers.CharField(allow_blank=True)
    supplier_name = serializers.CharField(allow_blank=True)
    lead_time_days = serializers.IntegerField()


class OutRequestSerializer(serializers.Serializer):
    """Заявка на закупку для выгрузки в 1С (Заказ поставщику / Заявка на расход)."""
    local_id = serializers.IntegerField()
    number = serializers.CharField()
    date = serializers.DateTimeField()
    status = serializers.CharField()
    initiator = serializers.CharField()
    approver = serializers.CharField(allow_blank=True)
    plan_ref = serializers.CharField(allow_blank=True)
    total_amount = serializers.DecimalField(max_digits=18, decimal_places=2)
    items = OutRequestItemSerializer(many=True)


class OutPlanItemSerializer(serializers.Serializer):
    nomenclature_ref = serializers.CharField(allow_blank=True)
    nomenclature_code = serializers.CharField()
    nomenclature_name = serializers.CharField()
    gross_requirement = serializers.DecimalField(max_digits=14, decimal_places=4)
    stock = serializers.DecimalField(max_digits=14, decimal_places=4)
    open_orders = serializers.DecimalField(max_digits=14, decimal_places=4)
    net_requirement = serializers.DecimalField(max_digits=14, decimal_places=4)
    safety_stock = serializers.DecimalField(max_digits=14, decimal_places=4)
    reorder_point = serializers.DecimalField(max_digits=14, decimal_places=4)
    qty_to_order = serializers.DecimalField(max_digits=14, decimal_places=4)
    order_date = serializers.DateField(allow_null=True)
    supplier_ref = serializers.CharField(allow_blank=True)
    supplier_name = serializers.CharField(allow_blank=True)


class OutPlanSerializer(serializers.Serializer):
    """План закупок (MRP) для выгрузки в 1С."""
    local_id = serializers.IntegerField()
    period_start = serializers.DateField()
    period_end = serializers.DateField()
    status = serializers.CharField()
    created_by = serializers.CharField(allow_blank=True)
    created_at = serializers.DateTimeField()
    items = OutPlanItemSerializer(many=True)


class OutForecastPointSerializer(serializers.Serializer):
    ds = serializers.CharField()
    value = serializers.IntegerField()


class OutForecastSerializer(serializers.Serializer):
    """Прогноз потребности (Holt-Winters) для выгрузки в 1С."""
    local_id = serializers.IntegerField()
    nomenclature_ref = serializers.CharField(allow_blank=True)
    nomenclature_code = serializers.CharField()
    nomenclature_name = serializers.CharField()
    horizon_months = serializers.IntegerField()
    forecast = OutForecastPointSerializer(many=True)
    ci_lower = OutForecastPointSerializer(many=True)
    ci_upper = OutForecastPointSerializer(many=True)
    mape = serializers.CharField(allow_null=True)
    model_used = serializers.CharField(allow_blank=True)
    calculated_at = serializers.DateTimeField()
