import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import DashboardLayout from "./DashboardLayout";
import { ResearchProvider } from "./ResearchProvider";

vi.mock("@/lib/dataService", () => ({
  getStocks: () => Promise.resolve([]),
  getHedgeFunds: () => Promise.resolve([]),
  getAvailableQuarters: () => Promise.resolve([]),
  getLatestQuarter: () => Promise.resolve("2026Q2"),
}));

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <ResearchProvider>
          <DashboardLayout>
            <p>page</p>
          </DashboardLayout>
        </ResearchProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("DashboardLayout navigation", () => {
  beforeEach(() => {
    // jsdom ships no matchMedia, which the sidebar's `useIsMobile` subscribes to.
    window.innerWidth = 390;
    window.matchMedia = (query: string): MediaQueryList => ({
      matches: true,
      media: query,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    });
  });

  it("always offers a way back to the home page, also on phones", () => {
    renderAt("/stocks");

    const home = within(screen.getByLabelText("Top bar")).getByRole("link", { name: "Home" });
    expect(home.getAttribute("href")).toBe("/");
  });

  it("marks the section a page belongs to in the phone tab bar", () => {
    renderAt("/stock/NVDA");
    const bar = screen.getByRole("navigation", { name: "Sections" });
    const current = within(bar).getAllByRole("link", { current: "page" });
    expect(current.map((link) => link.textContent)).toEqual(["Stocks"]);
    expect(within(bar).getByRole("button", { name: "Menu" }).dataset.active).toBe("false");
  });

  it("marks Menu for a page only the menu lists", () => {
    renderAt("/ranking");
    const bar = screen.getByRole("navigation", { name: "Sections" });
    expect(within(bar).queryAllByRole("link", { current: "page" })).toEqual([]);
    expect(within(bar).getByRole("button", { name: "Menu" }).dataset.active).toBe("true");
  });
});
