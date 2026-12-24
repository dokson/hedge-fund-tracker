import os
from concurrent.futures import ThreadPoolExecutor, as_completed

from curl_cffi import requests
from curl_cffi.requests.exceptions import RequestException
from dotenv import load_dotenv

from app.stocks.libraries.base_library import IdentityProvider
from app.stocks.utils.identifiers import normalize_ticker
from app.utils.logger import get_logger, log_safe
from app.utils.rate_limiter import RateLimiter
from app.utils.strings import format_string

logger = get_logger(__name__)


class OpenFIGIUnavailableError(RuntimeError):
    """
    OpenFIGI could not answer (rate limit, server error, network failure), so
    an empty result would not mean the identifier is unknown.
    """


class OpenFIGI(IdentityProvider):
    """
    Client for OpenFIGI's identifier mapping API (https://www.openfigi.com/api).

    Resolves CUSIP → ticker and CUSIP → company name. OpenFIGI does not expose
    CUSIPs in mapping responses, so reverse ticker → CUSIP is not supported here.

    OPENFIGI_API_KEY is optional: without a key the public endpoint allows
    ~25 requests/minute; with a key the limit is ~250/minute.
    """

    load_dotenv()
    API_KEY = os.getenv("OPENFIGI_API_KEY")
    ENDPOINT = "https://api.openfigi.com/v3/mapping"
    TIMEOUT = 10
    MAX_WORKERS = 6
    PREFERRED_SECURITY_TYPES = {"Common Stock", "Depositary Receipt", "ADR", "REIT", "ETP"}

    @staticmethod
    def _post(payload: list[dict]) -> list | None:
        """
        POSTs a mapping payload to OpenFIGI. Returns the parsed JSON list on
        success, or None on a non-retryable client error.

        Raises:
            OpenFIGIUnavailableError: on rate limit, server error, network
                failure or an unparsable body, where no answer was obtained.
        """
        headers = {"Content-Type": "application/json"}
        if OpenFIGI.API_KEY:
            headers["X-OPENFIGI-APIKEY"] = OpenFIGI.API_KEY

        try:
            response = requests.post(
                OpenFIGI.ENDPOINT,
                json=payload,
                headers=headers,
                timeout=OpenFIGI.TIMEOUT,
            )
        except RequestException as exc:
            logger.warning("OpenFIGI: network error", exc_info=True)
            raise OpenFIGIUnavailableError("network error") from exc

        if response.status_code == 429:
            logger.warning("OpenFIGI: rate limit hit (HTTP 429)")
            raise OpenFIGIUnavailableError("rate limited (HTTP 429)")

        if response.status_code >= 500:
            logger.warning("OpenFIGI: HTTP %s response", response.status_code)
            raise OpenFIGIUnavailableError(f"server error (HTTP {response.status_code})")

        if not response.ok:
            logger.warning("OpenFIGI: HTTP %s response", response.status_code)
            return None

        try:
            return response.json()
        except ValueError as exc:
            logger.warning("OpenFIGI: invalid JSON response", exc_info=True)
            raise OpenFIGIUnavailableError("invalid JSON response") from exc

    @staticmethod
    def _mapping_job(cusip: str) -> dict[str, str]:
        """
        OpenFIGI indexes letter-prefixed CUSIPs as international CINS identifiers.
        """
        id_type = "ID_CINS" if cusip[:1].isalpha() else "ID_CUSIP"
        return {"idType": id_type, "idValue": cusip, "exchCode": "US"}

    @staticmethod
    def _lookup_by_cusip(cusip: str, raise_unavailable: bool = False) -> dict | None:
        """
        Looks up a CUSIP and returns the best-matching record, preferring
        Common Stock and similar equity-like security types.

        Restricted to the US composite exchange: without exchCode the API can
        return a foreign listing's symbol first, which is useless for this
        US-equity database and poisons ticker comparisons.

        A transient failure returns None unless ``raise_unavailable`` is set,
        in which case ``OpenFIGIUnavailableError`` propagates.
        """
        try:
            results = OpenFIGI._post([OpenFIGI._mapping_job(cusip)])
        except OpenFIGIUnavailableError:
            if raise_unavailable:
                raise
            return None
        if not results:
            return None

        first = results[0]
        if not isinstance(first, dict):
            return None

        data = first.get("data") or []
        if not data:
            return None

        return OpenFIGI._best_record(data)

    @staticmethod
    def _best_record(data: list[dict]) -> dict:
        """
        Returns the record with a preferred equity-like security type, or the
        first record when none qualifies.
        """
        for item in data:
            if item.get("securityType") in OpenFIGI.PREFERRED_SECURITY_TYPES:
                return item
        return data[0]

    @staticmethod
    def _map_batch(cusips: list[str], limiter: RateLimiter) -> dict[str, dict]:
        """
        Maps one request's worth of CUSIPs, omitting the unresolved ones.

        Raises:
            OpenFIGIUnavailableError: when no answer was obtained.
        """
        limiter.acquire()
        responses = OpenFIGI._post([OpenFIGI._mapping_job(cusip) for cusip in cusips])
        return {
            cusip: OpenFIGI._best_record(response["data"])
            for cusip, response in zip(cusips, responses or [], strict=False)
            if isinstance(response, dict) and response.get("data")
        }

    @staticmethod
    def map_cusips(cusips: list[str]) -> dict[str, dict]:
        """
        Maps many CUSIPs to their best US-listing record in concurrent batches.

        Batch size and pacing follow OpenFIGI's limits: 100 jobs per request
        and 25 requests per 6 seconds with an API key, 10 and 25 per minute
        without. Batches that got no answer are asked once more; unresolved
        CUSIPs are omitted, so callers see only confirmed mappings.
        """
        batch_size = 100 if OpenFIGI.API_KEY else 10
        # A window admits capacity + rate x window requests: both stay within 25.
        limiter = (
            RateLimiter(rate=3.5, capacity=4)
            if OpenFIGI.API_KEY
            else RateLimiter(rate=0.4, capacity=1)
        )
        pending = [cusips[i : i + batch_size] for i in range(0, len(cusips), batch_size)]
        records: dict[str, dict] = {}
        with ThreadPoolExecutor(max_workers=OpenFIGI.MAX_WORKERS) as executor:
            for _ in range(2):
                futures = {
                    executor.submit(OpenFIGI._map_batch, batch, limiter): batch for batch in pending
                }
                pending = []
                for done, future in enumerate(as_completed(futures), start=1):
                    try:
                        records.update(future.result())
                    except OpenFIGIUnavailableError:
                        pending.append(futures[future])
                    if done % 20 == 0:
                        logger.progress("OpenFIGI mapping: batch %d/%d", done, len(futures))
        if pending:
            logger.warning(
                "OpenFIGI: %d CUSIP(s) left unchecked, their requests got no answer",
                sum(len(batch) for batch in pending),
            )
        return {cusip: records[cusip] for cusip in cusips if cusip in records}

    @staticmethod
    def get_ticker(cusip: str, **kwargs) -> str | None:
        """
        Returns the ticker for a given CUSIP, or None if no match.

        With ``raise_unavailable=True`` a transient failure raises
        ``OpenFIGIUnavailableError`` instead of looking like a miss.
        """
        match = OpenFIGI._lookup_by_cusip(
            cusip, raise_unavailable=bool(kwargs.get("raise_unavailable"))
        )
        if not match:
            logger.warning("OpenFIGI: No ticker found for CUSIP %s", log_safe(cusip))
            return None

        ticker = match.get("ticker")
        if not ticker:
            return None
        return normalize_ticker(ticker) or None

    @staticmethod
    def get_company(cusip: str, **kwargs) -> str | None:
        """
        Returns the formatted company name for a given CUSIP, or None.
        """
        match = OpenFIGI._lookup_by_cusip(cusip)
        if not match:
            logger.warning("OpenFIGI: No company found for CUSIP %s", log_safe(cusip))
            return None

        name = match.get("name")
        if not name:
            return None
        return format_string(name)
