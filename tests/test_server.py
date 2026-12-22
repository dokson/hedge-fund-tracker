import unittest

import numpy as np
import pandas as pd

try:
    import app.server  # noqa: F401 — probe import; tests do their own imports lazily.
except ImportError as _e:  # pragma: no cover — optional dep missing (e.g. fastapi_users)
    raise unittest.SkipTest(f"app.server unavailable: {_e}") from None


def _iter_routes(router):
    """
    Yield every concrete route reachable from a FastAPI app or router.

    FastAPI 0.137 turned `app.routes` into a tree: an included sub-router appears
    as an intermediate node carrying its real routes on `original_router.routes`
    rather than inline. Walking that (and falling back to the flat `.routes` of
    older versions) keeps the route-wiring assertions working regardless of how
    FastAPI composes the app internally, and preserves registration order within
    each router. The public alternative — the OpenAPI schema — is currently
    unusable under the pinned pydantic alpha.
    """
    for route in getattr(router, "routes", []):
        nested = getattr(route, "original_router", None)
        if nested is not None:
            yield from _iter_routes(nested)
        else:
            yield route


class TestDfToJsonSafeRecords(unittest.TestCase):
    """
    Tests for the _df_to_json_safe_records helper that sanitizes ±Infinity and NaN
    so the records can be JSON-encoded without producing the non-standard tokens
    'Infinity' / 'NaN' that browsers reject.
    """

    def test_json_safe_records(self):
        """
        Non-finite floats become null even in float64 columns, where replacing
        NaN with None used to silently fail. Strings and empty results survive.
        """
        from app.api.common import _df_to_json_safe_records

        cases = (
            ({"a": [1.0, np.inf, -np.inf]}, [{"a": 1.0}, {"a": None}, {"a": None}]),
            ({"a": [1.0, np.nan]}, [{"a": 1.0}, {"a": None}]),
            (
                {"a": [1.0, np.inf], "b": ["x", "y"]},
                [{"a": 1.0, "b": "x"}, {"a": None, "b": "y"}],
            ),
            ({}, []),
        )
        for columns, expected in cases:
            with self.subTest(columns=columns):
                self.assertEqual(_df_to_json_safe_records(pd.DataFrame(columns)), expected)


class TestServer(unittest.TestCase):
    """
    Tests for the FastAPI server module and its route configuration.
    """

    def test_openapi_schema_builds(self):
        """
        The OpenAPI schema must generate without raising.

        The SSE endpoints return StreamingResponse. With `from __future__ import
        annotations` their return annotation is a string ForwardRef; if the class
        isn't importable at runtime, FastAPI can't see it's a Response subclass,
        treats it as a response model and pydantic raises — taking /docs and
        /openapi.json down with it. This locks the schema build in as a contract.
        """
        from app.server import app

        schema = app.openapi()
        self.assertIn("/api/ai/promise-score/stream", schema["paths"])
        self.assertIn("/api/update-all/stream", schema["paths"])

    def test_latest_quarter_route_is_registered_before_parameterized_quarter(self):
        """
        FastAPI matches routes in registration order, so the literal "/latest"
        endpoint must precede "/{quarter}" to avoid being shadowed.
        """
        from app.server import app

        paths = [getattr(r, "path", "") for r in _iter_routes(app)]
        latest_idx = paths.index("/api/database/quarters/latest")
        param_idx = paths.index("/api/database/quarters/{quarter}")
        self.assertLess(latest_idx, param_idx)


class TestSSEContextIsolation(unittest.TestCase):
    """
    Tests that the SSE stdout-capture mechanism (`_ContextAwareStdout` +
    `_request_log_q`) isolates concurrent requests. Each request must only see
    its own prints, never another request's output. This is the contract that
    makes the server multi-tenant safe.
    """

    def setUp(self):
        """
        Routes prints through the SSE wrapper over the runner's stdout: `unittest -b`
        swaps sys.stdout per test, after app.api.sse installed the wrapper at import.
        """
        import sys
        from unittest.mock import patch

        from app.api.sse import _ContextAwareStdout

        patcher = patch("sys.stdout", _ContextAwareStdout(sys.stdout))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_two_concurrent_runners_do_not_mix_output(self):
        """
        Run two SSE-style targets concurrently from different threads. Each
        prints its own marker; the queues bound to each context must contain
        only that context's marker, never the other's.
        """
        import threading

        from app.server import _request_log_q

        q_a: queue.SimpleQueue[tuple[str, str]] = queue.SimpleQueue()
        q_b: queue.SimpleQueue[tuple[str, str]] = queue.SimpleQueue()
        barrier = threading.Barrier(2)

        def runner(q, marker):
            token = _request_log_q.set(q)
            try:
                barrier.wait()  # ensure both threads are inside the context simultaneously
                for _ in range(20):
                    print(marker)
            finally:
                _request_log_q.reset(token)

        ta = threading.Thread(target=runner, args=(q_a, "AAA"))
        tb = threading.Thread(target=runner, args=(q_b, "BBB"))
        ta.start()
        tb.start()
        ta.join()
        tb.join()

        a_lines = []
        while not q_a.empty():
            a_lines.append(q_a.get_nowait()[1])
        b_lines = []
        while not q_b.empty():
            b_lines.append(q_b.get_nowait()[1])

        self.assertEqual(a_lines, ["AAA"] * 20)
        self.assertEqual(b_lines, ["BBB"] * 20)

    def test_print_outside_context_falls_through_to_real_stdout(self):
        """
        When no contextvar is set (e.g. uvicorn logs, CLI mode), `print()` must
        pass through to the original stdout instead of being swallowed.
        """
        import io

        from app.server import _ContextAwareStdout, _request_log_q

        buf = io.StringIO()
        wrapper = _ContextAwareStdout(buf)

        # Sanity: contextvar is None outside any handler.
        self.assertIsNone(_request_log_q.get())

        wrapper.write("hello\n")
        self.assertEqual(buf.getvalue(), "hello\n")


class TestSSETerminalSignal(unittest.TestCase):
    """
    Tests that the SSE worker always enqueues a terminal ("result"/"error") item,
    on every exit path. If it didn't, the consumer's blocking `log_q.get()` would
    hang forever — leaking an executor thread and an open HTTP connection.
    """

    def test_normal_result_emits_result_item(self):
        """
        A target that returns a value enqueues a single ("result", value) item.
        """
        from app.server import _run_sse_target

        q: queue.SimpleQueue = queue.SimpleQueue()
        _run_sse_target(lambda: {"ok": 1}, q)

        self.assertEqual(q.get_nowait(), ("result", {"ok": 1}))
        self.assertTrue(q.empty())

    def test_base_exception_still_emits_terminal_item(self):
        """
        Even a BaseException (SystemExit, KeyboardInterrupt) must produce a
        terminal item so the consumer never blocks forever. This is the gap the
        old `except Exception` left open.
        """
        from app.server import _run_sse_target

        q: queue.SimpleQueue = queue.SimpleQueue()

        def target():
            raise SystemExit("shutdown mid-stream")

        _run_sse_target(target, q)
        self.assertEqual(q.get_nowait()[0], "error")
        self.assertTrue(q.empty())

    def test_contextvar_is_reset_after_run(self):
        """
        The per-request contextvar must be reset on exit so the worker thread
        (and any thread reusing the context) doesn't leak the queue binding.
        """
        from app.server import _request_log_q, _run_sse_target

        q: queue.SimpleQueue = queue.SimpleQueue()
        _run_sse_target(lambda: None, q)
        self.assertIsNone(_request_log_q.get())


class TestValidateDeploymentSecrets(unittest.TestCase):
    """
    Startup guard that refuses dev-default signing secrets in a production
    (secure-cookie) posture, while staying silent for the local tool.
    """

    def test_signing_secret_policy(self):
        """
        Local defaults are allowed. Production refuses public values and a
        shared key that would let a verification token reset a password.
        """
        from contextlib import nullcontext
        from unittest.mock import patch

        from app.server import _validate_deployment_secrets

        cases = (
            ("local", False, "dev-only-change-in-production", "a-real-strong-secret", False),
            ("dev default", True, "dev-only-change-in-production", "a-real-strong-secret", True),
            (
                "example placeholder",
                True,
                "a-real-strong-secret",
                "REPLACE_ME_with_a_DIFFERENT_random_32_byte_secret",
                True,
            ),
            ("shared key", True, "the-same-strong-secret", "the-same-strong-secret", True),
            ("distinct keys", True, "strong-reset-secret", "strong-verify-secret", False),
        )
        for case, secure, reset, verify, rejected in cases:
            with (
                self.subTest(case=case),
                patch("app.auth.backend.COOKIE_SECURE", secure),
                patch("app.auth.manager.RESET_PASSWORD_TOKEN_SECRET", reset),
                patch("app.auth.manager.VERIFICATION_TOKEN_SECRET", verify),
                self.assertRaises(RuntimeError) if rejected else nullcontext(),
            ):
                _validate_deployment_secrets()


# Make `queue` available to the SSE isolation test without polluting module top
import queue  # noqa: E402

if __name__ == "__main__":
    unittest.main()
