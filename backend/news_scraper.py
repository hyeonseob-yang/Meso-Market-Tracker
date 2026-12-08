"""Collects News Posts and their Game Events from Nexon's MapleStory news CMS.
Run daily through /internal/trigger (action "scrape_news")."""

import json
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from database import (
    get_maintenance_periods,
    get_news_post_ids,
    record_news_scrape_run,
    save_news_post,
)
from news import KIND_BY_CATEGORY, parse_game_events, resolve_after_maintenance

NEWS_API_URL = "https://g.nexonstatic.com/maplestory/cms/v1/news"
NEWS_PAGE_URL = "https://www.nexon.com/maplestory/news"
REFETCH_DAYS = 14
REQUEST_PAUSE_SECONDS = 0.5
HTTP_TIMEOUT_SECONDS = 30
USER_AGENT = "MesoMarketTracker/1.0"


def scrape_and_record() -> None:
    try:
        scrape_news(datetime.now(timezone.utc))
    except Exception as error:
        record_news_scrape_run(False, str(error))
        raise
    record_news_scrape_run(True, None)


def scrape_news(now: datetime, fetch_json=None, pause=None) -> None:
    fetch_json = fetch_json or _fetch_json
    pause = pause or (lambda: time.sleep(REQUEST_PAUSE_SECONDS))

    known_ids = get_news_post_ids()
    refetch_after = now - timedelta(days=REFETCH_DAYS)
    due = [
        item
        for item in fetch_json(NEWS_API_URL)
        if not item.get("isMSCW") and (item["id"] not in known_ids or _published(item) >= refetch_after)
    ]
    # Maintenance first, so "after maintenance" starts can resolve; then oldest
    # first, so a repeated Game Event is owned by the first post to announce it.
    due.sort(key=lambda item: (item["category"] != "maintenance", _published(item), item["id"]))

    maintenances = get_maintenance_periods()
    for item in due:
        game_events = []
        if item["category"] in KIND_BY_CATEGORY:
            game_events = parse_game_events(fetch_json(f"{NEWS_API_URL}/{item['id']}"))
            pause()
        if item["category"] == "maintenance":
            maintenances.extend((event.start_at, event.end_at) for event in game_events)
        save_news_post(
            item["id"],
            item["name"],
            item["category"],
            _published(item),
            post_url(item["id"], item["category"], item["name"]),
            [resolve_after_maintenance(event, maintenances) for event in game_events],
            len(game_events),
        )


def post_url(id: int, category: str, title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return f"{NEWS_PAGE_URL}/{category}/{id}/{slug}"


def _published(item: dict) -> datetime:
    return datetime.fromisoformat(item["liveDate"].replace("Z", "+00:00"))


def _fetch_json(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
        return json.load(response)
