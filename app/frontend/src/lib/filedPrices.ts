/**
 * Quarter-end prices implied by the 13F filings (reported value / shares) for the delisted
 * stocks. They need no market-data licence and outlive a delisting. Browser-free:
 * the static build runs it over every quarter and ships the result as one JSON file.
 */

import { parseValueString } from "./data/format.ts";
import { quarterEndDate } from "./quarters.ts";
import { isRestatement, type RegisterRow } from "./data/registerRow.ts";

/** One filed 13F row. */
export interface FiledRow {
  quarter: string;
  fund: string;
  cusip: string;
  ticker: string;
  shares: string;
  value: string;
}

export interface SplitRow {
  Quarter: string;
  CUSIP: string;
  Factor: string;
}

/** Ticker -> its [quarter, price] points, oldest first. */
export type FiledPrices = Record<string, [quarter: string, price: number][]>;

/** A larger move between two filings may be a split nobody registered: the line starts after it. */
const MAX_MOVE = 3;
/** Holders a quarter needs for a lone later filer to read as a leftover row, not a price. */
const MIN_REPORTERS = 3;

/** Debt carries letters in the CUSIP's issue code, and is not priced per share. */
const isEquityCusip = (cusip: string) => /^\d\d$/.test(cusip.slice(6, 8));

function median(values: readonly number[]): number {
  const sorted = values.toSorted((a, b) => a - b);
  const mid = sorted.length >> 1;
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/** The most reported CUSIP of a quarter: after a reverse split the new one, on a new share basis. */
function mainCusip(byCusip: ReadonlyMap<string, readonly number[]>): string {
  return [...byCusip].reduce((a, b) => (b[1].length > a[1].length ? b : a))[0];
}

/**
 * The price line of every delisted stock, with the filing register's figures and on today's
 * split basis; stocks left with fewer than two points are omitted. `delisted` maps a ticker to
 * the day its shares ceased to exist, or to "" when they may have traded on after leaving the
 * exchange: some funds keep filing leftover rows long after a merger.
 */
export function buildFiledPrices(
  rows: Iterable<FiledRow>,
  register: readonly RegisterRow[],
  splits: readonly SplitRow[],
  delisted: ReadonlyMap<string, string>,
): FiledPrices {
  const fixes = new Map(
    register
      .filter(isRestatement)
      .map((r) => [`${r.Quarter}|${r.Fund}|${r.Filed_CUSIP}`, r] as const),
  );
  const reported = new Map<string, Map<string, Map<string, number[]>>>();
  for (const row of rows) {
    const ended = delisted.get(row.ticker);
    if (ended === undefined || !isEquityCusip(row.cusip)) continue;
    if (ended && quarterEndDate(row.quarter) > ended) continue;
    const fix = fixes.get(`${row.quarter}|${row.fund}|${row.cusip}`);
    const shares = Number(fix?.Shares ?? row.shares);
    const value = parseValueString(fix?.Value ?? row.value);
    if (!(shares > 0) || value <= 0) continue;
    const quarters = reported.get(row.ticker) ?? new Map<string, Map<string, number[]>>();
    reported.set(row.ticker, quarters);
    const cusips = quarters.get(row.quarter) ?? new Map<string, number[]>();
    quarters.set(row.quarter, cusips);
    const prices = cusips.get(row.cusip) ?? [];
    cusips.set(row.cusip, prices);
    prices.push(value / shares);
  }

  const result: FiledPrices = {};
  for (const [ticker, quarters] of reported) {
    const ordered = [...quarters].toSorted(([a], [b]) => a.localeCompare(b));
    const cusip = mainCusip(ordered[ordered.length - 1][1]);
    const later = splits.filter((s) => s.CUSIP === cusip);
    const points = ordered.flatMap(([quarter, byCusip]) => {
      const prices = byCusip.get(cusip);
      if (!prices) return [];
      const factor = later.reduce((f, s) => (s.Quarter > quarter ? f * Number(s.Factor) : f), 1);
      return [{ quarter, price: median(prices) / factor, reporters: prices.length }];
    });
    while (
      points.length > 1 &&
      points[points.length - 1].reporters === 1 &&
      points[points.length - 2].reporters >= MIN_REPORTERS
    ) {
      points.pop();
    }
    let start = points.length - 1;
    while (start > 0) {
      const move = points[start].price / points[start - 1].price;
      if (move > MAX_MOVE || move < 1 / MAX_MOVE) break;
      start--;
    }
    const line = points.slice(start);
    if (line.length < 2) continue;
    result[ticker] = line.map((p) => [p.quarter, Number(p.price.toPrecision(5))]);
  }
  return result;
}
