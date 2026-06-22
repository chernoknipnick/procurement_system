import logging
from typing import Optional, Dict, Any
from decimal import Decimal

from django.db import transaction

from apps.suppliers.models import Supplier, SupplierScore
from apps.suppliers.scoring import update_supplier_score
from .sources import CheckoSource, ZakupkiSource

logger = logging.getLogger(__name__)

# Mock-данные для тестирования (когда нет интернета или API ключей)
DEMO_DATA = {
    '7728433010': {
        'name': 'ООО "МЕГА ТРЕЙД"',
        'inn': '7728433010',
        'ogrn': '1167746000096',
        'address': 'Москва, ул. Ленина, д. 1',
        'employee_count': 150,
        'company_age_years': Decimal('8.5'),
        'annual_revenue': Decimal('500000'),
        'rnp_flag': True,
        'fssp_flag': True,
        'tax_debt_flag': True,
        'arbitrage_count': 5,
        'source': 'demo',
    },
    '7736050003': {
        'name': 'ПАО "ГАЗПРОМ"',
        'inn': '7736050003',
        'ogrn': '1047700213612',
        'address': 'Москва, ул. Намёткина, д. 16',
        'employee_count': 450000,
        'company_age_years': Decimal('35.2'),
        'annual_revenue': Decimal('12500000'),
        'rnp_flag': False,
        'fssp_flag': False,
        'tax_debt_flag': False,
        'arbitrage_count': 0,
        'source': 'demo',
    }
}


class SupplierParserService:
    """Сервис парсинга и загрузки данных о поставщиках из разных источников."""

    def __init__(self):
        self.checko = CheckoSource()
        self.zakupki = ZakupkiSource()

    def parse_by_inn(self, inn: str) -> Dict[str, Any]:
        """Парсить данные о поставщике по ИНН из всех доступных источников."""
        logger.info(f"Начинаем парсинг поставщика по ИНН: {inn}")

        # Проверить, есть ли уже в БД
        existing = Supplier.objects.filter(inn=inn).first()
        if existing:
            logger.info(f"Поставщик с ИНН {inn} уже существует (ID: {existing.id})")
            return {'status': 'exists', 'supplier_id': existing.id}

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
        """Собрать данные из всех доступных источников."""
        combined_data = {}

        # Проверить demo-данные первым (для тестирования)
        if inn and inn in DEMO_DATA:
            logger.info(f"Используются demo-данные для ИНН {inn}")
            return DEMO_DATA[inn].copy()

        # 1. Получить данные из checko.ru (основной источник финансовых данных)
        if inn:
            checko_data = self.checko.fetch_by_inn(inn)
            if checko_data:
                combined_data.update(checko_data)
                logger.info(f"Данные из checko.ru получены успешно")
            else:
                logger.warning(f"Не удалось получить данные из checko.ru для ИНН {inn}")

        # 2. Получить данные из zakupki.gov.ru (для верификации и доп информации)
        if inn:
            zakupki_data = self.zakupki.search_by_inn(inn)
            if zakupki_data:
                # Закупки данные используются для подтверждения и доп полей
                combined_data.setdefault('name', zakupki_data.get('name'))
                combined_data.setdefault('address', zakupki_data.get('address'))
                logger.info(f"Данные из zakupki.gov.ru получены успешно")

        # 3. Если данные пусты, вернуть пустой dict
        if not combined_data:
            logger.warning("Комбинированные данные пусты")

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
