import { addMonths, subDays, subMonths, subYears } from "date-fns";

import type { ForecastPoint } from "./chartConfig";

export const WINDOWS = [
  { label: "1W", since: (now: Date) => subDays(now, 7) },
  { label: "1M", since: (now: Date) => subMonths(now, 1) },
  { label: "3M", since: (now: Date) => subMonths(now, 3) },
  { label: "1Y", since: (now: Date) => subYears(now, 1) },
  { label: "All", since: null },
] as const;

export type WindowLabel = (typeof WINDOWS)[number]["label"];

export const DEFAULT_WINDOW_LABEL: WindowLabel = "1M";

// Start of the window ending at `now`, or undefined for "All".
export function windowStart(label: WindowLabel, now: Date): Date | undefined {
  return WINDOWS.find((window) => window.label === label)?.since?.(now);
}

const LOOK_AHEAD_FRACTION = 1 / 4;
const ALL_LOOK_AHEAD_MONTHS = 3;

// Axis end in ms: a fraction of the window past `now`, or the last Forecast point if later.
export function axisEnd(label: WindowLabel, now: Date, forecast: ForecastPoint[] = []): number {
  const start = windowStart(label, now);
  const lookAheadEnd = start
    ? now.getTime() + (now.getTime() - start.getTime()) * LOOK_AHEAD_FRACTION
    : addMonths(now, ALL_LOOK_AHEAD_MONTHS).getTime();
  return Math.max(lookAheadEnd, ...forecast.map((point) => new Date(point.datetime).getTime()));
}
