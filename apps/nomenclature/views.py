from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView, CreateView, UpdateView, DeleteView
from django.urls import reverse_lazy
from django.contrib import messages
from django.db.models import Q
from .models import Nomenclature
from .forms import NomenclatureForm


class NomenclatureListView(LoginRequiredMixin, ListView):
    model = Nomenclature
    template_name = 'nomenclature/list.html'
    context_object_name = 'items'
    paginate_by = 25

    def get_queryset(self):
        qs = super().get_queryset()
        q = self.request.GET.get('q', '').strip()
        group = self.request.GET.get('group', '')
        active = self.request.GET.get('active', '')
        if q:
            qs = qs.filter(Q(code__icontains=q) | Q(name__icontains=q))
        if group:
            qs = qs.filter(group=group)
        if active == '1':
            qs = qs.filter(is_active=True)
        elif active == '0':
            qs = qs.filter(is_active=False)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['group_choices'] = Nomenclature.GROUP_CHOICES
        ctx['q'] = self.request.GET.get('q', '')
        ctx['selected_group'] = self.request.GET.get('group', '')
        return ctx


class NomenclatureCreateView(LoginRequiredMixin, CreateView):
    model = Nomenclature
    form_class = NomenclatureForm
    template_name = 'nomenclature/form.html'
    success_url = reverse_lazy('nomenclature:list')

    def form_valid(self, form):
        messages.success(self.request, 'Позиция добавлена.')
        return super().form_valid(form)


class NomenclatureUpdateView(LoginRequiredMixin, UpdateView):
    model = Nomenclature
    form_class = NomenclatureForm
    template_name = 'nomenclature/form.html'
    success_url = reverse_lazy('nomenclature:list')

    def form_valid(self, form):
        messages.success(self.request, 'Позиция обновлена.')
        return super().form_valid(form)


class NomenclatureDeleteView(LoginRequiredMixin, DeleteView):
    model = Nomenclature
    template_name = 'nomenclature/confirm_delete.html'
    success_url = reverse_lazy('nomenclature:list')

    def form_valid(self, form):
        messages.success(self.request, f'Позиция «{self.object.name}» удалена.')
        return super().form_valid(form)
