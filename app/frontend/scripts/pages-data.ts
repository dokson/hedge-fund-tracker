import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import Papa from "papaparse";

import { quarterFrame } from "../src/lib/data/analysisCore.ts";
import {
  enrichFilings,
  fundSnapshot,
  latestNQPerPosition,
  parseFilings,
} from "../src/lib/data/disclosures.ts";
import {
  applyRestatements,
  fundMeta,
  latestFilingDates,
  parseHolding,
  portfolioStats,
} from "../src/lib/data/holdings.ts";
import {
  BUCKETS,
  classifyStocks,
  fileNameToFundName,
  frameRow,
  holderBucket,
  stockRow,
  type BookShard,
  type FundBoards,
} from "../src/lib/data/pagesData.ts";
import type { RegisterRow } from "../src/lib/data/registerRow.ts";
import type {
  FundQuarterSnapshot,
  RawDelistedStock,
  QuarterlyHolding,
  RawHedgeFund,
  RawNonQuarterly,
  RawQuarterlyHolding,
  RawSectorHierarchy,
  RawStock,
} from "../src/lib/data/types.ts";
import { parseReportedValue, type QuarterRow } from "../src/lib/entityPages.ts";
import { buildFiledPrices, type FiledRow, type SplitRow } from "../src/lib/filedPrices.ts";
import { latestUsableQuarter, parseQuarters, quarterEndDate } from "../src/lib/quarters.ts";

export function readCsv<T = Record<string, string>>(file: string): T[] {
  const parsed = Papa.parse<T>(readFileSync(file, "utf-8"), { header: true, skipEmptyLines: true });
  if (parsed.errors.length) throw new Error(`${file}: ${parsed.errors[0].message}`);
  return parsed.data;
}

type Books = Map<string, QuarterlyHolding[]>;

/** Shard by a safe symbol prefix, preserving both fund order and multi-CUSIP positions. */
function writeQuarter(dir: string, books: Books, companies: Map<string, string>) {
  mkdirSync(dir, { recursive: true });
  const frame = quarterFrame(books, companies);
  writeFileSync(join(dir, "frame.json"), JSON.stringify(frame.map(frameRow)));
  const shards = new Map<string, BookShard>();
  for (const bucket of BUCKETS) shards.set(bucket, []);
  for (const [fund, holdings] of books) {
    const groups = new Map<string, QuarterlyHolding[]>();
    for (const h of holdings) {
      if (h.cusip === "Total") continue;
      const bucket = holderBucket(h.ticker);
      const positions = groups.get(bucket);
      if (positions) positions.push(h);
      else groups.set(bucket, [h]);
    }
    for (const [bucket, positions] of groups) shards.get(bucket)?.push([fund, positions]);
  }
  for (const [bucket, shard] of shards) {
    writeFileSync(join(dir, `holders-${bucket}.json`), JSON.stringify(shard));
  }
}

/** One pass over the filed books supplies SEO and prices with raw rows and analysis with restated ones. */
export function writePagesData(database: string, output: string, build: string) {
  const dir = join(output, "database", build);
  mkdirSync(dir, { recursive: true });
  const read = <T>(file: string) => readCsv<T>(join(database, file));
  const quarters = parseQuarters(readdirSync(database));
  const files = quarters.map((quarter) => ({
    quarter,
    names: readdirSync(join(database, quarter)).filter((name) => name.endsWith(".csv")),
  }));
  const latest = latestUsableQuarter(
    Object.fromEntries(files.map(({ quarter, names }) => [quarter, names.length])),
  );
  const stocks = classifyStocks(
    read<RawStock>("stocks.csv"),
    read<RawSectorHierarchy>("sector_hierarchy.csv").map((r) => ({
      industry: r.Industry,
      sector: r.Sector,
    })),
  );
  writeFileSync(join(dir, "stocks.json"), JSON.stringify(stocks.map(stockRow)));
  const tickerNames = new Map(stocks.map((s) => [s.ticker, s.company]));
  const register = read<RegisterRow>("filing_anomalies.csv");
  const filed: FiledRow[] = [];
  const rows: QuarterRow[] = [];
  const latestBooks = new Map<string, { quarter: string; holdings: QuarterlyHolding[] }>();
  for (const { quarter, names } of files) {
    const books: Books = new Map();
    for (const name of names) {
      const fund = fileNameToFundName(name.slice(0, -4));
      const raw = readCsv<RawQuarterlyHolding>(join(database, quarter, name));
      for (const r of raw) {
        filed.push({
          quarter,
          fund,
          cusip: r.CUSIP,
          ticker: r.Ticker,
          shares: r.Shares,
          value: r.Value,
        });
        if (quarter === latest) {
          rows.push({
            fund,
            ticker: r.Ticker,
            company: r.Company,
            value: parseReportedValue(r.Value),
            portfolioPct: Number.parseFloat(r["Portfolio%"]) || 0,
            delta: r.Delta,
          });
        }
      }
      const holdings = applyRestatements(raw.map(parseHolding), register, quarter, fund);
      books.set(fund, holdings);
      latestBooks.set(fund, { quarter, holdings });
    }
    writeQuarter(join(dir, quarter), books, tickerNames);
  }
  const filings = parseFilings(read<RawNonQuarterly>("non_quarterly.csv"), stocks);
  const boards: FundBoards = {
    grid: [],
    portfolios: [],
    latestNq: [...latestFilingDates(filings)],
  };
  for (const [fund, { quarter, holdings }] of latestBooks) {
    boards.grid.push([fund, fundMeta(holdings, quarter)]);
    boards.portfolios.push([fund, { ...portfolioStats(holdings), quarter }]);
  }
  writeFileSync(join(dir, "boards.json"), JSON.stringify(boards));
  const positions = latestNQPerPosition(filings);
  const snapshots = new Map<string, FundQuarterSnapshot>();
  const asOf = new Map<string, string>();
  for (const fund of new Set(positions.map((f) => f.fund))) {
    const book = latestBooks.get(fund);
    snapshots.set(fund, fundSnapshot(book?.holdings ?? []));
    if (book) asOf.set(fund, quarterEndDate(book.quarter));
  }
  writeFileSync(
    join(dir, "disclosures.json"),
    JSON.stringify(enrichFilings(positions, snapshots, asOf)),
  );
  if (!latest) return null;
  const prices = buildFiledPrices(
    filed,
    register,
    read<SplitRow>("splits.csv"),
    new Map(
      read<RawDelistedStock>("delisted_stocks.csv").map((r) => [
        r.Ticker,
        r.Reason === "converted" || r.Reason === "redeemed" ? r.Date : "",
      ]),
    ),
  );
  writeFileSync(join(output, "database", "filed_prices.json"), JSON.stringify(prices));
  const funds = read<RawHedgeFund>("hedge_funds.csv").map((r) => ({
    fund: r.Fund,
    manager: r.Manager,
    denomination: r.Denomination,
  }));
  const companies: Record<string, string> = {};
  for (const s of stocks)
    if (s.ticker && s.company && !companies[s.ticker]) companies[s.ticker] = s.company;
  return { quarter: latest, rows, funds, companies };
}
