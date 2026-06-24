import logging
from typing import Optional, Dict, Any
from decimal import Decimal

from django.db import transaction

from apps.suppliers.models import Supplier, SupplierScore
from apps.suppliers.scoring import update_supplier_score
from .sources import CheckoSource, ZakupkiSource
from .sources.mock_source import MockSource

logger = logging.getLogger(__name__)


class SupplierParserService:
    """Сервис парсинга и загрузки данных о поставщиках из разных источников."""

    def __init__(self):
        self.checko = CheckoSource()
        self.zakupki = ZakupkiSource()
        self.mock = MockSource()

    def parse_by_inn(self, inn: str) -> Dict[str, Any]:
        """Парсить данные о поставщике по ИНН из всех доступных источников."""
        logger.info(f"Начинаем парсинг поставщика по ИНН: {inn}")

        # Проверить, есть ли уже в БД
        existing = Supplier.objects.filter(inn=inn).first()
        if existing:
            logger.info(f"Поставщик с ИНН {inn} уже существует (ID: {existing.id})")
            return {
                'status': 'exists',
                'supplier_id': existing.id,
                'supplier_name': existing.name,
                'message': f'Поставщик с ИНН {inn} уже числится в базе: "{existing.name}"',
            }

        # Собрать данные из источников
        data = self._collect_data(inn=inn)

        if not data or not data.get('name'):
            logger.warning(f"Не удалось найти данные о поставщике ИНН {inn}")
            return {'status': 'not_found', 'message': 'Данные не найдены'}

        # Создать или обновить Supplier
        supplier = self._create_or_update_supplier(data)
        logger.info(f"Создан/обновлён поставщик: {supplier.id}")

        # Пересчитать скоринг
        score = update_supplier_score(supplier)
        logger.info(f"Скоринг пересчитан: Q={score.q_score}, R={score.r_index}, F={score.f_score}")

        return {
            'status': 'success',
            'supplier_id': supplier.id,
            'supplier_name': supplier.name,
            'score': {
                'q_score': str(score.q_score),
                'r_index': str(score.r_index),
                'f_score': str(score.f_score),
                'is_blocked': supplier.is_blocked(),
            },
        }

    def parse_by_name(self, name: str) -> Dict[str, Any]:
        """Поиск поставщиков по названию (возвращает список для выбора)."""
        logger.info(f"Начинаем поиск по названию: {name}")

        results = self.zakupki.search_by_name(name)

        if not results:
            logger.warning(f"Поставщики с названием {name} не найдены")
            return {'status': 'not_found', 'message': 'Поставщики не найдены'}

        # Фильтруем уже существующие
        results = [
            r for r in results
            if not Supplier.objects.filter(inn=r.get('inn')).exists()
        ]

        logger.info(f"Найдено {len(results)} новых поставщиков")

        return {
            'status': 'search_results',
            'count': len(results),
            'results': results[:10],  # Ограничиваем выводом
        }

    def _collect_data(self, inn: Optional[str] = None, name: Optional[str] = None) -> Dict[str, Any]:
        """Собрать данные из всех доступных источников с приоритизацией."""
        combined_data = {}

        if not inn:
            logger.warning("ИНН не предоставлен")
            return combined_data

        # 1. Попробовать получить данные из checko.ru (основной источник)
        logger.info(f"Попытка 1: checko.ru для ИНН {inn}")
        checko_data = self.checko.fetch_by_inn(inn)
        if checko_data:
            combined_data.update(checko_data)
            logger.info(f"✓ Данные из checko.ru получены")
            return combined_data

        # 2. Попробовать получить данные из zakupki.gov.ru (резервный источник)
        logger.info(f"Попытка 2: zakupki.gov.ru для ИНН {inn}")
        zakupki_data = self.zakupki.search_by_inn(inn)
        if zakupki_data:
            combined_data.update(zakupki_data)
            logger.info(f"✓ Данные из zakupki.gov.ru получены")
            return combined_data

        # 3. Использовать Mock-источник (fallback для тестирования/разработки)
        logger.info(f"Попытка 3: mock-источник для ИНН {inn}")
        mock_data = self.mock.generate_by_inn(inn)
        if mock_data:
            combined_data.update(mock_data)
            logger.info(f"✓ Используются mock-данные (тестовый режим)")
            return combined_data

        logger.warning(f"Не удалось собрать данные из любого источника для {inn}")
        return combined_data

    @transaction.atomic
    def _create_or_update_supplier(self, data: Dict[str, Any]) -> Supplier:
        """Создать или обновить запись Supplier в БД."""
        inn = data.get('inn', '')

        supplier, created = Supplier.objects.get_or_create(
            inn=inn,
            defaults={
                'name': data.get('name', ''),
                'ogrn': data.get('ogrn', ''),
                'address': data.get('address', ''),
                'rnp_flag': data.get('rnp_flag', False),
                'fssp_flag': data.get('fssp_flag', False),
                'tax_debt_flag': data.get('tax_debt_flag', False),
                'arbitrage_count': data.get('arbitrage_count', 0),
                'employee_count': data.get('employee_count', 0),
                'company_age_years': Decimal(str(data.get('company_age_years', 0))),
                'annual_revenue': Decimal(str(data.get('annual_revenue', 0))),
            }
        )

        if not created:
            # Обновить существующего поставщика
            supplier.name = data.get('name', supplier.name)
            supplier.ogrn = data.get('ogrn', supplier.ogrn)
            supplier.address = data.get('address', supplier.address)
            supplier.rnp_flag = data.get('rnp_flag', supplier.rnp_flag)
            supplier.fssp_flag = data.get('fssp_flag', supplier.fssp_flag)
            supplier.tax_debt_flag = data.get('tax_debt_flag', supplier.tax_debt_flag)
            supplier.arbitrage_count = data.get('arbitrage_count', supplier.arbitrage_count)
            supplier.employee_count = data.get('employee_count', supplier.employee_count)
            supplier.company_age_years = Decimal(str(data.get('company_age_years', supplier.company_age_years)))
            supplier.annual_revenue = Decimal(str(data.get('annual_revenue', supplier.annual_revenue)))
            supplier.save()

        logger.info(f"Поставщик {'создан' if created else 'обновлён'}: {supplier.name}")
        return supplier
