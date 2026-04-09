from django.urls import path
from . import views

app_name = 'suppliers'

urlpatterns = [
    path('', views.SupplierListView.as_view(), name='list'),
    path('create/', views.SupplierCreateView.as_view(), name='create'),
    path('<int:pk>/', views.SupplierDetailView.as_view(), name='detail'),
    path('<int:pk>/refresh/', views.refresh_supplier_view, name='refresh'),
    path('<int:pk>/delete/', views.SupplierDeleteView.as_view(), name='delete'),
]
