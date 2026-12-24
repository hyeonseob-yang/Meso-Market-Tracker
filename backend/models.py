import dataclasses
from enum import Enum

import strawberry
from strawberry.scalars import JSON


@dataclasses.dataclass
class _PriceFields:
    average: int
    buy100M: int
    buy1B: int
    buy10B: int
    sell100M: int
    sell1B: int
    sell10B: int
    notes: str


@strawberry.input
class PriceInput(_PriceFields):
    notes: str = ""  # optional for input only
    # Optional - if omitted, the server stamps current UTC time at insert
    # (see schema.record_price). Pass it explicitly to keep a reading's
    # original time across a retry, or when backfilling from a local backup.
    datetime: str | None = None


@strawberry.type
class PriceRecord(_PriceFields):
    average: int | None  # null when the rolling 100B-meso trade window had no completed trades
    id: int
    datetime: str


@strawberry.type
class Forecast:
    model: str
    model_params: JSON | None
    points: JSON  # list[{datetime, predicted, lower, upper}]
    history_count: int  # how many training records were used (notes='manual' already excluded)
    updated_at: str | None = None  # only set when read back from the cache (get_forecast_cache)
    fallback_reason: str | None = None  # set only for a Fallback Forecast; see forecasting.FALLBACK_*
    model_since: str | None = None  # when model or fallback_reason last changed; only set when read back


@strawberry.type
class User:
    id: str
    email: str


@strawberry.type
class AlertSubscription:
    id: int
    webhook_url: str
    name: str
    high: float | None
    low: float | None


@strawberry.enum
class TradeSide(Enum):
    BUY = "buy"
    SELL = "sell"


@strawberry.type
class Trade:
    id: int
    side: TradeSide
    amount_100m: int  # Amount in 100M-meso units
    price: int  # Maple Points per 100M, before any fee
    traded_at: str
    note: str
    total: int
    fee: int | None  # sells only
    net: int | None  # sells only


@strawberry.type
class TradeProfit:
    profit: int
    average: int  # the latest Average Profit was valued at
    average_at: str


@strawberry.enum
class GameEventKind(Enum):
    SALE = "sale"
    EVENT = "event"
    MAINTENANCE = "maintenance"


@strawberry.type
class GameEvent:
    id: int
    kind: GameEventKind
    name: str
    start_at: str
    end_at: str
    start_approximate: bool
    event_group_id: int | None


@strawberry.type
class EventGroup:
    id: int
    name: str
    start_at: str  # earliest start of its Game Events
    end_at: str  # latest end of its Game Events


@strawberry.type
class NewsPost:
    id: int
    title: str
    category: str
    published_at: str
    url: str
    game_events: list[GameEvent]  # only those it announced first
    event_groups: list[EventGroup]  # only those with any of its game_events


@strawberry.type
class NewsScrapeStatus:
    last_succeeded_at: str | None
    latest_sale_post_at: str | None  # newest sale News Post with any Game Event, repeats included


@strawberry.type
class ForecastSnapshotRecord:
    id: int
    created_at: str
    model: str
    model_params: JSON | None
    points: JSON
    history_count: int
    user_id: str | None  # null for the automated daily archive - set only when a logged-in visitor saved it manually


@strawberry.type
class ForecastSnapshotSummary:
    """A Forecast Snapshot without its points, for listing."""

    id: int
    created_at: str
    model: str
    model_params: JSON | None
    history_count: int
    user_id: str | None
    first_point: JSON | None
    last_point: JSON | None
    point_count: int
