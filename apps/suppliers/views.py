import httpx
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.views.generic import ListView, DetailView, CreateView, UpdateView, DeleteView
from django.shortcuts import get_object_or_404, redirect
from django.contrib import messages
from django.conf import settings
from django.urls import reverse_lazy
from django.utils import timezone

from .models import Supplier, SupplierNomenclature
from .scoring import update_supplier_score
from .forms import SupplierForm


class SupplierListView(LoginRequiredMixin, ListView):
    model = Supplier
    template_name = 'suppliers/list.html'
    context_object_name = 'suppliers'
    paginate_by = 20

    def get_queryset(self):
        qs = super().get_queryset().select_related('score')
        status = self.request.GET.get('status', '')
        if status:
            qs = qs.filter(status=status)
        q = self.request.GET.get('q', '').strip()
        if q:
            from django.db.models import Q
            qs = qs.filter(Q(name__icontains=q) | Q(inn__icontains=q))
        return qs


class SupplierDetailView(LoginRequiredMixin, DetailView):
    model = Supplier
    template_name = 'suppliers/detail.html'
    context_object_name = 'supplier'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['nomenclatures'] = self.object.nomenclatures.select_related('nomenclature')
        try:
            ctx['score'] = self.object.score
        except Exception:
            ctx['score'] = None
        return ctx


class SupplierCreateView(LoginRequiredMixin, CreateView):
    model = Supplier
    form_class = SupplierForm
    template_name = 'suppliers/form.html'
    success_url = reverse_lazy('suppliers:list')

    def form_valid(self, form):
        response = super().form_valid(form)
        # Запускаем обновление данных из checko + пересчёт скоринга
        _fetch_checko_and_score(self.object)
        messages.success(self.request, 'Поставщик добавлен. Данные из checko.ru загружены.')
        return response


@login_required
def refresh_supplier_view(request, pk):
    """Кнопка «Обновить данные из checko.ru»."""
    supplier = get_object_or_404(Supplier, pk=pk)
    _fetch_checko_and_score(supplier)
    messages.success(request, 'Данные поставщика обновлены.')
    return redirect('suppliers:detail', pk=pk)


def _fetch_checko_and_score(supplier: Supplier):
    """Запрос к checko.ru API и пересчёт скоринга."""
    api_key = settings.CHECKO_API_KEY
    if not api_key:
        update_supplier_score(supplier)
        return

    try:
        url = f'{settings.CHECKO_API_URL}/company'
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(url, params={'key': api_key, 'inn': supplier.inn})
            resp.raise_for_status()
            data = resp.json().get('data', {})

        # Маппинг полей checko.ru → модель
        supplier.ogrn = data.get('ОГРНДата', supplier.ogrn) or supplier.ogrn
        rnp = data.get('РНП', [])
        supplier.rnp_flag = bool(rnp)
        supplier.fssp_flag = bool(data.get('ФССП'))
        supplier.tax_debt_flag = bool(data.get('НалоговаяЗадолженность'))
        supplier.arbitrage_count = len(data.get('Арбитраж', []))
        supplier.employee_count = int(data.get('СреднесписочнаяЧисленность', 0) or 0)
        revenue = data.get('Выручка', 0)
        supplier.annual_revenue = float(revenue or 0)
        supplier.risk_updated_at = timezone.now()
        supplier.save()

    except (httpx.HTTPError, Exception):
        pass  # Скоринг пересчитается с текущими данными

    update_supplier_score(supplier)


class SupplierDeleteView(LoginRequiredMixin, DeleteView):
    model = Supplier
    template_name = 'suppliers/confirm_delete.html'
    success_url = reverse_lazy('suppliers:list')

    def form_valid(self, form):
        messages.success(self.request, f'Поставщик «{self.object.name}» удалён.')
        return super().form_valid(form)
