import json
import unittest
from contextlib import contextmanager
from datetime import date
from unittest.mock import patch

from app.stocks.libraries.tradingview_ws import Bar, TradingViewError, fetch_bars

_BAR = Bar(date(2026, 12, 21), 1.9, 2.1, 1.8, 2.0)
_OPENED = 1797863400.0  # 2026-12-21 14:30 UTC


class _FakeSocket:
    """
    Answers each series request like TradingView: bars where the symbol is listed,
    a symbol error followed by the series error elsewhere.
    """

    def __init__(self, listed_on, extra=()):
        self.listed_on = listed_on
        self.sent = []
        self.inbox = [_framed('{"session_id":"x"}'), *extra]
        self.symbols = {}

    def send_str(self, raw):
        self.sent.append(raw)
        payload = raw.split("~m~", 2)[2]
        if not payload.startswith("{"):
            return
        message = json.loads(payload)
        method, params = message["m"], message["p"]
        if method == "resolve_symbol":
            self.symbols[params[1]] = json.loads(params[2][1:])["symbol"].split(":")[0]
        elif method in ("create_series", "modify_series"):
            self._answer(params[2], self.symbols[params[3]], params[3])

    def _answer(self, turn, exchange, symbol):
        if exchange == self.listed_on:
            values = [_OPENED, 1.9, 2.1, 1.8, 2.0, 500.0]
            gap = [_OPENED, None, None, None, None, 0.0]
            series = {"s": [{"i": 0, "v": gap}, {"i": 1, "v": values}], "t": turn}
            self.inbox.append(
                _message("timescale_update", "cs", {"s": series})
                + _message("series_completed", "cs", "s", "streaming", turn, {})
            )
        else:
            self.inbox.append(_message("symbol_error", "cs", symbol, "invalid symbol"))
            self.inbox.append(_message("series_error", "cs", "s", turn, "resolve error"))

    def recv_str(self, *, timeout):
        return self.inbox.pop(0)


def _framed(payload):
    """
    Frames a payload the way the server does.
    """
    return f"~m~{len(payload)}~m~{payload}"


def _message(method, *params):
    """
    Builds a framed server message.
    """
    return _framed(json.dumps({"m": method, "p": params}))


def _fetch(socket):
    """
    Runs a three-exchange lookup against a fake socket.
    """

    @contextmanager
    def connect(*_args, **_kwargs):
        """
        Stands in for the real connection.
        """
        yield socket

    with patch("app.stocks.libraries.tradingview_ws.browser_websocket", connect):
        return fetch_bars("PYYX", "1D", 2, ["NASDAQ", "NYSE", "OTC"])


class TestFetchBars(unittest.TestCase):
    def test_uses_the_first_exchange_listing_the_symbol(self):
        """
        Each exchange that rejects the symbol is skipped; bars without prices are dropped.
        """
        for exchange in ("NASDAQ", "OTC"):
            with self.subTest(exchange):
                self.assertEqual(_fetch(_FakeSocket(exchange)), [_BAR])

    def test_a_symbol_no_exchange_lists_has_no_bars(self):
        """
        An unknown symbol is an answer, not a failure.
        """
        self.assertEqual(_fetch(_FakeSocket(None)), [])

    def test_a_late_error_of_another_turn_does_not_end_the_current_one(self):
        """
        Errors arrive after the next request is sent: only the turn's own one counts.
        """
        late = _message("series_error", "cs", "s", "t9", "resolve error")
        self.assertEqual(_fetch(_FakeSocket("NASDAQ", extra=[late])), [_BAR])

    def test_heartbeats_are_echoed(self):
        """
        TradingView drops a client that does not send its heartbeat back.
        """
        socket = _FakeSocket("NASDAQ", extra=[_framed("~h~7")])

        self.assertEqual(_fetch(socket), [_BAR])
        self.assertIn(_framed("~h~7"), socket.sent)

    def test_a_refused_session_raises(self):
        """
        A refusal must not read as a symbol without prices: the price cache would
        remember it as missing for good.
        """
        refusal = _message("critical_error", "cs", "exceed limit of series in the session")
        with self.assertRaises(TradingViewError):
            _fetch(_FakeSocket("NASDAQ", extra=[refusal]))


if __name__ == "__main__":
    unittest.main()
