import { Panel } from "@/components/ui/Panel";

/** Holds a price chart's place while it loads, so the holders table below does not move. */
export function PriceChartLoading() {
  return (
    <Panel title="Price history">
      <p className="flex h-[420px] items-center justify-center text-sm text-muted-foreground">
        Loading price history…
      </p>
    </Panel>
  );
}
