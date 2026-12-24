/**
 * Data-layer barrel: the single import surface for CSV/API reads and the
 * client-side analysis pipeline. Implementation lives in `./data/*` (types,
 * fetch/cache plumbing, per-domain loaders, analysis) — mirroring the Python
 * `app/database` package split — while every consumer keeps importing from
 * `@/lib/dataService`.
 */

export type {
  AIModel,
  EnrichedNQFiling,
  ExcludedHedgeFund,
  FundQuarterSnapshot,
  FundTickerHolding,
  HedgeFund,
  NonQuarterlyFiling,
  NumericStockKey,
  PerformanceData,
  PerfSeries,
  PerfWindow,
  QuarterlyHolding,
  RawHedgeFund,
  RawModel,
  RawNonQuarterly,
  RawPerformanceRow,
  RawQuarterlyHolding,
  RawSectorHierarchy,
  RawStock,
  SectorHierarchyEntry,
  Stock,
  StockQuarterAnalysis,
} from "./data/types";

export type { Quarter } from "./quarters";

export { clearCache, downloadFile, saveFileToDisk } from "./data/fetch";

export { formatPct, formatValue, parseValueString } from "./data/format";

export {
  generateAddFundCSV,
  generateDeleteFundCSVs,
  generateExcludedFundsCSV,
  generateHedgeFundsCSV,
  generateRestoreFundCSVs,
  getExcludedHedgeFunds,
  getHedgeFunds,
} from "./data/funds";

export { getSectorHierarchy, getStocks } from "./data/stocks";
export { getDelistedStocks } from "./data/delisted";

export {
  generateModelsCSV,
  getModels,
  isModelProvider,
  MODEL_PROVIDERS,
  PROVIDER_DISPLAY_NAMES,
  type ModelProvider,
} from "./data/models";

export { aggregateHoldingsByTicker } from "./data/holdings";
export { getFundBoards } from "./data/pagesFetch";
export {
  getAvailableQuarters,
  getFiledPrices,
  getFundAvailableQuarters,
  getFundQuarterlyHoldings,
  getLatestQuarter,
  getQuarterFundList,
} from "./data/quarterData";

export { getPerformance, parsePerformanceRows } from "./data/performance";
export {
  FUND_SERIES_ID,
  getFundPerformance,
  getFundPerformanceRows,
  parseFundPerformance,
} from "./data/fundPerformance";
export type { FundPerformance } from "./data/fundPerformance";

export { enrichNQFiling } from "./data/disclosures";
export { getEnrichedNQFilings, getNonQuarterlyFilings } from "./data/nonQuarterly";

export { aggregateStockLevel } from "./data/analysisCore";
export {
  fetchQuarterAnalysis,
  mergeNonQuarterlyHoldings,
  runFundAnalysis,
  runQuarterAnalysis,
  runStockAnalysis,
} from "./data/analysis";
