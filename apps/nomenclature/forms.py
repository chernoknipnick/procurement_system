from django import forms
from .models import Nomenclature


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            cls = field.widget.__class__.__name__
            if cls in ('TextInput', 'NumberInput', 'EmailInput', 'URLInput', 'DateInput'):
                field.widget.attrs.setdefault('class', 'form-control form-control-sm')
            elif cls == 'Select':
                field.widget.attrs.setdefault('class', 'form-select form-select-sm')
            elif cls == 'Textarea':
                field.widget.attrs.setdefault('class', 'form-control form-control-sm')
            elif cls == 'CheckboxInput':
                field.widget.attrs.setdefault('class', 'form-check-input')


class NomenclatureForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Nomenclature
        fields = (
            'code', 'name', 'unit', 'group',
            'norm_per_unit', 'min_stock', 'storage_days',
            'description', 'is_active',
        )
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
        }
