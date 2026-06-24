import logging
from celery import shared_task
from apps.suppliers.services import SupplierParserService

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3)
def parse_supplier_by_inn(self, inn: str):
    """Асинхронный парсинг поставщика по ИНН."""
    try:
        logger.info(f"[Celery Task] Начинаем парсинг ИНН: {inn}")
        service = SupplierParserService()
        result = service.parse_by_inn(inn)
        logger.info(f"[Celery Task] Парсинг завершён: {result}")
        return result
    except Exception as exc:
        logger.error(f"[Celery Task] Ошибка парсинга ИНН {inn}: {exc}")
        # Retry with exponential backoff
        raise self.retry(exc=exc, countdown=5 ** self.request.retries)


@shared_task
def parse_supplier_by_name(name: str):
    """Поиск поставщиков по названию."""
    try:
        logger.info(f"[Celery Task] Начинаем поиск по названию: {name}")
        service = SupplierParserService()
        result = service.parse_by_name(name)
        logger.info(f"[Celery Task] Поиск завершён: найдено {result.get('count', 0)}")
        return result
    except Exception as exc:
        logger.error(f"[Celery Task] Ошибка поиска {name}: {exc}")
        raise
