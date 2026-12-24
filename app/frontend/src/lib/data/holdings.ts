/** Pure filing transforms shared by the CSV loaders and the Pages build. */
import { formatPct, formatValueShort, parseValueString } from "./format.ts";
import { isRestatement, type RegisterRow } from "./registerRow.ts";
import type { NonQuarterlyFiling, QuarterlyHolding, RawQuarterlyHolding } from "./types.ts";

export function parseHolding(r: RawQuarterlyHolding): QuarterlyHolding {
  return {
    cusip: r.CUSIP,
    ticker: r.Ticker,
    company: r.Company,
    shares: parseInt(r.Shares, 10) || 0,
    deltaShares: r.Delta_Shares === "" ? 0 : parseInt(r.Delta_Shares, 10) || 0,
    value: r.Value,
    deltaValue: r.Delta_Value,
    delta: r.Delta,
    portfolioPct: parseFloat(r["Portfolio%"]) || 0,
  };
}

/** A weight at the precision the filings are saved with. Mirrors format_portfolio_weight. */
const savedWeight = (pct: number) => (pct < 0.01 ? 0 : Number(pct.toFixed(pct < 1 ? 2 : 1)));

/**
 * One filing's holdings with the register's restated figures, its Portfolio%
 * re-weighted when anything changed. The input is never mutated.
 */
export function applyRestatements(
  holdings: readonly QuarterlyHolding[],
  register: readonly RegisterRow[],
  quarter: string,
  fund: string,
): QuarterlyHolding[] {
  const fixes = new Map(
    register
      .filter((r) => r.Quarter === quarter && r.Fund === fund && isRestatement(r))
      .map((r) => [r.Filed_CUSIP, r] as const),
  );
  if (fixes.size === 0 || !holdings.some((h) => fixes.has(h.cusip))) return [...holdings];

  const restated = holdings.map((h) => {
    const fix = fixes.get(h.cusip);
    if (!fix) return { ...h };
    return {
      ...h,
      shares: Number(fix.Shares),
      deltaShares: Number(fix.Delta_Shares),
      value: fix.Value,
      deltaValue: fix.Delta_Value,
      delta: fix.Delta,
    };
  });
  const positions = restated.filter((h) => h.cusip !== "Total");
  // The register keeps full figures; the weights use the rounded ones the filings are saved with.
  const saved = (h: QuarterlyHolding) =>
    parseValueString(formatValueShort(parseValueString(h.value)));
  const total = positions.reduce((sum, h) => sum + saved(h), 0);
  if (total <= 0) return restated;
  return restated.map((h) =>
    h.cusip === "Total" ? h : { ...h, portfolioPct: savedWeight((saved(h) / total) * 100) },
  );
}

/**
 * Aggregates per-CUSIP holdings into one row per ticker.
 *
 * A fund can report the same ticker under several CUSIPs (e.g. common stock
 * plus a 13F-reportable convertible note, or multiple share classes). The
 * per-ticker views — stock page, multi-fund consensus, and the CLI fund
 * analysis — all collapse these into a single line; this helper gives the
 * fund-portfolio view the same behaviour. Shares, deltas, values and portfolio
 * percentages are summed, and the Δ label is recomputed from the aggregated
 * shares. Tickers backed by a single CUSIP are returned unchanged so their
 * original formatting is preserved exactly. The synthetic "Total" row is
 * dropped.
 */
export function aggregateHoldingsByTicker(holdings: QuarterlyHolding[]): QuarterlyHolding[] {
  const groups = new Map<
    string,
    { base: QuarterlyHolding; value: number; deltaValue: number; count: number }
  >();

  for (const h of holdings) {
    if (h.cusip === "Total") continue;
    const value = parseValueString(h.value);
    const deltaValue = parseValueString(h.deltaValue);
    const existing = groups.get(h.ticker);
    if (existing) {
      existing.base.shares += h.shares;
      existing.base.deltaShares += h.deltaShares;
      existing.base.portfolioPct += h.portfolioPct;
      existing.value += value;
      existing.deltaValue += deltaValue;
      existing.count += 1;
    } else {
      groups.set(h.ticker, { base: { ...h }, value, deltaValue, count: 1 });
    }
  }

  return [...groups.values()].map(({ base, value, deltaValue, count }) => {
    if (count === 1) return base;
    const prevShares = base.shares - base.deltaShares;
    let delta: string;
    if (base.shares === 0) delta = "CLOSE";
    else if (base.deltaShares === 0) delta = "NO CHANGE";
    else if (base.shares === base.deltaShares) delta = "NEW";
    else delta = formatPct(prevShares > 0 ? (base.deltaShares / prevShares) * 100 : 0, true);
    return {
      ...base,
      value: formatValueShort(value),
      deltaValue: formatValueShort(deltaValue),
      delta,
    };
  });
}

/** The fund's latest 13F book, read off its newest filed quarter. */
export interface PortfolioStats {
  /** Reported 13F value of the open positions. */
  aum: number;
  /** Open positions, a ticker's several CUSIPs counted once. */
  positions: number;
  /** Share of the book in its ten largest positions; null on an empty book. */
  top10Weight: number | null;
  /** The smaller of buys and sales in the quarter, over the book; null on an empty book. */
  turnover: number | null;
}

/** Size, concentration and trading of one 13F book (`getFundQuarterlyHoldings` rows). */
export function portfolioStats(holdings: QuarterlyHolding[]): PortfolioStats {
  const byTicker = aggregateHoldingsByTicker(holdings);
  const values = byTicker.map((h) => parseValueString(h.value)).filter((v) => v > 0);
  const aum = values.reduce((s, v) => s + v, 0);
  let bought = 0;
  let sold = 0;
  for (const h of byTicker) {
    const traded = parseValueString(h.deltaValue);
    if (traded > 0) bought += traded;
    else sold -= traded;
  }
  const top10 = values
    .toSorted((a, b) => b - a)
    .slice(0, 10)
    .reduce((s, v) => s + v, 0);
  return {
    aum,
    positions: values.length,
    top10Weight: aum > 0 ? top10 / aum : null,
    turnover: aum > 0 ? Math.min(bought, sold) / aum : null,
  };
}

export interface FundMeta {
  aum: number;
  holdings: number;
  latestQuarter: string;
}

/** The roster counts open filed positions, unlike the ranking's per-ticker book. */
export function fundMeta(holdings: QuarterlyHolding[], latestQuarter: string): FundMeta {
  const positions = holdings.filter(
    (h) => h.cusip !== "Total" && h.delta !== "CLOSE" && parseValueString(h.value) > 0,
  );
  return {
    aum: positions.reduce((sum, h) => sum + parseValueString(h.value), 0),
    holdings: positions.length,
    latestQuarter,
  };
}

export function latestFilingDates(filings: NonQuarterlyFiling[]): Map<string, string> {
  const dates = new Map<string, string>();
  for (const f of filings) {
    const current = dates.get(f.fund);
    if (!current || f.filingDate > current) dates.set(f.fund, f.filingDate);
  }
  return dates;
}
