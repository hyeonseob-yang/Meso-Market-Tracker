from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from news_scraper import NEWS_API_URL, post_url, scrape_and_record, scrape_news

NOW = datetime(2026, 11, 20, 17, tzinfo=timezone.utc)

MAINTENANCE_BODY = "<p>Wednesday, November 18, 2026<br>PST (UTC -8): 7:00 AM - 1:00 PM</p>"
PATCH_NOTES_BODY = (
    "<h2>Thanksgiving Pumpkin Pie</h2>" "<p>November 18, 2026 (after maintenance) - December 8, 2026 11:59 PM UTC</p>"
)
SALE_BODY = "<h3>Gachapon Update</h3><p>UTC: Wednesday, November 18 8:00 AM - Wednesday, December 2 7:59 AM</p>"


def summary(id, category, live_date, name=None, is_mscw=False):
    return {"id": id, "category": category, "liveDate": live_date, "name": name or f"Post {id}", "isMSCW": is_mscw}


def run(listing, bodies, known_ids=(), maintenances=()):
    """Runs scrape_news against fake API responses; returns (saved posts by id, fetched URLs)."""
    fetched = []
    by_id = {item["id"]: item for item in listing}

    def fetch_json(url):
        fetched.append(url)
        if url == NEWS_API_URL:
            return listing
        id = int(url.rsplit("/", 1)[1])
        return {**by_id[id], "body": bodies[id]}

    saved = {}

    def save(id, title, category, published_at, url, game_events, game_event_count):
        saved[id] = dict(title=title, url=url, game_events=game_events, game_event_count=game_event_count)

    with (
        patch("news_scraper.get_news_post_ids", return_value=set(known_ids)),
        patch("news_scraper.get_maintenance_periods", return_value=list(maintenances)),
        patch("news_scraper.save_news_post", side_effect=save),
    ):
        scrape_news(NOW, fetch_json=fetch_json, pause=lambda: None)
    return saved, fetched


def test_skips_classic_world_and_stores_other_categories_without_fetching_their_body():
    listing = [
        summary(1, "maintenance", "2026-11-17T16:00:00Z", is_mscw=True),
        summary(2, "general", "2026-11-17T16:00:00Z", "Maple Memo"),
    ]
    saved, fetched = run(listing, {})
    assert list(saved) == [2]
    assert saved[2]["game_events"] == [] and saved[2]["game_event_count"] == 0
    assert fetched == [NEWS_API_URL]


def test_a_missing_classic_world_flag_counts_as_the_main_game():
    listing = [{"id": 3, "category": "general", "liveDate": "2026-11-17T16:00:00Z", "name": "Notice"}]
    saved, _ = run(listing, {})
    assert list(saved) == [3]


def test_fetches_only_new_posts_and_known_posts_from_the_last_14_days():
    listing = [
        summary(10, "sale", "2026-11-17T16:00:00Z"),  # known, recent
        summary(11, "sale", "2026-10-01T16:00:00Z"),  # known, old
        summary(12, "sale", "2026-01-01T16:00:00Z"),  # new, old
    ]
    saved, _ = run(listing, {10: SALE_BODY, 11: SALE_BODY, 12: SALE_BODY}, known_ids={10, 11})
    assert sorted(saved) == [10, 12]


def test_after_maintenance_starts_use_maintenance_parsed_in_the_same_run():
    listing = [
        summary(20, "update", "2026-11-17T16:00:00Z"),
        summary(21, "maintenance", "2026-11-17T18:00:00Z", "[Completed] Scheduled Game Update"),
    ]
    saved, _ = run(listing, {20: PATCH_NOTES_BODY, 21: MAINTENANCE_BODY})
    [event] = saved[20]["game_events"]
    assert event.start_at == datetime(2026, 11, 18, 21, tzinfo=timezone.utc)
    assert not event.start_approximate


def test_later_posts_save_after_earlier_ones_so_the_first_owns_repeats():
    listing = [summary(31, "sale", "2026-11-18T16:00:00Z"), summary(30, "sale", "2026-11-17T16:00:00Z")]
    order = []
    with patch("news_scraper.get_news_post_ids", return_value=set()), patch(
        "news_scraper.get_maintenance_periods", return_value=[]
    ), patch("news_scraper.save_news_post", side_effect=lambda id, *args: order.append(id)):
        scrape_news(
            NOW,
            fetch_json=lambda url: listing if url == NEWS_API_URL else {"body": SALE_BODY, **listing[0]},
            pause=lambda: None,
        )
    assert order == [30, 31]


def test_saves_title_url_and_the_count_of_game_events_found():
    listing = [summary(40, "sale", "2026-11-17T16:00:00Z", "[Update Nov 24] Black Friday 2026!")]
    saved, _ = run(listing, {40: SALE_BODY + SALE_BODY})
    assert saved[40]["title"] == "[Update Nov 24] Black Friday 2026!"
    assert saved[40]["url"] == "https://www.nexon.com/maplestory/news/sale/40/update-nov-24-black-friday-2026"
    assert saved[40]["game_event_count"] == 1


def test_post_url_matches_nexons_links():
    assert (
        post_url(49311, "maintenance", "[Completed] Scheduled Minor Patch - December 3, 2026")
        == "https://www.nexon.com/maplestory/news/maintenance/49311/completed-scheduled-minor-patch-december-3-2026"
    )


def test_scrape_and_record_records_success():
    with patch("news_scraper.scrape_news") as scrape, patch("news_scraper.record_news_scrape_run") as record:
        scrape_and_record()
    scrape.assert_called_once()
    record.assert_called_once_with(True, None)


def test_scrape_and_record_records_failure_and_reraises():
    with patch("news_scraper.scrape_news", side_effect=OSError("HTTP Error 503")), patch(
        "news_scraper.record_news_scrape_run"
    ) as record:
        with pytest.raises(OSError):
            scrape_and_record()
    record.assert_called_once_with(False, "HTTP Error 503")
