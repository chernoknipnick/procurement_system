from django.contrib import admin
from .models import PurchaseRequest, PurchaseRequestItem, RequestStatusLog


class ItemInline(admin.TabularInline):
    model = PurchaseRequestItem
    extra = 0


class LogInline(admin.TabularInline):
    model = RequestStatusLog
    extra = 0
    readonly_fields = ('user', 'old_status', 'new_status', 'comment', 'created_at')


@admin.register(PurchaseRequest)
class PurchaseRequestAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'status', 'initiator', 'created_at')
    list_filter = ('status',)
    inlines = [ItemInline, LogInline]
