# All rules invoke the backend Lambda directly (not via API Gateway) - the
# Lambda Web Adapter forwards the invocation payload to app.py's
# /internal/trigger route as a POST body. They share that route/secret
# since the adapter only supports one pass-through path per function; the
# `action` field dispatches to the right behavior.

resource "aws_cloudwatch_event_rule" "forecast_precompute_schedule" {
  name                = "meso-market-forecast-precompute"
  description         = "Refits the forecast cache once a day at 00:10 UTC, after the Collector's expected :01 post"
  schedule_expression = "cron(10 0 * * ? *)"
}

resource "aws_cloudwatch_event_target" "forecast_precompute" {
  rule = aws_cloudwatch_event_rule.forecast_precompute_schedule.name
  arn  = aws_lambda_function.backend.arn
  input = jsonencode({
    secret = var.internal_trigger_secret
    action = "precompute"
  })
}

resource "aws_lambda_permission" "forecast_precompute_eventbridge" {
  statement_id  = "AllowForecastPrecomputeEventBridgeInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.backend.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.forecast_precompute_schedule.arn
}

resource "aws_cloudwatch_event_rule" "forecast_snapshot_schedule" {
  name                = "meso-market-forecast-snapshot-daily"
  description         = "Archives the current forecast cache into forecast_snapshot once a day, after precompute and its two retries have had time to finish"
  schedule_expression = "cron(50 0 * * ? *)"
}

resource "aws_cloudwatch_event_target" "forecast_snapshot" {
  rule = aws_cloudwatch_event_rule.forecast_snapshot_schedule.name
  arn  = aws_lambda_function.backend.arn
  input = jsonencode({
    secret = var.internal_trigger_secret
    action = "snapshot_daily"
  })
}

resource "aws_lambda_permission" "forecast_snapshot_eventbridge" {
  statement_id  = "AllowForecastSnapshotEventBridgeInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.backend.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.forecast_snapshot_schedule.arn
}

resource "aws_cloudwatch_event_rule" "news_scrape_schedule" {
  name                = "meso-market-news-scrape-daily"
  description         = "Collects News Posts and Game Events from Nexon once a day, an hour after its usual 16:00 UTC posts"
  schedule_expression = "cron(0 17 * * ? *)"
}

resource "aws_cloudwatch_event_target" "news_scrape" {
  rule = aws_cloudwatch_event_rule.news_scrape_schedule.name
  arn  = aws_lambda_function.backend.arn
  input = jsonencode({
    secret = var.internal_trigger_secret
    action = "scrape_news"
  })
}

resource "aws_lambda_permission" "news_scrape_eventbridge" {
  statement_id  = "AllowNewsScrapeEventBridgeInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.backend.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.news_scrape_schedule.arn
}

resource "aws_cloudwatch_event_rule" "keep_warm_schedule" {
  name                = "meso-market-keep-warm"
  description         = "Invokes the backend often enough that Lambda keeps an instance running, so site requests skip the cold start"
  schedule_expression = "rate(5 minutes)"
}

resource "aws_cloudwatch_event_target" "keep_warm" {
  rule = aws_cloudwatch_event_rule.keep_warm_schedule.name
  arn  = aws_lambda_function.backend.arn
  input = jsonencode({
    secret = var.internal_trigger_secret
    action = "warm"
  })
}

resource "aws_lambda_permission" "keep_warm_eventbridge" {
  statement_id  = "AllowKeepWarmEventBridgeInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.backend.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.keep_warm_schedule.arn
}
