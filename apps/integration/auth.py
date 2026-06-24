"""
Аутентификация запросов от 1С по статическому API-ключу.

1С не участвует в сессионной auth Django, поэтому HTTP-сервис 1С при вызовах
Django-эндпоинтов шлёт заголовок:  X-1C-Api-Key: <ключ>
Ключ задаётся в окружении ONEC_INBOUND_API_KEY.
"""
from django.conf import settings
from rest_framework import authentication, exceptions, permissions


class OneCSystemUser:
    """Псевдо-пользователь для запросов из 1С (не из таблицы users)."""
    is_authenticated = True
    is_active = True
    username = '1c-exchange'

    def __str__(self):
        return self.username


class OneCApiKeyAuthentication(authentication.BaseAuthentication):
    def authenticate(self, request):
        key = request.headers.get('X-1C-Api-Key')
        if not key:
            return None  # передаём дальше другим классам аутентификации
        expected = getattr(settings, 'ONEC_INBOUND_API_KEY', '')
        if not expected or key != expected:
            raise exceptions.AuthenticationFailed('Неверный API-ключ 1С')
        return (OneCSystemUser(), None)


class IsOneCOrAuthenticated(permissions.BasePermission):
    """Разрешает доступ либо системе 1С, либо обычному аутентифицированному пользователю."""
    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        return bool(user and getattr(user, 'is_authenticated', False))
