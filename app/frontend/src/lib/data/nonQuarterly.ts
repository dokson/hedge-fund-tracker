/**
 * Non-quarterly filings (13D/G + Form 4) and their enrichment against each
 * fund's own latest 13F snapshot.
 */

import { cachedFetch, DataFormatError, fetchCSV } from "./fetch";
import { IS_GH_PAGES_MODE } from "../config";
import { enrichFilings, fundSnapshot, latestNQPerPosition, parseFilings } from "./disclosures";
import { fetchArtifact } from "./pagesFetch";
import { getFundAvailableQuarters, getFundQuarterlyHoldings } from "./quarterData";
import { quarterEndDate } from "../quarters";
import { getStocks } from "./stocks";
import type {
  EnrichedNQFiling,
  FundQuarterSnapshot,
  NonQuarterlyFiling,
  RawNonQuarterly,
} from "./types";

/**
 * non_quarterly.csv keeps the company name exactly as it appears in the filing,
 * which carries provider/filer padding ("..., Inc. Common Stock"). stocks.csv is
 * the canonical normalized CUSIP → Company map, so it wins for display; filings
 * whose CUSIP is not tracked yet keep the as-filed name.
 */
export async function getNonQuarterlyFilings(): Promise<NonQuarterlyFiling[]> {
  return cachedFetch("non_quarterly", async () => {
    const stocks = await getStocks();
    const raw = await fetchCSV<RawNonQuarterly>("/database/non_quarterly.csv", [
      "Fund",
      "CUSIP",
      "Ticker",
      "Company",
      "Shares",
      "Value",
      "Avg_Price",
      "Date",
      "Filing_Date",
    ] satisfies readonly (keyof RawNonQuarterly)[]);
    return parseFilings(raw, stocks);
  });
}

/**
 * Enriches non-quarterly filings with last-quarter data.
 * For each NQ filing, looks up the fund's holdings in the latest available quarter
 * and computes the delta (new position vs quarterly position).
 */
export async function getEnrichedNQFilings(
  onProgress?: (msg: string, pct: number) => void,
): Promise<EnrichedNQFiling[]> {
  return cachedFetch("enriched_nq", async () => {
    if (IS_GH_PAGES_MODE) {
      const rows = await fetchArtifact<EnrichedNQFiling[]>("disclosures");
      if (
        !Array.isArray(rows) ||
        !rows.every((r) => typeof r.ticker === "string" && typeof r.deltaType === "string")
      ) {
        throw new DataFormatError("Malformed non-quarterly disclosures");
      }
      return rows;
    }
    onProgress?.("Loading filings…", 5);
    const allFilings = await getNonQuarterlyFilings();

    const filings = latestNQPerPosition(allFilings);

    onProgress?.("Resolving per-fund latest quarter…", 10);

    // Get unique fund names from filings
    const uniqueFunds = [...new Set(filings.map((f) => f.fund))];

    // Load quarterly holdings for each fund using its OWN latest quarter (which may be
    // older than the overall latest quarter, e.g. early in a Q1 13F filing window).
    const fundQuarterlyMap = new Map<string, FundQuarterSnapshot>();
    // Quarter-end date of each fund's latest 13F (Python `drop_superseded_filings`).
    const fundAsOf = new Map<string, string>();
    const batchSize = 10;

    for (let i = 0; i < uniqueFunds.length; i += batchSize) {
      const batch = uniqueFunds.slice(i, i + batchSize);
      const results = await Promise.all(
        // A failed load must reject the whole result: an empty snapshot would
        // report every one of the fund's filings as a NEW position.
        batch.map(async (fundName) => {
          const fundQuarters = await getFundAvailableQuarters(fundName);
          const fundLatest = fundQuarters[fundQuarters.length - 1];
          if (!fundLatest) {
            return { fundName, snapshot: fundSnapshot([]), asOf: null };
          }
          const holdings = await getFundQuarterlyHoldings(fundLatest, fundName);
          return { fundName, snapshot: fundSnapshot(holdings), asOf: quarterEndDate(fundLatest) };
        }),
      );
      for (const { fundName, snapshot, asOf } of results) {
        fundQuarterlyMap.set(fundName, snapshot);
        if (asOf) fundAsOf.set(fundName, asOf);
      }
      const pct = Math.round(15 + (i / uniqueFunds.length) * 80);
      onProgress?.(
        `Loaded ${Math.min(i + batchSize, uniqueFunds.length)}/${uniqueFunds.length} funds`,
        pct,
      );
    }

    onProgress?.("Computing deltas…", 95);

    const enriched = enrichFilings(filings, fundQuarterlyMap, fundAsOf);
    onProgress?.("Done", 100);
    return enriched;
  });
}
