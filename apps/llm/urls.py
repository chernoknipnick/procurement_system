from django.urls import path
from . import views

app_name = 'llm'

urlpatterns = [
    path('', views.DocumentListView.as_view(), name='list'),
    path('generate/', views.generate_view, name='generate'),
    path('generate-for-plan/<int:plan_id>/', views.generate_for_plan_view, name='generate_for_plan'),
    path('<int:pk>/', views.document_detail_view, name='detail'),
    path('<int:pk>/download/', views.download_docx_view, name='download'),
    path('task/<str:task_id>/', views.task_status_view, name='task_status'),
    path('api/plan-items/', views.get_plan_items_view, name='plan_items'),
    path('api/nomenclature-info/', views.get_nomenclature_info_view, name='nom_info'),
]
