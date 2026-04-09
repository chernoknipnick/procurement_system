from django.urls import path
from .views import forecast_result_view, forecast_status_view

urlpatterns = [
    path('result/<int:nomenclature_id>/', forecast_result_view),
    path('task/<str:task_id>/', forecast_status_view),
]
