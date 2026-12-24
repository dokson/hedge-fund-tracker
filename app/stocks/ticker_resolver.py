import pandas as pd

from app.database import load_stocks, save_stock
from app.stocks.classification import resolve_industry
from app.stocks.libraries import (
    FMP,
    FinanceLibrary,
    OpenFIGI,
    TradingView,
    YFinance,
)
from app.stocks.libraries.openfigi import OpenFIGIUnavailableError
from app.utils.github import open_issue
from app.utils.logger import get_logger, log_safe

logger = get_logger(__name__)


class TickerResolver:
    """
    Orchestrates the resolution of CUSIPs to Tickers and Company names using a prioritized list of financial data libraries.
    """

    @staticmethod
    def get_libraries() -> list[type[FinanceLibrary]]:
        """
        Returns an ordered (based on priority) list of FinanceLibrary classes.
        """
        return [YFinance, OpenFIGI, TradingView]

    @staticmethod
    def resolve_ticker(df: pd.DataFrame) -> pd.DataFrame:
        """
        Maps CUSIPs to tickers and company names by querying multiple sources in a specific order.
        It prioritizes libraries defined in `get_libraries()`.

        Args:
            df (pd.DataFrame): DataFrame containing 'CUSIP' and 'Company' columns.

        Returns:
            pd.DataFrame: The verified DataFrame with 'Ticker' and 'Company' columns updated.
        """
        if df.empty:
            return df
        stocks = load_stocks()
        if not stocks.index.is_unique:
            stocks = stocks[~stocks.index.duplicated(keep="first")]
        has_cusip = df["CUSIP"].notna() & df["CUSIP"].ne("")
        if not has_cusip.all() and "Ticker" not in df:
            df["Ticker"] = None
        known = has_cusip & df["CUSIP"].isin(stocks.index)
        if known.any():
            blank = known & df["Company"].eq("")
            if blank.any():
                df.loc[blank, "Company"] = df.loc[blank, "CUSIP"].map(stocks["Company"])
            if known.all():
                df["Ticker"] = df["CUSIP"].map(stocks["Ticker"])
                return df
            df.loc[known, "Ticker"] = df.loc[known, "CUSIP"].map(stocks["Ticker"])

        libraries = TickerResolver.get_libraries()
        for index, row in df.loc[has_cusip & ~known, ["CUSIP", "Company"]].iterrows():
            cusip = row["CUSIP"]
            company = row["Company"]
            ticker = None
            lookup_unavailable = False

            if cusip not in stocks.index:
                for library in libraries:
                    try:
                        ticker = library.get_ticker(
                            cusip, company_name=company, raise_unavailable=True
                        )
                        if ticker:
                            break
                    except OpenFIGIUnavailableError:
                        lookup_unavailable = True
                        continue
                    except Exception:
                        logger.warning(
                            "%s: Failed to resolve ticker for CUSIP %s",
                            library.__name__,
                            log_safe(cusip),
                            exc_info=True,
                        )
                        continue

                if ticker:
                    # A known ticker (CUSIP change) inherits its existing Company/Industry,
                    # preserving the ticker→company uniqueness invariant.
                    existing = stocks[stocks["Ticker"] == ticker]
                    if not existing.empty:
                        company_name = existing.iloc[0]["Company"]
                        industry = existing.iloc[0].get("Industry", "")
                        industry = "" if pd.isna(industry) else industry
                    else:
                        company_name = None
                        for library in libraries:
                            try:
                                company_name = library.get_company(cusip, ticker=ticker)
                                if company_name:
                                    break
                            except Exception:
                                continue

                        company_name = company_name or company

                        if not company_name:
                            subject = f"Company not found for CUSIP '{cusip}'"
                            body = f"Could not find any company for the CUSIP: {cusip} / Ticker: '{ticker}'."
                            open_issue(subject, body)

                        # Resolve the Industry through the chained fallback:
                        # same issuer in stocks.csv → yfinance → LLM. Empty on
                        # full miss so the row is still saved; the AI backfill can
                        # revisit it. Sector is not stored — derive it via
                        # database/sector_hierarchy.csv.
                        industry = resolve_industry(ticker, company_name, cusip)

                    # save_stock persists; 'stocks' here is just an in-memory copy.
                    stocks.loc[cusip, "Ticker"] = ticker
                    stocks.loc[cusip, "Company"] = company_name
                    stocks.loc[cusip, "Industry"] = industry
                    save_stock(cusip, ticker, company_name, industry=industry)
                elif lookup_unavailable:
                    logger.warning(
                        "Ticker for CUSIP %s unresolved while a provider was unavailable; "
                        "no issue opened, it will be retried on the next run",
                        log_safe(cusip),
                    )
                else:
                    subject = f"Ticker not found for CUSIP '{cusip}'"
                    body = f"Could not resolve ticker for CUSIP: {cusip} / Company: '{company}'"
                    open_issue(subject, body)

            if cusip in stocks.index:
                ticker = stocks.loc[cusip, "Ticker"]

            df.loc[index, "Ticker"] = ticker

            if company == "" and cusip in stocks.index:
                df.loc[index, "Company"] = stocks.loc[cusip, "Company"]

        return df

    @staticmethod
    def assign_cusip(df: pd.DataFrame) -> pd.DataFrame:
        """
        Assigns a CUSIP to each Ticker in the DataFrame.

        It first uses a mapping from the local stocks database for known tickers.
        For any new tickers, it queries FMP (Financial Modeling Prep) for a fresh
        CUSIP. If FMP misses (no API key or no match), the CUSIP is left unset
        and a GitHub issue is opened so the gap is visible — stocks.csv only ever
        stores real CUSIPs. This path is primarily needed for Form 4 filings that
        don't expose CUSIP.
        """
        stocks = load_stocks()

        ticker_to_cusip_map = (
            stocks.reset_index()
            .drop_duplicates(subset="Ticker", keep="first")
            .set_index("Ticker")["CUSIP"]
            .to_dict()
        )

        # astype(object): pandas ≥2.2 upcasts all-NaN columns to float64 and
        # blocks string .loc assignments otherwise.
        df["CUSIP"] = df["Ticker"].map(ticker_to_cusip_map).astype(object)

        missing_stocks = df["CUSIP"].isnull() & df["Ticker"].notna()

        if missing_stocks.any():

            def fetch_and_save(row):
                """
                Resolves a CUSIP for a new ticker via FMP and persists it. When FMP
                cannot resolve the ticker, opens a GitHub issue and leaves the CUSIP
                unset — no synthetic placeholders are written, so stocks.csv only
                ever contains real CUSIPs.
                """
                ticker = row["Ticker"]
                try:
                    cusip = FMP.get_cusip(ticker)
                except Exception:
                    logger.error("Failed to fetch CUSIP for %s", log_safe(ticker), exc_info=True)
                    return None

                if not cusip:
                    subject = f"No CUSIP found for ticker '{ticker}'"
                    body = f"FMP could not resolve the CUSIP for ticker: {ticker}."
                    open_issue(subject, body)
                    return None

                save_stock(
                    cusip,
                    ticker,
                    row["Company"],
                    industry=resolve_industry(ticker, row["Company"], cusip),
                )
                return cusip

            df.loc[missing_stocks, "CUSIP"] = df[missing_stocks].apply(fetch_and_save, axis=1)

        return df
