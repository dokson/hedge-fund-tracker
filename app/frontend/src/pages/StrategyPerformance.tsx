import { useState } from "react";
import { useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { LineChart as LineChartIcon, Check } from "lucide-react";
import EquityCurveChart from "@/components/EquityCurveChart";
import CompositionPanel from "@/components/CompositionPanel";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadingState } from "@/components/ui/LoadingState";
import { QueryState } from "@/components/ui/QueryState";
import { TableFrame } from "@/components/ui/TableFrame";
import { Panel } from "@/components/ui/Panel";
import { PageHeader } from "@/components/ui/PageHeader";
import { FaqLink, MetaLine } from "@/components/ui/TextLink";
import { usePageMeta } from "@/hooks/usePageMeta";
import { PERFORMANCE_PAGE } from "@/lib/pageMeta";
import { canonicalUrl } from "@/lib/seo";
import { BENCHMARK_DASH, seriesColor } from "@/lib/seriesColors";
import { SeriesSwatch } from "@/components/ui/SeriesSwatch";
import { getPerformance, type PerfSeries } from "@/lib/dataService";
import { STRATEGY_BY_ID, perfOrderIndex } from "@/lib/strategies";
import { pctFrac, pp } from "@/lib/performanceFormat";
import { toneClass } from "@/lib/tone";
import { cn } from "@/lib/utils";

const OUTPERFORM = "hsl(var(--positive))";
const UNDERPERFORM = "hsl(var(--negative))";

/** ISO date → "May 15, 2025"; empty string falls through. */
const longDate = (iso: string) =>
  iso
    ? new Date(`${iso}T00:00:00`).toLocaleDateString("en-US", {
        day: "numeric",
        month: "long",
        year: "numeric",
      })
    : "";

/**
 * One legend row per series. The strategy rows are the series toggle
 * (`aria-pressed`); the benchmark row is read-only, it is always on the chart.
 */
function LegendRow({
  series,
  active,
  onToggle,
}: {
  series: PerfSeries;
  active: boolean;
  onToggle?: () => void;
}) {
  const def = STRATEGY_BY_ID[series.id];
  const swatch =
    series.type === "benchmark" ? (
      <SeriesSwatch color={seriesColor(series.id)} dash={BENCHMARK_DASH[series.id]} />
    ) : (
      <SeriesSwatch color={seriesColor(series.id)} className="h-2.5 w-2.5" />
    );
  const name = (
    <span className="inline-flex items-center gap-2 min-w-0">
      {swatch}
      <span className="truncate">{series.label}</span>
    </span>
  );
  return (
    <tr
      // The whole row is the click target. The single focusable control stays
      // the button below; ignore its click here to avoid toggling twice.
      onClick={
        onToggle
          ? (event) => {
              if ((event.target as HTMLElement).closest("button, a")) return;
              onToggle();
            }
          : undefined
      }
      // No fading of the other rows: they stay clickable, and at 50% their text fell to 2.2:1.
      // The focused row is marked by its wash and the check in its toggle.
      className={cn(
        "data-table-row",
        active && "bg-muted/60",
        onToggle && "cursor-pointer hover:bg-muted/60",
      )}
    >
      <td className="py-1 pl-3 pr-2 text-left">
        {onToggle ? (
          <Tooltip>
            <TooltipTrigger asChild>
              <button
                type="button"
                aria-pressed={active}
                onClick={onToggle}
                className={cn(
                  "inline-flex items-center gap-2 h-8 max-w-full text-left hover:text-foreground",
                  active ? "text-foreground font-medium" : "text-muted-foreground",
                )}
              >
                {name}
                <Check
                  aria-hidden="true"
                  className={cn("h-3.5 w-3.5 shrink-0", !active && "opacity-0")}
                />
              </button>
            </TooltipTrigger>
            {def && (
              <TooltipContent className="max-w-[17.5rem] text-xs font-normal leading-relaxed">
                {def.description}
                {def.note && <span className="mt-1.5 block text-muted-foreground">{def.note}</span>}
              </TooltipContent>
            )}
          </Tooltip>
        ) : (
          <span className="inline-flex items-center h-8 text-muted-foreground">{name}</span>
        )}
      </td>
      <td className={cn("py-1 px-2 text-right whitespace-nowrap", toneClass(series.cumReturn))}>
        {pctFrac(series.cumReturn)}
      </td>
      <td
        className={cn(
          "py-1 px-2 text-right whitespace-nowrap",
          series.excessPp == null ? "text-muted-foreground" : toneClass(series.excessPp),
        )}
      >
        {series.excessPp == null ? "—" : pp(series.excessPp)}
      </td>
      <td className="py-1 px-2 text-right text-muted-foreground hidden sm:table-cell">
        {(series.volatility * 100).toFixed(1)}%
      </td>
      <td className="py-1 pl-2 pr-3 text-right text-muted-foreground hidden sm:table-cell">
        {series.type === "benchmark" ? "—" : `${series.beats}/${series.total}`}
      </td>
    </tr>
  );
}

export default function StrategyPerformance() {
  usePageMeta({
    title: PERFORMANCE_PAGE.title,
    description: PERFORMANCE_PAGE.description,
    canonical: canonicalUrl(PERFORMANCE_PAGE.path),
  });

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["performance"],
    queryFn: getPerformance,
    staleTime: 10 * 60 * 1000,
  });

  // A single focused strategy isolates it against the benchmark; null = show all.
  // Deep-linkable from QuarterlyTrends via ?strategy=<id> (e.g. performanceFor()).
  const [searchParams] = useSearchParams();
  const [focused, setFocused] = useState<string | null>(() => {
    const id = searchParams.get("strategy");
    return id && STRATEGY_BY_ID[id] ? id : null;
  });

  const series = data?.series ?? [];
  const strategies = series
    .filter((s) => s.type === "strategy")
    .sort((a, b) => perfOrderIndex(a.id) - perfOrderIndex(b.id));
  // The S&P 500 is listed last, just above the excess measured against it.
  const benchmarks = series
    .filter((s) => s.type === "benchmark")
    .sort((a, b) => Number(a.id === "SPY") - Number(b.id === "SPY"));
  // Excess and the shaded band are measured against the S&P 500.
  const benchmark = benchmarks.find((s) => s.id === "SPY") ?? benchmarks[0];
  const focusedSeries = focused ? series.find((s) => s.id === focused) : undefined;

  const visible = focusedSeries ? [focusedSeries, ...benchmarks] : series;
  const band =
    focusedSeries && benchmark
      ? {
          baseId: benchmark.id,
          topId: focusedSeries.id,
          color: (focusedSeries.excessPp ?? 0) >= 0 ? OUTPERFORM : UNDERPERFORM,
        }
      : undefined;

  const startDate = data?.startDate ?? "";
  const windows = data?.quarters?.length ?? 0;
  const lastQuarter = data?.quarters.at(-1) ?? "";

  return (
    <div className="space-y-6 max-w-screen-2xl">
      <PageHeader
        title="Strategy Performance"
        icon={LineChartIcon}
        description="A descriptive backtest of each consensus screen, rebalanced quarterly and held to the next window, against the S&P 500 and the Nasdaq-100."
      />

      {isError ? (
        <QueryState isError error={error} title="Could not load performance data" />
      ) : isLoading ? (
        <LoadingState message="Loading performance…" />
      ) : series.length === 0 ? (
        <EmptyState
          padding="sm"
          title="No consolidated windows yet. A window appears once a quarter has fully elapsed since filing."
        />
      ) : (
        <>
          <MetaLine className="-mt-3 block leading-5">
            <span className="font-medium text-foreground">
              {longDate(startDate)} to the {lastQuarter} exit, {windows} completed window
              {windows === 1 ? "" : "s"}.
            </span>{" "}
            A tiny, single-regime sample, using a fund roster preselected on past performance; it
            describes this window and does not establish an investing edge.{" "}
            <FaqLink item="how-strategy-performance-is-backtested">
              Backtest method &amp; limits
            </FaqLink>
          </MetaLine>
          {/* Mobile keeps the plot and its compact controls together, before the detail table. */}
          <div className="grid items-stretch gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <Panel title="Series" spaced className="order-2 flex h-full flex-col md:order-1">
              <TableFrame label="Strategy legend and series toggle">
                <table className="w-full text-sm" aria-label="Strategy legend and series toggle">
                  <thead>
                    <tr className="text-xs">
                      <th scope="col" className="text-left py-1 pl-3 pr-2">
                        Strategy
                      </th>
                      <th scope="col" className="text-right py-1 px-2">
                        Return
                      </th>
                      <th scope="col" className="text-right py-1 px-2">
                        vs S&amp;P (pp)
                      </th>
                      <th scope="col" className="text-right py-1 px-2 hidden sm:table-cell">
                        Vol (qtr)
                      </th>
                      <th scope="col" className="text-right py-1 pl-2 pr-3 hidden sm:table-cell">
                        Beats
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {strategies.map((s) => (
                      <LegendRow
                        key={s.id}
                        series={s}
                        active={focused === s.id}
                        onToggle={() => setFocused((prev) => (prev === s.id ? null : s.id))}
                      />
                    ))}
                    {benchmarks.map((b) => (
                      <LegendRow key={b.id} series={b} active={false} />
                    ))}
                  </tbody>
                </table>
              </TableFrame>
              <p className="px-3 pt-2 text-xs text-muted-foreground">
                Excess is in percentage points (pp). Volatility is the variation in quarterly
                returns, not annualized. Beats counts windows ahead of the S&amp;P 500.
              </p>
              <p className="px-3 pb-3 pt-2 text-xs text-muted-foreground">
                {focusedSeries ? (
                  <>
                    Showing {focusedSeries.label} against the S&amp;P 500 and the Nasdaq-100.{" "}
                    <button
                      type="button"
                      onClick={() => setFocused(null)}
                      className="inline-flex h-7 items-center rounded-md px-2 text-xs font-medium text-primary-text hover:bg-muted"
                    >
                      Show all
                    </button>
                  </>
                ) : (
                  "Select a strategy to isolate it against the benchmarks and see its holdings."
                )}
              </p>
            </Panel>

            <Panel
              title="Cumulative return"
              spaced
              className="order-1 flex h-full flex-col md:order-2"
              aside={<span className="hidden md:block">Hover to compare</span>}
            >
              <div className="flex-1 min-h-0 p-3 pt-0">
                <EquityCurveChart
                  series={visible}
                  quarters={data?.quarters ?? []}
                  originLabel={data?.startQuarter}
                  band={band}
                  endLabels
                  className="h-[260px] min-h-[260px] md:h-full md:min-h-[340px]"
                />
              </div>
              <div
                role="group"
                aria-label="Chart series"
                className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 pb-3 md:hidden"
              >
                {strategies.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    aria-pressed={focused === s.id}
                    onClick={() => setFocused((prev) => (prev === s.id ? null : s.id))}
                    className={cn(
                      "inline-flex min-h-8 items-center gap-1.5 rounded-sm text-xs hover:text-foreground",
                      focused === s.id
                        ? "font-semibold text-foreground underline underline-offset-4"
                        : "text-muted-foreground",
                    )}
                  >
                    <SeriesSwatch color={seriesColor(s.id)} />
                    {s.label}
                  </button>
                ))}
                {benchmarks.map((b) => (
                  <span
                    key={b.id}
                    className="inline-flex min-h-8 items-center gap-1.5 text-xs text-muted-foreground"
                  >
                    <SeriesSwatch color={seriesColor(b.id)} dash={BENCHMARK_DASH[b.id]} />
                    {b.label}
                  </span>
                ))}
              </div>
            </Panel>
          </div>

          {/* The isolated strategy's comparison follows the chart; sample limits stay above it. */}
          <p className="status-line border-t border-border pt-3 text-muted-foreground">
            {focusedSeries && focusedSeries.excessPp != null ? (
              <>
                <span className="text-foreground">{focusedSeries.label}</span>{" "}
                <span className={toneClass(focusedSeries.excessPp)}>
                  {pp(focusedSeries.excessPp)}
                </span>{" "}
                vs the S&amp;P 500 ({pctFrac(focusedSeries.cumReturn)} against{" "}
                {benchmark ? pctFrac(benchmark.cumReturn) : "—"}).
              </>
            ) : (
              <>
                All strategies shown against the S&amp;P 500 (grey dashes) and the Nasdaq-100 (amber
                dash-dot).
              </>
            )}
          </p>

          {focusedSeries && <CompositionPanel strategyId={focusedSeries.id} />}
        </>
      )}
    </div>
  );
}
