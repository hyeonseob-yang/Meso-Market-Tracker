import { describe, expect, it } from "vitest";

import {
  buildLanes,
  clipToAxis,
  collapseLane,
  maintenancePeriods,
  stackRows,
  type Bar,
  type GameEvent,
  type Lane,
  type NewsPost,
} from "./gameEventLanes";

const DAY = 24 * 60 * 60 * 1000;

function bar(key: string, left: number, right: number): Bar {
  return {
    key,
    kind: "sale",
    name: key,
    start: left,
    end: right,
    left,
    right,
    startApproximate: false,
    postTitle: "Post",
    url: "https://example.com",
    events: [],
  };
}

function event(
  id: number,
  kind: GameEvent["kind"],
  startAt: string,
  endAt: string,
  extra: Partial<GameEvent> = {},
): GameEvent {
  return { id, kind, name: `Event ${id}`, startAt, endAt, startApproximate: false, eventGroupId: null, ...extra };
}

describe("clipToAxis", () => {
  const period = { start: 10, end: 20 };

  it("keeps a period inside the axis whole", () => {
    expect(clipToAxis(period, 0, 30)).toEqual({ ...period, left: 10, right: 20 });
  });

  it("cuts a period crossing either end of the axis", () => {
    expect(clipToAxis(period, 15, 30)).toEqual({ ...period, left: 15, right: 20 });
    expect(clipToAxis(period, 0, 12)).toEqual({ ...period, left: 10, right: 12 });
    expect(clipToAxis(period, 12, 18)).toEqual({ ...period, left: 12, right: 18 });
  });

  it("drops a period entirely outside the axis", () => {
    expect(clipToAxis(period, 21, 30)).toBeNull();
    expect(clipToAxis(period, 0, 9)).toBeNull();
  });
});

describe("stackRows", () => {
  it("puts overlapping bars in separate rows", () => {
    const rows = stackRows([bar("a", 0, 10), bar("b", 5, 15), bar("c", 8, 12)]);
    expect(rows.map((row) => row.map((b) => b.key))).toEqual([["a"], ["b"], ["c"]]);
  });

  it("reuses the first row that is free again, keeping rows compact", () => {
    const rows = stackRows([bar("a", 0, 10), bar("b", 5, 15), bar("c", 11, 20), bar("d", 16, 25)]);
    expect(rows.map((row) => row.map((b) => b.key))).toEqual([
      ["a", "c"],
      ["b", "d"],
    ]);
  });

  it("orders bars by start regardless of input order", () => {
    const rows = stackRows([bar("late", 20, 30), bar("early", 0, 10)]);
    expect(rows.map((row) => row.map((b) => b.key))).toEqual([["early", "late"]]);
  });

  it("puts bars that only touch in separate rows", () => {
    expect(stackRows([bar("a", 0, 10), bar("b", 10, 20)])).toHaveLength(2);
  });
});

describe("buildLanes", () => {
  const min = Date.parse("2026-11-01T00:00:00Z");
  const max = min + 30 * DAY;
  const post: NewsPost = {
    id: 47132,
    title: "v.272 Patch Notes",
    url: "https://www.nexon.com/maplestory/news/update/47132/v-272",
    gameEvents: [
      event(1, "SALE", "2026-11-05T08:00:00Z", "2026-11-12T07:59:00Z"),
      event(2, "EVENT", "2026-11-11T00:00:00Z", "2027-02-09T23:59:00Z", { startApproximate: true, eventGroupId: 9 }),
      event(3, "EVENT", "2026-11-12T00:00:00Z", "2027-02-09T23:59:00Z", { eventGroupId: 9 }),
      event(4, "EVENT", "2026-11-11T00:00:00Z", "2026-12-15T23:59:00Z"),
      event(5, "MAINTENANCE", "2026-11-11T14:00:00Z", "2026-11-11T21:00:00Z"),
      event(6, "SALE", "2026-12-20T08:00:00Z", "2026-12-27T07:59:00Z"),
    ],
    eventGroups: [{ id: 9, name: "Burning Events", startAt: "2026-11-11T00:00:00Z", endAt: "2027-02-09T23:59:00Z" }],
  };
  const lanes = buildLanes([post], min, max);
  const keys = (kind: string) => lanes.find((lane) => lane.kind === kind)!.rows.flatMap((row) => row.map((b) => b.key));

  it("has the three lanes in order, even when empty", () => {
    expect(lanes.map((lane) => lane.label)).toEqual(["Sales", "Event Groups", "Events"]);
    expect(buildLanes([], min, max).map((lane) => lane.rows)).toEqual([[], [], []]);
  });

  it("puts Sales, Event Groups and ungrouped Events in their own lanes and leaves out Maintenances", () => {
    expect(keys("sale")).toEqual(["event-1"]);
    expect(keys("eventGroup")).toEqual(["group-9"]);
    expect(keys("event")).toEqual(["event-4"]);
  });

  it("clips bars to the axis and drops those outside it", () => {
    const [group] = lanes[1].rows[0];
    expect(group.end).toBe(Date.parse("2027-02-09T23:59:00Z"));
    expect(group.right).toBe(max);
    expect(keys("sale")).not.toContain("event-6");
  });

  it("with markers, places each one at its Game Event's start and leaves out those starting outside the axis", () => {
    const markerLanes = buildLanes([post], min, max, DAY);
    const [[sale]] = markerLanes[0].rows;
    expect(markerLanes[0].rows.flat().map((b) => b.key)).toEqual(["event-1"]);
    expect([sale.left, sale.right]).toEqual([sale.start, sale.start + DAY]);
    expect(buildLanes([post], Date.parse("2026-11-06T00:00:00Z"), max, DAY)[0].rows).toEqual([]);
  });

  it("stacks markers only when their starts are closer than a marker's width", () => {
    const sales = (starts: string[]): NewsPost => ({
      ...post,
      gameEvents: starts.map((start, i) => event(i, "SALE", start, "2026-11-30T00:00:00Z")),
      eventGroups: [],
    });
    const rowCount = (starts: string[]) => buildLanes([sales(starts)], min, max, DAY)[0].rows.length;
    expect(rowCount(["2026-11-05T00:00:00Z", "2026-11-05T12:00:00Z"])).toBe(2);
    expect(rowCount(["2026-11-05T00:00:00Z", "2026-11-07T00:00:00Z"])).toBe(1);
  });

  it("gives an Event Group its Events, and an approximate start when its earliest Event's is", () => {
    const [group] = lanes[1].rows[0];
    expect(group.events.map((e) => e.id)).toEqual([2, 3]);
    expect(group.startApproximate).toBe(true);
    expect(group.url).toBe(post.url);
  });
});

describe("collapseLane", () => {
  const lane: Lane = {
    kind: "sale",
    label: "Sales",
    rows: [[bar("a", 0, 1)], [bar("b", 0, 1)], [bar("c", 0, 1), bar("d", 2, 3)], [bar("e", 0, 1)]],
  };

  it("keeps the first rows and counts the bars in the rest", () => {
    const { rows, hiddenBars } = collapseLane(lane, 2);
    expect(rows.map((row) => row.map((b) => b.key))).toEqual([["a"], ["b"]]);
    expect(hiddenBars).toBe(3);
  });

  it("hides nothing when the lane fits", () => {
    expect(collapseLane(lane, 4)).toEqual({ rows: lane.rows, hiddenBars: 0 });
  });
});

describe("maintenancePeriods", () => {
  it("returns only Maintenances", () => {
    const post: NewsPost = {
      id: 1,
      title: "Maintenance",
      url: "u",
      gameEvents: [
        event(1, "MAINTENANCE", "2026-11-11T14:00:00Z", "2026-11-11T21:00:00Z"),
        event(2, "SALE", "2026-11-05T08:00:00Z", "2026-11-12T07:59:00Z"),
      ],
      eventGroups: [],
    };
    expect(maintenancePeriods([post])).toEqual([
      { start: Date.parse("2026-11-11T14:00:00Z"), end: Date.parse("2026-11-11T21:00:00Z") },
    ]);
  });
});
