"""
HTTP-клиент к HTTP-сервису 1С:Предприятие 8.3.

1С публикует HTTP-сервис (например, /procurement/hs/exchange) с методами приёма
заявок, планов, прогнозов и присоединённых файлов. Django вызывает их как клиент.

Параметры подключения берутся из окружения (см. .env.example):
    ONEC_BASE_URL      базовый URL HTTP-сервиса 1С,
                       напр. http://1c-server/procurement/hs/exchange
    ONEC_USER          пользователь ИБ 1С для веб-сервиса
    ONEC_PASSWORD      пароль
    ONEC_TIMEOUT       таймаут запроса, сек (по умолчанию 30)
    ONEC_VERIFY_SSL    проверять ли TLS-сертификат (1/0)

Аутентификация — HTTP Basic (стандартный способ для публикации сервисов 1С).
Все запросы/ответы — JSON в кодировке UTF-8.
"""
import logging

import httpx
from django.conf import settings

logger = logging.getLogger(__name__)


class OneCError(Exception):
    """Ошибка обмена с 1С (сеть, HTTP >= 400, некорректный ответ)."""


class OneCClient:
    def __init__(self, base_url=None, user=None, password=None,
                 timeout=None, verify=None, api_key=None):
        self.base_url = (base_url or getattr(settings, 'ONEC_BASE_URL', '')).rstrip('/')
        self.user = user if user is not None else getattr(settings, 'ONEC_USER', '')
        self.password = password if password is not None else getattr(settings, 'ONEC_PASSWORD', '')
        self.timeout = timeout or getattr(settings, 'ONEC_TIMEOUT', 30)
        self.verify = verify if verify is not None else getattr(settings, 'ONEC_VERIFY_SSL', True)
        # Ключ обмена — тот же, что 1С проверяет в заголовке X-1C-Api-Key
        # (на стороне 1С это константа ОбменAPIКлюч). Берётся из той же
        # переменной, что и для входящих запросов, и чистится от пробелов.
        raw_key = api_key if api_key is not None else getattr(settings, 'ONEC_INBOUND_API_KEY', '')
        self.api_key = (raw_key or '').strip()

    @property
    def configured(self):
        return bool(self.base_url)

    def _client(self):
        auth = (self.user, self.password) if self.user else None
        headers = {'Content-Type': 'application/json; charset=utf-8'}
        if self.api_key:
            headers['X-1C-Api-Key'] = self.api_key
        return httpx.Client(
            base_url=self.base_url,
            auth=auth,
            timeout=self.timeout,
            verify=self.verify,
            headers=headers,
        )

    def _post(self, path: str, payload: dict) -> dict:
        if not self.configured:
            raise OneCError('ONEC_BASE_URL не задан — обмен с 1С не настроен')
        url = '/' + path.lstrip('/')
        try:
            with self._client() as client:
                resp = client.post(url, json=payload)
        except httpx.HTTPError as exc:
            logger.error('Сетевая ошибка обмена с 1С %s: %s', url, exc)
            raise OneCError(f'Сетевая ошибка: {exc}') from exc

        if resp.status_code >= 400:
            logger.error('1С вернула HTTP %s на %s: %s', resp.status_code, url, resp.text[:500])
            raise OneCError(f'1С вернула HTTP {resp.status_code}: {resp.text[:300]}')

        try:
            return resp.json()
        except ValueError as exc:
            raise OneCError(f'Некорректный JSON в ответе 1С: {resp.text[:300]}') from exc

    # --- Прикладные методы выгрузки в 1С -------------------------------------

    def push_request(self, payload: dict) -> dict:
        """Выгрузить утверждённую заявку на закупку.
        Возвращает {'ref': '<GUID документа 1С>', 'number': '...'}."""
        return self._post('request', payload)

    def push_plan(self, payload: dict) -> dict:
        """Выгрузить план закупок (результат MRP)."""
        return self._post('plan', payload)

    def push_forecast(self, payload: dict) -> dict:
        """Выгрузить прогноз потребности (регистр сведений в 1С)."""
        return self._post('forecast', payload)

    def push_attachment(self, payload: dict) -> dict:
        """Выгрузить присоединённый файл (ТЗ DOCX, base64) к объекту 1С."""
        return self._post('attachment', payload)

    def push_master_nomenclature(self, payload: dict) -> dict:
        """Выгрузить мастер-данные номенклатуры Django → 1С.
        Возвращает {'items': [{'code': ..., 'ref': '<GUID>'}]} для записи GUID обратно."""
        return self._post('in-nomenclature', payload)

    def push_master_suppliers(self, payload: dict) -> dict:
        """Выгрузить мастер-данные контрагентов Django → 1С.
        Возвращает {'items': [{'inn': ..., 'ref': '<GUID>'}]}."""
        return self._post('in-suppliers', payload)

    def ping(self) -> dict:
        """Проверка доступности сервиса 1С."""
        return self._post('ping', {})
