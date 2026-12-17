// Game Events as bars in the strip under the price chart (see GLOSSARY.md: News).

export type GameEvent = {
  id: number;
  kind: "SALE" | "EVENT" | "MAINTENANCE";
  name: string;
  startAt: string;
  endAt: string;
  startApproximate: boolean;
  eventGroupId: number | null;
};

export type EventGroup = { id: number; name: string; startAt: string; endAt: string };

export type NewsPost = { id: number; title: string; url: string; gameEvents: GameEvent[]; eventGroups: EventGroup[] };

export type BarKind = "sale" | "eventGroup" | "event";

// Times in ms. start/end are the full period; left/right the part inside the axis.
export type Bar = {
  key: string;
  kind: BarKind;
  name: string;
  start: number;
  end: number;
  left: number;
  right: number;
  startApproximate: boolean;
  postTitle: string;
  url: string;
  events: GameEvent[]; // an Event Group's Events
};

export type Lane = { kind: BarKind; label: string; rows: Bar[][] };

export type Period = { start: number; end: number };

const LANES: { kind: BarKind; label: string }[] = [
  { kind: "sale", label: "Sales" },
  { kind: "eventGroup", label: "Event Groups" },
  { kind: "event", label: "Events" },
];

// The part of a bar inside [min, max], or null if none of it is.
export function clipToAxis<T extends Period>(
  bar: T,
  min: number,
  max: number,
): (T & { left: number; right: number }) | null {
  if (bar.end < min || bar.start > max) return null;
  return { ...bar, left: Math.max(bar.start, min), right: Math.min(bar.end, max) };
}

// Each bar goes in the first row whose bars all end before it starts.
export function stackRows(bars: Bar[]): Bar[][] {
  const rows: Bar[][] = [];
  for (const bar of [...bars].sort((a, b) => a.left - b.left || a.right - b.right)) {
    const row = rows.find((r) => r[r.length - 1].right < bar.left);
    if (row) row.push(bar);
    else rows.push([bar]);
  }
  return rows;
}

// With markerMs, each Game Event is a marker that wide at its start instead of a bar over its
// period, and those starting outside the axis are left out.
export function buildLanes(posts: NewsPost[], min: number, max: number, markerMs?: number): Lane[] {
  const bars: Bar[] = [];
  const add = (bar: Omit<Bar, "left" | "right">) => {
    if (markerMs !== undefined) {
      if (bar.start >= min && bar.start <= max) bars.push({ ...bar, left: bar.start, right: bar.start + markerMs });
      return;
    }
    const clipped = clipToAxis(bar, min, max);
    if (clipped) bars.push(clipped);
  };

  for (const post of posts) {
    const shared = { postTitle: post.title, url: post.url };
    for (const event of post.gameEvents) {
      if (event.kind === "MAINTENANCE" || event.eventGroupId !== null) continue;
      add({
        ...shared,
        key: `event-${event.id}`,
        kind: event.kind === "SALE" ? "sale" : "event",
        name: event.name,
        start: Date.parse(event.startAt),
        end: Date.parse(event.endAt),
        startApproximate: event.startApproximate,
        events: [],
      });
    }
    for (const group of post.eventGroups) {
      const events = post.gameEvents.filter((event) => event.eventGroupId === group.id);
      const start = Date.parse(group.startAt);
      add({
        ...shared,
        key: `group-${group.id}`,
        kind: "eventGroup",
        name: group.name,
        start,
        end: Date.parse(group.endAt),
        startApproximate: events.some((event) => event.startApproximate && Date.parse(event.startAt) === start),
        events,
      });
    }
  }

  return LANES.map((lane) => ({ ...lane, rows: stackRows(bars.filter((bar) => bar.kind === lane.kind)) }));
}

// The lane's first maxRows rows, and how many bars the rest hold.
export function collapseLane(lane: Lane, maxRows: number): { rows: Bar[][]; hiddenBars: number } {
  return {
    rows: lane.rows.slice(0, maxRows),
    hiddenBars: lane.rows.slice(maxRows).reduce((count, row) => count + row.length, 0),
  };
}

export function maintenancePeriods(posts: NewsPost[]): Period[] {
  return posts.flatMap((post) =>
    post.gameEvents
      .filter((event) => event.kind === "MAINTENANCE")
      .map((event) => ({ start: Date.parse(event.startAt), end: Date.parse(event.endAt) })),
  );
}
