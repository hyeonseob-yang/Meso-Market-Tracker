export const SNAPSHOTS_PAGE_SIZE = 10;

const MAX_PAGES_WITHOUT_GAPS = 7;

// A page number, or "gap" for hidden page numbers shown as "…".
export type PageItem = number | "gap";

export function pageCount(total: number): number {
  return Math.max(1, Math.ceil(total / SNAPSHOTS_PAGE_SIZE));
}

// The nearest valid page: anything that isn't a whole number of at least 1 is page 1.
export function clampPage(raw: string | number | null | undefined, count: number): number {
  const page = typeof raw === "number" ? raw : Number(raw ?? 1);
  if (!Number.isInteger(page) || page < 1) return 1;
  return Math.min(page, count);
}

export function snapshotsHref(page: number): string {
  return page === 1 ? "/snapshots" : `/snapshots?page=${page}`;
}

// The first and last page, the current page and its neighbours, with gaps between.
export function pageItems(current: number, count: number): PageItem[] {
  if (count <= MAX_PAGES_WITHOUT_GAPS) return Array.from({ length: count }, (_, i) => i + 1);

  const shown = [...new Set([1, current - 1, current, current + 1, count])]
    .filter((p) => p >= 1 && p <= count)
    .sort((a, b) => a - b);
  const items: PageItem[] = [];
  shown.forEach((p, i) => {
    const step = i === 0 ? 1 : p - shown[i - 1];
    // A single hidden page is shown as its number, since "…" would take the same space.
    if (step === 2) items.push(p - 1);
    else if (step > 2) items.push("gap");
    items.push(p);
  });
  return items;
}
