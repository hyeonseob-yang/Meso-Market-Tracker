import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/supabase/server", () => ({
  createClient: vi.fn(),
}));

import { createClient } from "@/lib/supabase/server";
import {
  deleteForecastSnapshot,
  fetchForecast,
  fetchForecastSnapshotPoints,
  listForecastSnapshots,
  saveForecastSnapshot,
} from "./forecastActions";

function mockSupabaseSession(accessToken: string | null) {
  (createClient as ReturnType<typeof vi.fn>).mockResolvedValue({
    auth: {
      getSession: () => Promise.resolve({ data: { session: accessToken ? { access_token: accessToken } : null } }),
    },
  });
}

// Default to logged-out for tests that don't care about auth state - tests
// that do (the Authorization-header-specific ones) override this themselves.
beforeEach(() => mockSupabaseSession(null));

describe("fetchForecast", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("returns null when the backend responds with an HTTP error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        text: () => Promise.resolve("Internal Server Error"),
      }),
    );

    await expect(fetchForecast()).resolves.toBeNull();
  });

  it("returns null when the response has GraphQL errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ errors: [{ message: "boom" }] }),
      }),
    );

    await expect(fetchForecast()).resolves.toBeNull();
  });

  it("returns null (the cache's own null) without treating it as an error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ data: { forecast: null } }),
      }),
    );

    await expect(fetchForecast()).resolves.toBeNull();
  });

  it("does not attach an auth header", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: { forecast: null } }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await fetchForecast();

    expect(fetchMock.mock.calls[0][1].headers["x-forecast-snapshot-secret"]).toBeUndefined();
  });
});

describe("listForecastSnapshots", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("returns an empty list when the backend responds with an HTTP error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        text: () => Promise.resolve("Internal Server Error"),
      }),
    );

    await expect(listForecastSnapshots()).resolves.toEqual({ snapshots: [], hasMore: false });
  });

  it("requests one row past the page and reports whether another page exists", async () => {
    const rows = Array.from({ length: 21 }, (_, i) => ({ id: 100 - i }));
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: { forecastSnapshots: rows } }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const page = await listForecastSnapshots(101);

    expect(JSON.parse(fetchMock.mock.calls[0][1].body).variables).toEqual({ limit: 21, before: 101 });
    expect(page.snapshots).toHaveLength(20);
    expect(page.hasMore).toBe(true);
  });

  it("reports no further page when the backend returns a short page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ data: { forecastSnapshots: [{ id: 1 }] } }),
      }),
    );

    await expect(listForecastSnapshots()).resolves.toEqual({ snapshots: [{ id: 1 }], hasMore: false });
  });

  it("does not cache (reflects a just-completed mutation immediately)", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: { forecastSnapshots: [] } }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await listForecastSnapshots();

    expect(fetchMock.mock.calls[0][1].cache).toBe("no-store");
  });

  it("attaches the Authorization header when a session exists, so visibility can be filtered by user", async () => {
    mockSupabaseSession("test-token");
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: { forecastSnapshots: [] } }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await listForecastSnapshots();

    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe("Bearer test-token");
  });

  it("omits the Authorization header when there is no session", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: { forecastSnapshots: [] } }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await listForecastSnapshots();

    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBeUndefined();
  });
});

describe("fetchForecastSnapshotPoints", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("returns the snapshot's points, sending the session so Saved Snapshots are visible", async () => {
    mockSupabaseSession("test-token");
    const points = [{ datetime: "2026-10-13T00:00:00Z", predicted: 1, lower: 0, upper: 2 }];
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: { forecastSnapshotPoints: points } }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchForecastSnapshotPoints(3)).resolves.toEqual(points);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).variables).toEqual({ id: 3 });
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe("Bearer test-token");
  });

  it("returns null when the snapshot isn't visible", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ data: { forecastSnapshotPoints: null } }),
      }),
    );

    await expect(fetchForecastSnapshotPoints(3)).resolves.toBeNull();
  });
});

describe("saveForecastSnapshot", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("returns a generic error when the backend is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));

    await expect(saveForecastSnapshot(0, [], "AutoETS", null)).resolves.toEqual({
      snapshot: null,
      error: "Something went wrong - try again.",
    });
  });

  it("attaches the forecast-snapshot secret header", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: { recordForecastSnapshot: { id: 1 } } }),
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("FORECAST_SNAPSHOT_SECRET", "test-secret");

    await saveForecastSnapshot(0, [], "AutoETS", null);

    expect(fetchMock.mock.calls[0][1].headers["x-forecast-snapshot-secret"]).toBe("test-secret");
  });

  it("attaches the Authorization header when a session exists, since the backend requires a logged-in owner", async () => {
    mockSupabaseSession("test-token");
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: { recordForecastSnapshot: { id: 1 } } }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await saveForecastSnapshot(0, [], "AutoETS", null);

    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe("Bearer test-token");
  });

  it("omits the Authorization header when there is no session", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: { recordForecastSnapshot: { id: 1 } } }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await saveForecastSnapshot(0, [], "AutoETS", null);

    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBeUndefined();
  });

  it("returns a generic error when the backend responds with an HTTP error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 403,
        text: () => Promise.resolve("Forbidden"),
      }),
    );

    await expect(saveForecastSnapshot(0, [], "AutoETS", null)).resolves.toEqual({
      snapshot: null,
      error: "Something went wrong - try again.",
    });
  });

  it("returns the backend's message on a GraphQL error, e.g. an expired login", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ data: null, errors: [{ message: "You must be logged in." }] }),
      }),
    );

    await expect(saveForecastSnapshot(0, [], "AutoETS", null)).resolves.toEqual({
      snapshot: null,
      error: "You must be logged in.",
    });
  });
});

describe("deleteForecastSnapshot", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("returns a generic error when the backend is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));

    await expect(deleteForecastSnapshot(1)).resolves.toEqual({
      ok: false,
      error: "Something went wrong - try again.",
    });
  });

  it("attaches the forecast-snapshot secret header", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: { deleteForecastSnapshot: true } }),
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("FORECAST_SNAPSHOT_SECRET", "test-secret");

    await deleteForecastSnapshot(1);

    expect(fetchMock.mock.calls[0][1].headers["x-forecast-snapshot-secret"]).toBe("test-secret");
  });

  it("attaches the Authorization header when a session exists, so the backend can check ownership", async () => {
    mockSupabaseSession("test-token");
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: { deleteForecastSnapshot: true } }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await deleteForecastSnapshot(1);

    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe("Bearer test-token");
  });

  it("returns a generic error when the backend responds with an HTTP error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 403,
        text: () => Promise.resolve("Forbidden"),
      }),
    );

    await expect(deleteForecastSnapshot(1)).resolves.toEqual({
      ok: false,
      error: "Something went wrong - try again.",
    });
  });

  it("returns the backend's message on a GraphQL error, e.g. an expired login", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ data: null, errors: [{ message: "You must be logged in." }] }),
      }),
    );

    await expect(deleteForecastSnapshot(1)).resolves.toEqual({ ok: false, error: "You must be logged in." });
  });

  it("reports a missing snapshot when nothing was deleted", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ data: { deleteForecastSnapshot: false } }),
      }),
    );

    await expect(deleteForecastSnapshot(1)).resolves.toEqual({
      ok: false,
      error: "That snapshot no longer exists.",
    });
  });
});
