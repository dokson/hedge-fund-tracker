import { describe, expect, it } from "vitest";

import { treemapLabel } from "./treemapLabel";

describe("treemapLabel", () => {
  it("wraps a long multi-word name onto two lines instead of dropping it", () => {
    const label = treemapLabel("Communication Services", 110, 70, true);
    expect(label?.lines).toEqual(["Communication", "Services"]);
    expect(label?.fontSize).toBeGreaterThanOrEqual(11);
  });

  // The split with the shortest longest line allows the largest font.
  it("balances the split across the words", () => {
    expect(treemapLabel("Consumer Cyclical Goods", 130, 80, false)?.lines).toEqual([
      "Consumer",
      "Cyclical Goods",
    ]);
  });

  it("drops names that cannot fit in full instead of showing fragments", () => {
    expect(treemapLabel("Communication Services", 60, 70, true)).toBeNull();
    expect(treemapLabel("SUPERCALIFRAGILISTIC", 50, 80, false)).toBeNull();
  });

  it("shrinks a ticker into a small tile, and drops it only below 7px", () => {
    expect(treemapLabel("NVDA", 26, 70, false)?.lines).toEqual(["NVDA"]);
    expect(treemapLabel("NVDA", 25, 70, false)).toBeNull();
    expect(treemapLabel("NVDA", 80, 11, false)?.lines).toEqual(["NVDA"]);
    expect(treemapLabel("NVDA", 80, 10, false)).toBeNull();
  });

  it("gives wide letters more room than narrow ones", () => {
    const [wide, narrow] = ["WMWM", "ILIL"].map((t) => treemapLabel(t, 40, 40, false)?.fontSize);
    expect(wide).toBeLessThan(narrow ?? 0);
  });
});
