/**
 * Quarter discovery and per-fund 13F holdings loaders (mirrors the Python
 * app/database/quarters.py responsibilities on the client side).
 */

import { getFilingRegister } from "./filingRegister";
import { applyRestatements, parseHolding } from "./holdings";
import { IS_GH_PAGES_MODE } from "../config";
import type { FiledPrices } from "../filedPrices";
import { latestUsableQuarter, parseQuarters, type Quarter } from "../quarters";
import { cachedFetch, DataFormatError, fetchCSV, HttpError, pagesUrl } from "./fetch";
import { fundNameToFileName } from "./funds";
import type { QuarterlyHolding, RawQuarterlyHolding } from "./types";

function pagesMetadata() {
  return cachedFetch("pagesMetadata", async () => {
    const response = await fetch(pagesUrl("/database/metadata.json"));
    if (!response.ok) throw new HttpError("Failed to load metadata.json", response.status);
    const metadata: { quarters: string[]; filings: Record<string, number> } = await response.json();
    if (!Array.isArray(metadata.quarters) || !metadata.filings) {
      throw new DataFormatError("Malformed metadata.json");
    }
    return metadata;
  });
}

/**
 * Fetches the list of available quarter folders, sorted chronologically.
 * Derives from /api/database/quarters locally or metadata.json in GH Pages mode.
 */
export async function getAvailableQuarters(): Promise<readonly Quarter[]> {
  if (IS_GH_PAGES_MODE) {
    return parseQuarters((await pagesMetadata()).quarters);
  }
  const response = await fetch(`${window.location.origin}/api/database/quarters`);
  if (!response.ok) throw new Error("Failed to list quarters");
  const raw: string[] = await response.json();
  return parseQuarters(raw);
}

/** The static build's quarter-end prices of the stocks no fund holds any more (`buildFiledPrices`). */
export async function getFiledPrices(): Promise<FiledPrices> {
  const response = await fetch(pagesUrl("/database/filed_prices.json"));
  if (!response.ok) throw new Error("Failed to load filed_prices.json");
  return response.json();
}

/**
 * Returns the newest quarter with enough filings to be analysed (a quarter with under half the
 * previous usable one's filings is still filling in), or null if none exist.
 * Backend is the single source of truth locally; GH Pages derives it from the per-quarter
 * filing counts in metadata.json with the same rule.
 */
export async function getLatestQuarter(): Promise<Quarter | null> {
  if (IS_GH_PAGES_MODE) {
    return latestUsableQuarter((await pagesMetadata()).filings);
  }
  const response = await fetch(`${window.location.origin}/api/database/quarters/latest`);
  if (!response.ok) throw new Error("Failed to fetch latest quarter");
  const data: { quarter: string | null } = await response.json();
  if (!data.quarter) return null;
  return parseQuarters([data.quarter])[0] ?? null;
}

/** Returns only the quarters where a specific fund has data (sorted chronologically). */
export async function getFundAvailableQuarters(fundName: string): Promise<Quarter[]> {
  return cachedFetch(`fund_quarters_${fundName}`, async () => {
    const fileName = fundNameToFileName(fundName);
    const quarters = await getAvailableQuarters();
    const results = await Promise.all(
      quarters.map(async (q) => {
        try {
          const fundList = await getQuarterFundList(q);
          return fundList.includes(fileName) ? q : null;
        } catch (err) {
          // Only a missing quarter is "fund absent"; a transient failure must not cache a stale list.
          if (err instanceof HttpError && err.status === 404) return null;
          throw err;
        }
      }),
    );
    return results.filter((q): q is Quarter => q !== null);
  });
}

export async function getQuarterFundList(quarter: string): Promise<string[]> {
  return cachedFetch(`quarter_funds_${quarter}`, async () => {
    if (IS_GH_PAGES_MODE) {
      // In GH Pages mode, read from bundled manifest.json
      const response = await fetch(pagesUrl(`/database/${quarter}/manifest.json`));
      if (!response.ok) {
        throw new HttpError(`No data available for ${quarter}`, response.status);
      }
      const manifest: unknown = await response.json();
      if (!Array.isArray(manifest) || !manifest.every((f) => typeof f === "string")) {
        throw new DataFormatError(`Malformed manifest.json for ${quarter}`);
      }
      return manifest;
    }
    const response = await fetch(`${window.location.origin}/api/database/quarters/${quarter}`);
    if (!response.ok) {
      throw new HttpError(`Failed to list funds for ${quarter}`, response.status);
    }
    const files: string[] = await response.json();
    return files;
  });
}

export async function getFundQuarterlyHoldings(
  quarter: string,
  fundName: string,
): Promise<QuarterlyHolding[]> {
  const key = `holdings_${quarter}_${fundName}`;
  return cachedFetch(key, async () => {
    const raw = await fetchCSV<RawQuarterlyHolding>(
      `/database/${quarter}/${encodeURIComponent(fundNameToFileName(fundName))}.csv`,
      [
        "CUSIP",
        "Ticker",
        "Company",
        "Shares",
        "Delta_Shares",
        "Value",
        "Delta_Value",
        "Delta",
        "Portfolio%",
      ] satisfies readonly (keyof RawQuarterlyHolding)[],
    );
    return applyRestatements(raw.map(parseHolding), await getFilingRegister(), quarter, fundName);
  });
}
