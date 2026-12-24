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
    listing: r.Listing || undefined,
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

type CatalogRow = readonly [string, string, string, string | null, string | null, string | null];

/** The listing is only its exchange when the symbol after the colon is the ticker itself. */
export function stockRow(s: Stock): CatalogRow {
  const own = `:${s.ticker}`;
  const listing = s.listing?.endsWith(own) ? s.listing.slice(0, -own.length) : s.listing;
  return [s.cusip, s.ticker, s.company, s.industry ?? null, s.sector ?? null, listing ?? null];
}

export function unpackStocks(rows: CatalogRow[]): Stock[] {
  return rows.map(([cusip, ticker, company, industry, sector, listing]) => {
    if (
      typeof cusip !== "string" ||
      typeof ticker !== "string" ||
      typeof company !== "string" ||
      !(industry === null || typeof industry === "string") ||
      !(sector === null || typeof sector === "string") ||
      !(listing === null || typeof listing === "string")
    )
      throw new Error("Malformed stock catalog");
    return {
      cusip,
      ticker,
      company,
      industry: industry ?? undefined,
      sector: sector ?? undefined,
      listing: listing?.includes(":") === false ? `${listing}:${ticker}` : (listing ?? undefined),
    };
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
  readonly [number, number, number, number] | null,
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
    r.scoreInputs && [
      r.scoreInputs.holders,
      r.scoreInputs.buyers,
      r.scoreInputs.sellers,
      r.scoreInputs.weight,
    ],
  ] as const;
}

export function unpackFrame(rows: FrameRow[]): StockQuarterAnalysis[] {
  return rows.map((row) => {
    if (
      !Array.isArray(row) ||
      row.length !== 18 ||
      typeof row[0] !== "string" ||
      typeof row[1] !== "string" ||
      !row.every(
        (v, i) =>
          i < 2 ||
          typeof v === "number" ||
          ((i === 13 || i === 16) && (v === "Infinity" || v === "-Infinity")) ||
          (i === 17 && (v === null || (Array.isArray(v) && v.length === 4))),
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
      inputs,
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
      scoreInputs: inputs && {
        holders: inputs[0],
        buyers: inputs[1],
        sellers: inputs[2],
        weight: inputs[3],
      },
    };
  });
}
