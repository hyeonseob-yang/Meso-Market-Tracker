-- Fallback Forecasts (see GLOSSARY.md: Forecasting). NULL fallback_reason
-- means the usual model was used. model_since resets when model or
-- fallback_reason changes, so the watchdog can space its reminders.
ALTER TABLE forecast_cache
    ADD COLUMN fallback_reason TEXT,
    ADD COLUMN model_since TIMESTAMPTZ NOT NULL DEFAULT now();
