"use client";

import { useState } from "react";

import { pageItems } from "./snapshotPagination";

const BUTTON = "min-w-8 rounded px-2 py-1 text-sm font-medium disabled:opacity-40";
const IDLE = "bg-white text-gray-700 hover:bg-gray-200";
const CURRENT = "bg-blue-700 text-white";

// `onChange` may get an out-of-range page from the jump box; the caller corrects it.
export default function PageControl({
  page,
  pageCount,
  onChange,
}: {
  page: number;
  pageCount: number;
  onChange: (page: number) => void;
}) {
  // Which "…" (by position) is showing the jump box.
  const [jumpIndex, setJumpIndex] = useState<number | null>(null);

  if (pageCount <= 1) return null;

  return (
    <nav aria-label="Pages" className="mt-4 flex flex-wrap items-center gap-1">
      <button
        type="button"
        aria-label="Previous page"
        disabled={page === 1}
        onClick={() => onChange(page - 1)}
        className={`${BUTTON} ${IDLE}`}
      >
        ‹
      </button>
      {pageItems(page, pageCount).map((item, i) =>
        item === "gap" ? (
          jumpIndex === i ? (
            <input
              key={`gap-${i}`}
              type="text"
              inputMode="numeric"
              autoFocus
              aria-label="Go to page"
              onKeyDown={(e) => {
                if (e.key === "Escape") setJumpIndex(null);
                if (e.key === "Enter" && e.currentTarget.value !== "") {
                  setJumpIndex(null);
                  onChange(Number(e.currentTarget.value));
                }
              }}
              onBlur={() => setJumpIndex(null)}
              className="w-10 rounded border border-gray-300 px-1 py-1 text-center text-sm"
            />
          ) : (
            <button
              key={`gap-${i}`}
              type="button"
              aria-label="Go to a page number"
              onClick={() => setJumpIndex(i)}
              className={`${BUTTON} ${IDLE}`}
            >
              …
            </button>
          )
        ) : (
          <button
            key={item}
            type="button"
            aria-current={item === page ? "page" : undefined}
            onClick={() => onChange(item)}
            className={`${BUTTON} ${item === page ? CURRENT : IDLE}`}
          >
            {item}
          </button>
        ),
      )}
      <button
        type="button"
        aria-label="Next page"
        disabled={page === pageCount}
        onClick={() => onChange(page + 1)}
        className={`${BUTTON} ${IDLE}`}
      >
        ›
      </button>
    </nav>
  );
}
