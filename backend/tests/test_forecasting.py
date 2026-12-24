from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sktime.forecasting.naive import NaiveForecaster

from forecasting import (
    FALLBACK_FIT_FAILED,
    FALLBACK_PREDICT_FAILED,
    FALLBACK_TOO_LITTLE_HISTORY,
    MIN_DATA_POINTS_FOR_AUTOETS,
    compute_forecast,
    resample_hourly,
)
from models import PriceRecord


def _hourly_records(n_hours: int, value_fn=lambda i: 1000.0, start=None) -> list[PriceRecord]:
    start = start or datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [
        PriceRecord(
            id=i,
            datetime=(start + timedelta(hours=i)).isoformat(),
            average=value_fn(i),
            buy100M=1,
            buy1B=1,
            buy10B=1,
            sell100M=1,
            sell1B=1,
            sell10B=1,
            notes="",
        )
        for i in range(n_hours)
    ]


def test_resample_hourly_requires_at_least_two_records():
    with pytest.raises(ValueError):
        resample_hourly(_hourly_records(1))


def test_resample_hourly_forward_fills_a_mid_series_gap():
    records = _hourly_records(10)
    # Drop hours 4 and 5, leaving a gap - timestamps 0,1,2,3,6,7,8,9.
    sparse = [r for r in records if r.id not in (4, 5)]

    series = resample_hourly(sparse)

    assert len(series) == 10  # no gaps in the resulting hourly index
    assert series.iloc[4] == series.iloc[3]  # forward-filled from the last real value
    assert series.iloc[5] == series.iloc[3]


def test_resample_hourly_treats_null_average_as_a_gap():
    # A null average (the rolling trade window was empty) is a real
    # reading, not a missing record - but still forward-filled the same way.
    records = _hourly_records(10)
    records[4].average = None
    records[5].average = None

    series = resample_hourly(records)

    assert len(series) == 10
    assert series.iloc[4] == series.iloc[3]
    assert series.iloc[5] == series.iloc[3]


@patch("forecasting.AutoETS", side_effect=RuntimeError("mocked - avoids a real multi-second sp=168 fit"))
@patch("forecasting.get_forecast_training_prices")
def test_compute_forecast_horizon_derived_from_training_span(mock_get, mock_autoets):
    # 40 days -> training_span_days = 39 -> horizon_days = max(1, 39 // 2) = 19
    # -> 19*24 points. Computed before model fitting, so forcing the Naive
    # fallback doesn't affect this assertion.
    mock_get.return_value = _hourly_records(40 * 24, value_fn=lambda i: 1000.0 + i * 0.01)

    forecast = compute_forecast()

    assert len(forecast.points) == 19 * 24


@patch("forecasting.get_forecast_training_prices")
def test_compute_forecast_short_span_still_produces_at_least_one_day(mock_get):
    mock_get.return_value = _hourly_records(2 * 24, value_fn=lambda i: 1000.0 + i * 0.01)

    forecast = compute_forecast()

    assert len(forecast.points) >= 24


@patch("forecasting.AutoETS", side_effect=RuntimeError("mocked - output shape is model-agnostic"))
@patch("forecasting.get_forecast_training_prices")
def test_compute_forecast_points_are_structurally_valid(mock_get, mock_autoets):
    # Output-assembly code under test doesn't depend on which model
    # produced predict()/predict_interval(), so forcing the Naive path
    # still covers it.
    mock_get.return_value = _hourly_records(
        MIN_DATA_POINTS_FOR_AUTOETS + 24, value_fn=lambda i: 1000.0 + i * 0.05
    )

    forecast = compute_forecast()

    timestamps = [p["datetime"] for p in forecast.points]
    assert timestamps == sorted(timestamps)
    assert len(set(timestamps)) == len(timestamps)
    # Naive strings parse as local time downstream, not UTC.
    assert all(datetime.fromisoformat(t).tzinfo is not None for t in timestamps)
    for p in forecast.points:
        assert p["lower"] <= p["predicted"] + 1e-6
        assert p["predicted"] <= p["upper"] + 1e-6


@patch("forecasting.get_forecast_training_prices")
def test_compute_forecast_falls_back_to_naive_below_min_points(mock_get):
    mock_get.return_value = _hourly_records(MIN_DATA_POINTS_FOR_AUTOETS - 1)

    forecast = compute_forecast()

    assert forecast.model == "NaiveForecaster"
    assert forecast.fallback_reason == FALLBACK_TOO_LITTLE_HISTORY


@patch("forecasting.AutoETS", side_effect=RuntimeError("mocked - a real degenerate-series crash is slow to reproduce"))
@patch("forecasting.get_forecast_training_prices")
def test_compute_forecast_falls_back_cleanly_on_degenerate_series(mock_get, mock_autoets):
    mock_get.return_value = _hourly_records(MIN_DATA_POINTS_FOR_AUTOETS + 24, value_fn=lambda i: 1000.0)

    forecast = compute_forecast()

    assert forecast.model == "NaiveForecaster"
    assert forecast.fallback_reason == FALLBACK_FIT_FAILED
    assert len(forecast.points) > 0


@patch("forecasting.AutoETS")
@patch("forecasting.get_forecast_training_prices")
def test_compute_forecast_falls_back_when_predict_fails(mock_get, mock_autoets):
    mock_get.return_value = _hourly_records(MIN_DATA_POINTS_FOR_AUTOETS + 24)
    mock_autoets.return_value.predict.side_effect = RuntimeError("mocked predict failure")

    forecast = compute_forecast()

    assert forecast.model == "NaiveForecaster"
    assert forecast.fallback_reason == FALLBACK_PREDICT_FAILED
    assert len(forecast.points) > 0


@patch("forecasting.AutoETS")
@patch("forecasting.get_forecast_training_prices")
def test_compute_forecast_has_no_fallback_reason_when_autoets_succeeds(mock_get, mock_autoets):
    records = _hourly_records(MIN_DATA_POINTS_FOR_AUTOETS + 24)
    mock_get.return_value = records
    # Stand in for a real fit: the drift model's output has the same shape.
    stand_in = NaiveForecaster(strategy="drift").fit(resample_hourly(records))
    mock_autoets.return_value.predict.side_effect = stand_in.predict
    mock_autoets.return_value.predict_interval.side_effect = stand_in.predict_interval

    forecast = compute_forecast()

    assert forecast.model.startswith("AutoETS")
    assert forecast.fallback_reason is None


@patch("forecasting.get_forecast_training_prices")
def test_compute_forecast_raises_when_not_enough_history(mock_get):
    mock_get.return_value = _hourly_records(1)

    with pytest.raises(RuntimeError, match="Not enough price history"):
        compute_forecast()


@patch("forecasting.get_forecast_training_prices", return_value=[])
def test_compute_forecast_raises_on_empty_history(mock_get):
    with pytest.raises(RuntimeError, match="Not enough price history"):
        compute_forecast()
