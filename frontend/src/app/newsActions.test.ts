import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchNewsPosts } from "./newsActions";

vi.mock("@/lib/cloudwatch", () => ({ logError: vi.fn() }));

describe("fetchNewsPosts", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("returns an empty list when the backend responds with an HTTP error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: false, status: 500, text: () => Promise.resolve("Internal Server Error") }),
    );

    await expect(fetchNewsPosts()).resolves.toEqual([]);
  });

  it("returns an empty list on GraphQL errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: true, status: 200, json: () => Promise.resolve({ errors: [{ message: "x" }] }) }),
    );

    await expect(fetchNewsPosts()).resolves.toEqual([]);
  });

  it("sends since/until as GraphQL variables and returns the posts", async () => {
    const posts = [{ id: 1, title: "t", url: "u", gameEvents: [], eventGroups: [] }];
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: { newsPosts: posts } }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchNewsPosts("2026-11-01T00:00:00.000Z")).resolves.toEqual(posts);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).variables).toEqual({ since: "2026-11-01T00:00:00.000Z" });
  });
});
