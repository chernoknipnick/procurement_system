# Парсер поставщиков

Сервис для загрузки и анализа данных о поставщиках из различных источников: checko.ru, zakupki.gov.ru.

## Возможности

- **Поиск по ИНН** — получение полной информации о компании
- **Поиск по названию** — поиск в системе госзакупок
- **Автоматическое заполнение данных** — финансовые показатели, риск-факторы
- **Пересчёт скоринга** — автоматический расчёт оценки поставщика после загрузки данных
- **Асинхронный парсинг** — через Celery (не блокирует UI)
- **Синхронный парсинг** — для тестирования (может быть медленным)

## Использование

### REST API

#### 1. Парсить по ИНН (асинхронно)
```bash
POST /api/suppliers/parse-by-inn/
{
  "inn": "123456789012"
}

Response (202 Accepted):
{
  "status": "queued",
  "message": "Парсинг ИНН 123456789012 поставлен в очередь",
  "task_id": "abc-123-def"
}
```

#### 2. Поиск по названию (асинхронно)
```bash
POST /api/suppliers/parse-by-name/
{
  "name": "ООО Компания"
}

Response (202 Accepted):
{
  "status": "queued",
  "message": "Поиск по названию \"ООО Компания\" поставлен в очередь",
  "task_id": "xyz-789-uvw"
}
```

#### 3. Парсить синхронно (тестирование)
```bash
POST /api/suppliers/parse-sync/
{
  "inn": "123456789012"
}

Response (200 OK):
{
  "status": "success",
  "supplier": { ... },
  "score": {
    "q_score": "0.75",
    "r_index": "0.11",
    "f_score": "0.40",
    "is_blocked": false
  }
}
```

#### 4. Пересчитать скоринг
```bash
POST /api/suppliers/{id}/refresh-score/

Response (200 OK):
{
  "status": "success",
  "message": "Скоринг поставщика ...",
  "score": { ... }
}
```

### Python код

```python
from apps.suppliers.services import SupplierParserService

# Синхронный парсинг
service = SupplierParserService()
result = service.parse_by_inn('123456789012')

if result['status'] == 'success':
    supplier_id = result['supplier_id']
    score = result['score']
    print(f"F-score: {score['f_score']}")
    print(f"Заблокирован: {score['is_blocked']}")
```

## Источники данных

### checko.ru
- Финансовые показатели: выручка, численность сотрудников
- Риск-факторы: РНП, ФССП, налоговый долг, арбитраж
- Основной источник данных (требует API ключ в `.env`)

### zakupki.gov.ru  
- Поиск компаний в системе госзакупок
- Верификация данных
- История контрактов

## Конфигурация

В `.env` необходимо установить:
```
CHECKO_API_KEY=<ваш-ключ>
```

## Архитектура

```
Service: SupplierParserService
├── CheckoSource — API checko.ru
├── ZakupkiSource — API zakupki.gov.ru
└── Supplier model (create/update + scoring)

Tasks: Celery
├── parse_supplier_by_inn() — асинхронный парсинг по ИНН
└── parse_supplier_by_name() — асинхронный поиск по названию

API: REST ViewSet
├── POST /parse-by-inn/ — очередь парсинга
├── POST /parse-by-name/ — очередь поиска
├── POST /parse-sync/ — синхронный парсинг
└── POST /{id}/refresh-score/ — пересчёт скоринга
```

## Обработка ошибок

- **Неверный ИНН** → 400 Bad Request
- **Поставщик не найден** → 400 Bad Request с сообщением
- **Поставщик уже существует** → возвращается существующий (обновляется)
- **API недоступен** → запись создаётся с частичными данными
- **Ошибка Celery** → автоматический retry до 3 раз

## Дальнейшие улучшения

- [ ] EIS API интеграция
- [ ] Кеширование результатов
- [ ] История обновлений поставщика
- [ ] Batch загрузка из CSV
- [ ] Вебхуки при завершении парсинга
