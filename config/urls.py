from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import RedirectView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', RedirectView.as_view(url='/planning/', permanent=False), name='home'),
    path('users/', include('apps.users.urls', namespace='users')),
    path('nomenclature/', include('apps.nomenclature.urls', namespace='nomenclature')),
    path('planning/', include('apps.planning.urls', namespace='planning')),
    path('forecasting/', include('apps.forecasting.urls', namespace='forecasting')),
    path('llm/', include('apps.llm.urls', namespace='llm')),
    path('suppliers/', include('apps.suppliers.urls', namespace='suppliers')),
    path('requests/', include('apps.requests.urls', namespace='requests')),
    # DRF API
    path('api/suppliers/', include('apps.suppliers.api_urls')),
    path('api/planning/', include('apps.planning.api_urls')),
    path('api/forecasting/', include('apps.forecasting.api_urls')),
    path('api/llm/', include('apps.llm.api_urls')),
    path('api/integration/', include('apps.integration.api_urls')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
