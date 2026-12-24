import io
import queue
import unittest
from unittest.mock import patch

import pandas as pd
from prometheus_client import REGISTRY

from app.api.sse import _ContextAwareStdout, _request_log_q
from app.utils.logger import request_id_var
from database.updater import (
    process_fund,
    process_fund_nq,
    run_all_funds_report,
    run_fetch_nq_filings,
)

FUND = {"CIK": "0001111111", "CIKs": "", "Fund": "Fund A", "Denomination": "FUND A LLC"}


def _nq_frame(fund, ticker, cusip, date, shares=100):
    """
    Builds a non-quarterly DataFrame shaped like the rows saved to non_quarterly.csv.
    """
    return pd.DataFrame(
        [
            {
                "Fund": fund,
                "CUSIP": cusip,
                "Ticker": ticker,
                "Company": "Target Co",
                "Shares": shares,
                "Value": "1K",
                "Avg_Price": "10",
                "Date": date,
                "Filing_Date": date,
            }
        ]
    )


@patch("database.updater.get_non_quarterly_filings_dataframe")
@patch("database.updater.fetch_non_quarterly_after_date")
@patch("database.updater.get_latest_13f_filing_date", return_value="2026-05-15")
class TestProcessFundNq(unittest.TestCase):
    def test_failed_fetch_is_distinct_from_no_new_filings(self, _mock_date, mock_fetch, _mock_df):
        """
        Only failed fetches signal that existing rows must be carried over.
        """
        for fetched, expected in ((None, None), ([], [])):
            with self.subTest(fetched=fetched):
                mock_fetch.return_value = fetched
                self.assertEqual(process_fund_nq(FUND), ("Fund A", expected))

    def test_every_distinct_additional_cik_contributes_once(self, _mock_date, mock_fetch, mock_df):
        """
        Blank entries and repeated CIKs must not produce extra disclosures.
        """
        fund = {**FUND, "CIKs": " 0002222222, ,0001111111,0003333333,0002222222,"}
        mock_fetch.side_effect = lambda cik, *_, **kw: [{"cik": cik}]
        mock_df.side_effect = lambda filings, *_: pd.DataFrame({"Owner": [filings[0]["cik"]]})
        _, frames = process_fund_nq(fund)
        assert frames is not None
        self.assertEqual(
            sorted(pd.concat(frames)["Owner"]), ["0001111111", "0002222222", "0003333333"]
        )

    def test_failure_on_secondary_cik_marks_the_fund_as_failed(
        self, _mock_date, mock_fetch, mock_df
    ):
        """
        The fund's rows come from all its CIKs, so a failure on any of them fails the fund.
        """
        mock_fetch.side_effect = [[{"type": "4"}], None]
        mock_df.return_value = _nq_frame("Fund A", "TICK", "CUSIP0001", "2026-06-01").drop(
            columns="Fund"
        )

        self.assertEqual(process_fund_nq({**FUND, "CIKs": "0002222222"}), ("Fund A", None))


class _RecordingLock:
    """
    Stand-in for file_lock that records when the lock is entered and left.
    """

    def __init__(self, events: list[str]):
        """
        Share the event log with the read/write fakes.
        """
        self.events = events

    def __call__(self, path):
        """
        Return self as the context manager for ``path``.
        """
        self.events.append(f"lock:{path}")
        return self

    def __enter__(self):
        """
        Record the acquisition.
        """
        self.events.append("enter")

    def __exit__(self, *_exc):
        """
        Record the release.
        """
        self.events.append("exit")
        return False


@patch("database.updater.print_centered")
@patch("database.updater.non_quarterly_path", return_value="nq.csv")
@patch("database.updater.write_non_quarterly_filings")
@patch("database.updater.read_non_quarterly_rows")
@patch("database.updater.process_fund_nq")
@patch("database.updater.load_hedge_funds")
class TestRunFetchNqFilings(unittest.TestCase):
    def setUp(self):
        """
        Replace the file lock with a recorder so lock scope can be asserted.
        """
        self.events: list[str] = []
        lock = patch("database.updater.file_lock", _RecordingLock(self.events))
        lock.start()
        self.addCleanup(lock.stop)

    def test_failed_fund_keeps_its_existing_rows(
        self, mock_funds, mock_process, mock_read, mock_write, _mock_path, _mock_print
    ):
        """
        A fund whose fetch failed keeps every row it already had, while a fund
        fetched successfully is replaced by this run's results.
        """
        mock_funds.return_value = [{"Fund": "Fund A"}, {"Fund": "Fund B"}]
        fresh = _nq_frame("Fund A", "NEWT", "CUSIP0009", pd.Timestamp("2026-06-02"))
        mock_process.side_effect = lambda fund, **_: (
            (fund["Fund"], [fresh]) if fund["Fund"] == "Fund A" else (fund["Fund"], None)
        )
        mock_read.return_value = pd.concat(
            [
                _nq_frame("Fund A", "OLDA", "CUSIP0001", "2026-05-20"),
                _nq_frame("Fund B", "OLDB", "CUSIP0002", "2026-05-21"),
                _nq_frame("Fund B", "OLDB", "CUSIP0002", "2026-05-18", shares=50),
            ],
            ignore_index=True,
        )

        run_fetch_nq_filings()

        mock_read.assert_called_once_with("nq.csv")
        saved = pd.concat(mock_write.call_args.args[0], ignore_index=True)
        self.assertEqual(sorted(saved["Ticker"]), ["NEWT", "OLDB", "OLDB"])
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(saved["Date"]))
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(saved["Filing_Date"]))

    def test_worker_exception_preserves_that_fund_and_saves_the_others(
        self, mock_funds, mock_process, mock_read, mock_write, *_
    ):
        """
        A broken CIK or malformed filing affects only its own fund.
        """
        mock_funds.return_value = [{"Fund": "Fund A"}, {"Fund": "Fund B"}]
        fresh = _nq_frame("Fund A", "NEWT", "CUSIP0009", pd.Timestamp("2026-06-02"))

        def process(fund, **_):
            """
            Only the second fund has a bad filing.
            """
            if fund["Fund"] == "Fund B":
                raise ValueError("invalid CIK")
            return "Fund A", [fresh]

        mock_process.side_effect = process
        mock_read.return_value = _nq_frame("Fund B", "OLDB", "CUSIP0002", "2026-05-21")
        outcome = run_fetch_nq_filings()

        self.assertTrue(outcome.saved)
        self.assertEqual(outcome.failed_funds, ("Fund B",))
        self.assertEqual(
            sorted(pd.concat(mock_write.call_args.args[0])["Ticker"]), ["NEWT", "OLDB"]
        )

    def test_carry_over_read_and_save_share_one_lock(
        self, mock_funds, mock_process, mock_read, mock_write, _mock_path, _mock_print
    ):
        """
        The carried rows are read and the file rewritten inside a single lock scope.
        """
        mock_funds.return_value = [{"Fund": "Fund B"}]
        mock_process.return_value = ("Fund B", None)
        mock_read.side_effect = lambda _p: (
            self.events.append("read"),
            _nq_frame("Fund B", "OLDB", "CUSIP0002", "2026-05-21"),
        )[1]
        mock_write.side_effect = lambda *_a, **_k: self.events.append("write")

        run_fetch_nq_filings()

        self.assertEqual(self.events, ["lock:nq.csv", "enter", "read", "write", "exit"])

    def test_failed_carry_over_read_keeps_the_file_untouched(
        self, mock_funds, mock_process, mock_read, mock_write, _mock_path, _mock_print
    ):
        """
        If the existing rows cannot be read, saving would erase the failed funds: abort.
        """
        mock_funds.return_value = [{"Fund": "Fund A"}, {"Fund": "Fund B"}]
        fresh = _nq_frame("Fund A", "NEWT", "CUSIP0009", pd.Timestamp("2026-06-02"))
        mock_process.side_effect = lambda fund, **_: (
            (fund["Fund"], [fresh]) if fund["Fund"] == "Fund A" else (fund["Fund"], None)
        )
        mock_read.side_effect = OSError("unreadable")

        with self.assertLogs("database.updater", level="ERROR"):
            outcome = run_fetch_nq_filings()

        mock_write.assert_not_called()
        self.assertFalse(outcome.saved)

    def test_returns_the_run_outcome(
        self, mock_funds, mock_process, mock_read, mock_write, _mock_path, _mock_print
    ):
        """
        The outcome reports funds, rows saved and failed funds for the run summary.
        """
        mock_funds.return_value = [{"Fund": "Fund A"}, {"Fund": "Fund B"}]
        fresh = pd.concat(
            [
                _nq_frame("Fund A", "NEWT", "CUSIP0009", pd.Timestamp("2026-06-02")),
                _nq_frame("Fund A", "NEWU", "CUSIP0010", pd.Timestamp("2026-06-03")),
            ],
            ignore_index=True,
        )
        mock_process.side_effect = lambda fund, **_: (
            (fund["Fund"], [fresh]) if fund["Fund"] == "Fund A" else (fund["Fund"], None)
        )
        mock_read.return_value = _nq_frame("Fund B", "OLDB", "CUSIP0002", "2026-05-21")

        with self.assertLogs("database.updater", level="WARNING"):
            outcome = run_fetch_nq_filings()

        self.assertEqual(outcome.funds, 2)
        self.assertEqual(outcome.rows_saved, 2)
        self.assertEqual(outcome.failed_funds, ("Fund B",))
        self.assertTrue(outcome.saved)

    def test_carried_over_funds_are_counted(
        self, mock_funds, mock_process, mock_read, mock_write, _mock_path, _mock_print
    ):
        """
        Every fund whose existing rows were carried over increments the metric.
        """
        mock_funds.return_value = [{"Fund": "Fund A"}, {"Fund": "Fund B"}]
        mock_process.side_effect = lambda fund, **_: (fund["Fund"], None)
        mock_read.return_value = _nq_frame("Fund B", "OLDB", "CUSIP0002", "2026-05-21")
        before = REGISTRY.get_sample_value("hft_nq_funds_carried_over_total") or 0.0

        with self.assertLogs("database.updater", level="WARNING"):
            run_fetch_nq_filings()

        after = REGISTRY.get_sample_value("hft_nq_funds_carried_over_total")
        self.assertEqual(after, before + 2)


@patch("database.updater.print_centered")
@patch("database.updater._warn_on_unregistered_splits")
@patch("database.updater.load_hedge_funds")
class TestRunAllFundsReport(unittest.TestCase):
    def test_returns_the_number_of_comparisons_written(self, mock_funds, _mock_warn, _mock_print):
        """
        Only funds whose comparison was saved count toward the run summary.
        """
        mock_funds.return_value = [{"Fund": "Fund A"}, {"Fund": "Fund B"}, {"Fund": "Fund C"}]
        with patch(
            "database.updater.process_fund",
            side_effect=lambda fund, **_kw: fund["Fund"] != "Fund B",
        ):
            self.assertEqual(run_all_funds_report(), 2)


class TestUpdaterLogContext(unittest.TestCase):
    @patch("database.updater._save_nq_with_carry_over", return_value=True)
    @patch("database.updater._warn_on_unregistered_splits")
    @patch("database.updater.load_hedge_funds", return_value=[FUND])
    def test_pool_logs_reach_the_request_stream_with_its_id(self, *_):
        """
        Both updater jobs run inside an SSE worker and must retain that request's context.
        """
        stream = _ContextAwareStdout(io.StringIO())

        def process(fund, **_):
            """
            Emit the worker's request id through the SSE stdout router.
            """
            stream.write(f"{fund['Fund']}:{request_id_var.get()}")
            return fund["Fund"], []

        for run, worker in (
            (run_all_funds_report, "process_fund"),
            (run_fetch_nq_filings, "process_fund_nq"),
        ):
            logs = queue.SimpleQueue()
            with (
                self.subTest(job=worker),
                patch(f"database.updater.{worker}", side_effect=process),
                request_id_var.set("request-42"),
                _request_log_q.set(logs),
            ):
                run()
                events = []
                while not logs.empty():
                    events.append(logs.get_nowait())
                self.assertIn(("log", "Fund A:request-42"), events)


@patch("database.updater.fetch_latest_two_13f_filings")
class TestProcessFund(unittest.TestCase):
    def test_missing_or_failed_fetch_is_not_a_saved_comparison(self, mock_fetch):
        """
        A missing filing or a failed fetch must not count as a saved comparison.
        """
        for result in ([], RuntimeError("boom")):
            with self.subTest(result=result), patch("builtins.print"):
                mock_fetch.side_effect = [result]
                self.assertFalse(process_fund({"CIK": "1", "Fund": "Fund A"}))


if __name__ == "__main__":
    unittest.main()
