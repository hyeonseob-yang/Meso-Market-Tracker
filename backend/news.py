"""Parses Game Events out of News Posts from Nexon's MapleStory news CMS."""

import html
import re
import string
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from html.parser import HTMLParser

KIND_BY_CATEGORY = {"sale": "sale", "maintenance": "maintenance", "events": "event", "update": "event"}
UTC_OFFSET_HOURS = {"UTC": 0, "PST": -8, "PDT": -7}
DAYS_PER_HALF_YEAR = 183

_MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
_DATE = rf"(?:[A-Za-z]+day,\s*)?{_MONTH}\s+\d{{1,2}}(?:,\s*\d{{4}})?"
_TIME = r"\d{1,2}:\d{2}\s*[AP]M"
_AFTER_MAINTENANCE = r"\(after maintenance\)"
# Only the UTC, PST and PDT lines: posts repeat each period in other zones.
_ZONE_LINE = re.compile(
    rf"(?:^|:\s+)(?P<zone>UTC|PST\s*\(UTC\s*-8\)|PDT\s*\(UTC\s*-7\)):\s*"
    rf"(?:(?P<start_date>{_DATE})\s+)?(?:(?P<start_time>{_TIME})|(?P<after>{_AFTER_MAINTENANCE}))"
    rf"\s*[-–]\s*(?:(?P<end_date>{_DATE})\s+)?(?P<end_time>{_TIME})",
    re.IGNORECASE,
)
_UTC_RANGE_LINE = re.compile(
    rf"^(?P<start_date>{_DATE})\s*(?:(?P<after>{_AFTER_MAINTENANCE})|(?P<start_time>{_TIME})\s*(?:UTC)?)"
    rf"\s*[-–]\s*(?P<end_date>{_DATE})\s+(?P<end_time>{_TIME})\s*UTC\b",
    re.IGNORECASE,
)
_DATE_ONLY_LINE = re.compile(rf"^{_DATE}$", re.IGNORECASE)
_DATE_OR_TIME = re.compile(rf"{_MONTH}\s+\d{{1,2}}|{_TIME}", re.IGNORECASE)
_LEADING_TAGS = re.compile(r"^(?:\s*\[[^\]]*\])+\s*")
_HEADING_TAG = re.compile(r"h[1-6]")
_BLOCK_TAGS = {"p", "div", "li", "ul", "ol", "br", "tr", "td", "table", "hr", "section"}
# Kept lowercase in an Event Group's name, except as its first word.
_MINOR_WORDS = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to", "vs"}


@dataclass(frozen=True)
class ParsedGameEvent:
    kind: str
    name: str
    start_at: datetime
    end_at: datetime
    start_approximate: bool = False
    # Set when the post says the event starts "after maintenance": the local day, in UTC.
    after_maintenance_window: tuple[datetime, datetime] | None = None
    event_group: str | None = None


def clean_title(title: str) -> str:
    return _LEADING_TAGS.sub("", title).strip()


def parse_game_events(post: dict) -> list[ParsedGameEvent]:
    kind = KIND_BY_CATEGORY.get(post["category"])
    if kind is None:
        return []
    published = datetime.fromisoformat(post["liveDate"].replace("Z", "+00:00")).date()

    # (event, its h1 section, whether a lower heading came between them)
    candidates: list[tuple[ParsedGameEvent, str | None, bool]] = []
    headings: list[str] = []
    section: str | None = None
    in_subsection = False
    last_date: str | None = None
    for level, text in _blocks(post["body"]):
        if level == 1:
            section, in_subsection = text, False
        elif level > 1:
            in_subsection = True
        if level:
            headings.append(text)
            continue
        if _DATE_ONLY_LINE.match(text):
            last_date = text
            continue
        if match := _ZONE_LINE.search(text):
            offset = UTC_OFFSET_HOURS[match["zone"][:3].upper()]
        elif match := _UTC_RANGE_LINE.search(text):
            offset = 0
        else:
            continue
        start_date_text = match["start_date"] or last_date
        if start_date_text is None:
            continue
        name = clean_title(post["name"]) if kind == "maintenance" else _name(headings, post["name"])
        candidates.append((_event(kind, name, match, start_date_text, offset, published), section, in_subsection))

    # An h1 section with Events under lower headings is an Event Group; its own date line is not an Event.
    group_sections = {s for _, s, sub in candidates if kind == "event" and s is not None and sub}
    events: list[ParsedGameEvent] = []
    for event, s, sub in candidates:
        if s in group_sections:
            if not sub:
                continue
            event = replace(event, event_group=_group_name(s))
        if event not in events:
            events.append(event)
    return events


def resolve_after_maintenance(event: ParsedGameEvent, maintenances: list[tuple[datetime, datetime]]) -> ParsedGameEvent:
    """Starts an "after maintenance" event when that day's Maintenance ends."""
    if event.after_maintenance_window is None:
        return event
    window_start, window_end = event.after_maintenance_window
    ends = [end for start, end in maintenances if window_start <= start < window_end]
    if not ends:
        return event
    return replace(event, start_at=max(ends), start_approximate=False)


def _event(
    kind: str, name: str, match: re.Match, start_date_text: str, offset: int, published: date
) -> ParsedGameEvent:
    zone = timezone(timedelta(hours=offset))
    start_day = _parse_date(start_date_text, published)
    end_day = _parse_date(match["end_date"], start_day) if match["end_date"] else start_day
    end_at = datetime.combine(end_day, _parse_time(match["end_time"]), zone)

    if match["after"]:
        local_day_start = datetime.combine(start_day, time(), zone)
        return ParsedGameEvent(
            kind,
            name,
            datetime.combine(start_day, time(), timezone.utc),
            end_at.astimezone(timezone.utc),
            start_approximate=True,
            after_maintenance_window=(
                local_day_start.astimezone(timezone.utc),
                (local_day_start + timedelta(days=1)).astimezone(timezone.utc),
            ),
        )

    start_at = datetime.combine(start_day, _parse_time(match["start_time"]), zone)
    if end_at < start_at:
        end_at += timedelta(days=1)
    return ParsedGameEvent(kind, name, start_at.astimezone(timezone.utc), end_at.astimezone(timezone.utc))


def _parse_date(text: str, reference: date) -> date:
    """A date with no year takes the year that puts it nearest `reference`."""
    text = re.sub(r"^[A-Za-z]+day,\s*", "", text.strip())
    if re.search(r"\d{4}$", text):
        return datetime.strptime(re.sub(r",\s*", " ", text), "%B %d %Y").date()
    month_day = datetime.strptime(text, "%B %d")
    candidates = [date(year, month_day.month, month_day.day) for year in range(reference.year - 1, reference.year + 2)]
    return min(candidates, key=lambda candidate: abs((candidate - reference).days))


def _parse_time(text: str) -> time:
    return datetime.strptime(re.sub(r"\s+", "", text).upper(), "%I:%M%p").time()


def _name(headings: list[str], title: str) -> str:
    for heading in reversed(headings):
        if not heading.endswith(":") and not _DATE_OR_TIME.search(heading):
            return heading
    return clean_title(title)


def _group_name(heading: str) -> str:
    """All-caps headings ("NIGHT OF PHANTASMS EVENTS") become "Night of Phantasms Events"; others are kept as written."""
    if not heading.isupper():
        return heading
    words = string.capwords(heading).split(" ")
    return " ".join([words[0]] + [w.lower() if w.lower() in _MINOR_WORDS else w for w in words[1:]])


class _BlockParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blocks: list[tuple[int, str]] = []
        self._text: list[str] = []
        self._heading_levels: list[int] = []

    def flush(self):
        text = re.sub(r"\s+", " ", html.unescape("".join(self._text))).strip()
        self._text = []
        if text:
            self.blocks.append((self._heading_levels[-1] if self._heading_levels else 0, text))

    def handle_starttag(self, tag, attrs):
        if tag in _BLOCK_TAGS or _HEADING_TAG.fullmatch(tag):
            self.flush()
        if _HEADING_TAG.fullmatch(tag):
            self._heading_levels.append(int(tag[1]))

    def handle_endtag(self, tag):
        if tag in _BLOCK_TAGS or _HEADING_TAG.fullmatch(tag):
            self.flush()
        if _HEADING_TAG.fullmatch(tag) and self._heading_levels:
            self._heading_levels.pop()

    def handle_data(self, data):
        self._text.append(data)


def _blocks(body: str) -> list[tuple[int, str]]:
    """The body's text as (heading level, text) blocks, split at block tags and line breaks; level 0 is not a heading."""
    parser = _BlockParser()
    parser.feed(body)
    parser.close()
    parser.flush()
    return parser.blocks
