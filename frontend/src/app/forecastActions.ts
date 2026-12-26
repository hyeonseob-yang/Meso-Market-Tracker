"use server";

import { postToBackend } from "@/lib/backend";
import { logError } from "@/lib/cloudwatch";
import { createClient } from "@/lib/supabase/server";
import type { ForecastPoint, PriceRow } from "./components/chartConfig";
import { SNAPSHOTS_PAGE_SIZE } from "./components/snapshotPagination";

const FORECAST_SNAPSHOT_SECRET_HEADER = "x-forecast-snapshot-secret";

export type Forecast = {
  model: string;
  modelParams: Record<string, unknown> | null;
  points: ForecastPoint[];
  historyCount: number;
  updatedAt: string;
};
export type ForecastSnapshotRecord = {
  id: number;
  createdAt: string;
  model: string;
  modelParams: Record<string, unknown> | null;
  historyCount: number;
  points: ForecastPoint[];
  userId: string | null;
};
// A Forecast Snapshot without its points, for listing.
export type ForecastSnapshotSummary = Omit<ForecastSnapshotRecord, "points"> & {
  firstPoint: ForecastPoint | null;
  lastPoint: ForecastPoint | null;
  pointCount: number;
};
// `points` and `history` are added only when a snapshot's chart is opened.
export type ForecastSnapshot = ForecastSnapshotSummary & { points: ForecastPoint[]; history: PriceRow[] };

const GENERIC_ERROR = "Something went wrong - try again.";

const FORECAST_QUERY = `
  query { forecast { model modelParams points historyCount updatedAt } }
`;

const FORECAST_SNAPSHOTS_QUERY = `
  query ForecastSnapshots($limit: Int, $offset: Int) {
    forecastSnapshots(limit: $limit, offset: $offset) {
      id createdAt model modelParams historyCount userId firstPoint lastPoint pointCount
    }
    forecastSnapshotCount
  }
`;

const FORECAST_SNAPSHOT_POINTS_QUERY = `
  query ForecastSnapshotPoints($id: Int!) { forecastSnapshotPoints(id: $id) }
`;

const RECORD_FORECAST_SNAPSHOT_MUTATION = `
  mutation RecordForecastSnapshot($historyCount: Int!, $points: JSON!, $model: String!, $modelParams: JSON) {
    recordForecastSnapshot(historyCount: $historyCount, points: $points, model: $model, modelParams: $modelParams) {
      id createdAt model modelParams historyCount points userId
    }
  }
`;

const DELETE_FORECAST_SNAPSHOT_MUTATION = `
  mutation DeleteForecastSnapshot($id: Int!) {
    deleteForecastSnapshot(id: $id)
  }
`;

export async function fetchForecast(): Promise<Forecast | null> {
  const response = await fetch(`${process.env.BACKEND_URL}/price`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query: FORECAST_QUERY }),
    next: { revalidate: 300 },
  });

  if (!response.ok) {
    await logError("backend error", response.status, await response.text());
    return null;
  }

  const { data, errors } = await response.json();

  if (errors || data?.forecast === undefined) {
    await logError("GraphQL errors:", errors);
    return null;
  }

  return data.forecast as Forecast | null;
}

// The session's access token lets the backend include the viewer's own Saved Snapshots.
async function snapshotReadHeaders(): Promise<Record<string, string>> {
  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();

  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (session?.access_token) {
    headers["Authorization"] = `Bearer ${session.access_token}`;
  }
  return headers;
}

// One page of snapshots, newest first, and how many the viewer can see in total.
export async function listForecastSnapshots(
  page: number,
): Promise<{ snapshots: ForecastSnapshotSummary[]; total: number }> {
  const response = await fetch(`${process.env.BACKEND_URL}/price`, {
    method: "POST",
    headers: await snapshotReadHeaders(),
    body: JSON.stringify({
      query: FORECAST_SNAPSHOTS_QUERY,
      variables: { limit: SNAPSHOTS_PAGE_SIZE, offset: (page - 1) * SNAPSHOTS_PAGE_SIZE },
    }),
    cache: "no-store",
  });

  if (!response.ok) {
    await logError("backend error", response.status, await response.text());
    return { snapshots: [], total: 0 };
  }

  const { data, errors } = await response.json();

  if (errors || !data?.forecastSnapshots) {
    await logError("GraphQL errors:", errors);
    return { snapshots: [], total: 0 };
  }

  return {
    snapshots: data.forecastSnapshots as ForecastSnapshotSummary[],
    total: data.forecastSnapshotCount as number,
  };
}

// Null if the snapshot can't be loaded or isn't visible to the viewer.
export async function fetchForecastSnapshotPoints(id: number): Promise<ForecastPoint[] | null> {
  const response = await postToBackend(await snapshotReadHeaders(), {
    query: FORECAST_SNAPSHOT_POINTS_QUERY,
    variables: { id },
  });

  if (!response) return null;
  if (!response.ok) {
    await logError("backend error", response.status, await response.text());
    return null;
  }

  const { data, errors } = await response.json();

  if (errors || !data?.forecastSnapshotPoints) {
    await logError("GraphQL errors:", errors);
    return null;
  }

  return data.forecastSnapshotPoints as ForecastPoint[];
}

export async function saveForecastSnapshot(
  historyCount: number,
  points: ForecastPoint[],
  model: string,
  modelParams: Record<string, unknown> | null,
): Promise<{ snapshot: ForecastSnapshotRecord | null; error: string | null }> {
  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    [FORECAST_SNAPSHOT_SECRET_HEADER]: process.env.FORECAST_SNAPSHOT_SECRET ?? "",
  };
  if (session?.access_token) {
    headers["Authorization"] = `Bearer ${session.access_token}`;
  }

  const response = await postToBackend(headers, {
    query: RECORD_FORECAST_SNAPSHOT_MUTATION,
    variables: { historyCount, points, model, modelParams },
  });

  if (!response) return { snapshot: null, error: GENERIC_ERROR };
  if (!response.ok) {
    await logError("backend error", response.status, await response.text());
    return { snapshot: null, error: GENERIC_ERROR };
  }

  const { data, errors } = await response.json();

  if (errors || !data?.recordForecastSnapshot) {
    await logError("GraphQL errors:", errors);
    return { snapshot: null, error: errors?.[0]?.message ?? GENERIC_ERROR };
  }

  return { snapshot: data.recordForecastSnapshot as ForecastSnapshotRecord, error: null };
}

export async function deleteForecastSnapshot(id: number): Promise<{ ok: boolean; error: string | null }> {
  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();

  // The backend only deletes the caller's own Saved Snapshots.
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    [FORECAST_SNAPSHOT_SECRET_HEADER]: process.env.FORECAST_SNAPSHOT_SECRET ?? "",
  };
  if (session?.access_token) {
    headers["Authorization"] = `Bearer ${session.access_token}`;
  }

  const response = await postToBackend(headers, { query: DELETE_FORECAST_SNAPSHOT_MUTATION, variables: { id } });

  if (!response) return { ok: false, error: GENERIC_ERROR };
  if (!response.ok) {
    await logError("backend error", response.status, await response.text());
    return { ok: false, error: GENERIC_ERROR };
  }

  const { data, errors } = await response.json();

  if (errors) {
    await logError("GraphQL errors:", errors);
    return { ok: false, error: errors[0]?.message ?? GENERIC_ERROR };
  }

  if (!data?.deleteForecastSnapshot) {
    return { ok: false, error: "That snapshot no longer exists." };
  }

  return { ok: true, error: null };
}
