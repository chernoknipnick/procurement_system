"""
Модели интеграционного слоя обмена с 1С:Предприятие 8.3.

Слой не дублирует прикладные данные, а добавляет:
  * StockBalance     — остатки по складам, приходящие ИЗ 1С (в типовой системе
                       хранилось только min_stock, спецификация требует разбивку
                       по складам);
  * SyncLog          — журнал каждой операции обмена (аудит, идемпотентность,
                       диагностика);
  * OutboxMessage    — очередь исходящих сообщений в 1С (надёжная доставка:
                       при недоступности 1С сообщение остаётся и переотправляется).

Сопоставление объектов Django ↔ 1С выполняется по внешнему коду (GUID 1С),
который хранится в полях external_1c_ref добавленных моделей (см. миграцию
0002 этого приложения, патчащую существующие таблицы).
"""
from django.db import models


class SyncDirection(models.TextChoices):
    INBOUND = 'in', 'Из 1С в систему'
    OUTBOUND = 'out', 'Из системы в 1С'


class SyncStatus(models.TextChoices):
    OK = 'ok', 'Успешно'
    ERROR = 'error', 'Ошибка'
    SKIPPED = 'skipped', 'Пропущено'


class StockBalance(models.Model):
    """Остаток номенклатуры на складе. Мастер-данные из 1С.

    Уникальность по паре (номенклатура, склад). При каждом обмене запись
    обновляется (upsert), а не накапливается.
    """
    nomenclature = models.ForeignKey(
        'nomenclature.Nomenclature', on_delete=models.CASCADE,
        related_name='stock_balances', verbose_name='Номенклатура',
    )
    warehouse_code = models.CharField('Код склада (1С)', max_length=50)
    warehouse_name = models.CharField('Наименование склада', max_length=255, blank=True)
    quantity = models.DecimalField('Остаток', max_digits=16, decimal_places=4, default=0)
    reserved = models.DecimalField('Резерв', max_digits=16, decimal_places=4, default=0)
    in_transit = models.DecimalField('В пути (ожид. приход)', max_digits=16, decimal_places=4,
                                     default=0)
    synced_at = models.DateTimeField('Синхронизировано', auto_now=True)

    class Meta:
        verbose_name = 'Остаток на складе (из 1С)'
        verbose_name_plural = 'Остатки по складам (из 1С)'
        db_table = 'integration_stock_balance'
        unique_together = ('nomenclature', 'warehouse_code')
        ordering = ['nomenclature', 'warehouse_code']

    def __str__(self):
        return f'{self.nomenclature.code} @ {self.warehouse_code}: {self.quantity}'

    @property
    def available(self):
        """Доступный остаток = остаток − резерв."""
        return (self.quantity or 0) - (self.reserved or 0)


class SyncLog(models.Model):
    """Журнал операций обмена с 1С. Одна запись = один объект в одной операции."""
    direction = models.CharField('Направление', max_length=4, choices=SyncDirection.choices)
    entity = models.CharField('Сущность', max_length=64)
    external_ref = models.CharField('Внешний код (1С)', max_length=128, blank=True)
    local_id = models.CharField('Локальный ID', max_length=64, blank=True)
    status = models.CharField('Статус', max_length=8, choices=SyncStatus.choices)
    message = models.TextField('Сообщение / ошибка', blank=True)
    payload = models.JSONField('Полезная нагрузка', default=dict, blank=True)
    created_at = models.DateTimeField('Время', auto_now_add=True)

    class Meta:
        verbose_name = 'Запись обмена с 1С'
        verbose_name_plural = 'Журнал обмена с 1С'
        db_table = 'integration_sync_log'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['entity', 'external_ref']),
            models.Index(fields=['-created_at']),
        ]

    def __str__(self):
        return f'[{self.get_direction_display()}] {self.entity} {self.external_ref} — {self.status}'


class OutboxMessage(models.Model):
    """Исходящее сообщение в 1С с гарантией доставки (transactional outbox).

    Прикладной код пишет сюда сообщение в той же транзакции, что и бизнес-данные.
    Фоновая задача забирает PENDING-сообщения и отправляет в HTTP-сервис 1С;
    при сбое увеличивает attempts и оставляет для повторной отправки.
    """
    STATUS_PENDING = 'pending'
    STATUS_SENT = 'sent'
    STATUS_FAILED = 'failed'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Ожидает отправки'),
        (STATUS_SENT, 'Отправлено'),
        (STATUS_FAILED, 'Ошибка (исчерпаны попытки)'),
    ]

    entity = models.CharField('Сущность', max_length=64)
    operation = models.CharField('Операция', max_length=64)
    local_id = models.CharField('Локальный ID', max_length=64)
    payload = models.JSONField('Полезная нагрузка', default=dict)
    status = models.CharField('Статус', max_length=10, choices=STATUS_CHOICES,
                              default=STATUS_PENDING)
    attempts = models.PositiveSmallIntegerField('Попыток отправки', default=0)
    last_error = models.TextField('Последняя ошибка', blank=True)
    external_ref = models.CharField('Код в 1С (после отправки)', max_length=128, blank=True)
    created_at = models.DateTimeField('Создано', auto_now_add=True)
    sent_at = models.DateTimeField('Отправлено', null=True, blank=True)

    class Meta:
        verbose_name = 'Исходящее сообщение в 1С'
        verbose_name_plural = 'Очередь исходящих в 1С'
        db_table = 'integration_outbox'
        ordering = ['created_at']
        indexes = [models.Index(fields=['status', 'created_at'])]

    def __str__(self):
        return f'{self.entity}.{self.operation} #{self.local_id} [{self.status}]'
