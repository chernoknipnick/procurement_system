from django.urls import path
from . import views

app_name = 'integration'

urlpatterns = [
    # Входящие (1С → Django)
    path('in/nomenclature/', views.in_nomenclature, name='in_nomenclature'),
    path('in/stock/', views.in_stock, name='in_stock'),
    path('in/suppliers/', views.in_suppliers, name='in_suppliers'),
    path('in/prices/', views.in_prices, name='in_prices'),
    path('in/requests/', views.in_requests, name='in_requests'),
    # Служебные
    path('health/', views.health, name='health'),
    path('ping-1c/', views.ping_1c, name='ping_1c'),
]
