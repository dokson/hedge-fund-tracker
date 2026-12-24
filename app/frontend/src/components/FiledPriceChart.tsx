import { useId, useState } from "react";
import { Area, AreaChart, ReferenceDot, Tooltip, useYAxisScale, XAxis, YAxis } from "recharts";
import { CompanyLogo } from "@/components/CompanyLogo";
import { MeasuredChart } from "@/components/MeasuredChart";
import { PriceChartLoading } from "@/components/PriceChartLoading";
import { Panel } from "@/components/ui/Panel";
import { QueryState } from "@/components/ui/QueryState";
import { useFiledPrices } from "@/hooks/useFiledPrices";
import { quartersBehind } from "@/lib/quarters";
import { NEGATIVE, NEUTRAL, POSITIVE, chartAnimationActive } from "@/lib/seriesColors";
import { toneClass } from "@/lib/tone";
import { cn } from "@/lib/utils";

const AXIS_TICK = { fill: NEUTRAL, fontSize: 12 };
const AXIS_WIDTH = 64;
const TAG_HEIGHT = 20;

/** The time frames quarterly points can fill, in quarters before the last one. */
const FRAMES = [
  { label: "6M", quarters: 2 },
  { label: "1Y", quarters: 4 },
  { label: "All", quarters: Infinity },
] as const;
type Frame = (typeof FRAMES)[number]["label"];

const money = (price: number) => price.toFixed(price > 0 && price < 1 ? 4 : 2);
const quarterLabel = (quarter: string) => quarter.replace("Q", " Q");

function PriceTick({ x, y, value, last }: { x: number; y: number; value: number; last: number }) {
  const tagY = useYAxisScale()?.(last);
  if (tagY !== undefined && Math.abs(y - tagY) < (TAG_HEIGHT + AXIS_TICK.fontSize) / 2) return null;
  return (
    <text {...AXIS_TICK} x={x} y={y} dy="0.35em">
      {money(value)}
    </text>
  );
}

/** The last price as a filled tag on the right axis. */
function PriceTag({
  viewBox,
  price,
  color,
}: {
  viewBox?: { x: number; y: number; width: number; height: number };
  price: number;
  color: string;
}) {
  if (!viewBox) return null;
  const x = viewBox.x + viewBox.width / 2;
  const y = viewBox.y + viewBox.height / 2;
  return (
    <g>
      <rect
        x={x + 6}
        y={y - TAG_HEIGHT / 2}
        width={AXIS_WIDTH - 8}
        height={TAG_HEIGHT}
        rx={2}
        fill={color}
      />
      <text
        x={x + 6 + (AXIS_WIDTH - 8) / 2}
        y={y}
        dy="0.35em"
        textAnchor="middle"
        fontSize={12}
        fontWeight={600}
        fill="hsl(var(--card))"
      >
        {money(price)}
      </text>
    </g>
  );
}

/**
 * The quarter-end prices the funds reported for a stock that left the US exchanges, where a
 * market-data widget would fail or show the ticker's next occupant. Laid out like the
 * TradingView widget it stands in for (`TradingViewChart`), without its brand. Nothing renders
 * for a stock with fewer than two such prices.
 */
export function FiledPriceChart({ ticker, company }: { ticker: string; company: string }) {
  const { data, isPending, isError, error } = useFiledPrices();
  const [frame, setFrame] = useState<Frame>("All");
  const gradientId = useId();

  const all = data?.[ticker]?.map(([quarter, price]) => ({ quarter, price }));
  if (isPending) return <PriceChartLoading />;
  if (isError)
    return <QueryState isError error={error} title="Could not load the reported prices" />;
  if (!all) return null;

  const last = all[all.length - 1];
  const within = (quarters: number) =>
    all.filter((p) => (quartersBehind(p.quarter, last.quarter) ?? 0) <= quarters);
  // A frame with one point draws nothing, one with every point repeats "All".
  const frames = FRAMES.filter(({ label, quarters }) => {
    const count = within(quarters).length;
    return label === "All" || (count > 1 && count < all.length);
  });
  const selected = frames.find((f) => f.label === frame) ?? frames[frames.length - 1];
  const points = within(selected.quarters);
  const first = points[0];
  const change = last.price - first.price;
  const pct = (change / first.price) * 100;
  const color = change < 0 ? NEGATIVE : POSITIVE;
  const sign = change < 0 ? "−" : "+";

  return (
    <Panel title="Price history">
      <div className="flex h-[420px] flex-col p-3">
        <div className="flex items-center gap-3 px-2.5 pt-3">
          <CompanyLogo ticker={ticker} size={48} className="rounded-full" />
          <div className="min-w-0">
            <p className="truncate text-xl font-semibold leading-7">{company}</p>
            <p className="flex items-center gap-2 text-sm">
              <span className="rounded bg-muted px-1.5 font-semibold">{ticker}</span>
              <span aria-hidden="true">•</span>
              <span>13F filings</span>
            </p>
          </div>
        </div>
        <div className="px-2.5 pt-2">
          <p className="text-2xl font-bold tabular-nums">
            {money(last.price)}
            <span className="ml-1 text-xs font-medium">USD</span>
            <span className="ml-2 text-xs font-normal text-muted-foreground">
              at {quarterLabel(last.quarter)} end
            </span>
          </p>
          <p className={cn("text-sm tabular-nums", toneClass(change))}>
            {sign}
            {money(Math.abs(change))} {sign}
            {Math.abs(pct).toFixed(2)}%
            <span className="ml-2 text-xs text-muted-foreground">
              since {quarterLabel(first.quarter)}
            </span>
          </p>
        </div>
        {frames.length > 1 && (
          <div role="group" aria-label="Time range" className="flex gap-1 px-2.5 pt-2">
            {frames.map(({ label }) => (
              <button
                key={label}
                type="button"
                aria-pressed={label === selected.label}
                onClick={() => setFrame(label)}
                className={cn(
                  "touch-target relative rounded-md px-3 py-1.5 text-sm font-semibold hover:bg-muted",
                  label === selected.label &&
                    "bg-muted underline decoration-2 underline-offset-4 forced-colors:border",
                )}
              >
                {label}
              </button>
            ))}
          </div>
        )}
        <div className="min-h-0 flex-1 pt-2">
          <MeasuredChart>
            {({ width, height }) => (
              <AreaChart
                width={width}
                height={height}
                data={points}
                aria-label={`${ticker} quarter-end prices, ${quarterLabel(first.quarter)} to ${quarterLabel(last.quarter)}`}
                margin={{ top: 12, right: 0, left: 10, bottom: 0 }}
              >
                <defs>
                  <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={color} stopOpacity={0.2} />
                    <stop offset="100%" stopColor={color} stopOpacity={0} />
                  </linearGradient>
                </defs>
                <XAxis
                  dataKey="quarter"
                  tickFormatter={quarterLabel}
                  tick={AXIS_TICK}
                  axisLine={false}
                  tickLine={false}
                  interval="preserveStartEnd"
                  padding={{ left: 20 }}
                />
                <YAxis
                  orientation="right"
                  tick={({ x, y, payload }) => (
                    <PriceTick
                      x={Number(x)}
                      y={Number(y)}
                      value={payload.value}
                      last={last.price}
                    />
                  )}
                  axisLine={false}
                  tickLine={false}
                  width={AXIS_WIDTH}
                  domain={["auto", "auto"]}
                />
                <Tooltip
                  labelFormatter={(label) =>
                    typeof label === "string" ? quarterLabel(label) : label
                  }
                  formatter={(value) => [`$${money(Number(value))}`, "Reported price"]}
                  contentStyle={{
                    background: "hsl(var(--popover))",
                    border: "1px solid hsl(var(--border))",
                    fontSize: 12,
                  }}
                />
                <Area
                  type="linear"
                  dataKey="price"
                  stroke={color}
                  strokeWidth={2}
                  fill={`url(#${gradientId})`}
                  isAnimationActive={chartAnimationActive()}
                  animationDuration={400}
                />
                <ReferenceDot
                  x={last.quarter}
                  y={last.price}
                  r={4}
                  fill={color}
                  stroke="none"
                  ifOverflow="visible"
                  label={<PriceTag price={last.price} color={color} />}
                />
              </AreaChart>
            )}
          </MeasuredChart>
        </div>
      </div>
      <details className="px-3 pb-3 text-center text-xs text-muted-foreground">
        <summary className="tap-target cursor-pointer hover:text-foreground">
          Prices reported by the funds in their 13Fs at each quarter end. View the data
        </summary>
        <table className="mt-2 w-full text-left text-sm text-foreground">
          <caption className="sr-only">{ticker} reported price by quarter</caption>
          <thead>
            <tr className="border-b border-border text-xs text-muted-foreground">
              <th scope="col" className="py-2 font-normal">
                Quarter
              </th>
              <th scope="col" className="py-2 text-right font-normal">
                Reported price
              </th>
            </tr>
          </thead>
          <tbody>
            {all.map((p) => (
              <tr key={p.quarter} className="border-b border-border last:border-0">
                <th scope="row" className="py-1.5 font-normal">
                  {quarterLabel(p.quarter)}
                </th>
                <td className="py-1.5 text-right tabular-nums">${money(p.price)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </Panel>
  );
}
