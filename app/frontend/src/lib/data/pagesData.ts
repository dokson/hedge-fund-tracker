/** Wire formats shared by the Pages build and its client. No computed scores are shipped. */
import type { FundMeta, PortfolioStats } from "./holdings.ts";
import type {
  QuarterlyHolding,
  RawStock,
  SectorHierarchyEntry,
  Stock,
  StockQuarterAnalysis,
} from "./types.ts";

export function classifyStocks(raw: RawStock[], hierarchy: SectorHierarchyEntry[]): Stock[] {
  const industryToSector = new Map(hierarchy.map((h) => [h.industry, h.sector]));
  return raw.map((r) => ({
    cusip: r.CUSIP,
    ticker: r.Ticker,
    company: r.Company,
    industry: r.Industry || undefined,
    sector: r.Industry ? industryToSector.get(r.Industry) : undefined,
  }));
}

export function fileNameToFundName(name: string): string {
  return name.replace(/_/g, " ");
}

export interface FundBoards {
  grid: [string, FundMeta][];
  portfolios: [string, PortfolioStats & { quarter: string }][];
  latestNq: [string, string][];
}

export type BookShard = [string, QuarterlyHolding[]][];

/** Never let a symbol become a path (BRK.B, slashes, empty symbols, etc.). */
export const BUCKETS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ_";
export function holderBucket(ticker: string): string {
  return /^[A-Z]/.test(ticker) ? ticker[0] : "_";
}

type CatalogRow = readonly [string, string, string, string | null, string | null];

export function stockRow(s: Stock): CatalogRow {
  return [s.cusip, s.ticker, s.company, s.industry ?? null, s.sector ?? null] as const;
}

export function unpackStocks(rows: CatalogRow[]): Stock[] {
  return rows.map(([cusip, ticker, company, industry, sector]) => {
    if (
      typeof cusip !== "string" ||
      typeof ticker !== "string" ||
      typeof company !== "string" ||
      !(industry === null || typeof industry === "string") ||
      !(sector === null || typeof sector === "string")
    )
      throw new Error("Malformed stock catalog");
    return { cusip, ticker, company, industry: industry ?? undefined, sector: sector ?? undefined };
  });
}

// JSON would coerce infinite ratios and NEW deltas to null.
type Encoded = number | "Infinity" | "-Infinity";
type FrameRow = readonly [
  string,
  string,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  Encoded,
  number,
  number,
  Encoded,
];

function encode(n: number): Encoded {
  if (n === Infinity) return "Infinity";
  if (n === -Infinity) return "-Infinity";
  return n;
}

export function frameRow(r: StockQuarterAnalysis): FrameRow {
  return [
    r.ticker,
    r.company,
    r.totalValue,
    r.totalDeltaValue,
    r.maxPortfolioPct,
    r.avgPortfolioPct,
    r.buyerCount,
    r.sellerCount,
    r.holderCount,
    r.newHolderCount,
    r.closeCount,
    r.highConvictionCount,
    r.netBuyers,
    encode(r.buyerSellerRatio),
    r.ownershipDeltaAvg,
    r.fundConcentrationAvg,
    encode(r.delta),
  ] as const;
}

export function unpackFrame(rows: FrameRow[]): StockQuarterAnalysis[] {
  return rows.map((row) => {
    if (
      !Array.isArray(row) ||
      row.length !== 17 ||
      typeof row[0] !== "string" ||
      typeof row[1] !== "string" ||
      !row.every(
        (v, i) =>
          i < 2 ||
          typeof v === "number" ||
          ((i === 13 || i === 16) && (v === "Infinity" || v === "-Infinity")),
      )
    )
      throw new Error("Malformed quarter frame");
    const [
      ticker,
      company,
      totalValue,
      totalDeltaValue,
      maxPortfolioPct,
      avgPortfolioPct,
      buyerCount,
      sellerCount,
      holderCount,
      newHolderCount,
      closeCount,
      highConvictionCount,
      netBuyers,
      buyerSellerRatio,
      ownershipDeltaAvg,
      fundConcentrationAvg,
      delta,
    ] = row;
    return {
      ticker,
      company,
      totalValue,
      totalDeltaValue,
      maxPortfolioPct,
      avgPortfolioPct,
      buyerCount,
      sellerCount,
      holderCount,
      newHolderCount,
      closeCount,
      highConvictionCount,
      netBuyers,
      buyerSellerRatio: Number(buyerSellerRatio),
      ownershipDeltaAvg,
      fundConcentrationAvg,
      delta: Number(delta),
    };
  });
}
