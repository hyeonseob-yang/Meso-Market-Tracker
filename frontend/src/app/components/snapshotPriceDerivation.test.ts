import { describe, expect, it } from "vitest";

import type { ForecastSnapshotSummary } from "../forecastActions";
import type { PriceRow } from "./chartConfig";
import {
  actualForSnapshot,
  historyForSnapshot,
  horizonLabel,
  mergePrices,
  missingRanges,
  snapshotPriceRange,
} from "./snapshotPriceDerivation";

function snapshot(overrides: Partial<ForecastSnapshotSummary> = {}): ForecastSnapshotSummary {
  return {
    id: 1,
    createdAt: "2026-10-13T00:00:00Z",
    model: "AutoETS",
    modelParams: null,
    historyCount: 3,
    userId: null,
    firstPoint: { datetime: "2026-10-13T00:00:00Z", predicted: 100, lower: 90, upper: 110 },
    lastPoint: { datetime: "2026-10-15T00:00:00Z", predicted: 104, lower: 94, upper: 114 },
    pointCount: 2,
    ...overrides,
  };
}

describe("horizonLabel", () => {
  it("rounds to whole days for multi-day horizons", () => {
    expect(horizonLabel(snapshot())).toBe("2-day horizon");
  });

  it("returns an empty string when there are no forecast points", () => {
    expect(horizonLabel(snapshot({ firstPoint: null, lastPoint: null, pointCount: 0 }))).toBe("");
  });
});

const HOUR = 60 * 60 * 1000;

describe("snapshotPriceRange", () => {
  it("spans the padded training history through the last forecast point", () => {
    const s = snapshot({ createdAt: "2026-10-13T00:00:00Z", historyCount: 10 });

    const range = snapshotPriceRange(s, Date.parse("2026-12-01T00:00:00Z"));

    // historyCount hours, padded by the module's 2x safety factor, back from createdAt.
    expect(range.since).toBe(Date.parse("2026-10-13T00:00:00Z") - 10 * 2 * HOUR);
    expect(range.until).toBe(Date.parse("2026-10-15T00:00:00Z"));
  });

  it("stops at now when the forecast reaches into the future", () => {
    const now = Date.parse("2026-10-14T00:00:00Z");

    expect(snapshotPriceRange(snapshot(), now).until).toBe(now);
  });
});

describe("missingRanges", () => {
  const loaded = { since: 10 * HOUR, until: 20 * HOUR };

  it("needs the whole range when nothing is loaded", () => {
    expect(missingRanges(null, { since: 0, until: HOUR })).toEqual([{ since: 0, until: HOUR }]);
  });

  it("needs nothing when the range is already loaded", () => {
    expect(missingRanges(loaded, { since: 12 * HOUR, until: 18 * HOUR })).toEqual([]);
  });

  it("fetches only the part before what's loaded for an overlapping older range", () => {
    expect(missingRanges(loaded, { since: 8 * HOUR, until: 15 * HOUR })).toEqual([
      { since: 8 * HOUR, until: 10 * HOUR },
    ]);
  });

  it("fetches only the part after what's loaded for an overlapping newer range", () => {
    expect(missingRanges(loaded, { since: 15 * HOUR, until: 21 * HOUR })).toEqual([
      { since: 20 * HOUR, until: 21 * HOUR },
    ]);
  });

  it("fetches both sides for a range that covers what's loaded", () => {
    expect(missingRanges(loaded, { since: 5 * HOUR, until: 25 * HOUR })).toEqual([
      { since: 5 * HOUR, until: 10 * HOUR },
      { since: 20 * HOUR, until: 25 * HOUR },
    ]);
  });

  it("fills the gap up to what's loaded for a range that doesn't touch it", () => {
    expect(missingRanges(loaded, { since: 2 * HOUR, until: 4 * HOUR })).toEqual([
      { since: 2 * HOUR, until: 10 * HOUR },
    ]);
  });
});

describe("mergePrices", () => {
  it("sorts oldest first and keeps one row per datetime", () => {
    const existing: PriceRow[] = [
      { datetime: "2026-10-13T01:00:00Z", average: 2 },
      { datetime: "2026-10-13T02:00:00Z", average: 3 },
    ];
    const incoming: PriceRow[] = [
      { datetime: "2026-10-13T00:00:00Z", average: 1 },
      { datetime: "2026-10-13T01:00:00Z", average: 2 },
    ];

    expect(mergePrices(existing, incoming).map((p) => p.average)).toEqual([1, 2, 3]);
  });
});

describe("historyForSnapshot", () => {
  const hourly: PriceRow[] = Array.from({ length: 5 }, (_, i) => ({
    datetime: new Date(Date.UTC(2026, 9, 12, i)).toISOString(),
    average: 100 + i,
  }));

  it("returns an empty array when prices haven't loaded yet", () => {
    expect(historyForSnapshot(snapshot(), null)).toEqual([]);
  });

  it("takes the last historyCount rows before the forecast's start", () => {
    const s = snapshot({
      historyCount: 2,
      firstPoint: { datetime: new Date(Date.UTC(2026, 9, 12, 4)).toISOString(), predicted: 1, lower: 0, upper: 2 },
    });

    const result = historyForSnapshot(s, hourly);

    expect(result.map((p) => p.average)).toEqual([102, 103]);
  });

  it("falls back to createdAt as the cutoff when there are no forecast points", () => {
    const s = snapshot({
      historyCount: 2,
      createdAt: new Date(Date.UTC(2026, 9, 12, 4)).toISOString(),
      firstPoint: null,
      lastPoint: null,
      pointCount: 0,
    });

    const result = historyForSnapshot(s, hourly);

    expect(result.map((p) => p.average)).toEqual([102, 103]);
  });
});

describe("actualForSnapshot", () => {
  it("returns null when prices haven't loaded yet", () => {
    expect(actualForSnapshot(snapshot(), null)).toBeNull();
  });

  it("returns an empty array when there are no forecast points", () => {
    expect(actualForSnapshot(snapshot({ firstPoint: null, lastPoint: null, pointCount: 0 }), [])).toEqual([]);
  });

  it("includes only prices within the forecast's own range, inclusive", () => {
    const s = snapshot({
      firstPoint: { datetime: "2026-10-13T00:00:00Z", predicted: 1, lower: 0, upper: 2 },
      lastPoint: { datetime: "2026-10-13T02:00:00Z", predicted: 1, lower: 0, upper: 2 },
    });
    const prices: PriceRow[] = [
      { datetime: "2026-10-12T23:00:00Z", average: 1 }, // before - excluded
      { datetime: "2026-10-13T00:00:00Z", average: 2 }, // at start - included
      { datetime: "2026-10-13T01:00:00Z", average: 3 }, // inside - included
      { datetime: "2026-10-13T02:00:00Z", average: 4 }, // at end - included
      { datetime: "2026-10-13T03:00:00Z", average: 5 }, // after - excluded
    ];

    const result = actualForSnapshot(s, prices);

    expect(result?.map((p) => p.average)).toEqual([2, 3, 4]);
  });
});
