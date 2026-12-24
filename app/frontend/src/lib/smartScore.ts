import type { StockQuarterAnalysis } from "./data/types";

const HIGH_SCORE = 7.5;
const MID_SCORE = 4.5;

/** The score and its component percentiles for one stock, all derived on the fly. */
export interface SmartScoreView {
  smartScore: number;
  breadth: number | null;
  momentum: number | null;
  conviction: number | null;
}

/**
 * Text color for a 1-10 composite score, shared by the badge and plain table cells.
 */
export function smartScoreToneClass(score: number): string {
  if (score >= HIGH_SCORE) return "text-[hsl(var(--positive))]";
  if (score >= MID_SCORE) return "text-[hsl(var(--warning))]";
  return "text-[hsl(var(--negative))]";
}

/** Chip styling for the same score buckets: the neutral chip, no border. */
export function smartScoreChipClass(score: number): string {
  return `chip ${smartScoreToneClass(score)}`;
}

/**
 * Fill color for a 0-100 percentile bar (Breadth/Momentum/Conviction), on the
 * same high/mid/low buckets as the composite score (thresholds scaled 1-10 → 0-100).
 */
export function percentileBarClass(value: number): string {
  if (value >= HIGH_SCORE * 10) return "bg-[hsl(var(--positive))]";
  if (value >= MID_SCORE * 10) return "bg-[hsl(var(--warning))]";
  return "bg-[hsl(var(--negative))]";
}

/**
 * Percentile ranks (0-100) with pandas `rank(pct=True)` semantics: ties take
 * their average 1-based rank; null entries stay null and don't count in n.
 */
function pctRank(values: (number | null)[]): (number | null)[] {
  const present = values
    .map((v, i) => [v, i] as const)
    .filter((pair): pair is readonly [number, number] => pair[0] !== null);
  const n = present.length;
  const out: (number | null)[] = values.map(() => null);
  const sorted = present.toSorted((a, b) => a[0] - b[0]);
  let i = 0;
  while (i < sorted.length) {
    let j = i;
    while (j + 1 < sorted.length && sorted[j + 1][0] === sorted[i][0]) j++;
    const avgRankPct = ((i + j + 2) / 2 / n) * 100;
    for (let k = i; k <= j; k++) out[sorted[k][1]] = avgRankPct;
    i = j + 1;
  }
  return out;
}

/**
 * Component percentiles + 1-10 composite for a set of quarter-analysis rows: the TypeScript
 * mirror of the Python `score_core` (app/analysis/smart_scores.py, which explains each part),
 * computed on the fly like every other consensus metric. Null for what the score does not rate.
 */
export function smartScoreComponents(rows: StockQuarterAnalysis[]): (SmartScoreView | null)[] {
  const inputs = rows.map((r) => r.scoreInputs);
  const breadth = pctRank(inputs.map((s) => s && s.holders));
  const momentum = pctRank(
    inputs.map((s) => {
      if (!s) return null;
      const net = s.buyers - s.sellers;
      // Same order as net / sqrt(traders), in one division so that equal ratios tie exactly.
      return (net * Math.abs(net)) / (s.buyers + s.sellers || 1);
    }),
  );
  // Whole thousandths: a sum of decimals would break ties by the order of the funds.
  const conviction = pctRank(inputs.map((s) => s && Math.floor(s.weight * 1000 + 0.5)));
  return rows.map((_, i) => {
    const parts = { breadth: breadth[i], momentum: momentum[i], conviction: conviction[i] };
    if (parts.breadth === null || parts.momentum === null || parts.conviction === null) return null;
    const mean = (parts.breadth + parts.momentum + parts.conviction) / 3;
    return { smartScore: Math.round((1 + (9 * mean) / 100) * 10) / 10, ...parts };
  });
}

/**
 * Attach the on-the-fly score and component percentiles to quarter-analysis
 * rows, so every consumer (tabs, tables, stock page) reads the same numbers.
 */
export function withSmartScores<T extends StockQuarterAnalysis>(rows: T[]): T[] {
  const components = smartScoreComponents(rows);
  return rows.map((r, i) => ({
    ...r,
    smartScore: components[i]?.smartScore,
    scoreBreadth: components[i]?.breadth ?? null,
    scoreMomentum: components[i]?.momentum ?? null,
    scoreConviction: components[i]?.conviction ?? null,
  }));
}

/** The fields a stock row needs to be ranked by Smart Score. */
type SmartScored = Pick<
  StockQuarterAnalysis,
  "smartScore" | "scoreBreadth" | "scoreMomentum" | "scoreConviction"
>;

/**
 * Comparator by Smart Score, descending unless told otherwise; what has no score (an ETF, a
 * delisted stock) comes last either way. The score is shown rounded to one decimal, so rows tied
 * on it are ordered by the unrounded composite (the mean of their component percentiles).
 */
export function compareBySmartScore(
  a: SmartScored,
  b: SmartScored,
  dir: "asc" | "desc" = "desc",
): number {
  if (a.smartScore === undefined || b.smartScore === undefined)
    return Number(a.smartScore === undefined) - Number(b.smartScore === undefined);
  const byScore = b.smartScore - a.smartScore || componentsMean(b) - componentsMean(a);
  return dir === "desc" ? byScore : -byScore;
}

/** Mean of the percentiles a stock has, the unrounded form of its composite. */
function componentsMean(r: SmartScored): number {
  const parts = [r.scoreBreadth, r.scoreMomentum, r.scoreConviction].filter(
    (v): v is number => v != null,
  );
  return parts.length ? parts.reduce((s, v) => s + v, 0) / parts.length : 0;
}
