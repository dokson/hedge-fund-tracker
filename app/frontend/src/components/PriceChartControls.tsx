import { Activity, BarChart3 } from "lucide-react";
import { SegmentedControl } from "@/components/ui/segmented-control";

export type ChartMode = "area" | "candles";
export type RangeKey = "YTD" | "1Y" | "3Y" | "5Y" | "MAX";

const MODE_OPTIONS = [
  {
    value: "candles",
    label: <BarChart3 className="h-3.5 w-3.5" />,
    title: "Candlestick chart",
  },
  { value: "area", label: <Activity className="h-3.5 w-3.5" />, title: "Area chart" },
] as const;

const RANGE_OPTIONS = (["YTD", "1Y", "3Y", "5Y", "MAX"] as const).map((key) => ({
  value: key,
  label: <span className="tabular-nums">{key === "MAX" ? "Max" : key}</span>,
}));

/** Chart type and time range, the same on every price chart whatever draws it. */
export function PriceChartControls({
  mode,
  onModeChange,
  range,
  onRangeChange,
}: {
  mode: ChartMode;
  onModeChange: (mode: ChartMode) => void;
  range: RangeKey;
  onRangeChange: (range: RangeKey) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <SegmentedControl
        size="sm"
        aria-label="Chart type"
        value={mode}
        onValueChange={onModeChange}
        options={MODE_OPTIONS}
      />
      <SegmentedControl
        size="sm"
        aria-label="Time range"
        value={range}
        onValueChange={onRangeChange}
        options={RANGE_OPTIONS}
      />
    </div>
  );
}
