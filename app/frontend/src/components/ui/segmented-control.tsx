import * as React from "react";

import { cn } from "@/lib/utils";

export interface SegmentedOption<T extends string = string> {
  value: T;
  label: React.ReactNode;
  /** Tooltip + accessible name — required when `label` is icon-only. */
  title?: string;
}

interface SegmentedControlProps<T extends string> extends Omit<
  React.HTMLAttributes<HTMLDivElement>,
  "onChange"
> {
  value: T;
  onValueChange: (value: T) => void;
  options: readonly SegmentedOption<T>[];
  size?: "sm" | "default";
}

/** A track of segments; the checked one is lifted onto the panel colour. */
export function SegmentedControl<T extends string>({
  value,
  onValueChange,
  options,
  size = "default",
  className,
  ...props
}: SegmentedControlProps<T>) {
  // Radiogroup contract: one tab stop (the checked radio), arrows move and select.
  const onKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    const step =
      event.key === "ArrowRight" || event.key === "ArrowDown"
        ? 1
        : event.key === "ArrowLeft" || event.key === "ArrowUp"
          ? -1
          : 0;
    if (step === 0) return;
    event.preventDefault();
    const index = options.findIndex((opt) => opt.value === value);
    const next = options[(index + step + options.length) % options.length];
    onValueChange(next.value);
    const radios = event.currentTarget.querySelectorAll<HTMLElement>('[role="radio"]');
    radios[options.indexOf(next)]?.focus();
  };

  const hasActive = options.some((opt) => opt.value === value);

  return (
    <div
      role="radiogroup"
      onKeyDown={onKeyDown}
      // The track is exactly a field's height (h-9, h-7 when small on desktop), so it lines up
      // with the search box and selects beside it; the segments stretch inside it.
      className={cn(
        "inline-flex max-w-full items-stretch overflow-x-auto rounded-lg border border-border bg-muted p-0.5",
        size === "sm" ? "h-9 md:h-7" : "h-9",
        className,
      )}
      {...props}
    >
      {options.map((opt, i) => {
        const isActive = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={isActive}
            tabIndex={isActive || (!hasActive && i === 0) ? 0 : -1}
            aria-label={opt.title}
            title={opt.title}
            onClick={() => onValueChange(opt.value)}
            className={cn(
              "whitespace-nowrap rounded-md font-medium transition-colors duration-[120ms] focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring",
              size === "sm" ? "px-3 text-[0.8125rem] md:px-2 md:text-xs" : "px-3 text-sm md:text-[0.8125rem]",
              // The selected segment also carries a gold underline: its lighter fill alone sat
              // at 1.2:1 on the track. Forced colours use Highlight instead, and opt out of the
              // forced palette: it paints a page-coloured plate behind text, which hid the label.
              isActive
                ? "bg-card text-foreground shadow-[inset_0_-2px_0_hsl(var(--gold))] forced-color-adjust-none forced-colors:bg-[Highlight] forced-colors:text-[HighlightText] forced-colors:outline-[HighlightText]"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}
