/**
 * Model-catalogue search on the AI Settings page: it goes through the shared
 * matchesQuery helper, so it trims the query and tolerates rows with a
 * missing description.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";

import AISettingsPage from "./AISettings";
import { toast } from "@/components/ui/toast";
import type { AIModel } from "@/lib/dataService";

vi.mock("@/components/ui/toast", () => ({
  toast: { success: vi.fn<typeof toast.success>(), error: vi.fn<typeof toast.error>() },
}));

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

describe("provider keys", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.clearAllMocks();
  });

  it("saves and revokes an account key without exposing its contents", async () => {
    let saved = false;
    const key = { id: "key-id", provider: "groq" };
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (url.endsWith("/api/ai/providers")) {
        return Response.json({ local: false, keys: saved ? [key] : [], env: [] });
      }
      if (url.endsWith("/api/me/api-keys") && init?.method === "POST") {
        if (typeof init.body !== "string") return new Response(null, { status: 422 });
        const payload = JSON.parse(init.body);
        if (payload.provider === "groq" && payload.plaintext === "my-secret") {
          saved = true;
          return Response.json(key, { status: 201 });
        }
      }
      if (url.endsWith("/api/me/api-keys/key-id") && init?.method === "DELETE") {
        saved = false;
        return new Response(null, { status: 204 });
      }
      return new Response(null, { status: 403 });
    });
    renderPage();
    fireEvent.change(await screen.findByLabelText("Groq API key"), {
      target: { value: "my-secret" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Groq key" }));
    const remove = await screen.findByRole("button", { name: "Remove Groq key" });
    expect(saved).toBe(true);
    expect(screen.queryByDisplayValue("my-secret")).toBeNull();
    fireEvent.click(remove);
    fireEvent.click(await screen.findByRole("button", { name: "Remove Key" }));
    await screen.findByRole("button", { name: "Save Groq key" });
    expect(saved).toBe(false);
  });

  it("does not mark a rejected local write as configured", async () => {
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (url.endsWith("/api/ai/providers"))
        return Response.json({ local: true, keys: [], env: [] });
      return init?.method === "PUT" ? new Response(null, { status: 422 }) : Response.json({});
    });
    renderPage();
    fireEvent.change(await screen.findByLabelText("Groq API key"), {
      target: { value: "my-secret" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Groq key" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Remove Groq key" })).toBeNull();
    expect(toast.success).not.toHaveBeenCalled();
  });
});

describe("AI Settings model search", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ local: false, keys: [], env: [] })),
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
