import { SmartScoreBadge } from "@/components/SmartScoreBadge";
import { Panel } from "@/components/ui/Panel";
import { FaqLink } from "@/components/ui/TextLink";
import { InfoTooltip } from "@/components/ui/InfoTooltip";
import { Skeleton } from "@/components/ui/skeleton";
import type { SmartScoreView } from "@/lib/smartScore";

const COMPONENTS: {
  key: keyof Omit<SmartScoreView, "smartScore">;
  label: string;
  meaning: string;
}[] = [
  { key: "breadth", label: "Breadth", meaning: "Tracked funds that hold the stock" },
  { key: "momentum", label: "Momentum", meaning: "How one-sided fund trading was, not price" },
  { key: "conviction", label: "Conviction", meaning: "Weight in the average tracked fund" },
];

/**
 * Relative institutional screen for one stock, using its quarter-analysis
 * universe. Source data can include non-quarterly updates in the latest
 * quarter. Keeps the single composite score beside the title, component
 * meanings visible, and methodology in the tooltip and FAQ. Renders nothing
 * without a score.
 */
export function SmartScorePanel({
  score,
  quarterLabel,
  loading = false,
}: {
  score: SmartScoreView | undefined;
  quarterLabel?: string;
  /** Draws the panel without its figures, at the same height, until the score arrives. */
  loading?: boolean;
}) {
  if (!score && !loading) return null;

  return (
    <Panel
      title={
        <span className="flex items-center gap-2">
          Smart Score
          <InfoTooltip text="Relative to the selected quarter's analysis universe. Breadth, momentum and conviction combine into a 1–10 score; ties at one decimal follow the unrounded score. Latest-quarter data can include saved non-quarterly disclosures." />
        </span>
      }
      aside={
        score ? (
          <SmartScoreBadge score={score.smartScore} />
        ) : (
          <>
            <Skeleton className="h-4 w-12" />
            <span className="sr-only">Loading Smart Score…</span>
          </>
        )
      }
    >
      <div className="px-3 pb-3" aria-busy={!score}>
        <dl className="grid grid-cols-1 gap-x-6 divide-y divide-border sm:grid-cols-3 sm:divide-y-0">
          {COMPONENTS.map(({ key, label, meaning }) => (
            <div key={key} className="grid grid-cols-[1fr_auto] items-baseline gap-x-3 py-2">
              <dt className="text-sm font-medium leading-5">{label}</dt>
              <dd className="text-sm leading-5 tabular-nums">
                {score ? (
                  <>
                    {score[key] === null ? "—" : Math.round(score[key])}
                    <span className="ml-1 text-xs text-muted-foreground">/100</span>
                  </>
                ) : (
                  <Skeleton className="inline-block h-3 w-10" />
                )}
              </dd>
              <dd className="col-span-2 text-xs leading-4 text-muted-foreground">{meaning}</dd>
            </div>
          ))}
        </dl>
        <p className="border-t border-border pt-2 text-xs leading-4 text-muted-foreground">
          {quarterLabel ? quarterLabel.replace("Q", " Q") : "Selected-quarter"} percentiles, not a
          return forecast. <FaqLink item="what-is-smart-score">Method FAQ</FaqLink>
        </p>
      </div>
    </Panel>
  );
}
