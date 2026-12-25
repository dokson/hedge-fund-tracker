import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ResearchProvider } from "@/components/ResearchProvider";
import type { FundTickerHolding, Stock } from "@/lib/dataService";
import { ROUTES, stockPath } from "@/lib/routes";

const { useDelistedStocksMock } = vi.hoisted(() => ({
  useDelistedStocksMock: vi.fn<() => unknown>(),
}));

vi.mock("@/lib/dataService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/dataService")>()),
  getStocks: vi.fn<() => Promise<Stock[]>>(async () => []),
  getEnrichedNQFilings: vi.fn<() => Promise<never[]>>(async () => []),
  // The panel sits next to the price chart, which only shows when a fund holds the stock.
  runStockAnalysis: vi.fn<() => Promise<FundTickerHolding[]>>(async () => [
    {
      fund: "Fund",
      shares: 10,
      deltaShares: 10,
      value: 100,
      deltaValue: 100,
      delta: "NEW",
      portfolioPct: 1,
      isBuyer: true,
      isSeller: false,
      isHolder: true,
      isNew: true,
      isClosed: false,
      isHighConviction: false,
    } as FundTickerHolding,
  ]),
}));

vi.mock("@/hooks/useAvailableQuarters", () => ({
  useAvailableQuarters: () => ({ quarters: ["2026Q2"], latestQuarter: "2026Q2", isLoading: false }),
}));

vi.mock("@/hooks/useQuarterAnalysis", () => ({
  useQuarterAnalysis: () => ({ data: [], isLoading: false, isError: false, error: null }),
}));

vi.mock("@/hooks/useDelistedStocks", () => ({ useDelistedStocks: useDelistedStocksMock }));
vi.mock("@/components/StockPriceChart", () => ({ StockPriceChart: () => null }));
vi.mock("@/components/DelistingPanel", () => ({ DelistingPanel: () => null }));
vi.mock("@/components/CrowdAttentionPanel", () => ({
  CrowdAttentionPanel: () => <p>crowd panel</p>,
}));

import StockAnalysis from "./StockAnalysis";

function renderPage() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter initialEntries={[stockPath("AAA")]}>
          <ResearchProvider>
            <Routes>
              <Route path={`${ROUTES.stock}/:ticker`} element={<StockAnalysis />} />
            </Routes>
          </ResearchProvider>
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("StockAnalysis AssetFeed panel", () => {
  it("shows the panel for a listed stock", async () => {
    useDelistedStocksMock.mockReturnValue({ data: new Map(), isLoading: false, isError: false });
    renderPage();
    expect(await screen.findByText("crowd panel")).toBeTruthy();
  });

  it("leaves it out for a delisted ticker", async () => {
    useDelistedStocksMock.mockReturnValue({
      data: new Map([["AAA", { ticker: "AAA" }]]),
      isLoading: false,
      isError: false,
    });
    renderPage();
    expect(await screen.findByRole("button", { name: "Add AAA to starred" })).toBeTruthy();
    expect(screen.queryByText("crowd panel")).toBeNull();
  });
});
