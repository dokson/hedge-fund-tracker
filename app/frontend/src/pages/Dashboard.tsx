import { useEffect, useRef, useState, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { SlidersHorizontal } from "lucide-react";
import {
  getStocks,
  getHedgeFunds,
  parseValueString,
  formatPct,
  type EnrichedNQFiling,
} from "@/lib/dataService";
import { usePageMeta } from "@/hooks/usePageMeta";
import { LATEST_PAGE } from "@/lib/pageMeta";
import { useSortState } from "@/hooks/useSortState";
import { ColumnHeader } from "@/components/ui/ColumnHeader";
import { CardSortBar } from "@/components/ui/CardSortBar";
import { canonicalUrl } from "@/lib/seo";
import { TickerLink, FundCell, CompanyLink } from "@/components/EntityLinks";
import { Delta } from "@/components/Delta";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { SearchInput } from "@/components/ui/SearchInput";
import { Skeleton } from "@/components/ui/skeleton";
import { LoadingState } from "@/components/ui/LoadingState";
import { QueryState } from "@/components/ui/QueryState";
import { ResponsiveTable } from "@/components/ui/ResponsiveTable";
import { PageHeader } from "@/components/ui/PageHeader";
import { FaqLink, MetaLine, MetaSep } from "@/components/ui/TextLink";
import { Stat, StatGrid } from "@/components/ui/Stat";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { StarredFilterToggle } from "@/components/StarredFilterToggle";
import { isoDaysBefore, toInitCap, matchesQuery } from "@/lib/utils";
import { useStarred } from "@/hooks/useStarred";
import { useEnrichedNQFilings } from "@/hooks/useEnrichedNQFilings";
import { useResearchState } from "@/hooks/useResearchState";
import { IndustryLabel } from "@/components/IndustryLabel";
import { announce } from "@/lib/announce";
import { ChangeChip } from "@/components/ui/ChangeChip";

const FILING_TYPES = ["NEW", "INCREASE", "DECREASE", "CLOSED"] as const;
type FilingType = (typeof FILING_TYPES)[number];

const STAT_META: Record<FilingType, { label: string; text: string }> = {
  NEW: { label: "New", text: "text-positive" },
  INCREASE: { label: "Increased", text: "text-positive" },
  DECREASE: { label: "Decreased", text: "text-negative" },
  CLOSED: { label: "Closed", text: "text-negative" },
};

function formatDelta(f: EnrichedNQFiling): { text: string; className: string; sortValue: number } {
  if (f.deltaType === "CLOSED")
    return { text: "CLOSE", className: "text-closed", sortValue: -Infinity };
  if (f.deltaType === "NEW")
    return { text: "NEW", className: "text-positive", sortValue: Infinity };
  if (f.deltaType === "NO CHANGE")
    return { text: "+0%", className: "text-muted-foreground", sortValue: 0 };
  if (f.deltaPct !== null) {
    const cls = f.deltaPct > 0 ? "text-positive" : "text-negative";
    return { text: formatPct(f.deltaPct, true), className: cls, sortValue: f.deltaPct };
  }
  return { text: "NEW", className: "text-positive", sortValue: Infinity };
}

type SortField = "date" | "delta" | "value";

const COUNTED_DELTA_TYPES = ["NEW", "INCREASE", "DECREASE", "CLOSED"] as const;
type CountedDeltaType = (typeof COUNTED_DELTA_TYPES)[number];

function isCountedDeltaType(t: EnrichedNQFiling["deltaType"]): t is CountedDeltaType {
  return COUNTED_DELTA_TYPES.some((c) => c === t);
}

const SORT_OPTIONS: readonly { value: SortField; label: string }[] = [
  { value: "date", label: "Published" },
  { value: "delta", label: "Shares Δ" },
  { value: "value", label: "Est. value" },
];

/** A position's disclosure and valuation context on narrow screens. */
function FilingCard({
  f,
  sector,
  industry,
  industryLoading,
}: {
  f: EnrichedNQFiling;
  sector?: string;
  industry?: string;
  industryLoading: boolean;
}) {
  return (
    <li className="border-b border-border py-2">
      <div className="flex items-start justify-between gap-3">
        <TickerLink ticker={f.ticker} />
        <span className="shrink-0 font-mono">
          {f.deltaType === "NEW" || f.deltaType === "CLOSED" ? (
            <ChangeChip change={f.deltaType} />
          ) : f.deltaPct !== null ? (
            <Delta value={f.deltaPct} mode="percent" />
          ) : (
            <ChangeChip change="NO CHANGE" />
          )}
        </span>
      </div>

      <div className="mt-1 flex items-center gap-2 flex-wrap text-xs">
        <CompanyLink ticker={f.ticker} company={toInitCap(f.company)} showStar />
      </div>

      <div className="mt-1 flex items-center gap-2 flex-wrap text-xs text-muted-foreground">
        {/* The industry comes with the stock catalog, after the filings: hold its line. */}
        {industryLoading ? (
          <Skeleton className="h-5 w-36 rounded-full" />
        ) : (
          <IndustryLabel sector={sector} industry={industry} />
        )}
        <span>
          Published <time dateTime={f.filingDate}>{f.filingDate || "—"}</time>
        </span>
        <span>
          Position as of <time dateTime={f.date}>{f.date || "—"}</time>
        </span>
      </div>

      <div className="mt-2">
        <FundCell fundName={f.fund} />
      </div>

      <div className="status-line mt-2 flex flex-wrap gap-x-3 gap-y-0.5 text-xs">
        <span>
          <span className="k">Est. value:</span> {f.value}
        </span>
        <MetaSep />
        <span>
          <span className="k">Port. %:</span>{" "}
          {f.quarterPortfolioPct !== null
            ? `${f.quarterPortfolioPct.toFixed(2)}%`
            : f.estimatedPortfolioPct !== null
              ? `~${f.estimatedPortfolioPct.toFixed(2)}%`
              : "—"}
        </span>
        <MetaSep />
        <span>
          <span className="k">Reference price:</span>{" "}
          {f.avgPrice === "N/A" ? "N/A" : `$${f.avgPrice}`}
        </span>
      </div>
    </li>
  );
}

export default function Dashboard() {
  usePageMeta({
    title: LATEST_PAGE.title,
    description: LATEST_PAGE.description,
    canonical: canonicalUrl(LATEST_PAGE.path),
  });

  const [search, setSearch] = useResearchState("search", "");
  const [fundFilter, setFundFilter] = useResearchState("fund", "all");
  const [typeFilters, setTypeFilters] = useResearchState<Set<string>>("changes", () => new Set());
  const [daysBackPick, setDaysBackPick] = useResearchState<string | null>("period", null);
  const [filtersOpen, setFiltersOpen] = useResearchState("filtersOpen", false);
  const {
    sortKey: sortField,
    sortDir,
    toggleSort,
  } = useSortState<SortField>("date", "desc", "filings");
  const [today] = useState(() => new Date());
  const { starred: starredStocks } = useStarred("stock");
  const { starred: starredFunds } = useStarred("fund");
  const [filterStarredStocks, setFilterStarredStocks] = useResearchState("starredStocks", false);
  const [filterStarredFunds, setFilterStarredFunds] = useResearchState("starredFunds", false);

  const { data: filings = [], isLoading, isError, error } = useEnrichedNQFilings();

  const {
    data: stocks = [],
    error: stocksError,
    isLoading: stocksLoading,
  } = useQuery({
    queryKey: ["stocks"],
    queryFn: getStocks,
  });
  const { data: hedgeFunds = [] } = useQuery({
    queryKey: ["hedgeFunds"],
    queryFn: getHedgeFunds,
  });
  // Filings only carry the fund's file name, not its manager — map it so the
  // search box can match on manager too (parity with global search / fund grid).
  const managerByFund = useMemo(() => {
    const map = new Map<string, string>();
    for (const f of hedgeFunds) map.set(f.fund, f.manager);
    return map;
  }, [hedgeFunds]);

  const tickerMeta = useMemo(() => {
    const map = new Map<string, { industry?: string; sector?: string }>();
    for (const s of stocks) {
      if (!map.has(s.ticker)) {
        map.set(s.ticker, { industry: s.industry, sector: s.sector });
      }
    }
    return map;
  }, [stocks]);

  const fundNames = useMemo(() => {
    // Defensive filter — a malformed row in non_quarterly.csv could yield
    // undefined/"", and the rendered <SelectItem>.replace would crash.
    const names = [...new Set(filings.map((f) => f.fund).filter(Boolean))];
    return names.sort();
  }, [filings]);

  const autoDaysBack = useMemo(() => {
    if (filings.length === 0) return "30";
    const cutoffStr = isoDaysBefore(today, 30);
    return filings.some((f) => f.filingDate >= cutoffStr) ? "30" : "9999";
  }, [filings, today]);
  const daysBack = daysBackPick ?? autoDaysBack;

  // Period + fund scope, shared by the counters and the table so they never
  // disagree. The type toggles, starred filters and search apply after.
  const scoped = useMemo(() => {
    const cutoffStr = daysBack === "30" ? isoDaysBefore(today, 30) : "";
    return filings.filter(
      (f) => f.filingDate >= cutoffStr && (fundFilter === "all" || f.fund === fundFilter),
    );
  }, [filings, daysBack, fundFilter, today]);

  const filtered = useMemo(() => {
    let rows = scoped.filter((f) => {
      if (typeFilters.size > 0 && !typeFilters.has(f.deltaType)) return false;
      if (filterStarredFunds && starredFunds.size > 0 && !starredFunds.has(f.fund)) return false;
      if (filterStarredStocks && starredStocks.size > 0 && !starredStocks.has(f.ticker))
        return false;
      if (!matchesQuery(search, f.ticker, f.fund, f.company, managerByFund.get(f.fund)))
        return false;
      return true;
    });

    rows = rows.toSorted((a, b) => {
      let cmp = 0;
      if (sortField === "date") {
        cmp = a.filingDate.localeCompare(b.filingDate) || a.date.localeCompare(b.date);
      } else if (sortField === "delta") {
        cmp = formatDelta(a).sortValue - formatDelta(b).sortValue;
      } else {
        cmp = parseValueString(a.value) - parseValueString(b.value);
      }
      return sortDir === "asc" ? cmp : -cmp;
    });

    return rows;
  }, [
    scoped,
    typeFilters,
    search,
    sortField,
    sortDir,
    filterStarredFunds,
    filterStarredStocks,
    starredFunds,
    starredStocks,
    managerByFund,
  ]);

  const counts = useMemo(() => {
    const c = { NEW: 0, INCREASE: 0, DECREASE: 0, CLOSED: 0 };
    for (const f of scoped) {
      if (isCountedDeltaType(f.deltaType)) c[f.deltaType]++;
    }
    return c;
  }, [scoped]);

  const totalCount = scoped.length;
  const periodLabel = daysBack === "30" ? "published in the last 30 days" : "all publication dates";
  const filterKey = JSON.stringify([
    search,
    fundFilter,
    daysBack,
    [...typeFilters].sort(),
    filterStarredFunds,
    filterStarredStocks,
  ]);
  const previousFilterKey = useRef(filterKey);
  useEffect(() => {
    if (previousFilterKey.current === filterKey) return;
    const timer = window.setTimeout(() => {
      announce(`Showing ${filtered.length} filings`);
      previousFilterKey.current = filterKey;
    }, 300);
    return () => window.clearTimeout(timer);
  }, [filterKey, filtered.length]);

  return (
    <div className="space-y-4 max-w-screen-2xl">
      <PageHeader title="Latest Filings" />
      {/* One paragraph: a separator before the link would start a wrapped line on a phone. */}
      <MetaLine className="block">
        Latest saved 13D/G and Form 4 disclosures per position, by publication date. Changes are
        measured against each fund’s latest 13F.{" "}
        <FaqLink item="how-to-read-filing-metrics">How to read these figures</FaqLink>
      </MetaLine>

      {isLoading && (
        <div aria-hidden="true">
          <p className="status-line mb-1">Positions {periodLabel}: …</p>
          <StatGrid className="grid-cols-2 sm:grid-cols-4">
            {FILING_TYPES.map((type) => (
              <Stat
                key={type}
                label={STAT_META[type].label}
                size="lg"
                value={<span className="text-2xl sm:text-3xl">…</span>}
              />
            ))}
          </StatGrid>
        </div>
      )}
      {!isLoading && filings.length > 0 && (
        <div>
          <p className="status-line mb-1">
            <span className="k">Positions {periodLabel}:</span> {totalCount}
            {fundFilter !== "all" && (
              <>
                {" "}
                <MetaSep className="mx-1.5 align-middle" /> <span className="k">Fund:</span>{" "}
                {fundFilter.replace(/_/g, " ")}
              </>
            )}
          </p>
          <div role="group" aria-label="Filter by position change">
            <StatGrid toggles className="grid-cols-2 sm:grid-cols-4">
              {FILING_TYPES.map((type) => {
                const isActive = typeFilters.has(type);
                const { label, text } = STAT_META[type];
                const count = counts[type];
                const toggle = () =>
                  setTypeFilters((prev) => {
                    const next = new Set(prev);
                    if (next.has(type)) next.delete(type);
                    else next.add(type);
                    return next;
                  });
                return (
                  <Stat
                    key={type}
                    onClick={toggle}
                    active={isActive}
                    tone={type === "NEW" || type === "INCREASE" ? "positive" : "negative"}
                    label={label}
                    size="lg"
                    valueClassName={count > 0 ? text : "text-foreground"}
                    value={<span className="text-2xl sm:text-3xl">{count}</span>}
                  />
                );
              })}
            </StatGrid>
          </div>
        </div>
      )}

      <StarredFilterToggle
        fundsCount={starredFunds.size}
        stocksCount={starredStocks.size}
        filterFunds={filterStarredFunds}
        filterStocks={filterStarredStocks}
        onToggleFunds={() => setFilterStarredFunds((v) => !v)}
        onToggleStocks={() => setFilterStarredStocks((v) => !v)}
      />

      <div className="flex flex-wrap items-center gap-2">
        <SearchInput
          label="Search fund, manager, ticker, company"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          wrapperClassName="w-full sm:w-64"
        />
        <SegmentedControl
          value={daysBack}
          onValueChange={setDaysBackPick}
          aria-label="Publication period"
          options={[
            { value: "30", label: "Last 30 days" },
            { value: "9999", label: "All" },
          ]}
        />
        <button
          type="button"
          aria-expanded={filtersOpen}
          aria-controls="filing-filters"
          onClick={() => setFiltersOpen((open) => !open)}
          className="md:hidden inline-flex min-h-9 items-center gap-1.5 rounded-md border border-border px-3 text-xs hover:bg-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
        >
          <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
          Filters{fundFilter !== "all" ? " (1)" : ""}
        </button>
        <div
          id="filing-filters"
          className={`${filtersOpen ? "flex" : "hidden md:flex"} w-full flex-wrap items-center gap-2 md:w-auto`}
        >
          <Select value={fundFilter} onValueChange={setFundFilter}>
            <SelectTrigger aria-label="Fund" className="w-full sm:w-48 bg-card">
              <SelectValue placeholder="All Funds" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Funds</SelectItem>
              {fundNames.map((name) => (
                <SelectItem key={name} value={name}>
                  {name.replace(/_/g, " ")}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>
      <CardSortBar
        className="md:hidden"
        options={SORT_OPTIONS.map(({ value, label }) => ({ key: value, label }))}
        sortKey={sortField}
        sortDir={sortDir}
        onToggle={toggleSort}
      />

      {isError || stocksError ? (
        <QueryState isError error={error ?? stocksError} title="Could not load filings" />
      ) : isLoading ? (
        <LoadingState message="Loading and enriching filings…" className="surface" />
      ) : (
        <ResponsiveTable
          label={`Latest filings, ${periodLabel}`}
          tableClassName="surface @container"
          cards={
            <div>
              {filtered.length === 0 ? (
                <div className="surface p-8 text-center text-muted-foreground">
                  No filings match your filters.
                </div>
              ) : (
                <ul className="border-t border-border">
                  {filtered.map((f, i) => (
                    <FilingCard
                      key={`${f.cusip}-${f.fund}-${f.date}-${f.deltaType}-${f.shares ?? i}`}
                      f={f}
                      sector={tickerMeta.get(f.ticker)?.sector}
                      industry={tickerMeta.get(f.ticker)?.industry}
                      industryLoading={stocksLoading}
                    />
                  ))}
                </ul>
              )}
            </div>
          }
          table={
            <table
              className="w-full min-w-[60rem] table-fixed text-sm"
              aria-label={`Latest filings, ${periodLabel}`}
            >
              <colgroup>
                {/* Keep numeric/date columns stable; split remaining frame space 40/30/30. */}
                <col className="w-[6.25rem]" />
                <col className="w-[max(10.75rem,calc(40cqw_-_13.25rem))]" />
                <col className="w-[max(8.0625rem,calc(30cqw_-_9.9375rem))]" />
                <col className="w-[max(8.0625rem,calc(30cqw_-_9.9375rem))]" />
                <col className="w-[8.125rem]" />
                <col className="w-[5.25rem]" />
                <col className="w-[6rem]" />
                <col className="w-[7.5rem]" />
              </colgroup>
              <thead>
                <tr className="whitespace-nowrap">
                  <th scope="col" className="text-left px-2 py-3">
                    Ticker
                  </th>
                  <th scope="col" className="text-left px-2 py-3">
                    Company
                  </th>
                  <th scope="col" className="text-left px-2 py-3">
                    Industry
                  </th>
                  <th scope="col" className="text-left px-2 py-3">
                    Fund
                  </th>
                  <ColumnHeader
                    label="Published / As of"
                    sort={{
                      active: sortField === "date",
                      direction: sortDir,
                      onToggle: () => toggleSort("date"),
                    }}
                  />
                  <ColumnHeader
                    label="Shares Δ"
                    align="right"
                    sort={{
                      active: sortField === "delta",
                      direction: sortDir,
                      onToggle: () => toggleSort("delta"),
                    }}
                  />
                  <ColumnHeader
                    label="Portfolio %"
                    align="right"
                    tooltip="Weight in the fund's latest 13F. ~ marks an estimated weight for a position absent from that baseline."
                  />
                  <ColumnHeader
                    label="Est. value"
                    align="right"
                    sort={{
                      active: sortField === "value",
                      direction: sortDir,
                      onToggle: () => toggleSort("value"),
                    }}
                  />
                </tr>
              </thead>
              <tbody>
                {filtered.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="p-8 text-center text-muted-foreground">
                      No filings match your filters.
                    </td>
                  </tr>
                ) : (
                  filtered.map((f, i) => (
                    <tr
                      key={`${f.cusip}-${f.fund}-${f.date}-${f.deltaType}-${f.shares ?? i}`}
                      className="data-table-row h-16"
                    >
                      <td className="px-2 py-3">
                        <TickerLink ticker={f.ticker} />
                      </td>
                      <td className="px-2 py-3">
                        <CompanyLink
                          ticker={f.ticker}
                          company={toInitCap(f.company)}
                          className="line-clamp-2 whitespace-normal leading-4"
                          showStar
                        />
                      </td>
                      <td className="px-2 py-3">
                        <IndustryLabel
                          sector={tickerMeta.get(f.ticker)?.sector}
                          industry={tickerMeta.get(f.ticker)?.industry}
                        />
                      </td>
                      <td className="px-2 py-3">
                        <FundCell
                          fundName={f.fund}
                          className="[&>span>span:first-child]:line-clamp-2 [&>span>span:first-child]:whitespace-normal [&>span>span:first-child]:leading-4"
                        />
                      </td>
                      <td className="px-2 py-3 text-muted-foreground whitespace-nowrap">
                        <time dateTime={f.filingDate} className="block text-foreground">
                          {f.filingDate || "—"}
                        </time>
                        <span className="block text-xs">
                          As of <time dateTime={f.date}>{f.date || "—"}</time>
                        </span>
                      </td>
                      <td className="px-2 py-3 text-right font-mono whitespace-nowrap">
                        {f.deltaType === "NEW" || f.deltaType === "CLOSED" ? (
                          <ChangeChip change={f.deltaType} />
                        ) : f.deltaPct !== null ? (
                          <Delta value={f.deltaPct} mode="percent" />
                        ) : (
                          <ChangeChip change="NO CHANGE" />
                        )}
                      </td>
                      <td
                        className="px-2 py-3 text-right font-mono text-muted-foreground whitespace-nowrap"
                        title={
                          f.quarterPortfolioPct === null && f.estimatedPortfolioPct !== null
                            ? "Estimated weight over the fund's merged portfolio (new position)"
                            : undefined
                        }
                      >
                        {f.quarterPortfolioPct !== null
                          ? `${f.quarterPortfolioPct.toFixed(2)}%`
                          : f.estimatedPortfolioPct !== null
                            ? `~${f.estimatedPortfolioPct.toFixed(2)}%`
                            : "—"}
                      </td>
                      <td className="px-2 py-3 text-right font-mono whitespace-nowrap">
                        <span className="block">{f.value}</span>
                        <span className="block text-xs text-muted-foreground">
                          Ref. price {f.avgPrice === "N/A" ? "—" : `$${f.avgPrice}`}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          }
        />
      )}
    </div>
  );
}
