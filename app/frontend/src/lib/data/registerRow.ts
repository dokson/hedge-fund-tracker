/** A row of the filing register (database/filing_anomalies.csv); browser-free, so the build reads it too. */
export interface RegisterRow {
  Quarter: string;
  Fund: string;
  Filed_CUSIP: string;
  Status: string;
  Kind: string;
  Shares: string;
  Value: string;
  Delta_Shares: string;
  Delta_Value: string;
  Delta: string;
}

const APPLIED = new Set(["auto-corrected", "corrected", "carried"]);
const RESTATED_KINDS = new Set(["value", "shares", "carried"]);

/** Whether the row's figures replace the filed ones when a quarter is loaded. */
export function isRestatement(row: Pick<RegisterRow, "Status" | "Kind">): boolean {
  return APPLIED.has(row.Status) && RESTATED_KINDS.has(row.Kind);
}
