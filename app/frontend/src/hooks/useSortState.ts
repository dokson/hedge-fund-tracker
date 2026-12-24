import { startTransition, useCallback, useEffect, useRef } from "react";

import { useResearchState } from "@/hooks/useResearchState";

export type SortDir = "asc" | "desc";

/**
 * Sortable-table state shared by every data table: clicking the active column
 * flips the direction, clicking another column sorts it descending.
 */
export function useSortState<K extends string>(
  defaultKey: K,
  defaultDir: SortDir = "desc",
  researchKey?: string,
) {
  const [sort, setSortState] = useResearchState<{ key: K; dir: SortDir }>(
    researchKey === undefined ? undefined : `sort:${researchKey}`,
    { key: defaultKey, dir: defaultDir },
  );

  // The last order asked for: during the transition below the rendered one is still the old one.
  const asked = useRef(sort);
  useEffect(() => {
    asked.current = sort;
  }, [sort]);

  /** Sorts by a column and returns the direction it will have, for the announcement. */
  const toggleSort = useCallback(
    (key: K): SortDir => {
      const { key: current, dir } = asked.current;
      const next: SortDir = current === key && dir === "desc" ? "asc" : "desc";
      asked.current = { key, dir: next };
      // A transition: redrawing a table of hundreds of rows yields to the next click or key.
      startTransition(() => setSortState({ key, dir: next }));
      return next;
    },
    [setSortState],
  );

  const setSort = useCallback((key: K, dir: SortDir) => setSortState({ key, dir }), [setSortState]);

  return { sortKey: sort.key, sortDir: sort.dir, toggleSort, setSort };
}
