import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { DelistedStock, Stock } from "@/lib/data/types";
import { PriceChart } from "./PriceChart";

const build = vi.hoisted(() => ({ isStatic: true }));

vi.mock("@/lib/config", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/config")>()),
  get IS_GH_PAGES_MODE() {
    return build.isStatic;
  },
}));
vi.mock("@/components/TradingViewChart", () => ({
  TradingViewChart: ({ listing }: { listing: string }) => <p>TradingView {listing}</p>,
}));
vi.mock("@/components/FiledPriceChart", () => ({
  FiledPriceChart: ({ ticker, company }: { ticker: string; company: string }) => (
    <p>
      Filed {ticker} {company}
    </p>
  ),
}));
vi.mock("@/components/StockPriceChart", () => ({
  StockPriceChart: ({ ticker }: { ticker: string }) => <p>Backend {ticker}</p>,
}));

const STOCKS: Stock[] = [
  { cusip: "000000001", ticker: "AAA", company: "Alpha Co", listing: "NYSE:AAA" },
  { cusip: "000000002", ticker: "OLD", company: "Old Co", listing: "NASDAQ:OLD" },
  { cusip: "000000003", ticker: "OTC", company: "Unlisted Co" },
];
const NOTICE: DelistedStock = {
  date: "2026-01-02",
  exchange: "NYSE",
  security: "Common Stock",
  reason: "converted",
  effective: "2026-01-12",
  details: "",
  filing: "https://www.sec.gov/",
};

function Page({
  ticker,
  loadDelisted,
}: {
  ticker: string;
  loadDelisted: () => Promise<ReadonlyMap<string, DelistedStock>>;
}) {
  const catalog = useQuery({ queryKey: ["stocks"], queryFn: async () => STOCKS });
  const delistedStocks = useQuery({ queryKey: ["delistedStocks"], queryFn: loadDelisted });
  return (
    <PriceChart
      ticker={ticker}
      company={`${ticker} Inc`}
      catalog={catalog}
      delistedStocks={delistedStocks}
    />
  );
}

function renderChart(ticker: string, loadDelisted = async () => new Map([["OLD", NOTICE]])) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <Page ticker={ticker} loadDelisted={loadDelisted} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  build.isStatic = true;
});

describe("PriceChart", () => {
  it("asks TradingView for the exchange listing on the static build", async () => {
    renderChart("AAA");
    expect(await screen.findByText("TradingView NYSE:AAA")).toBeTruthy();
  });

  it("shows a delisted stock's filed prices even when its ticker is listed again", async () => {
    renderChart("OLD");
    expect(await screen.findByText("Filed OLD OLD Inc")).toBeTruthy();
    expect(screen.queryByText(/TradingView/)).toBeNull();
  });

  it("leaves no panel behind for a stock without a listing", async () => {
    const { container } = renderChart("OTC");
    expect(screen.getByText("Loading price history…")).toBeTruthy();
    await waitFor(() => expect(container.childElementCount).toBe(0));
  });

  it("shows the error, not a chart, when the delisting data fails", async () => {
    renderChart("AAA", async () => {
      throw new Error("Failed to fetch: 503");
    });
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("could not check delisting status");
    expect(screen.queryByText(/TradingView/)).toBeNull();
  });

  it("draws the backend's prices on the server build, whatever the delisting data says", async () => {
    build.isStatic = false;
    renderChart("OLD", async () => {
      throw new Error("Failed to fetch: 503");
    });
    expect(await screen.findByText("Backend OLD")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
