import random
from decimal import Decimal
from typing import Dict, Any


class MockSource:
    """Mock-источник для тестирования парсера без интернета и API ключей."""

    def __init__(self):
        self.company_types = ['ООО', 'ПАО', 'АО', 'ЗАО', 'ИП']
        self.industries = ['Торговля', 'Производство', 'Логистика', 'IT', 'Энергетика', 'Строительство']
        self.cities = ['Москва', 'СПб', 'Новосибирск', 'Екатеринбург', 'Казань']

    def generate_by_inn(self, inn: str) -> Dict[str, Any]:
        """Генерировать реалистичные данные на основе ИНН."""
        # Используем ИНН как seed для консистентности
        random.seed(int(inn[:8]))

        # Контролируемые примеры
        if inn == '7728433010':  # РНП
            return self._get_rnp_supplier()
        elif inn == '7736050003':  # Газпром
            return self._get_gazprom_supplier()

        # Генерировать для других ИНН
        company_type = random.choice(self.company_types)
        industry = random.choice(self.industries)
        city = random.choice(self.cities)

        name = f'{company_type} "{self._generate_company_name()}"'
        address = f'{city}, ул. {self._generate_street()}, д. {random.randint(1, 200)}'

        # Вероятность риск-факторов (очень низкая)
        has_rnp = random.random() < 0.05  # 5%
        has_fssp = random.random() < 0.03  # 3%
        has_tax_debt = random.random() < 0.08  # 8%
        arbitrage_count = random.randint(0, 3) if random.random() < 0.15 else 0

        # Возраст (от 1 до 30 лет)
        age = Decimal(str(round(random.uniform(1, 30), 1)))

        # Финансовые показатели (реалистичные)
        employee_count = random.choice([5, 10, 15, 25, 50, 100, 150, 200, 500, 1000])
        annual_revenue = Decimal(str(random.randint(100, 50000))) * Decimal('1000')  # в тыс₽

        return {
            'name': name,
            'inn': inn,
            'ogrn': self._generate_ogrn(inn),
            'address': address,
            'employee_count': employee_count,
            'company_age_years': age,
            'annual_revenue': annual_revenue,
            'rnp_flag': has_rnp,
            'fssp_flag': has_fssp,
            'tax_debt_flag': has_tax_debt,
            'arbitrage_count': arbitrage_count,
            'source': 'mock',
        }

    @staticmethod
    def _get_rnp_supplier() -> Dict[str, Any]:
        """Специальный случай: компания в РНП."""
        return {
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
            'source': 'mock',
        }

    @staticmethod
    def _get_gazprom_supplier() -> Dict[str, Any]:
        """Специальный случай: Газпром."""
        return {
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
            'source': 'mock',
        }

    @staticmethod
    def _generate_company_name() -> str:
        """Генерировать название компании."""
        adjectives = ['Премиум', 'Про', 'Альтер', 'Интер', 'Супер', 'Мега', 'Логи']
        nouns = ['Трейд', 'Групп', 'Сервис', 'Логистика', 'Экспресс', 'Центр', 'Плюс']
        return random.choice(adjectives) + random.choice(nouns)

    @staticmethod
    def _generate_street() -> str:
        """Генерировать название улицы."""
        streets = ['Ленина', 'Советская', 'Центральная', 'Новая', 'Комсомольская', 'Парковая', 'Промышленная']
        return random.choice(streets)

    @staticmethod
    def _generate_ogrn(inn: str) -> str:
        """Генерировать ОГРН на основе ИНН."""
        # Упрощённо: ОГРН = 1 + случайные цифры
        return '1' + inn + '000'
