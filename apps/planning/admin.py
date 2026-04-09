from django.contrib import admin
from .models import PurchasePlan, PurchasePlanItem


class PurchasePlanItemInline(admin.TabularInline):
    model = PurchasePlanItem
    extra = 0
    readonly_fields = ('N_i', 'SS_i', 'ROP_i', 'qty_to_order', 'order_date', 'recommended_supplier')


@admin.register(PurchasePlan)
class PurchasePlanAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'status', 'created_by', 'created_at')
    list_filter = ('status',)
    inlines = [PurchasePlanItemInline]
