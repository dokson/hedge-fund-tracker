import unittest
from unittest.mock import MagicMock, patch

from curl_cffi.requests.exceptions import RequestException

from app.stocks.libraries.openfigi import OpenFIGI, OpenFIGIUnavailableError


def _mock_response(status_code: int, payload):
    """
    Builds a requests.Response-like mock with the given status code and JSON payload.
    """
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.ok = 200 <= status_code < 300
    return resp


def _figi_answer(job: dict) -> dict:
    """
    OpenFIGI's answer to one mapping job; CUSIP0011 is unknown to it.
    """
    if job["idValue"] == "CUSIP0011":
        return {"warning": "No identifier found."}
    return {"data": [{"ticker": f"T-{job['idValue']}", "securityType": "Common Stock"}]}


class TestOpenFIGI(unittest.TestCase):
    @patch("app.stocks.libraries.openfigi.requests.post")
    def test_get_ticker_by_cusip(self, mock_post):
        """
        Returns the ticker from the first Common Stock match.
        """
        mock_post.return_value = _mock_response(
            200,
            [{"data": [{"ticker": "TSLA", "name": "TESLA INC", "securityType": "Common Stock"}]}],
        )

        self.assertEqual(OpenFIGI.get_ticker("88160R101"), "TSLA")

        call_kwargs = mock_post.call_args.kwargs
        self.assertEqual(
            call_kwargs["json"],
            [{"idType": "ID_CUSIP", "idValue": "88160R101", "exchCode": "US"}],
        )

    @patch("app.stocks.libraries.openfigi.requests.post")
    def test_cins_and_domestic_identifiers_resolve_individually_and_together(self, mock_post):
        """
        OpenFIGI only returns a match under the identifier's own mapping type.
        """
        listings = {("ID_CINS", "G1933S101"): "CASIF", ("ID_CUSIP", "88160R101"): "TSLA"}

        def respond(_url, *, json, **_kwargs):
            """
            Model a US listing that is unknown under the wrong identifier type.
            """
            answers = []
            for job in json:
                ticker = listings.get((job["idType"], job["idValue"]))
                answers.append({"data": [{"ticker": ticker}]} if ticker else {"warning": "Unknown"})
            return _mock_response(200, answers)

        mock_post.side_effect = respond
        with self.subTest("single"):
            self.assertEqual(OpenFIGI.get_ticker("G1933S101"), "CASIF")
        with self.subTest("mixed batch"):
            self.assertEqual(
                OpenFIGI.map_cusips(["G1933S101", "88160R101"]),
                {"G1933S101": {"ticker": "CASIF"}, "88160R101": {"ticker": "TSLA"}},
            )

    @patch("app.stocks.libraries.openfigi.requests.post")
    def test_get_ticker_prefers_common_stock(self, mock_post):
        """
        When multiple matches are returned, prefers Common Stock over other types.
        """
        mock_post.return_value = _mock_response(
            200,
            [
                {
                    "data": [
                        {"ticker": "TSLA-WT", "securityType": "Warrant"},
                        {"ticker": "TSLA", "securityType": "Common Stock"},
                    ]
                }
            ],
        )

        self.assertEqual(OpenFIGI.get_ticker("88160R101"), "TSLA")

    @patch("app.stocks.libraries.openfigi.requests.post")
    def test_get_ticker_no_match(self, mock_post):
        """
        Returns None when OpenFIGI reports no matches.
        """
        mock_post.return_value = _mock_response(200, [{"warning": "No identifier found."}])
        self.assertIsNone(OpenFIGI.get_ticker("00000X000"))

    @patch("app.stocks.libraries.openfigi.requests.post")
    def test_get_company(self, mock_post):
        """
        Returns the company name, run through format_string.
        """
        mock_post.return_value = _mock_response(
            200,
            [{"data": [{"ticker": "TSLA", "name": "TESLA INC", "securityType": "Common Stock"}]}],
        )

        self.assertEqual(OpenFIGI.get_company("88160R101"), "Tesla Inc")

    @patch("app.stocks.libraries.openfigi.requests.post")
    def test_rate_limit_returns_none_by_default(self, mock_post):
        """
        Without opting in, HTTP 429 still reads as a miss for lenient callers.
        """
        mock_post.return_value = _mock_response(429, {"message": "Too Many Requests"})
        self.assertIsNone(OpenFIGI.get_ticker("000000000"))

    @patch("app.stocks.libraries.openfigi.requests.post")
    def test_transient_failures_raise_unavailable(self, mock_post):
        """
        Strict callers must distinguish transient failures from confirmed misses.
        """
        cases = (
            ("rate limit", _mock_response(429, {"message": "Too Many Requests"})),
            ("server error", _mock_response(500, {"message": "Server Error"})),
            ("network error", RequestException("connection reset")),
        )
        for cause, outcome in cases:
            with self.subTest(cause=cause):
                mock_post.side_effect = [outcome]
                with self.assertRaises(OpenFIGIUnavailableError):
                    OpenFIGI.get_ticker("000000000", raise_unavailable=True)

    @patch("app.stocks.libraries.openfigi.requests.post")
    def test_client_error_returns_none(self, mock_post):
        """
        A non-retryable 4xx response is reported as a plain miss.
        """
        mock_post.return_value = _mock_response(400, {"message": "Bad Request"})
        self.assertIsNone(OpenFIGI.get_ticker("000000000", raise_unavailable=True))

    @patch("app.stocks.libraries.openfigi.RateLimiter")
    @patch("app.stocks.libraries.openfigi.OpenFIGI._post")
    def test_map_cusips_batches_and_maps(self, mock_post, _mock_limiter):
        """
        Maps CUSIPs in batched requests (10 jobs per request without an API
        key) and returns the best record for each resolved CUSIP; unresolved
        CUSIPs are omitted.
        """
        cusips = [f"CUSIP{i:04d}" for i in range(12)]
        mock_post.side_effect = lambda payload: [_figi_answer(job) for job in payload]

        with patch.object(OpenFIGI, "API_KEY", None):
            result = OpenFIGI.map_cusips(cusips)

        batches = [call.args[0] for call in mock_post.call_args_list]
        self.assertEqual(sorted(len(batch) for batch in batches), [2, 10])
        self.assertIn(
            {"idType": "ID_CINS", "idValue": "CUSIP0000", "exchCode": "US"},
            batches[0] + batches[1],
        )
        self.assertEqual(list(result), cusips[:11])
        for cusip, record in result.items():
            self.assertEqual(record["ticker"], f"T-{cusip}")

    @patch("app.stocks.libraries.openfigi.RateLimiter")
    @patch("app.stocks.libraries.openfigi.OpenFIGI._post")
    def test_map_cusips_survives_failed_batches(self, mock_post, _mock_limiter):
        """
        A batch that got no answer is asked again and recovers; one refused or
        unanswered twice is dropped without losing the other batches' results.
        """
        cusips = [f"CUSIP{i:04d}" for i in range(11)]
        unavailable = OpenFIGIUnavailableError("rate limited")
        cases = (
            ("recovers", [unavailable], cusips),
            ("unanswered twice", [unavailable, unavailable], cusips[10:]),
            ("refused", [None], cusips[10:]),
        )
        for name, first_batch_failures, expected in cases:
            with self.subTest(name):
                failures = list(first_batch_failures)

                def answer(payload, failures=failures):
                    """
                    Fails the first batch as scripted, answers everything else.
                    """
                    if payload[0]["idValue"] == "CUSIP0000" and failures:
                        failure = failures.pop(0)
                        if failure is None:
                            return None
                        raise failure
                    return [_figi_answer(job) for job in payload]

                mock_post.side_effect = answer
                with patch.object(OpenFIGI, "API_KEY", None):
                    result = OpenFIGI.map_cusips(cusips)

                self.assertEqual(list(result), expected)

    @patch("app.stocks.libraries.openfigi.requests.post")
    def test_api_key_header_only_when_configured(self, mock_post):
        mock_post.return_value = _mock_response(
            200,
            [{"data": [{"ticker": "TSLA", "securityType": "Common Stock"}]}],
        )
        for key in ("test-key", None):
            with self.subTest(key=key), patch.object(OpenFIGI, "API_KEY", key):
                OpenFIGI.get_ticker("88160R101")
                headers = mock_post.call_args.kwargs["headers"]
                if key is None:
                    self.assertNotIn("X-OPENFIGI-APIKEY", headers)
                else:
                    self.assertEqual(headers.get("X-OPENFIGI-APIKEY"), key)


if __name__ == "__main__":
    unittest.main()
