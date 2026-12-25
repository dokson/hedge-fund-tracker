import unittest
from collections.abc import Sequence
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from app.stocks.libraries.assetfeed import AssetFeed, AssetFeedError


def _window() -> list[str]:
    """
    Seven days ending the day before yesterday, the latest a delayed feed may reach.
    """
    end = date.today() - timedelta(days=2)
    return [(end - timedelta(days=offset)).isoformat() for offset in range(6, -1, -1)]


def _response(status_code: int, payload: object):
    """
    Builds a requests.Response-like mock with the given status code and JSON payload.
    """
    resp = MagicMock()
    resp.status_code = status_code
    resp.ok = 200 <= status_code < 300
    resp.json.return_value = payload
    return resp


def _chart(values: Sequence[int | None]):
    """
    A successful get_chart_data answer holding one value per day of the window.
    """
    series = [{"date": day, "value": value} for day, value in zip(_window(), values, strict=True)]
    return _response(200, {"success": True, "data": {"series": series}, "meta": None})


MENTIONS = [120, 95, 130, 20, 15, 110, 105]
SENTIMENT = [55, 61, None, 40, 45, 0, None]


@patch.object(AssetFeed, "API_KEY", "test-key")
@patch("app.stocks.libraries.assetfeed.requests.get")
class TestAssetFeed(unittest.TestCase):
    def setUp(self):
        """
        Each test starts with nothing cached.
        """
        AssetFeed.clear_cache()

    def test_merges_both_series_by_date_and_keeps_null_days_unknown(self, mock_get):
        """
        A null day stays None, while a real 0 stays 0.
        """
        mock_get.side_effect = [_chart(MENTIONS), _chart(SENTIMENT)]

        days = AssetFeed.get_daily_attention("AAA")

        self.assertEqual([d["date"] for d in days], _window())
        self.assertEqual([d["mentions"] for d in days], MENTIONS)
        self.assertEqual([d["sentiment"] for d in days], SENTIMENT)
        requested = [call.kwargs["params"] for call in mock_get.call_args_list]
        self.assertEqual([p["kind"] for p in requested], ["mentions", "index"])
        self.assertEqual({p["days"] for p in requested}, {7})
        self.assertEqual(mock_get.call_args.kwargs["headers"], {"Authorization": "Bearer test-key"})

    def test_a_kind_without_data_leaves_the_other_one(self, mock_get):
        """
        The API answers 422 when a stock has no data of one kind.
        """
        mock_get.side_effect = [_chart(MENTIONS), _response(422, {"success": False})]

        days = AssetFeed.get_daily_attention("AAA")

        self.assertEqual([d["mentions"] for d in days], MENTIONS)
        self.assertFalse(any("sentiment" in d for d in days))

    def test_a_day_without_a_mood_value_is_not_reported_as_null(self, mock_get):
        """
        null means too few posts; a day AssetFeed sent no value for must not claim that.
        """
        index = _chart(SENTIMENT)
        index.json.return_value["data"]["series"].pop()
        mock_get.side_effect = [_chart(MENTIONS), index]

        days = AssetFeed.get_daily_attention("AAA")

        self.assertEqual(len(days), 7)
        self.assertNotIn("sentiment", days[-1])
        self.assertIsNone(days[2]["sentiment"])

    def test_a_repeat_lookup_does_not_spend_more_requests(self, mock_get):
        """
        Page reloads are served from the cache: a key has a limited request quota.
        """
        mock_get.side_effect = [_chart(MENTIONS), _chart(SENTIMENT)]

        first = AssetFeed.get_daily_attention("AAA")

        self.assertEqual(AssetFeed.get_daily_attention("AAA"), first)
        self.assertEqual(mock_get.call_count, 2)

    def test_a_failure_halfway_is_not_kept_after_the_api_recovers(self, mock_get):
        """
        A spent limit is reported as an error, and the next lookup asks again.
        """
        mock_get.side_effect = [_chart(MENTIONS), _response(429, {"success": False})]
        with self.assertRaisesRegex(AssetFeedError, "too many requests"):
            AssetFeed.get_daily_attention("AAA")

        mock_get.side_effect = [_chart(MENTIONS), _chart(SENTIMENT)]
        days = AssetFeed.get_daily_attention("AAA")

        self.assertEqual([d["sentiment"] for d in days], SENTIMENT)

    def test_a_refusal_says_what_happened_and_what_to_do(self, mock_get):
        """
        Our own words for each refusal; the server's text is not passed on.
        """
        cases = [
            (401, "invalid_api_key", "check ASSETFEED_API_KEY"),
            (403, "tier_restricted", "set ASSETFEED_DAYS to 7"),
            (403, "waitlist_access_required", "not allowed to read this data"),
            (429, "credits_exhausted", "no requests left for now"),
            (429, "insufficient_credits", "no requests left for now"),
            (429, "member_limit_reached", "no requests left for now"),
            (429, "rate_limited", "too many requests with this key"),
        ]
        for status, code, expected in cases:
            with self.subTest(code=code):
                body = {"success": False, "error": {"code": code, "message": "server wording"}}
                mock_get.return_value = _response(status, body)

                with self.assertRaisesRegex(AssetFeedError, expected) as raised:
                    AssetFeed.get_daily_attention("AAA")

                self.assertNotIn("server wording", str(raised.exception))
                self.assertEqual(AssetFeed._cache, {})

    def test_a_longer_window_is_requested(self, mock_get):
        """
        ASSETFEED_DAYS goes to the API as it is.
        """
        mock_get.side_effect = [_chart(MENTIONS), _chart(SENTIMENT)]

        with patch.object(AssetFeed, "DAYS", "90"):
            AssetFeed.get_daily_attention("AAA")

        self.assertEqual({c.kwargs["params"]["days"] for c in mock_get.call_args_list}, {90})

    def test_a_window_the_api_does_not_have_is_refused_without_a_request(self, mock_get):
        """
        A typo in the setting is explained instead of showing an empty panel.
        """
        for setting in ("60", "month"):
            with (
                patch.object(AssetFeed, "DAYS", setting),
                self.assertRaisesRegex(AssetFeedError, "ASSETFEED_DAYS must be one of"),
            ):
                AssetFeed.get_daily_attention("AAA")

        mock_get.assert_not_called()

    def test_impossible_numbers_are_an_error_and_are_not_cached(self, mock_get):
        """
        The JSON decoder accepts NaN and 1e400 (inf); such values never reach the page.
        """
        cases = [
            (value, "mentions") for value in (float("inf"), float("nan"), -5, 10**400, "9", True)
        ]
        cases.append((101, "sentiment"))
        for value, kind in cases:
            with self.subTest(value=str(value)[:20], kind=kind):
                AssetFeed.clear_cache()
                bad = [value] * 7
                answers = [bad, SENTIMENT] if kind == "mentions" else [MENTIONS, bad]
                mock_get.side_effect = [_chart(values) for values in answers]

                with self.assertRaisesRegex(AssetFeedError, "unreadable"):
                    AssetFeed.get_daily_attention("AAA")

                self.assertEqual(AssetFeed._cache, {})

    def test_a_malformed_answer_raises(self, mock_get):
        """
        A 200 without a series is an error, not an empty week.
        """
        mock_get.return_value = _response(200, {"success": True, "data": None})

        with self.assertRaises(AssetFeedError):
            AssetFeed.get_daily_attention("AAA")


if __name__ == "__main__":
    unittest.main()
