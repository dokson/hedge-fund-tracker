import { memo, useCallback, useDeferredValue, useMemo, useRef, type ComponentProps } from "react";
import { ChangeChip } from "@/components/ui/ChangeChip";
import { useParams, useNavigate, Link } from "react-router";
import {
  comparisonBasis,
  filingFreshness,
  isQuarter,
  quartersBehind,
  type FilingFreshness,
} from "@/lib/quarters";
import { Breadcrumb } from "@/components/ui/Breadcrumb";
import { PageEnd } from "@/components/PageEnd";
import { useBack } from "@/hooks/useBack";
import { skipToken, useQuery } from "@tanstack/react-query";
import {
  getHedgeFunds,
  getFundBoards,
  getStocks,
  getFundQuarterlyHoldings,
  getFundAvailableQuarters,
  parseValueString,
  formatValue,
  aggregateHoldingsByTicker,
  getNonQuarterlyFilings,
  type HedgeFund,
  type QuarterlyHolding,
} from "@/lib/dataService";
import { useAvailableQuarters } from "@/hooks/useAvailableQuarters";
import { useSortState } from "@/hooks/useSortState";
import { useResearchState } from "@/hooks/useResearchState";
import { useElementSize } from "@/hooks/useElementSize";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { TickerLink, CompanyLink, formatFundName } from "@/components/EntityLinks";
import { FundLogo } from "@/components/FundLogo";
import { Delta } from "@/components/Delta";
import { cn, toInitCap, matchesQuery } from "@/lib/utils";
import { fundPath, stockPath, ROUTES } from "@/lib/routes";
import { canonicalUrl } from "@/lib/seo";
import { usePageMeta, pageTitle } from "@/hooks/usePageMeta";
import { FUNDS_PAGE } from "@/lib/pageMeta";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { SearchInput } from "@/components/ui/SearchInput";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadingState } from "@/components/ui/LoadingState";
import { ResponsiveTable } from "@/components/ui/ResponsiveTable";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";
import { Stat, StatGrid } from "@/components/ui/Stat";
import { StatusChip } from "@/components/ui/StatusChip";
import { LogoPlate } from "@/components/LogoPlate";
import type { Tone } from "@/lib/tone";
import { toneClass } from "@/lib/tone";
import { pctFrac, pp } from "@/lib/performanceFormat";
import { fundMeta, latestFilingDates, portfolioStats, type FundMeta } from "@/lib/data/holdings";
import { IS_GH_PAGES_MODE } from "@/lib/config";
import { QueryState } from "@/components/ui/QueryState";
import { useFundRanking } from "@/hooks/useFundRanking";
import { QuarterMoves } from "@/components/QuarterMoves";
import type { MoveFilter } from "@/lib/moves";
import { ColumnHeader } from "@/components/ui/ColumnHeader";
import { CardSortBar } from "@/components/ui/CardSortBar";
import FundPerformancePanel from "@/components/FundPerformancePanel";
import { HoldingsTreemap } from "@/components/HoldingsTreemap";

import { ArrowLeft, Wallet, Star, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { MetaLine, MetaSep } from "@/components/ui/TextLink";
import { useStarred } from "@/hooks/useStarred";
import { StarButton } from "@/components/StarButton";

const MOVE_LABEL: Record<MoveFilter, string> = {
  new: "New positions",
  increased: "Added to",
  decreased: "Trimmed",
  closed: "Sold out",
};

/** Defer only sections outside the initial viewport. */
function deferBelowViewport(element: HTMLDivElement | null) {
  if (element && element.getBoundingClientRect().top >= window.innerHeight) {
    element.classList.add("defer-render");
  }
}

// ────────────────────────── Fund Grid ──────────────────────────

const FRESHNESS_TONE: Record<FilingFreshness, Tone> = {
  current: "positive",
  late: "warning",
  stale: "negative",
};

/**
 * Last filed quarter as a pill: green on the board's quarter (or past it), yellow up to two
 * quarters behind, red beyond that.
 */
function LastFiling({
  quarter,
  boardQuarter,
}: {
  quarter: string | null;
  boardQuarter: string | null;
}) {
  if (!quarter) return <span className="text-muted-foreground">No 13F</span>;
  const label = quarter.replace("Q", " Q");
  const freshness = filingFreshness(quarter, boardQuarter);
  if (!freshness) {
    return (
      <span className="text-muted-foreground" title="Latest quarter this fund has filed">
        {label}
      </span>
    );
  }
  const behind = quartersBehind(quarter, boardQuarter) ?? 0;
  const title =
    freshness === "current"
      ? "This fund has filed the most recent quarter"
      : `${behind} quarter${behind === 1 ? "" : "s"} behind the most recent quarter`;
  return (
    <StatusChip tone={FRESHNESS_TONE[freshness]} title={title}>
      Filed {label}
    </StatusChip>
  );
}

/**
 * The fund roster as one dense board: a table from `md` up, frame rows below.
 * The same list serves every tab; `withRank` adds the AUM position.
 */
const FundList = memo(function FundList({
  list,
  metaMap,
  overallLatestQuarter,
  withRank,
  isStarred,
  onToggleStar,
}: {
  list: HedgeFund[];
  metaMap: Map<string, FundMeta>;
  overallLatestQuarter: string | null;
  withRank: boolean;
  isStarred: (fund: string) => boolean;
  onToggleStar: (fund: string) => void;
}) {
  if (list.length === 0) {
    return <EmptyState padding="sm" className="mt-4" title="No funds match your search." />;
  }

  return (
    <ResponsiveTable
      singleLayout
      label="Tracked funds"
      className="mt-4"
      tableClassName="surface"
      cards={
        <ol className="border-t border-border" aria-label="Tracked funds">
          {list.map((fund, i) => {
            const meta = metaMap.get(fund.fund);
            return (
              <li
                key={fund.cik}
                className="border-b border-border/60 py-3 grid grid-cols-[2rem_minmax(0,1fr)_2rem] items-start gap-x-3 gap-y-1"
              >
                <LogoPlate>
                  <FundLogo fundName={fund.fund} fund={fund} size={24} />
                </LogoPlate>
                <div className="min-w-0">
                  <div className="flex items-start gap-2">
                    {withRank && (
                      <span className="text-xs text-muted-foreground shrink-0">{i + 1}</span>
                    )}
                    <Link
                      to={fundPath(fund.fund)}
                      className="fund-link line-clamp-2 whitespace-normal leading-5"
                    >
                      {fund.denomination}
                    </Link>
                  </div>
                </div>
                <StarButton
                  active={isStarred(fund.fund)}
                  subject={fund.fund}
                  onClick={() => onToggleStar(fund.fund)}
                  size={16}
                  className="h-8 w-8 m-0 shrink-0"
                />
                <div className="col-start-2 col-span-2 min-w-0">
                  <p className="text-xs leading-4 text-muted-foreground">{fund.manager}</p>
                  <p className="text-xs mt-1 flex flex-wrap gap-x-3 gap-y-1">
                    <span>
                      <span className="text-muted-foreground">Holdings </span>
                      {meta ? meta.holdings : "…"}
                    </span>
                    <span>
                      <span className="text-muted-foreground">Value </span>
                      {meta ? formatValue(meta.aum) : "…"}
                    </span>
                    <span>
                      <LastFiling
                        quarter={meta?.latestQuarter ?? null}
                        boardQuarter={overallLatestQuarter}
                      />
                    </span>
                  </p>
                </div>
              </li>
            );
          })}
        </ol>
      }
      table={
        <table className="w-full text-sm" aria-label="Tracked funds">
          <thead>
            <tr className="text-xs">
              <th scope="col" className="px-3 py-2 w-10">
                <span className="sr-only">Starred</span>
              </th>
              {withRank && (
                <th scope="col" className="text-right px-3 py-2 w-12">
                  #
                </th>
              )}
              <th scope="col" className="text-left px-3 py-2">
                Fund
              </th>
              <th scope="col" className="text-left px-3 py-2">
                Manager
              </th>
              <th scope="col" className="text-right px-3 py-2">
                Holdings
              </th>
              <th scope="col" className="text-right px-3 py-2">
                Portfolio value
              </th>
              <th scope="col" className="text-right px-3 py-2">
                Last filing
              </th>
            </tr>
          </thead>
          <tbody>
            {list.map((fund, i) => {
              const meta = metaMap.get(fund.fund);
              return (
                <tr key={fund.cik} className="data-table-row">
                  <td className="px-3 py-1">
                    <StarButton
                      active={isStarred(fund.fund)}
                      subject={fund.fund}
                      onClick={() => onToggleStar(fund.fund)}
                      size={16}
                      className="h-8 w-8 m-0"
                    />
                  </td>
                  {withRank && (
                    <td className="px-3 py-1 text-right text-xs text-muted-foreground">{i + 1}</td>
                  )}
                  <td className="px-3 py-1">
                    <span className="inline-flex items-center gap-3 min-w-0 max-w-full">
                      <LogoPlate>
                        <FundLogo fundName={fund.fund} fund={fund} size={24} />
                      </LogoPlate>
                      <Link to={fundPath(fund.fund)} className="fund-link truncate">
                        {fund.denomination}
                      </Link>
                    </span>
                  </td>
                  <td className="px-3 py-1 text-muted-foreground">
                    <span className="block truncate max-w-[24ch] xl:max-w-none">
                      {fund.manager}
                    </span>
                  </td>
                  <td className="px-3 py-1 text-right">{meta ? meta.holdings : "…"}</td>
                  <td className="px-3 py-1 text-right">{meta ? formatValue(meta.aum) : "…"}</td>
                  <td className="px-3 py-1 text-right">
                    <LastFiling
                      quarter={meta?.latestQuarter ?? null}
                      boardQuarter={overallLatestQuarter}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      }
    />
  );
});

function FundGrid() {
  usePageMeta({
    title: FUNDS_PAGE.title,
    description: FUNDS_PAGE.description,
    canonical: canonicalUrl(FUNDS_PAGE.path),
  });

  const [search, setSearch] = useResearchState("funds:search", "");
  const { starred, toggle: toggleStar, isStarred } = useStarred("fund");
  const [tab, setTab] = useResearchState<"starred" | "updated" | "alphabetical" | "byvalue">(
    "funds:tab",
    () => (starred.size > 0 ? "starred" : "updated"),
  );
  // The tab answers at once; its list of every fund follows in an interruptible render.
  const order = useDeferredValue(tab);

  const { data: funds = [], isLoading } = useQuery({
    queryKey: ["hedgeFunds"],
    queryFn: getHedgeFunds,
  });
  const { latestQuarter: overallLatestQuarter } = useAvailableQuarters();

  // Load AUM + latest filed quarter for each fund (single sweep, cached).
  const {
    data: fundMetaMap = new Map<string, FundMeta>(),
    error: bookError,
    isLoading: booksLoading,
  } = useQuery({
    queryKey: ["fundMetaMap", funds.length],
    queryFn: async () => {
      if (IS_GH_PAGES_MODE) return (await getFundBoards()).grid;
      const metaMap = new Map<string, FundMeta>();
      await Promise.all(
        funds.map(async (fund) => {
          try {
            const quarters = await getFundAvailableQuarters(fund.fund);
            if (quarters.length === 0) return;
            const latest = quarters[quarters.length - 1];
            const holdings = await getFundQuarterlyHoldings(latest, fund.fund);
            metaMap.set(fund.fund, fundMeta(holdings, latest));
          } catch {
            /* skip */
          }
        }),
      );
      return metaMap;
    },
    enabled: funds.length > 0,
  });

  // Latest non-quarterly filing date per fund: day-level tiebreaker for the
  // Last Updated ordering (a 13D/G or Form 4 is fresher evidence than a 13F).
  const {
    data: nqLatestByFund = new Map<string, string>(),
    error: datesError,
    isLoading: datesLoading,
  } = useQuery({
    queryKey: ["nqLatestByFund"],
    queryFn: async () => {
      if (IS_GH_PAGES_MODE) return (await getFundBoards()).latestNq;
      return latestFilingDates(await getNonQuarterlyFilings());
    },
    staleTime: 10 * 60 * 1000,
  });

  const starredFunds = useMemo(() => {
    return funds
      .filter((f) => starred.has(f.fund))
      .sort((a, b) => a.denomination.localeCompare(b.denomination));
  }, [funds, starred]);

  const filtered = useMemo(() => {
    // Primary key: the latest filed quarter (what the card's chip shows), so
    // every current-quarter filer leads. Non-quarterly recency only breaks
    // ties within the same quarter.
    const lastUpdatedOf = (fund: HedgeFund): string => {
      const quarter = fundMetaMap.get(fund.fund)?.latestQuarter ?? "";
      const nq = nqLatestByFund.get(fund.fund) ?? "";
      return quarter + "|" + nq;
    };
    let list = funds;
    if (search) {
      list = list.filter((f) => matchesQuery(search, f.fund, f.manager, f.denomination));
    }
    if (order === "byvalue") {
      list = list.toSorted(
        (a, b) => (fundMetaMap.get(b.fund)?.aum || 0) - (fundMetaMap.get(a.fund)?.aum || 0),
      );
    } else if (order === "updated") {
      list = list.toSorted(
        (a, b) =>
          lastUpdatedOf(b).localeCompare(lastUpdatedOf(a)) ||
          a.denomination.localeCompare(b.denomination),
      );
    } else {
      list = list.toSorted((a, b) => a.denomination.localeCompare(b.denomination));
    }
    return list;
  }, [funds, search, order, fundMetaMap, nqLatestByFund]);

  if (bookError || datesError) {
    return (
      <QueryState isError error={bookError ?? datesError} title="Could not load fund summaries" />
    );
  }

  const renderList = (list: HedgeFund[], withRank = false) => (
    <FundList
      list={list}
      metaMap={fundMetaMap}
      overallLatestQuarter={overallLatestQuarter ?? null}
      withRank={withRank}
      isStarred={isStarred}
      onToggleStar={toggleStar}
    />
  );

  return (
    <div className="space-y-6 max-w-screen-2xl">
      <PageHeader
        title="Hedge Fund Portfolios"
        icon={Wallet}
        description={
          <>
            {funds.length} tracked institutional investors. The Filed pill is green for a fund that
            has filed{" "}
            {overallLatestQuarter ? overallLatestQuarter.replace("Q", " Q") : "the latest quarter"},
            yellow up to two quarters behind, red beyond that.
          </>
        }
      />

      <Tabs value={tab} onValueChange={(v) => setTab(v as typeof tab)}>
        <div className="flex flex-wrap items-center gap-3">
          <div className="max-w-full overflow-x-auto">
            <TabsList aria-label="Sort funds">
              {starred.size > 0 && (
                <TabsTrigger value="starred" className="gap-1.5">
                  <Star className="h-3.5 w-3.5" fill="currentColor" aria-hidden="true" /> Starred
                  <span className="text-[0.6875rem]">({starred.size})</span>
                </TabsTrigger>
              )}
              <TabsTrigger value="updated">Last Updated</TabsTrigger>
              <TabsTrigger value="alphabetical">Alphabetical</TabsTrigger>
              <TabsTrigger value="byvalue">AUM</TabsTrigger>
            </TabsList>
          </div>
          <SearchInput
            label="Search fund or manager"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            wrapperClassName="w-full sm:w-72"
          />
        </div>

        {/* One panel that follows the tab: the orders list the same funds, so React moves their
            rows instead of rebuilding every one, logo included. */}
        <TabsContent value={tab}>
          {order === "starred" && starredFunds.length === 0 ? (
            <EmptyState
              className="mt-4"
              icon={Star}
              title="No starred funds yet."
              description="Click the ★ icon on any fund to add it here."
            />
          ) : isLoading ||
            // These orders come from the filed books: a list shown before them would reshuffle
            // under the reader.
            (order === "updated" && (booksLoading || datesLoading)) ||
            (order === "byvalue" && booksLoading) ? (
            <LoadingState message="Loading funds…" />
          ) : (
            renderList(order === "starred" ? starredFunds : filtered, order === "byvalue")
          )}
        </TabsContent>
      </Tabs>
    </div>
  );
}

// ────────────────────────── Helpers ──────────────────────────

type SortKey = "portfolioPct" | "value" | "shares" | "deltaShares" | "delta";

// ────────────────────────── Fund Detail ──────────────────────────

/**
 * Renders the Δ cell for a single holding row. Top-level component instead of
 * an inline IIFE so it can be optimised by React Compiler.
 */
function HoldingDeltaCell({
  isNew,
  isClosed,
  deltaPct,
  deltaValueRaw,
}: {
  isNew: boolean;
  isClosed: boolean;
  deltaPct: number;
  deltaValueRaw: string;
}) {
  const deltaValueNum = parseValueString(deltaValueRaw);
  const deltaValue =
    deltaValueNum !== 0 ? (
      <div className="mt-0.5 flex justify-end">
        <Delta value={deltaValueNum} mode="currency" size="sm" />
      </div>
    ) : null;

  if (isNew) {
    return (
      <>
        <ChangeChip change="NEW" />
        {deltaValue}
      </>
    );
  }
  if (isClosed) {
    return (
      <>
        <ChangeChip change="CLOSE" />
        {deltaValue}
      </>
    );
  }
  if (deltaPct === 0) {
    return <ChangeChip change="NO CHANGE" />;
  }
  return (
    <div className="flex flex-col items-end gap-0.5">
      <Delta value={deltaPct} mode="percent" />
      {deltaValue}
    </div>
  );
}

/**
 * Mobile row for a single holding. The desktop holdings table is hidden below
 * `md` and replaced by a list of these frame rows: ticker + portfolio weight
 * on the headline, company beneath, value and Δ as a two-up footer.
 */
function HoldingCard({ h, rank }: { h: QuarterlyHolding; rank: number }) {
  const isNew = h.delta === "NEW";
  const isClosed = h.delta === "CLOSE";
  const deltaParsed = isNew || isClosed ? 0 : parseFloat(h.delta) || 0;
  return (
    <li className="border-b border-border/60 py-2">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 min-w-0">
          <span className="text-xs text-muted-foreground shrink-0 w-[3ch] text-right">{rank}</span>
          <TickerLink ticker={h.ticker} />
        </div>
        <span className="text-sm font-medium shrink-0">{h.portfolioPct.toFixed(1)}%</span>
      </div>
      <div className="mt-1 pl-[calc(3ch+0.5rem)]">
        <CompanyLink ticker={h.ticker} company={toInitCap(h.company)} showStar />
      </div>
      <dl className="mt-1 pl-[calc(3ch+0.5rem)] flex flex-wrap items-start justify-between gap-3 text-sm">
        <div>
          <dt className="metric-label !text-[0.6875rem]">Value</dt>
          <dd>{h.value}</dd>
        </div>
        <div className="text-right">
          <dt className="metric-label !text-[0.6875rem]">Δ</dt>
          <dd>
            <HoldingDeltaCell
              isNew={isNew}
              isClosed={isClosed}
              deltaPct={deltaParsed}
              deltaValueRaw={h.deltaValue}
            />
          </dd>
        </div>
      </dl>
    </li>
  );
}

const NO_HOLDINGS: QuarterlyHolding[] = [];

type FundMapData = ComponentProps<typeof HoldingsTreemap>["data"];

function FundMaps({
  holdings,
  sectors,
  activeSector,
  onTickerClick,
  onSectorClick,
  className,
}: {
  holdings: FundMapData;
  sectors: FundMapData;
  activeSector: string;
  onTickerClick: (ticker: string) => void;
  onSectorClick: (sector: string) => void;
  className?: string;
}) {
  const [containerRef, size] = useElementSize();
  const [map, setMap] = useResearchState<"holdings" | "sectors">("holdings:map", "holdings");
  // Two 240px plotting areas, 24px panel padding each, borders and a 16px gap.
  const tabbed = sectors.length > 0 && (!size || size.width < 548);
  const holdingsMap = (
    <HoldingsTreemap data={holdings} onClickTicker={onTickerClick} displayMode="pct" />
  );
  const sectorMap = (
    <HoldingsTreemap
      data={sectors}
      onClickTicker={onSectorClick}
      displayMode="pct"
      activeName={activeSector === "all" ? null : activeSector}
    />
  );
  const holdingsTitle = (
    <>
      Holdings map
      {activeSector !== "all" && (
        <span className="font-normal text-muted-foreground"> · {activeSector}</span>
      )}
    </>
  );

  return (
    <div ref={containerRef} className={cn("min-w-0", className)}>
      {tabbed ? (
        <Panel>
          <Tabs value={map} onValueChange={(value) => setMap(value as typeof map)}>
            <div className="px-3 pt-2">
              <TabsList aria-label="Portfolio maps" className="w-full">
                <TabsTrigger value="holdings">Holdings</TabsTrigger>
                <TabsTrigger value="sectors">Sectors</TabsTrigger>
              </TabsList>
            </div>
            <TabsContent value="holdings" className="mt-0">
              {activeSector !== "all" && (
                <p className="px-3 pt-2 text-xs text-muted-foreground">Sector · {activeSector}</p>
              )}
              <div className="p-3">{holdingsMap}</div>
            </TabsContent>
            <TabsContent value="sectors" className="mt-0">
              <div className="p-3">{sectorMap}</div>
            </TabsContent>
          </Tabs>
        </Panel>
      ) : (
        <div className={`grid gap-4 ${sectors.length > 0 ? "grid-cols-2" : "grid-cols-1"}`}>
          <Panel title={holdingsTitle} spaced>
            <div className="p-3 pt-0">{holdingsMap}</div>
          </Panel>
          {sectors.length > 0 && (
            <Panel title="Sector map" spaced>
              <div className="p-3 pt-0">{sectorMap}</div>
            </Panel>
          )}
        </div>
      )}
    </div>
  );
}

function FundDetail({ fundName }: { fundName: string }) {
  const navigate = useNavigate();
  const movesRef = useRef<HTMLDivElement>(null);
  const goBack = useBack(ROUTES.funds);
  const [quarter, setQuarter] = useResearchState<string | null>("holdings:quarter", null);
  const { sortKey, sortDir, toggleSort } = useSortState<SortKey>(
    "portfolioPct",
    "desc",
    "holdings",
  );
  const [showAll, setShowAll] = useResearchState("holdings:showAll", false);
  const [positionFilter, setPositionFilter] = useResearchState<
    "all" | "new" | "closed" | "increased" | "decreased"
  >("holdings:position", "all");
  const [sectorFilter, setSectorFilter] = useResearchState<string>("holdings:sector", "all");
  const TOP_N = 50;
  const { isStarred, toggle: toggleStar } = useStarred("fund");

  const { data: availableQuarters = [], isLoading: quartersLoading } = useQuery({
    queryKey: ["fundAvailableQuarters", fundName],
    queryFn: () => getFundAvailableQuarters(fundName),
  });

  // Auto-select latest available quarter
  const selectedQuarter =
    quarter && isQuarter(quarter) && availableQuarters.includes(quarter)
      ? quarter
      : (availableQuarters[availableQuarters.length - 1] ?? null);

  const { data: fund } = useQuery({
    queryKey: ["hedgeFunds"],
    queryFn: getHedgeFunds,
    select: (funds) => funds.find((f) => f.fund === fundName),
  });

  const fundLabel = fund?.denomination || formatFundName(fundName);
  usePageMeta({
    title: pageTitle(fundLabel),
    description: `${fundLabel}'s reported holdings from its latest SEC 13F filing: positions, portfolio weights and quarter-over-quarter changes.`,
    canonical: canonicalUrl(fundPath(fundName)),
  });

  const { data: stocksMaster = [], error: stocksError } = useQuery({
    queryKey: ["stocks"],
    queryFn: getStocks,
  });
  const tickerNameMap = useMemo(
    () => new Map(stocksMaster.map((s) => [s.ticker, s.company])),
    [stocksMaster],
  );
  const tickerSectorMap = useMemo(
    () => new Map(stocksMaster.map((s) => [s.ticker, s.sector ?? "Unclassified"])),
    [stocksMaster],
  );

  // Collapse multiple CUSIPs of the same ticker (e.g. common stock + a
  // 13F-reportable note) into a single row, matching the stock page, the
  // consensus view and the CLI fund analysis.
  const selectHoldings = useCallback(
    (data: QuarterlyHolding[]) =>
      aggregateHoldingsByTicker(
        data.map((h) => ({
          ...h,
          company: tickerNameMap.get(h.ticker) || h.company,
        })),
      ),
    [tickerNameMap],
  );
  const {
    data: holdings = NO_HOLDINGS,
    isLoading,
    isError,
  } = useQuery({
    queryKey: ["fundHoldings", selectedQuarter, fundName],
    queryFn: selectedQuarter
      ? () => getFundQuarterlyHoldings(selectedQuarter, fundName)
      : skipToken,
    select: selectHoldings,
  });

  const fundSectors = useMemo(() => {
    const set = new Set<string>();
    for (const h of holdings) {
      if (h.delta === "CLOSE" || h.portfolioPct <= 0) continue;
      set.add(tickerSectorMap.get(h.ticker) ?? "Unclassified");
    }
    return [...set].sort();
  }, [holdings, tickerSectorMap]);

  // Guard against a sector that no longer exists in the selected quarter.
  const activeSector =
    sectorFilter !== "all" && fundSectors.includes(sectorFilter) ? sectorFilter : "all";

  const sorted = useMemo(() => {
    let arr = [...holdings];
    if (positionFilter === "new") arr = arr.filter((h) => h.delta === "NEW");
    else if (positionFilter === "closed") arr = arr.filter((h) => h.delta === "CLOSE");
    else if (positionFilter === "increased")
      arr = arr.filter((h) => h.delta !== "NEW" && h.delta !== "CLOSE" && h.deltaShares > 0);
    else if (positionFilter === "decreased")
      arr = arr.filter((h) => h.delta !== "CLOSE" && h.deltaShares < 0);
    if (activeSector !== "all")
      arr = arr.filter((h) => (tickerSectorMap.get(h.ticker) ?? "Unclassified") === activeSector);
    arr.sort((a, b) => {
      let va: number, vb: number;
      switch (sortKey) {
        case "portfolioPct":
          va = a.portfolioPct;
          vb = b.portfolioPct;
          break;
        case "value":
          va = parseValueString(a.value);
          vb = parseValueString(b.value);
          break;
        case "shares":
          va = a.shares;
          vb = b.shares;
          break;
        case "deltaShares":
          va = a.deltaShares;
          vb = b.deltaShares;
          break;
        case "delta":
          va = a.delta === "NEW" ? 9999 : parseFloat(a.delta) || 0;
          vb = b.delta === "NEW" ? 9999 : parseFloat(b.delta) || 0;
          break;
        default:
          va = 0;
          vb = 0;
      }
      return sortDir === "desc" ? vb - va : va - vb;
    });
    return arr;
  }, [holdings, sortKey, sortDir, positionFilter, activeSector, tickerSectorMap]);

  // Size, concentration and trading of the selected quarter's book.
  const book = useMemo(() => portfolioStats(holdings), [holdings]);

  // Return and standing come from the ranking window, whatever quarter the book shows.
  const { data: ranking } = useFundRanking();
  const ranked = ranking?.funds.find((f) => f.fund === fundName);
  const annualized = ranking?.funds.filter((f) => f.annualReturn !== null) ?? [];
  const rankIndex = annualized.findIndex((f) => f.fund === fundName);
  const rankPosition = rankIndex >= 0 ? { position: rankIndex + 1, of: annualized.length } : null;
  const lastQuarterLabel = ranking?.quarters.at(-1)?.replace("Q", " Q") ?? "Last quarter";

  // Holdings map mirrors the active sector filter so it stays coherent with the
  // central list and the Sector map selection.
  const treemapData = useMemo(() => {
    const byPct = [...holdings]
      .filter((h) => h.delta !== "CLOSE")
      .filter(
        (h) =>
          activeSector === "all" ||
          (tickerSectorMap.get(h.ticker) ?? "Unclassified") === activeSector,
      )
      .sort((a, b) => b.portfolioPct - a.portfolioPct);
    return byPct.slice(0, 20).map((h) => {
      const prevShares = h.shares - h.deltaShares;
      const deltaPct = prevShares > 0 && h.shares > 0 ? (h.deltaShares / prevShares) * 100 : 0;
      return {
        name: h.ticker,
        company: h.company,
        value: h.portfolioPct,
        deltaPct,
        delta: h.delta,
      };
    });
  }, [holdings, activeSector, tickerSectorMap]);

  // Sector-level treemap: aggregate the fund's current positions by Yahoo
  // Finance sector (joined via stocks.csv → sector_hierarchy.csv inside
  // getStocks). Δ is a value-weighted average across the holdings in each
  // sector so the colour reflects net institutional behaviour at the sector
  // level, not just the largest single position.
  const sectorTreemapData = useMemo(() => {
    const buckets = new Map<string, { value: number; weightedDelta: number }>();
    for (const h of holdings) {
      if (h.delta === "CLOSE" || h.portfolioPct <= 0) continue;
      const sector = tickerSectorMap.get(h.ticker) ?? "Unclassified";
      const prevShares = h.shares - h.deltaShares;
      const deltaPct = prevShares > 0 && h.shares > 0 ? (h.deltaShares / prevShares) * 100 : 0;
      const acc = buckets.get(sector) ?? { value: 0, weightedDelta: 0 };
      acc.value += h.portfolioPct;
      acc.weightedDelta += deltaPct * h.portfolioPct;
      buckets.set(sector, acc);
    }
    return [...buckets.entries()]
      .map(([sector, agg]) => ({
        name: sector,
        company: sector,
        value: agg.value,
        deltaPct: agg.value > 0 ? agg.weightedDelta / agg.value : 0,
        delta: "",
      }))
      .sort((a, b) => b.value - a.value);
  }, [holdings, tickerSectorMap]);

  // Holdings in the active sector (held positions), for the filter chip count.
  const activeSectorCount = useMemo(() => {
    if (activeSector === "all") return 0;
    return holdings.filter(
      (h) =>
        h.delta !== "CLOSE" && (tickerSectorMap.get(h.ticker) ?? "Unclassified") === activeSector,
    ).length;
  }, [holdings, activeSector, tickerSectorMap]);

  const quarterLabel = selectedQuarter ? selectedQuarter.replace("Q", " Q") : "—";
  // A fund that skipped a filing is compared with the one before: say what the changes span.
  const basis = selectedQuarter ? comparisonBasis(availableQuarters, selectedQuarter) : null;
  const gap = basis && basis.skipped.length > 0 ? basis : null;
  const gapLabel = (q: string) => q.replace("Q", " Q");

  if (stocksError) {
    return <QueryState isError error={stocksError} title="Could not load the stock catalog" />;
  }

  if (quartersLoading) {
    return <LoadingState message="Loading available quarters…" />;
  }

  if (availableQuarters.length === 0) {
    return (
      <div className="space-y-6 max-w-screen-2xl">
        <Breadcrumb trail={[{ label: "Funds", to: ROUTES.funds }]} current={fundLabel} />
        <PageHeader
          title={fundLabel}
          leading={
            <>
              <Button variant="ghost" size="icon" aria-label="Back" onClick={goBack}>
                <ArrowLeft className="h-4 w-4" />
              </Button>
              <LogoPlate size="md">
                <FundLogo fundName={fundName} fund={fund} size={28} eager />
              </LogoPlate>
            </>
          }
          actions={
            <StarButton
              active={isStarred(fundName)}
              subject={fundName}
              onClick={() => toggleStar(fundName)}
              size={20}
              className="h-8 w-8 m-0"
            />
          }
        />
        <EmptyState padding="sm" title="No quarterly data available for this fund." />
      </div>
    );
  }

  const quarterSelect = (className: string) => (
    <Select value={selectedQuarter || ""} onValueChange={setQuarter}>
      <SelectTrigger aria-label="Quarter" className={className}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {availableQuarters.toReversed().map((q) => (
          <SelectItem key={q} value={q}>
            {q.replace("Q", " Q")}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );

  return (
    <div className="space-y-6 max-w-screen-2xl">
      <Breadcrumb trail={[{ label: "Funds", to: ROUTES.funds }]} current={fundLabel} />
      <PageHeader
        title={fundLabel}
        titleAside={fund ? `Managed by ${fund.manager}` : undefined}
        leading={
          <>
            <Button variant="ghost" size="icon" aria-label="Back" onClick={goBack}>
              <ArrowLeft className="h-4 w-4" />
            </Button>
            <LogoPlate size="md">
              <FundLogo fundName={fundName} fund={fund} size={28} eager />
            </LogoPlate>
          </>
        }
        actions={
          <>
            <StarButton
              active={isStarred(fundName)}
              subject={fundName}
              onClick={() => toggleStar(fundName)}
              size={20}
              className="h-8 w-8 m-0"
            />
            <div className="max-sm:hidden">{quarterSelect("w-36")}</div>
          </>
        }
      >
        <div className="sm:hidden">{quarterSelect("w-full")}</div>
      </PageHeader>

      {gap && (
        <MetaLine className="block">
          No 13F on file for{" "}
          {gap.skipped.length === 1
            ? gapLabel(gap.skipped[0])
            : `${gapLabel(gap.skipped[0])} to ${gapLabel(gap.skipped[gap.skipped.length - 1])}`}
          , so the changes shown for {quarterLabel} are measured against {gapLabel(gap.previous)}{" "}
          and span {gap.skipped.length + 1} quarters.
        </MetaLine>
      )}

      {/* The quick read first: size, return, concentration, trading and standing. */}
      <StatGrid className="grid-cols-2 sm:grid-cols-4 lg:grid-cols-7">
        <Stat label="AUM" value={formatValue(book.aum)} />
        <Stat label="Positions" value={book.positions} />
        <Stat
          label="Return per year"
          info="Estimated from the reported 13F holdings over the fund's observed quarters, (1 + cumulative)^(4 / quarters) - 1; none under four quarters. Not a certified fund return."
          value={ranked?.annualReturn != null ? `${pctFrac(ranked.annualReturn)}/yr` : "—"}
          valueClassName={ranked?.annualReturn != null ? toneClass(ranked.annualReturn) : undefined}
          hint={ranked ? `${pctFrac(ranked.cumReturn)} over ${ranked.total} quarters` : undefined}
        />
        <Stat
          label={`${lastQuarterLabel} return`}
          value={ranked?.lastReturn != null ? pctFrac(ranked.lastReturn) : "—"}
          valueClassName={ranked?.lastReturn != null ? toneClass(ranked.lastReturn) : undefined}
          hint={
            ranked?.lastExcess != null ? `${pp(ranked.lastExcess * 100)} vs S&P 500` : undefined
          }
        />
        <Stat
          label="Top 10 weight"
          value={book.top10Weight === null ? "—" : `${(book.top10Weight * 100).toFixed(1)}%`}
        />
        <Stat
          label="Turnover"
          info="The smaller of the quarter's buys and sales at reporting prices, over the book: the share of the portfolio replaced."
          value={book.turnover === null ? "—" : `${(book.turnover * 100).toFixed(1)}%`}
        />
        <Stat
          label="Ranking"
          value={
            rankPosition ? (
              <Link to={ROUTES.fundRanking} className="underline underline-offset-2">
                #{rankPosition.position}
              </Link>
            ) : (
              "—"
            )
          }
          hint={
            rankPosition
              ? `of ${rankPosition.of}, top ${Math.max(1, Math.ceil((rankPosition.position / rankPosition.of) * 100))}%`
              : "Needs four quarters"
          }
        />
      </StatGrid>

      <div className="grid gap-6 lg:grid-cols-5">
        <FundMaps
          holdings={treemapData}
          sectors={sectorTreemapData}
          activeSector={activeSector}
          onTickerClick={(ticker) => navigate(stockPath(ticker))}
          onSectorClick={(sector) =>
            setSectorFilter((current) => (current === sector ? "all" : sector))
          }
          className="lg:col-span-3"
        />
        <div ref={movesRef} className="lg:col-span-2 lg:self-start">
          <QuarterMoves
            holdings={holdings}
            quarterLabel={gap ? `${gapLabel(gap.previous)} → ${quarterLabel}` : quarterLabel}
            active={positionFilter}
            onToggle={(key) => setPositionFilter((cur) => (cur === key ? "all" : key))}
          />
        </div>
      </div>

      <div className="min-w-0 space-y-5">
        {positionFilter !== "all" && (
          <p className="status-line flex items-center gap-2 flex-wrap">
            <span className="k">Showing:</span>
            <span className="text-foreground">{MOVE_LABEL[positionFilter]}</span>
            <button
              type="button"
              onClick={() => {
                movesRef.current
                  ?.querySelector<HTMLButtonElement>('button[aria-pressed="true"]')
                  ?.focus();
                setPositionFilter("all");
              }}
              aria-label="Clear position filter"
              className="inline-flex h-7 items-center gap-1 rounded-md px-2 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              <X className="h-3 w-3" aria-hidden="true" /> Clear
            </button>
          </p>
        )}

        {/* Active sector filter, mirrors the Stocks page pattern. */}
        {activeSector !== "all" && (
          <p className="status-line flex items-center gap-2 flex-wrap">
            <span className="k">Sector:</span>
            <span className="text-foreground">{activeSector}</span>
            <MetaSep />
            <span className="k">
              {activeSectorCount} holding{activeSectorCount === 1 ? "" : "s"}
            </span>
            <button
              type="button"
              onClick={() => setSectorFilter("all")}
              aria-label="Clear sector filter"
              className="inline-flex h-7 items-center gap-1 rounded-md px-2 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              <X className="h-3 w-3" aria-hidden="true" /> Clear
            </button>
          </p>
        )}

        {isLoading ? (
          <LoadingState message={`Loading holdings for ${quarterLabel}…`} />
        ) : isError ? (
          <EmptyState
            padding="sm"
            title={`No data available for ${fundName} in ${quarterLabel}. Try a different quarter.`}
          />
        ) : (
          // Estimate phone cards separately from desktop rows, including the sort toolbar.
          <div
            ref={deferBelowViewport}
            className="[--defer-h:var(--defer-mobile)] md:[--defer-h:var(--defer-desktop)]"
            style={
              {
                "--defer-mobile": `${(showAll ? sorted.length : Math.min(sorted.length, TOP_N)) * 140 + 100}px`,
                "--defer-desktop": `${(showAll ? sorted.length : Math.min(sorted.length, TOP_N)) * 57 + 100}px`,
              } as React.CSSProperties
            }
          >
            <ResponsiveTable
              label={`Holdings for ${quarterLabel}`}
              tableClassName="surface"
              cards={
                <div className="space-y-3">
                  <CardSortBar
                    options={[
                      { key: "portfolioPct", label: "Port %" },
                      { key: "delta", label: "Δ" },
                    ]}
                    sortKey={sortKey}
                    sortDir={sortDir}
                    onToggle={toggleSort}
                  />
                  <ol className="border-t border-border" aria-label="Holdings">
                    {(showAll ? sorted : sorted.slice(0, TOP_N)).map((h, i) => (
                      <HoldingCard key={`${h.cusip}-${h.ticker}-${h.delta}`} h={h} rank={i + 1} />
                    ))}
                  </ol>
                  {!showAll && sorted.length > TOP_N && (
                    <Button
                      variant="secondary"
                      size="sm"
                      className="w-full"
                      onClick={() => setShowAll(true)}
                    >
                      Show all {sorted.length} positions
                    </Button>
                  )}
                </div>
              }
              table={
                <table className="w-full text-sm" aria-label={`Holdings for ${quarterLabel}`}>
                  <thead>
                    <tr className="text-xs">
                      <th scope="col" className="text-left px-3 py-2">
                        #
                      </th>
                      <th scope="col" className="text-left px-3 py-2">
                        Ticker
                      </th>
                      <th scope="col" className="text-left px-3 py-2">
                        Company
                      </th>
                      <th scope="col" className="text-right px-3 py-2">
                        Value
                      </th>
                      <ColumnHeader
                        label="Δ"
                        align="right"
                        sort={{
                          active: sortKey === "delta",
                          direction: sortDir,
                          onToggle: () => toggleSort("delta"),
                        }}
                      />
                      <ColumnHeader
                        label="Port %"
                        align="right"
                        sort={{
                          active: sortKey === "portfolioPct",
                          direction: sortDir,
                          onToggle: () => toggleSort("portfolioPct"),
                        }}
                      />
                    </tr>
                  </thead>
                  <tbody>
                    {(showAll ? sorted : sorted.slice(0, TOP_N)).map((h, i) => {
                      const isNew = h.delta === "NEW";
                      const isClosed = h.delta === "CLOSE";
                      const deltaParsed = isNew || isClosed ? 0 : parseFloat(h.delta) || 0;
                      return (
                        <tr key={`${h.cusip}-${h.ticker}-${h.delta}`} className="data-table-row">
                          <td className="p-3 text-muted-foreground text-xs">{i + 1}</td>
                          <td className="p-3">
                            <TickerLink ticker={h.ticker} />
                          </td>
                          <td className="p-3">
                            <CompanyLink
                              ticker={h.ticker}
                              company={toInitCap(h.company)}
                              className="max-w-[11.25rem] 2xl:max-w-[16.25rem]"
                              showStar
                            />
                          </td>
                          <td className="p-3 text-right font-mono">{h.value}</td>
                          <td className="p-3 text-right font-mono">
                            <HoldingDeltaCell
                              isNew={isNew}
                              isClosed={isClosed}
                              deltaPct={deltaParsed}
                              deltaValueRaw={h.deltaValue}
                            />
                          </td>
                          <td className="p-3 text-right font-mono">{h.portfolioPct.toFixed(1)}%</td>
                        </tr>
                      );
                    })}
                  </tbody>
                  {!showAll && sorted.length > TOP_N && (
                    <tfoot>
                      <tr>
                        <td colSpan={6} className="p-3 text-center">
                          <Button variant="secondary" size="sm" onClick={() => setShowAll(true)}>
                            Showing top {TOP_N} of {sorted.length}. Show all
                          </Button>
                        </td>
                      </tr>
                    </tfoot>
                  )}
                </table>
              }
            />
          </div>
        )}
      </div>

      <FundPerformancePanel fund={fundName} />
      <PageEnd
        links={[
          { label: "All funds", to: ROUTES.funds },
          { label: "Fund ranking", to: ROUTES.fundRanking },
          { label: "Latest filings", to: ROUTES.latest },
        ]}
      />
    </div>
  );
}

// ────────────────────────── Main Component ──────────────────────────

export default function FundPortfolio() {
  const { fundId } = useParams();
  if (fundId) {
    const fundName = decodeURIComponent(fundId);
    // Remount to read this fund's retained quarter, sort and filters.
    return <FundDetail key={fundName} fundName={fundName} />;
  }
  return <FundGrid />;
}
