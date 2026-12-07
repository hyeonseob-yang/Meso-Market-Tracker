import { describe, expect, it } from "vitest";

import type { PriceRow } from "./chartConfig";
import { computeCurrentPrice } from "./currentPrice";

const LATEST = "2026-11-30T14:01:58Z";
const MS_PER_HOUR = 60 * 60 * 1000;

function hoursBeforeLatest(hours: number, minutes = 0): string {
  return new Date(Date.parse(LATEST) - hours * MS_PER_HOUR - minutes * 60 * 1000).toISOString();
}

describe("computeCurrentPrice", () => {
  it("compares with the reading 24 hours earlier", () => {
    const rows: PriceRow[] = [
      { datetime: hoursBeforeLatest(25), average: 390 },
      { datetime: hoursBeforeLatest(24), average: 400 },
      { datetime: hoursBeforeLatest(1), average: 405 },
      { datetime: LATEST, average: 410 },
    ];
    expect(computeCurrentPrice(rows)).toEqual({ average: 410, changePercent: 2.5, gapHours: 24 });
  });

  it("counts a reading posted a few minutes late as 24 hours", () => {
    const rows: PriceRow[] = [
      { datetime: hoursBeforeLatest(25), average: 390 },
      { datetime: hoursBeforeLatest(23, 58), average: 400 },
      { datetime: LATEST, average: 410 },
    ];
    expect(computeCurrentPrice(rows)).toEqual({ average: 410, changePercent: 2.5, gapHours: 24 });
  });

  it("falls back to the hour before when the 24-hour reading is missing", () => {
    const rows: PriceRow[] = [
      { datetime: hoursBeforeLatest(25), average: 400 },
      { datetime: hoursBeforeLatest(23), average: 390 },
      { datetime: LATEST, average: 410 },
    ];
    expect(computeCurrentPrice(rows)).toEqual({ average: 410, changePercent: 2.5, gapHours: 25 });
  });

  it("reaches back across a long gap", () => {
    const rows: PriceRow[] = [
      { datetime: hoursBeforeLatest(72), average: 400 },
      { datetime: hoursBeforeLatest(2), average: 390 },
      { datetime: LATEST, average: 410 },
    ];
    expect(computeCurrentPrice(rows)).toEqual({ average: 410, changePercent: 2.5, gapHours: 72 });
  });

  it("skips readings without an Average at either end", () => {
    const rows: PriceRow[] = [
      { datetime: hoursBeforeLatest(25), average: 400 },
      { datetime: hoursBeforeLatest(24), average: null },
      { datetime: hoursBeforeLatest(1), average: 410 },
      { datetime: LATEST, average: null },
    ];
    expect(computeCurrentPrice(rows)).toEqual({ average: 410, changePercent: 2.5, gapHours: 24 });
  });

  it("gives only the price when there is no reading 24 hours back", () => {
    const rows: PriceRow[] = [
      { datetime: hoursBeforeLatest(23), average: 400 },
      { datetime: LATEST, average: 410 },
    ];
    expect(computeCurrentPrice(rows)).toEqual({ average: 410, changePercent: null, gapHours: null });
  });

  it("rounds a tiny fall to 0.0%, not -0.0%", () => {
    const rows: PriceRow[] = [
      { datetime: hoursBeforeLatest(24), average: 4001 },
      { datetime: LATEST, average: 4000 },
    ];
    expect(Object.is(computeCurrentPrice(rows)?.changePercent, 0)).toBe(true);
  });

  it("rounds the change to one decimal place", () => {
    const rows: PriceRow[] = [
      { datetime: hoursBeforeLatest(24), average: 300 },
      { datetime: LATEST, average: 301 },
    ];
    expect(computeCurrentPrice(rows)?.changePercent).toBe(0.3);
  });

  it("returns null when no reading has an Average", () => {
    expect(computeCurrentPrice([{ datetime: LATEST, average: null }])).toBeNull();
    expect(computeCurrentPrice([])).toBeNull();
  });
});
