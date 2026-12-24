import { describe, expect, it } from "vitest";

import type { RegisterRow } from "../data/registerRow";
import { buildFiledPrices, type FiledRow } from "../filedPrices";

const row = (
  quarter: string,
  fund: string,
  price: number,
  over: Partial<FiledRow> = {},
): FiledRow => ({
  quarter,
  fund,
  cusip: "111111101",
  ticker: "GONE",
  shares: "1000",
  value: String(price * 1000),
  ...over,
});

const DELISTED = new Map([
  ["GONE", ""],
  ["MERGED", "2025-05-19"],
]);
const build = (rows: FiledRow[], register: RegisterRow[] = []) =>
  buildFiledPrices(rows, register, [], DELISTED);

describe("buildFiledPrices", () => {
  it("draws no price after the shares were converted in a merger", () => {
    const merged = { ticker: "MERGED" };
    const rows = [
      row("2024Q4", "A", 173, merged),
      row("2025Q1", "A", 171, merged),
      row("2025Q2", "Leftover", 200, merged),
    ];
    expect(build(rows).MERGED.map(([quarter]) => quarter)).toEqual(["2024Q4", "2025Q1"]);
  });

  it("takes the median of the funds, for the delisted stocks only", () => {
    const rows = [
      row("2025Q1", "A", 10),
      row("2025Q1", "B", 11),
      row("2025Q1", "C", 30),
      row("2025Q2", "A", 12),
      row("2025Q2", "B", 14),
      row("2025Q3", "A", 0, { shares: "0" }),
      row("2025Q1", "A", 5, { ticker: "LIVE", cusip: "999999101" }),
      row("2025Q2", "A", 6, { ticker: "LIVE", cusip: "999999101" }),
    ];
    expect(build(rows)).toEqual({
      GONE: [
        ["2025Q1", 11],
        ["2025Q2", 13],
      ],
    });
  });

  it("never joins two share bases into one line", () => {
    const reverseSplit = [
      row("2025Q1", "A", 1.5),
      row("2025Q2", "A", 1),
      row("2025Q3", "A", 2.5, { cusip: "111111200" }),
      row("2025Q4", "A", 2, { cusip: "111111200" }),
    ];
    expect(build(reverseSplit).GONE.map(([q]) => q)).toEqual(["2025Q3", "2025Q4"]);

    const unregistered = [row("2025Q1", "A", 90), row("2025Q2", "A", 15), row("2025Q3", "A", 14)];
    expect(build(unregistered).GONE.map(([q]) => q)).toEqual(["2025Q2", "2025Q3"]);

    const registered = buildFiledPrices(
      [row("2025Q1", "A", 100), row("2025Q2", "A", 11)],
      [],
      [{ Quarter: "2025Q2", CUSIP: "111111101", Factor: "10.0" }],
      DELISTED,
    );
    expect(registered.GONE).toEqual([
      ["2025Q1", 10],
      ["2025Q2", 11],
    ]);
  });

  it("drops the row one late fund still files after the others have left", () => {
    const rows = [
      row("2025Q1", "A", 10),
      ...["A", "B", "C"].map((fund) => row("2025Q2", fund, 12)),
      row("2025Q3", "D", 14),
    ];
    expect(build(rows).GONE.map(([q]) => q)).toEqual(["2025Q1", "2025Q2"]);
  });

  it("reads the filing register's figures and ignores the issuer's debt", () => {
    const fix = {
      Quarter: "2025Q1",
      Fund: "A",
      Filed_CUSIP: "111111101",
      Status: "auto-corrected",
      Kind: "value",
      Shares: "1000",
      Value: "10000",
    } as RegisterRow;
    const rows = [
      row("2025Q1", "A", 25),
      row("2025Q2", "A", 12),
      row("2025Q2", "B", 0.9, { cusip: "111111AB5" }),
    ];
    expect(build(rows, [fix]).GONE).toEqual([
      ["2025Q1", 10],
      ["2025Q2", 12],
    ]);
  });
});
