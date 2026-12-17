"use client";

import { format } from "date-fns";
import { useEffect, useRef, useState } from "react";

import type { ChartLayout } from "./gameEventChartPlugin";
import { buildLanes, collapseLane, type Bar, type BarKind, type NewsPost } from "./gameEventLanes";

const BAR_COLORS: Record<BarKind, string> = {
  sale: "bg-green-600",
  eventGroup: "bg-purple-600",
  event: "bg-teal-600",
};
const KIND_LABELS: Record<BarKind, string> = { sale: "Sale", eventGroup: "Event Group", event: "Event" };
const MIN_BAR_PX = 3;
const MARKER_PX = 10;
const MARKER_GAP_PX = 2;
const COLLAPSED_ROWS_PER_LANE = 3;
const TOOLTIP_WIDTH_PX = 256;
const TOOLTIP_GAP_PX = 4;

// x/y: the bar's top-left corner, in px from the strip's top-left corner.
type ActiveBar = { bar: Bar; x: number; y: number };

export default function GameEventStrip({ posts, layout }: { posts: NewsPost[]; layout: ChartLayout }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const lastPointerType = useRef("mouse");
  const [active, setActive] = useState<ActiveBar | null>(null);
  const [showAll, setShowAll] = useState(false);
  // Off: a small marker at each Game Event's start. On: a named bar over its whole period.
  const [showPeriods, setShowPeriods] = useState(false);

  useEffect(() => {
    if (!active) return;
    const closeOutside = (e: PointerEvent) => {
      if (!containerRef.current?.contains(e.target as Node)) setActive(null);
    };
    const closeOnEscape = (e: KeyboardEvent) => {
      if (e.key === "Escape") setActive(null);
    };
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [active]);

  function show(bar: Bar, element: HTMLElement) {
    const container = containerRef.current?.getBoundingClientRect();
    if (!container) return;
    const rect = element.getBoundingClientRect();
    setActive({ bar, x: rect.left - container.left, y: rect.top - container.top });
  }

  const span = layout.max - layout.min;
  const markerMs = ((MARKER_PX + MARKER_GAP_PX) / layout.width) * span;
  const lanes = buildLanes(posts, layout.min, layout.max, showPeriods ? undefined : markerMs);
  const rowHeight = showPeriods ? "h-4" : "h-2.5";
  const canCollapse = lanes.some((lane) => lane.rows.length > COLLAPSED_ROWS_PER_LANE);

  return (
    <div
      ref={containerRef}
      // Lane names sit in a column as wide as the chart's y-axis, like its labels.
      className="relative mt-2 grid gap-y-1"
      style={{ gridTemplateColumns: `${layout.left}px ${layout.width}px` }}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setActive(null);
      }}
    >
      {lanes.map((lane) => {
        const { rows, hiddenBars } = showAll
          ? { rows: lane.rows, hiddenBars: 0 }
          : collapseLane(lane, COLLAPSED_ROWS_PER_LANE);
        return (
          <div key={lane.kind} className="contents">
            <div className="pr-2.5 text-right text-[11px] leading-3 text-gray-500">
              {lane.label}
              {hiddenBars > 0 && <div className="text-[10px] text-gray-400">+{hiddenBars} more</div>}
            </div>
            <div>
              {rows.length === 0 && <div className={rowHeight} />}
              {rows.map((row, i) => (
                <div key={i} className={`relative mb-0.5 ${rowHeight}`}>
                  {row.map((bar) => (
                    <a
                      key={bar.key}
                      href={bar.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label={showPeriods ? undefined : bar.name}
                      className={
                        showPeriods
                          ? `absolute top-0 h-4 overflow-hidden whitespace-nowrap px-1 text-[10px] leading-4 text-white hover:brightness-110 ${
                              BAR_COLORS[bar.kind]
                            } ${bar.start < layout.min ? "" : "rounded-l"} ${bar.end > layout.max ? "" : "rounded-r"}`
                          : `absolute top-0 rounded-sm hover:brightness-110 ${BAR_COLORS[bar.kind]}`
                      }
                      style={
                        showPeriods
                          ? {
                              left: `${((bar.left - layout.min) / span) * 100}%`,
                              width: `${((bar.right - bar.left) / span) * 100}%`,
                              minWidth: MIN_BAR_PX,
                            }
                          : {
                              left: `${((bar.left - layout.min) / span) * 100}%`,
                              width: MARKER_PX,
                              height: MARKER_PX,
                            }
                      }
                      onPointerDown={(e) => {
                        lastPointerType.current = e.pointerType;
                      }}
                      onPointerEnter={(e) => {
                        if (e.pointerType === "mouse") show(bar, e.currentTarget);
                      }}
                      onPointerLeave={(e) => {
                        if (e.pointerType === "mouse") setActive(null);
                      }}
                      onFocus={(e) => show(bar, e.currentTarget)}
                      onClick={(e) => {
                        // On touch, the first tap only shows the tooltip, which has the link.
                        if (lastPointerType.current !== "mouse" && active?.bar.key !== bar.key) {
                          e.preventDefault();
                          show(bar, e.currentTarget);
                        }
                      }}
                    >
                      {showPeriods && bar.name}
                    </a>
                  ))}
                </div>
              ))}
            </div>
          </div>
        );
      })}
      <div className="col-start-2 flex gap-4">
        {canCollapse && (
          <button
            type="button"
            onClick={() => setShowAll((v) => !v)}
            aria-expanded={showAll}
            className="text-xs font-medium text-blue-700 hover:underline"
          >
            {showAll ? "Show fewer" : "Show all"}
          </button>
        )}
        <button
          type="button"
          onClick={() => setShowPeriods((v) => !v)}
          aria-pressed={showPeriods}
          className="text-xs font-medium text-blue-700 hover:underline"
        >
          {showPeriods ? "Show start dates" : "Show periods"}
        </button>
      </div>
      {active && (
        <div
          role="tooltip"
          className="absolute z-20 rounded bg-gray-900 px-3 py-2 text-xs text-white shadow-lg"
          style={{
            left: Math.max(0, Math.min(active.x, layout.left + layout.width - TOOLTIP_WIDTH_PX)),
            top: active.y - TOOLTIP_GAP_PX,
            width: TOOLTIP_WIDTH_PX,
            transform: "translateY(-100%)",
          }}
        >
          <div className="font-semibold">{active.bar.name}</div>
          <div className="text-gray-300">{KIND_LABELS[active.bar.kind]}</div>
          <div className="text-gray-300">{formatPeriod(active.bar)}</div>
          {active.bar.events.length > 0 && (
            <ul className="mt-1 list-disc pl-4">
              {active.bar.events.map((event) => (
                <li key={event.id}>{event.name}</li>
              ))}
            </ul>
          )}
          <a
            href={active.bar.url}
            target="_blank"
            rel="noopener noreferrer"
            className="mt-1 block text-blue-300 underline"
          >
            {active.bar.postTitle} ↗
          </a>
        </div>
      )}
    </div>
  );
}

function formatPeriod(bar: Bar): string {
  const start = bar.startApproximate
    ? `${format(bar.start, "MMM d, yyyy")} (approx.)`
    : format(bar.start, "MMM d, yyyy h:mm a");
  return `${start} – ${format(bar.end, "MMM d, yyyy h:mm a")}`;
}
