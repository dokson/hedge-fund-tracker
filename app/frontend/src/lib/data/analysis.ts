/**
 * Client-side analysis pipeline: quarter-level consensus (mirroring the Python
 * quarter_analysis), per-stock fund holdings, and per-fund portfolios.
 */

import { IS_GH_PAGES_MODE } from "../config";
import { withSmartScores } from "../smartScore";
import { getDelistedStocks, withoutDelistedScores } from "./delisted";
import { cachedFetch, DataFormatError } from "./fetch";
import { formatPct, parseValueString } from "./format";
import { quarterFrame, stockHolding } from "./analysisCore";
import { fileNameToFundName, holderBucket, unpackFrame, type BookShard } from "./pagesData";
import { fetchArtifact } from "./pagesFetch";
import { getEnrichedNQFilings } from "./nonQuarterly";
import { getAvailableQuarters, getFundQuarterlyHoldings, getQuarterFundList } from "./quarterData";
import { getStocks } from "./stocks";

import type {
  EnrichedNQFiling,
  FundTickerHolding,
  QuarterlyHolding,
  StockQuarterAnalysis,
} from "./types";

/** The rows as every page shows them: scored against each other, delisted stocks unscored. */
async function scored(rows: StockQuarterAnalysis[]): Promise<StockQuarterAnalysis[]> {
  return withoutDelistedScores(withSmartScores(rows), await getDelistedStocks());
}

/**
 * Fetch the pre-aggregated quarter analysis from the backend (single request).
 *
 * Returns null in GH Pages mode (no backend) or when the backend can't serve
 * the frame; callers then fall back to the client-side `runQuarterAnalysis`,
 * which fetches each fund CSV individually.
 */
export async function fetchQuarterAnalysis(
  quarter: string,
): Promise<readonly StockQuarterAnalysis[] | null> {
  if (IS_GH_PAGES_MODE) return null;
  const url = `${window.location.origin}/api/database/quarters/${encodeURIComponent(quarter)}/analysis`;
  const response = await fetch(url);
  if (!response.ok) return null;
  interface RawAnalysisRow {
    Ticker?: string | null;
    Company?: string | null;
    Total_Value?: number | null;
    Total_Delta_Value?: number | null;
    Max_Portfolio_Pct?: number | null;
    Avg_Portfolio_Pct?: number | null;
    Buyer_Count?: number | null;
    Seller_Count?: number | null;
    Holder_Count?: number | null;
    New_Holder_Count?: number | null;
    Close_Count?: number | null;
    High_Conviction_Count?: number | null;
    Net_Buyers?: number | null;
    Buyer_Seller_Ratio?: number | null;
    Ownership_Delta_Avg?: number | null;
    Avg_Fund_Concentration?: number | null;
    Delta?: number | null;
    Stock_Holder_Count?: number | null;
    Stock_Buyer_Count?: number | null;
    Stock_Seller_Count?: number | null;
    Stock_Weight?: number | null;
  }
  const body: unknown = await response.json();
  if (!Array.isArray(body))
    throw new DataFormatError("Malformed quarter analysis: expected an array");
  const isRow = (v: unknown): v is RawAnalysisRow => {
    if (typeof v !== "object" || v === null || Array.isArray(v)) return false;
    return Object.entries(v).every(([key, value]) =>
      key === "Ticker" || key === "Company"
        ? value == null || typeof value === "string"
        : value == null || typeof value === "number",
    );
  };
  if (!body.every(isRow))
    throw new DataFormatError("Malformed quarter analysis: unexpected row shape");
  const raw = body;
  // JSON has no ±Infinity: the backend serializer nulls it out. An all-new
  // stock's delta IS Infinity (same rule as aggregateStockLevel) — rebuild it
  // instead of flattening to 0%, which would mislabel NEW positions.
  const rebuildDelta = (r: RawAnalysisRow): number => {
    if (r.Delta != null) return r.Delta;
    const allNew =
      (r.New_Holder_Count ?? 0) === (r.Holder_Count ?? 0) && (r.Close_Count ?? 0) === 0;
    return allNew ? Infinity : 0;
  };
  return scored(
    raw.map((r) => ({
      ticker: r.Ticker ?? "",
      company: r.Company ?? "",
      totalValue: r.Total_Value ?? 0,
      totalDeltaValue: r.Total_Delta_Value ?? 0,
      maxPortfolioPct: r.Max_Portfolio_Pct ?? 0,
      avgPortfolioPct: r.Avg_Portfolio_Pct ?? 0,
      buyerCount: r.Buyer_Count ?? 0,
      sellerCount: r.Seller_Count ?? 0,
      holderCount: r.Holder_Count ?? 0,
      newHolderCount: r.New_Holder_Count ?? 0,
      closeCount: r.Close_Count ?? 0,
      highConvictionCount: r.High_Conviction_Count ?? 0,
      netBuyers: r.Net_Buyers ?? 0,
      buyerSellerRatio: r.Buyer_Seller_Ratio ?? 0,
      ownershipDeltaAvg: r.Ownership_Delta_Avg ?? 0,
      fundConcentrationAvg: r.Avg_Fund_Concentration ?? 0,
      delta: rebuildDelta(r),
      scoreInputs:
        r.Stock_Weight == null
          ? null
          : {
              holders: r.Stock_Holder_Count ?? 0,
              buyers: r.Stock_Buyer_Count ?? 0,
              sellers: r.Stock_Seller_Count ?? 0,
              weight: r.Stock_Weight,
            },
    })),
  );
}

/**
 * Loads the Pages frame or the fund CSVs for a quarter, aggregates by Fund+Ticker,
 * then aggregates to stock-level with buyer/seller counts etc.
 * Progress callback reports loading status.
 */
export async function runQuarterAnalysis(
  quarter: string,
  onProgress?: (msg: string, pct: number) => void,
  fundFilter?: Set<string>,
): Promise<StockQuarterAnalysis[]> {
  const cacheKey =
    fundFilter && fundFilter.size > 0
      ? `quarter_analysis_${quarter}_funds_${[...fundFilter].sort().join(",")}`
      : `quarter_analysis_${quarter}`;
  return cachedFetch(cacheKey, async () => {
    if (IS_GH_PAGES_MODE && !fundFilter?.size) {
      return scored(unpackFrame(await fetchArtifact(`${quarter}/frame`)));
    }
    onProgress?.("Fetching fund list…", 5);
    const [allFundNames, stocks] = await Promise.all([getQuarterFundList(quarter), getStocks()]);
    const fundNames =
      fundFilter && fundFilter.size > 0
        ? allFundNames.filter((fn) => fundFilter.has(fileNameToFundName(fn)))
        : allFundNames;
    onProgress?.(`Loading ${fundNames.length} funds…`, 10);

    // Batched to avoid rate limits.
    const batchSize = 20;
    const books = new Map<string, QuarterlyHolding[]>();

    for (let i = 0; i < fundNames.length; i += batchSize) {
      const batch = fundNames.slice(i, i + batchSize);
      const results = await Promise.all(
        batch.map(async (fileName) => {
          const fund = fileNameToFundName(fileName);
          try {
            return [fund, await getFundQuarterlyHoldings(quarter, fund)] as const;
          } catch (error) {
            if (IS_GH_PAGES_MODE) throw error;
            return null;
          }
        }),
      );
      for (const book of results) if (book) books.set(...book);
      const pct = Math.round(10 + (i / fundNames.length) * 70);
      onProgress?.(
        `Loaded ${Math.min(i + batchSize, fundNames.length)}/${fundNames.length} funds`,
        pct,
      );
    }

    onProgress?.("Aggregating data…", 85);

    const results = await scored(quarterFrame(books, stocks));

    onProgress?.("Done", 100);
    return results;
  });
}

/**
 * Overlays recent non-quarterly filings (13D/G, Form 4) onto the 13F holdings
 * of one ticker — the client-side mirror of the backend's latest-quarter merge.
 * Fresher share counts replace stale 13F rows, zero-share filings close them,
 * and funds appearing only via a non-quarterly filing gain a NEW row.
 */
export function mergeNonQuarterlyHoldings(
  holdings: FundTickerHolding[],
  nqFilings: EnrichedNQFiling[],
): FundTickerHolding[] {
  const merged = new Map(holdings.map((h) => [h.fund, { ...h }]));

  for (const filing of nqFilings) {
    const existing = merged.get(filing.fund);

    if (existing && existing.shares > 0) {
      // The fund filed a 13F this quarter: recompute the delta against it.
      if (filing.shares === 0) {
        merged.set(filing.fund, {
          ...existing,
          shares: 0,
          deltaShares: -existing.shares,
          value: 0,
          deltaValue: -existing.value,
          delta: "CLOSE",
          isBuyer: false,
          isSeller: true,
          isHolder: false,
          isNew: false,
          isClosed: true,
        });
        continue;
      }
      const value = parseValueString(filing.value);
      const deltaShares = filing.shares - existing.shares;
      const deltaPct = (deltaShares / existing.shares) * 100;
      merged.set(filing.fund, {
        ...existing,
        shares: filing.shares,
        deltaShares,
        value,
        // Filing-price basis: subtracting the quarter-end 13F value would
        // count pure price drift as traded value and flip the buy/sell sign.
        deltaValue: (value * deltaShares) / filing.shares,
        sharesDeltaPct: deltaPct,
        delta: formatPct(deltaPct, true),
        isBuyer: deltaShares > 0,
        isSeller: deltaShares < 0,
        isHolder: true,
        isNew: false,
        isClosed: false,
      });
      continue;
    }

    // No 13F row this quarter: the enrichment already computed the delta
    // against the fund's OWN latest filed quarter — trust it (a fund that has
    // not filed yet is not opening a NEW position when it tops up an old one).
    const held = filing.quarterShares !== null && filing.quarterShares > 0;
    if (filing.shares === 0 && !held) continue;

    const value = parseValueString(filing.value);
    const isNew = !held;
    const isClosed = filing.shares === 0;
    const deltaShares = filing.deltaShares ?? filing.shares;
    const deltaValue = isNew || filing.shares === 0 ? value : (value * deltaShares) / filing.shares;
    merged.set(filing.fund, {
      fund: filing.fund,
      ticker: filing.ticker,
      company: filing.company,
      shares: filing.shares,
      deltaShares,
      value,
      deltaValue,
      portfolioPct: filing.quarterPortfolioPct ?? filing.estimatedPortfolioPct ?? 0,
      portfolioPctRank: 0,
      sharesDeltaPct: filing.deltaPct ?? (isNew ? 100 : 0),
      fundConcentrationRatio: 0,
      delta: isClosed
        ? "CLOSE"
        : isNew
          ? "NEW"
          : filing.deltaPct !== null
            ? formatPct(filing.deltaPct, true)
            : "NO CHANGE",
      isBuyer: !isClosed && deltaShares > 0,
      isSeller: isClosed || deltaShares < 0,
      isHolder: !isClosed,
      isNew,
      isClosed,
      isHighConviction: false,
      stock: null,
    });
  }

  return [...merged.values()];
}

function loadStockShard(quarter: string, ticker: string): Promise<BookShard> {
  const name = `${quarter}/holders-${holderBucket(ticker)}`;
  return cachedFetch(name, async () => {
    const books = await fetchArtifact<BookShard>(name);
    if (
      !Array.isArray(books) ||
      !books.every(([fund, rows]) => typeof fund === "string" && Array.isArray(rows))
    ) {
      throw new DataFormatError(`Malformed holder data for ${quarter}`);
    }
    return books;
  });
}

export async function runStockAnalysis(
  ticker: string,
  quarter: string,
  onProgress?: (msg: string, pct: number) => void,
): Promise<FundTickerHolding[]> {
  const key = `stock_analysis_${quarter}_${ticker}`;
  return cachedFetch(key, async () => {
    onProgress?.("Fetching fund list…", 5);
    const [stocks, quarters, books] = await Promise.all([
      getStocks(),
      getAvailableQuarters(),
      IS_GH_PAGES_MODE ? loadStockShard(quarter, ticker) : null,
    ]);
    const tickerNameMap = new Map(stocks.map((s) => [s.ticker, s.company]));
    const results: FundTickerHolding[] = [];
    const collect = (fund: string, holdings: QuarterlyHolding[]) => {
      const rows = holdings.filter((h) => h.ticker === ticker && h.cusip !== "Total");
      if (rows.length) results.push(stockHolding(fund, ticker, rows, tickerNameMap));
    };

    if (books) {
      for (const [fund, holdings] of books) collect(fund, holdings);
    } else {
      const fundNames = await getQuarterFundList(quarter);
      onProgress?.(`Scanning ${fundNames.length} funds for ${ticker}…`, 10);
      const batchSize = 20;
      for (let i = 0; i < fundNames.length; i += batchSize) {
        const batch = fundNames.slice(i, i + batchSize).map(fileNameToFundName);
        const batchResults = await Promise.allSettled(
          batch.map((fund) => getFundQuarterlyHoldings(quarter, fund)),
        );
        batchResults.forEach((result, index) => {
          if (result.status === "fulfilled") collect(batch[index], result.value);
        });
        onProgress?.(
          `Scanned ${Math.min(i + batchSize, fundNames.length)}/${fundNames.length} funds`,
          Math.round(10 + (i / fundNames.length) * 85),
        );
      }
    }

    // The latest quarter's view overlays fresher 13D/G + Form 4 activity, so a
    // stock bought after the last 13F round still shows its holders (mirrors
    // the backend's latest-quarter merge).
    if (quarter === quarters.at(-1)) {
      onProgress?.("Merging non-quarterly filings…", 96);
      const nqFilings = (await getEnrichedNQFilings()).filter((f) => f.ticker === ticker);
      const merged = mergeNonQuarterlyHoldings(results, nqFilings);
      onProgress?.("Done", 100);
      return merged.sort((a, b) => b.shares - a.shares);
    }

    onProgress?.("Done", 100);
    return results.sort((a, b) => b.shares - a.shares);
  });
}

/**
 * Returns all holdings for a specific fund in a quarter, aggregated by ticker.
 */
export async function runFundAnalysis(
  fundName: string,
  quarter: string,
  onProgress?: (msg: string, pct: number) => void,
): Promise<FundTickerHolding[]> {
  const key = `fund_analysis_${quarter}_${fundName}`;
  return cachedFetch(key, async () => {
    onProgress?.("Loading fund holdings…", 10);
    const [holdings, stocks] = await Promise.all([
      getFundQuarterlyHoldings(quarter, fundName),
      getStocks(),
    ]);
    const tickerNameMap = new Map(stocks.map((s) => [s.ticker, s.company]));

    onProgress?.("Aggregating by ticker…", 50);

    const tickerMap = new Map<string, FundTickerHolding>();
    for (const h of holdings) {
      if (h.cusip === "Total") continue;
      const existing = tickerMap.get(h.ticker);
      const valueNum = parseValueString(h.value);
      const deltaValueNum = parseValueString(h.deltaValue);

      if (existing) {
        existing.shares += h.shares;
        existing.deltaShares += h.deltaShares;
        existing.value += valueNum;
        existing.deltaValue += deltaValueNum;
        existing.portfolioPct += h.portfolioPct;
      } else {
        tickerMap.set(h.ticker, {
          fund: fundName,
          ticker: h.ticker,
          company: tickerNameMap.get(h.ticker) || h.company,
          shares: h.shares,
          deltaShares: h.deltaShares,
          value: valueNum,
          deltaValue: deltaValueNum,
          portfolioPct: h.portfolioPct,
          portfolioPctRank: 0,
          sharesDeltaPct: 0,
          fundConcentrationRatio: 0,
          delta: h.delta,
          isBuyer: false,
          isSeller: false,
          isHolder: false,
          isNew: false,
          isClosed: false,
          isHighConviction: false,
          stock: null,
        });
      }
    }

    const allHoldings = [...tickerMap.values()];
    allHoldings.sort((a, b) => b.portfolioPct - a.portfolioPct);
    const top10Sum = allHoldings.slice(0, 10).reduce((s, h) => s + h.portfolioPct, 0);

    allHoldings.forEach((fth, idx) => {
      const rank = idx + 1;
      fth.portfolioPctRank = rank;
      fth.fundConcentrationRatio = top10Sum;
      fth.isBuyer = fth.deltaValue > 0;
      fth.isSeller = fth.deltaValue < 0;
      fth.isHolder = fth.shares > 0;
      fth.isNew = fth.shares > 0 && fth.shares === fth.deltaShares;
      fth.isClosed = fth.shares === 0;
      fth.isHighConviction = fth.isNew && (rank <= 10 || fth.portfolioPct > 3.0);
      const prevShares = fth.shares - fth.deltaShares;
      fth.sharesDeltaPct =
        prevShares > 0 && fth.shares > 0 ? (fth.deltaShares / prevShares) * 100 : 0;

      if (fth.shares === 0) fth.delta = "CLOSE";
      else if (fth.deltaShares === 0) fth.delta = "NO CHANGE";
      else if (fth.shares > 0 && fth.shares === fth.deltaShares) fth.delta = "NEW";
      else if (prevShares > 0) fth.delta = formatPct((fth.deltaShares / prevShares) * 100, true);
    });

    onProgress?.("Done", 100);
    return allHoldings;
  });
}
