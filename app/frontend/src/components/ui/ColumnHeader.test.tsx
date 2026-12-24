import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ColumnHeader } from "./ColumnHeader";
import { useSortState } from "@/hooks/useSortState";
import { APP_STATUS_ID } from "@/lib/announce";

function SortedTable() {
  const { sortKey, sortDir, toggleSort } = useSortState<"value" | "name">("name");
  return (
    <>
      <div id={APP_STATUS_ID} role="status" />
      <table>
        <thead>
          <tr>
            <ColumnHeader
              label="Value"
              sort={{
                active: sortKey === "value",
                direction: sortDir,
                onToggle: () => toggleSort("value"),
              }}
            />
          </tr>
        </thead>
      </table>
    </>
  );
}

describe("ColumnHeader sort announcement", () => {
  afterEach(() => vi.useRealTimers());

  it("announces the order each click leads to: descending first, then ascending", () => {
    vi.useFakeTimers();
    render(<SortedTable />);
    for (const next of [/Value.*descending/, /Value.*ascending/]) {
      fireEvent.click(screen.getByRole("button", { name: "Value" }));
      vi.runAllTimers();
      expect(screen.getByRole("status").textContent).toMatch(next);
    }
  });
});
