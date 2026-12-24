"""
Every /api route counts against a per-client budget and the AI endpoints against
a tighter one, while static files and probes stay outside both: one page view
fans out to hundreds of /database CSV reads.

The routing assertions pre-exhaust a bucket, so a throttled route answers 429
before its handler could reach the network, the database or the filesystem.
"""

import asyncio
import unittest
from collections.abc import Awaitable, Callable
from unittest.mock import MagicMock

from fastapi import Request
from fastapi.testclient import TestClient

from app.api.common import (
    AI_RATE_LIMIT,
    API_RATE_LIMIT,
    enforce_ai_rate_limit,
    enforce_api_rate_limit,
    reset_rate_limits,
)
from app.server import app
from tests.api import RATE_LIMIT_DEPENDENCIES

client = TestClient(app)

# The host TestClient reports, i.e. the key its requests land under.
_TEST_CLIENT_IP = "testclient"


def _exhaust(dependency: Callable[[Request], Awaitable[None]], amount: int) -> None:
    """
    Spend the TestClient's whole budget on one rate-limit dependency.
    """
    request = MagicMock()
    request.client.host = _TEST_CLIENT_IP
    for _ in range(amount):
        asyncio.run(dependency(request))


class _EnforcedLimits(unittest.TestCase):
    """
    Lift the suite-wide override of the limits and start from empty buckets.
    """

    def setUp(self):
        """
        Restore the real dependencies for this test only.
        """
        overridden = {
            dependency: app.dependency_overrides.pop(dependency)
            for dependency in RATE_LIMIT_DEPENDENCIES
            if dependency in app.dependency_overrides
        }
        self.addCleanup(app.dependency_overrides.update, overridden)
        reset_rate_limits()
        self.addCleanup(reset_rate_limits)


class TestApiRateLimit(_EnforcedLimits):
    """
    The API-wide budget is enforced on every API router and nowhere else.
    """

    def test_api_route_answers_429_once_the_budget_is_spent(self):
        """
        Requests are served up to the limit, then refused.
        """
        for _ in range(API_RATE_LIMIT.amount):
            self.assertEqual(client.get("/api/database/quarters").status_code, 200)

        response = client.get("/api/database/quarters")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers.get("Retry-After"), str(API_RATE_LIMIT.get_expiry()))

    def test_every_api_router_is_throttled(self):
        """
        A router mounted without the limit would leave its endpoints unbounded.
        """
        _exhaust(enforce_api_rate_limit, API_RATE_LIMIT.amount)
        requests = (
            ("GET", "/api/database/quarters/latest"),
            ("GET", "/api/stocks/AAPL/history"),
            ("GET", "/api/settings/env"),
            ("POST", "/api/update-ticker"),
            ("GET", "/api/me/export"),
            ("GET", "/api/me/api-keys"),
            ("GET", "/api/me/starred"),
            ("POST", "/api/ai/promise-score"),
            ("GET", "/users/me"),
        )
        for method, path in requests:
            with self.subTest(method=method, path=path):
                self.assertEqual(client.request(method, path).status_code, 429)

    def test_static_files_and_probes_are_not_counted(self):
        """
        A spent API budget must not break the per-fund CSV reads or the health probe.
        """
        _exhaust(enforce_api_rate_limit, API_RATE_LIMIT.amount)

        self.assertEqual(client.get("/database/hedge_funds.csv").status_code, 200)
        self.assertEqual(client.get("/health").status_code, 200)
        self.assertNotEqual(client.get("/latest").status_code, 429)


class TestAiRateLimit(_EnforcedLimits):
    """
    The AI endpoints share one tighter bucket.
    """

    def test_ai_endpoints_share_the_ai_budget(self):
        """
        Spending the AI budget on one endpoint closes all four.
        """
        _exhaust(enforce_ai_rate_limit, AI_RATE_LIMIT.amount)
        for path in (
            "/api/ai/promise-score",
            "/api/ai/due-diligence",
            "/api/ai/promise-score/stream",
            "/api/ai/due-diligence/stream",
        ):
            with self.subTest(path=path):
                self.assertEqual(client.post(path, json={}).status_code, 429)


if __name__ == "__main__":
    unittest.main()
