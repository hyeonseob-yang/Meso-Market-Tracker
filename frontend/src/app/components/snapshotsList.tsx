"use client";

import { useRef, useState } from "react";
import { format } from "date-fns";

import { fetchPrices } from "../actions";
import { toUtcDisplayDate } from "../dateDisplay";
import {
  deleteForecastSnapshot,
  fetchForecastSnapshotPoints,
  listForecastSnapshots,
  type ForecastSnapshotSummary,
} from "../forecastActions";
import type { ForecastPoint, PriceRow } from "./chartConfig";
import ConfirmDeleteButton from "./confirmDeleteButton";
import LoadingText from "./loadingText";
import SnapshotChart from "./snapshotChart";
import {
  actualForSnapshot,
  historyForSnapshot,
  horizonLabel,
  mergePrices,
  missingRanges,
  snapshotPriceRange,
  type TimeRange,
} from "./snapshotPriceDerivation";

export default function SnapshotsList({
  initialSnapshots,
  initialHasMore,
}: {
  initialSnapshots: ForecastSnapshotSummary[];
  initialHasMore: boolean;
}) {
  const [snapshots, setSnapshots] = useState(initialSnapshots);
  const [hasMore, setHasMore] = useState(initialHasMore);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [deleteError, setDeleteError] = useState<{ id: number; message: string | null } | null>(null);
  // Keyed by snapshot id; null when the points couldn't be loaded.
  const [pointsById, setPointsById] = useState<Record<number, ForecastPoint[] | null>>({});
  const [prices, setPrices] = useState<PriceRow[]>([]);
  const [pricesLoading, setPricesLoading] = useState(false);
  const loadedRange = useRef<TimeRange | null>(null);
  // Fixed, so snapshots that reach into the future all need readings up to the same time.
  const [openedAt] = useState(() => Date.now());
  // Price fetches run one after another, so each sees the range the previous one loaded.
  const priceFetchQueue = useRef<Promise<void>>(Promise.resolve());

  function ensurePricesLoaded(snapshot: ForecastSnapshotSummary) {
    priceFetchQueue.current = priceFetchQueue.current
      .then(async () => {
        const needed = snapshotPriceRange(snapshot, openedAt);
        const missing = missingRanges(loadedRange.current, needed);
        if (missing.length === 0) return;

        setPricesLoading(true);
        const fetched = await Promise.all(
          missing.map((r) => fetchPrices(new Date(r.since).toISOString(), new Date(r.until).toISOString())),
        );
        const loaded = loadedRange.current;
        loadedRange.current = loaded
          ? { since: Math.min(loaded.since, needed.since), until: Math.max(loaded.until, needed.until) }
          : needed;
        setPrices((existing) => fetched.reduce(mergePrices, existing));
      })
      .catch(() => {})
      .finally(() => setPricesLoading(false));
  }

  function ensurePointsLoaded(id: number) {
    if (id in pointsById) return;
    fetchForecastSnapshotPoints(id).then((points) => setPointsById((byId) => ({ ...byId, [id]: points })));
  }

  async function handleLoadMore() {
    setIsLoadingMore(true);
    const page = await listForecastSnapshots(snapshots[snapshots.length - 1]?.id);
    setSnapshots((existing) => [...existing, ...page.snapshots]);
    setHasMore(page.hasMore);
    setIsLoadingMore(false);
  }

  async function handleDelete(id: number) {
    setDeletingId(id);
    setDeleteError(null);
    const { ok, error } = await deleteForecastSnapshot(id);
    setDeletingId(null);
    if (ok) {
      setSnapshots((existing) => existing.filter((s) => s.id !== id));
      if (expandedId === id) setExpandedId(null);
    } else {
      setDeleteError({ id, message: error });
    }
  }

  function handleToggleExpand(snapshot: ForecastSnapshotSummary) {
    const wasExpanded = expandedId === snapshot.id;
    setExpandedId(wasExpanded ? null : snapshot.id);
    if (!wasExpanded) {
      ensurePointsLoaded(snapshot.id);
      ensurePricesLoaded(snapshot);
    }
  }

  // Null while a fetch is filling in readings the expanded snapshot needs.
  const allPrices = pricesLoading ? null : prices;

  if (snapshots.length === 0) {
    return (
      <div>
        <h2 className="text-lg font-medium text-gray-900">Forecast Snapshots</h2>
        <p className="mt-2 text-gray-600">No Forecast Snapshots yet.</p>
        <p className="mt-1 text-sm text-gray-500">
          Go to the Chart tab, turn on &quot;Show Forecast&quot;, and click &quot;Save Snapshot&quot;.
        </p>
      </div>
    );
  }

  return (
    <div>
      <h2 className="mb-4 text-lg font-medium text-gray-900">Forecast Snapshots</h2>
      <div className="space-y-3">
        {snapshots.map((snapshot) => {
          const first = snapshot.firstPoint;
          const last = snapshot.lastPoint;
          const isExpanded = expandedId === snapshot.id;
          const points = pointsById[snapshot.id];
          const createdLabel = format(toUtcDisplayDate(snapshot.createdAt), "MMM d, yyyy HH:mm 'UTC'");

          return (
            <div key={snapshot.id} className="rounded border border-gray-200 bg-white p-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <p className="font-medium text-gray-900">{createdLabel}</p>
                  <p className="text-sm text-gray-600">
                    {horizonLabel(snapshot)} · {snapshot.historyCount} history points · {snapshot.pointCount} forecast
                    points
                    {first && last && (
                      <>
                        {" "}
                        · predicted {Math.round(first.predicted)} → {Math.round(last.predicted)}
                      </>
                    )}{" "}
                    · model: {snapshot.model}
                  </p>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => handleToggleExpand(snapshot)}
                    className="rounded px-3 py-1 text-sm font-medium bg-white text-gray-700 hover:bg-gray-200"
                  >
                    {isExpanded ? "Hide" : "View"}
                  </button>
                  {/* Listed owned snapshots are always the viewer's own; ownerless ones are Archived. */}
                  {snapshot.userId !== null && (
                    <ConfirmDeleteButton
                      itemName="Forecast Snapshot"
                      itemLabel={createdLabel}
                      isDeleting={deletingId === snapshot.id}
                      onConfirm={() => handleDelete(snapshot.id)}
                    />
                  )}
                </div>
              </div>
              {deleteError?.id === snapshot.id && <p className="mt-2 text-sm text-red-600">{deleteError.message}</p>}
              {isExpanded && (
                <div className="mt-4">
                  {points === undefined ? (
                    <LoadingText message="Loading forecast…" />
                  ) : points === null ? (
                    <p className="text-sm text-red-600">Couldn&apos;t load this snapshot - try again later.</p>
                  ) : (
                    <SnapshotChart
                      snapshot={{ ...snapshot, points, history: historyForSnapshot(snapshot, allPrices) }}
                      actual={actualForSnapshot(snapshot, allPrices)}
                    />
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
      {hasMore && (
        <button
          type="button"
          onClick={handleLoadMore}
          disabled={isLoadingMore}
          className="mt-4 rounded bg-white px-3 py-1 text-sm font-medium text-gray-700 hover:bg-gray-200 disabled:opacity-50"
        >
          {isLoadingMore ? "Loading…" : "Load more"}
        </button>
      )}
    </div>
  );
}
