import { Suspense } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { PriceChartLoading } from "@/components/PriceChartLoading";
import { TradingViewChart } from "@/components/TradingViewChart";
import { QueryState } from "@/components/ui/QueryState";
import { useFiledPrices } from "@/hooks/useFiledPrices";
import { IS_GH_PAGES_MODE } from "@/lib/config";
import type { DelistedStock, Stock } from "@/lib/data/types";
import { lazyForDeploy } from "@/lib/newDeploy";

// Static imports pull Recharts into the TradingView path, even when neither chart renders.
const FiledPriceChart = lazyForDeploy(async () => ({
  default: (await import("@/components/FiledPriceChart")).FiledPriceChart,
}));
const StockPriceChart = lazyForDeploy(async () => ({
  default: (await import("@/components/StockPriceChart")).StockPriceChart,
}));

/** Reserved from the first render, before the widget's own script arrives. */
const TRADINGVIEW_HEIGHT = "h-[480px] md:h-[600px]";
/** `StockPriceChart`'s price line and chart. */
const BACKEND_HEIGHT = "h-[calc(2.5rem+344px)]";

/**
 * A stock's price history from the source its build has: the backend, or on the static build
 * TradingView, replaced by the filed prices once the stock is delisted. Nothing renders there
 * for a stock without a listing. The page passes its own queries, so a chart that mounts late
 * does not restart a failed one. `loading` holds the chart's place without starting it, for a
 * page whose content above the chart is still to come.
 */
export function PriceChart({
  ticker,
  company,
  catalog,
  delistedStocks,
  loading = false,
}: {
  ticker: string;
  company: string;
  catalog: UseQueryResult<Stock[]>;
  delistedStocks: UseQueryResult<ReadonlyMap<string, DelistedStock>>;
  loading?: boolean;
}) {
  const delisted = delistedStocks.data?.has(ticker);
  const filedPrices = useFiledPrices(IS_GH_PAGES_MODE && delisted === true);
  if (!IS_GH_PAGES_MODE) {
    const placeholder = <PriceChartLoading className={BACKEND_HEIGHT} />;
    if (loading) return placeholder;
    return (
      <Suspense fallback={placeholder}>
        <StockPriceChart ticker={ticker} />
      </Suspense>
    );
  }
  const pending = delistedStocks.isPending || catalog.isPending;
  const listing = catalog.data?.find((s) => s.ticker === ticker)?.listing;
  const placeholder =
    !pending && delisted ? (
      // Known before the chart's own code: a stock without filed prices holds no place.
      filedPrices.data && !filedPrices.data[ticker] ? null : (
        <PriceChartLoading />
      )
    ) : pending || listing ? (
      <PriceChartLoading className={TRADINGVIEW_HEIGHT} />
    ) : null;
  return (
    <QueryState
      isError={delistedStocks.isError}
      error={delistedStocks.error}
      title="Price history unavailable: could not check delisting status"
    >
      {loading || pending ? (
        placeholder
      ) : delisted ? (
        <Suspense fallback={placeholder}>
          <FiledPriceChart ticker={ticker} company={company} />
        </Suspense>
      ) : listing ? (
        <TradingViewChart listing={listing} className={TRADINGVIEW_HEIGHT} />
      ) : null}
    </QueryState>
  );
}
