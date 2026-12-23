"use client";

import { useCallback, useEffect, useRef, useState } from "react";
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
import PageControl from "./pageControl";
import SnapshotChart from "./snapshotChart";
import { clampPage, pageCount, snapshotsHref } from "./snapshotPagination";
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
  initialTotal,
  initialPage,
}: {
  initialSnapshots: ForecastSnapshotSummary[];
  initialTotal: number;
  initialPage: number;
}) {
  const [view, setView] = useState({ page: initialPage, snapshots: initialSnapshots, total: initialTotal });
  const [pageLoading, setPageLoading] = useState(false);
  // Only the latest page request is shown, if pages are changed quickly.
  const latestPageRequest = useRef(0);
  const listTop = useRef<HTMLHeadingElement>(null);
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

  const loadPage = useCallback(async (requested: number) => {
    const request = ++latestPageRequest.current;
    setPageLoading(true);
    let page = requested;
    let result = await listForecastSnapshots(page);
    // Past the end, e.g. after deleting the only snapshot on the last page.
    if (page > pageCount(result.total) && request === latestPageRequest.current) {
      page = pageCount(result.total);
      window.history.replaceState(null, "", snapshotsHref(page));
      result = await listForecastSnapshots(page);
    }
    if (request !== latestPageRequest.current) return;
    setView({ page, snapshots: result.snapshots, total: result.total });
    setExpandedId(null);
    setPageLoading(false);
  }, []);

  // The browser's Back and Forward buttons move between pages.
  useEffect(() => {
    function handlePopState() {
      loadPage(clampPage(new URLSearchParams(window.location.search).get("page"), Number.MAX_SAFE_INTEGER));
    }
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, [loadPage]);

  function goToPage(target: number) {
    const page = clampPage(target, pageCount(view.total));
    if (page === view.page) return;
    window.history.pushState(null, "", snapshotsHref(page));
    listTop.current?.scrollIntoView({ block: "start" });
    loadPage(page);
  }

  async function handleDelete(id: number) {
    setDeletingId(id);
    setDeleteError(null);
    const { ok, error } = await deleteForecastSnapshot(id);
    setDeletingId(null);
    if (ok) {
      // Reloading the page pulls the next snapshot up, so the page stays full.
      await loadPage(view.page);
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

  if (view.total === 0) {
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
      <h2 ref={listTop} className="mb-4 text-lg font-medium text-gray-900">
        Forecast Snapshots
      </h2>
      <div className={`space-y-3 ${pageLoading ? "opacity-50" : ""}`}>
        {view.snapshots.map((snapshot) => {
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
      <PageControl page={view.page} pageCount={pageCount(view.total)} onChange={goToPage} />
    </div>
  );
}
