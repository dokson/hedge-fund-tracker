import { Panel } from "@/components/ui/Panel";
import { cn } from "@/lib/utils";

/**
 * Holds a price chart's place while it loads, so the content below does not move. The default
 * height is `FiledPriceChart`'s: its chart and its caption, which takes two lines on a phone.
 */
export function PriceChartLoading({
  className = "h-[calc(420px+2.75rem)] sm:h-[calc(420px+1.75rem)]",
}: {
  className?: string;
}) {
  return (
    <Panel title="Price history">
      <p
        className={cn("flex items-center justify-center text-sm text-muted-foreground", className)}
      >
        Loading price history…
      </p>
    </Panel>
  );
}
