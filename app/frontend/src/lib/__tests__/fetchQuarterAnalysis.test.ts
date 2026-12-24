import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchQuarterAnalysis } from "../dataService";

function mockAnalysisFetch(rows: unknown[]) {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>(async (url) =>
      typeof url === "string" && url.includes("delisted_stocks.csv")
        ? new Response("Ticker,Company,Date,Exchange,Security,Reason,Effective,Details,Filing\n")
        : new Response(JSON.stringify(rows), { status: 200 }),
    ),
  );
}

const BASE_ROW = {
  Ticker: "AAA",
  Company: "Alpha Co",
  Total_Value: 1000,
  Total_Delta_Value: 1000,
  Max_Portfolio_Pct: 2,
  Avg_Portfolio_Pct: 2,
  Buyer_Count: 1,
  Seller_Count: 0,
  Holder_Count: 1,
  New_Holder_Count: 1,
  Close_Count: 0,
  High_Conviction_Count: 0,
  Net_Buyers: 1,
  Buyer_Seller_Ratio: 1,
  Ownership_Delta_Avg: 0,
  Avg_Fund_Concentration: 0,
};

describe("fetchQuarterAnalysis", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  // The backend serializes Infinity as null: all-new positions must read as NEW, not 0%.
  it.each([
    [null, 1, Infinity],
    [0, 3, 0],
    [7.6, 2, 7.6],
  ])("decodes Delta %s with %d holders", async (Delta, Holder_Count, expected) => {
    mockAnalysisFetch([{ ...BASE_ROW, Delta, Holder_Count }]);
    const rows = await fetchQuarterAnalysis("2026Q2");
    expect(rows?.[0].delta).toBe(expected);
  });

  it.each([
    { problem: "non-object row", rows: [BASE_ROW, "not a row"] },
    { problem: "non-numeric total", rows: [{ ...BASE_ROW, Total_Value: "1000" }] },
  ])("rejects a $problem", async ({ rows }) => {
    mockAnalysisFetch(rows);
    await expect(fetchQuarterAnalysis("2026Q2")).rejects.toThrow(/Malformed quarter analysis/);
  });

  it("returns null on a non-ok response so callers fall back to the client pipeline", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("", { status: 404 })),
    );
    await expect(fetchQuarterAnalysis("2026Q2")).resolves.toBeNull();
  });
});
