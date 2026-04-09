from django.contrib import admin
from .models import Supplier, SupplierNomenclature, SupplierScore


class SupplierNomenclatureInline(admin.TabularInline):
    model = SupplierNomenclature
    extra = 0


class SupplierScoreInline(admin.StackedInline):
    model = SupplierScore
    extra = 0
    readonly_fields = ('q_score', 'r_index', 'f_score', 'calculated_at')


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ('name', 'inn', 'status', 'rnp_flag', 'fssp_flag', 'risk_updated_at')
    list_filter = ('status', 'rnp_flag', 'fssp_flag', 'tax_debt_flag')
    search_fields = ('name', 'inn', 'ogrn')
    inlines = [SupplierNomenclatureInline, SupplierScoreInline]
