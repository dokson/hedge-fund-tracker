import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import DatabaseOperations from "./DatabaseOperations";

vi.mock("@/lib/dataService", () => ({ getStocks: async () => [] }));

async function runFetch(body: string) {
  vi.stubGlobal("fetch", async () => new Response(body));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <DatabaseOperations />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: /Run Fetch Non-Quarterly/ }));
  fireEvent.click(await screen.findByRole("button", { name: "Confirm" }));
  return within(await screen.findByRole("dialog"));
}

describe("database operation outcomes", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("does not mark an interrupted stream as done", async () => {
    const dialog = await runFetch('data: {"type":"log","text":"Fetching"}\n\n');
    expect(await dialog.findByText("ERR")).toBeTruthy();
    expect(dialog.queryByText("Done")).toBeNull();
  });

  it("shows the saved result including any funds that could not be refreshed", async () => {
    const dialog = await runFetch(
      'data: {"type":"result","data":"Kept previous data for Fund A"}\n\n',
    );
    expect(await dialog.findByText(/Kept previous data for Fund A/)).toBeTruthy();
  });
});
