from django.contrib import admin
from .models import Nomenclature


@admin.register(Nomenclature)
class NomenclatureAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'unit', 'group', 'min_stock', 'is_active')
    list_filter = ('group', 'is_active')
    search_fields = ('code', 'name')
    ordering = ('code',)
