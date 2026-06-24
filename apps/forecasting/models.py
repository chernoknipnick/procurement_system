from django.db import models
from apps.nomenclature.models import Nomenclature


class ForecastResult(models.Model):
    nomenclature = models.ForeignKey(
        Nomenclature, on_delete=models.CASCADE,
        related_name='forecasts', verbose_name='Номенклатура'
    )
    horizon_months = models.PositiveSmallIntegerField('Горизонт прогноза (мес.)', default=6)

    # Массивы прогноза в формате JSONB: [{ds: "2025-01", yhat: 120.5}, ...]
    forecast_json = models.JSONField('Прогноз', default=list)
    ci_lower_json = models.JSONField('Нижняя граница ДИ', default=list)
    ci_upper_json = models.JSONField('Верхняя граница ДИ', default=list)

    mape = models.DecimalField('MAPE (%)', max_digits=6, decimal_places=2, null=True, blank=True)
    # Какая модель фактически применена — деградация при нехватке истории видна явно,
    # а не только в логах (см. apps.forecasting.tasks._fit_and_forecast).
    model_used = models.CharField('Использованная модель', max_length=30, blank=True)
    calculated_at = models.DateTimeField('Рассчитан', auto_now=True)
    celery_task_id = models.CharField('ID задачи Celery', max_length=255, blank=True)

    class Meta:
        verbose_name = 'Результат прогноза'
        verbose_name_plural = 'Результаты прогнозов'
        db_table = 'forecast_results'
        ordering = ['-calculated_at']
        # Последний прогноз по позиции + горизонту
        get_latest_by = 'calculated_at'

    def __str__(self):
        mape_str = f', MAPE={self.mape}%' if self.mape is not None else ''
        return f'Прогноз: {self.nomenclature.code}, {self.horizon_months} мес.{mape_str}'
