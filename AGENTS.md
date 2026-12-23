<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# AGENTS.md

Single source of truth for AI coding agents (Claude Code, Codex, Copilot, Cursor, Gemini CLI, etc.). `CLAUDE.md` is a one-line `@AGENTS.md` pointer so Claude Code picks it up automatically.

**Agent configuration is centralized in `.agents/`**: `agents.json` (manifest), `hooks/` (tool-agnostic hook scripts) and `skills/` (shared skills, read natively by Codex). `.claude/settings.json`, `.claude/skills/`, `.codex/`, `.gemini/`, `.cursor/hooks.json` and `.github/skills/` are **generated** by `python scripts/sync_agent_configs.py`; never edit them by hand. CI and pre-commit run `--check` to catch drift.

## What this project is

Tracks **hedge fund SEC filings** (13F quarterly, 13D/G ownership changes, Form 4 insider trades) and runs AI-powered analysis to identify promising stocks.

```text
SEC EDGAR → app/scraper/ → app/analysis/ → app/ai/ (Promise Scores) → web UI / CLI
                          ↓
                  database/ (CSV files)
```

**The angle that makes this tool different**: 13F-only trackers show data 45+ days stale. We merge 13D/G (13D ≤5 business days; 13G varies, see _Data freshness limits_) and Form 4 (≤2 business days) on top of quarterly snapshots, so the consensus view reflects recent institutional activity.

## Running Python tooling (must read)

**Always run Python tooling through the pipenv venv** — `pipenv run <cmd>` (or `python -m pipenv run <cmd>` if `pipenv` is not on PATH, common on Windows; if a venv is already active in the shell its python lacks pipenv — use `py -3.14 -m pipenv run <cmd>`). The system Python lacks `pandas-stubs` and `fastapi_users` — running tests/pyright outside the venv produces import errors and ~150 false type errors. Sanity-check at session start: `python -m pipenv --venv`.

A pre-shell hook (script: `.agents/hooks/enforce_pipenv.py`, wired into every agent) blocks bare invocations of `pyright`/`ruff`/`mypy`/`pytest` and `python -m <those>` when not preceded by `pipenv run`.

## Common tasks

```bash
# First-time setup
# Requires Python 3.14 (see Pipfile) and Node 26 (see .nvmrc, the single Node version source;
# the Dockerfile's FROM must match it, pinned by tests/test_toolchain_versions.py)
pipenv install
cp .env.example .env                        # all keys optional; app degrades gracefully
cd app/frontend && npm install && cd ../..

# Run the app
pipenv run app                              # web UI on auto-discovered port from 8000
pipenv run app-cli                          # legacy terminal menu (7 analysis options)
pipenv run update                           # database management CLI
pipenv run regenerate [fund ...]            # rebuild all quarterly comparisons from EDGAR (amendment-aware); optional fund-name filter
pipenv run gen-strategy                     # rebuild database/performance.csv (7-strategy backtest vs S&P 500)
pipenv run gen-fund-performance             # rebuild database/fund_performance.csv (per-fund quarterly HBR vs S&P 500)
pipenv run gen-splits                       # rescan the newest quarter for splits (incremental; run before regenerate)
pipenv run gen-splits 2026Q1 2026Q2         # rescan named quarters
pipenv run gen-splits --all                 # full rebuild (hundreds of paced provider lookups)
pipenv run check-filings                    # rescan saved 13Fs for rows priced unlike their CUSIP; updates database/filing_anomalies.csv
pipenv run gen-logos                        # rebuild the curated-logo manifests (app/frontend/src/data/curatedFavicons.json, curatedLogos.json) after an upload to Cloudinary

# Tests
pipenv run test                                                          # all (Python); alias for unittest discover -b (a test's output shows only if it fails)
pipenv run cov                                                           # Python tests + coverage report (informational)
pipenv run python -m unittest tests.stocks.test_price_fetcher            # single file
pipenv run test-frontend                                                 # frontend (vitest); or: cd app/frontend && npm test
cd app/frontend && npm run test:coverage                                 # frontend tests + coverage report (informational)

# Lint & format
pipenv run lint            # ruff check (Python)
pipenv run format          # ruff format
pipenv run pyright         # type-checker (config: pyrightconfig.json)
cd app/frontend && npm run lint && npm run type-check && npm run format:check
cd app/frontend && npm run lint:md         # markdownlint over every *.md (lint:md:fix auto-fixes)
pre-commit run --all-files # everything at once

# Docker
docker compose up --build                   # foreground
pipenv run docker-up                        # auto-port discovery wrapper
```

## Logging conventions

All status/error reporting goes through `app.utils.logger.get_logger(__name__)`. The shared `_PrefixFormatter` auto-prepends a per-level emoji marker; **don't repeat the marker inside the message body** — it doubles up.

Available levels and their auto-prefix:

<!-- markdownlint-disable MD038 -->
| Method | Level | Auto-prefix | Typical use |
| --- | --- | --- | --- |
| `logger.debug` | 10 | `🚧 ` | dev diagnostics (filtered by default) |
| `logger.info` | 20 | `ℹ️  ` | normal events |
| `logger.progress` | 22 | `⏳ ` | "Sending request", "Trying fallback X" |
| `logger.money` | 23 | `💲 ` | price / value reporting |
| `logger.success` | 25 | `✅ ` | completed operation |
| `logger.warning` | 30 | `🚨 WARNING: ` | recoverable anomaly |
| `logger.deprecated` | 35 | `⚠️  DEPRECATED: ` | obsolete API in use |
| `logger.error` | 40 | `❌ ERROR - ` | failure (always pair with `exc_info=True` inside `except`) |
| `logger.critical` | 50 | `❌ CRITICAL - ` | severe failure |
<!-- markdownlint-enable MD038 -->

The `emoji="..."` kwarg works on every method and **overrides the default prefix** — use it for occasional one-off markers (`logger.info("Rebuilding", emoji="🔄")`).

**Don't use `print()` outside `app/main.py` and `app/utils/console.py`.** Those two are CLI/UI rendering and are intentionally exempt; everything else goes through the logger so the SSE pipeline in `app/api/sse.py` (`_ContextAwareStdout`) can route each log line to the right per-request queue. The logger's stdout handler resolves `sys.stdout` lazily on every emit, which is what keeps SSE working — don't rebind the handler's stream.

## Observability

- **Request correlation**: `app/api/observability.py` assigns every request an `X-Request-ID` (a safe incoming one is reused) and logs one access line (method, path, status, ms); the id is bound to log records via `request_id_var`, including SSE worker threads.
- **Log format**: `LOG_FORMAT=json` switches the logger to one-line JSON for containers (`compose.yaml` sets it); the default stays the human format with emoji prefixes.
- **Metrics**: `GET /metrics` (Prometheus, `app/utils/metrics.py`) counts HTTP requests/latency, SEC EDGAR requests by outcome, price-provider failures and rate limits, LLM calls by provider and outcome, and non-quarterly funds carried over after a failed fetch. Labels stay low-cardinality: never add tickers or fund names. The endpoint is unauthenticated; block it at the proxy on a public deployment.
- **Scheduled fetch summary**: `.github/scripts/fetcher.py` writes a Markdown summary (funds, failures, saved rows, raised alerts) to `$GITHUB_STEP_SUMMARY` via `app/utils/run_summary.py`, followed by the filing-anomaly table from `check_filings`.

## Footguns

These are real incidents — read before changing code in these areas.

- **Stale frontend dist served silently.** The dev server auto-rebuilds when `frontend/src/` mtimes are newer than `dist/index.html`. If you bypass `pipenv run app` and serve dist directly, edits to `.tsx` or `src/data/*.json` are invisible. Trust the auto-rebuild or run `pipenv run build-frontend` explicitly.

- **`npm run build:gh-pages` leaves `dist/` unusable for the local server, and the auto-rebuild won't fix it.** The gh-pages build emits asset paths under `/hedge-fund-tracker/`; the local server has no such prefix, so the SPA fallback returns `index.html` for every asset and the browser reports `Failed to load module script … MIME type ('text/html')` on a blank page. The staleness check compares `src/` mtimes against `dist/index.html` — the fresh gh-pages dist is _newer_, so `pipenv run app` skips the rebuild and serves it anyway. After any gh-pages build, run `npm run build` before serving locally.

- **`oxlint`'s `ignorePatterns` are relative to the CWD, not to `.oxlintrc.json`'s location.** Running `npx oxlint` from the repo root (even with `--config app/frontend/.oxlintrc.json`) does NOT ignore `src/components/ui/**` or `scripts/**` — false positives appear in vendored shadcn/ui files and build scripts that are meant to be excluded. Always run oxlint from `app/frontend` (`npm run lint`, or CI's `working-directory: app/frontend`), never from the repo root.

- **SSE stdout capture is per-request.** `app/api/sse.py` installs a `_ContextAwareStdout` wrapper at module import (so it must stay on the boot path — `app/server.py` imports it) that consults a `ContextVar` on every `write()`. Concurrent SSE streams are isolated via `contextvars` — no global lock. Don't reintroduce `sys.stdout = ...` redirections, and don't bind a logger handler to a fixed stream (the project logger resolves `sys.stdout` lazily on every emit — see "Logging conventions"). Both patterns break isolation.

- **A NASDAQ name mismatch does NOT mean a ticker change is bogus.** A genuine rebrand or reverse merger changes the company name, so it is indistinguishable from a ticker collision by name alone — gating on the name guard silently dropped legitimate renames. `_verify_change` in `app/stocks/ticker_changes.py` resolves it with two further signals: the change's `effective` date (NASDAQ's feed carries years of history, and freed symbols get reassigned, so a change older than `_MAX_CHANGE_AGE_DAYS` describes the ticker's _previous_ occupant, not what we track), and whether the destination symbol is already tracked under a different CUSIP (a real collision). Don't collapse these back into the name check. Both the web endpoint and the updater apply a change through `apply_ticker_change`, which takes Yahoo's company name only when it matches NASDAQ's: for a reassigned symbol Yahoo can keep serving the previous occupant, whose name and industry were once stored on an operating company. Otherwise an applied change also re-runs `resolve_industry`, because a rename usually follows a reverse merger and the stored industry then describes a business the issuer has left; an unresolvable industry leaves the stored one alone rather than blanking it.

- **Wrong `Denomination` breaks non-quarterly merging.** 13D/G and Form 4 filings match by _legal name string_, not CIK. The `Denomination` column in `hedge_funds.csv` must be exact. Mismatch = silent gap in non-quarterly view.

- **`os.path.basename()` in `_safe_db_join` is intentional.** It's the CodeQL-recognised sanitizer for `py/path-injection`. The `# noqa: PTH119` is load-bearing — don't "modernize" it to `Path(s).name`.

- **`log_safe()` in `app/utils/logger.py` sanitizes log interpolations.** Fund names, tickers, CUSIPs and other user-controlled values are wrapped in `log_safe(...)` before being passed to `logger.X("msg %s", value)`. The helper strips non-printable characters (newlines, ANSI escapes, NUL) and truncates to 64 chars, preventing log forgery (a CSV row injecting `\nFAKE LOG LINE` would otherwise appear as a separate log entry in the SSE stream and CI logs). Apply the same wrapping when adding new logs that interpolate external strings; prefer lazy `%`-formatting (`"... %s ...", log_safe(x)`) over f-strings so the sanitized value is the one ultimately serialized.

- **Per-fund quarter CSVs are faithful filing records.** Every filed long row is kept, debt/PRN positions included — a parse-time "equity-only" filter once collapsed a credit fund's AUM from ~$200M to ~$21M. Equity-only views belong to the analysis layer, never to the parser or the saved CSVs. Two documented exceptions: option rows (`Put/Call` set) are dropped at parse time, and a row the filing register books under another CUSIP (`Kind=cusip`) is saved under the corrected one. Values are stored rounded (`80.13M`) and the `Total` row is the sum of the saved rows: nothing checks it against EDGAR's declared `tableValueTotal`.

- **Filed figures are corrected on top, never in the CSVs.** Funds file wrong CUSIPs (a rotated CUSIP column, a neighbour's CUSIP) and wrong values (stale prices, a value copied from the previous quarter, ×10 scale, share counts on a post-split basis). `app/analysis/filing_anomalies.py::CusipAnomalyDetector` flags a row only against the median price ≥3 funds report for the same CUSIP that quarter — never against the fund's own history, where genuine moves look the same — and decides each correction; `database/filing_anomalies.csv` is the single source of the result. A CUSIP correction needs exact evidence inside the filing (a closed cycle of flagged rows, or a position the filing closes with a similar share count, price within 5%); everything else is restated at the funds' price, its value by default or its share count when the gap equals a registered split factor or when the value-implied count continues the fund's previous or next filing (within 5%) while the filed count continues neither. Once the row is flagged, the fund's own adjacent share counts are fair evidence of _which_ figure is wrong; they never decide _whether_ it is. A share restatement moves the delta of the fund's next filing, also when that filing is restated itself. A filing valued at another date than the quarter end (≥10 rows the funds price, ≥40% of that value more than 5% off) has every such row's value restated, not only the ones past the 40% row threshold: correcting only the big movers left one book priced at two dates. A filing identical row for row to the fund's previous one (≥10 rows, same shares and values: one fund resubmitted its June information table for September) is that report filed again, and is never excluded: its prices stay out of the quarter's medians, and each position is read as held unchanged (`NO CHANGE`), its shares moved onto the quarter's split basis and valued at the funds' price. A depositary receipt filed in ordinary shares across every quarter (e.g. a 2:1 ADS) looks consistent with itself and still gets its value restated. The loaders (`app/database/quarters.py` and `lib/data/filingRegister.ts`) only copy the register's figures and re-weight `Portfolio%`, pinned by `tests/fixtures/restatement_cases.json`; never compute a correction in either loader. Names are never compared: filings keep the name a company had when filed. **No new hand corrections**: a case the detector's rules cannot decide keeps the outcome the detector writes, even when outside evidence (e.g. a missing 13G) points elsewhere. A better outcome goes into `CusipAnomalyDetector` as a rule, never as a hand-written `corrected`/`dismissed` row, because hand rows escape the automatic follow-ups (the next filing's delta after a share restatement).

- **Share counts are filed as of quarter end, so a split reads as a giant purchase.** A 10:1 split multiplies every holder's `Shares` without anyone trading, and `Delta_Shares`/`Delta_Value`/`Delta%` are all derived from share counts — so an untouched position reported `+900%` and hundreds of millions of fake `Delta_Value`. Forward splits do NOT change the CUSIP, so `_link_cusip_changes` never sees them. **The price provider decides, not the filings**: `app/analysis/splits.py` uses the filings only to pick which securities are worth a `YFinance.get_splits` lookup, because share counts alone cannot tell a 2:1 split from a fund doubling its position — on this database, filing-only candidates were right once in twenty-two. Holder _agreement_ (three holders landing on the same share ratio to within 1%) is the fallback for securities the provider can't serve (delisted, foreign, mutual funds); it needs three holders and two thirds of the universe is held by fewer, so never promote it back to primary. The registry (`splits.csv`) exists because the detector needs the whole universe at once, which the per-fund fetch path never sees.

- **A split correction must span every quarter between the two filings compared.** When a fund skips a quarter, `build_comparison_pairs` (and the updater) fall back to _two_ quarters back, so applying only the recent quarter's factor silently reintroduces the error. `factors_between()` compounds them; don't replace it with a single `registry[quarter]` lookup.

- **A 13D/G on a foreign issuer counts ordinary shares, not the listed receipts.** A 13F reports the depositary receipt (the section 13(f) security); a 13D/G reports ownership of the _class_, so its share count is in the underlying ordinary shares. Pricing that count at the receipt's price, or merging it against 13F receipt counts, overstates the position by the depositary ratio — one holding was carried at $423M instead of $85M at a 5:1 ratio. `app/analysis/depositary.py::listed_units` restates it. The ratio the filing states in words ("each ADS represents four ordinary shares", parsed into `ADS_Ratio`) wins; the shares outstanding then only tell whether the count is in ordinary shares or already in receipts, because Yahoo's figure drifts between fetches (one unchanged filing went from 33.6M to 37.3M receipts). A US issuer with no stated ratio is never restated: its mismatch is Yahoo lagging a share issue or a reverse split. Only a foreign filing that states nothing derives the ratio from its own `classPercent` against the listed line's shares outstanding. That derived ratio is only trusted when rounding it to a whole number is unambiguous: candidates sit 1/n apart, so above ~10 they are closer together than the error in the quotient and the percentage of the class is used directly instead. Don't widen that threshold — at a ratio of 27 the neighbours are 3.7% apart and the rounding picks between indistinguishable candidates.

- **A 13D/G or Form 4 never overrides a newer 13F.** A 13G can be filed months after its event date: one dated June 30 and filed in December replaced a fund's September 13F count and showed a +28% buy that never happened. `drop_superseded_filings` (`app/analysis/non_quarterly.py`) and `getEnrichedNQFilings` (`lib/data/nonQuarterly.ts`) drop every non-quarterly filing dated on or before the quarter end of the fund's latest 13F, so it neither enters the merged view nor shows in Latest Filings. The rows stay in `non_quarterly.csv`.

- **`generate_comparison` links CUSIP changes.** An unambiguous NEW/CLOSE pair resolving to the same ticker collapses into one continuing position (equity-style CUSIPs only — numeric issue code in chars 7-8; debt is never linked to the issuer's equity). Missing CLOSE rows for renamed tickers are intentional.

- **A "NEW HOLDINGS" 13F-HR/A lists only the added positions.** Taking it as the period's report shrank one fund's book to two rows and turned its next comparison into +2,800% of NEW positions. `app/scraper/amendments.py::consolidate_period` (regenerate) and `sec_scraper.complete_new_holdings` (updater) merge a partial one into the report it amends; filers also put the label on complete reports, so an amendment worth at least half the report it amends is taken as a restatement. The scraper reads `amendmentType` from the raw cover page (`primary_doc.xml`, not the XSL-rendered copy), only for 13F-HR/A filings.

- **An empty 13F is a real state, an unreadable one is an error.** A fund that hands its mandates to another manager files a 13F-HR whose table holds one zeroed placeholder (CUSIP `000000000`); it parses to an empty frame and the quarter is saved as all CLOSE. `xml_processor.xml_to_dataframe_13f` raises `UnparseableHoldingsError` instead when the table has no entry at all or every real position has an unreadable number, because either would be indistinguishable from "closed everything". A fund-quarter with no position left is dropped from the stock-level consensus (see below), from that quarter on: its earlier quarters are untouched.

- **"Latest quarter" is the newest usable quarter.** A quarter counts once it holds at least `MIN_QUARTER_COVERAGE` (50%) of the filings of the last usable quarter before it (`quarters.last_usable_quarter`, `getLatestQuarter` in `lib/quarters.ts`, built from the per-quarter counts `copy-database.mjs` writes into `metadata.json`), so a quarter with a single early filing does not become the default view. The quarter selector still lists every quarter.

- **Filing lists come from `data.sec.gov`, never from `browse-edgar`.** The legacy `cgi-bin/browse-edgar` pages answered 503 for minutes at a time under load (4 of 6 requests at 2 req/s), dropping a dozen funds per scheduled run, while the submissions API on `data.sec.gov` kept answering. `_list_filings` reads it, orders each page by acceptance time (filings published the same day keep their real order) and only downloads the older pages (`filings.files`, past the last year) when the walk reaches them. The filings themselves stay on `www.sec.gov`, so the session sets no `Host` header. Funds publish old periods late: never assume list position == recency of period; 13F-HR/A amendments win because comparisons match by reference date, latest-published first.

- **Stock-level analysis is duplicated in Python and TS, pinned by a golden fixture.** `app/analysis/stocks.py` (`_calculate_fund_level_flags`→`_aggregate_stock_data`→`_calculate_derived_metrics`) and `dataService.ts::aggregateStockLevel` must produce identical output — the TS copy is required because GH Pages has no backend. Both assert against `tests/fixtures/analysis_golden.json`. After an intentional change to either, regenerate with `pipenv run python scripts/gen_analysis_golden.py` and update both sides, or the equivalence tests fail.

  Both chains first drop every fund with no position in the quarter (`Shares` is 0 on all its rows): it has left the universe and is not a seller of what it held. The fixture carries a `FundGone` case for it.

- **`stocks.csv` is auto-sorted on exit.** A diff that only shows reordering = something else changed. Don't commit "sort cleanup" PRs without inspecting actual content changes.

- **The backtest is a descriptive track record, not a forecast — and its params aren't tuned on return.** `app/backtest/` reads only consolidated (matured) windows; the current sample is tiny and single-regime (no down-quarter yet), so every strategy beating the S&P 500 is largely beta, not skill — even "Decreasing" beat the market because the whole institutional universe rose. `min_holders` is `ceil(funds/10)` per quarter on a _breadth_ principle (~10% of funds), and the five non-Avg-Portfolio screens are top-30 — NOT tuned to maximise the backtest number. The price cache lives in gitignored `__pricecache__/` — historical prices never change, so it makes a fund-list-change regeneration near-instant; don't commit it and don't expect it in CI (CI rebuilds cold). It also records _settled misses_ (blank-price rows for lookups more than `MISS_SETTLE_DAYS` old), because unpriceable delisted/foreign tickers were the slowest part of every rerun; delete a row by hand if a provider later gains that symbol. A miss is only settled when every provider answered: a provider that was blocked, timed out or raised calls `app.stocks.lookup_status.note_provider_failure`, and the cache retries that lookup next run. StockAnalysis (the one source of delisted history) sits behind Cloudflare: its requests impersonate Chrome, and a 403 disables it for the rest of the process, which leaves every later empty lookup unsettled rather than recorded as missing. A symbol unknown on its US listing is asked again on its OTC one (`a/otc-<ticker>`), where names moved to the pink sheets after a bankruptcy or a delisting keep their history.

- **`scripts/regenerate_samples.py` imports after `sys.path.insert`.** The `# noqa: E402` lines are required — moving imports above the path setup breaks resolution of `app.*` modules.

- **No price-derived or daily-churning values in committed CSVs.** They turn every regeneration into a full-file git diff. The hosted site will fetch live prices at runtime; snapshots that must accumulate belong in the future history store, not in git.

- **The smart score is institutional-only and computed on the fly, by product decision.** No sell-side analyst inputs (a Yahoo analyst-ratings integration was tried and removed: differentiation beats me-too data) and no precomputed CSV: the Python `score_core` and its TypeScript mirror (`lib/smartScore.ts`, pinned by hand-computed parity tests) derive it from the quarter-analysis frame, so every tab/page/backtest shows the same formula on the same universe. Don't tune score weights on backtest returns — same principle as the strategy screens — and keep the two implementations in lockstep when changing the formula.

- **Yahoo rate-limits bulk yfinance sweeps.** A concurrent fetch over thousands of tickers got the IP temporarily banned (`YFRateLimitError`) and silently degraded to empty responses. If a mass yfinance fetch ever returns, pace requests, keep workers ≤2 and back off on rate limits rather than recording gaps.

- **`.dockerignore` patterns need `**/` to match below the root.** A bare `node_modules` once let the host's Windows `app/frontend/node_modules` into the build context, overwriting the image's `npm ci` output.

- **`package-lock.json` written on Windows can break `npm ci` on Linux.** npm prunes optional platform entries it doesn't need locally. If CI or the Docker build reports a lock out of sync, regenerate it in a Linux container (`docker run --rm -v "$PWD":/w -w /w node:26-slim npm install --package-lock-only`).

- **CRLF on Windows.** Git converts on checkout; pre-commit hooks and `.editorconfig` enforce LF in the repo. Files written by scripts or tools on Windows can come out CRLF and fail the `mixed-line-ending` hook at commit time — the hook fixes them in place, so re-stage and commit again. In Python, write text with `newline="\n"`; for CSVs that is not enough, because both `csv.writer`/`csv.DictWriter` (default `lineterminator="\r\n"` on every OS) and `DataFrame.to_csv` (default `os.linesep`) emit CRLF on their own: pass `lineterminator="\n"`, or write through `app.utils.pd.atomic_to_csv`/`atomic_write_rows`, which already do.

- **GH Pages mode is a separate build.** `IS_GH_PAGES_MODE=true` (set via `--mode gh-pages`) hides routes and disables AI features (no backend). Test both modes when touching routing or feature flags.

## Architecture

### Web UI

React 19 + TypeScript + Vite, served by FastAPI (`app/server.py`). `pipenv run app` starts the server on the first free port from 8000, builds dist if stale, opens browser. `--cli` falls back to terminal menu.

**Frontend stack**: React 19, TypeScript, Vite, Tailwind, shadcn/ui (subset), Recharts, TanStack Query, react-router.

**SSE pattern** (`_make_sse_stream`): runs the target in a background thread, captures stdout via a context-local queue (see `_ContextAwareStdout` + `_request_log_q`), streams each line as `data: {"type": "log", ...}`, sends final `{"type": "result", ...}` then closes. Concurrent streams isolated via `contextvars` — no shared lock.

**Server port**: locally auto-discovers from 8000. In Docker (`DOCKER_ENV=1`) binds `0.0.0.0` on `PORT` env var. `/health` for container probes.

**AI provider routing**: every AI request includes `model_id` + `provider_id`. Backend uses `provider_id` to pick the exact client class. `database/models.csv` is the single source of truth — no hardcoded model lists in TS or Python.

### Shell, routing & branding

- **Layout** (`DashboardLayout.tsx` + `AppSidebar.tsx`): a full-height left sidebar (brand/logo at top, then nav, then footer) beside a content column with its own top-navbar (global search, the sun/moon `ThemeSwitch`, the GitHub pill). The top bar carries no dataset facts: the 13F baseline, the source (SEC EDGAR), the version and the maker live once, in `BuildInfo` at the foot of the sidebar and of the phone menu. Its square is a state, not decoration: green when the baseline is the newest quarter on file, amber with "`<quarter>` filling in" when a newer one has filings but is not yet the baseline. The theme switch has two states (follow the OS, or its opposite): landing back on the OS scheme returns to "system" instead of pinning it. On desktop the **logo is the sidebar toggle** (no hamburger): clicking it collapses the rail to an icon-only strip and back; state persists across reloads via SidebarProvider's `sidebar:state` cookie (read by `readSidebarOpen()`). On phones the sidebar is hidden and navigation is a bottom tab bar (`MobileTabBar.tsx`): the doors that carry a `tab` label in `menuDoors.ts` (Filings, Trends, Funds, Stocks) plus a **Menu** tab that opens `MobileNav.tsx` (`aria-controls` = `MOBILE_NAV_ID`), a full-screen overlay (not a drawer) with every section in 44px rows. The bar marks the current section with `aria-current` and the gold top rule; a page only the menu lists marks Menu. A section's own pages count as it (`isActiveUrl`: `/stock/X` is Stocks). The layout reserves the bar's height under `main`, the toasts sit above it, and `scroll-padding-bottom` keeps focus clear of it. On phones both bars step aside while the visitor scrolls down and return on the first scroll up (`scroll-hide-top`/`scroll-hide-bottom`: a CSS scroll-state query on `html`, no script; browsers without it keep the bars in place, and a bar holding focus never hides).
- **Edge to edge and touch (Modern Web Guidance `form-factor-adaptation`, `navbar`)**. The page is `viewport-fit=cover`: the body pads by the side safe-area insets, and every fixed or full-screen layer pads by its own (the tab bar, the phone menu, the toasts, the top bar's top inset). A compact control in the top bar keeps its look and takes `touch-target`, which grows its hit area to 44px on a coarse pointer through `::after`; sidebar rows grow to 44px there too. Headings `h1`–`h3` wrap balanced, `p`/`li` pretty, and long words wrap (`overflow-wrap: break-word` on the body). Run `npx modern-web-guidance@latest legacy-scan app/frontend/src` after large UI changes.
- **Ways home and up**: the brand links home everywhere: the sidebar brand on desktop, the top bar's logo and the brand row of the `MobileNav` overlay on phones. Single-item pages (`/stock/:ticker`, a fund page) lead with a `Breadcrumb` and a back arrow: the arrow uses `useBack(fallback)` (return to where the visitor came from, the list only when the page was the entry point), and the page ends with `PageEnd` (next places to go + back to top). A metric the UI shows must be defined where it appears: the Smart Score panel and the `/stocks` Score tab link to the FAQ entry `what-is-smart-score` (`learnItem`), and `InfoTooltip` is a real button so a tap or the keyboard opens it.
- **Routes are centralised** in `src/lib/routes.ts` — `ROUTES` constants + builders (`stockPath`, `fundPath`, `stocksByIndustry`, `aiDiligenceFor`). **Never hardcode path strings**; a slug change happens in one place. Home `/` is the marketing **`Landing`** page (rendered inside the shell, so the sidebar persists); Latest Filings lives at **`/latest`**.
- **Logo assets** live in `public/`: `logo-mark.webp` (cyborg-bull mark, rendered by `BrandLogo` in the header/sidebar/landing for both themes — the transparent background reads on light and dark, so there is no theme swap) and the 512px `logo.png`, kept for social cards and JSON-LD. Plus `favicon-16/32.png` (transparent) and `apple-touch-icon.png` (on a dark navy tile, since iOS has no alpha). Raster assets are regenerated with ImageMagick (`magick`); there is no SVG source.
- **Colour roles** (`src/index.css`, HSL tokens), drawn from the logo: **royal blue** (`--primary`, hue 222-224) is action, focus and links; **horn gold** marks the current place: `--gold` the active tab underline (3:1 in light), the selected segment's inset underline and the 1px ring round the active nav row (a ring, never a stripe down one side of the rounded row), `--gold-bright` that row's wash, `--gold-text` the active nav icon and set stars (`text-gold-text`). Neutrals are cooled toward the logo's navy (hue 220-224); in dark the page is the navy lifted off black (`--background` #0e1320, mirrored by `THEME_COLOR` and the `theme-color` meta). Panel headers carry a faint primary wash. Status chips (`chip` + `text-positive|warning|negative`) get a 12% wash of their tone over `--card` **in dark only** (every tone ≥ 4.93:1); in light that wash fell to 2.13:1, so light keeps the neutral chip. A selected toned `Stat` (`tone="positive|negative"`) takes an **opaque** 14% wash over `--card` and a ring of its tone, never a translucent one (it composited over the grid's hairline ground and dropped labels to 3.8:1). Destructive red has two tokens: `--destructive` is the fill under white text (5.5:1), `--destructive-text` (`text-destructive-text`) is error text and icons, lighter in dark (≥ 4.91:1), where the fill red read 3:1 as text. The two benchmarks never share a look: S&P 500 grey `4 4` dashes, Nasdaq-100 amber (`--chart-3`) `8 3 2 3` dash-dot (`BENCHMARK_DASH`), and every label naming one carries its line key (`SeriesSwatch` with `dash`). Recheck the text tokens' ratios on `--muted`, the lightest ground, whenever a surface token moves. The fund list's "Filed" pill follows `filingFreshness`: green on the board quarter or past it, yellow up to two quarters behind, red beyond.
- **Accessibility floor (WCAG 2.2 AA, both themes)**. Hover and press **deepen** a filled control (`hover:bg-primary/90`), never `brightness-110` under white text. Never fade a control that stays operable (`opacity-50` on clickable rows fell to 2.2:1): mark the selection instead (check, underline, wash). A state needs a non-colour mark too (underline, edge, check, ring). Focus inside a clipping container (`overflow-hidden` grids, treemap tiles) is drawn inside the element (`-outline-offset-*`, `outline-foreground` on tinted tiles). Icon-only targets are at least 24×24 (`InfoTooltip` is `size-6`). Reduced motion is handled per component with `motion-reduce:` (accordion, switch thumbs, progress, pulses) and `lib/motion.ts` (`prefersReducedMotion`, `scrollBehavior`) for what CSS cannot reach; **never** a global `animation-duration: 0.01ms` rule. Tabs keep one font weight (a bolder selected tab widens and shifts its neighbours).
- **Platform rules (Modern Web Guidance)**. One live region: `StatusRegion` in `DashboardLayout` (id `APP_STATUS_ID`) announces page changes, and everything else speaks through `announce()` (`lib/announce.ts`): sorting (`ColumnHeader`, `CardSortBar`, the Stocks value grid via `sortMessage`), a filter's result count, the global search's and the FAQ's match counts (once typing pauses). While a native modal is open the page behind it is inert, so `announce()` writes into the region every `DialogContent` carries (`DIALOG_STATUS_ATTR`) instead; never add another `role="status"` or `aria-live`. A `StatGrid` of read-only figures renders a `dl` (each `Stat` a `dt` with its `dd` value and note); a grid of toggle cells passes `toggles`. Below `md`, a sortable table's cards get a `CardSortBar` bound to the same sort state. A long table below the fold sits in a `defer-render` section with `--defer-h` estimated from its rows (containment never goes on rows, never above the fold). Identifier and search fields spread `IDENTIFIER_INPUT` / `SEARCH_INPUT` (`lib/forms.ts`); a single CIK gets the numeric keypad, a CIK list keeps the text keyboard (some keypads have no comma). Modals use `closedby` (`any`, `closerequest`, `none`); where the browser lacks it (Safari) `DialogContent` applies the backdrop click and `none` by hand. `AlertDialogContent` is `role="alertdialog"`. The JS breakpoint of `ResponsiveTable` is `48rem`, Tailwind's `md`, so it follows the user's font size like the CSS. The body sets `font-size-adjust: 0.547` (Inter's measured x-height) so the fallback font does not reflow the page while Inter loads; `accent-color` is the primary blue. No image is the LCP on the measured pages (it is text), so nothing carries `fetchpriority="high"` except the brand mark. The top bar and the sidebar brand row are both 56px (`h-14`, matching `scroll-padding-top: 3.5rem`), the sidebar 15rem so the brand subtitle never truncates. `PageHeader` takes `titleAside` for a short note on the title's line (a fund's manager).
- **Where each platform rule applies.** Findable tabs (`TabsContent findable`, `hidden="until-found"`): Fund Ranking, Quarterly Trends (seven strategies of at most `limit` rows each), AI Settings, Funds Config; not the fund list (three orders of the same funds, find would only hit duplicates) nor Stocks (12,000 virtualized rows). A panel that becomes findable stays mounted, so its control ids come from `useId` (two tabs' labels must never share an id) and tests query the open `tabpanel`. `defer-render` only where a long table starts below the first viewport: the stock and fund holdings tables; Latest Filings and AI Ranking start near 325px, so they never get it. `CardSortBar` on every sortable table's cards: Latest Filings, the Stocks value grid, fund page, stock page, Fund Ranking (the open tab's sortable columns), Quarterly Trends; AI Ranking and Funds Config do not sort. `IDENTIFIER_INPUT` on every CIK, CIK list, website, ticker, CUSIP and API key field; names keep the browser defaults. `useStarred` is one store per kind over localStorage (`useSyncExternalStore`): a star set anywhere shows at once in every component of the page (Quarterly's starred-stock scope included) and in other tabs.
- **Position changes on screen.** The data's change tokens (`NEW`, `INCREASE`, `DECREASE`, `CLOSE`, `CLOSED`, `NO CHANGE`) stay as they are in the data layer, which compares them; what the screen shows goes through `changeLabel` (`lib/tone.ts`): sentence case ("New", "Increased", "Decreased", "Closed", "No change"), never a small all-caps label. A change drawn as a pill is always `ChangeChip` (`components/ui/ChangeChip.tsx`: `StatusChip` + `changeTone` + `changeLabel`, `suffix` for a figure), on every page (Latest Filings, the landing feed, the stock and fund tables, the stock page's 13D/G cards); `Delta` and the treemap tooltip print the same labels. There is one pill class, `.chip`: the old `.badge-*` classes are gone. A page's one-line scope note ending in a FAQ link is one paragraph (`MetaLine className="block"`, a space before the link), never `MetaSep` before the link, which would open a wrapped line on a phone.
- **Native overlays (Modern Web Guidance `dialog`, `persistent-toast-notifications`).** Every modal is the native `<dialog>` opened with `showModal()`: `ui/dialog.tsx`, `ui/alert-dialog.tsx` (Esc only, no light dismiss), `ui/sheet.tsx` (the mobile sidebar), `MobileNav`, `ConfirmDialog`, `AddFundDialog`, the database operations. Same exported API as before (`Dialog`, `DialogContent`, …, controlled `open`/`onOpenChange`). Never add `role="dialog"`, `aria-modal`, a focus trap, `inert` toggling or an Esc handler: the browser does it and returns focus to the opener. The control to focus on open carries `{...DIALOG_AUTOFOCUS}` (`lib/dialog.ts`), which `DialogContent` turns into the real `autofocus` attribute just before `showModal()`: React's `autoFocus` prop never reaches the DOM and a lowercase `autofocus` prop draws a React warning, so without it `showModal()` would focus the first element instead; in a destructive confirmation it is the safe action. Scroll is contained with `overscroll-behavior` on the dialog and its `::backdrop`, never `overflow: hidden` on the body. Toasts are `ui/toast.tsx` (`Toaster`, `toast.success/error(message, { description })`): manual popovers, stacked, with a close button and a timeout paused on hover or focus, queued while a modal is open, read to screen readers through `announce()`. `@radix-ui/react-dialog`, `@radix-ui/react-alert-dialog` and `sonner` are uninstalled. Tooltips, selects, tabs and the accordion stay Radix (owner's choice), as does the `.dark` class theme. jsdom has no top layer: `src/test/setup.ts` polyfills `showModal`/`close` and the popover methods. `StarButton` takes `subject` (a ticker or fund) so each star's name says what it stars ("Add NVDA to starred"). `VirtualList` takes `tableRows={{ rowIndexOffset }}` to expose a virtualized grid as table rows with `aria-rowindex` (the page sets `role="table"`, `aria-rowcount` and the cell roles): the Stocks Score and Value grids.
- **Shared UI primitives — compose, never re-write.** Every recurring visual pattern has one component; pages compose them instead of copying markup or class strings: `PageHeader` (the `<h1>` row: icon or logo slot, subtitle, actions), `Panel` (`.frame` card with a heading header row and an `aside`), `StatGrid` + `Stat` (KPI, counter and filter cells; `onClick`/`active` make a toggle cell, `tone` colours its selection), `Field` (label above a control) and `ControlBand` (the ruled band of fields above a result), `StatusChip` (tone pill), `TextLink` / `FaqLink` / `MetaLine` + `MetaSep` (inline links and muted caption lines, also a page's one-line scope note under its header; `MetaSep` is a hairline, also between the items of a `status-line`), `ResponsiveTable` (table on desktop, card list below `md`, wrapped in `TableFrame`), `ConfirmDialog` + `DetailList` (confirm-before-acting dialog and its boxed label/value summary), `SeriesSwatch` (the key of a chart series: a square, or with `dash` the dashed line a benchmark is drawn with) — all in `src/components/ui/` — plus `LogoPlate` (`src/components/LogoPlate.tsx`), `TickerLink` (`EntityLinks.tsx`: **every** stock shown as a ticker — logo plate and bold symbol, linked to its page — in tables, lists and panels alike), `IndustryLabel` (a stock's industry, falling back to its sector: Latest Filings and the Stocks score table), `SmartScorePill` (the stock's score in a page header, right of the ticker: stock page and Stock Due Diligence), `CurveSpark` (a cumulative path against both benchmarks, drawn in their chart colours and dashes: the Fund Ranking rows and the landing's top funds), `QuarterMoves` (a fund's new/added/trimmed/sold-out positions), `GitHubLink` (the repository pill with its live star count, read from the GitHub API at most every 6 hours per browser; `REPO_URL` lives in `lib/config.ts`, except in the Node-side `aboutContent.ts`/`seo.ts`), `ThemeSwitch` (the sun/moon switch, `role="switch"`), `BuildInfo` (baseline, source linked to EDGAR search, version; `compact` for the collapsed rail) and the tone helpers `toneClass`/`signTone` (`src/lib/tone.ts`, the only ones). Tooltips render in a portal (`ui/tooltip.tsx`), so a scrolling table or a clipped panel never cuts them. Need a variant? Add an optional prop to the primitive when two call sites need it; never fork a local copy.
- **Mobile tables → cards**: wide data tables are unusable on phones, so below `md` each becomes a stacked card list through `ResponsiveTable` (Dashboard, StockBrowser, FundPortfolio, QuarterlyTrends, StockAnalysis, AIRanking, FundsConfig, FundRanking). Inside findable tab panels (Fund Ranking, Quarterly Trends) it takes `singleLayout`: it mounts only the layout matching `(min-width: 768px)` (`useSyncExternalStore` over `matchMedia`), because every findable panel stays mounted and two layouts per panel cost tens of thousands of nodes and seconds of main thread; elsewhere both render and CSS picks one. Each card shows the same metric the table ranks by, under the same label (the tab's first column on Fund Ranking), never a fixed one. A table with a visible title names its scroll region through `labelledBy` (the caption's id); the fund or stock cell of a ranking row is `<th scope="row">`.
- **Floating layers and modals.** Radix select menus and tooltips portal through `usePortalContainer()` (`lib/portalContainer.ts`): into the open native `<dialog>` when there is one, into the body otherwise. A layer portalled to the body while a modal is open is inert and below the top layer, so it can be neither seen nor chosen; a new floating primitive must do the same. In a modal, a validation error is shown next to its field (`aria-invalid`, `aria-describedby`, focus on the field), never as a toast: toasts wait until the modal closes.
- **Platform rules applied in the audit (Modern Web Guidance `accessibility`, `html`, `css-layout`, `performance`).** Styled `<ol>`/`<ul>` keep `role="list"` (Safari drops list semantics under `list-style: none`; the lint's `no-redundant-roles` is disabled on that line only). A pressed toggle shows a check and a forced-colors border, not colour alone. Removing the focused control moves focus to the control it relates to. A chart's figures are also in a `<details>` data table with a caption. Search comboboxes keep focus in the input (`aria-activedescendant`); on phones their results sit in the flow of the sheet with one scroller. Content that loads late reserves its space (Landing top funds, Latest Filings counters): no layout shift. `defer-render` and its size estimate apply only when the section starts below the first viewport, with separate estimates for cards and table. Data that a page does not show is not fetched (Due Diligence analyses all funds only on request; the header's GitHub stars only at the breakpoint where the pill is visible, with `priority: "low"`); a per-fund loop never refetches shared metadata.
- **Test setup.** jsdom polyfills in `src/test/setup.ts` are permanent assignments, never `vi.stubGlobal`: a test that restores its own stubs with `vi.unstubAllGlobals()` would delete them for every later test in its file.
- **Shared search**: in-page search boxes filter through `matchesQuery()` (`src/lib/utils.ts`) — case-insensitive, null-safe, empty-query-matches-all. Latest Filings narrows to starred items with the `StarredFilterToggle` row. Quarterly Trends is laid out in three bands instead: the observation scope (quarter, all tracked or starred funds — which recomputes every signal — and all or starred stocks — which only narrows the list), the research question (the seven strategy tabs with the active question, its fixed constraint and its backtest link) and the results view (table filters and the active sort). (The top-bar `GlobalSearch` is separate — it does ranked scoring, not a boolean filter.)

### GitHub Pages

Static build via `npm run build:gh-pages`:

- **Hidden pages** in GH Pages (route unreachable + sidebar entry removed): `/funds-config`, `/ai-settings`, `/database`
- **Disabled pages**: `/ai-ranking`, `/ai-diligence` show `FeatureNotAvailable`
- CSV bundled into `dist/database/` via `scripts/copy-database.mjs`
- **Static pre-render**: the `staticSeo` Vite plugin (`vite.config.ts`, gh-pages only) writes one HTML file per public route listed in `src/lib/pageMeta.ts` (`PUBLIC_PAGES`, also the source of each page's live `usePageMeta` title/description), each with its own head (canonical, Open Graph, JSON-LD) and a static body the SPA replaces on mount; `/learn` carries the full Q&A. From the newest quarter's CSVs it also writes `dist/stock/<TICKER>.html` (only stocks held by ≥`MIN_HOLDERS_FOR_PAGE` funds with a dot-free ticker — the static host would read `.B` as an extension) and `dist/funds/<Fund Name>.html`, linked from the `/stocks` and `/funds` hubs (`src/lib/entityPages.ts`; titles mirror StockAnalysis/FundPortfolio). It also emits `dist/sitemap.xml` (dated from the data CSVs; the build fails if it lists a URL with no file) + `dist/robots.txt`. **Files are flat (`dist/latest.html`), never `dist/latest/index.html`**: without the file, GH Pages answers the route with the SPA's `404.html` and a real HTTP 404 that search engines drop; with a folder index it 301s to the trailing-slash URL and splits the canonical. Caveat: under the GH Pages _project_ path, `robots.txt` isn't host-root so it's not authoritative until the custom domain is live.
- SPA routing: `public/404.html` redirects to `index.html` with path encoded as query
- Config: `app/frontend/src/lib/config.ts` (`IS_GH_PAGES_MODE`, `BASE_PATH`, `DATABASE_URL`, `API_BASE`)

### Docker

Three-stage Dockerfile (Node frontend build → Python deps venv → slim runtime as UID 1001; base images pinned by digest). `compose.yaml` runs app + Postgres. Volumes: `database/`, `__llmcache__/`, `__reports__/`, `.env`. `entrypoint.sh` seeds DB from `database-seed/` on first run. `scripts/docker_up.py` probes a free host port (loopback bind, never `0.0.0.0`) before `docker compose up`.

### Modules at a glance

- **`app/scraper/`** — SEC EDGAR retrieval. `sec_scraper.py` lists a CIK's 13F-HR, 13D/G and Form 4 filings through the submissions API (`data.sec.gov`) and downloads each from its index page on `www.sec.gov` (`-index.htm`, then `-index.html`, then `-index-headers.html`, since EDGAR's CDN at times answers 404 for one or two of them), with tenacity retries + custom User-Agent. The data document is picked by its EDGAR document type (`FILING_SPECS`: the 13F's `INFORMATION TABLE`, the form itself for a 13D/G or Form 4), read from the index page's document table or the header page's SGML, never by its position among the links. `xml_processor.py` parses 13F XML into DataFrames.
- **`app/analysis/`** — `quarterly_report.py` (delta shares/values, NEW/CLOSE positions), `stocks.py` (multi-fund consensus), `non_quarterly.py` (13D/G + Form 4 integration), `performance_evaluator.py` (HBR), `smart_scores.py` (the smart-score core: composite 1-10 from **institutional signals only** — breadth/momentum percentiles + conviction with a capped +10/high-conviction-entry bonus; deliberately NO sell-side analyst inputs, that's the product stance. Pure compute, NO persistence: the backtest derives it per point-in-time frame and the UI mirrors it in TS (`lib/smartScore.ts`) on the fly, like every other consensus metric).
- **`app/stocks/`** — CUSIP→Ticker via fallback chain: yfinance → OpenFIGI → TradingView. Reverse ticker→CUSIP (Form 4 path) via FMP (requires `FMP_API_KEY`). Industry classification via `app/stocks/classification.py::resolve_industry`: same issuer already in stocks.csv (exact Company name, else the rows sharing the CUSIP's 6-character issuer code when they agree) → yfinance → LLM pick from the `sector_hierarchy.csv` vocabulary (JSON schema; enum-constrained except on Gemini, which 400s on enums over ~100 values, so membership is also checked in code): Gemini `gemini-3.5-flash-lite` first, Groq `GroqClient.DEFAULT_MODEL` fallback when `GOOGLE_API_KEY` is missing or Gemini fails/answers off-vocabulary; a `Shell Companies` answer is only kept for blank-check-looking names, otherwise the same provider is re-asked once without that label. The stored issuer goes first because Yahoo reclassifies issuers over time: a fresh lookup for a new share class (QVCG beside QVCGA) disagreed with its siblings and broke the one-Industry-per-Company test that gates the scheduled fetch, which passes `GOOGLE_API_KEY`/`GROQ_API_KEY` so the LLM step runs in CI too. Maintains `stocks.csv`. Public endpoints that refuse non-browser clients (Nasdaq, StockAnalysis, TradingView search, Yahoo search) are called only through `app/stocks/utils/browser_http.py::browser_get`; never set a browser `User-Agent` by hand. TradingView's price bars come from its undocumented chart WebSocket through our own client, `app/stocks/utils/tradingview_ws.py::fetch_bars` (it replaced `tradingview-datafeed`, yanked from PyPI): one connection tries every exchange in turn, an unknown symbol is an empty answer, and a refused or broken connection raises so the price cache does not record a miss. `PriceFetcher` uses a separate chain: yfinance → TradingView → Nasdaq (Nasdaq covers mutual funds others miss).
- **`app/ai/`** — Multi-provider LLM. `agent.py` runs **two-phase analysis**: (1) the LLM picks relative metric weights, which code normalizes into a 0-100 Promise Score over rank-transformed metrics; (2) for the top stocks the LLM supplies only a risk score (industry comes from `stocks.csv`, else YFinance), while Momentum/Low-Volatility scores are computed from daily price history in `app/analysis/price_scores.py` (12-1 return and annualized volatility, cross-sectional 1-100 percentiles, 50 when history is short). Clients in `clients/`: Google Gemini, Groq, NVIDIA, OpenRouter, Z.AI.
- **`app/backtest/`** — Strategy backtester. `strategies.py` defines the seven `/quarterly` screens as `StrategySpec`s (Smart Score first, then Avg Portfolio, Consensus Buys, New Consensus, Big Bets, Increasing, Decreasing) — each mirrors its tab's default sort + filters; all but Avg Portfolio take **top 30**. Smart Score ranks by the score core the engine derives lazily on each point-in-time frame (`app/analysis/smart_scores.py::score_core`). `engine.py` reconstructs each screen point-in-time per quarter (reusing `app/analysis/stocks.py` aggregation — NOT the non-quarterly-merged view), weights every screen by `Avg_Portfolio_Pct` normalized to 100% (so strategies differ in _what_ they hold, not _how_ it's weighted), holds filing-date→next-filing (a holding that stops trading mid-window is valued at its last known price; only names with no entry price are dropped), and computes returns vs the **S&P 500** (`BENCHMARKS`, extensible to more indices; `run_backtest`, long-format rows); `min_holders_for_quarter` = ceil(funds/10) per quarter. `price_cache.py` persists `(ticker, date)→price` (gitignored `__pricecache__/`) so regeneration after a fund-list change is near-instant. `report.py` writes `database/performance.csv`. Run via `pipenv run gen-strategy` or updater option 11. Compute is offline → the CSV is bundled for GH Pages; the `/performance` page only reads it (no PriceFetcher in TS).
- **`app/api/`** — FastAPI routers, each `include_router`'d by `app/server.py`: `ai.py` (Promise Score / due-diligence, blocking + SSE), `admin.py` (filing fetches, ticker/CUSIP corrections, NASDAQ ticker-change apply, quarter-gap report), plus `me.py`/`api_keys.py`/`starred.py`. Shared infra lives in `common.py` (rate limiter, request validation, JSON-safe serialization) and `sse.py` (the per-request stdout-capture wrapper — imported on the boot path so it installs once). `server.py` keeps only app setup, static-file/SPA serving, and the quarter-listing routes.
- **`app/database/`** — CSV data-access layer, a package split into `quarters.py` (quarter discovery + 13F loaders), `stocks.py` (stocks.csv CRUD, the stocks lock, ticker cascades), `funds.py` (hedge-fund add/delete/restore). The package `__init__` owns the shared constants (`DB_FOLDER`, `*_FILE`) + path-safety helpers and re-exports everything, so `from app.database import X` is unchanged. Submodules read `DB_FOLDER` as `_db.DB_FOLDER` (call-time) so tests can monkeypatch it.

### Key frontend files

- `src/lib/data/*.ts` — the data layer: CSV reads (`fetch.ts`, `quarterData.ts`, …), the filing register overlay (`filingRegister.ts`) and the analysis (`analysis.ts`); `src/lib/dataService.ts` re-exports them as the single import point
- `src/lib/smartScore.ts` — TS mirror of the Python smart-score core (`smartScoreComponents`/`withSmartScores`, applied by the quarter loaders) + the score tone/chip class helpers; parity with Python pinned by hand-computed percentile tests
- `src/lib/strategies.ts` — the seven `StrategyDef`s (tabs, icons, sort keys) pinned to `tests/fixtures/strategies.json`; regenerate the fixture with `pipenv run python scripts/gen_strategy_definitions.py` after changing the Python specs
- `src/lib/routes.ts` — single source of truth for route paths (`ROUTES` + `stockPath`/`fundPath`/… builders)
- `src/hooks/useResearchState.ts` + `src/components/ResearchProvider.tsx` + `src/hooks/useResearchScrollRestoration.ts` — research context for the app session (in memory, never storage): controls opt in with a stable key (`useResearchState(key, initial)`, `useSortState(defaultKey, defaultDir, researchKey)`) scoped per pathname, and scroll (window, desktop `main`, `VirtualList` with `scrollKey`) is saved per history entry and restored on Back/forward once the content has grown back. Explicit URL parameters still win over remembered state; a fresh navigation starts at the top.
- `src/lib/aiClient.ts` — SSE calls to `/api/ai/*`
- `src/components/ModelSelector.tsx` — reads `models.csv` via `getModels()`; `CLIENT_TO_PROVIDER_ID` maps CSV `Client` column to provider IDs
- `src/components/TerminalOutput.tsx` — macOS-style streaming terminal
- `src/pages/` — Landing (home `/`), Dashboard (Latest Filings, `/latest`), QuarterlyTrends, StrategyPerformance (`/performance`), FundRanking (`/ranking`), Learn (FAQ, `/learn`), About (`/about`), FundPortfolio, StockBrowser, StockAnalysis, AIRanking, AIDueDiligence, FundsConfig, AISettings, DatabasePage
- `src/pages/FundRanking.tsx` + `src/lib/fundRanking.ts` — `/ranking`, every tracked fund ranked over `fund_performance.csv` by **return per year** (`annualReturn`: the cumulative return over the fund's own observed quarters, `(1 + cum)^(4/n) - 1`, so records of different length compare on one scale; none under `MIN_ANNUALIZED_QUARTERS` = 4 quarters, which rank last). Each tab is its own question and **opens sorted by its own measure** (`TAB_SORT`), which leads its columns in medium weight; a header click re-sorts within the tab. **Returns** ranks by %/yr (with the `CurveSpark` path against both benchmarks, cumulative, excess vs the Nasdaq-100 then vs the S&P 500 (`excessNasdaq`, null when the file lacks the Nasdaq columns for any of the fund's quarters), the window's last quarter with its excess). **Risk** ranks by consistency = mean quarterly excess over its sample deviation (then %/yr, max drawdown from the starting book on quarter-end values, volatility = quarterly deviation × 2, quarters ahead; no worst-quarter column, which on quarterly data repeats the drawdown). **Portfolio** ranks by AUM (from each fund's newest 13F via `portfolioStats`: AUM, positions with a ticker's CUSIPs counted once, top-10 weight, turnover = the smaller of buys and sales at reporting prices over the book; loaded only when the tab opens). A fund missing quarters is ranked on the ones it has, against the benchmarks over those same quarters, and marked `n/NQ`: its excess compares, its raw return covers a shorter window. Wherever both benchmarks are listed, the Nasdaq-100 comes first and the S&P 500 last, next to the excess measured against it. Display-only, so no Python twin. The window label starts at the quarter of the first starting book (`previousQuarter`), like the fund pages' chart.
- `src/components/EquityCurveChart.tsx` + `src/lib/equityCurve.ts` — multi-series cumulative-return curve for the `/performance` page (one line per strategy + benchmark, toggled via pills). Benchmarks come from `app/backtest/engine.py::BENCHMARKS` (S&P 500 via SPY, Nasdaq-100 via QQQ); the first is the anchor of every strategy's excess, and each has its own colour and dash (`SERIES_COLORS`, `BENCHMARK_DASH`). End labels print the value in the text colour beside the series name (a figure in the series hue fell below 4.5:1). `buildChartData` + `seriesColor` are the pure transforms (kept out of the component file for fast-refresh); the long CSV is parsed into per-series records by `parsePerformanceRows` in `dataService.ts`.
- **Single-item pages share one reading order**: header, a one-line `MetaLine` scope note, a `StatGrid` KPI row (cells top-aligned), the quarter's moves, then the detail table. `src/pages/FundPortfolio.tsx` (fund): KPIs (AUM, positions, %/yr, last quarter vs S&P 500, top-10 weight, turnover, ranking), holdings and sector maps beside `QuarterMoves` (tickers), holdings table. When the fund has no 13F on file for the quarters just before the one shown, its changes span them (the comparison falls back to its previous filing): `comparisonBasis` (`lib/quarters.ts`) derives the basis and the skipped quarters from the fund's quarters on file, the scope note says so and the moves panel is labelled with the real interval (`2025 Q4 → 2026 Q2`). `src/pages/StockAnalysis.tsx` (stock): KPIs (holders, total held, position change, net buyers, average weight, Smart Score), `RecentStockFilings` (the stock's 13D/G and Form 4 since the last 13F, as a row of cards; past four, "Show all" opens the rest in place, since Latest Filings has no per-stock view to link to), `HolderMoves` (the four kinds of move as columns, each fund with the money moved and its %/yr), the Smart Score panel, the price chart (server build only), the holders table with each fund's %/yr. The moves panels are one frame (`MovesPanel` in `QuarterMoves.tsx`); a group's count is a toggle that filters the table, with the groups defined once in `src/lib/moves.ts` (`MoveFilter`, `HOLDER_MOVE_PICK`). The fund ranking reaches every page through `useFundRanking` / `useAnnualReturns` (`src/hooks/useFundRanking.ts`, one query cache). The static build hides the stock page's AI Due Diligence button; the AI pages themselves show their bundled samples under `LocalOnlyNotice`. `changeTone` (`lib/tone.ts`) maps a change type (NEW, INCREASE, DECREASE, CLOSED) to its chip tone. A `TabsContent` whose panels are cheap to mount can be `findable`: inactive panels stay in the page as `hidden="until-found"`, so find in page reaches them and opens their tab (`beforematch`); used by the Fund Ranking tabs.
- `src/pages/Learn.tsx` (FAQ) + `src/lib/faqContent.ts` (content as plain data) + `src/lib/seo.ts` (React-free helpers: `canonicalUrl`, `buildFaqJsonLd`/`buildBreadcrumbJsonLd`, `renderFaqStaticHtml`) + `src/hooks/usePageMeta.ts` (per-route title/description/canonical/OG + JSON-LD for the live SPA, no `react-helmet`). The canonical origin is the single constant `SITE_ORIGIN`/`SITE_BASE` in `seo.ts` — switching to a custom domain is one edit (keep `SITE_BASE` in sync with `BASE_PATH`).

### Database (CSV files)

All in `database/`:

- **`hedge_funds.csv`** — curated tracked funds. Columns: CIK, name, manager, **Denomination** (exact legal name for non-quarterly matching — see Footguns), additional CIKs (comma-separated; used ONLY for non-quarterly filings by design, never for 13F fetches), URL.
- **`models.csv`** — available AI models (id, description, provider). Editable at runtime.
- **`stocks.csv`** — CUSIP → Ticker → Company. Auto-sorted on exit.
- **`non_quarterly.csv`** — recent 13D/G + Form 4 activity.
- **`{YEAR}Q{N}/`** — per-fund 13F per quarter (one CSV per fund).
- **`sector_hierarchy.csv`** — Yahoo Finance sector → industry mapping, derived empirically from `stocks.csv` after the classification backfill. The Sector for any stock is derived at read time by joining this file on the Industry column.
- **`filing_anomalies.csv`** — the filing register: one row per flagged filed row (Quarter, Fund, Filed_CUSIP, Filed_Company) with the funds' reference price, `Status` (`auto-corrected`, `corrected` by hand, `carried`, `dismissed`, `open`), `Kind` (`cusip`, `value`, `shares`, `carried`) and the restated `Shares`/`Value`/`Delta_Shares`/`Delta_Value`/`Delta`. Written by `pipenv run check-filings` (also run by the scheduled fetch), which never rewrites a decided row (`corrected`, `dismissed`, and `auto-corrected` CUSIP moves, which stop looking anomalous once regenerated); automatic `value`/`shares` restatements and `carried` rows are recomputed on every scan, so a detector change reaches old rows, but a recomputed row whose figures moved less than 1% keeps its written form, so late filings nudging the funds' median do not rewrite the file. A `cusip` row takes effect on `pipenv run regenerate <fund>`; the others on the next load. Every field is double-quoted. Bundled to GH Pages.
- **`splits.csv`** — stock-split registry: one row per (Quarter, Date, CUSIP, Ticker, Factor). A `Date` is the provider's ex-date; an empty one marks a row inferred from holder agreement, which is the kind worth double-checking. `gen-splits` is **incremental** — it rescans only the quarters it is given (newest by default) and carries every other quarter's rows over untouched, so hand-added rows survive unless their own quarter is rescanned. Consumed by `generate_comparison` so both quarters are compared on the same share basis.
- **`fund_performance.csv`** — one row per (fund, quarter) with the fund's **Holding-Based Return** (start-of-quarter 13F book, value-weighted price change, split-corrected via `factors_between`) and the S&P 500 over the same window, plus both cumulative; `nasdaq_return`/`nasdaq_cum_return` add the Nasdaq-100 (QQQ) over the same windows as a second reference (it never anchors an excess). Built offline by `app/analysis/fund_performance.py` (also the engine behind the CLI's `PerformanceEvaluator`, so both report one number). Reported prices arrive already restated by the filing register (see _Filed figures are corrected on top_); this module never corrects a filed price itself. A split is applied on whichever basis the prices are actually on (`_nearest_basis`) — some funds file post-split share counts before the ex-date, so dividing by the registry factor blindly double-applied it. Exits are priced at the other funds' quarter-end median, then the market (`__pricecache__/`, last trade for delisted names); what stays unpriced counts flat and is reported as `unpriced_weight` (the UI flags quarters above 5%). A missing S&P 500 window fails the run rather than blanking every later cumulative. Drawn by `FundPerformancePanel` on every fund page (fund, S&P 500 and Nasdaq-100 in the KPIs, chart and quarter table; the estimate's caveat sits in the fund's own box) and baked into the static fund pages, labelled an _estimate_: no dividends, fees, shorts, options, cash or intra-quarter trades, top 100 positions. The fund page leads with the quick read (AUM, positions, %/yr, last quarter vs the S&P 500, top-10 weight, turnover, ranking position), then the holdings and sector maps beside `QuarterMoves` (new/added/trimmed/sold out: counts that filter the table, largest tickers as `TickerLink`s), then the full holdings table. Known gaps: CUSIP changes are not linked here, PRN rows that exit use the issuer's stock price, and the market fallback is the day's mid, not the close. The funds are pre-selected on performance and the sample is short (one market phase), so `/ranking` states that caveat on the page, marks funds measured on fewer quarters and flags low price coverage; read it as descriptive, not as evidence of skill.
- **`performance.csv`** — multi-strategy backtest in **long format**: one row per (series, consolidated window), where a series is a strategy or a benchmark (`series_type`/`series_id`). Carries per-window + cumulative return, plus (strategies) stock count, excess vs SPY, turnover. Regenerated by `pipenv run gen-strategy` / updater option 11; bundled to GH Pages and read by the `/performance` page.

## Frontend: Global Search & Company Logos

- **`app/frontend/src/components/GlobalSearch.tsx`** — top-bar search across tickers, companies, fund names and managers. Substring scoring with prefix priority, grouped dropdown, keyboard nav (`⌘K`). Builds its index from `getStocks()` + `getHedgeFunds()` (no extra fetch).
- **`app/frontend/src/components/CompanyLogo.tsx`** + **`companyLogoUrl.ts`** (stocks) and **`FundLogo.tsx`** + **`faviconUrl.ts`** (funds) — each tries a list of sources in order through `useFallbackSrc` (which starts over when the ticker or fund changes), then falls back to a monogram. Stocks: a logo uploaded to Cloudinary (`stocks/logos/<TICKER>.png`, for tickers FMP has no logo for), then the Cloudinary fetch of Financial Modeling Prep's public symbol logo (`cloudinaryFetch`, `w_{2×size}`, `f_auto`), then FMP directly. Funds: a logo uploaded to Cloudinary for the fund's CIK (`funds/logos/<CIK>.png`, the 10-digit CIK of `hedge_funds.csv`, for funds with no website to take a favicon from), then the curated favicon uploaded for its website's host (`funds/favicons/<host>.png`), then icon.horse through the Cloudinary fetch, then icon.horse directly; `FundLogo` takes the fund (`cik` + `url`). Uploaded assets are untransformed (strict transformations never refuse them), square PNGs sized for retina (96px covers the largest 48px logo), and only requested for a name their manifest lists: `src/data/curatedLogos.json` (tickers), `src/data/curatedFundLogos.json` (CIKs) and `src/data/curatedFavicons.json` (hosts). The uploads are made by hand and most names have none, so requesting one for every fund logged a 404 per missing one in the console (the one failing Lighthouse Best Practices check). Rerun `pipenv run gen-logos` (`scripts/gen_curated_logos.py`, which lists the three folders through the Cloudinary Admin API; needs `CLOUDINARY_API_KEY`/`CLOUDINARY_API_SECRET`) after uploading or deleting one. FMP and icon.horse send `Access-Control-Allow-Origin: *`, so the direct fallbacks still feed the dark/light plate detection. In local dev the uploads and the direct sources are used, never the fetch CDN. The `cloud_name` is hardcoded in `config.ts` (it's public by design). Logos are cached at the CDN edge after first fetch.
- **Cloudinary security**: Strict transformations ON, with `dokson.github.io` whitelisted in _Allowed strict referral domains_. _Allowed fetch domains_ restricted to `images.financialmodelingprep.com`. Source pivoting and arbitrary new transformations are blocked: an explicit format such as `f_webp` is refused, and `f_auto` can resolve to a variant the account refuses (JPEG XL in Chrome at a size never requested before: `x-cld-error: Transformation …,f_jxl,… is not allowed`, a 401). That is why every CDN URL is followed by its original source; never drop the direct fallback. Testing the preview locally, the Referer is `localhost` and Cloudinary refuses every transform: rewrite it to `https://dokson.github.io/` (Playwright `page.route`) to see what production gets.
- **`excluded_hedge_funds.csv`** — funds intentionally not tracked, with CIKs (re-add by moving rows back to `hedge_funds.csv`).

## Data updates / GH Actions automation

Workflows in `.github/workflows/`:

**`.github/workflows/filings-fetch.yml`** — Tuesday to Saturday at 00:00 UTC (01:00 Italian time, 02:00 under summer time). Fetches new filings, commits to **`automated/filings-fetch` branch** (NOT master). Opens GitHub Issues for unidentified filers. To merge: review the branch's diff, then merge into master. Runs without LLM keys, so a new security the issuer lookup and yfinance cannot classify is saved with an empty Industry.

**`.github/workflows/deploy-pages.yml`** — Triggers on push to `master` when `app/frontend/**` or `database/**` change. Builds `--mode gh-pages`, deploys via `actions/deploy-pages@v4`. Requires Settings > Pages > Source = "GitHub Actions".

**`.github/workflows/run-tests.yml`** — Python + frontend test suites on push/PR (and manual dispatch).

**`.github/workflows/lint.yml`** — Ruff + format check + pyright + oxlint + oxfmt check + tsc on push/PR. Blocks merging if dirty.

**`.github/workflows/docker.yml`** — `docker build --check` (BuildKit's Dockerfile linter) + `compose config` + image build and healthcheck smoke test, on changes to the Docker files or `app/`.

**`.github/workflows/refresh-badges.yml`** — every 4h, purges GitHub's Camo cache for README badges that render as broken.

**`.github/workflows/popularity-refresh.yml`** — monthly (1st, 05:00 UTC) popularity refresh of the excluded funds.

**`.github/workflows/dependabot-automerge.yml`** — auto-merges Dependabot PRs.

## Branch hygiene

- **Solo maintainer pushes directly to `master`** — CI (lint + tests) still runs on every push. **External contributors must open a PR**; see [`CONTRIBUTING.md`](./CONTRIBUTING.md) for the full flow.
- **`automated/filings-fetch` is bot-owned.** Don't commit hand changes there; they get overwritten.
- **Feature branches**: short imperative name (`feat/portfolio-tracker`, `fix/sse-leak`).
- **Before pushing**: `pre-commit run --all-files` should pass clean.

## Conventions

### Tests earn their place

A test stays in the repo only if it would catch a bug a user or a downstream consumer could plausibly hit: a behavior, a boundary, an invariant, an error path, a precedence rule, a regression that already happened. Every test costs run time and maintenance on every later change, so one that only adds coverage is a cost with no return.

Don't keep (and don't add) tests that:

- pin wording, log text, CSS classes, file layout or other incidental details a refactor may change freely;
- check wiring, forwarding or that a mock was called with what the code passed it;
- restate the implementation, or assert a constant equals itself;
- only check that something doesn't raise, returns non-empty, or "has length > 0";
- repeat a case another test already covers on the same code path.

When a change needs proof, prefer a throwaway script or a manual run over a permanent test. When a permanent test is warranted, write it first and watch it fail for the expected reason: a test you never saw fail doesn't prove the change works. A golden fixture or parity test that keeps two implementations in lockstep (Python/TS) is useful by definition.

### Done checklist

Before marking a task complete:

- [ ] Any new test guards a plausible bug and was seen failing first; no coverage-only tests added
- [ ] All tests green: `pipenv run test` + `cd app/frontend && npm test`
- [ ] Type-check clean: `pipenv run pyright` (config in `pyrightconfig.json`)
- [ ] Lint clean: `pipenv run lint && cd app/frontend && npm run lint && npm run type-check && npm run lint:md`
- [ ] Format clean: `pipenv run format` and `cd app/frontend && npm run format`
- [ ] The changed behavior was exercised (test, script or real run), not assumed

### Docstrings

Every Python function and method has a docstring. Triple-double-quote, description on its own line:

```python
def my_function():
    """
    Description of what this function does.
    """
```

Not inline `"""description"""`. No exceptions.

### Inline comments

Default to no inline comments — clear naming should carry the WHAT. Only add one when the WHY is non-obvious: a hidden constraint, a subtle invariant, a workaround for a specific bug, behavior that would surprise a reader. Never restate what the next line already says, never leave stale/obvious `# TODO`s, and never reference the current task, PR, or issue number (that belongs in the commit message, not the code). Keep the ones you do write to a single short line — no comment blocks.

### Formatting

Two formatters only: `ruff format` for Python, `oxfmt` for everything else (TS/JS, JSON, CSS, YAML, TOML), configured once in the root `.oxfmtrc.json`. Run it repo-wide with `cd app/frontend && npm run format`. Markdown is linted, not reformatted: `markdownlint-cli2` (root `.markdownlint-cli2.jsonc`, also read by the VS Code extension) fixes what it can in the pre-commit hook and fails CI on the rest (`npm run lint:md`). Its rules: no line-length limit (paragraphs stay on one line), `_underscore_` emphasis, tables with spaced pipes (`| a | b |`). The generated agent copies (`.claude/`, `.github/skills/`, …) are skipped: fix the `.agents/` source. README's excluded-funds list is written by `app/utils/readme.py`, so its output must pass the same rules.

### Encoding

UTF-8 everywhere. Standard streams are switched once, in `app/utils/encoding.py` (run by `import app`), so no entry point needs `python -X utf8`. Text file I/O passes `encoding="utf-8"` explicitly; ruff `PLW1514` enforces it, because on Windows the default is the locale codepage. pandas already defaults to UTF-8.

### Language

All code, comments, docstrings, commit messages, and user-facing strings: **English only**.

### Tooling choices

- **Python**: `pyright` for types, `ruff format` for formatting, `unittest` for tests (use `subTest` for cases, no pytest fixtures), `pathlib` and `X | None`, `pipenv run` for every tool. Docstrings follow _Docstrings_; an `Args:`/`Returns:` block is welcome.
- **TypeScript**: `oxlint` + `oxfmt`, `vitest`, `tsc -b` strict; tests sit next to the source as `*.test.ts(x)`.
- **Coverage**: no percentage target, and none to protect: see _Tests earn their place_.

### Code patterns

- **AI clients**: subclass `AIClient` (`app/ai/clients/base_client.py`). Same interface, different APIs.
- **Retries**: `tenacity` library, exponential backoff. Used in scrapers and AI clients.
- **Validation loop**: `AnalystAgent` validates every AI response in code and retries invalid ones (weights 7×, scores and due diligence 5×).
- **LLM I/O formats**: prompt _inputs_ are TOON (`toon_format.encode`, ~2.4× smaller than JSON — matters under Groq's tokens/min limit); _outputs_ are JSON enforced by the provider. Each prompt module exports its strict JSON Schema (`WEIGHTS_SCHEMA`, `SCORES_SCHEMA`, `DUE_DILIGENCE_SCHEMA`), passed as `generate_content(..., response_schema=...)`. `AIClient._generate_with_structure` tries provider-enforced schema → plain JSON mode → schema-in-prompt, remembering rejections per (provider, model); providers only implement the request hooks and `_is_structured_output_rejected`. Range/enum/duplicate checks stay in the agent — never trust the schema alone.
- **Caches**: `__llmcache__/` (AI responses), `__reports__/` (generated reports). Both gitignored.
- **Lazy imports in handlers**: `app/server.py` route handlers `import` their service deps _inside the function body_, not at module top. This is deliberate — it keeps server startup fast (heavy modules like `yfinance`/`AnalystAgent` load on first use) and avoids import cycles between the server and the analysis/AI layers. Keep new handlers consistent; put business logic in a service module (e.g. `app/stocks/ticker_changes.py`) and have the handler lazy-import and delegate.

### Data consistency

- `stocks.csv` auto-sorted on DB exit (avoids git noise; see Footguns)
- `non_quarterly.csv` refreshed by GH Action and by manual `pipenv run update`
- `hedge_funds.csv` updates auto-sync the README's excluded-funds section

## Data freshness limits

- **13F**: filed within 45 days of quarter-end → 45+ days old when public
- **13D**: filed within 5 business days of the acquisition; amendments within 2 business days (17 CFR 240.13d-1(a), 240.13d-2(a), as amended by Release 33-11253). The pre-2024 "10 days" is superseded — do not reintroduce it
- **13G**: not uniformly fast. A passive investor files within 5 business days; a Qualified Institutional Investor files 45 days after the end of the calendar quarter, i.e. the same lag as a 13F (240.13d-1(b)(2), (c)(2))
- **Form 4**: filed within ~2 business days

The tool merges non-quarterly into quarterly views to compensate for 13F lag, but understand the inherent gaps:

- Only US long equity (no shorts, derivatives, non-US)
- Non-quarterly matching depends on `Denomination` accuracy
- Data is incomplete by design

## Environment variables

Copy `.env.example` → `.env`. All keys optional:

| Var | What it enables |
| --- | --- |
| `GOOGLE_API_KEY` | Google Gemini — the default AI provider |
| `GROQ_API_KEY` | Groq (free) |
| `NVIDIA_API_KEY` | NVIDIA hosted open-weight models (free for prototyping only) |
| `OPENROUTER_API_KEY` | OpenRouter aggregator |
| `ZAI_API_KEY` | Z.AI (GLM) |
| `OPENFIGI_API_KEY` | OpenFIGI CUSIP→ticker resolution (raises rate limit from 25 to 250 req/min) |
| `FMP_API_KEY` | Financial Modeling Prep ticker→CUSIP reverse lookup for Form 4 (free tier 250 req/day). Without it, new Form 4 tickers get a GitHub issue and the CUSIP stays null until the next 13F cycle. |
| `ASSETFEED_API_KEY` | Optional. Daily mentions and sentiment panel on the stock page (`app/stocks/libraries/assetfeed.py`, `GET /api/stocks/{ticker}/attention`, cached 12 h per ticker). Without it the panel is hidden; the GitHub Pages build never shows it. |
| `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` | Maintainer only: `pipenv run gen-logos` lists the hand-uploaded logos through the Cloudinary Admin API. The site never needs them. |

App degrades gracefully when keys are missing — providers without keys are simply skipped in the model picker.

## Hedge fund curation

`hedge_funds.csv` is a **curated** list selected via custom methodology emphasizing cumulative returns while penalizing volatility (Sharpe-like) and drawdowns (Sterling-like, with dampened recovery penalty). Actively maintained — underperformers removed, strong performers added.

Specialists (healthcare/biotech) and mega-funds (Berkshire, Citadel, Bridgewater) are intentionally excluded — analysis quality drops when tracking very large/diverse portfolios. See `excluded_hedge_funds.csv` for the full list with CIKs (re-add by moving rows back).

## License

This repository is licensed in three parts:

- **Source code** — proprietary, All Rights Reserved (see `LICENSE`).
- **Markdown documentation** (`*.md`, including this file) — Creative Commons Attribution 4.0 International (CC BY 4.0); see `LICENSE-DOCS`. Reuse with attribution to Alessandro Colace (<https://github.com/dokson/hedge-fund-tracker>).
- **Data** (`database/`, also served under `/database/`) — Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0); see `LICENSE-DATA`. Non-commercial because a premium tier is planned. Like `LICENSE-DOCS`, the body is the verbatim canonical legal code with the scope note on the copyright line only, so license scanners still match it exactly; never reflow or "fix" it.
