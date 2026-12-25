import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

import auth
from app import app
from models import EventGroup, GameEvent, GameEventKind, NewsPost, NewsScrapeStatus, PriceRecord, TradeSide
from trades import build_trade

PRICES_QUERY = """
query {
  prices {
    id
    datetime
    average
    buy100M
    buy1B
    buy10B
    sell100M
    sell1B
    sell10B
    notes
  }
}
"""

SAMPLE_RECORD = PriceRecord(
    id=1,
    datetime="2024-01-15T12:00:00",
    average=1050,
    buy100M=1000,
    buy1B=990,
    buy10B=980,
    sell100M=1100,
    sell1B=1090,
    sell10B=1080,
    notes="Test entry",
)

RECORD_PRICE_MUTATION = """
mutation RecordPrice($price: PriceInput!) {
  recordPrice(price: $price)
}
"""

TEST_SECRET = "test-secret"

VALID_PRICE_VARS = {
    "price": {
        "average": 1050,
        "buy100M": 1000,
        "buy1B": 990,
        "buy10B": 980,
        "sell100M": 1100,
        "sell1B": 1090,
        "sell10B": 1080,
        "notes": "Test entry",
    }
}


TEST_SNAPSHOT_SECRET = "test-snapshot-secret"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("RECORD_PRICE_SECRET", TEST_SECRET)
    monkeypatch.setenv("FORECAST_SNAPSHOT_SECRET", TEST_SNAPSHOT_SECRET)
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


def gql(client, query, variables=None, headers=None):
    default_headers = {"x-record-price-secret": TEST_SECRET}
    return client.post(
        "/price",
        data=json.dumps({"query": query, "variables": variables or {}}),
        content_type="application/json",
        headers={**default_headers, **(headers or {})},
    )


@patch("schema.insert_price", return_value=42)
def test_record_price_mutation_returns_id(mock_insert, client):
    response = gql(client, RECORD_PRICE_MUTATION, VALID_PRICE_VARS)
    assert response.status_code == 200
    body = json.loads(response.data)
    assert body["data"]["recordPrice"] == "42"


@patch("schema.insert_price", return_value=42)
def test_record_price_calls_insert_with_correct_fields(mock_insert, client):
    gql(client, RECORD_PRICE_MUTATION, VALID_PRICE_VARS)
    mock_insert.assert_called_once()
    call_arg = mock_insert.call_args[0][0]
    assert call_arg.average == 1050
    assert call_arg.buy100M == 1000
    assert call_arg.notes == "Test entry"


@patch("schema.insert_price", return_value=42)
def test_record_price_stamps_server_time_when_datetime_omitted(mock_insert, client):
    before = datetime.now(timezone.utc)
    gql(client, RECORD_PRICE_MUTATION, VALID_PRICE_VARS)
    after = datetime.now(timezone.utc)

    occurred_at = mock_insert.call_args[0][1]
    parsed = datetime.fromisoformat(occurred_at)
    assert before <= parsed <= after


@patch("schema.insert_price", return_value=42)
def test_record_price_uses_client_supplied_datetime(mock_insert, client):
    # Lets a reading keep its original time across a retry, or when
    # backfilling from a local backup, instead of always being "now".
    vars = {"price": {**VALID_PRICE_VARS["price"], "datetime": "2024-01-15T12:00:00+00:00"}}
    gql(client, RECORD_PRICE_MUTATION, vars)
    assert mock_insert.call_args[0][1] == "2024-01-15T12:00:00+00:00"


@patch("schema.insert_price", return_value=1)
def test_record_price_rejects_invalid_datetime(mock_insert, client):
    vars = {"price": {**VALID_PRICE_VARS["price"], "datetime": "not-a-date"}}
    response = gql(client, RECORD_PRICE_MUTATION, vars)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("Invalid datetime" in e["message"] for e in body["errors"])


@patch("schema.insert_price", return_value=1)
def test_record_price_rejects_missing_secret(mock_insert, client):
    response = gql(client, RECORD_PRICE_MUTATION, VALID_PRICE_VARS, headers={"x-record-price-secret": ""})
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("Invalid or missing credentials" in e["message"] for e in body["errors"])
    mock_insert.assert_not_called()


@patch("schema.insert_price", return_value=1)
def test_record_price_rejects_wrong_secret(mock_insert, client):
    response = gql(client, RECORD_PRICE_MUTATION, VALID_PRICE_VARS, headers={"x-record-price-secret": "nope"})
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("Invalid or missing credentials" in e["message"] for e in body["errors"])
    mock_insert.assert_not_called()


@patch("schema.insert_price", return_value=1)
def test_record_price_fails_closed_when_unconfigured(mock_insert, client, monkeypatch):
    # If RECORD_PRICE_SECRET isn't set at all, refuse every write rather
    # than leaving the endpoint open by accident.
    monkeypatch.delenv("RECORD_PRICE_SECRET", raising=False)
    response = gql(client, RECORD_PRICE_MUTATION, VALID_PRICE_VARS)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("not configured" in e["message"] for e in body["errors"])
    mock_insert.assert_not_called()
    mock_insert.assert_not_called()


@patch("schema.get_prices", return_value=[SAMPLE_RECORD])
def test_prices_query_returns_records(mock_get, client):
    response = gql(client, PRICES_QUERY)
    assert response.status_code == 200
    body = json.loads(response.data)
    records = body["data"]["prices"]
    assert len(records) == 1
    assert records[0]["id"] == 1
    assert records[0]["average"] == 1050
    assert records[0]["notes"] == "Test entry"


@patch("schema.get_prices", return_value=[])
def test_prices_query_returns_empty_list(mock_get, client):
    response = gql(client, PRICES_QUERY)
    assert response.status_code == 200
    body = json.loads(response.data)
    assert body["data"]["prices"] == []


LATEST_PRICES_QUERY = """
query LatestPrices($limit: Int!) {
  latestPrices(limit: $limit) {
    id
    datetime
    average
  }
}
"""


@patch("schema.get_latest_prices", return_value=[SAMPLE_RECORD])
def test_latest_prices_query_passes_limit_through(mock_get, client):
    response = gql(client, LATEST_PRICES_QUERY, {"limit": 2})
    assert response.status_code == 200
    body = json.loads(response.data)
    assert body["data"]["latestPrices"][0]["id"] == 1
    mock_get.assert_called_once_with(2)


RANGED_PRICES_QUERY = """
query Prices($since: String, $until: String) {
  prices(since: $since, until: $until) {
    id
  }
}
"""


@patch("schema.get_prices", return_value=[])
def test_prices_query_passes_since_and_until_through(mock_get, client):
    vars = {"since": "2026-09-01T00:00:00+00:00", "until": "2026-10-01T00:00:00+00:00"}
    gql(client, RANGED_PRICES_QUERY, vars)
    mock_get.assert_called_once_with(10000, vars["since"], vars["until"])


def test_prices_query_rejects_invalid_since(client):
    response = gql(client, RANGED_PRICES_QUERY, {"since": "not-a-date"})
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("Invalid since" in e["message"] for e in body["errors"])


@patch("schema.get_prices", side_effect=RuntimeError("Unable to fetch prices right now."))
def test_prices_query_surfaces_database_failure(mock_get, client):
    # A DB outage must not look like "zero prices" to the client - it
    # should come back as an explicit error, not a quiet empty success.
    response = gql(client, PRICES_QUERY)
    assert response.status_code == 200
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("Unable to fetch prices" in e["message"] for e in body["errors"])


@patch("schema.insert_price", side_effect=RuntimeError("Unable to record price right now."))
def test_record_price_surfaces_database_failure(mock_insert, client):
    # 503, not GraphQL's default 200 - the Collector's retry logic keys off
    # HTTP status, and a database failure here is worth retrying.
    response = gql(client, RECORD_PRICE_MUTATION, VALID_PRICE_VARS)
    assert response.status_code == 503
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("Unable to record price" in e["message"] for e in body["errors"])


@patch("schema.insert_price", side_effect=ValueError("Price data is invalid."))
def test_record_price_does_not_retry_invalid_data(mock_insert, client):
    # Bad data stays 200-with-errors - retrying the same payload can't help.
    response = gql(client, RECORD_PRICE_MUTATION, VALID_PRICE_VARS)
    assert response.status_code == 200
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("Price data is invalid" in e["message"] for e in body["errors"])


@patch("schema.insert_price", return_value=1)
def test_record_price_rejects_zero_price(mock_insert, client):
    vars = {**VALID_PRICE_VARS, "price": {**VALID_PRICE_VARS["price"], "buy100M": 0}}
    response = gql(client, RECORD_PRICE_MUTATION, vars)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("buy100M" in e["message"] for e in body["errors"])
    mock_insert.assert_not_called()


@patch("schema.insert_price", return_value=1)
def test_record_price_rejects_negative_price(mock_insert, client):
    vars = {**VALID_PRICE_VARS, "price": {**VALID_PRICE_VARS["price"], "sell10B": -100}}
    response = gql(client, RECORD_PRICE_MUTATION, vars)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("sell10B" in e["message"] for e in body["errors"])
    mock_insert.assert_not_called()


@patch("schema.insert_price", return_value=1)
def test_record_price_rejects_null_average(mock_insert, client):
    # average is a non-nullable Int - the Collector reports 0 for an empty
    # rolling trade window, not null; this is rejected before our own code runs.
    vars = {**VALID_PRICE_VARS, "price": {**VALID_PRICE_VARS["price"], "average": None}}
    response = gql(client, RECORD_PRICE_MUTATION, vars)
    body = json.loads(response.data)
    assert body["data"] is None
    mock_insert.assert_not_called()


@patch("schema.insert_price", return_value=1)
def test_record_price_accepts_zero_average(mock_insert, client):
    vars = {**VALID_PRICE_VARS, "price": {**VALID_PRICE_VARS["price"], "average": 0}}
    response = gql(client, RECORD_PRICE_MUTATION, vars)
    body = json.loads(response.data)
    assert body.get("errors") is None
    mock_insert.assert_called_once()


@patch("schema.insert_price", return_value=1)
def test_record_price_rejects_negative_average(mock_insert, client):
    vars = {**VALID_PRICE_VARS, "price": {**VALID_PRICE_VARS["price"], "average": -5}}
    response = gql(client, RECORD_PRICE_MUTATION, vars)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("average" in e["message"] for e in body["errors"])
    mock_insert.assert_not_called()


def test_health_query(client):
    response = gql(client, "{ health }")
    assert response.status_code == 200
    body = json.loads(response.data)
    assert body["data"]["health"] == "ok"


FORECAST_QUERY = """
query { forecast { model points } }
"""

FORECAST_SNAPSHOTS_QUERY = """
query { forecastSnapshots { id model firstPoint lastPoint pointCount } }
"""

FORECAST_SNAPSHOT_POINTS_QUERY = """
query Points($id: Int!) { forecastSnapshotPoints(id: $id) }
"""

RECORD_FORECAST_SNAPSHOT_MUTATION = """
mutation Save($historyCount: Int!, $points: JSON!, $model: String!) {
  recordForecastSnapshot(historyCount: $historyCount, points: $points, model: $model) {
    id createdAt model points
  }
}
"""

DELETE_FORECAST_SNAPSHOT_MUTATION = """
mutation Delete($id: Int!) {
  deleteForecastSnapshot(id: $id)
}
"""

SAMPLE_FORECAST = SimpleNamespace(
    model="AutoETS",
    model_params={"sp": 24},
    points=[{"datetime": "2026-10-13T00:00:00", "predicted": 100.0, "lower": 90.0, "upper": 110.0}],
)

SAMPLE_SNAPSHOT_SUMMARY = SimpleNamespace(
    id=1,
    created_at="2026-10-13T00:00:00+00:00",
    model="AutoETS",
    model_params={"sp": 24},
    history_count=240,
    user_id=None,
    first_point=SAMPLE_FORECAST.points[0],
    last_point=SAMPLE_FORECAST.points[-1],
    point_count=len(SAMPLE_FORECAST.points),
)


@patch("schema.get_forecast_cache", return_value=SAMPLE_FORECAST)
def test_forecast_query_returns_cached_forecast(mock_get, client):
    response = gql(client, FORECAST_QUERY)
    assert response.status_code == 200
    body = json.loads(response.data)
    assert body["data"]["forecast"]["model"] == "AutoETS"
    assert len(body["data"]["forecast"]["points"]) == 1


@patch("schema.get_forecast_cache", return_value=None)
def test_forecast_query_returns_null_before_first_precompute(mock_get, client):
    response = gql(client, FORECAST_QUERY)
    assert response.status_code == 200
    body = json.loads(response.data)
    assert body["data"]["forecast"] is None


@patch("schema.get_forecast_snapshots", return_value=[SAMPLE_SNAPSHOT_SUMMARY])
def test_forecast_snapshots_query_returns_summaries(mock_get, client):
    response = gql(client, FORECAST_SNAPSHOTS_QUERY)
    assert response.status_code == 200
    body = json.loads(response.data)
    summary = body["data"]["forecastSnapshots"][0]
    assert summary["id"] == 1
    assert summary["firstPoint"] == SAMPLE_FORECAST.points[0]
    assert summary["pointCount"] == 1


@patch("schema.get_forecast_snapshots", return_value=[])
def test_forecast_snapshots_query_returns_empty_list(mock_get, client):
    response = gql(client, FORECAST_SNAPSHOTS_QUERY)
    assert response.status_code == 200
    body = json.loads(response.data)
    assert body["data"]["forecastSnapshots"] == []


@patch("schema.get_forecast_snapshots", return_value=[])
def test_forecast_snapshots_query_passes_no_user_id_when_logged_out(mock_get, client):
    gql(client, FORECAST_SNAPSHOTS_QUERY)
    mock_get.assert_called_once_with(50, None, 0)


@patch("schema.get_forecast_snapshots", return_value=[])
def test_forecast_snapshots_query_passes_offset(mock_get, client):
    gql(client, "query { forecastSnapshots(limit: 10, offset: 20) { id } }")
    mock_get.assert_called_once_with(10, None, 20)


@patch("schema.count_forecast_snapshots", return_value=80)
def test_forecast_snapshot_count_query_returns_the_visible_count(mock_count, client):
    response = gql(client, "query { forecastSnapshotCount }")
    body = json.loads(response.data)
    assert body["data"]["forecastSnapshotCount"] == 80
    mock_count.assert_called_once_with(None)


@patch("schema.get_forecast_snapshots", return_value=[])
def test_forecast_snapshots_query_passes_user_id_when_logged_in(mock_get, client):
    token = _make_token(sub="user-123")
    response = client.post(
        "/price",
        data=json.dumps({"query": FORECAST_SNAPSHOTS_QUERY, "variables": {}}),
        content_type="application/json",
        headers={"x-record-price-secret": TEST_SECRET, "Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    mock_get.assert_called_once_with(50, "user-123", 0)


@patch("schema.get_forecast_snapshot_points", return_value=SAMPLE_FORECAST.points)
def test_forecast_snapshot_points_query_returns_points(mock_get, client):
    response = gql(client, FORECAST_SNAPSHOT_POINTS_QUERY, {"id": 1})
    assert response.status_code == 200
    body = json.loads(response.data)
    assert body["data"]["forecastSnapshotPoints"] == SAMPLE_FORECAST.points
    mock_get.assert_called_once_with(1, None)


@patch("schema.get_forecast_snapshot_points", return_value=None)
def test_forecast_snapshot_points_query_returns_null_when_not_visible(mock_get, client):
    response = gql(client, FORECAST_SNAPSHOT_POINTS_QUERY, {"id": 1})
    body = json.loads(response.data)
    assert body["data"]["forecastSnapshotPoints"] is None


def _gql_snapshot_write(client, query, variables, secret=TEST_SNAPSHOT_SECRET, sub="user-123"):
    """Logged in as `sub` by default; pass sub=None for a logged-out visitor."""
    headers = {"x-forecast-snapshot-secret": secret}
    if sub is not None:
        headers["Authorization"] = f"Bearer {_make_token(sub=sub)}"
    return client.post(
        "/price",
        data=json.dumps({"query": query, "variables": variables}),
        content_type="application/json",
        headers=headers,
    )


@patch("schema.insert_forecast_snapshot", return_value=1)
def test_record_forecast_snapshot_returns_record(mock_insert, client):
    vars = {"historyCount": 240, "points": [], "model": "AutoETS"}
    response = _gql_snapshot_write(client, RECORD_FORECAST_SNAPSHOT_MUTATION, vars)
    body = json.loads(response.data)
    assert body["data"]["recordForecastSnapshot"]["id"] == 1
    assert body["data"]["recordForecastSnapshot"]["model"] == "AutoETS"


@patch("schema.insert_forecast_snapshot", return_value=1)
def test_record_forecast_snapshot_rejects_logged_out_visitor(mock_insert, client):
    # An ownerless snapshot would be indistinguishable from an Archived Snapshot.
    vars = {"historyCount": 240, "points": [], "model": "AutoETS"}
    response = _gql_snapshot_write(client, RECORD_FORECAST_SNAPSHOT_MUTATION, vars, sub=None)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("must be logged in" in e["message"] for e in body["errors"])
    mock_insert.assert_not_called()


@patch("schema.insert_forecast_snapshot", return_value=1)
def test_record_forecast_snapshot_captures_user_id_when_logged_in(mock_insert, client):
    vars = {"historyCount": 240, "points": [], "model": "AutoETS"}
    response = _gql_snapshot_write(client, RECORD_FORECAST_SNAPSHOT_MUTATION, vars, sub="user-123")
    assert response.status_code == 200
    assert mock_insert.call_args[0][4] == "user-123"


@patch("schema.insert_forecast_snapshot", return_value=1)
def test_record_forecast_snapshot_rejects_missing_secret(mock_insert, client):
    vars = {"historyCount": 0, "points": [], "model": "AutoETS"}
    response = _gql_snapshot_write(client, RECORD_FORECAST_SNAPSHOT_MUTATION, vars, secret="")
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("Invalid or missing credentials" in e["message"] for e in body["errors"])
    mock_insert.assert_not_called()


@patch("schema.insert_forecast_snapshot", return_value=1)
def test_record_forecast_snapshot_rejects_wrong_secret(mock_insert, client):
    vars = {"historyCount": 0, "points": [], "model": "AutoETS"}
    response = _gql_snapshot_write(client, RECORD_FORECAST_SNAPSHOT_MUTATION, vars, secret="nope")
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("Invalid or missing credentials" in e["message"] for e in body["errors"])
    mock_insert.assert_not_called()


@patch("schema.insert_forecast_snapshot", return_value=1)
def test_record_forecast_snapshot_fails_closed_when_unconfigured(mock_insert, client, monkeypatch):
    monkeypatch.delenv("FORECAST_SNAPSHOT_SECRET", raising=False)
    vars = {"historyCount": 0, "points": [], "model": "AutoETS"}
    response = _gql_snapshot_write(client, RECORD_FORECAST_SNAPSHOT_MUTATION, vars)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("not configured" in e["message"] for e in body["errors"])
    mock_insert.assert_not_called()


@patch("schema.insert_forecast_snapshot", side_effect=RuntimeError("Unable to save forecast snapshot right now."))
def test_record_forecast_snapshot_surfaces_database_failure(mock_insert, client):
    vars = {"historyCount": 0, "points": [], "model": "AutoETS"}
    response = _gql_snapshot_write(client, RECORD_FORECAST_SNAPSHOT_MUTATION, vars)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("Unable to save forecast snapshot" in e["message"] for e in body["errors"])


@patch("schema.db_delete_forecast_snapshot", return_value=True)
def test_delete_forecast_snapshot_returns_true(mock_delete, client):
    response = _gql_snapshot_write(client, DELETE_FORECAST_SNAPSHOT_MUTATION, {"id": 1})
    body = json.loads(response.data)
    assert body["data"]["deleteForecastSnapshot"] is True


@patch("schema.db_delete_forecast_snapshot", return_value=False)
def test_delete_forecast_snapshot_returns_false_when_not_found(mock_delete, client):
    response = _gql_snapshot_write(client, DELETE_FORECAST_SNAPSHOT_MUTATION, {"id": 999})
    body = json.loads(response.data)
    assert body["data"]["deleteForecastSnapshot"] is False


@patch("schema.db_delete_forecast_snapshot", return_value=True)
def test_delete_forecast_snapshot_rejects_wrong_secret(mock_delete, client):
    response = _gql_snapshot_write(client, DELETE_FORECAST_SNAPSHOT_MUTATION, {"id": 1}, secret="nope")
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("Invalid or missing credentials" in e["message"] for e in body["errors"])
    mock_delete.assert_not_called()


@patch("schema.db_delete_forecast_snapshot", return_value=True)
def test_delete_forecast_snapshot_rejects_logged_out_visitor(mock_delete, client):
    response = _gql_snapshot_write(client, DELETE_FORECAST_SNAPSHOT_MUTATION, {"id": 1}, sub=None)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("must be logged in" in e["message"] for e in body["errors"])
    mock_delete.assert_not_called()


@patch("schema.db_delete_forecast_snapshot", return_value=True)
def test_delete_forecast_snapshot_scopes_to_the_logged_in_user(mock_delete, client):
    _gql_snapshot_write(client, DELETE_FORECAST_SNAPSHOT_MUTATION, {"id": 1}, sub="user-456")
    mock_delete.assert_called_once_with("user-456", 1)


ME_QUERY = """
query { me { id email } }
"""

_ME_PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())
_ME_OTHER_PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())


def _make_token(sub="user-123", email="test@example.com", private_key=_ME_PRIVATE_KEY):
    return jwt.encode({"sub": sub, "email": email, "aud": "authenticated"}, private_key, algorithm="ES256")


@pytest.fixture(autouse=True)
def _mock_jwks(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://test-project.supabase.co")
    auth._jwks_client = None
    fake_client = MagicMock()
    fake_client.get_signing_key_from_jwt.return_value = SimpleNamespace(key=_ME_PRIVATE_KEY.public_key())
    with patch("auth._get_jwks_client", return_value=fake_client):
        yield


def test_me_query_returns_null_without_auth_header(client):
    response = gql(client, ME_QUERY)
    body = json.loads(response.data)
    assert body["data"]["me"] is None


def test_me_query_returns_user_with_valid_token(client):
    token = _make_token()
    response = gql(client, ME_QUERY, headers={"Authorization": f"Bearer {token}"})
    body = json.loads(response.data)
    assert body["data"]["me"] == {"id": "user-123", "email": "test@example.com"}


def test_me_query_returns_null_for_token_signed_by_different_key(client):
    token = _make_token(private_key=_ME_OTHER_PRIVATE_KEY)
    response = gql(client, ME_QUERY, headers={"Authorization": f"Bearer {token}"})
    body = json.loads(response.data)
    assert body["data"]["me"] is None


MY_ALERT_SUBSCRIPTIONS_QUERY = """
query { myAlertSubscriptions { id webhookUrl name high low } }
"""

CREATE_ALERT_SUBSCRIPTION_MUTATION = """
mutation Create($webhookUrl: String!, $name: String!, $high: Float, $low: Float) {
  createAlertSubscription(webhookUrl: $webhookUrl, name: $name, high: $high, low: $low) {
    id webhookUrl name high low
  }
}
"""

UPDATE_ALERT_SUBSCRIPTION_MUTATION = """
mutation Update($id: Int!, $name: String!, $high: Float, $low: Float) {
  updateAlertSubscription(id: $id, name: $name, high: $high, low: $low) {
    id webhookUrl name high low
  }
}
"""

DELETE_ALERT_SUBSCRIPTION_MUTATION = """
mutation Delete($id: Int!) {
  deleteAlertSubscription(id: $id)
}
"""

SAMPLE_ALERT_SUBSCRIPTION = SimpleNamespace(
    id=1, webhook_url="https://discord.com/api/webhooks/123/abc", name="Test", high=500.0, low=None
)


def _gql_as_user(client, query, variables, sub="user-123"):
    token = _make_token(sub=sub)
    return client.post(
        "/price",
        data=json.dumps({"query": query, "variables": variables}),
        content_type="application/json",
        headers={"Authorization": f"Bearer {token}"},
    )


def test_my_alert_subscriptions_rejects_without_auth_header(client):
    response = gql(client, MY_ALERT_SUBSCRIPTIONS_QUERY)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("logged in" in e["message"] for e in body["errors"])


@patch("schema.get_alert_subscriptions_for_user", return_value=[SAMPLE_ALERT_SUBSCRIPTION])
def test_my_alert_subscriptions_returns_own_subscriptions(mock_get, client):
    response = _gql_as_user(client, MY_ALERT_SUBSCRIPTIONS_QUERY, {})
    body = json.loads(response.data)
    assert body["data"]["myAlertSubscriptions"][0]["name"] == "Test"
    mock_get.assert_called_once_with("user-123")


@patch("schema.db_create_alert_subscription", return_value=SAMPLE_ALERT_SUBSCRIPTION)
def test_create_alert_subscription_rejects_without_auth_header(mock_create, client):
    vars = {"webhookUrl": "https://discord.com/api/webhooks/123/abc", "name": "Test"}
    response = gql(client, CREATE_ALERT_SUBSCRIPTION_MUTATION, vars)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("logged in" in e["message"] for e in body["errors"])
    mock_create.assert_not_called()


@patch("schema.db_create_alert_subscription", return_value=SAMPLE_ALERT_SUBSCRIPTION)
def test_create_alert_subscription_scopes_to_the_logged_in_user(mock_create, client):
    vars = {"webhookUrl": "https://discord.com/api/webhooks/123/abc", "name": "Test"}
    _gql_as_user(client, CREATE_ALERT_SUBSCRIPTION_MUTATION, vars, sub="user-456")
    mock_create.assert_called_once_with("user-456", vars["webhookUrl"], "Test", None, None)


@patch(
    "schema.db_create_alert_subscription",
    side_effect=ValueError("You already have an alert on that webhook - edit it instead."),
)
def test_create_alert_subscription_surfaces_duplicate_webhook_error(mock_create, client):
    vars = {"webhookUrl": "https://discord.com/api/webhooks/123/abc", "name": "Test"}
    response = _gql_as_user(client, CREATE_ALERT_SUBSCRIPTION_MUTATION, vars)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("already have an alert" in e["message"] for e in body["errors"])


@patch("schema.db_update_alert_subscription", return_value=SAMPLE_ALERT_SUBSCRIPTION)
def test_update_alert_subscription_rejects_without_auth_header(mock_update, client):
    vars = {"id": 1, "name": "Test"}
    response = gql(client, UPDATE_ALERT_SUBSCRIPTION_MUTATION, vars)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("logged in" in e["message"] for e in body["errors"])
    mock_update.assert_not_called()


@patch("schema.db_update_alert_subscription", return_value=None)
def test_update_alert_subscription_raises_when_not_found_or_not_yours(mock_update, client):
    vars = {"id": 999, "name": "Test"}
    response = _gql_as_user(client, UPDATE_ALERT_SUBSCRIPTION_MUTATION, vars)
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("That Price Alert no longer exists" in e["message"] for e in body["errors"])


@patch("schema.db_update_alert_subscription", return_value=SAMPLE_ALERT_SUBSCRIPTION)
def test_update_alert_subscription_scopes_to_the_logged_in_user(mock_update, client):
    vars = {"id": 1, "name": "Test", "high": 500.0}
    _gql_as_user(client, UPDATE_ALERT_SUBSCRIPTION_MUTATION, vars, sub="user-456")
    mock_update.assert_called_once_with("user-456", 1, "Test", 500.0, None)


@patch("schema.db_delete_alert_subscription", return_value=True)
def test_delete_alert_subscription_rejects_without_auth_header(mock_delete, client):
    response = gql(client, DELETE_ALERT_SUBSCRIPTION_MUTATION, {"id": 1})
    body = json.loads(response.data)
    assert body["data"] is None
    assert any("logged in" in e["message"] for e in body["errors"])
    mock_delete.assert_not_called()


@patch("schema.db_delete_alert_subscription", return_value=True)
def test_delete_alert_subscription_scopes_to_the_logged_in_user(mock_delete, client):
    _gql_as_user(client, DELETE_ALERT_SUBSCRIPTION_MUTATION, {"id": 1}, sub="user-456")
    mock_delete.assert_called_once_with("user-456", 1)


RECORD_TRADE_MUTATION = """
mutation($side: TradeSide!, $amount100m: Int!, $price: Int!, $tradedAt: String!, $note: String!) {
  recordTrade(side: $side, amount100m: $amount100m, price: $price, tradedAt: $tradedAt, note: $note) {
    id side amount100m price tradedAt note total fee net
  }
}
"""
DELETE_TRADE_MUTATION = "mutation($id: Int!) { deleteTrade(id: $id) }"
MY_TRADES_QUERY = "query { myTrades { id side total } }"
MY_TRADE_PROFIT_QUERY = "query { myTradeProfit { profit average averageAt } }"
TRADE_TIME = "2026-11-20T12:00:00+00:00"
TRADE_VARS = {"side": "SELL", "amount100m": 10, "price": 60, "tradedAt": TRADE_TIME, "note": ""}
SELL_TRADE = build_trade(7, TradeSide.SELL, 10, 60, TRADE_TIME, "")
BUY_TRADE = build_trade(8, TradeSide.BUY, 100, 50, TRADE_TIME, "")


@patch("schema.db_insert_trade", return_value=SELL_TRADE)
def test_record_trade_rejects_logged_out_visitor(mock_insert, client):
    body = json.loads(gql(client, RECORD_TRADE_MUTATION, TRADE_VARS).data)
    assert any("must be logged in" in e["message"] for e in body["errors"])
    mock_insert.assert_not_called()


@patch("schema.db_insert_trade", return_value=SELL_TRADE)
def test_record_trade_scopes_to_the_logged_in_user_and_returns_derived_figures(mock_insert, client):
    body = json.loads(_gql_as_user(client, RECORD_TRADE_MUTATION, TRADE_VARS, sub="user-456").data)
    mock_insert.assert_called_once_with("user-456", TradeSide.SELL, 10, 60, TRADE_TIME, "")
    trade = body["data"]["recordTrade"]
    assert (trade["side"], trade["total"], trade["net"]) == ("SELL", 600, pytest.approx(594))


@patch("schema.get_trades_for_user", return_value=[SELL_TRADE])
def test_my_trades_scopes_to_the_logged_in_user(mock_get, client):
    body = json.loads(_gql_as_user(client, MY_TRADES_QUERY, {}, sub="user-456").data)
    mock_get.assert_called_once_with("user-456")
    assert body["data"]["myTrades"][0]["id"] == 7


@patch("schema.get_trades_for_user", return_value=[BUY_TRADE, SELL_TRADE])
@patch("schema.get_latest_average", return_value=(55, TRADE_TIME))
def test_my_trade_profit_uses_the_latest_average(mock_average, mock_trades, client):
    body = json.loads(_gql_as_user(client, MY_TRADE_PROFIT_QUERY, {}).data)
    assert body["data"]["myTradeProfit"] == {"profit": pytest.approx(544), "average": 55, "averageAt": TRADE_TIME}


@patch("schema.get_trades_for_user", return_value=[SELL_TRADE])
@patch("schema.get_latest_average", return_value=None)
def test_my_trade_profit_is_null_without_any_average(mock_average, mock_trades, client):
    body = json.loads(_gql_as_user(client, MY_TRADE_PROFIT_QUERY, {}).data)
    assert body["data"]["myTradeProfit"] is None


@patch("schema.db_delete_trade", return_value=True)
def test_delete_trade_scopes_to_the_logged_in_user(mock_delete, client):
    _gql_as_user(client, DELETE_TRADE_MUTATION, {"id": 7}, sub="user-456")
    mock_delete.assert_called_once_with("user-456", 7)


NEWS_POSTS_QUERY = """
query NewsPosts($since: String, $until: String) {
  newsPosts(since: $since, until: $until) {
    id title category publishedAt url
    gameEvents { kind name startAt endAt startApproximate eventGroupId }
    eventGroups { id name startAt endAt }
  }
}
"""

BLACK_FRIDAY_POST = NewsPost(
    id=47555,
    title="Black Friday 2026!",
    category="sale",
    published_at="2026-11-22T16:00:00+00:00",
    url="https://www.nexon.com/maplestory/news/sale/47555/black-friday-2026",
    game_events=[
        GameEvent(
            id=1,
            kind=GameEventKind.SALE,
            name="Glowing and Bright Cubes",
            start_at="2026-11-27T08:00:00+00:00",
            end_at="2026-11-28T07:59:00+00:00",
            start_approximate=False,
            event_group_id=None,
        )
    ],
    event_groups=[],
)

PATCH_NOTES_POST = NewsPost(
    id=47132,
    title="v.272 - Maplayer One Patch Notes",
    category="update",
    published_at="2026-11-10T15:30:00+00:00",
    url="https://www.nexon.com/maplestory/news/update/47132/v-272-maplayer-one-patch-notes",
    game_events=[
        GameEvent(
            id=2,
            kind=GameEventKind.EVENT,
            name="Hyper Burning MAX",
            start_at="2026-11-11T00:00:00+00:00",
            end_at="2027-02-09T23:59:00+00:00",
            start_approximate=True,
            event_group_id=5,
        )
    ],
    event_groups=[
        EventGroup(
            id=5, name="Burning Events", start_at="2026-11-11T00:00:00+00:00", end_at="2027-02-09T23:59:00+00:00"
        )
    ],
)


@patch("schema.get_news_posts", return_value=[BLACK_FRIDAY_POST])
def test_news_posts_query_is_public(mock_get, client):
    variables = {"since": "2026-11-01T00:00:00+00:00", "until": "2026-12-01T00:00:00+00:00"}
    response = client.post(
        "/price",
        data=json.dumps({"query": NEWS_POSTS_QUERY, "variables": variables}),
        content_type="application/json",
    )
    body = json.loads(response.data)
    [post] = body["data"]["newsPosts"]
    assert post["gameEvents"][0] == {
        "kind": "SALE",
        "name": "Glowing and Bright Cubes",
        "startAt": "2026-11-27T08:00:00+00:00",
        "endAt": "2026-11-28T07:59:00+00:00",
        "startApproximate": False,
        "eventGroupId": None,
    }
    mock_get.assert_called_once_with(variables["since"], variables["until"])


@patch("schema.get_news_posts", return_value=[PATCH_NOTES_POST])
def test_news_posts_query_exposes_event_groups(mock_get, client):
    body = json.loads(gql(client, NEWS_POSTS_QUERY).data)
    [post] = body["data"]["newsPosts"]
    assert post["gameEvents"][0]["eventGroupId"] == 5
    assert post["eventGroups"] == [
        {
            "id": 5,
            "name": "Burning Events",
            "startAt": "2026-11-11T00:00:00+00:00",
            "endAt": "2027-02-09T23:59:00+00:00",
        }
    ]


@patch("schema.get_news_posts")
def test_news_posts_query_rejects_a_bad_datetime(mock_get, client):
    body = json.loads(gql(client, NEWS_POSTS_QUERY, {"since": "yesterday"}).data)
    assert "Invalid since" in body["errors"][0]["message"]
    mock_get.assert_not_called()


@patch(
    "schema.get_news_scrape_status",
    return_value=NewsScrapeStatus(last_succeeded_at="2026-12-07T17:00:05+00:00", latest_sale_post_at=None),
)
def test_news_scrape_status_query(mock_status, client):
    body = json.loads(gql(client, "{ newsScrapeStatus { lastSucceededAt latestSalePostAt } }").data)
    assert body["data"]["newsScrapeStatus"] == {
        "lastSucceededAt": "2026-12-07T17:00:05+00:00",
        "latestSalePostAt": None,
    }
