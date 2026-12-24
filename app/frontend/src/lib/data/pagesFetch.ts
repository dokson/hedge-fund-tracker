import { BASE_PATH, PAGES_BUILD } from "../config";
import { reloadForNewDeploy } from "../newDeploy";
import { cachedFetch, DataFormatError, HttpError } from "./fetch";
import type { FundBoards } from "./pagesData";

/** A tab open across a deployment must never mix frames and holder shards. */
export async function fetchArtifact<T>(name: string): Promise<T> {
  const response = await fetch(`${BASE_PATH}/database/${PAGES_BUILD}/${name}.json`);
  // The page is reloading: stay pending rather than flash an error over its content.
  if (response.status === 404 && reloadForNewDeploy()) return new Promise<never>(() => {});
  if (!response.ok)
    throw new HttpError(`Could not load ${name}: ${response.status}`, response.status);
  return response.json();
}

export function getFundBoards() {
  return cachedFetch("fundBoards", async () => {
    const { grid, portfolios, latestNq } = await fetchArtifact<FundBoards>("boards");
    if (!Array.isArray(grid) || !Array.isArray(portfolios) || !Array.isArray(latestNq)) {
      throw new DataFormatError("Malformed fund summaries");
    }
    return { grid: new Map(grid), portfolios: new Map(portfolios), latestNq: new Map(latestNq) };
  });
}
