import {
  useEffect,
  useState,
  type ClassAttributes,
  type CSSProperties,
  type HTMLAttributes,
} from "react";
import { Check, PencilRuler } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/Panel";
import { useElementSize } from "@/hooks/useElementSize";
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

/**
 * TradingView's official Advanced Chart widget, for the static build, which has no price
 * backend. Its module is requested only once the panel is scrolled into view; it follows the
 * page's `color-scheme`. Its logo and link are a condition of use: never hide them.
 */
export function TradingViewChart({ listing, className }: { listing: string; className: string }) {
  const [bodyRef, size] = useElementSize();
  const [status, setStatus] = useState<"idle" | "ready" | "failed">("idle");
  const [inUse, setInUse] = useState(false);
  const [drawing, setDrawing] = useState(false);
  const narrow = size !== null && size.width < DRAWING_MIN_WIDTH;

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
        narrow &&
        status === "ready" && (
          <Button
            variant="ghost"
            size="sm"
            aria-pressed={drawing}
            onClick={() => setDrawing(!drawing)}
          >
            {drawing ? (
              <Check className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <PencilRuler className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            Drawing tools
          </Button>
        )
      }
    >
      <div ref={bodyRef} className={cn("relative p-3", className)} style={WIDGET_THEME}>
        {status === "ready" ? (
          <>
            <tv-advanced-chart
              key={listing}
              symbol={listing}
              interval="1D"
              time-frame="12M"
              chart-type="candles"
              timezone="America/New_York"
              chart-aria-label={`${listing} price history`}
              extended-hours
              show-date-ranges
              show-popup-button
              show-details
              show-drawing-toolbar={!narrow || drawing}
            />
            {/* The chart takes the wheel to zoom, so the page could not scroll past it. Touch
                scrolls past by itself and the keyboard reaches the chart directly. */}
            {!inUse && (
              <button
                type="button"
                tabIndex={-1}
                aria-hidden="true"
                onClick={() => setInUse(true)}
                className="group absolute inset-x-3 bottom-10 top-3 flex cursor-pointer items-center justify-center [@media(hover:none)]:hidden"
              >
                <span className="rounded-md border border-border bg-popover px-3 py-1.5 text-xs font-medium text-foreground opacity-0 shadow-md transition-opacity group-hover:opacity-100">
                  Click to use the chart
                </span>
              </button>
            )}
          </>
        ) : (
          <p className="flex h-full items-center justify-center text-sm text-muted-foreground">
            {status === "failed"
              ? "The TradingView chart could not be loaded. A content blocker may be stopping it."
              : "Loading price history…"}
          </p>
        )}
      </div>
    </Panel>
  );
}
