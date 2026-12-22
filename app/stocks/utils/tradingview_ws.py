"""
Daily, weekly and monthly price bars from TradingView's chart WebSocket.

The protocol is undocumented. Every message is framed as ``~m~<length>~m~<json>``
and every answer about a series names the turn it belongs to, which is how the
answers for one exchange are told from late ones for the exchange tried before it.
A session allows a single series: it is created for the first exchange, then
pointed at the next one.
"""

import json
import re
import secrets
import time
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime
from typing import Any, NamedTuple

from app.stocks.utils.browser_http import browser_websocket

_URL = "wss://data.tradingview.com/socket.io/websocket"
_ORIGIN = "https://www.tradingview.com"
_FRAME_HEADER = re.compile(r"~m~\d+~m~")
_SERIES = "s"
# For the whole lookup: each exchange answers in about half a second, known symbol or not.
_LOOKUP_TIMEOUT_S = 20.0


class TradingViewError(RuntimeError):
    """
    TradingView refused the session, so no answer about the symbol was obtained.
    """


class Bar(NamedTuple):
    """
    One split-adjusted price bar, dated by the day its session opens (UTC).
    """

    day: date
    open: float
    high: float
    low: float
    close: float


def _frame(payload: str) -> str:
    """
    Wraps a payload in the protocol's length header.
    """
    return f"~m~{len(payload)}~m~{payload}"


def _request(method: str, *params: object) -> str:
    """
    Builds a framed method call.
    """
    return _frame(json.dumps({"m": method, "p": params}, separators=(",", ":")))


def _bars(series: dict[str, Any]) -> list[Bar]:
    """
    Reads the complete bars of a series update.
    """
    return [
        Bar(datetime.fromtimestamp(opened, UTC).date(), *prices)
        for opened, *prices in (item["v"][:5] for item in series.get("s", []))
        if len(prices) == 4 and None not in prices
    ]


def _messages(ws: Any, deadline: float) -> Iterator[tuple[str, list]]:
    """
    Yields the (method, params) messages received until the deadline, answering
    the heartbeats that keep the connection open.
    """
    while True:
        raw = ws.recv_str(timeout=max(deadline - time.monotonic(), 0))
        for payload in filter(None, _FRAME_HEADER.split(raw)):
            if payload.startswith("~h~"):
                ws.send_str(_frame(payload))
                continue
            message = json.loads(payload)
            if "m" in message:
                yield message["m"], message["p"]


def _read_series(messages: Iterator[tuple[str, list]], turn: str) -> list[Bar]:
    """
    Collects one turn's bars, or none when its exchange does not list the symbol.
    """
    bars: list[Bar] = []
    for method, params in messages:
        if method in ("critical_error", "protocol_error"):
            raise TradingViewError(str(params)[:200])
        if method == "timescale_update":
            series = params[1].get(_SERIES, {})
            if series.get("t") == turn:
                bars.extend(_bars(series))
        elif (method == "series_error" and params[2] == turn) or (
            method == "series_completed" and params[3] == turn
        ):
            break
    return bars


def fetch_bars(ticker: str, interval: str, count: int, exchanges: Sequence[str]) -> list[Bar]:
    """
    Fetches the last ``count`` bars of a ticker, oldest first, from the first
    exchange that lists it; empty when none does.

    Args:
        ticker (str): The symbol, without its exchange.
        interval (str): "1D", "1W" or "1M".
        count (int): Bars to fetch.
        exchanges (Sequence[str]): Exchanges to try, in order.

    Raises:
        TradingViewError: when TradingView refuses the session.
        curl_cffi.CurlError: when the connection fails or stops answering.
    """
    session = f"cs_{secrets.token_hex(6)}"
    deadline = time.monotonic() + _LOOKUP_TIMEOUT_S
    with browser_websocket(_URL, headers={"Origin": _ORIGIN}) as ws:
        ws.send_str(_request("set_auth_token", "unauthorized_user_token"))
        ws.send_str(_request("chart_create_session", session, ""))
        messages = _messages(ws, deadline)
        for index, exchange in enumerate(exchanges):
            symbol, turn = f"sym{index}", f"t{index}"
            spec = {
                "symbol": f"{exchange}:{ticker}",
                "adjustment": "splits",
                "session": "regular",
            }
            ws.send_str(_request("resolve_symbol", session, symbol, f"={json.dumps(spec)}"))
            if index == 0:
                ws.send_str(
                    _request("create_series", session, _SERIES, turn, symbol, interval, count, "")
                )
            else:
                ws.send_str(_request("modify_series", session, _SERIES, turn, symbol, interval, ""))
            if bars := _read_series(messages, turn):
                return bars
    return []
