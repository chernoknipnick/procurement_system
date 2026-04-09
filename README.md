# Система управления закупками МТР и ПКИ

Веб-приложение для автоматизации закупочной деятельности производственного предприятия.

## Стек технологий

| Компонент | Технология |
|-----------|-----------|
| Backend | Python 3.11 + Django 4.2 + DRF 3.14 |
| БД | PostgreSQL 15 |
| Очередь | Celery 5.3 + Redis 7.0 |
| ML | Prophet 1.1 + scikit-learn 1.3 |
| LLM | Ollama 0.3.x + Mistral 7B (локально) |
| Frontend | Bootstrap 5.3 + Chart.js 4.x |
| Деплой | Docker 24.x + Docker Compose 2.x |

## Быстрый старт

```bash
# 1. Клонировать репозиторий
git clone <адрес репозитория>
cd procurement_system

# 2. Создать файл конфигурации
cp .env.example .env
# Заполнить: SECRET_KEY, DB_PASSWORD, CHECKO_API_KEY

# 3. Собрать и запустить все контейнеры
docker compose up -d --build

# 4. Применить миграции БД
docker compose exec web python manage.py migrate

# 5. Создать администратора
docker compose exec web python manage.py createsuperuser

# 6. Загрузить языковую модель (~4 ГБ, нужно подождать)
docker compose exec ollama ollama pull mistral

# 7. Собрать статические файлы
docker compose exec web python manage.py collectstatic --noinput
```

Система доступна по адресу: **http://localhost**

## Структура проекта

```
procurement_system/
├── config/                  # Настройки Django, Celery, URLs
├── apps/
│   ├── users/               # Аутентификация, роли
│   ├── nomenclature/        # Справочник МТР и ПКИ
│   ├── suppliers/           # Реестр поставщиков, скоринг
│   ├── planning/            # MRP-расчёт
│   ├── forecasting/         # Прогнозирование Prophet
│   ├── llm/                 # Генерация ТЗ через Ollama
│   └── requests/            # Заявки и согласование
├── templates/               # HTML-шаблоны
├── docker/                  # Dockerfile, nginx.conf, entrypoint.sh
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## Роли пользователей

| Роль | Доступ |
|------|--------|
| Снабженец | Номенклатура, Планирование, Прогноз, Генерация ТЗ, Поставщики, Создание заявок |
| Финансист | Просмотр планов и заявок, Согласование (бюджет) |
| Руководитель ОМТС | Все модули, утверждение заявок |
| Администратор | Полный доступ + управление пользователями |

## Требования к серверу

- CPU: 4+ ядра (рекомендуется 8)
- RAM: **не менее 16 ГБ** (обязательно для Mistral 7B)
- Диск: 100+ ГБ
- ОС: Ubuntu Server 22.04 LTS
- ПО: Docker 24.x, Docker Compose 2.x

## Переменные окружения (.env)

| Переменная | Описание |
|-----------|---------|
| `SECRET_KEY` | Секретный ключ Django |
| `DEBUG` | Режим отладки (False в production) |
| `DB_PASSWORD` | Пароль PostgreSQL |
| `CHECKO_API_KEY` | API-ключ checko.ru |
| `OLLAMA_MODEL` | Имя модели (по умолчанию: mistral) |
