import type { ChartData } from "chart.js";

// average is null when the rolling 100B-meso trade window had no completed trades.
export type PriceRow = { datetime: string; average: number | null };

export type ForecastPoint = { datetime: string; predicted: number; lower: number; upper: number };

// Spans this short use bare weekday names, overriding Chart.js's unit auto-detection.
const WEEKDAY_LABEL_MAX_SPAN_DAYS = 9;

const MIN_DATE_LABEL_GAP_PX = 16;

// Times in ms. The x-axis starts exactly at `start` (if given) and reaches at
// least `end`, so missing data shows as a gap instead of the axis shrinking.
export type AxisBounds = { start?: number; end: number };

export function buildChartOptions(spanDays: number, axis: AxisBounds) {
  const useWeekdayNames = spanDays <= WEEKDAY_LABEL_MAX_SPAN_DAYS;
  return {
    responsive: true,
    // Height comes from the container, not an aspect ratio derived from width.
    maintainAspectRatio: false,
    // No point markers - data is dense enough that they just clutter the line.
    elements: {
      point: {
        radius: 0,
      },
    },
    // Without markers there's no hit target to intersect - hover by x-position instead.
    interaction: {
      mode: "index" as const,
      intersect: false,
    },
    plugins: {
      legend: {
        position: "top" as const,
        labels: {
          // Upper/lower bound datasets only shade the confidence band - no legend entry.
          filter: (item: { text: string }) => item.text !== "Forecast range",
        },
      },
    },
    scales: {
      x: {
        type: "time" as const,
        min: axis.start,
        // Unlike max, still extends past `end` for later points (the Forecast).
        suggestedMax: axis.end,
        time: {
          tooltipFormat: "MMM d, yyyy HH:mm",
          unit: useWeekdayNames ? ("day" as const) : undefined,
          displayFormats: {
            hour: "h a",
            day: useWeekdayNames ? "EEE" : "MMM d",
            week: "MMM d",
            month: "MMM yyyy",
          },
        },
        ticks: {
          autoSkip: true,
          autoSkipPadding: MIN_DATE_LABEL_GAP_PX,
          maxTicksLimit: 8,
          maxRotation: 0,
        },
        title: {
          display: true,
          text: "Date",
        },
      },
      y: {
        title: {
          display: true,
          text: "Price",
        },
      },
    },
  };
}

export function computeSpanDays(
  axis: AxisBounds,
  history: PriceRow[],
  forecast: ForecastPoint[] = [],
  actual: PriceRow[] = [],
): number {
  const times = [...history, ...forecast, ...actual].map((p) => new Date(p.datetime).getTime());
  if (times.length > 0) {
    times.push(axis.end);
    if (axis.start !== undefined) times.push(axis.start);
  }
  if (times.length < 2) return 0;
  return (Math.max(...times) - Math.min(...times)) / (24 * 60 * 60 * 1000);
}

export function forecastDatasets(
  history: PriceRow[],
  forecast: ForecastPoint[],
): NonNullable<ChartData<"line", { x: string; y: number | null }[]>["datasets"]> {
  if (forecast.length === 0) return [];

  // The Forecast can start before the newest readings, so it joins the last one before it.
  const start = new Date(forecast[0].datetime).getTime();
  const anchor = history.filter((p) => new Date(p.datetime).getTime() < start).at(-1);
  const lead = anchor ? [{ x: anchor.datetime, y: anchor.average }] : [];

  return [
    // Upper bound first, then lower bound filling back to it (Chart.js's
    // `fill: "-1"` means "fill to the dataset defined just before this
    // one") - together they shade the confidence band between them.
    {
      label: "Forecast range",
      data: [...lead, ...forecast.map((f) => ({ x: f.datetime, y: f.upper }))],
      borderWidth: 0,
      fill: false,
    },
    {
      label: "Forecast range",
      data: [...lead, ...forecast.map((f) => ({ x: f.datetime, y: f.lower }))],
      borderWidth: 0,
      backgroundColor: "rgba(234, 88, 12, 0.15)",
      fill: "-1",
    },
    {
      // Orange - high-contrast against the blue "Average" line.
      label: "Forecast",
      data: [...lead, ...forecast.map((f) => ({ x: f.datetime, y: f.predicted }))],
      borderColor: "#ea580c",
      borderDash: [6, 6],
    },
  ];
}

export function buildChartData(
  history: PriceRow[],
  forecast: ForecastPoint[],
  // For comparing a saved snapshot's forecast against what really happened.
  actual: PriceRow[] = [],
): ChartData<"line", { x: string; y: number | null }[]> {
  return {
    datasets: [
      {
        label: "Average",
        data: history.map((p) => ({ x: p.datetime, y: p.average })),
        borderColor: "#1d4ed8",
      },
      ...forecastDatasets(history, forecast),
      ...(actual.length > 0
        ? [
            {
              label: "Actual",
              data: actual.map((p) => ({ x: p.datetime, y: p.average })),
              borderColor: "#16a34a",
            },
          ]
        : []),
    ],
  };
}

export type AccuracyMetrics = { n: number; mae: number; mape: number };

// Matches each actual Price Reading to its nearest predicted point (within
// half an hour, since predicted points are hourly) and averages the error -
// only over whatever portion of the Forecast horizon has actually elapsed.
export function computeAccuracy(points: ForecastPoint[], actual: PriceRow[]): AccuracyMetrics {
  const MAX_MATCH_MS = 30 * 60 * 1000;
  let sumAbsError = 0;
  let sumPctError = 0;
  let n = 0;

  for (const a of actual) {
    if (a.average === null) continue;

    const t = new Date(a.datetime).getTime();
    let nearest: ForecastPoint | null = null;
    let nearestDist = Infinity;
    for (const p of points) {
      const dist = Math.abs(new Date(p.datetime).getTime() - t);
      if (dist < nearestDist) {
        nearestDist = dist;
        nearest = p;
      }
    }
    if (nearest && nearestDist <= MAX_MATCH_MS) {
      const error = Math.abs(a.average - nearest.predicted);
      sumAbsError += error;
      sumPctError += (error / a.average) * 100;
      n += 1;
    }
  }

  return n > 0 ? { n, mae: sumAbsError / n, mape: sumPctError / n } : { n: 0, mae: 0, mape: 0 };
}
