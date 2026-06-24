# Интеграция с 1С:Предприятие 8.3 (модуль `apps.integration`)

Слой обмена между системой закупок (Django/Celery) и 1С:Предприятие 8.3
(управляемые формы). **Все расчёты остаются на Python**; 1С выступает системой
хранения мастер-данных и приёмником результатов.

## Роли сторон

| Данные | Направление | Кто инициирует | Периодичность |
|---|---|---|---|
| Номенклатура (зеркало Django→1С) | Django → 1С | Django (`push_master_to_1c`) | по требованию (наполнение/выравнивание) |
| Поставщики (зеркало Django→1С) | Django → 1С | Django (`push_master_to_1c`) | по требованию |
| Номенклатура | 1С → Django | 1С (HTTP-сервис 1С зовёт Django) | по изменению + регламентно |
| Остатки по складам | 1С → Django | 1С | регламентно (напр. раз в час) |
| Поставщики (контрагенты) | 1С → Django | 1С | по изменению |
| Цены / условия | 1С → Django | 1С | регламентно |
| Заявка на закупку | Django → 1С | Django (при утверждении) | по событию |
| Заявка, созданная в 1С | 1С → Django | 1С (документ ЗаявкаНаЗакупку) | по кнопке «Выгрузить всё» |
| План закупок | Django → 1С | Django (при утверждении плана) | по событию |
| Прогноз потребности | Django → 1С | Django (после расчёта Holt-Winters) | по событию |
| ТЗ (присоединённый файл) | Django → 1С | Django | по кнопке/событию (зарезервировано, не реализовано) |

## Безопасность

- **1С → Django**: каждый запрос несёт заголовок `X-1C-Api-Key: <ключ>`
  (значение из `ONEC_INBOUND_API_KEY`). Неверный/отсутствующий ключ → `403`.
- **Django → 1С**: HTTP Basic (`ONEC_USER`/`ONEC_PASSWORD`) к публикованному
  HTTP-сервису 1С на `ONEC_BASE_URL`.

## Эндпоинты Django (вызывает 1С)

Все принимают `POST {"items": [ ... ]}` (можно одну запись или пачку) и
отвечают `{"created": N, "updated": N, "errors": N}`. Идемпотентны по
внешнему коду (`external_ref` — GUID объекта 1С).

```
POST /api/integration/in/nomenclature/
POST /api/integration/in/stock/
POST /api/integration/in/suppliers/
POST /api/integration/in/prices/
POST /api/integration/in/requests/  # заявки, созданные в 1С
GET  /api/integration/health/      # статус интеграции
POST /api/integration/ping-1c/     # Django проверяет доступность 1С
```

### Контракт: номенклатура (1С → Django)

```json
{ "items": [
  { "external_ref": "a1b2c3-...-guid1С",
    "code": "MTR-001", "name": "Подшипник 6204", "unit": "шт",
    "group": "component", "norm_per_unit": 0.5, "min_stock": 10,
    "storage_days": 365, "description": "", "is_active": true }
] }
```
`group` ∈ `raw | component | consumable | equipment | other`.

### Контракт: остатки по складам (1С → Django)

```json
{ "items": [
  { "nomenclature_ref": "<guid номенклатуры 1С>",
    "warehouse_code": "SK-01", "warehouse_name": "Центральный",
    "quantity": 25, "reserved": 5, "in_transit": 10 }
] }
```

### Контракт: поставщики (1С → Django)

```json
{ "items": [
  { "external_ref": "<guid контрагента 1С>",
    "name": "ООО Поставщик", "inn": "7701234567", "ogrn": "...",
    "address": "...", "contacts": "...", "status": "active" }
] }
```
`status` ∈ `active | blocked`.

### Контракт: цены/условия (1С → Django)

```json
{ "items": [
  { "supplier_ref": "<guid поставщика>", "nomenclature_ref": "<guid номенклатуры>",
    "price": 1200.50, "min_batch": 1, "lead_time_days": 14, "max_qty": null }
] }
```

### Контракт: заявка, созданная в 1С (1С → Django)

Заявки, заведённые непосредственно в 1С (документ `ЗаявкаНаЗакупку`), принимаются
идемпотентно по `external_ref` (GUID документа). У такой заявки нет пользователя
Django-инициатора (`initiator = NULL`) — она сразу попадает в статус
`pending_finance`, как уже поданная на согласование.

```json
{ "items": [
  { "external_ref": "<guid документа 1С>", "number": "АА-000123",
    "items": [
      { "nomenclature_ref": "<guid номенклатуры>", "nomenclature_code": "MTR-001",
        "qty": 10, "price": 150.50, "supplier_ref": "<guid поставщика>",
        "lead_time_days": 7 } ] }
] }
```
Сопоставление позиции — по `nomenclature_ref`, при отсутствии — по `nomenclature_code`.
Номер документа 1С сохраняется в `PurchaseRequest.external_1c_number` — для сверки
с тем, что видно в 1С.

## Методы HTTP-сервиса 1С (вызывает Django)

Базовый URL — `ONEC_BASE_URL` (напр. `http://1c-server/exchange`).
Тело — JSON, ответ ожидается `{"ref": "<GUID документа 1С>", ...}`.

```
POST {base}/request       # утверждённая заявка на закупку — реализовано
POST {base}/plan          # план закупок (MRP) — реализовано
POST {base}/forecast      # прогноз потребности (регистр сведений) — реализовано
POST {base}/attachment    # присоединённый файл (ТЗ DOCX, base64) — зарезервировано, НЕ реализовано
POST {base}/ping          # проверка доступности — реализовано
POST {base}/in-nomenclature # приём мастер-номенклатуры Django→1С — реализовано
POST {base}/in-suppliers    # приём мастер-контрагентов Django→1С — реализовано
```

### Зеркало мастер-данных Django → 1С

Команда `python manage.py push_master_to_1c` выгружает всю номенклатуру и
контрагентов в 1С. 1С создаёт/обновляет элементы справочников (сопоставление по
GUID → по коду/ИНН → создание) и **возвращает GUID-ы**, которые Django пишет
обратно в `external_1c_ref`. Так связь становится идемпотентной в обе стороны:
повторный запуск ничего не дублирует, а позиции, изначально заведённые в Django
(без GUID), получают код 1С и далее матчатся по нему. Контракт ответа:
`{"items": [{"code": "...", "ref": "<GUID>"}]}` (для контрагентов — по `inn`).

Клиент `OneCClient.push_attachment()` существует в коде, но в outbox-диспетчере
нет операции, которая бы его вызывала, и метод `/attachment` в 1С не создан —
это задел на будущее (выгрузка ТЗ DOCX к документу 1С), не текущий функционал.

### Контракт: заявка (Django → 1С)

```json
{ "local_id": 1, "number": "RES-2026-001",
  "date": "2026-06-18T10:00:00+03:00", "status": "approved",
  "initiator": "Иванов И.И.", "approver": "Петров П.П.",
  "plan_ref": "<guid плана>", "total_amount": 18007.50,
  "items": [
    { "nomenclature_ref": "<guid>", "nomenclature_code": "MTR-001",
      "nomenclature_name": "Подшипник 6204", "qty": 15, "price": 1200.50,
      "line_total": 18007.50, "supplier_ref": "<guid>",
      "supplier_name": "ООО Поставщик", "lead_time_days": 14 } ] }
```

### Контракт: план закупок (Django → 1С)

Создаётся действием «Утвердить план» (`PurchasePlan.status: calculated → approved`).

```json
{ "local_id": 3, "period_start": "2026-07-01", "period_end": "2026-09-30",
  "status": "approved", "created_by": "Иванов И.И.",
  "created_at": "2026-06-23T10:00:00+03:00",
  "items": [
    { "nomenclature_ref": "<guid>", "nomenclature_code": "MTR-001",
      "nomenclature_name": "Подшипник 6204",
      "gross_requirement": "150.0000", "stock": "20.0000", "open_orders": "0.0000",
      "net_requirement": "130.0000", "safety_stock": "15.0000",
      "reorder_point": "35.0000", "qty_to_order": "130.0000",
      "order_date": "2026-07-10",
      "supplier_ref": "<guid>", "supplier_name": "ООО Поставщик" } ] }
```

### Контракт: прогноз потребности (Django → 1С)

Выгружается автоматически после каждого расчёта Holt-Winters (`forecasting.run_forecast`).

```json
{ "local_id": 7, "nomenclature_ref": "<guid>", "nomenclature_code": "MTR-001",
  "nomenclature_name": "Подшипник 6204", "horizon_months": 6,
  "forecast": [ { "ds": "2026-07-01", "value": 120 }, ... ],
  "ci_lower": [ { "ds": "2026-07-01", "value": 95 }, ... ],
  "ci_upper": [ { "ds": "2026-07-01", "value": 145 }, ... ],
  "mape": "8.40", "calculated_at": "2026-06-23T10:05:00+03:00" }
```

## Надёжная доставка в 1С (Outbox)

Исходящие сообщения не отправляются напрямую из веб-запроса. При утверждении
заявки создаётся запись `OutboxMessage` (в той же транзакции, через
`transaction.on_commit`). Регламентная Celery-задача `integration.process_outbox`
(каждые 2 минуты, см. `CELERY_BEAT_SCHEDULE`) отправляет накопленные сообщения;
при сбое 1С увеличивает счётчик попыток и повторяет (до 5 раз). Так выгрузка
переживает временную недоступность 1С.

Ручной запуск отправки:
```
python manage.py sync_1c_outbox
```

## Журнал и диагностика

- `SyncLog` — каждая операция обмена (направление, сущность, статус, ошибка).
- `OutboxMessage` — очередь исходящих, с действием «Повторить отправку» в админке.
- `StockBalance` — остатки по складам, пришедшие из 1С.

Всё доступно в Django-admin (раздел «Интеграция с 1С»).

## Переменные окружения

См. `.env.example`, блок «Интеграция с 1С». Ключевые:
`ONEC_BASE_URL`, `ONEC_USER`, `ONEC_PASSWORD`, `ONEC_INBOUND_API_KEY`.

Если `ONEC_BASE_URL` пуст — исходящий обмен молча пропускается (система
работает автономно), входящие эндпоинты при этом продолжают принимать данные.
