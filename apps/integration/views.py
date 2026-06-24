"""
Эндпоинты обмена с 1С.

ВХОДЯЩИЕ (1С → Django), POST {'items': [...]}:
    POST /api/integration/in/nomenclature/
    POST /api/integration/in/stock/
    POST /api/integration/in/suppliers/
    POST /api/integration/in/prices/

СЛУЖЕБНЫЕ:
    GET  /api/integration/health/   — статус интеграции и клиента 1С
    POST /api/integration/ping-1c/  — проверка доступности HTTP-сервиса 1С

Все входящие требуют заголовок X-1C-Api-Key.
"""
from rest_framework import status
from rest_framework.decorators import (api_view, authentication_classes,
                                       permission_classes)
from rest_framework.response import Response

from .auth import OneCApiKeyAuthentication, IsOneCOrAuthenticated
from .client import OneCClient, OneCError
from . import services


def _items(request):
    data = request.data
    if isinstance(data, dict) and 'items' in data:
        return data['items']
    if isinstance(data, list):
        return data
    return [data] if data else []


@api_view(['POST'])
@authentication_classes([OneCApiKeyAuthentication])
@permission_classes([IsOneCOrAuthenticated])
def in_nomenclature(request):
    result = services.upsert_nomenclature(_items(request))
    return Response(result, status=status.HTTP_200_OK)


@api_view(['POST'])
@authentication_classes([OneCApiKeyAuthentication])
@permission_classes([IsOneCOrAuthenticated])
def in_stock(request):
    result = services.upsert_stock(_items(request))
    return Response(result, status=status.HTTP_200_OK)


@api_view(['POST'])
@authentication_classes([OneCApiKeyAuthentication])
@permission_classes([IsOneCOrAuthenticated])
def in_suppliers(request):
    result = services.upsert_suppliers(_items(request))
    return Response(result, status=status.HTTP_200_OK)


@api_view(['POST'])
@authentication_classes([OneCApiKeyAuthentication])
@permission_classes([IsOneCOrAuthenticated])
def in_prices(request):
    result = services.upsert_prices(_items(request))
    return Response(result, status=status.HTTP_200_OK)


@api_view(['POST'])
@authentication_classes([OneCApiKeyAuthentication])
@permission_classes([IsOneCOrAuthenticated])
def in_requests(request):
    result = services.upsert_requests(_items(request))
    return Response(result, status=status.HTTP_200_OK)


@api_view(['GET'])
@authentication_classes([OneCApiKeyAuthentication])
@permission_classes([IsOneCOrAuthenticated])
def health(request):
    client = OneCClient()
    return Response({
        'integration': 'ok',
        'onec_configured': client.configured,
        'onec_base_url': client.base_url or None,
    })


@api_view(['POST'])
@authentication_classes([OneCApiKeyAuthentication])
@permission_classes([IsOneCOrAuthenticated])
def ping_1c(request):
    client = OneCClient()
    if not client.configured:
        return Response({'ok': False, 'error': 'ONEC_BASE_URL не задан'},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE)
    try:
        resp = client.ping()
        return Response({'ok': True, 'response': resp})
    except OneCError as exc:
        return Response({'ok': False, 'error': str(exc)},
                        status=status.HTTP_502_BAD_GATEWAY)
