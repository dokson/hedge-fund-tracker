import {
  useEffect,
  useState,
  type ClassAttributes,
  type CSSProperties,
  type HTMLAttributes,
} from "react";
import { Check, PencilRuler, SlidersHorizontal, type LucideIcon } from "lucide-react";
import { PriceChartControls, type ChartMode, type RangeKey } from "@/components/PriceChartControls";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/Panel";
import { useElementSize } from "@/hooks/useElementSize";
import { useResearchState } from "@/hooks/useResearchState";
import { GRID, NEGATIVE, NEUTRAL, POSITIVE } from "@/lib/seriesColors";
import { cn } from "@/lib/utils";

declare module "react" {
  namespace JSX {
    interface IntrinsicElements {
      "tv-advanced-chart": ClassAttributes<HTMLElement> &
        HTMLAttributes<HTMLElement> & {
          symbol: string;
          interval?: string;
          "time-frame"?: string;
          "chart-type"?: string;
          timezone?: string;
          "chart-aria-label"?: string;
          "extended-hours"?: boolean;
          "hide-top-toolbar"?: boolean;
          "hide-volume"?: boolean;
          "show-date-ranges"?: boolean;
          "show-popup-button"?: boolean;
          "show-drawing-toolbar"?: boolean;
          "show-details"?: boolean;
        };
    }
  }
}

const WIDGET_MODULE = "https://widgets.tradingview-widget.com/w/en/tv-advanced-chart.js";

/** Narrower than this, the drawing toolbar takes a sixth of the chart: it opens on request. */
const DRAWING_MIN_WIDTH = 640;

/** Bars grow with the range, so candles stay wide enough to read. */
const RANGE_VIEW: Record<RangeKey, { timeFrame: string; interval: string }> = {
  YTD: { timeFrame: "YTD", interval: "1D" },
  "1Y": { timeFrame: "12M", interval: "1D" },
  "3Y": { timeFrame: "36M", interval: "1W" },
  "5Y": { timeFrame: "60M", interval: "1W" },
  MAX: { timeFrame: "ALL", interval: "1M" },
};

/** TradingView's documented styling tokens, set to the site's own so it reads like our charts. */
const WIDGET_THEME = {
  "--tv-widget-font-family": '"Inter Variable", sans-serif',
  "--tv-widget-background-color": "hsl(var(--card))",
  "--tv-widget-popup-background-color": "hsl(var(--popover))",
  "--tv-widget-border-color": GRID,
  "--tv-widget-chart-grid-color": GRID,
  "--tv-widget-text-color": "hsl(var(--foreground))",
  "--tv-widget-text-secondary-color": NEUTRAL,
  "--tv-widget-price-text-color": "hsl(var(--foreground))",
  "--tv-widget-scales-font-color": NEUTRAL,
  "--tv-widget-positive-color": POSITIVE,
  "--tv-widget-negative-color": NEGATIVE,
} as CSSProperties;

function ToolsToggle({
  icon: Icon,
  label,
  pressed,
  onPressedChange,
}: {
  icon: LucideIcon;
  label: string;
  pressed: boolean;
  onPressedChange: (pressed: boolean) => void;
}) {
  const Mark = pressed ? Check : Icon;
  return (
    <Button
      variant="ghost"
      size="sm"
      aria-pressed={pressed}
      onClick={() => onPressedChange(!pressed)}
    >
      <Mark className="h-3.5 w-3.5" aria-hidden="true" />
      {label}
    </Button>
  );
}

/**
 * TradingView's official Advanced Chart widget, for the static build, which has no price
 * backend. It opens with our own chart type and range controls only; "Advanced tools" hands
 * over to TradingView's toolbars. Its module is requested only once the panel is scrolled into
 * view; it follows the page's `color-scheme`. Its logo and link are a condition of use: never
 * hide them.
 */
export function TradingViewChart({ listing, className }: { listing: string; className: string }) {
  const [bodyRef, size] = useElementSize();
  const [status, setStatus] = useState<"idle" | "ready" | "failed">("idle");
  const [inUse, setInUse] = useState(false);
  const [drawing, setDrawing] = useState(false);
  const [mode, setMode] = useResearchState<ChartMode>("price-chart-mode", "area");
  const [range, setRange] = useResearchState<RangeKey>("price-chart-range", "1Y");
  const [advanced, setAdvanced] = useResearchState("price-chart-advanced", false);
  const narrow = size !== null && size.width < DRAWING_MIN_WIDTH;
  const { timeFrame, interval } = RANGE_VIEW[range];

  useEffect(() => {
    const body = bodyRef.current;
    if (!body) return;
    const observer = new IntersectionObserver((entries) => {
      if (!entries.some((entry) => entry.isIntersecting)) return;
      observer.disconnect();
      import(/* @vite-ignore */ WIDGET_MODULE).then(
        () => setStatus("ready"),
        () => setStatus("failed"),
      );
    });
    observer.observe(body);
    return () => observer.disconnect();
  }, [bodyRef]);

  // Hands the wheel back to the page once the mouse is over anything else.
  useEffect(() => {
    if (!inUse) return;
    const release = (event: PointerEvent) => {
      if (event.target instanceof Node && !bodyRef.current?.contains(event.target)) setInUse(false);
    };
    document.addEventListener("pointerover", release);
    return () => document.removeEventListener("pointerover", release);
  }, [inUse, bodyRef]);

  return (
    <Panel
      title="Price history"
      aside={
        status === "ready" && (
          <>
            {advanced && narrow && (
              <ToolsToggle
                icon={PencilRuler}
                label="Drawing tools"
                pressed={drawing}
                onPressedChange={setDrawing}
              />
            )}
            <ToolsToggle
              icon={SlidersHorizontal}
              label="Advanced tools"
              pressed={advanced}
              onPressedChange={setAdvanced}
            />
          </>
        )
      }
    >
      <div ref={bodyRef} className={cn("flex flex-col gap-2 p-3", className)} style={WIDGET_THEME}>
        {!advanced && status !== "failed" && (
          <PriceChartControls
            mode={mode}
            onModeChange={setMode}
            range={range}
            onRangeChange={setRange}
          />
        )}
        {status === "ready" ? (
          <div className="relative min-h-0 flex-1">
            <tv-advanced-chart
              // The toolbars and a three-year range only take effect when the chart is created.
              key={`${listing}|${advanced}|${range === "3Y"}`}
              symbol={listing}
              interval={interval}
              time-frame={timeFrame}
              chart-type={mode}
              timezone="America/New_York"
              chart-aria-label={`${listing} price history`}
              hide-top-toolbar={!advanced}
              hide-volume={!advanced}
              extended-hours={advanced}
              show-date-ranges={advanced}
              show-popup-button={advanced}
              show-details={advanced}
              show-drawing-toolbar={advanced && (!narrow || drawing)}
            />
            {/* The chart takes the wheel to zoom, so the page could not scroll past it. Touch
                scrolls past by itself and the keyboard reaches the chart directly. */}
            {!inUse && (
              <button
                type="button"
                tabIndex={-1}
                aria-hidden="true"
                onClick={() => setInUse(true)}
                className="group absolute inset-x-0 bottom-7 top-0 flex cursor-pointer items-center justify-center [@media(hover:none)]:hidden"
              >
                <span className="rounded-md border border-border bg-popover px-3 py-1.5 text-xs font-medium text-foreground opacity-0 shadow-md transition-opacity group-hover:opacity-100">
                  Click to use the chart
                </span>
              </button>
            )}
          </div>
        ) : (
          <p className="flex flex-1 items-center justify-center text-sm text-muted-foreground">
            {status === "failed"
              ? "The TradingView chart could not be loaded. A content blocker may be stopping it."
              : "Loading price history…"}
          </p>
        )}
      </div>
    </Panel>
  );
}
