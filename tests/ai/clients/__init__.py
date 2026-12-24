import unittest
from contextlib import AbstractContextManager
from types import SimpleNamespace
from unittest.mock import patch

from app.ai.clients import AIClient, GoogleAIClient


def isolate_client(case: unittest.TestCase) -> None:
    """
    Disable response files and retry sleeps, and restore provider state after each test.
    """
    case.enterContext(patch.object(AIClient, "_log_response"))
    case.enterContext(patch("time.sleep"))
    case.enterContext(patch.object(AIClient, "_reasoning_unsupported", set()))
    case.enterContext(patch.object(AIClient, "_structured_rejected", set()))
    case.enterContext(patch.object(GoogleAIClient, "_quota_exhausted_until", {}))


class FakeStream(AbstractContextManager):
    """
    Iterable SDK completion stream that records whether its connection was closed.
    """

    def __init__(self, *contents: str | None, error: BaseException | None = None):
        """
        Hold the text deltas and an optional error to raise after them.
        """
        self._contents = contents
        self._error = error
        self.closed = False

    def __iter__(self):
        """
        Yield one chunk per delta, including chunks without text.
        """
        for content in self._contents:
            choice = SimpleNamespace(delta=SimpleNamespace(content=content))
            yield SimpleNamespace(choices=[choice])
        if self._error is not None:
            raise self._error

    def close(self):
        """
        Record that the underlying connection was released.
        """
        self.closed = True

    def __exit__(self, *exc_info):
        """
        Close on exit, like the SDK's Stream.
        """
        self.close()
