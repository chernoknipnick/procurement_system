from django.urls import path
from . import views

app_name = 'planning'

urlpatterns = [
    path('', views.PlanListView.as_view(), name='list'),
    path('run/', views.run_plan_view, name='run'),
    path('<int:pk>/', views.PlanDetailView.as_view(), name='detail'),
    path('task/<str:task_id>/status/', views.task_status_view, name='task_status'),
]
