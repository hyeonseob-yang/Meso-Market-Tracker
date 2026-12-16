import { describe, expect, it } from "vitest";

import type { ForecastPoint } from "./chartConfig";
import { axisEnd, type WindowLabel } from "./chartWindows";

const DAY_MS = 24 * 60 * 60 * 1000;
const NOW = new Date("2026-12-15T12:00:00Z");

function lookAheadDays(end: number): number {
  return (end - NOW.getTime()) / DAY_MS;
}

function point(datetime: string): ForecastPoint {
  return { datetime, predicted: 100, lower: 90, upper: 110 };
}

describe("axisEnd", () => {
  // A quarter of each window; DST shifts stay well within toBeCloseTo's 0.05-day tolerance.
  it.each<[WindowLabel, number]>([
    ["1W", 7 / 4],
    ["1M", 30 / 4],
    ["3M", 91 / 4],
    ["1Y", 365 / 4],
    ["All", 90],
  ])("looks ahead from now for %s with the Forecast off", (label, days) => {
    expect(lookAheadDays(axisEnd(label, NOW))).toBeCloseTo(days, 1);
  });

  it.each<WindowLabel>(["1W", "1M", "3M", "1Y", "All"])(
    "extends to the last Forecast point past the look-ahead for %s",
    (label) => {
      const lastPoint = "2027-12-15T12:00:00Z";
      const forecast = [point("2026-12-15T13:00:00Z"), point(lastPoint)];
      expect(axisEnd(label, NOW, forecast)).toBe(new Date(lastPoint).getTime());
    },
  );

  it.each<WindowLabel>(["1W", "1M", "3M", "1Y", "All"])(
    "keeps the look-ahead when the Forecast ends before it for %s",
    (label) => {
      const forecast = [point("2026-12-15T13:00:00Z"), point("2026-12-15T14:00:00Z")];
      expect(axisEnd(label, NOW, forecast)).toBe(axisEnd(label, NOW));
    },
  );
});
