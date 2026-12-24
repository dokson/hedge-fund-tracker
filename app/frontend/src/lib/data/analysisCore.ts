/** Stock consensus and holder calculations, independent of how the books were loaded. */
import { formatPct, parseValueString } from "./format.ts";
import type {
  FundTickerHolding,
  QuarterlyHolding,
  ScoreInputs,
  Stock,
  StockPart,
  StockQuarterAnalysis,
} from "./types.ts";

/** Debt has letters in the issue code (positions 7-8) of its CUSIP. Mirrors is_equity_cusip. */
export const isEquityCusip = (cusip: string) => /^.{6}\d\d.$/.test(cusip);

/** A held position too small to show ("<.01%") still weighs something. Mirrors Python. */
const heldPct = (pct: number, shares: number) => (pct === 0 && shares > 0 ? 0.009 : pct);

/**
 * Aggregates per-(fund, ticker) holdings to the stock level.
 *
 * Mirrors the Python chain `_calculate_fund_level_flags` →
 * `_aggregate_stock_data` → `_calculate_derived_metrics` exactly. The two
 * implementations are kept in lockstep by a shared golden fixture
 * (tests/fixtures/analysis_golden.json) asserted from both sides; changing
 * one without the other fails CI. Input holdings must already carry
 * portfolioPctRank, fundConcentrationRatio and sharesDeltaPct (assigned
 * per-fund upstream); the activity flags are derived here.
 */
export function aggregateStockLevel(holdings: FundTickerHolding[]): StockQuarterAnalysis[] {
  // A fund with no position left has left the universe: it is not a seller of what it held.
  const activeFunds = new Set(holdings.filter((h) => h.shares > 0).map((h) => h.fund));
  // A first filing discloses positions, it does not date their purchase.
  const withHistory = new Set(
    holdings.filter((h) => h.shares - h.deltaShares > 0).map((h) => h.fund),
  );
  const flagged = holdings
    .filter((h) => activeFunds.has(h.fund))
    .map((h) => {
      const isNew = h.shares > 0 && h.shares === h.deltaShares;
      return {
        ...h,
        isBuyer: h.deltaValue > 0,
        isSeller: h.deltaValue < 0,
        isHolder: h.shares > 0,
        isNew,
        isClosed: h.shares === 0,
        isHighConviction: isNew && (h.portfolioPctRank <= 10 || h.portfolioPct > 3.0),
      };
    });

  interface StockQuarterAccumulator extends StockQuarterAnalysis {
    _sumPct: number;
    _countPct: number;
    _sumConcentration: number;
    _sumDeltaPct: number;
    _countDeltaPct: number;
  }
  const rate = (acc: { scoreInputs: ScoreInputs | null }, fth: FundTickerHolding) => {
    if (!fth.stock) return;
    const s = (acc.scoreInputs ??= { holders: 0, buyers: 0, sellers: 0, weight: 0 });
    s.holders += fth.stock.shares > 0 ? 1 : 0;
    s.buyers += fth.stock.deltaValue > 0 && withHistory.has(fth.fund) ? 1 : 0;
    s.sellers += fth.stock.deltaValue < 0 ? 1 : 0;
    s.weight += fth.stock.pct;
  };
  const stockMap = new Map<string, StockQuarterAccumulator>();

  for (const fth of flagged) {
    const existing = stockMap.get(fth.ticker);
    if (existing) {
      existing.totalValue += fth.value;
      existing.totalDeltaValue += fth.deltaValue;
      existing.maxPortfolioPct = Math.max(existing.maxPortfolioPct, fth.portfolioPct);
      existing._sumPct += fth.portfolioPct;
      existing._countPct += 1;
      existing._sumConcentration += fth.fundConcentrationRatio;
      existing.buyerCount += fth.isBuyer ? 1 : 0;
      existing.sellerCount += fth.isSeller ? 1 : 0;
      existing.holderCount += fth.isHolder ? 1 : 0;
      existing.newHolderCount += fth.isNew ? 1 : 0;
      existing.closeCount += fth.isClosed ? 1 : 0;
      existing.highConvictionCount += fth.isHighConviction ? 1 : 0;
      if (fth.isBuyer && !fth.isNew && fth.sharesDeltaPct !== 0) {
        existing._sumDeltaPct += fth.sharesDeltaPct;
        existing._countDeltaPct += 1;
      }
      rate(existing, fth);
    } else {
      const isBuyerNotNew = fth.isBuyer && !fth.isNew && fth.sharesDeltaPct !== 0;
      const added: StockQuarterAccumulator = {
        ticker: fth.ticker,
        company: fth.company,
        totalValue: fth.value,
        totalDeltaValue: fth.deltaValue,
        maxPortfolioPct: fth.portfolioPct,
        avgPortfolioPct: 0,
        buyerCount: fth.isBuyer ? 1 : 0,
        sellerCount: fth.isSeller ? 1 : 0,
        holderCount: fth.isHolder ? 1 : 0,
        newHolderCount: fth.isNew ? 1 : 0,
        closeCount: fth.isClosed ? 1 : 0,
        highConvictionCount: fth.isHighConviction ? 1 : 0,
        netBuyers: 0,
        buyerSellerRatio: 0,
        ownershipDeltaAvg: 0,
        fundConcentrationAvg: 0,
        delta: 0,
        scoreInputs: null,
        _sumPct: fth.portfolioPct,
        _countPct: 1,
        _sumConcentration: fth.fundConcentrationRatio,
        _sumDeltaPct: isBuyerNotNew ? fth.sharesDeltaPct : 0,
        _countDeltaPct: isBuyerNotNew ? 1 : 0,
      };
      rate(added, fth);
      stockMap.set(fth.ticker, added);
    }
  }

  const results: StockQuarterAnalysis[] = [];
  for (const acc of stockMap.values()) {
    const { _sumPct, _countPct, _sumConcentration, _sumDeltaPct, _countDeltaPct, ...s } = acc;
    s.avgPortfolioPct = _countPct ? _sumPct / _countPct : 0;
    s.netBuyers = s.buyerCount - s.sellerCount;
    s.buyerSellerRatio = s.sellerCount > 0 ? s.buyerCount / s.sellerCount : Infinity;
    s.ownershipDeltaAvg = _countDeltaPct ? _sumDeltaPct / _countDeltaPct : 0;
    s.fundConcentrationAvg = _countPct ? _sumConcentration / _countPct : 0;

    const previousTotal = s.totalValue - s.totalDeltaValue;
    if (s.newHolderCount === s.holderCount && s.closeCount === 0) {
      s.delta = Infinity;
    } else if (previousTotal !== 0) {
      s.delta = (s.totalDeltaValue / previousTotal) * 100;
    } else {
      s.delta = 0;
    }

    results.push(s);
  }
  return results;
}

/** Preserve filing order through CUSIP aggregation and rank ties. */
export function quarterFrame(
  books: ReadonlyMap<string, QuarterlyHolding[]>,
  stocks: readonly Stock[],
): StockQuarterAnalysis[] {
  const tickerNameMap = new Map(stocks.map((s) => [s.ticker, s.company]));
  const etfs = new Set(stocks.filter((s) => s.industry === "ETF").map((s) => s.ticker));
  const fundTickerMap = new Map<string, FundTickerHolding>();

  for (const [fund, holdings] of books) {
    for (const h of holdings) {
      if (h.cusip === "Total") continue;
      const key = `${fund}||${h.ticker}`;
      const existing = fundTickerMap.get(key);
      const valueNum = parseValueString(h.value);
      const deltaValueNum = parseValueString(h.deltaValue);
      const part: StockPart | null =
        (!h.cusip || isEquityCusip(h.cusip)) && !etfs.has(h.ticker)
          ? { shares: h.shares, deltaValue: deltaValueNum, pct: h.portfolioPct }
          : null;

      if (existing) {
        if (part && existing.stock) {
          existing.stock.shares += part.shares;
          existing.stock.deltaValue += part.deltaValue;
          existing.stock.pct += part.pct;
        } else existing.stock ??= part;
        existing.shares += h.shares;
        existing.deltaShares += h.deltaShares;
        existing.value += valueNum;
        existing.deltaValue += deltaValueNum;
        existing.portfolioPct += h.portfolioPct;
      } else {
        fundTickerMap.set(key, {
          fund,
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
          stock: part,
        });
      }
    }
  }
  for (const fth of fundTickerMap.values()) {
    fth.portfolioPct = heldPct(fth.portfolioPct, fth.shares);
    if (fth.stock) fth.stock.pct = heldPct(fth.stock.pct, fth.stock.shares);
  }

  // Mirrors _calculate_fund_level_flags.
  const fundGroups = new Map<string, FundTickerHolding[]>();
  for (const fth of fundTickerMap.values()) {
    const arr = fundGroups.get(fth.fund) || [];
    arr.push(fth);
    fundGroups.set(fth.fund, arr);
  }

  for (const holdings of fundGroups.values()) {
    const sorted = holdings.toSorted((a, b) => b.portfolioPct - a.portfolioPct);
    // Equal weights share the best rank, as pandas ranks them.
    sorted.forEach((fth, idx) => {
      const previous = sorted[idx - 1];
      fth.portfolioPctRank =
        previous?.portfolioPct === fth.portfolioPct ? previous.portfolioPctRank : idx + 1;
    });
    const top10Sum = sorted
      .filter((h) => h.portfolioPctRank <= 10)
      .reduce((s, h) => s + h.portfolioPct, 0);

    sorted.forEach((fth) => {
      fth.fundConcentrationRatio = top10Sum;

      const prevShares = fth.shares - fth.deltaShares;
      fth.sharesDeltaPct =
        prevShares > 0 && fth.shares > 0 ? (fth.deltaShares / prevShares) * 100 : 0;
    });
  }
  return aggregateStockLevel([...fundTickerMap.values()]);
}

/** One stock-page row from a fund's matching CUSIPs, before newer filings are merged. */
export function stockHolding(
  fund: string,
  ticker: string,
  tickerHoldings: QuarterlyHolding[],
  tickerNameMap: ReadonlyMap<string, string>,
): FundTickerHolding {
  let shares = 0,
    deltaShares = 0,
    value = 0,
    deltaValue = 0,
    portfolioPct = 0;
  const company = tickerNameMap.get(ticker) || tickerHoldings[0].company;

  for (const h of tickerHoldings) {
    shares += h.shares;
    deltaShares += h.deltaShares;
    value += parseValueString(h.value);
    deltaValue += parseValueString(h.deltaValue);
    portfolioPct += h.portfolioPct;
  }

  const isNew = shares > 0 && shares === deltaShares;
  const isClosed = shares === 0;

  let delta: string;
  if (isClosed) delta = "CLOSE";
  else if (isNew) delta = "NEW";
  else if (deltaShares === 0) delta = "NO CHANGE";
  else {
    const prev = shares - deltaShares;
    delta = prev !== 0 ? formatPct((deltaShares / prev) * 100, true) : "NEW";
  }

  const prevShares = shares - deltaShares;
  const sharesDeltaPctVal = prevShares > 0 && shares > 0 ? (deltaShares / prevShares) * 100 : 0;

  return {
    fund,
    ticker,
    company,
    shares,
    deltaShares,
    value,
    deltaValue,
    portfolioPct,
    portfolioPctRank: 0,
    sharesDeltaPct: sharesDeltaPctVal,
    fundConcentrationRatio: 0,
    delta,
    isBuyer: deltaValue > 0,
    isSeller: deltaValue < 0,
    isHolder: shares > 0,
    isNew,
    isClosed,
    isHighConviction: false,
    stock: null,
  };
}
