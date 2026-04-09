from django import forms
from .models import Supplier


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            cls = field.widget.__class__.__name__
            if cls in ('TextInput', 'NumberInput', 'EmailInput'):
                field.widget.attrs.setdefault('class', 'form-control form-control-sm')
            elif cls == 'Select':
                field.widget.attrs.setdefault('class', 'form-select form-select-sm')
            elif cls == 'Textarea':
                field.widget.attrs.setdefault('class', 'form-control form-control-sm')


class SupplierForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ('name', 'inn', 'ogrn', 'address', 'contacts')
        widgets = {
            'address': forms.Textarea(attrs={'rows': 2}),
            'contacts': forms.Textarea(attrs={'rows': 2}),
        }
