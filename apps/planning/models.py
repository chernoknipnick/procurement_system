from django.db import models
from apps.nomenclature.models import Nomenclature
from apps.suppliers.models import Supplier


class PurchasePlan(models.Model):
    STATUS_DRAFT = 'draft'
    STATUS_CALCULATED = 'calculated'
    STATUS_APPROVED = 'approved'
    STATUS_CHOICES = [
        (STATUS_DRAFT, 'Черновик'),
        (STATUS_CALCULATED, 'Рассчитан'),
        (STATUS_APPROVED, 'Утверждён'),
    ]

    period_start = models.DateField('Начало периода')
    period_end = models.DateField('Конец периода')
    status = models.CharField('Статус', max_length=15, choices=STATUS_CHOICES,
                               default=STATUS_DRAFT)
    created_by = models.ForeignKey(
        'users.User', on_delete=models.SET_NULL, null=True,
        related_name='purchase_plans', verbose_name='Создал'
    )
    created_at = models.DateTimeField('Создан', auto_now_add=True)
    external_1c_ref = models.CharField('Код в 1С (GUID)', max_length=128, blank=True)
    celery_task_id = models.CharField('ID задачи Celery', max_length=255, blank=True)

    # Параметры и результаты оптимизации (ЛП, раздел 4.1.2)
    budget = models.DecimalField('Бюджет закупки B (руб.)', max_digits=16, decimal_places=2,
                                  null=True, blank=True)
    total_cost = models.DecimalField('Совокупные затраты по ЛП (руб.)', max_digits=16,
                                      decimal_places=2, null=True, blank=True)
    lp_status = models.CharField('Статус решения ЛП', max_length=64, blank=True)

    class Meta:
        verbose_name = 'План закупок'
        verbose_name_plural = 'Планы закупок'
        db_table = 'purchase_plans'
        ordering = ['-created_at']

    def __str__(self):
        return f'План {self.period_start} – {self.period_end} [{self.get_status_display()}]'


class PurchasePlanItem(models.Model):
    """Строка плана закупок — результат MRP-расчёта по одной позиции."""
    plan = models.ForeignKey(PurchasePlan, on_delete=models.CASCADE,
                              related_name='items', verbose_name='План')
    nomenclature = models.ForeignKey(Nomenclature, on_delete=models.PROTECT,
                                      related_name='plan_items', verbose_name='Номенклатура')

    # Входные данные MRP
    D_i = models.DecimalField('Валовая потребность D_i', max_digits=14, decimal_places=4,
                               default=0)
    S_i = models.DecimalField('Текущий складской запас S_i', max_digits=14, decimal_places=4,
                               default=0)
    O_i = models.DecimalField('Открытые заказы O_i', max_digits=14, decimal_places=4,
                               default=0)

    # Результаты расчёта
    N_i = models.DecimalField('Чистая потребность N_i', max_digits=14, decimal_places=4,
                               default=0)
    SS_i = models.DecimalField('Страховой запас SS_i', max_digits=14, decimal_places=4,
                                default=0)
    ROP_i = models.DecimalField('Точка заказа ROP_i', max_digits=14, decimal_places=4,
                                 default=0)
    qty_to_order = models.DecimalField('Количество к заказу', max_digits=14, decimal_places=4,
                                        default=0)
    order_date = models.DateField('Дата размещения заказа', null=True, blank=True)

    # Рекомендуемый поставщик (доминирующий по объёму в решении ЛП; при отсутствии
    # решения — лучший по F_j)
    recommended_supplier = models.ForeignKey(
        Supplier, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='recommended_items', verbose_name='Рекомендуемый поставщик'
    )

    # Оптимальное распределение объёма между поставщиками (результат ЛП, раздел 4.1.2):
    # [{'supplier_id', 'supplier_name', 'qty', 'price', 'line_cost'}, ...]
    supplier_allocation = models.JSONField('Распределение объёма по поставщикам (ЛП)',
                                           default=list, blank=True)
    shortage = models.DecimalField('Допущенный дефицит (ед.)', max_digits=14, decimal_places=4,
                                    default=0)

    class Meta:
        verbose_name = 'Позиция плана закупок'
        verbose_name_plural = 'Позиции плана закупок'
        db_table = 'purchase_plan_items'
        unique_together = ('plan', 'nomenclature')

    def __str__(self):
        return f'{self.plan} / {self.nomenclature.code} — N_i={self.N_i}'
