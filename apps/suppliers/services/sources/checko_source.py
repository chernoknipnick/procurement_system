import requests
import logging
from decimal import Decimal
from typing import Optional, Dict, Any
from django.conf import settings

logger = logging.getLogger(__name__)


class CheckoSource:
    """Интеграция с API checko.ru для получения данных о компаниях."""

    BASE_URL = settings.CHECKO_API_URL
    API_KEY = settings.CHECKO_API_KEY
    TIMEOUT = 10

    def __init__(self):
        if not self.API_KEY:
            logger.warning("CHECKO_API_KEY не установлен")

    def fetch_by_inn(self, inn: str) -> Optional[Dict[str, Any]]:
        """Получить данные компании по ИНН."""
        if not self.API_KEY:
            logger.error("Невозможно получить данные: CHECKO_API_KEY не установлен")
            return None

        try:
            url = f"{self.BASE_URL}/company/{inn}"
            headers = {"Authorization": f"Bearer {self.API_KEY}"}

            response = requests.get(url, headers=headers, timeout=self.TIMEOUT)
            response.raise_for_status()

            data = response.json()
            return self._parse_response(data)

        except requests.exceptions.RequestException as e:
            logger.error(f"Ошибка API checko.ru для ИНН {inn}: {e}")
            return None
        except Exception as e:
            logger.error(f"Ошибка парсинга ответа checko.ru: {e}")
            return None

    def _parse_response(self, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Извлечь нужные поля из ответа checko.ru."""
        if not data:
            return None

        try:
            # Структура ответа checko.ru:
            # company, registration, founders, finance, risks
            company = data.get('company', {})
            finance = data.get('finance', {})
            risks = data.get('risks', {})

            return {
                'name': company.get('name', ''),
                'inn': company.get('inn', ''),
                'ogrn': company.get('ogrn', ''),
                'address': company.get('address', ''),
                'employee_count': finance.get('employees', 0),
                'company_age_years': self._calculate_age(company.get('founded')),
                'annual_revenue': finance.get('revenue', 0),  # в тыс. руб. по checko
                'rnp_flag': risks.get('in_rnp', False),
                'fssp_flag': risks.get('in_fssp', False),
                'tax_debt_flag': risks.get('tax_debt', False),
                'arbitrage_count': risks.get('arbitrage_cases', 0),
                'source': 'checko',
            }
        except Exception as e:
            logger.error(f"Ошибка при парсинге ответа checko.ru: {e}")
            return None

    @staticmethod
    def _calculate_age(founded_date: Optional[str]) -> Decimal:
        """Рассчитать возраст компании в годах."""
        if not founded_date:
            return Decimal('0')

        try:
            from datetime import datetime
            founded = datetime.fromisoformat(founded_date.replace('Z', '+00:00'))
            age = (datetime.now(founded.tzinfo) - founded).days / 365.25
            return Decimal(str(round(age, 1)))
        except Exception as e:
            logger.warning(f"Ошибка расчёта возраста компании: {e}")
            return Decimal('0')
