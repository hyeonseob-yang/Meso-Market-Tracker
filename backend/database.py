import logging
import os
import re
from datetime import datetime, timedelta, timezone

import psycopg2
import psycopg2.errors
from psycopg2.extras import Json
from dotenv import load_dotenv

from models import (
    AlertSubscription,
    Forecast,
    ForecastSnapshotSummary,
    EventGroup,
    GameEvent,
    GameEventKind,
    NewsPost,
    NewsScrapeStatus,
    PriceInput,
    PriceRecord,
    Trade,
    TradeSide,
)
from news import ParsedGameEvent
from trades import build_trade

logger = logging.getLogger(__name__)

_CREDENTIAL_PATTERN = re.compile(r"(password|passwd|pwd)=[^\s;]+", re.IGNORECASE)


def _sanitize(msg: str) -> str:
    return _CREDENTIAL_PATTERN.sub(r"\1=***", msg)


load_dotenv()

_conn = None


def _get_conn():
    global _conn
    if _conn is None or _conn.closed:
        _conn = psycopg2.connect(**_get_config())
        return _conn
    try:
        _conn.cursor().execute("SELECT 1")
        return _conn
    except psycopg2.OperationalError:
        _conn = psycopg2.connect(**_get_config())
        return _conn


def _get_config():
    return {
        "host": os.environ["DB_HOST"],
        "port": os.environ.get("DB_PORT", "6543"),
        "dbname": os.environ["DB_NAME"],
        "user": os.environ["DB_USER"],
        "password": os.environ["DB_PASSWORD"],
        "sslmode": "require",
        "connect_timeout": 5,
    }


def insert_price(price: PriceInput, occurred_at: str):
    # ON CONFLICT DO UPDATE (a no-op column reassignment) rather than DO
    # NOTHING, so a retried insert still returns the existing row's id
    # instead of an empty result.
    sql = """INSERT INTO price(datetime, average, buy100M, buy1B, buy10B, sell100M, sell1B, sell10B, notes)
             VALUES(%s, %s, %s, %s, %s, %s, %s, %s, %s)
             ON CONFLICT (datetime) DO UPDATE SET datetime = EXCLUDED.datetime
             RETURNING id"""

    # 0 is what the Collector reports for an empty rolling trade window -
    # stored as NULL rather than a misleading literal price of 0.
    average = None if price.average == 0 else price.average

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    occurred_at,
                    average,
                    price.buy100M,
                    price.buy1B,
                    price.buy10B,
                    price.sell100M,
                    price.sell1B,
                    price.sell10B,
                    price.notes,
                ),
            )

            rows = cur.fetchone()
            conn.commit()
    except (psycopg2.DataError, psycopg2.IntegrityError) as error:
        # Bad input (e.g. a value too large for its column) - retrying the
        # same payload will never succeed, unlike a connection failure.
        try:
            conn.rollback()
        except Exception:
            pass  # connection already dead - _get_conn() reconnects next call
        logger.error("insert_price rejected invalid data: %s", _sanitize(str(error)))
        raise ValueError("Price data is invalid.") from error
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("insert_price failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to record price right now.") from error

    if not rows:
        raise RuntimeError("Unable to record price right now.")

    return rows[0]


def _row_to_record(row) -> PriceRecord:
    return PriceRecord(
        id=row[0],
        datetime=str(row[1]),
        average=row[2],
        buy100M=row[3],
        buy1B=row[4],
        buy10B=row[5],
        sell100M=row[6],
        sell1B=row[7],
        sell10B=row[8],
        notes=row[9] or "",
    )


def get_prices(
    limit: int = 10000, since: str | None = None, until: str | None = None
) -> list[PriceRecord]:
    conditions = []
    params: list = []
    if since is not None:
        conditions.append("datetime >= %s")
        params.append(since)
    if until is not None:
        conditions.append("datetime <= %s")
        params.append(until)
    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    sql = f"""
        SELECT id, datetime, average, buy100M, buy1B, buy10B,
               sell100M, sell1B, sell10B, notes
        FROM price
        {where_clause}
        ORDER BY datetime ASC
        LIMIT %s
    """
    params.append(limit)

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return [_row_to_record(row) for row in cur.fetchall()]
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_prices failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch prices right now.") from error


def get_latest_prices(limit: int = 2) -> list[PriceRecord]:
    """O(limit) via the index on datetime. Built for the watchdog Lambda
    (see infra/watchdog/), which only needs the last row or two to check
    staleness."""
    sql = """
        SELECT id, datetime, average, buy100M, buy1B, buy10B,
               sell100M, sell1B, sell10B, notes
        FROM price
        ORDER BY datetime DESC
        LIMIT %s
    """

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, (limit,))
            return [_row_to_record(row) for row in cur.fetchall()]
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_latest_prices failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch the latest prices right now.") from error


def get_forecast_training_prices(since: str | None = None) -> list[PriceRecord]:
    """Excludes notes = 'manual' (test/backfill entries, not the automated
    Collector feed) - unlike get_prices, which still shows them on the
    full displayed chart."""
    conditions = ["notes != 'manual'"]
    params: list = []
    if since is not None:
        conditions.append("datetime >= %s")
        params.append(since)
    where_clause = f"WHERE {' AND '.join(conditions)}"

    sql = f"""
        SELECT id, datetime, average, buy100M, buy1B, buy10B,
               sell100M, sell1B, sell10B, notes
        FROM price
        {where_clause}
        ORDER BY datetime ASC
    """

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return [_row_to_record(row) for row in cur.fetchall()]
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_forecast_training_prices failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch forecast training prices right now.") from error


def upsert_forecast_cache(
    model: str, model_params, points, history_count: int, fallback_reason: str | None = None
) -> None:
    sql = """
        INSERT INTO forecast_cache (id, model, model_params, points, history_count, fallback_reason)
        VALUES (1, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET
            updated_at = now(),
            model_since = CASE
                WHEN forecast_cache.model = EXCLUDED.model
                     AND forecast_cache.fallback_reason IS NOT DISTINCT FROM EXCLUDED.fallback_reason
                THEN forecast_cache.model_since
                ELSE now()
            END,
            model = EXCLUDED.model,
            model_params = EXCLUDED.model_params,
            points = EXCLUDED.points,
            history_count = EXCLUDED.history_count,
            fallback_reason = EXCLUDED.fallback_reason
    """

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    model,
                    Json(model_params) if model_params is not None else None,
                    Json(points),
                    history_count,
                    fallback_reason,
                ),
            )
            conn.commit()
    except (psycopg2.DataError, psycopg2.IntegrityError) as error:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("upsert_forecast_cache rejected invalid data: %s", _sanitize(str(error)))
        raise ValueError("Forecast cache data is invalid.") from error
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("upsert_forecast_cache failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to save the precomputed forecast right now.") from error


def get_forecast_cache() -> Forecast | None:
    sql = """SELECT model, model_params, points, history_count, updated_at, fallback_reason, model_since
             FROM forecast_cache WHERE id = 1"""

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql)
            row = cur.fetchone()
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_forecast_cache failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch the precomputed forecast right now.") from error

    if not row:
        return None

    return Forecast(
        model=row[0],
        model_params=row[1],
        points=row[2],
        history_count=row[3],
        updated_at=str(row[4]),
        fallback_reason=row[5],
        model_since=str(row[6]),
    )


def insert_forecast_snapshot(history_count: int, points, model: str, model_params, user_id: str | None = None) -> int:
    sql = """INSERT INTO forecast_snapshot(model, model_params, points, history_count, user_id)
             VALUES(%s, %s, %s, %s, %s) RETURNING id"""

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    model,
                    Json(model_params) if model_params is not None else None,
                    Json(points),
                    history_count,
                    user_id,
                ),
            )
            rows = cur.fetchone()
            conn.commit()
    except (psycopg2.DataError, psycopg2.IntegrityError) as error:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("insert_forecast_snapshot rejected invalid data: %s", _sanitize(str(error)))
        raise ValueError("Forecast snapshot data is invalid.") from error
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("insert_forecast_snapshot failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to save forecast snapshot right now.") from error

    if not rows:
        raise RuntimeError("Unable to save forecast snapshot right now.")

    return rows[0]


def _snapshot_visibility(user_id: str | None) -> tuple[str, tuple]:
    # Userless (automated) snapshots are visible to everyone; a snapshot with
    # an owner is visible only to that owner, logged-out visitors see none.
    if user_id is None:
        return "user_id IS NULL", ()
    return "(user_id IS NULL OR user_id = %s)", (user_id,)


def get_forecast_snapshots(
    limit: int = 50, user_id: str | None = None, offset: int = 0
) -> list[ForecastSnapshotSummary]:
    """Newest first, skipping the first `offset`."""
    where, params = _snapshot_visibility(user_id)
    sql = f"""
        SELECT id, created_at, model, model_params, history_count, user_id,
               points->0, points->-1, jsonb_array_length(points)
        FROM forecast_snapshot
        WHERE {where}
        ORDER BY created_at DESC, id DESC
        LIMIT %s OFFSET %s
    """

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, params + (limit, offset))
            return [_row_to_forecast_snapshot_summary(row) for row in cur.fetchall()]
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_forecast_snapshots failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch forecast snapshots right now.") from error


def count_forecast_snapshots(user_id: str | None = None) -> int:
    """How many snapshots `user_id` can see."""
    where, params = _snapshot_visibility(user_id)
    sql = f"SELECT count(*) FROM forecast_snapshot WHERE {where}"

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()[0]
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("count_forecast_snapshots failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch forecast snapshots right now.") from error


def _row_to_forecast_snapshot_summary(row) -> ForecastSnapshotSummary:
    return ForecastSnapshotSummary(
        id=row[0],
        created_at=str(row[1]),
        model=row[2],
        model_params=row[3],
        history_count=row[4],
        user_id=str(row[5]) if row[5] is not None else None,
        first_point=row[6],
        last_point=row[7],
        point_count=row[8],
    )


def get_forecast_snapshot_points(id: int, user_id: str | None = None) -> list | None:
    """None if the snapshot doesn't exist or isn't visible to `user_id`."""
    where, params = _snapshot_visibility(user_id)
    sql = f"SELECT points FROM forecast_snapshot WHERE id = %s AND {where}"

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, (id,) + params)
            row = cur.fetchone()
            return row[0] if row else None
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_forecast_snapshot_points failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch forecast snapshot points right now.") from error


def delete_forecast_snapshot(user_id: str, id: int) -> bool:
    # Archived Snapshots (user_id IS NULL) never match, so can't be deleted.
    sql = "DELETE FROM forecast_snapshot WHERE id = %s AND user_id = %s"

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, (id, user_id))
            deleted = cur.rowcount > 0
            conn.commit()
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("delete_forecast_snapshot failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to delete forecast snapshot right now.") from error

    return deleted


_DISCORD_WEBHOOK_PATTERN = re.compile(r"^https://discord(app)?\.com/api/webhooks/")


def _validate_webhook_url(url: str) -> None:
    if not _DISCORD_WEBHOOK_PATTERN.match(url):
        raise ValueError("That doesn't look like a Discord webhook URL.")


def _validate_thresholds(high: float | None, low: float | None) -> None:
    if high is None and low is None:
        raise ValueError("Set at least one of high or low - otherwise this alert would never fire.")
    # Otherwise every Average is above high or below low, so it never clears.
    if high is not None and low is not None and low >= high:
        raise ValueError("Low must be below high.")


def create_alert_subscription(
    user_id: str, webhook_url: str, name: str, high: float | None, low: float | None
) -> AlertSubscription:
    _validate_webhook_url(webhook_url)
    _validate_thresholds(high, low)
    sql = """INSERT INTO alert_subscription(user_id, webhook_url, name, high, low)
             VALUES(%s, %s, %s, %s, %s) RETURNING id, webhook_url, name, high, low"""

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, (user_id, webhook_url, name, high, low))
            row = cur.fetchone()
            conn.commit()
    except psycopg2.errors.UniqueViolation as error:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("create_alert_subscription rejected a duplicate webhook: %s", _sanitize(str(error)))
        raise ValueError("You already have an alert on that webhook - edit it instead.") from error
    except (psycopg2.DataError, psycopg2.IntegrityError) as error:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("create_alert_subscription rejected invalid data: %s", _sanitize(str(error)))
        raise ValueError("Price Alert data is invalid.") from error
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("create_alert_subscription failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to create the Price Alert right now.") from error

    if not row:
        raise RuntimeError("Unable to create the Price Alert right now.")

    return _row_to_alert_subscription(row)


def _row_to_alert_subscription(row) -> AlertSubscription:
    return AlertSubscription(id=row[0], webhook_url=row[1], name=row[2], high=row[3], low=row[4])


def update_alert_subscription(
    user_id: str, id: int, name: str, high: float | None, low: float | None
) -> AlertSubscription | None:
    _validate_thresholds(high, low)
    sql = """UPDATE alert_subscription SET name = %s, high = %s, low = %s
             WHERE id = %s AND user_id = %s
             RETURNING id, webhook_url, name, high, low"""

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, (name, high, low, id, user_id))
            row = cur.fetchone()
            conn.commit()
    except (psycopg2.DataError, psycopg2.IntegrityError) as error:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("update_alert_subscription rejected invalid data: %s", _sanitize(str(error)))
        raise ValueError("Price Alert data is invalid.") from error
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("update_alert_subscription failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to update the Price Alert right now.") from error

    return _row_to_alert_subscription(row) if row else None


def delete_alert_subscription(user_id: str, id: int) -> bool:
    sql = "DELETE FROM alert_subscription WHERE id = %s AND user_id = %s"

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, (id, user_id))
            deleted = cur.rowcount > 0
            conn.commit()
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("delete_alert_subscription failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to delete the Price Alert right now.") from error

    return deleted


def get_alert_subscriptions_for_user(user_id: str) -> list[AlertSubscription]:
    sql = """SELECT id, webhook_url, name, high, low FROM alert_subscription
             WHERE user_id = %s ORDER BY created_at DESC"""

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, (user_id,))
            return [_row_to_alert_subscription(row) for row in cur.fetchall()]
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_alert_subscriptions_for_user failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch alert subscriptions right now.") from error


def get_alert_subscriptions() -> list[dict]:
    # No user filter and plain dicts, not AlertSubscription - this is for the
    # watchdog Lambda (see infra/watchdog/), which needs every subscription
    # regardless of owner to actually send alerts. Never exposed via schema.py.
    sql = "SELECT id, webhook_url, name, high, low, last_alerted_at FROM alert_subscription"

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql)
            # high/low come back as Decimal; Flask's jsonify serializes Decimal
            # as a string (not a number), which would break the watchdog's
            # numeric comparisons against the GraphQL API's float values.
            return [
                {
                    "id": row[0],
                    "webhook_url": row[1],
                    "name": row[2],
                    "high": float(row[3]) if row[3] is not None else None,
                    "low": float(row[4]) if row[4] is not None else None,
                    "last_alerted_at": row[5].isoformat() if row[5] is not None else None,
                }
                for row in cur.fetchall()
            ]
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_alert_subscriptions failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch alert subscriptions right now.") from error


def set_alert_subscription_notified(id: int, notified: bool) -> None:
    # Lets the watchdog Lambda record that it just alerted on a crossing (so
    # it can suppress repeats until the reminder interval elapses) or that
    # the condition cleared (so the next crossing alerts right away rather
    # than waiting out a stale interval). now() is computed in Postgres to
    # avoid clock skew between the watchdog, this Lambda, and the database.
    sql = "UPDATE alert_subscription SET last_alerted_at = CASE WHEN %s THEN now() ELSE NULL END WHERE id = %s"

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, (notified, id))
            conn.commit()
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("set_alert_subscription_notified failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to update the alert subscription right now.") from error


# Allows for the browser's clock running slightly ahead of the server's when
# a Trade's time defaults to "now".
TRADE_FUTURE_TOLERANCE = timedelta(minutes=5)


def _validate_trade(amount_100m: int, price: int, traded_at: str) -> None:
    if amount_100m < 1:
        raise ValueError("Amount must be at least 100M meso.")
    if price < 1:
        raise ValueError("Price must be a whole number of Maple Points above zero.")
    try:
        when = datetime.fromisoformat(traded_at)
    except ValueError:
        raise ValueError("That doesn't look like a valid time.")
    if when.tzinfo is None:
        raise ValueError("The time must include a timezone.")
    if when > datetime.now(timezone.utc) + TRADE_FUTURE_TOLERANCE:
        raise ValueError("A Trade can't be in the future.")


def _row_to_trade(row) -> Trade:
    return build_trade(row[0], TradeSide(row[1]), row[2], row[3], row[4].isoformat(), row[5])


def insert_trade(user_id: str, side: TradeSide, amount_100m: int, price: int, traded_at: str, note: str) -> Trade:
    _validate_trade(amount_100m, price, traded_at)
    sql = """INSERT INTO trade(user_id, side, amount_100m, price, traded_at, note)
             VALUES(%s, %s, %s, %s, %s, %s)
             RETURNING id, side, amount_100m, price, traded_at, note"""

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, (user_id, side.value, amount_100m, price, traded_at, note))
            row = cur.fetchone()
            conn.commit()
    except (psycopg2.DataError, psycopg2.IntegrityError) as error:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("insert_trade rejected invalid data: %s", _sanitize(str(error)))
        raise ValueError("Trade data is invalid.") from error
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("insert_trade failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to log the Trade right now.") from error

    if not row:
        raise RuntimeError("Unable to log the Trade right now.")

    return _row_to_trade(row)


def get_trades_for_user(user_id: str) -> list[Trade]:
    sql = """SELECT id, side, amount_100m, price, traded_at, note FROM trade
             WHERE user_id = %s ORDER BY traded_at DESC, id DESC"""

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, (user_id,))
            return [_row_to_trade(row) for row in cur.fetchall()]
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_trades_for_user failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch your Trades right now.") from error


def delete_trade(user_id: str, id: int) -> bool:
    sql = "DELETE FROM trade WHERE id = %s AND user_id = %s"

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, (id, user_id))
            deleted = cur.rowcount > 0
            conn.commit()
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("delete_trade failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to delete the Trade right now.") from error

    return deleted


def get_latest_average() -> tuple[int, str] | None:
    """The Average and time of the most recent Price Reading that has one."""
    sql = "SELECT average, datetime FROM price WHERE average IS NOT NULL ORDER BY datetime DESC LIMIT 1"

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql)
            row = cur.fetchone()
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_latest_average failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch the latest Average right now.") from error

    return (row[0], row[1].isoformat()) if row else None


def save_news_post(
    id: int,
    title: str,
    category: str,
    published_at: datetime,
    url: str,
    game_events: list[ParsedGameEvent],
    game_event_count: int,
) -> None:
    """Stores a News Post and replaces the Game Events and Event Groups it owns.
    A Game Event an earlier post already owns is skipped."""
    post_sql = """INSERT INTO news_post(id, title, category, published_at, url, game_event_count)
                  VALUES(%s, %s, %s, %s, %s, %s)
                  ON CONFLICT (id) DO UPDATE SET title = EXCLUDED.title, category = EXCLUDED.category,
                      published_at = EXCLUDED.published_at, url = EXCLUDED.url,
                      game_event_count = EXCLUDED.game_event_count, fetched_at = now()"""
    group_sql = "INSERT INTO event_group(news_post_id, name) VALUES(%s, %s) RETURNING id"
    event_sql = """INSERT INTO game_event(news_post_id, kind, name, start_at, end_at, start_approximate, event_group_id)
                   VALUES(%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (kind, identity_name, start_at, end_at) DO NOTHING"""

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(post_sql, (id, title, category, published_at, url, game_event_count))
            cur.execute("DELETE FROM game_event WHERE news_post_id = %s", (id,))
            cur.execute("DELETE FROM event_group WHERE news_post_id = %s", (id,))
            group_ids: dict[str, int] = {}
            for event in game_events:
                if event.event_group is not None and event.event_group not in group_ids:
                    cur.execute(group_sql, (id, event.event_group))
                    group_ids[event.event_group] = cur.fetchone()[0]
                cur.execute(
                    event_sql,
                    (
                        id,
                        event.kind,
                        event.name,
                        event.start_at,
                        event.end_at,
                        event.start_approximate,
                        group_ids.get(event.event_group),
                    ),
                )
        conn.commit()
    except (Exception, psycopg2.DatabaseError) as error:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("save_news_post failed: %s", _sanitize(str(error)))
        raise RuntimeError(f"Unable to save News Post {id}.") from error


def get_news_post_ids() -> set[int]:
    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM news_post")
            return {row[0] for row in cur.fetchall()}
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_news_post_ids failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch News Posts right now.") from error


def get_maintenance_periods() -> list[tuple[datetime, datetime]]:
    sql = "SELECT start_at, end_at FROM game_event WHERE kind = 'maintenance'"

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql)
            return [(row[0], row[1]) for row in cur.fetchall()]
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_maintenance_periods failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch Maintenance Game Events right now.") from error


def get_news_posts(since: str | None = None, until: str | None = None) -> list[NewsPost]:
    """News Posts published in the range, or owning a Game Event that overlaps it."""
    sql = """
        SELECT p.id, p.title, p.category, p.published_at, p.url,
               e.id, e.kind, e.name, e.start_at, e.end_at, e.start_approximate, g.id, g.name
        FROM news_post p
        LEFT JOIN game_event e ON e.news_post_id = p.id
        LEFT JOIN event_group g ON g.id = e.event_group_id
        WHERE (p.published_at >= COALESCE(%(since)s::timestamptz, '-infinity')
               AND p.published_at <= COALESCE(%(until)s::timestamptz, 'infinity'))
           OR EXISTS (
               SELECT 1 FROM game_event o
               WHERE o.news_post_id = p.id
                 AND o.end_at >= COALESCE(%(since)s::timestamptz, '-infinity')
                 AND o.start_at <= COALESCE(%(until)s::timestamptz, 'infinity'))
        ORDER BY p.published_at, p.id, e.start_at, e.id
    """

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql, {"since": since, "until": until})
            rows = cur.fetchall()
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_news_posts failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch News Posts right now.") from error

    posts: dict[int, NewsPost] = {}
    # Event Group id -> (name, earliest start, latest end), for each post
    group_periods: dict[int, dict[int, tuple[str, datetime, datetime]]] = {}
    for row in rows:
        post = posts.get(row[0])
        if post is None:
            post = posts[row[0]] = NewsPost(
                id=row[0],
                title=row[1],
                category=row[2],
                published_at=row[3].isoformat(),
                url=row[4],
                game_events=[],
                event_groups=[],
            )
            group_periods[row[0]] = {}
        if row[5] is not None:
            post.game_events.append(
                GameEvent(
                    id=row[5],
                    kind=GameEventKind(row[6]),
                    name=row[7],
                    start_at=row[8].isoformat(),
                    end_at=row[9].isoformat(),
                    start_approximate=row[10],
                    event_group_id=row[11],
                )
            )
        if row[11] is not None:
            periods = group_periods[row[0]]
            _, start, end = periods.get(row[11], (row[12], row[8], row[9]))
            periods[row[11]] = (row[12], min(start, row[8]), max(end, row[9]))

    for post_id, periods in group_periods.items():
        posts[post_id].event_groups = [
            EventGroup(id=group_id, name=name, start_at=start.isoformat(), end_at=end.isoformat())
            for group_id, (name, start, end) in periods.items()
        ]
    return list(posts.values())


def record_news_scrape_run(succeeded: bool, error: str | None) -> None:
    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute("INSERT INTO news_scrape_run(succeeded, error) VALUES(%s, %s)", (succeeded, error))
        conn.commit()
    except (Exception, psycopg2.DatabaseError) as db_error:
        logger.error("record_news_scrape_run failed: %s", _sanitize(str(db_error)))
        raise RuntimeError("Unable to record the news scrape run.") from db_error


def get_news_scrape_status() -> NewsScrapeStatus:
    sql = """
        SELECT (SELECT max(ran_at) FROM news_scrape_run WHERE succeeded),
               (SELECT max(published_at) FROM news_post WHERE category = 'sale' AND game_event_count > 0)
    """

    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(sql)
            row = cur.fetchone()
    except (Exception, psycopg2.DatabaseError) as error:
        logger.error("get_news_scrape_status failed: %s", _sanitize(str(error)))
        raise RuntimeError("Unable to fetch the news scrape status right now.") from error

    return NewsScrapeStatus(
        last_succeeded_at=row[0].isoformat() if row[0] else None,
        latest_sale_post_at=row[1].isoformat() if row[1] else None,
    )
