import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

# Importing ticker_changes also pulls in app.database (it imports from it), so
# the app.database.* patch targets below resolve regardless of suite ordering.
import app.stocks.ticker_changes
from app.server import app

client = TestClient(app)


class TestUpdateOutcomes(unittest.TestCase):
    def setUp(self):
        """
        Isolate the lazy updater import even when tests/database shadows database.
        """
        self.updater = Mock()
        self.enterContext(patch.dict(sys.modules, {"database.updater": self.updater}))

    def _terminal(self, path: str) -> dict:
        """
        Return the last event seen by a streaming client.
        """
        response = client.post(path + "/stream")
        return json.loads(response.text.strip().splitlines()[-1].removeprefix("data: "))

    def test_failed_save_is_an_error(self):
        """
        Neither transport can signal success if the previous file is still in place.
        """
        self.updater.run_fetch_nq_filings.return_value = SimpleNamespace(
            saved=False, rows_saved=0, failed_funds=()
        )
        with self.subTest(transport="blocking"):
            self.assertEqual(client.post("/api/fetch-nq").status_code, 500)
        with self.subTest(transport="stream"):
            self.assertEqual(self._terminal("/api/fetch-nq")["type"], "error")

    def test_partial_save_reports_stale_funds(self):
        """
        A saved file can still have stale data for some funds.
        """
        self.updater.run_fetch_nq_filings.return_value = SimpleNamespace(
            saved=True, rows_saved=3, failed_funds=("Fund A",)
        )
        path = "/api/fetch-nq"
        for message in (client.post(path).json()["message"], self._terminal(path)["data"]):
            self.assertIn("Fund A", message)

    def test_reports_saved_count_including_zero(self):
        """
        No new 13Fs is not necessarily an error, nor does it mean all reports were written.
        """
        for count in (0, 7):
            self.updater.run_all_funds_report.return_value = count
            for message in (
                client.post("/api/update-all").json()["message"],
                self._terminal("/api/update-all")["data"],
            ):
                with self.subTest(count=count):
                    self.assertRegex(message, rf"\b{count}\b")

    def test_missing_target_is_not_a_success(self):
        """
        An unknown ticker or CUSIP returns a not-found response.
        """
        for path, target, field, value in (
            ("update-ticker", "update_ticker", "old_ticker", "OLD"),
            ("update-cusip-ticker", "update_ticker_for_cusip", "cusip", "123456789"),
        ):
            with self.subTest(path=path), patch(f"app.database.{target}", return_value=0):
                response = client.post(f"/api/{path}", json={field: value, "new_ticker": "NEW"})
                self.assertEqual(response.status_code, 404)


class TestNonStringFieldsRejected(unittest.TestCase):
    """Ticker/CUSIP correction endpoints reject non-string fields with 422."""

    @patch("app.database.update_ticker_for_cusip")
    @patch("app.database.update_ticker")
    def test_null_or_number_fields_return_422(self, mock_update, mock_update_cusip):
        """
        A null, empty or numeric field is a client error, not an AttributeError 500.
        """
        cases = [
            ("/api/update-ticker", {"old_ticker": "", "new_ticker": "NEW"}),
            ("/api/update-ticker", {"old_ticker": None, "new_ticker": "NEW"}),
            ("/api/update-ticker", {"old_ticker": "OLD", "new_ticker": 7}),
            ("/api/update-ticker", {"old_ticker": "OLD", "new_ticker": "NEW", "new_company": 3}),
            ("/api/update-cusip-ticker", {"cusip": None, "new_ticker": "NEW"}),
            ("/api/update-cusip-ticker", {"cusip": 123456789, "new_ticker": "NEW"}),
            ("/api/update-cusip-ticker", {"cusip": "123456789", "new_ticker": ["X"]}),
        ]
        for path, body in cases:
            with self.subTest(path=path, body=body):
                resp = client.post(path, json=body)
                self.assertEqual(resp.status_code, 422)
        mock_update.assert_not_called()
        mock_update_cusip.assert_not_called()

    @patch("app.database.update_ticker")
    def test_null_company_is_treated_as_absent(self, mock_update):
        """
        An explicit null company keeps the stored name; a given one is forwarded.
        """
        for company in (None, "NewCo"):
            with self.subTest(company=company):
                mock_update.reset_mock()
                resp = client.post(
                    "/api/update-ticker",
                    json={"old_ticker": "old", "new_ticker": "new", "new_company": company},
                )
                self.assertEqual(resp.status_code, 200)
                mock_update.assert_called_once_with("OLD", "NEW", new_company=company)

    def test_non_object_body_returns_422(self):
        """
        A JSON array body is rejected with 422.
        """
        resp = client.post(
            "/api/update-ticker", content=b"[1]", headers={"Content-Type": "application/json"}
        )
        self.assertEqual(resp.status_code, 422)


if __name__ == "__main__":
    unittest.main()
