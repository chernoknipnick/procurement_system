from django.db import models


class Nomenclature(models.Model):
    GROUP_CHOICES = [
        ('raw', 'Сырьё и материалы'),
        ('component', 'Комплектующие (ПКИ)'),
        ('consumable', 'Расходные материалы'),
        ('equipment', 'Оборудование'),
        ('other', 'Прочее'),
    ]

    code = models.CharField('Код МТР', max_length=50, unique=True)
    name = models.CharField('Наименование', max_length=500)
    unit = models.CharField('Единица измерения', max_length=20)
    group = models.CharField('Группа', max_length=20, choices=GROUP_CHOICES, default='component')
    norm_per_unit = models.DecimalField('Норма расхода на единицу продукции',
                                        max_digits=12, decimal_places=4, default=0)
    min_stock = models.DecimalField('Минимальный складской запас',
                                    max_digits=12, decimal_places=2, default=0)
    storage_days = models.PositiveIntegerField('Срок хранения (дней)', default=365)
    description = models.TextField('Описание / характеристики', blank=True)
    is_active = models.BooleanField('Активна', default=True)
    external_1c_ref = models.CharField('Код в 1С (GUID)', max_length=128,
                                       blank=True, db_index=True)
    synced_at = models.DateTimeField('Синхронизировано с 1С', null=True, blank=True)
    created_at = models.DateTimeField('Создана', auto_now_add=True)
    updated_at = models.DateTimeField('Обновлена', auto_now=True)

    class Meta:
        verbose_name = 'Номенклатура МТР/ПКИ'
        verbose_name_plural = 'Номенклатура МТР/ПКИ'
        db_table = 'nomenclature'
        ordering = ['code']

    def __str__(self):
        return f'{self.code} — {self.name}'
