"""
Rate limits are counted per client IP and every TestClient request shares one,
so the suite would spend the API budget within a minute. The tests that check
the limits themselves restore them.
"""

from app.api.common import enforce_ai_rate_limit, enforce_api_rate_limit
from app.server import app


async def _unlimited() -> None:
    """
    Stand-in for a rate-limit dependency that never refuses.
    """


RATE_LIMIT_DEPENDENCIES = (enforce_api_rate_limit, enforce_ai_rate_limit)

for _dependency in RATE_LIMIT_DEPENDENCIES:
    app.dependency_overrides[_dependency] = _unlimited
