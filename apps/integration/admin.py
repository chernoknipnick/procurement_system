from django.contrib import admin
from .models import StockBalance, SyncLog, OutboxMessage


@admin.register(StockBalance)
class StockBalanceAdmin(admin.ModelAdmin):
    list_display = ('nomenclature', 'warehouse_code', 'warehouse_name',
                    'quantity', 'reserved', 'in_transit', 'synced_at')
    search_fields = ('nomenclature__code', 'nomenclature__name', 'warehouse_code')
    list_filter = ('warehouse_code',)


@admin.register(SyncLog)
class SyncLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'direction', 'entity', 'external_ref',
                    'local_id', 'status')
    list_filter = ('direction', 'entity', 'status')
    search_fields = ('external_ref', 'local_id', 'message')
    readonly_fields = [f.name for f in SyncLog._meta.fields]
    date_hierarchy = 'created_at'


@admin.register(OutboxMessage)
class OutboxMessageAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'entity', 'operation', 'local_id',
                    'status', 'attempts', 'sent_at')
    list_filter = ('status', 'entity', 'operation')
    search_fields = ('local_id', 'external_ref', 'last_error')
    actions = ['retry_failed']

    @admin.action(description='Повторить отправку (вернуть в очередь)')
    def retry_failed(self, request, queryset):
        n = queryset.update(status=OutboxMessage.STATUS_PENDING, attempts=0, last_error='')
        self.message_user(request, f'Возвращено в очередь: {n}')
