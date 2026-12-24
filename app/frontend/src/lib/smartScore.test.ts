import { describe, expect, it } from "vitest";

import { compareBySmartScore } from "./smartScore";

const row = (smartScore: number, breadth: number, momentum: number, conviction: number) => ({
  smartScore,
  scoreBreadth: breadth,
  scoreMomentum: momentum,
  scoreConviction: conviction,
});

describe("compareBySmartScore", () => {
  it("ranks by the displayed score first, whatever the components", () => {
    const higher = row(9.9, 90, 100, 100);
    const lower = row(9.8, 100, 100, 100);
    expect([lower, higher].sort(compareBySmartScore)).toEqual([higher, lower]);
  });

  it("averages only the components a stock has", () => {
    const noMomentum = {
      smartScore: 10,
      scoreBreadth: 100,
      scoreMomentum: null,
      scoreConviction: 100,
    };
    const full = row(10, 100, 99, 100);
    expect([full, noMomentum].sort(compareBySmartScore)).toEqual([noMomentum, full]);
  });

  it("puts what has no score last in both directions", () => {
    const etf = { ...row(0, 0, 0, 0), smartScore: undefined };
    const [low, high] = [row(1.2, 5, 5, 5), row(9, 90, 90, 90)];
    expect([etf, high, low].sort((a, b) => compareBySmartScore(a, b, "asc"))).toEqual([
      low,
      high,
      etf,
    ]);
    expect([etf, low, high].sort(compareBySmartScore)).toEqual([high, low, etf]);
  });

  it("is a tie when rounded score and components all match", () => {
    expect(compareBySmartScore(row(10, 100, 100, 100), row(10, 100, 100, 100))).toBe(0);
  });
});
