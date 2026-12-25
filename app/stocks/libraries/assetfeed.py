import os
import threading
import time

from curl_cffi import requests
from curl_cffi.requests.exceptions import RequestException
from dotenv import load_dotenv

from app.utils.logger import get_logger, log_safe

logger = get_logger(__name__)


class AssetFeedError(Exception):
    """
    AssetFeed could not answer: refused, unreachable or unreadable.
    """


class AssetFeed:
    """
    Client for AssetFeed's daily crowd attention of one stock: how many public
    posts mention it, and their sentiment (0 very bearish, 100 very bullish).

    Reference: https://assetfeed.com/market-data/api?utm_source=github&utm_medium=pr&utm_campaign=integrations&utm_content=hedge-fund-tracker

    Optional: requires ASSETFEED_API_KEY in the environment. The data arrives
    with a delay, so the latest day returned may be the day before yesterday.
    """

    load_dotenv()
    API_KEY = os.getenv("ASSETFEED_API_KEY")
    ENDPOINT = "https://api.assetfeed.com/api/v2/get_chart_data"
    # 7 days unless ASSETFEED_DAYS asks for more; how far back a key can go depends on the key.
    DAYS = os.getenv("ASSETFEED_DAYS") or "7"
    ALLOWED_DAYS = (3, 7, 14, 30, 90, 180, 365)
    TIMEOUT = 10

    # Every uncached ticker costs two requests from a limited quota.
    CACHE_SECONDS = 12 * 60 * 60
    CACHE_SIZE = 512
    # Upper bounds of a believable value; sentiment is a 0 to 100 scale.
    MAXIMUM = {"mentions": 10**12, "index": 100}

    _cache: dict[str, tuple[float, list[dict]]] = {}
    _lock = threading.Lock()

    @staticmethod
    def is_configured() -> bool:
        """
        Whether a key is set.
        """
        return bool(AssetFeed.API_KEY)

    @staticmethod
    def clear_cache() -> None:
        """
        Forgets every cached ticker.
        """
        with AssetFeed._lock:
            AssetFeed._cache.clear()

    @staticmethod
    def _days() -> int:
        """
        The configured window, refused here when the API has no such window.
        """
        setting = str(AssetFeed.DAYS).strip()
        if setting not in {str(days) for days in AssetFeed.ALLOWED_DAYS}:
            allowed = ", ".join(str(days) for days in AssetFeed.ALLOWED_DAYS)
            raise AssetFeedError(f"AssetFeed: ASSETFEED_DAYS must be one of {allowed}")
        return int(setting)

    @staticmethod
    def _refusal(response) -> str:
        """
        What happened and what to do, in our own words, for an answer that is not OK.
        """
        try:
            code = response.json()["error"]["code"]
        except ValueError, KeyError, TypeError:
            code = None
        if response.status_code == 401:
            return "AssetFeed: the API key was not accepted, check ASSETFEED_API_KEY"
        if code == "tier_restricted":
            return "AssetFeed: this key does not include that many days, set ASSETFEED_DAYS to 7"
        if code in ("credits_exhausted", "insufficient_credits", "member_limit_reached"):
            return (
                "AssetFeed: this key has no requests left for now, try again later "
                "or check the key in your AssetFeed account"
            )
        if response.status_code == 429:
            return "AssetFeed: too many requests with this key for now, try again later"
        if response.status_code == 403:
            return (
                "AssetFeed: this key is not allowed to read this data, "
                "check the key in your AssetFeed account"
            )
        return f"AssetFeed answered HTTP {response.status_code}"

    @staticmethod
    def _series(ticker: str, kind: str) -> dict[str, int | float | None]:
        """
        Returns {date: value} of one series, empty when AssetFeed has no data of
        this kind for the ticker (HTTP 422). A None value means unknown.
        """
        days = AssetFeed._days()
        try:
            response = requests.get(
                AssetFeed.ENDPOINT,
                params={
                    "class": "stock",
                    "identifier": ticker,
                    "kind": kind,
                    "days": days,
                },
                headers={"Authorization": f"Bearer {AssetFeed.API_KEY}"},
                timeout=AssetFeed.TIMEOUT,
            )
        except RequestException as exc:
            logger.warning("AssetFeed: network error", exc_info=True)
            raise AssetFeedError("Could not reach AssetFeed") from exc

        if response.status_code == 422:
            return {}
        if not response.ok:
            logger.warning(
                "AssetFeed: HTTP %s for ticker %s", response.status_code, log_safe(ticker)
            )
            raise AssetFeedError(AssetFeed._refusal(response))

        try:
            series = response.json()["data"]["series"]
            values = {point["date"]: point["value"] for point in series}
            maximum = AssetFeed.MAXIMUM[kind]
            # The range check also rejects NaN and infinity, which the JSON decoder accepts.
            if any(
                value is not None and not (type(value) in (int, float) and 0 <= value <= maximum)
                for value in values.values()
            ):
                raise ValueError("value out of range")
            return values
        except (ValueError, KeyError, TypeError) as exc:
            logger.warning("AssetFeed: unreadable response", exc_info=True)
            raise AssetFeedError("AssetFeed sent an unreadable response") from exc

    @staticmethod
    def _fetch(ticker: str) -> list[dict]:
        """
        Calls both series and joins them by date, oldest first. "sentiment" is left
        out of a day AssetFeed sent no value for, as opposed to a null one.
        """
        mentions = AssetFeed._series(ticker, "mentions")
        sentiment = AssetFeed._series(ticker, "index")
        days = []
        for day in sorted(mentions.keys() | sentiment.keys()):
            entry = {"date": day, "mentions": mentions.get(day)}
            if day in sentiment:
                entry["sentiment"] = sentiment[day]
            days.append(entry)
        return days

    @staticmethod
    def get_daily_attention(ticker: str) -> list[dict]:
        """
        Returns the configured window of {date, mentions, sentiment?} for a ticker,
        cached. Raises AssetFeedError when AssetFeed cannot answer; a failure is
        not cached, so the next lookup asks again.
        """
        with AssetFeed._lock:
            cached = AssetFeed._cache.get(ticker)

        if cached and cached[0] > time.monotonic():
            return cached[1]

        result = AssetFeed._fetch(ticker)
        with AssetFeed._lock:
            AssetFeed._cache.pop(ticker, None)
            if len(AssetFeed._cache) >= AssetFeed.CACHE_SIZE:
                del AssetFeed._cache[next(iter(AssetFeed._cache))]
            AssetFeed._cache[ticker] = (time.monotonic() + AssetFeed.CACHE_SECONDS, result)
        return result
