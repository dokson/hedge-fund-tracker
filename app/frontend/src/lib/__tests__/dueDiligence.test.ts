import { describe, expect, it } from "vitest";

import { toDueDiligenceReport } from "../dueDiligence";

const VALID = {
  ticker: "TST",
  company: "Test Corp",
  current_price: "$10.00",
  filing_date_price: "$9.50",
  price_delta_percentage: "+5.26%",
  analysis: { business_summary: "A test company." },
  investment_thesis: { overall_sentiment: "Bullish" },
};

describe("toDueDiligenceReport", () => {
  it("accepts a well-formed report", () => {
    expect(toDueDiligenceReport(VALID, "TST")).toEqual(VALID);
  });

  it("rejects a report for another ticker", () => {
    expect(toDueDiligenceReport(VALID, "AAA")).toBeNull();
  });

  it("rejects a report without the analysis and thesis", () => {
    const { analysis: _a, investment_thesis: _t, ...minimal } = VALID;
    expect(toDueDiligenceReport(minimal, "TST")).toBeNull();
  });

  it("rejects non-objects and null", () => {
    expect(toDueDiligenceReport(null, "TST")).toBeNull();
    expect(toDueDiligenceReport("oops", "TST")).toBeNull();
    expect(toDueDiligenceReport(42, "TST")).toBeNull();
  });

  it("rejects a report missing a required string field", () => {
    const { ticker: _ticker, ...rest } = VALID;
    expect(toDueDiligenceReport(rest, "TST")).toBeNull();
    expect(toDueDiligenceReport({ ...VALID, company: 7 }, "TST")).toBeNull();
  });

  it("rejects a report whose section is not an object", () => {
    expect(toDueDiligenceReport({ ...VALID, analysis: "not an object" }, "TST")).toBeNull();
    expect(toDueDiligenceReport({ ...VALID, analysis: [] }, "TST")).toBeNull();
  });
});
