import type { PriceRow } from "./chartConfig";

const MS_PER_HOUR = 60 * 60 * 1000;
// 24h Change compares with the last Average at least this long before the latest.
const COMPARISON_MIN_GAP_MS = 23.5 * MS_PER_HOUR;

export type CurrentPrice = {
  average: number;
  changePercent: number | null;
  gapHours: number | null;
};

// Expects rows in ascending datetime order, as the chart holds them.
export function computeCurrentPrice(rows: PriceRow[]): CurrentPrice | null {
  const withAverage = rows.filter((row): row is PriceRow & { average: number } => row.average !== null);
  const latest = withAverage[withAverage.length - 1];
  if (latest === undefined) return null;

  const latestMs = new Date(latest.datetime).getTime();
  const earlier = withAverage.findLast((row) => latestMs - new Date(row.datetime).getTime() >= COMPARISON_MIN_GAP_MS);
  if (earlier === undefined) return { average: latest.average, changePercent: null, gapHours: null };

  const change = ((latest.average - earlier.average) / earlier.average) * 100;
  return {
    average: latest.average,
    // `+ 0` turns -0 into 0.
    changePercent: Math.round(change * 10) / 10 + 0,
    gapHours: Math.round((latestMs - new Date(earlier.datetime).getTime()) / MS_PER_HOUR),
  };
}

export default function CurrentPrice({ prices }: { prices: PriceRow[] }) {
  const current = computeCurrentPrice(prices);
  if (current === null) return null;

  const { average, changePercent, gapHours } = current;
  return (
    <p className="text-sm text-gray-500">
      · Average: {average.toLocaleString("en-US")} Maple Points per 100M
      {changePercent !== null && (
        <span className={changePercent > 0 ? "text-green-600" : changePercent < 0 ? "text-red-600" : undefined}>
          {" "}
          {changePercent > 0 ? "▲ " : changePercent < 0 ? "▼ " : ""}
          {Math.abs(changePercent).toFixed(1)}%{gapHours !== 24 && ` over ${gapHours}h`}
        </span>
      )}
    </p>
  );
}
