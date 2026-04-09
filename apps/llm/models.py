from django.db import models
from apps.nomenclature.models import Nomenclature


class GeneratedDocument(models.Model):
    STATUS_PENDING = 'pending'
    STATUS_DONE    = 'done'
    STATUS_ERROR   = 'error'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'В обработке'),
        (STATUS_DONE,    'Готово'),
        (STATUS_ERROR,   'Ошибка'),
    ]

    nomenclature = models.ForeignKey(
        Nomenclature, on_delete=models.PROTECT,
        related_name='generated_docs', verbose_name='Номенклатура'
    )

    # Параметры закупки (заполняются из формы или плана)
    qty           = models.DecimalField('Количество', max_digits=14, decimal_places=2, default=1)
    unit          = models.CharField('Единица измерения', max_length=20, blank=True)
    lead_time     = models.PositiveIntegerField('Срок поставки (дней)', default=30)
    delivery_place= models.CharField('Место поставки', max_length=255,
                                      default='Склад предприятия')
    supplier_name = models.CharField('Наименование поставщика', max_length=500, blank=True)
    price         = models.DecimalField('Цена за единицу (руб.)', max_digits=14,
                                         decimal_places=2, null=True, blank=True)
    gost_requirements = models.TextField('Требования ГОСТ / НТД', blank=True)
    special_requirements = models.TextField('Особые требования', blank=True)

    # Ссылка на план закупок (если ТЗ создаётся из плана)
    plan_item = models.ForeignKey(
        'planning.PurchasePlanItem', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='tz_docs',
        verbose_name='Позиция плана закупок'
    )

    prompt_text    = models.TextField('Промпт', blank=True)
    generated_text = models.TextField('Сгенерированный текст ТЗ', blank=True)
    docx_filename  = models.CharField('Имя файла DOCX', max_length=255, blank=True)
    status         = models.CharField('Статус', max_length=10, choices=STATUS_CHOICES,
                                       default=STATUS_PENDING)
    error_message  = models.TextField('Сообщение об ошибке', blank=True)
    created_by     = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True,
        related_name='generated_docs', verbose_name='Создал'
    )
    created_at     = models.DateTimeField('Создан', auto_now_add=True)
    celery_task_id = models.CharField('ID задачи Celery', max_length=255, blank=True)

    class Meta:
        verbose_name = 'Сгенерированное ТЗ'
        verbose_name_plural = 'Сгенерированные ТЗ'
        db_table = 'generated_documents'
        ordering = ['-created_at']

    def __str__(self):
        return f'ТЗ для {self.nomenclature.code} [{self.get_status_display()}]'
