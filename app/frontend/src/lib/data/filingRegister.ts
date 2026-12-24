/**
 * The filing register (database/filing_anomalies.csv) read on top of the saved
 * quarter CSVs. The register is the single source of the restated figures: this
 * module only copies them, mirroring app/database/filing_anomalies.py
 * (apply_restatements), pinned by tests/fixtures/restatement_cases.json.
 */

import { cachedFetch, fetchCSV, HttpError } from "./fetch";
import type { RegisterRow } from "./registerRow";

const REGISTER_COLUMNS = [
  "Quarter",
  "Fund",
  "Filed_CUSIP",
  "Status",
  "Kind",
  "Shares",
  "Value",
  "Delta_Shares",
  "Delta_Value",
  "Delta",
] as const satisfies readonly (keyof RegisterRow)[];

/** The register; a database without one restates nothing. */
export async function getFilingRegister(): Promise<RegisterRow[]> {
  return cachedFetch("filing_register", async () => {
    try {
      return await fetchCSV<RegisterRow>("/database/filing_anomalies.csv", REGISTER_COLUMNS);
    } catch (err) {
      if (err instanceof HttpError && err.status === 404) return [];
      throw err;
    }
  });
}
