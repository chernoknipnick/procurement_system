from django.urls import path
from . import views

app_name = 'forecasting'

urlpatterns = [
    path('', views.ForecastIndexView.as_view(), name='index'),
    path('start/', views.start_forecast_view, name='start'),
    path('task/<str:task_id>/', views.forecast_status_view, name='task_status'),
    path('result/<int:nomenclature_id>/', views.forecast_result_view, name='result'),
]
