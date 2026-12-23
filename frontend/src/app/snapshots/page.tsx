import { redirect } from "next/navigation";

import { clampPage, pageCount, snapshotsHref } from "../components/snapshotPagination";
import SnapshotsList from "../components/snapshotsList";
import { listForecastSnapshots } from "../forecastActions";

export default async function SnapshotsPage({ searchParams }: { searchParams: Promise<{ page?: string | string[] }> }) {
  const { page: raw } = await searchParams;
  const requested = clampPage(typeof raw === "string" ? raw : null, Number.MAX_SAFE_INTEGER);
  const { snapshots, total } = await listForecastSnapshots(requested);

  // Invalid or out-of-range pages go to the nearest valid one, with the URL corrected.
  const page = clampPage(requested, pageCount(total));
  if (raw !== (page === 1 ? undefined : String(page))) redirect(snapshotsHref(page));

  return <SnapshotsList initialSnapshots={snapshots} initialTotal={total} initialPage={page} />;
}
