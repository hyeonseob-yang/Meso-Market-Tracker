# Meso Market Tracker

Tracks the price of meso (MapleStory's in-game currency) in Maple Points over time, forecasts where it is heading, and alerts users when it crosses their thresholds.

## Market

**Meso**:
MapleStory's in-game currency; the thing whose price is tracked.

**Maple Points**:
MapleStory's premium currency. Every price in the Tracker is Maple Points per 100M meso.
_Avoid_: NX, points

**Price Reading**:
One hourly observation of the meso market: an Average plus Buy and Sell Prices at each Order Size.
_Avoid_: row, record, data point

**Average**:
The mean traded price over the rolling 100B-meso trade window at the time of a Price Reading. Absent when the window had no completed trades.
_Avoid_: price (on its own), mean

**24h Change**:
The percentage move from an earlier Average to the latest Average: the earlier one is the last Average at least 23½ hours before the latest, so a Collector post that lands a few minutes late still counts as 24 hours, and missing readings can make the gap longer than 24 hours.
_Avoid_: daily change, 24h delta

**Order Size**:
One of the three amounts of meso the market reports prices for: 100M, 1B or 10B.
_Avoid_: tier, lot, amount

**Buy Price**:
The price per 100M meso, before any fee, to buy a given Order Size.

**Sell Price**:
The price per 100M meso, before any fee, for selling a given Order Size.

**Manual Reading**:
A Price Reading entered by hand rather than posted by the Collector, mostly history from before automated collection began. Shown on the chart but never used to train a Forecast.
_Avoid_: backfill, test entry

## Systems

**Tracker**:
This app as a whole: it stores Price Readings, produces Forecasts, and sends alerts.
_Avoid_: backend, API (when meaning the whole product)

**Collector**:
The separate program that observes the in-game market and posts one Price Reading to the Tracker each hour; the only source of non-manual readings.
_Avoid_: scraper, feed, bot

## Forecasting

**Forecast**:
The model's current projection of the Average over the coming hours, with confidence bands; refreshed once a day.
_Avoid_: prediction, projection

**Fallback Forecast**:
A Forecast made with a simple straight-line trend because the usual model couldn't be used.
_Avoid_: naive forecast, drift forecast

**Forecast Snapshot**:
A frozen copy of the Forecast as it stood at one moment, kept so it can later be compared against the Price Readings that actually arrived.
_Avoid_: saved prediction, backup

**Archived Snapshot**:
A Forecast Snapshot taken automatically once a day; the only kind with no owner, visible to everyone.
_Avoid_: daily backup

**Saved Snapshot**:
A Forecast Snapshot taken manually by a logged-in user; always owned, and visible only to that user.

## News

**News Post**:
A post on Nexon's official MapleStory news page, kept for when it was published and any Game Events it announces.
_Avoid_: article, announcement, notice

**Game Event**:
A dated period announced in a News Post, of one kind: a Sale (Cash Shop items discounted or offered), an Event (in-game) or a Maintenance (game servers down). When later News Posts repeat it, it is still one Game Event, announced by the first; a repeat whose name only adds a trailing "Event" is the same Game Event, keeping the first name.
_Avoid_: event (on its own), period, promotion

**Event Group**:
The Events under one top-level section of a News Post, such as "Burning Events" or "Other Events" in patch notes. Its period runs from its earliest Event's start to its latest Event's end. The section heading itself is never a Game Event. Events in posts without such sections belong to no Event Group.
_Avoid_: section, category, event series

## Trading

**Trade**:
A user's own record of buying or selling an Amount of meso at a price per 100M (before any fee), at a time they choose. Private to that user and never market data: never a Price Reading, never shown on the market chart, never used to train a Forecast. A fixed record of the past: a wrong Trade is deleted and logged again, not edited.
_Avoid_: transaction, order, entry

**Amount**:
How much meso a Trade bought or sold; a positive multiple of 100M.
_Avoid_: Order Size, quantity, volume

**Total**:
The Maple Points for a whole Trade before any fee: its price per 100M times the number of 100Ms in its Amount.
_Avoid_: cost, value

**Fee**:
The 1% of a sell Trade's Total that the market keeps, rounded down to a whole Maple Point. Buy Trades have no Fee.
_Avoid_: tax, commission

**Net**:
What a sell Trade actually brings in: its Total minus its Fee.
_Avoid_: proceeds, after-fee total

**Profit**:
How much better off all of a user's Trades have left them, in Maple Points, compared with not trading: the Net of every sell, minus the Total of every buy, plus the meso bought minus the meso sold valued at the most recent Average. Moves with the market even without new Trades, and can be negative.
_Avoid_: gains, P&L, return, earnings

**Trade Log**:
A user's list of their own Trades.

## Alerts

**Price Alert**:
A user's request to be notified on their own Discord webhook when the Average goes beyond a High or Low Threshold.
_Avoid_: alert subscription, breakpoint, trigger

**Threshold**:
The High or Low Average value a Price Alert watches; either may be left unset, but not both.

**Triggered**:
The state of a Price Alert while the latest Average is beyond one of its Thresholds — a state, not a moment of crossing.
_Avoid_: crossed (as a state)

**Reminder**:
A repeat notification sent once a day while a Price Alert stays Triggered.

**Cleared**:
The state of a Price Alert once the Average is back within its Thresholds; the next time it becomes Triggered notifies immediately.

**Health Alert**:
A message to the site owner when the Tracker or Collector appears broken: no new Price Readings, a stale Forecast, a Fallback Forecast caused by the usual model failing (not by too little history), a missing Archived Snapshot, News Posts no longer being collected, or the Tracker failing to respond.
_Avoid_: watchdog alert, staleness alert
