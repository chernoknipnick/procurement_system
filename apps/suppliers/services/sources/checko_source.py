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
        """Получить данные компании по ИНН (объединяет 4 метода API checko.ru v2)."""
        if not self.API_KEY:
            logger.error("Невозможно получить данные: CHECKO_API_KEY не установлен")
            return None

        company = self._get('company', inn)
        if not company or not company.get('data'):
            logger.error(f"checko.ru: компания с ИНН {inn} не найдена")
            return None

        finances = self._get('finances', inn)
        enforcements = self._get('enforcements', inn)
        legal_cases = self._get('legal-cases', inn)

        return self._parse_response(company, finances, enforcements, legal_cases)

    def _get(self, method: str, inn: str) -> Optional[Dict[str, Any]]:
        """Вызвать один метод API checko.ru v2: GET {BASE_URL}/{method}?key=...&inn=..."""
        try:
            url = f"{self.BASE_URL}/{method}"
            params = {"key": self.API_KEY, "inn": inn}

            response = requests.get(url, params=params, timeout=self.TIMEOUT)
            response.raise_for_status()

            data = response.json()
            if data.get('meta', {}).get('status') != 'ok':
                logger.error(f"checko.ru/{method}: {data.get('meta', {}).get('message')}")
                return None
            return data
        except requests.exceptions.RequestException as e:
            logger.error(f"Ошибка API checko.ru/{method} для ИНН {inn}: {e}")
            return None
        except Exception as e:
            logger.error(f"Ошибка парсинга ответа checko.ru/{method}: {e}")
            return None

    def _parse_response(
        self,
        company: Dict[str, Any],
        finances: Optional[Dict[str, Any]],
        enforcements: Optional[Dict[str, Any]],
        legal_cases: Optional[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """Извлечь нужные поля из ответов checko.ru v2 (ЕГРЮЛ-схема)."""
        try:
            c = company.get('data', {})

            nalogi = c.get('Налоги') or {}
            tax_debt = bool(nalogi.get('СумНедоим', 0))

            revenue = self._latest_revenue(finances)

            fssp_count = 0
            if enforcements and enforcements.get('data'):
                fssp_count = enforcements['data'].get('ОбщКолич', 0) or 0

            arbitrage_count = 0
            if legal_cases and legal_cases.get('data'):
                arbitrage_count = legal_cases['data'].get('ЗапВсего', 0) or 0

            return {
                'name': c.get('НаимПолн') or c.get('НаимСокр') or '',
                'inn': c.get('ИНН', ''),
                'ogrn': c.get('ОГРН', ''),
                'address': (c.get('ЮрАдрес') or {}).get('АдресРФ', ''),
                'employee_count': c.get('СЧР') or 0,
                'company_age_years': self._calculate_age(c.get('ДатаРег')),
                'annual_revenue': revenue,
                'rnp_flag': bool(c.get('НедобПост', False)),
                'fssp_flag': fssp_count > 0,
                'tax_debt_flag': tax_debt,
                'arbitrage_count': arbitrage_count,
                'source': 'checko',
            }
        except Exception as e:
            logger.error(f"Ошибка при парсинге ответа checko.ru: {e}")
            return None

    @staticmethod
    def _latest_revenue(finances: Optional[Dict[str, Any]]) -> int:
        """Выручка (код строки 2110 формы 2) за последний доступный год."""
        if not finances or not finances.get('data'):
            return 0
        years_data = finances['data']
        if not years_data:
            return 0
        latest_year = max(years_data.keys())
        return years_data[latest_year].get('2110', 0) or 0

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
