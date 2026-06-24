from django.urls import path
from . import views

app_name = 'analytics'

urlpatterns = [
    path('', views.DashboardView.as_view(), name='dashboard'),
    path('abc-xyz/', views.ABCXYZView.as_view(), name='abc_xyz'),
]
