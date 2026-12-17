"use client";

import { useCallback, useEffect, useState, useTransition } from "react";
import {
  Chart as ChartJS,
  Colors,
  Filler,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  TimeScale,
  Title,
  Tooltip,
} from "chart.js";
import "chartjs-adapter-date-fns";
import Link from "next/link";
import { Line } from "react-chartjs-2";

import { fetchPrices } from "../actions";
import { fetchForecast, saveForecastSnapshot, type Forecast } from "../forecastActions";
import { fetchNewsPosts } from "../newsActions";
import { buildChartData, buildChartOptions, computeSpanDays, type PriceRow } from "./chartConfig";
import { DEFAULT_WINDOW_LABEL, WINDOWS, windowStart, type WindowLabel } from "./chartWindows";
import CurrentPrice from "./currentPrice";
import { gameEventPlugin, type ChartLayout } from "./gameEventChartPlugin";
import { maintenancePeriods, type NewsPost } from "./gameEventLanes";
import GameEventStrip from "./gameEventStrip";
import LastReading from "./lastReading";

ChartJS.register(Colors, LinearScale, PointElement, LineElement, TimeScale, Title, Tooltip, Legend, Filler);

const PLOT_MIN_HEIGHT_PX = 256;
// Chart.js's default tick mark length.
const DEFAULT_TICK_LENGTH_PX = 8;

export default function AverageChart({
  initialPrices,
  initialNewsPosts,
  isLoggedIn,
}: {
  initialPrices: PriceRow[];
  initialNewsPosts: NewsPost[];
  isLoggedIn: boolean;
}) {
  const [selected, setSelected] = useState<WindowLabel>(DEFAULT_WINDOW_LABEL);
  const [prices, setPrices] = useState(initialPrices);
  const [newsPosts, setNewsPosts] = useState(initialNewsPosts);
  const [layout, setLayout] = useState<ChartLayout | null>(null);
  const [stripHeight, setStripHeight] = useState(0);
  const [showForecast, setShowForecast] = useState(false);
  const [forecast, setForecast] = useState<Forecast | null>(null);
  const [forecastLoading, setForecastLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [justSaved, setJustSaved] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  // Axis end; updated when the window changes.
  const [now, setNow] = useState(() => Date.now());
  const [isPending, startTransition] = useTransition();

  // Fetched on mount, independent of showForecast.
  useEffect(() => {
    let cancelled = false;
    fetchForecast().then((result) => {
      if (!cancelled) {
        setForecast(result);
        setForecastLoading(false);
      }
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const visiblePoints = showForecast ? (forecast?.points ?? []) : [];

  // Keeps the previous object when nothing moved, so the chart's own update doesn't loop.
  const handleLayout = useCallback((next: ChartLayout) => {
    setLayout((prev) =>
      prev &&
      prev.left === next.left &&
      prev.width === next.width &&
      prev.bottom === next.bottom &&
      prev.min === next.min &&
      prev.max === next.max
        ? prev
        : next,
    );
  }, []);

  function selectWindow(window: (typeof WINDOWS)[number]) {
    setSelected(window.label);
    const until = new Date();
    const since = window.since?.(until);
    setNow(until.getTime());
    startTransition(async () => {
      // Future Game Events too: the strip clips them to the axis.
      const [nextPrices, nextNewsPosts] = await Promise.all([
        fetchPrices(since?.toISOString(), until.toISOString()),
        fetchNewsPosts(since?.toISOString()),
      ]);
      setPrices(nextPrices);
      setNewsPosts(nextNewsPosts);
    });
  }

  async function handleSaveSnapshot() {
    if (!forecast) return;
    setIsSaving(true);
    setSaveError(null);
    // forecast.historyCount is how many actual training records the model
    // was fit on (manual/test entries already excluded) - not `prices`,
    // which is whatever window is currently displayed and may include those.
    const { snapshot, error } = await saveForecastSnapshot(
      forecast.historyCount,
      forecast.points,
      forecast.model,
      forecast.modelParams,
    );
    setIsSaving(false);
    if (snapshot) {
      setJustSaved(true);
      setTimeout(() => setJustSaved(false), 2000);
    } else {
      setSaveError(error);
    }
  }

  const axis = { start: windowStart(selected, new Date(now))?.getTime(), end: now };
  const options = buildChartOptions(computeSpanDays(axis, prices, visiblePoints), axis);
  // Longer tick marks push the date labels down to make room for the Game Event strip,
  // and run through it as grid lines.
  const chartOptions = {
    ...options,
    scales: {
      ...options.scales,
      x: { ...options.scales.x, grid: { tickLength: stripHeight + DEFAULT_TICK_LENGTH_PX } },
    },
    plugins: {
      ...options.plugins,
      gameEvents: { maintenances: maintenancePeriods(newsPosts), onLayout: handleLayout },
    },
  };

  return (
    <div className="flex h-full flex-col">
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div role="group" aria-label="Time window" className="flex gap-2">
          {WINDOWS.map((window) => (
            <button
              key={window.label}
              type="button"
              onClick={() => selectWindow(window)}
              disabled={isPending}
              aria-pressed={selected === window.label}
              className={`rounded px-3 py-1 text-sm font-medium disabled:opacity-50 ${
                selected === window.label ? "bg-blue-700 text-white" : "bg-white text-gray-700 hover:bg-gray-200"
              }`}
            >
              {window.label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-4">
          {showForecast &&
            forecast &&
            forecast.points.length > 0 &&
            (isLoggedIn ? (
              <>
                {saveError && <span className="text-sm text-red-600">{saveError}</span>}
                <button
                  type="button"
                  onClick={handleSaveSnapshot}
                  disabled={isSaving}
                  className="rounded bg-green-600 px-3 py-1 text-sm font-medium text-white hover:bg-green-700 disabled:opacity-50"
                >
                  {isSaving ? "Saving…" : justSaved ? "Saved ✓" : "Save Snapshot"}
                </button>
              </>
            ) : (
              <Link href="/login" className="text-sm font-medium text-blue-700 hover:underline">
                Log in to save a snapshot
              </Link>
            ))}
          <button
            type="button"
            onClick={() => setShowForecast((v) => !v)}
            aria-pressed={showForecast}
            className={`rounded px-3 py-1 text-sm font-medium ${
              showForecast ? "bg-orange-600 text-white" : "bg-white text-gray-700 hover:bg-gray-200"
            }`}
          >
            {showForecast ? "Hide Forecast" : "Show Forecast"}
          </button>
        </div>
      </div>
      <div className="mb-2">
        <LastReading datetime={prices[prices.length - 1]?.datetime} />
        <CurrentPrice prices={prices} />
      </div>
      {/* Chart.js caps the x-axis, which holds the strip, at half the chart's height. */}
      <div className="relative flex-1" style={{ minHeight: PLOT_MIN_HEIGHT_PX + 2 * stripHeight }}>
        <Line options={chartOptions} data={buildChartData(prices, visiblePoints)} plugins={[gameEventPlugin]} />
        {layout && (
          <div className="absolute" style={{ top: layout.bottom, left: layout.left, width: layout.width }}>
            <GameEventStrip posts={newsPosts} layout={layout} onHeight={setStripHeight} />
          </div>
        )}
      </div>
      {showForecast && forecastLoading && <p className="mt-2 text-xs text-gray-500">Loading forecast…</p>}
      {showForecast && forecast && <p className="mt-2 text-xs text-gray-500">Model: {forecast.model}</p>}
    </div>
  );
}
