/** The stocks that no longer trade (database/delisted_stocks.csv, from app/scraper/delistings.py). */

import { cachedFetch, fetchCSV, HttpError } from "./fetch";
import type { DelistedStock, RawDelistedStock, StockQuarterAnalysis } from "./types";

const COLUMNS = [
  "Ticker",
  "Date",
  "Exchange",
  "Security",
  "Reason",
  "Effective",
  "Details",
  "Filing",
] as const satisfies readonly (keyof RawDelistedStock)[];

/** By ticker; a database without the file has no known delisting. */
export async function getDelistedStocks(): Promise<ReadonlyMap<string, DelistedStock>> {
  return cachedFetch("delisted_stocks", async () => {
    let rows: RawDelistedStock[];
    try {
      rows = await fetchCSV<RawDelistedStock>("/database/delisted_stocks.csv", COLUMNS);
    } catch (err) {
      if (err instanceof HttpError && err.status === 404) return new Map();
      throw err;
    }
    return new Map(
      rows.map((r) => [
        r.Ticker,
        {
          date: r.Date,
          exchange: r.Exchange,
          security: r.Security,
          reason: r.Reason,
          effective: r.Effective,
          details: r.Details,
          filing: r.Filing,
        },
      ]),
    );
  });
}

/**
 * The rows with no Smart Score on the delisted stocks, which cannot be bought. They still count in
 * the universe the others are ranked against, so nobody else's score moves.
 */
export function withoutDelistedScores(
  rows: readonly StockQuarterAnalysis[],
  delisted: ReadonlyMap<string, DelistedStock>,
): StockQuarterAnalysis[] {
  return rows.map((row) =>
    delisted.has(row.ticker)
      ? {
          ...row,
          smartScore: undefined,
          scoreBreadth: null,
          scoreMomentum: null,
          scoreConviction: null,
        }
      : row,
  );
}
