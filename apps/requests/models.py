from django.db import models
from apps.nomenclature.models import Nomenclature
from apps.suppliers.models import Supplier
from apps.planning.models import PurchasePlan


class PurchaseRequest(models.Model):
    STATUS_DRAFT = 'draft'
    STATUS_PENDING_FINANCE = 'pending_finance'
    STATUS_PENDING_HEAD = 'pending_head'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_CHOICES = [
        (STATUS_DRAFT, 'Черновик'),
        (STATUS_PENDING_FINANCE, 'На согласовании (финансист)'),
        (STATUS_PENDING_HEAD, 'На согласовании (руководитель)'),
        (STATUS_APPROVED, 'Утверждена'),
        (STATUS_REJECTED, 'Отклонена'),
    ]

    plan = models.ForeignKey(PurchasePlan, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='requests', verbose_name='План закупок')
    status = models.CharField('Статус', max_length=20, choices=STATUS_CHOICES,
                               default=STATUS_DRAFT)
    # null=True: заявки, созданные в 1С и принятые в Django, не имеют пользователя Django.
    initiator = models.ForeignKey(
        'users.User', on_delete=models.PROTECT, null=True, blank=True,
        related_name='initiated_requests', verbose_name='Инициатор'
    )
    approver = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='approved_requests', verbose_name='Утвердил'
    )
    external_1c_ref = models.CharField('Код в 1С (GUID)', max_length=128, blank=True)
    external_1c_number = models.CharField('Номер документа в 1С', max_length=50, blank=True)
    reject_reason = models.TextField('Причина отклонения', blank=True)
    created_at = models.DateTimeField('Создана', auto_now_add=True)
    updated_at = models.DateTimeField('Обновлена', auto_now=True)

    class Meta:
        verbose_name = 'Заявка на закупку'
        verbose_name_plural = 'Заявки на закупку'
        db_table = 'purchase_requests'
        ordering = ['-created_at']

    def __str__(self):
        return f'Заявка №{self.pk} [{self.get_status_display()}]'

    def total_amount(self):
        return sum(
            (item.qty * item.price for item in self.items.all()),
            start=0
        )


class PurchaseRequestItem(models.Model):
    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE,
                                 related_name='items', verbose_name='Заявка')
    nomenclature = models.ForeignKey(Nomenclature, on_delete=models.PROTECT,
                                      related_name='request_items', verbose_name='Номенклатура')
    qty = models.DecimalField('Количество', max_digits=14, decimal_places=4)
    supplier = models.ForeignKey(Supplier, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name='request_items', verbose_name='Поставщик')
    price = models.DecimalField('Цена за единицу', max_digits=14, decimal_places=2, default=0)
    lead_time_days = models.PositiveIntegerField('Срок поставки (дней)', default=0)

    class Meta:
        verbose_name = 'Позиция заявки'
        verbose_name_plural = 'Позиции заявки'
        db_table = 'purchase_request_items'

    def __str__(self):
        return f'{self.request} / {self.nomenclature.code}'

    def line_total(self):
        return self.qty * self.price


class RequestStatusLog(models.Model):
    """Журнал изменений статуса заявки."""
    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE,
                                 related_name='status_log', verbose_name='Заявка')
    user = models.ForeignKey('users.User', on_delete=models.SET_NULL, null=True,
                              verbose_name='Пользователь')
    old_status = models.CharField('Предыдущий статус', max_length=20, blank=True)
    new_status = models.CharField('Новый статус', max_length=20)
    comment = models.TextField('Комментарий', blank=True)
    created_at = models.DateTimeField('Дата изменения', auto_now_add=True)

    class Meta:
        verbose_name = 'Запись журнала заявки'
        verbose_name_plural = 'Журнал заявок'
        db_table = 'request_status_log'
        ordering = ['created_at']

    def __str__(self):
        return f'Заявка №{self.request_id}: {self.old_status} → {self.new_status}'
