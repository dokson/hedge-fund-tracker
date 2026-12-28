import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CrowdAttentionPanel } from "./CrowdAttentionPanel";

/** Seven days ending the day before yesterday, the latest a delayed feed may reach. */
const DATES = Array.from({ length: 7 }, (_, i) =>
  new Date(Date.now() - (8 - i) * 86_400_000).toISOString().slice(0, 10),
);

function renderWith(body: unknown, status = 200) {
  const fetchMock = vi.fn<typeof fetch>(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  const view = render(
    <QueryClientProvider client={new QueryClient()}>
      <CrowdAttentionPanel ticker="AAA" />
    </QueryClientProvider>,
  );
  return { fetchMock, ...view };
}

afterEach(() => vi.unstubAllGlobals());

describe("CrowdAttentionPanel", () => {
  it("lists the newest day first and never shows a missing value as zero", async () => {
    const days = DATES.map((date, i) => ({ date, mentions: 100 + i, sentiment: 50 + i }));
    days[6] = { ...days[6], sentiment: null as unknown as number };
    days[3] = { ...days[3], sentiment: 0 };

    renderWith({ ticker: "AAA", configured: true, days });

    const rows = (await screen.findAllByRole("row")).slice(1);
    expect(rows).toHaveLength(7);
    expect(rows[0].textContent).toContain("106");
    expect(rows[0].textContent).toContain("too few posts");
    expect(rows[3].lastElementChild?.textContent).toBe("0");
  });

  it("shows a dash, not a reason, for a day with no mood value at all", async () => {
    const days = DATES.map((date, i) => ({ date, mentions: 100 + i }));

    renderWith({ ticker: "AAA", configured: true, days });

    const rows = (await screen.findAllByRole("row")).slice(1);
    expect(rows.map((row) => row.lastElementChild?.textContent)).toEqual(Array(7).fill("—"));
  });

  it("stays off the page when no key is set", async () => {
    const { fetchMock, container } = renderWith({ ticker: "AAA", configured: false, days: [] });

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });

  it("says why when AssetFeed refuses the request", async () => {
    renderWith({ detail: "AssetFeed request limit reached" }, 502);

    expect(await screen.findByText(/request limit reached/)).toBeDefined();
  });
});
