from django.urls import path
from . import views

app_name = 'requests'

urlpatterns = [
    path('', views.RequestListView.as_view(), name='list'),
    path('<int:pk>/', views.RequestDetailView.as_view(), name='detail'),
    path('from-plan/<int:plan_id>/', views.create_from_plan_view, name='from_plan'),
    path('<int:pk>/submit/', views.submit_request_view, name='submit'),
    path('<int:pk>/approve-finance/', views.approve_finance_view, name='approve_finance'),
    path('<int:pk>/approve-head/', views.approve_head_view, name='approve_head'),
    path('<int:pk>/reject/', views.reject_request_view, name='reject'),
]
