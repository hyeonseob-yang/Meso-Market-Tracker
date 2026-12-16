from datetime import datetime, timezone

from news import ParsedGameEvent, clean_title, parse_game_events, resolve_after_maintenance


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def post(body: str, category: str = "sale", name: str = "Post Title", live_date: str = "2026-11-22T16:00:00Z"):
    return {"name": name, "category": category, "liveDate": live_date, "body": body}


SALE_UTC = """
<h1 style="text-decoration: underline;"><strong>Glowing and Bright Cubes</strong></h1>
<ul>
<li><strong>UTC: Friday, November 27 8:00 AM - Saturday, November 28 7:59 AM</strong></li>
</ul>
<p><strong>Available in Heroic worlds only:</strong></p>
"""

SALE_PST = """
<h3>Gachapon Update</h3>
<p>PST (UTC -8): Wednesday, November 4 12:00 AM - Tuesday, December 1 11:59 PM<br>
CET (UTC +1): Wednesday, November 4 9:00 AM - Wednesday, December 2 8:59 AM<br>
AEDT (UTC +11): Wednesday, November 4 7:00 PM - Wednesday, December 2 6:59 PM</p>
"""

MAINTENANCE = """
<p>We will be performing a scheduled minor patch starting on Thursday, December 3, 2026 at 7:00 AM PST.</p>
<p><strong>Times:</strong></p>
<p><strong>Thursday, December 3, 2026<br>PST (UTC -8): 7:00 AM - 12:00 PM<br>EST (UTC -5): 10:00 AM - 3:00 PM</strong></p>
"""

PATCH_NOTES = """
<h1>SEASONAL EVENT: THANKSGIVING</h1>
<h2><a id="ThanksgivingPumpkinPie"></a>Thanksgiving Pumpkin Pie</h2>
<p style="text-align: center; font-weight: bold;">November 18, 2026 (after maintenance) - December 8, 2026 11:59 PM UTC</p>
<p>Pumpkin Piece: Tradable within world, expires December 8, 2026 at 11:59 PM UTC.</p>
"""


def test_sale_with_utc_line_takes_the_heading_as_its_name():
    assert parse_game_events(post(SALE_UTC)) == [
        ParsedGameEvent("sale", "Glowing and Bright Cubes", utc(2026, 11, 27, 8), utc(2026, 11, 28, 7, 59))
    ]


def test_sale_with_pacific_line_converts_to_utc_and_ignores_other_zones():
    assert parse_game_events(post(SALE_PST, live_date="2026-11-03T16:00:00Z")) == [
        ParsedGameEvent("sale", "Gachapon Update", utc(2026, 11, 4, 8), utc(2026, 12, 2, 7, 59))
    ]


def test_label_before_the_zone_is_allowed():
    body = "<h3>Royal Styles</h3><p>Available in all worlds: UTC: Wednesday, November 18 8:00 AM - Wednesday, December 9 7:59 AM</p>"
    assert parse_game_events(post(body)) == [
        ParsedGameEvent("sale", "Royal Styles", utc(2026, 11, 18, 8), utc(2026, 12, 9, 7, 59))
    ]


def test_maintenance_takes_its_date_from_the_line_above_and_its_name_from_the_title():
    events = parse_game_events(
        post(MAINTENANCE, "maintenance", "[Completed] Scheduled Minor Patch - December 3, 2026", "2026-12-03T11:54:53Z")
    )
    assert events == [
        ParsedGameEvent(
            "maintenance", "Scheduled Minor Patch - December 3, 2026", utc(2026, 12, 3, 15), utc(2026, 12, 3, 20)
        )
    ]


def test_maintenance_ending_after_midnight_ends_the_next_day():
    body = "<p>Wednesday, November 18, 2026<br>PST (UTC -8): 10:00 PM - 2:00 AM</p>"
    [event] = parse_game_events(post(body, "maintenance", "Scheduled Maintenance", "2026-11-17T16:00:00Z"))
    assert (event.start_at, event.end_at) == (utc(2026, 11, 19, 6), utc(2026, 11, 19, 10))


def test_patch_notes_event_after_maintenance_starts_approximately_that_day():
    [event] = parse_game_events(post(PATCH_NOTES, "update", live_date="2026-11-17T16:00:00Z"))
    assert event == ParsedGameEvent(
        "event",
        "Thanksgiving Pumpkin Pie",
        utc(2026, 11, 18),
        utc(2026, 12, 8, 23, 59),
        start_approximate=True,
        after_maintenance_window=(utc(2026, 11, 18), utc(2026, 11, 19)),
        event_group="Seasonal Event: Thanksgiving",
    )


PATCH_NOTES_SECTIONS = """
<h1>BURNING EVENTS</h1>
<p>November 11, 2026 (after maintenance) - February 9, 2027 11:59 PM UTC</p>
<h2>Hyper Burning MAX</h2>
<p>November 11, 2026 (after maintenance) - February 9, 2027 11:59 PM UTC</p>
<h2>Hyper Blink</h2>
<p>November 12, 2026 12:00 AM UTC - February 9, 2027 11:59 PM UTC</p>
<h1>OTHER EVENTS</h1>
<h2>Luxe Sauna</h2>
<p>November 11, 2026 (after maintenance) - June 8, 2027 11:59 PM UTC</p>
<h1>MapleStory x Demon Slayer Collaboration</h1>
<h2>Tanjiro's Journal</h2>
<p>November 11, 2026 (after maintenance) - February 9, 2027 11:59 PM UTC</p>
"""


def test_events_under_an_h1_section_belong_to_its_event_group():
    events = parse_game_events(post(PATCH_NOTES_SECTIONS, "update", live_date="2026-11-10T16:00:00Z"))
    assert [(event.event_group, event.name) for event in events] == [
        ("Burning Events", "Hyper Burning MAX"),
        ("Burning Events", "Hyper Blink"),
        ("Other Events", "Luxe Sauna"),
        ("MapleStory x Demon Slayer Collaboration", "Tanjiro's Journal"),
    ]


def test_all_caps_event_group_names_keep_minor_words_lowercase():
    body = (
        "<h1>THE NIGHT OF PHANTASMS EVENTS</h1><h2>Phantom Parade</h2>"
        "<p>November 11, 2026 (after maintenance) - February 9, 2027 11:59 PM UTC</p>"
    )
    [event] = parse_game_events(post(body, "update", live_date="2026-11-10T16:00:00Z"))
    assert event.event_group == "The Night of Phantasms Events"


def test_an_event_group_heading_is_not_stored_as_a_game_event():
    events = parse_game_events(post(PATCH_NOTES_SECTIONS, "update", live_date="2026-11-10T16:00:00Z"))
    assert "BURNING EVENTS" not in [event.name for event in events]


def test_an_h1_with_its_own_date_and_no_sections_is_an_ungrouped_event():
    body = "<h1>Miracle Time - Shoes</h1><p>PST (UTC -8): Friday, January 30, 2026 4:00 PM - Saturday, January 31, 2026 3:59 PM</p>"
    [event] = parse_game_events(post(body, "events", live_date="2026-01-26T16:00:00Z"))
    assert (event.name, event.event_group) == ("Miracle Time - Shoes", None)


def test_events_in_posts_without_h1_sections_are_ungrouped():
    body = "<h3>Winter Countdown Event</h3><p>UTC: Wednesday, December 2 12:00 AM - Tuesday, December 29 11:59 PM</p>"
    [event] = parse_game_events(post(body, "events"))
    assert event.event_group is None


def test_sales_are_never_grouped():
    body = "<h1>BLACK FRIDAY</h1>" + SALE_UTC.replace("h1", "h2")
    [event] = parse_game_events(post(body))
    assert (event.name, event.event_group) == ("Glowing and Bright Cubes", None)


def test_after_maintenance_window_is_the_local_day():
    body = "<h3>Signature Style Collection</h3><p>PDT (UTC -7): Wednesday, September 9 (After Maintenance) - Wednesday, October 7 4:59 PM</p>"
    [event] = parse_game_events(post(body, live_date="2026-09-08T16:00:00Z"))
    assert event.start_at == utc(2026, 9, 9)
    assert event.end_at == utc(2026, 10, 7, 23, 59)
    assert event.after_maintenance_window == (utc(2026, 9, 9, 7), utc(2026, 9, 10, 7))


def test_year_rolls_over_for_dates_early_next_year():
    body = "<h3>New Year Sale</h3><p>UTC: Monday, January 4 8:00 AM - Monday, January 11 7:59 AM</p>"
    [event] = parse_game_events(post(body, live_date="2026-12-29T16:00:00Z"))
    assert (event.start_at, event.end_at) == (utc(2027, 1, 4, 8), utc(2027, 1, 11, 7, 59))


def test_end_without_a_year_after_a_start_with_one_rolls_over():
    body = "<h3>Winter Sale</h3><p>UTC: Monday, December 28, 2026 8:00 AM - Monday, January 4 7:59 AM</p>"
    [event] = parse_game_events(post(body, live_date="2026-12-22T16:00:00Z"))
    assert event.end_at == utc(2027, 1, 4, 7, 59)


def test_name_skips_headings_that_end_in_a_colon_or_contain_a_date():
    body = (
        "<h2>Premium Surprise Style Box</h2><h3>Available in all worlds:</h3><h3>November 27</h3>"
        "<p>UTC: Friday, November 27 8:00 AM - Saturday, November 28 7:59 AM</p>"
    )
    [event] = parse_game_events(post(body))
    assert event.name == "Premium Surprise Style Box"


def test_name_falls_back_to_the_post_title():
    body = "<p>Event Duration:</p><p>PST (UTC -8): Friday, January 30, 2026 4:00 PM - Saturday, January 31, 2026 3:59 PM</p>"
    [event] = parse_game_events(post(body, "events", "[Update Jan 26] Miracle Winter - Shoes", "2026-01-26T16:00:00Z"))
    assert event.name == "Miracle Winter - Shoes"


def test_single_dates_and_weekday_only_times_are_not_game_events():
    body = (
        "<h3>Lucky Box</h3><p>Lucky Box Batch 1: Monday 8:00 AM UTC - Monday 8:00 PM UTC</p>"
        "<p>Pumpkin Piece: Tradable within world, expires December 8, 2026 at 11:59 PM UTC.</p>"
        "<p>The daily quest resets at 12:00 AM UTC.</p>"
    )
    assert parse_game_events(post(body)) == []


def test_repeats_within_a_post_count_once():
    assert len(parse_game_events(post(SALE_UTC + SALE_UTC))) == 1


def test_posts_outside_the_parsed_categories_have_no_game_events():
    assert parse_game_events(post(SALE_UTC, "general")) == []
    assert parse_game_events(post(SALE_UTC, "community")) == []


def test_clean_title_removes_leading_tags():
    assert clean_title("[Completed]  Scheduled Cash Shop Maintenance") == "Scheduled Cash Shop Maintenance"
    assert clean_title("[Update Nov 24] Black Friday 2025") == "Black Friday 2025"
    assert clean_title("[Updated March 31, 2026] Maple Memo") == "Maple Memo"


AFTER_MAINTENANCE = ParsedGameEvent(
    "event",
    "Thanksgiving Pumpkin Pie",
    utc(2026, 11, 18),
    utc(2026, 12, 8, 23, 59),
    start_approximate=True,
    after_maintenance_window=(utc(2026, 11, 18), utc(2026, 11, 19)),
)


def test_after_maintenance_start_becomes_the_end_of_that_days_maintenance():
    maintenances = [(utc(2026, 11, 17, 15), utc(2026, 11, 17, 20)), (utc(2026, 11, 18, 15), utc(2026, 11, 18, 21))]
    resolved = resolve_after_maintenance(AFTER_MAINTENANCE, maintenances)
    assert (resolved.start_at, resolved.start_approximate) == (utc(2026, 11, 18, 21), False)


def test_after_maintenance_start_stays_approximate_without_a_maintenance_that_day():
    assert (
        resolve_after_maintenance(AFTER_MAINTENANCE, [(utc(2026, 11, 17, 15), utc(2026, 11, 17, 20))])
        == AFTER_MAINTENANCE
    )
