"""
Прогнозирование через Holt-Winters с явной сезонностью 12 месяцев.
"""
import logging
import random
from decimal import Decimal
from datetime import date

import numpy as np
import pandas as pd
from celery import shared_task

from .models import ForecastResult
from apps.planning.models import PurchasePlanItem

logger = logging.getLogger(__name__)


def _load_history(nomenclature_id: int) -> pd.DataFrame:
    qs = (
        PurchasePlanItem.objects
        .filter(nomenclature_id=nomenclature_id, D_i__gt=0)
        .select_related('plan')
        .order_by('plan__period_start')
        .values('plan__period_start', 'D_i')
    )
    records = [{'ds': item['plan__period_start'], 'y': float(item['D_i'])} for item in qs]
    if not records:
        return pd.DataFrame(columns=['ds', 'y'])
    df = pd.DataFrame(records)
    df['ds'] = pd.to_datetime(df['ds'])
    df = df.set_index('ds').resample('MS').sum().reset_index()
    return df


def _calculate_mape(actual, predicted):
    errors = [abs(a - p) / abs(a) for a, p in zip(actual, predicted) if a and a != 0]
    return round(sum(errors) / len(errors) * 100, 2) if errors else None


def _fit_and_forecast(series: np.ndarray, horizon: int):
    """
    Подбирает лучшую модель в зависимости от длины ряда:
    - >= 24 точек: Holt-Winters с сезонностью 12 (аддитивная)
    - >= 12 точек: Holt-Winters с трендом без сезонности
    - < 12 точек: простое экспоненциальное сглаживание
    Возвращает (forecast_array, ci_width_array)
    """
    from statsmodels.tsa.holtwinters import ExponentialSmoothing

    n = len(series)
    try:
        if n >= 24:
            model = ExponentialSmoothing(
                series,
                trend='add',
                seasonal='add',
                seasonal_periods=12,
                damped_trend=True,
                initialization_method='estimated',
            )
            fit = model.fit(optimized=True)
        elif n >= 12:
            model = ExponentialSmoothing(
                series,
                trend='add',
                seasonal=None,
                damped_trend=True,
                initialization_method='estimated',
            )
            fit = model.fit(optimized=True)
        else:
            model = ExponentialSmoothing(
                series,
                trend=None,
                seasonal=None,
                initialization_method='estimated',
            )
            fit = model.fit(optimized=True)

        forecast = fit.forecast(horizon)
        # ДИ: растёт пропорционально горизонту
        resid_std = max(float(np.std(fit.resid)), float(np.mean(series)) * 0.05)
        ci_width = resid_std * np.sqrt(np.arange(1, horizon + 1))
        return np.maximum(forecast, 0), ci_width

    except Exception as e:
        logger.warning('ExponentialSmoothing failed: %s', e)
        mean_val = float(np.mean(series[-6:]))
        return np.full(horizon, mean_val), np.full(horizon, mean_val * 0.15)


@shared_task(bind=True, name='forecasting.run_forecast')
def run_forecast(self, nomenclature_id: int, horizon_months: int = 6):
    logger.info('Forecast start: nom=%s horizon=%d', nomenclature_id, horizon_months)

    result, _ = ForecastResult.objects.update_or_create(
        nomenclature_id=nomenclature_id,
        horizon_months=horizon_months,
        defaults={
            'celery_task_id': self.request.id,
            'forecast_json': [], 'ci_lower_json': [],
            'ci_upper_json': [], 'mape': None,
        }
    )

    try:
        real_df = _load_history(nomenclature_id)
        real_count = len(real_df)

        if real_count < 3:
            result.forecast_json = []
            result.save()
            return {'error': 'Недостаточно данных (нужно >= 3 точек)'}

        series = real_df['y'].values.astype(float)

        # MAPE на тестовой выборке
        mape_value = None
        if real_count >= 6:
            split = max(4, int(real_count * 0.8))
            train = series[:split]
            test  = series[split:]
            fc_test, _ = _fit_and_forecast(train, len(test))
            mape_value = _calculate_mape(test.tolist(), fc_test.tolist())

        # Полный прогноз на всех данных
        forecast_vals, ci_width = _fit_and_forecast(series, horizon_months)

        last_date = real_df['ds'].max()

        forecast_json = []
        ci_lower_json = []
        ci_upper_json = []

        for i in range(horizon_months):
            ds = last_date + pd.DateOffset(months=i + 1)
            ds_str = str(ds.date())
            val   = round(max(0.0, float(forecast_vals[i])))
            width = round(float(ci_width[i]), 2)
            forecast_json.append({'ds': ds_str, 'value': val})
            ci_lower_json.append({'ds': ds_str, 'value': max(0.0, round(val - width))})
            ci_upper_json.append({'ds': ds_str, 'value': round(val + width)})

        history_json = [
            {'ds': str(row['ds'].date()), 'value': round(float(row['y']), 2)}
            for _, row in real_df.iterrows()
        ]

        result.forecast_json = forecast_json
        result.ci_lower_json = ci_lower_json
        result.ci_upper_json = ci_upper_json
        result.mape = Decimal(str(mape_value)) if mape_value is not None else None
        result.save()

        logger.info('Forecast done: nom=%s mape=%s points=%d real=%d',
                    nomenclature_id, mape_value, len(forecast_json), real_count)
        return {
            'nomenclature_id': nomenclature_id,
            'horizon_months': horizon_months,
            'mape': mape_value,
            'points': len(forecast_json),
            'real_data_points': real_count,
        }

    except Exception as exc:
        logger.exception('Forecast error nom=%s: %s', nomenclature_id, exc)
        result.forecast_json = []
        result.save()
        raise self.retry(exc=exc, countdown=30, max_retries=2)
