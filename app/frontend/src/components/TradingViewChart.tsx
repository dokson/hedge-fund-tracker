import {
  useEffect,
  useRef,
  useState,
  type ClassAttributes,
  type CSSProperties,
  type HTMLAttributes,
} from "react";
import { Panel } from "@/components/ui/Panel";
import { NEGATIVE, NEUTRAL, POSITIVE, tokenAlpha } from "@/lib/seriesColors";

declare module "react" {
  namespace JSX {
    interface IntrinsicElements {
      "tv-symbol-overview-chart": ClassAttributes<HTMLElement> &
        HTMLAttributes<HTMLElement> & {
          symbol: string;
          "time-frame"?: string;
          "chart-aria-label"?: string;
          transparent?: "";
        };
    }
  }
}

const WIDGET_MODULE = "https://widgets.tradingview-widget.com/w/en/tv-symbol-overview-chart.js";

/** TradingView's documented styling tokens, set to the site's own so it reads like our charts. */
const WIDGET_THEME = {
  "--tv-widget-font-family": '"Inter Variable", sans-serif',
  "--tv-widget-text-color": "hsl(var(--foreground))",
  "--tv-widget-price-text-color": "hsl(var(--foreground))",
  "--tv-widget-scales-font-color": NEUTRAL,
  "--tv-widget-positive-color": POSITIVE,
  "--tv-widget-positive-area-top-color": tokenAlpha("positive", 0.2),
  "--tv-widget-positive-area-bottom-color": tokenAlpha("positive", 0),
  "--tv-widget-negative-color": NEGATIVE,
  "--tv-widget-negative-area-top-color": tokenAlpha("negative", 0.2),
  "--tv-widget-negative-area-bottom-color": tokenAlpha("negative", 0),
} as CSSProperties;

/**
 * TradingView's official Symbol Overview widget, for the static build, which has no price
 * backend. Its module is requested only once the panel is scrolled into view; it follows the
 * page's `color-scheme`. Its logo and link are a condition of use: never hide them.
 */
export function TradingViewChart({ ticker }: { ticker: string }) {
  const bodyRef = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<"idle" | "ready" | "failed">("idle");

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
  }, []);

  return (
    <Panel title="Price history">
      <div ref={bodyRef} className="h-[420px] p-3" style={WIDGET_THEME}>
        {status === "ready" ? (
          <tv-symbol-overview-chart
            key={ticker}
            symbol={ticker}
            time-frame="12M"
            chart-aria-label={`${ticker} price history`}
            transparent=""
          />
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
