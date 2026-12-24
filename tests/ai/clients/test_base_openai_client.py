import unittest
from unittest.mock import patch

import httpx2 as httpx
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    NotFoundError,
    RateLimitError,
)
from prometheus_client import REGISTRY
from tenacity import RetryError

from app.ai.clients.base_client import AIClient
from app.ai.clients.base_openai_client import OpenAIClient, OpenAIProviderConfig
from tests.ai.clients import FakeStream, isolate_client

_REQUEST = httpx.Request("POST", "https://api.test-provider.com/v1")


def _response(status: int) -> httpx.Response:
    """
    Builds a bare HTTP response with the given status for SDK error construction.
    """
    return httpx.Response(status, request=_REQUEST)


def _reasoning_effort_rejected() -> BadRequestError:
    """
    Builds the 400 error a provider raises when a model doesn't support the
    ``reasoning_effort`` parameter (mirrors Groq's actual error message).
    """
    response = httpx.Response(
        400, request=httpx.Request("POST", "https://api.test-provider.com/v1")
    )
    return BadRequestError(
        "`reasoning_effort` is not supported with this model", response=response, body=None
    )


class ConcreteOpenAIClient(OpenAIClient):
    """
    Minimal concrete subclass used to test OpenAIClient behaviour without
    depending on any real provider credentials.
    """

    DEFAULT_MODEL = "test-model-v1"
    CONFIG = OpenAIProviderConfig(
        base_url="https://api.test-provider.com/v1",
        api_key_env="TEST_API_KEY",
    )


class TestOpenAIClientGenerateContent(unittest.TestCase):
    def setUp(self):
        """
        Isolate retries and provider rejection memory.
        """
        isolate_client(self)

    @patch("app.ai.clients.base_openai_client.OpenAI")
    def test_reads_and_closes_the_stream(self, mock_openai):
        """
        Join streamed text deltas and release the connection, even for an empty answer.
        """
        with patch.dict("os.environ", {"TEST_API_KEY": "key"}):
            client = ConcreteOpenAIClient()
        for contents, expected in (
            (("Generated ", "text"), "Generated text"),
            ((None,), ""),
            (("hi",), "hi"),
        ):
            with self.subTest(contents=contents):
                stream = FakeStream(*contents)
                mock_openai.return_value.chat.completions.create.return_value = stream
                self.assertEqual(client.generate_content("Test prompt"), expected)
                self.assertTrue(stream.closed)

    @patch("app.ai.clients.base_openai_client.OpenAI")
    def test_retries_transient_errors(self, mock_openai):
        """
        Connection failures, timeouts, rate limits and 5xx responses are retried
        until attempts run out, then the RetryError propagates.
        """
        transient = [
            APIConnectionError(request=_REQUEST),
            APITimeoutError(request=_REQUEST),
            RateLimitError("slow down", response=_response(429), body=None),
            InternalServerError("boom", response=_response(500), body=None),
            APIStatusError("bad gateway", response=_response(502), body=None),
        ]
        for exc in transient:
            with self.subTest(exc=type(exc).__name__):
                mock_instance = mock_openai.return_value
                mock_instance.chat.completions.create.reset_mock()
                mock_instance.chat.completions.create.side_effect = exc
                with patch.dict("os.environ", {"TEST_API_KEY": "key"}):
                    client = ConcreteOpenAIClient()
                with self.assertRaises(RetryError):
                    client.generate_content("Test prompt")
                self.assertEqual(mock_instance.chat.completions.create.call_count, 3)

    @patch("app.ai.clients.base_openai_client.OpenAI")
    def test_does_not_retry_permanent_errors(self, mock_openai):
        """
        Auth failures, bad requests, missing models and unknown errors fail on the first attempt.
        """
        permanent = [
            AuthenticationError("bad key", response=_response(401), body=None),
            BadRequestError("bad request", response=_response(400), body=None),
            NotFoundError("no model", response=_response(404), body=None),
            RuntimeError("unexpected"),
        ]
        for exc in permanent:
            with self.subTest(exc=type(exc).__name__):
                mock_instance = mock_openai.return_value
                mock_instance.chat.completions.create.reset_mock()
                mock_instance.chat.completions.create.side_effect = exc
                with patch.dict("os.environ", {"TEST_API_KEY": "key"}):
                    client = ConcreteOpenAIClient()
                with self.assertRaises(type(exc)):
                    client.generate_content("Test prompt")
                self.assertEqual(mock_instance.chat.completions.create.call_count, 1)

    @patch("app.ai.clients.base_openai_client.OpenAI")
    def test_stream_is_closed_when_iteration_fails(self, mock_openai):
        """
        A stream that breaks mid-read is still closed.
        """
        stream = FakeStream("partial", error=RuntimeError("connection reset"))
        mock_openai.return_value.chat.completions.create.return_value = stream

        with patch.dict("os.environ", {"TEST_API_KEY": "key"}):
            client = ConcreteOpenAIClient()
        with self.assertRaises(RuntimeError):
            client._stream_completion("p", {}, "m", 0.0)

        self.assertTrue(stream.closed)

    @patch("app.ai.clients.base_openai_client.OpenAI")
    def test_reasoning_fallback_works_with_non_default_level(self, mock_openai):
        """
        A model rejecting a HIGH reasoning_effort is retried without it.
        """
        mock_instance = mock_openai.return_value
        mock_instance.chat.completions.create.side_effect = [
            _reasoning_effort_rejected(),
            FakeStream("OK"),
            FakeStream("OK again"),
        ]
        with patch.dict("os.environ", {"TEST_API_KEY": "key"}):
            client = ConcreteOpenAIClient()

        self.assertEqual(client.generate_content("Hello!", reasoning="high"), "OK")
        client.generate_content("Hello again!")

        calls = mock_instance.chat.completions.create.call_args_list
        self.assertEqual(calls[0].kwargs["extra_body"], {"reasoning_effort": "high"})
        self.assertEqual(calls[1].kwargs["extra_body"], {})
        self.assertEqual(calls[2].kwargs["extra_body"], {})
        for call in calls:
            self.assertNotIn("reasoning", call.kwargs)


_SCHEMA = {
    "type": "object",
    "properties": {"a": {"type": "integer"}},
    "required": ["a"],
    "additionalProperties": False,
}


def _structured_output_rejected(status: int = 400, mode: str = "json_schema") -> APIStatusError:
    """
    Builds the error a provider raises when a model doesn't support a
    ``response_format`` mode (mirrors Groq's actual error message).
    """
    response = _response(status)
    message = f"`response_format` of type `{mode}` is not supported with this model"
    error_cls = {400: BadRequestError, 404: NotFoundError}.get(status, APIStatusError)
    return error_cls(message, response=response, body=None)


class TestOpenAIClientStructuredOutput(unittest.TestCase):
    """
    ``response_schema`` maps to ``response_format``, degrading on rejection.
    """

    def setUp(self):
        """
        Patches the OpenAI SDK and sleep, and clears the shared rejection memories.
        """
        isolate_client(self)
        sdk = self.enterContext(patch("app.ai.clients.base_openai_client.OpenAI"))
        self.create = sdk.return_value.chat.completions.create
        with patch.dict("os.environ", {"TEST_API_KEY": "key"}):
            self.client = ConcreteOpenAIClient()

    def formats(self) -> list:
        """
        The response_format of every request sent, in order (None when absent).
        """
        return [c.kwargs.get("response_format") for c in self.create.call_args_list]

    def test_schema_mode_sends_strict_json_schema(self):
        """
        The strongest mode asks the provider to enforce the schema strictly.
        """
        self.create.return_value = FakeStream('{"a": 1}')
        self.assertEqual(self.client.generate_content("p", response_schema=_SCHEMA), '{"a": 1}')
        self.assertEqual(
            self.formats(),
            [
                {
                    "type": "json_schema",
                    "json_schema": {"name": "response", "schema": _SCHEMA, "strict": True},
                }
            ],
        )
        self.assertEqual(self.client.last_structured_mode, "schema")

    def test_no_schema_sends_no_response_format(self):
        """
        Plain-text requests are unchanged.
        """
        self.create.return_value = FakeStream("ok")
        self.client.generate_content("p")
        self.assertEqual(self.formats(), [None])

    def test_degrades_to_json_object_then_prompt_only(self):
        """
        A rejected json_schema falls to json_object, then to no response_format.
        """
        self.create.side_effect = [
            _structured_output_rejected(mode="json_schema"),
            _structured_output_rejected(mode="json_object"),
            FakeStream('{"a": 1}'),
            FakeStream('{"a": 1}'),
        ]
        self.client.generate_content("p", response_schema=_SCHEMA)
        self.assertEqual(self.formats()[1:], [{"type": "json_object"}, None])
        last_prompt = self.create.call_args.kwargs["messages"][0]["content"]
        self.assertIn('"additionalProperties": false', last_prompt)
        self.assertEqual(self.client.last_structured_mode, "prompt")
        self.client.generate_content("p", response_schema=_SCHEMA)
        self.assertIsNone(self.formats()[3])

    def test_schema_validation_failure_is_an_invalid_response(self):
        """
        Output failing the provider's schema check surfaces as a retryable invalid
        response, sent once and without degrading the remembered mode.
        """
        from app.ai.clients.base_client import InvalidAIResponseError

        message = "Failed to validate JSON. code: json_validate_failed"
        self.create.side_effect = BadRequestError(message, response=_response(400), body=None)

        with self.assertRaises(InvalidAIResponseError):
            self.client.generate_content("p", response_schema=_SCHEMA)

        self.assertEqual(self.create.call_count, 1)
        self.assertEqual(AIClient._structured_rejected, set())

    def test_recognises_router_rejections(self):
        """
        Routers can change the rejection status or wrap the upstream error message.
        """
        for error in (
            _structured_output_rejected(status=404),
            _structured_output_rejected(status=422),
            BadRequestError(
                "Provider returned error: model features structured outputs not support",
                response=_response(400),
                body=None,
            ),
            BadRequestError(
                "Provider returned error: model does not support feature: structured-outputs",
                response=_response(400),
                body=None,
            ),
        ):
            with self.subTest(status=error.status_code, message=str(error)):
                self.assertTrue(self.client._is_structured_output_rejected(error))

    def test_reasoning_rejection_is_not_a_structured_rejection(self):
        """
        The two fallbacks are independent: each only reacts to its own error.
        """
        self.assertFalse(self.client._is_structured_output_rejected(_reasoning_effort_rejected()))

    def test_reasoning_and_schema_fallbacks_compose(self):
        """
        A model rejecting reasoning_effort keeps its enforced schema.
        """
        self.create.side_effect = [_reasoning_effort_rejected(), FakeStream("{}")]
        self.client.generate_content("p", response_schema=_SCHEMA)
        last = self.create.call_args.kwargs
        self.assertEqual(last["response_format"]["type"], "json_schema")
        self.assertEqual(last["extra_body"], {})

    def test_unrelated_bad_request_propagates(self):
        """
        A 400 that isn't about response_format is not treated as a mode rejection.
        """
        self.create.side_effect = BadRequestError(
            "context length exceeded", response=_response(400), body=None
        )
        with self.assertRaises(BadRequestError):
            self.client.generate_content("p", response_schema=_SCHEMA)
        self.assertEqual(AIClient._structured_rejected, set())


class TestOpenAIClientRetryMetrics(unittest.TestCase):
    @patch("time.sleep")
    @patch("app.ai.clients.base_openai_client.OpenAI")
    def test_each_transient_retry_is_counted(self, mock_openai, _sleep):
        """
        Every backoff before a new attempt increments the retry outcome.
        """
        labels = {"provider": "ConcreteOpenAIClient", "outcome": "retry"}
        before = REGISTRY.get_sample_value("hft_llm_calls_total", labels) or 0.0
        mock_openai.return_value.chat.completions.create.side_effect = APIConnectionError(
            request=_REQUEST
        )
        with patch.dict("os.environ", {"TEST_API_KEY": "key"}):
            client = ConcreteOpenAIClient()

        with self.assertRaises(RetryError):
            client.generate_content("Test prompt")

        self.assertEqual(REGISTRY.get_sample_value("hft_llm_calls_total", labels), before + 2)


if __name__ == "__main__":
    unittest.main()
