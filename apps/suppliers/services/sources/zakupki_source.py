import requests
import logging
from typing import Optional, Dict, Any, List
from xml.etree import ElementTree as ET

logger = logging.getLogger(__name__)


class ZakupkiSource:
    """Интеграция с API zakupki.gov.ru для поиска поставщиков в госзакупках."""

    BASE_URL = "https://api.zakupki.gov.ru"
    TIMEOUT = 10

    def search_by_inn(self, inn: str) -> Optional[Dict[str, Any]]:
        """Поиск поставщика по ИНН в системе госзакупок."""
        try:
            # API zakupki.gov.ru использует поиск через участников закупок
            # Структура: /api/v1/contracts/search?query=<inn>
            url = f"{self.BASE_URL}/api/v1/participants/search"
            params = {
                'query': inn,
                'pageNumber': 1,
                'pageSize': 10,
            }

            response = requests.get(url, params=params, timeout=self.TIMEOUT)
            response.raise_for_status()

            data = response.json()
            return self._parse_participants(data)

        except requests.exceptions.RequestException as e:
            logger.error(f"Ошибка API zakupki.gov.ru для ИНН {inn}: {e}")
            return None
        except Exception as e:
            logger.error(f"Ошибка парсинга ответа zakupki.gov.ru: {e}")
            return None

    def search_by_name(self, name: str) -> Optional[List[Dict[str, Any]]]:
        """Поиск поставщиков по названию компании."""
        try:
            url = f"{self.BASE_URL}/api/v1/participants/search"
            params = {
                'query': name,
                'pageNumber': 1,
                'pageSize': 20,
            }

            response = requests.get(url, params=params, timeout=self.TIMEOUT)
            response.raise_for_status()

            data = response.json()
            return self._parse_participants_list(data)

        except requests.exceptions.RequestException as e:
            logger.error(f"Ошибка API zakupki.gov.ru для названия {name}: {e}")
            return None
        except Exception as e:
            logger.error(f"Ошибка парсинга ответа zakupki.gov.ru: {e}")
            return None

    @staticmethod
    def _parse_participants(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Извлечь первого участника (если найден)."""
        participants = data.get('data', {}).get('participants', [])
        if not participants:
            return None

        participant = participants[0]
        return {
            'name': participant.get('organizationName', ''),
            'inn': participant.get('inn', ''),
            'ogrn': participant.get('ogrn', ''),
            'address': participant.get('address', ''),
            'source': 'zakupki.gov.ru',
            # Дополнительно можно получить историю контрактов для анализа надёжности
            'contract_count': len(participant.get('contracts', [])),
        }

    @staticmethod
    def _parse_participants_list(data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Извлечь список всех найденных участников."""
        participants = data.get('data', {}).get('participants', [])
        result = []

        for participant in participants:
            result.append({
                'name': participant.get('organizationName', ''),
                'inn': participant.get('inn', ''),
                'ogrn': participant.get('ogrn', ''),
                'address': participant.get('address', ''),
                'source': 'zakupki.gov.ru',
            })

        return result
