import logging
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
from sktime.forecasting.ets import AutoETS
from sktime.forecasting.naive import NaiveForecaster

from config import MAX_TRAINING_DAYS
from database import get_forecast_training_prices
from models import Forecast, PriceRecord

logger = logging.getLogger(__name__)

SEASONAL_PERIOD_HOURS = 24 * 7
# 2 full cycles minimum - avoids attempting a fit sktime would refuse anyway.
MIN_DATA_POINTS_FOR_AUTOETS = 2 * SEASONAL_PERIOD_HOURS
_CONFIDENCE_COVERAGE = 0.9

# Why a Forecast is a Fallback Forecast (see GLOSSARY.md).
FALLBACK_FIT_FAILED = "fit_failed"
FALLBACK_PREDICT_FAILED = "predict_failed"
FALLBACK_TOO_LITTLE_HISTORY = "too_little_history"


def compute_forecast() -> Forecast:
    since = (datetime.now(timezone.utc) - timedelta(days=MAX_TRAINING_DAYS)).isoformat()
    records = get_forecast_training_prices(since=since)

    if len(records) < 2:
        raise RuntimeError("Not enough price history to generate a forecast.")

    series = resample_hourly(records)

    training_span_days = (series.index[-1] - series.index[0]).total_seconds() / 86400
    horizon_days = max(1, int(training_span_days // 2))
    fh = np.arange(1, horizon_days * 24 + 1)

    model_name, model_params, model, point_forecast, fallback_reason = _fit_and_predict(series, fh)
    lower, upper = _predict_interval(model, fh, series, point_forecast)

    timestamps = point_forecast.index
    predicted_values = point_forecast.to_numpy()
    points = [
        {
            # Explicit UTC offset - a naive string parses as local time downstream.
            "datetime": pd.Timestamp(ts, tz="UTC").isoformat(),
            "predicted": float(p),
            "lower": float(lo),
            "upper": float(hi),
        }
        for ts, p, lo, hi in zip(timestamps, predicted_values, lower, upper)
    ]

    return Forecast(
        model=model_name,
        model_params=model_params,
        points=points,
        history_count=len(records),
        fallback_reason=fallback_reason,
    )


def resample_hourly(records: list[PriceRecord]) -> pd.Series:
    # A null average means the rolling trade window was empty at this
    # reading - treated as a gap for now, same as a missing record.
    records = [r for r in records if r.average is not None]
    if len(records) < 2:
        raise ValueError("Need at least 2 records to resample.")

    series = pd.Series(
        [float(r.average) for r in records],
        index=pd.to_datetime([r.datetime for r in records], utc=True),
    ).sort_index()
    hourly = series.resample("1h").mean().ffill()
    hourly.index = hourly.index.tz_localize(None)
    return hourly


def _fit_and_predict(series: pd.Series, fh: np.ndarray) -> tuple[str, dict, object, pd.Series, str | None]:
    """Returns (model_name, model_params, model, point_forecast, fallback_reason);
    fallback_reason is None when AutoETS succeeded."""
    if len(series) < MIN_DATA_POINTS_FOR_AUTOETS:
        return _naive_fit_and_predict(series, fh, FALLBACK_TOO_LITTLE_HISTORY)

    try:
        model = AutoETS(auto=True, sp=SEASONAL_PERIOD_HOURS, n_jobs=1)
        model.fit(series)
    except Exception as error:
        logger.warning("AutoETS fit failed, falling back to NaiveForecaster: %s", error)
        return _naive_fit_and_predict(series, fh, FALLBACK_FIT_FAILED)

    try:
        point_forecast = model.predict(fh=fh)
    except Exception as error:
        logger.warning("AutoETS predict failed, falling back to NaiveForecaster: %s", error)
        return _naive_fit_and_predict(series, fh, FALLBACK_PREDICT_FAILED)

    # Encoded in the tag so snapshots stay distinguishable if this
    # value changes later.
    model_name = f"AutoETS(sp={SEASONAL_PERIOD_HOURS})"
    return model_name, {"auto": True, "sp": SEASONAL_PERIOD_HOURS}, model, point_forecast, None


def _naive_fit_and_predict(
    series: pd.Series, fh: np.ndarray, fallback_reason: str
) -> tuple[str, dict, object, pd.Series, str]:
    model = NaiveForecaster(strategy="drift")
    model.fit(series)
    return "NaiveForecaster", {"strategy": "drift"}, model, model.predict(fh=fh), fallback_reason


def _predict_interval(
    model, fh: np.ndarray, series: pd.Series, point_forecast: pd.Series
) -> tuple[np.ndarray, np.ndarray]:
    try:
        interval = model.predict_interval(fh=fh, coverage=_CONFIDENCE_COVERAGE)
        lower = interval.xs("lower", axis=1, level=-1).iloc[:, 0].to_numpy()
        upper = interval.xs("upper", axis=1, level=-1).iloc[:, 0].to_numpy()
        return lower, upper
    except Exception as error:
        logger.warning("predict_interval failed, synthesizing a fallback band: %s", error)
        resid_std = series.diff().dropna().std() or abs(series.iloc[-1]) * 0.01 or 1.0
        spread = resid_std * np.sqrt(np.arange(1, len(fh) + 1)) * 1.64
        predicted = point_forecast.to_numpy()
        return predicted - spread, predicted + spread
