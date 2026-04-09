from django.urls import path
from . import views

app_name = 'nomenclature'

urlpatterns = [
    path('', views.NomenclatureListView.as_view(), name='list'),
    path('create/', views.NomenclatureCreateView.as_view(), name='create'),
    path('<int:pk>/edit/', views.NomenclatureUpdateView.as_view(), name='edit'),
    path('<int:pk>/delete/', views.NomenclatureDeleteView.as_view(), name='delete'),
]
