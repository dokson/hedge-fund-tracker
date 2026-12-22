/**
 * Model-catalogue search on the AI Settings page: it goes through the shared
 * matchesQuery helper, so it trims the query and tolerates rows with a
 * missing description.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";

import AISettingsPage from "./AISettings";
import type { AIModel } from "@/lib/dataService";

vi.mock("@/lib/dataService", async () => {
  const actual = await vi.importActual<typeof import("@/lib/dataService")>("@/lib/dataService");
  // A CSV row can reach the UI without a description; the search must not crash on it.
  const models = [
    { id: "gemini-flash", description: "Gemini Flash", client: "Google" },
    { id: "gpt-oss-20b", description: undefined, client: "Groq" },
  ] as unknown as AIModel[];
  return { ...actual, getModels: vi.fn<typeof actual.getModels>(async () => models) };
});

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AISettingsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function openModelsTab() {
  renderPage();
  // Radix tabs activate on mousedown, not click.
  fireEvent.mouseDown(screen.getByRole("tab", { name: /AI Models/ }));
  await screen.findByText("2 / 2 models");
}

function search(value: string) {
  fireEvent.change(screen.getByLabelText("Search model, provider"), { target: { value } });
}

describe("AI Settings model search", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("{}", { status: 200 })),
    );
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it.each([
    ["ignores surrounding whitespace in the query", "  gemini  "],
    ["still matches other fields when a row has no description", "groq"],
  ])("%s", async (_case, query) => {
    await openModelsTab();
    search(query);
    expect(screen.getByText("1 / 2 models")).toBeTruthy();
  });
});
