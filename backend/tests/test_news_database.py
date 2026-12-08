from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import psycopg2
import pytest

from database import (
    get_maintenance_periods,
    get_news_post_ids,
    get_news_posts,
    get_news_scrape_status,
    record_news_scrape_run,
    save_news_post,
)
from models import GameEventKind
from news import ParsedGameEvent

PUBLISHED = datetime(2026, 11, 22, 16, tzinfo=timezone.utc)
CUBES = ParsedGameEvent(
    "sale",
    "Glowing and Bright Cubes",
    datetime(2026, 11, 27, 8, tzinfo=timezone.utc),
    datetime(2026, 11, 28, 7, 59, tzinfo=timezone.utc),
)


def mock_conn():
    conn = MagicMock()
    return conn, conn.cursor.return_value.__enter__.return_value


def test_save_news_post_replaces_the_posts_game_events_in_one_transaction():
    conn, cur = mock_conn()

    with patch("database._get_conn", return_value=conn):
        save_news_post(47555, "Black Friday 2026!", "sale", PUBLISHED, "https://example.com/47555", [CUBES], 3)

    statements = [call.args[0] for call in cur.execute.call_args_list]
    assert "INSERT INTO news_post" in statements[0] and "ON CONFLICT (id) DO UPDATE" in statements[0]
    assert cur.execute.call_args_list[0].args[1] == (
        47555,
        "Black Friday 2026!",
        "sale",
        PUBLISHED,
        "https://example.com/47555",
        3,
    )
    assert statements[1].startswith("DELETE FROM game_event") and cur.execute.call_args_list[1].args[1] == (47555,)
    assert "ON CONFLICT (kind, name, start_at, end_at) DO NOTHING" in statements[2]
    assert cur.execute.call_args_list[2].args[1] == (
        47555,
        "sale",
        "Glowing and Bright Cubes",
        CUBES.start_at,
        CUBES.end_at,
        False,
    )
    conn.commit.assert_called_once()


def test_save_news_post_rolls_back_on_failure():
    conn, cur = mock_conn()
    cur.execute.side_effect = [None, psycopg2.OperationalError("connection lost")]

    with patch("database._get_conn", return_value=conn):
        with pytest.raises(RuntimeError, match="Unable to save News Post 47555"):
            save_news_post(47555, "Black Friday 2026!", "sale", PUBLISHED, "https://example.com/47555", [CUBES], 1)

    conn.rollback.assert_called_once()
    conn.commit.assert_not_called()


def test_get_news_post_ids():
    conn, cur = mock_conn()
    cur.fetchall.return_value = [(47555,), (49311,)]

    with patch("database._get_conn", return_value=conn):
        assert get_news_post_ids() == {47555, 49311}


def test_get_maintenance_periods():
    conn, cur = mock_conn()
    cur.fetchall.return_value = [(CUBES.start_at, CUBES.end_at)]

    with patch("database._get_conn", return_value=conn):
        assert get_maintenance_periods() == [(CUBES.start_at, CUBES.end_at)]
    assert "kind = 'maintenance'" in cur.execute.call_args.args[0]


def test_get_news_posts_groups_game_events_under_their_post():
    conn, cur = mock_conn()
    post = (47555, "Black Friday 2026!", "sale", PUBLISHED, "https://example.com/47555")
    cur.fetchall.return_value = [
        (*post, 1, "sale", "Glowing and Bright Cubes", CUBES.start_at, CUBES.end_at, False),
        (*post, 2, "sale", "Royal Style Coupons", CUBES.start_at, CUBES.end_at, False),
        (48935, "Maple Memo", "general", PUBLISHED, "https://example.com/48935", None, None, None, None, None, None),
    ]

    with patch("database._get_conn", return_value=conn):
        posts = get_news_posts("2026-11-01T00:00:00+00:00", "2026-12-01T00:00:00+00:00")

    sql, params = cur.execute.call_args.args
    assert params == {"since": "2026-11-01T00:00:00+00:00", "until": "2026-12-01T00:00:00+00:00"}
    assert [len(p.game_events) for p in posts] == [2, 0]
    assert posts[0].published_at == PUBLISHED.isoformat()
    assert posts[0].game_events[0].kind is GameEventKind.SALE
    assert posts[0].game_events[0].start_at == CUBES.start_at.isoformat()


def test_get_news_scrape_status():
    conn, cur = mock_conn()
    cur.fetchone.return_value = (PUBLISHED, None)

    with patch("database._get_conn", return_value=conn):
        status = get_news_scrape_status()

    assert (status.last_succeeded_at, status.latest_sale_post_at) == (PUBLISHED.isoformat(), None)


def test_record_news_scrape_run():
    conn, cur = mock_conn()

    with patch("database._get_conn", return_value=conn):
        record_news_scrape_run(False, "HTTP Error 503")

    assert cur.execute.call_args.args[1] == (False, "HTTP Error 503")
    conn.commit.assert_called_once()
