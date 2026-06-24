from django.urls import path
from . import views

app_name = 'suppliers'

urlpatterns = [
    path('', views.SupplierListView.as_view(), name='list'),
    path('create/', views.SupplierCreateView.as_view(), name='create'),
    path('<int:pk>/', views.SupplierDetailView.as_view(), name='detail'),
    path('<int:pk>/refresh/', views.refresh_supplier_view, name='refresh'),
    path('compare/<int:nomenclature_id>/', views.compare_for_nomenclature_view, name='compare'),
    path('<int:pk>/delete/', views.SupplierDeleteView.as_view(), name='delete'),
]
