/** Non-quarterly positions and their own-fund 13F baselines. */
import { parseValueString } from "./format.ts";
import type {
  EnrichedNQFiling,
  FundQuarterSnapshot,
  NonQuarterlyFiling,
  QuarterlyHolding,
  RawNonQuarterly,
  Stock,
} from "./types.ts";

export function parseFilings(raw: RawNonQuarterly[], stocks: Stock[]): NonQuarterlyFiling[] {
  const companyByCusip = new Map(stocks.map((s) => [s.cusip, s.company] as const));
  return raw.map((r) => ({
    fund: r.Fund,
    cusip: r.CUSIP,
    ticker: r.Ticker,
    company: companyByCusip.get(r.CUSIP) ?? r.Company,
    shares: parseInt(r.Shares, 10) || 0,
    value: r.Value,
    avgPrice: r.Avg_Price,
    date: r.Date,
    filingDate: r.Filing_Date,
  }));
}

/**
 * A filing's position identity, mirroring the Python nq_position_key: its ticker
 * when resolved, else its CUSIP, else a key unique to the row (`index`), so
 * unresolved rows never collapse into one another on an empty ticker.
 */
export function nqPositionKey(f: NonQuarterlyFiling, index: number): string {
  const ticker = f.ticker.trim();
  if (ticker) return `TICKER:${ticker}`;
  const cusip = f.cusip.trim();
  if (cusip) return `CUSIP:${cusip}`;
  return `ROW:${index}`;
}

/** Keeps the latest filing (by Date, then Filing Date) of each fund's position. */
export function latestNQPerPosition(filings: readonly NonQuarterlyFiling[]): NonQuarterlyFiling[] {
  const latest = new Map<string, NonQuarterlyFiling>();
  filings.forEach((f, i) => {
    const key = `${f.fund}||${nqPositionKey(f, i)}`;
    const existing = latest.get(key);
    if (
      !existing ||
      f.date > existing.date ||
      (f.date === existing.date && f.filingDate > existing.filingDate)
    ) {
      latest.set(key, f);
    }
  });
  return [...latest.values()];
}

/**
 * Computes the delta of one non-quarterly filing against the fund's latest 13F
 * snapshot. NEW positions get an estimated portfolio weight over the merged
 * total (mirrors the backend, which recomputes weights after the merge).
 */
export function enrichNQFiling(
  f: NonQuarterlyFiling,
  fundData: FundQuarterSnapshot | undefined,
): EnrichedNQFiling {
  if (!fundData) {
    return {
      ...f,
      quarterShares: 0,
      deltaShares: f.shares,
      deltaType: f.shares === 0 ? "CLOSED" : "NEW",
      deltaPct: null,
      quarterPortfolioPct: null,
      estimatedPortfolioPct: null,
    };
  }

  const qHolding = fundData.tickerMap.get(f.ticker);
  const qShares = qHolding ? qHolding.shares : 0;
  const qPct = qHolding ? qHolding.portfolioPct : null;
  const delta = f.shares - qShares;

  let deltaType: EnrichedNQFiling["deltaType"];
  if (f.shares === 0) {
    deltaType = "CLOSED";
  } else if (qShares === 0) {
    deltaType = "NEW";
  } else if (delta > 0) {
    deltaType = "INCREASE";
  } else if (delta < 0) {
    deltaType = "DECREASE";
  } else {
    deltaType = "NO CHANGE";
  }

  let estimatedPortfolioPct: number | null = null;
  if (deltaType === "NEW" && fundData.totalValue > 0) {
    const valueNum = parseValueString(f.value);
    estimatedPortfolioPct = (valueNum / (fundData.totalValue + valueNum)) * 100;
  }

  return {
    ...f,
    quarterShares: qShares,
    deltaShares: delta,
    deltaType,
    deltaPct: qShares > 0 ? (delta / qShares) * 100 : null,
    quarterPortfolioPct: qPct,
    estimatedPortfolioPct,
  };
}

export function fundSnapshot(holdings: QuarterlyHolding[]): FundQuarterSnapshot {
  const snapshot: FundQuarterSnapshot = { tickerMap: new Map(), totalValue: 0 };
  for (const h of holdings) {
    if (h.cusip === "Total") {
      snapshot.totalValue = parseValueString(h.value);
    } else if (h.ticker) {
      const existing = snapshot.tickerMap.get(h.ticker);
      if (existing) {
        existing.shares += h.shares;
        existing.portfolioPct += h.portfolioPct;
      } else {
        snapshot.tickerMap.set(h.ticker, {
          shares: h.shares,
          portfolioPct: h.portfolioPct,
        });
      }
    }
  }
  return snapshot;
}

export function enrichFilings(
  filings: NonQuarterlyFiling[],
  fundQuarterlyMap: ReadonlyMap<string, FundQuarterSnapshot>,
  fundAsOf: ReadonlyMap<string, string>,
): EnrichedNQFiling[] {
  const enriched: EnrichedNQFiling[] = [];
  for (const f of filings) {
    // Dated on or before the fund's latest 13F: older than it, so it must not
    // replace the 13F's share count (a 13G can be filed months after its event).
    const asOf = fundAsOf.get(f.fund);
    if (asOf && f.date <= asOf) continue;
    const entry = enrichNQFiling(f, fundQuarterlyMap.get(f.fund));
    if (entry.deltaType !== "NO CHANGE") {
      enriched.push(entry);
    }
  }
  return enriched;
}
