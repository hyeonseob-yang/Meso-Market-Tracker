import { describe, expect, it } from "vitest";

import { clampPage, pageCount, pageItems, snapshotsHref } from "./snapshotPagination";

describe("pageCount", () => {
  it("rounds up to whole pages of 10", () => {
    expect(pageCount(78)).toBe(8);
    expect(pageCount(80)).toBe(8);
  });

  it("is at least 1, even with no snapshots", () => {
    expect(pageCount(0)).toBe(1);
  });
});

describe("clampPage", () => {
  it("keeps a valid page", () => {
    expect(clampPage("3", 8)).toBe(3);
    expect(clampPage(3, 8)).toBe(3);
  });

  it("goes to the last page when past the end", () => {
    expect(clampPage("99", 8)).toBe(8);
  });

  it.each([null, undefined, "", "0", "-2", "abc", "2.5"])("goes to page 1 for %j", (raw) => {
    expect(clampPage(raw, 8)).toBe(1);
  });
});

describe("snapshotsHref", () => {
  it("leaves out the parameter for page 1", () => {
    expect(snapshotsHref(1)).toBe("/snapshots");
    expect(snapshotsHref(4)).toBe("/snapshots?page=4");
  });
});

describe("pageItems", () => {
  it("shows every page when there are 7 or fewer", () => {
    expect(pageItems(3, 7)).toEqual([1, 2, 3, 4, 5, 6, 7]);
  });

  it("shows the first, last, current and neighbouring pages with gaps between", () => {
    expect(pageItems(5, 12)).toEqual([1, "gap", 4, 5, 6, "gap", 12]);
  });

  it("has a single gap near the start or end", () => {
    expect(pageItems(1, 12)).toEqual([1, 2, "gap", 12]);
    expect(pageItems(12, 12)).toEqual([1, "gap", 11, 12]);
  });

  it("shows a single hidden page as its number instead of a gap", () => {
    expect(pageItems(4, 12)).toEqual([1, 2, 3, 4, 5, "gap", 12]);
  });
});
