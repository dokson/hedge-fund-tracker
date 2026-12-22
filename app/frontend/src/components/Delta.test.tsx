/**
 * Tests for the uniform <Delta> cell. The component is consumed across every
 * table that renders a positive/negative numeric change (Dashboard latest
 * filings, QuarterlyTrends, FundPortfolio holdings), so its colour & icon
 * contract is load-bearing for visual consistency.
 */
import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";

import { Delta } from "./Delta";

describe("Delta", () => {
  it.each([
    [12.34, "delta-positive", "+12.3%"],
    [-5.6, "delta-negative", "-5.6%"],
    [Infinity, "delta-positive", "New"],
  ])("shows the direction and label for a percent change of %s", (value, tone, label) => {
    const { container } = render(<Delta value={value} mode="percent" />);
    const root = container.firstElementChild as HTMLElement;
    expect(root.className).toContain(tone);
    expect(root.textContent).toContain(label);
  });

  it("renders a muted no-change label with the flat Minus icon for exactly-zero values", () => {
    const { container } = render(<Delta value={0} mode="percent" />);
    const root = container.firstElementChild as HTMLElement;
    expect(root.className).toContain("text-muted-foreground");
    expect(root.textContent).toContain("No change");
    expect(root.textContent).not.toContain("0.0%");
    expect(root.querySelector("svg")).not.toBeNull();
  });

  it("formats currency values with sign + compact suffix", () => {
    const { container } = render(<Delta value={12_500_000} mode="currency" />);
    expect(container.textContent).toContain("+$12.50M");
  });

  it.each([42, 0])("honours a custom formatter for %d", (value) => {
    const { container } = render(
      <Delta value={value} mode="percent" format={(v) => `${v} units`} />,
    );
    expect(container.textContent).toContain(`${value} units`);
  });
});
