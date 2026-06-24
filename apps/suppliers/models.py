from django.db import models
from apps.nomenclature.models import Nomenclature


class Supplier(models.Model):
    STATUS_ACTIVE = 'active'
    STATUS_BLOCKED = 'blocked'
    STATUS_CHOICES = [
        (STATUS_ACTIVE, 'Активен'),
        (STATUS_BLOCKED, 'Заблокирован'),
    ]

    name = models.CharField('Наименование организации', max_length=500)
    inn = models.CharField('ИНН', max_length=12, unique=True)
    ogrn = models.CharField('ОГРН', max_length=15, blank=True)
    address = models.TextField('Юридический адрес', blank=True)
    contacts = models.TextField('Контактные данные', blank=True)
    status = models.CharField('Статус', max_length=10, choices=STATUS_CHOICES,
                               default=STATUS_ACTIVE)

    # Данные из checko.ru
    rnp_flag = models.BooleanField('В реестре недобросовестных поставщиков', default=False)
    arbitrage_count = models.PositiveIntegerField('Количество арбитражных дел', default=0)
    fssp_flag = models.BooleanField('Исполнительные производства ФССП', default=False)
    tax_debt_flag = models.BooleanField('Налоговая задолженность', default=False)
    employee_count = models.PositiveIntegerField('Численность сотрудников', default=0)
    company_age_years = models.DecimalField('Возраст компании (лет)',
                                             max_digits=5, decimal_places=1, default=0)
    annual_revenue = models.DecimalField('Годовая выручка (тыс. руб.)',
                                          max_digits=18, decimal_places=2, default=0)

    external_1c_ref = models.CharField('Код в 1С (GUID)', max_length=128,
                                       blank=True, db_index=True)
    synced_at = models.DateTimeField('Синхронизировано с 1С', null=True, blank=True)
    risk_updated_at = models.DateTimeField('Дата обновления риска', null=True, blank=True)
    created_at = models.DateTimeField('Создан', auto_now_add=True)
    updated_at = models.DateTimeField('Обновлён', auto_now=True)

    class Meta:
        verbose_name = 'Поставщик'
        verbose_name_plural = 'Поставщики'
        db_table = 'suppliers'
        ordering = ['name']

    def __str__(self):
        return f'{self.name} (ИНН: {self.inn})'

    def is_blocked(self):
        return self.status == self.STATUS_BLOCKED


class SupplierNomenclature(models.Model):
    """Позиции, которые поставляет поставщик — с ценой и сроком."""
    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE,
                                  related_name='nomenclatures', verbose_name='Поставщик')
    nomenclature = models.ForeignKey(Nomenclature, on_delete=models.CASCADE,
                                      related_name='suppliers', verbose_name='Номенклатура')
    price = models.DecimalField('Цена за единицу (руб.)', max_digits=14, decimal_places=2)
    min_batch = models.DecimalField('Минимальная партия', max_digits=12, decimal_places=2,
                                     default=1)
    lead_time_days = models.PositiveIntegerField('Срок поставки (дней)')
    max_qty = models.DecimalField('Максимальный объём поставки', max_digits=12, decimal_places=2,
                                   null=True, blank=True)
    updated_at = models.DateTimeField('Обновлено', auto_now=True)

    class Meta:
        verbose_name = 'Номенклатура поставщика'
        verbose_name_plural = 'Номенклатура поставщиков'
        db_table = 'supplier_nomenclature'
        unique_together = ('supplier', 'nomenclature')

    def __str__(self):
        return f'{self.supplier.name} / {self.nomenclature.name}'


class SupplierScore(models.Model):
    """Результаты скоринга поставщика по формулам раздела 6.3 ТЗ."""
    supplier = models.OneToOneField(Supplier, on_delete=models.CASCADE,
                                     related_name='score', verbose_name='Поставщик')

    # Веса критериев скоринга Q_j
    w1 = models.DecimalField('w1 — выручка', max_digits=4, decimal_places=2, default='0.30')
    w2 = models.DecimalField('w2 — стаж', max_digits=4, decimal_places=2, default='0.25')
    w3 = models.DecimalField('w3 — сотрудники', max_digits=4, decimal_places=2, default='0.15')
    w4 = models.DecimalField('w4 — цена', max_digits=4, decimal_places=2, default='0.15')
    w5 = models.DecimalField('w5 — история сотрудничества', max_digits=4, decimal_places=2,
                              default='0.15')

    # Нормализованные значения критериев скоринга v1..v5
    v1 = models.DecimalField('v1', max_digits=6, decimal_places=4, default=0)
    v2 = models.DecimalField('v2', max_digits=6, decimal_places=4, default=0)
    v3 = models.DecimalField('v3', max_digits=6, decimal_places=4, default=0)
    v4 = models.DecimalField('v4', max_digits=6, decimal_places=4, default=0)
    # v5 — нормализованное число прошлых (не отклонённых) заявок с этим поставщиком.
    v5 = models.DecimalField('v5 — история сотрудничества', max_digits=6, decimal_places=4, default=0)

    # Показатели риска r1..r9 (бинарные / нормализованные)
    r1 = models.DecimalField('r1 — РНП', max_digits=4, decimal_places=2, default=0)
    r2 = models.DecimalField('r2 — ФССП', max_digits=4, decimal_places=2, default=0)
    r3 = models.DecimalField('r3 — налоговый долг', max_digits=4, decimal_places=2, default=0)
    r4 = models.DecimalField('r4 — арбитраж', max_digits=4, decimal_places=2, default=0)
    r5 = models.DecimalField('r5 — возраст < 1 года', max_digits=4, decimal_places=2, default=0)
    r6 = models.DecimalField('r6 — нет сотрудников', max_digits=4, decimal_places=2, default=0)
    r7 = models.DecimalField('r7 — нет выручки', max_digits=4, decimal_places=2, default=0)
    r8 = models.DecimalField('r8', max_digits=4, decimal_places=2, default=0)
    r9 = models.DecimalField('r9', max_digits=4, decimal_places=2, default=0)

    # Итоговые показатели
    q_score = models.DecimalField('Скоринговый рейтинг Q_j',
                                   max_digits=6, decimal_places=4, default=0)
    r_index = models.DecimalField('Индекс риска R_j',
                                   max_digits=6, decimal_places=4, default=0)
    f_score = models.DecimalField('Итоговая оценка F_j',
                                   max_digits=8, decimal_places=4, default=0)

    calculated_at = models.DateTimeField('Рассчитан', auto_now=True)

    class Meta:
        verbose_name = 'Скоринг поставщика'
        verbose_name_plural = 'Скоринг поставщиков'
        db_table = 'supplier_scores'

    def __str__(self):
        return f'Скоринг: {self.supplier.name} | Q={self.q_score} R={self.r_index} F={self.f_score}'
