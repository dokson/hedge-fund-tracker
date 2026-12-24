/**
 * Stock universe loaders: stocks.csv plus the sector hierarchy that derives
 * each stock's Sector from its Industry at read time.
 */

import { cachedFetch, fetchCSV } from "./fetch";
import { IS_GH_PAGES_MODE } from "../config";
import { classifyStocks, unpackStocks } from "./pagesData";
import { fetchArtifact } from "./pagesFetch";
import type { RawSectorHierarchy, RawStock, SectorHierarchyEntry, Stock } from "./types";

export async function getStocks(): Promise<Stock[]> {
  return cachedFetch("stocks", async () => {
    if (IS_GH_PAGES_MODE) return unpackStocks(await fetchArtifact("stocks"));
    const [raw, hierarchy] = await Promise.all([
      fetchCSV<RawStock>("/database/stocks.csv", [
        "CUSIP",
        "Ticker",
        "Company",
      ] satisfies readonly (keyof RawStock)[]),
      getSectorHierarchy(),
    ]);
    // Derive the Sector from the Industry via sector_hierarchy.csv —
    // stocks.csv intentionally stores only the Industry to avoid duplication.
    return classifyStocks(raw, hierarchy);
  });
}

export async function getSectorHierarchy(): Promise<SectorHierarchyEntry[]> {
  return cachedFetch("sector_hierarchy", async () => {
    const raw = await fetchCSV<RawSectorHierarchy>("/database/sector_hierarchy.csv", [
      "Sector",
      "Industry",
    ] satisfies readonly (keyof RawSectorHierarchy)[]);
    return raw.map((r) => ({
      sector: r.Sector,
      industry: r.Industry,
    }));
  });
}
