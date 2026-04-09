from django.urls import path
from .views import task_status_view

urlpatterns = [
    path('task/<str:task_id>/', task_status_view, name='planning_task_status'),
]
