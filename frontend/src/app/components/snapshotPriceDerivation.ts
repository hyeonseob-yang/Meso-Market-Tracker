import type { ForecastSnapshotSummary } from "../forecastActions";
import type { PriceRow } from "./chartConfig";

const MS_PER_DAY = 24 * 60 * 60 * 1000;
const MS_PER_HOUR = 60 * 60 * 1000;

// createdAt approximates the last history timestamp, within an hour.
export function horizonLabel(snapshot: ForecastSnapshotSummary): string {
  const end = snapshot.lastPoint;
  if (!end) return "";
  const days = (new Date(end.datetime).getTime() - new Date(snapshot.createdAt).getTime()) / MS_PER_DAY;
  return `${days < 1 ? days.toFixed(1) : Math.round(days)}-day horizon`;
}

// historyCount rows can span more than historyCount hours (collection gaps).
const HISTORY_FETCH_SAFETY_FACTOR = 2;

function historyFetchStart(snapshot: ForecastSnapshotSummary): number {
  return new Date(snapshot.createdAt).getTime() - snapshot.historyCount * MS_PER_HOUR * HISTORY_FETCH_SAFETY_FACTOR;
}

// Times in ms.
export type TimeRange = { since: number; until: number };

// The Price Readings a snapshot's chart needs: its training history through its last forecast point.
export function snapshotPriceRange(snapshot: ForecastSnapshotSummary, now: number): TimeRange {
  const end = new Date(snapshot.lastPoint?.datetime ?? snapshot.createdAt).getTime();
  return { since: historyFetchStart(snapshot), until: Math.min(end, now) };
}

// The ranges to fetch so that `loaded` covers `needed`. Each one touches `loaded`,
// so the loaded range stays one contiguous span.
export function missingRanges(loaded: TimeRange | null, needed: TimeRange): TimeRange[] {
  if (loaded === null) return [needed];
  const missing: TimeRange[] = [];
  if (needed.since < loaded.since) missing.push({ since: needed.since, until: loaded.since });
  if (needed.until > loaded.until) missing.push({ since: loaded.until, until: needed.until });
  return missing;
}

// Oldest first, one row per datetime.
export function mergePrices(existing: PriceRow[], incoming: PriceRow[]): PriceRow[] {
  const byDatetime = new Map([...existing, ...incoming].map((p) => [p.datetime, p]));
  return [...byDatetime.values()].sort((a, b) => new Date(a.datetime).getTime() - new Date(b.datetime).getTime());
}

// Mirrors get_recent_training_prices(before=createdAt, limit=historyCount).
export function historyForSnapshot(snapshot: ForecastSnapshotSummary, allPrices: PriceRow[] | null): PriceRow[] {
  if (allPrices === null) return [];
  const cutoff = new Date(snapshot.firstPoint?.datetime ?? snapshot.createdAt).getTime();
  const before = allPrices.filter((p) => new Date(p.datetime).getTime() < cutoff);
  return before.slice(-snapshot.historyCount);
}

export function actualForSnapshot(snapshot: ForecastSnapshotSummary, allPrices: PriceRow[] | null): PriceRow[] | null {
  if (allPrices === null) return null;
  const first = snapshot.firstPoint;
  const last = snapshot.lastPoint;
  if (!first || !last) return [];
  const start = new Date(first.datetime).getTime();
  const end = new Date(last.datetime).getTime();
  return allPrices.filter((p) => {
    const t = new Date(p.datetime).getTime();
    return t >= start && t <= end;
  });
}
