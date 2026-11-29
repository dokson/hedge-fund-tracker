import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { configure, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

// The panel lazy-loads its chart module (recharts). On the first run after a change Vite
// transforms it from a cold cache inside a full parallel run, which has taken over 4s, so
// every query in this file waits up to 10s and each test gets 20s.
configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 20_000 });

import { parseFundPerformance, type FundPerformance } from "@/lib/dataService";

const getFundPerformance = vi.hoisted(() =>
  vi.fn<(fund: string) => Promise<FundPerformance | null>>(),
);

vi.mock("@/lib/dataService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/dataService")>()),
  getFundPerformance,
}));

import FundPerformancePanel from "./FundPerformancePanel";

class NoopResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal("ResizeObserver", NoopResizeObserver);

function renderPanel(fund = "Alpha") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <FundPerformancePanel fund={fund} />
    </QueryClientProvider>,
  );
}

const PERF = parseFundPerformance(
  [
    {
      fund: "Alpha",
      quarter: "2026Q1",
      fund_return: "0.1",
      benchmark_return: "0.05",
      fund_cum_return: "0.1",
      benchmark_cum_return: "0.05",
      unpriced_weight: "0",
    },
    {
      fund: "Alpha",
      quarter: "2026Q2",
      fund_return: "-0.02",
      benchmark_return: "0.01",
      fund_cum_return: "0.078",
      benchmark_cum_return: "0.061",
      unpriced_weight: "0.08",
    },
  ],
  "Alpha",
);

/**
 * The panel's KPI figures by label. The lazily loaded chart prints the same figures as end
 * labels once it mounts, so a text query over the whole panel finds two of each.
 */
function kpis(): Map<string, string> {
  const grid = document.querySelector("dl");
  return new Map(
    Array.from(grid?.querySelectorAll("dt") ?? [], (term) => [
      term.textContent ?? "",
      term.nextElementSibling?.textContent ?? "",
    ]),
  );
}

describe("FundPerformancePanel", () => {
  it("summarises the fund's cumulative return against the S&P 500", async () => {
    getFundPerformance.mockResolvedValue(PERF);
    renderPanel();

    expect(await screen.findByRole("heading", { name: "Estimated return" })).toBeTruthy();
    const figures = kpis();
    expect(figures.get("Fund")).toBe("+7.8%");
    expect(figures.get("S&P 500")).toBe("+6.1%");
    expect(figures.get("Excess vs S&P 500")).toBe("+1.7 pp");
    expect(figures.get("Quarters beating")).toBe("1 of 2");
  });

  it("flags a quarter where over 5% of the book could not be priced", async () => {
    getFundPerformance.mockResolvedValue(PERF);
    renderPanel();
    expect(
      await screen.findByText(/2026 Q2: over 5% of the book could not be priced/i),
    ).toBeTruthy();
  });

  it("shows every quarter against the index and marks the ones it lost", async () => {
    getFundPerformance.mockResolvedValue(PERF);
    renderPanel();

    const table = await screen.findByRole("table", { name: /quarter by quarter/i });
    // Structural queries: role resolution on this table is slow enough under a loaded
    // jsdom to time the test out, and the assertions are about cell content.
    const headers = Array.from(
      table.querySelectorAll('[role="columnheader"]'),
      (h) => h.textContent,
    );
    expect(headers).toEqual(["Series", "2026 Q1", "2026 Q2 *"]);
    const rows = table.querySelectorAll('[role="row"]');
    expect(rows[1].textContent).toContain("+10.0%");
    expect(rows[2].textContent).toContain("+5.0%");
    const diff = rows[3].querySelectorAll('[role="cell"]');
    expect(diff[0].textContent).toBe("+5.0 pp");
    expect(diff[1].textContent).toBe("-3.0 pp");
    expect(diff[1].getAttribute("aria-label")).toBe("2026 Q2: trailed the S&P 500 by 3.0 pp");
  });

  it("renders nothing for a fund without a measured quarter", async () => {
    getFundPerformance.mockResolvedValue(null);
    const { container } = renderPanel("Gamma");
    await vi.waitFor(() => expect(getFundPerformance).toHaveBeenCalledWith("Gamma"));
    expect(container.textContent).toBe("");
  });
});
