import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../data/quarterData", () => ({
  getFundAvailableQuarters: vi.fn<() => Promise<string[]>>(async () => ["2026Q1", "2026Q2"]),
  getFundQuarterlyHoldings: vi.fn<() => Promise<unknown[]>>(async () => [
    { cusip: "000000001", ticker: "AAA", shares: 100, portfolioPct: 50, value: "1.00M" },
    { cusip: "000000002", ticker: "BBB", shares: 100, portfolioPct: 50, value: "1.00M" },
    { cusip: "000000003", ticker: "CCC", shares: 100, portfolioPct: 50, value: "1.00M" },
    { cusip: "Total", ticker: "", shares: 0, portfolioPct: 100, value: "3.00M" },
  ]),
}));

vi.mock("../data/stocks", () => ({ getStocks: vi.fn<() => Promise<unknown[]>>(async () => []) }));

import { clearCache } from "../data/fetch";
import { getEnrichedNQFilings } from "../data/nonQuarterly";

// The fund's latest 13F is 2026Q2 (as of 2026-06-30): a filing dated on or
// before that day is older than the 13F and must not override its count.
const NQ_CSV = `"Fund","CUSIP","Ticker","Company","Shares","Value","Avg_Price","Date","Filing_Date"
"Fund A","000000001","AAA","Alpha","150","1.50M","10.00","2026-05-04","2026-12-11"
"Fund A","000000002","BBB","Beta","150","1.50M","10.00","2026-06-30","2026-12-11"
"Fund A","000000003","CCC","Gamma","150","1.50M","10.00","2026-07-01","2026-07-03"
`;

describe("getEnrichedNQFilings against the fund's latest 13F", () => {
  beforeEach(() => {
    clearCache();
    vi.stubGlobal(
      "fetch",
      vi.fn<() => Promise<Response>>(async () => new Response(NQ_CSV, { status: 200 })),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    clearCache();
  });

  it("keeps only the filings dated after the 13F's quarter end", async () => {
    const enriched = await getEnrichedNQFilings();
    expect(enriched.map((f) => f.ticker)).toEqual(["CCC"]);
  });
});
