import { describe, expect, it } from "vitest";

import { smartScoreComponents } from "../smartScore";
import { selectSmartScoreScreen } from "../strategyScreen";
import type { ScoreInputs, StockQuarterAnalysis } from "../data/types";

function mkRow(ticker: string, scoreInputs: ScoreInputs | null): StockQuarterAnalysis {
  return {
    ticker,
    company: ticker,
    totalValue: 0,
    totalDeltaValue: 0,
    maxPortfolioPct: 0,
    avgPortfolioPct: 1,
    buyerCount: 0,
    sellerCount: 0,
    holderCount: 0,
    newHolderCount: 0,
    closeCount: 0,
    highConvictionCount: 0,
    netBuyers: 0,
    buyerSellerRatio: 0,
    ownershipDeltaAvg: 0,
    fundConcentrationAvg: 0,
    delta: 0,
    scoreInputs,
  };
}

describe("selectSmartScoreScreen", () => {
  it("ranks the rated stocks, caps at topN and leaves out what has no score", () => {
    const screen = selectSmartScoreScreen(
      [
        mkRow("ETF", null),
        mkRow("LOW", { holders: 1, buyers: 0, sellers: 1, weight: 0.5 }),
        mkRow("TOP", { holders: 9, buyers: 8, sellers: 1, weight: 20 }),
        mkRow("MID", { holders: 5, buyers: 2, sellers: 2, weight: 4 }),
      ],
      3,
    );
    expect(screen.map((h) => h.ticker)).toEqual(["TOP", "MID", "LOW"]);
    expect(screen.reduce((s, h) => s + h.weight, 0)).toBeCloseTo(1.0);
  });

  it("ranks ties on the one-decimal score by the unrounded composite, as the Python engine does", () => {
    const many = Array.from({ length: 200 }, (_, i) =>
      mkRow(`T${String(i).padStart(3, "0")}`, {
        holders: (i * 37) % 101,
        buyers: (i * 53) % 41,
        sellers: (i * 17) % 23,
        weight: ((i * 29) % 97) / 10,
      }),
    );
    const parts = new Map(smartScoreComponents(many).map((c, i) => [many[i].ticker, c!]));
    const mean = (t: string) => {
      const c = parts.get(t)!;
      return (c.breadth! + c.momentum! + c.conviction!) / 3;
    };

    const order = selectSmartScoreScreen(many, 200).map((h) => h.ticker);

    const tied = order.filter(
      (t, i) =>
        i > 0 &&
        parts.get(t)!.smartScore === parts.get(order[i - 1])!.smartScore &&
        mean(t) !== mean(order[i - 1]),
    );
    expect(tied.length).toBeGreaterThan(0);
    order.slice(1).forEach((t, i) => {
      expect(mean(t)).toBeLessThanOrEqual(mean(order[i]) + 1e-9);
    });
  });
});
