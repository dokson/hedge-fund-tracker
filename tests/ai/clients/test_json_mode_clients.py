import unittest
from unittest.mock import MagicMock, patch

from app.ai.clients.zai_client import ZaiClient

_SCHEMA = {
    "type": "object",
    "properties": {"score": {"type": "integer"}},
    "required": ["score"],
    "additionalProperties": False,
}


class TestZaiJsonMode(unittest.TestCase):
    """
    Z.AI documents only plain JSON mode, so a schema must travel in the prompt.
    """

    @patch("app.ai.clients.base_openai_client.OpenAI")
    def test_schema_request_puts_the_schema_in_the_prompt_and_asks_for_json_mode(self, mock_openai):
        """
        The schema reaches the model as text, with plain JSON mode as the only server-side hint.
        """
        create = mock_openai.return_value.chat.completions.create
        create.return_value.__enter__.return_value = [
            MagicMock(choices=[MagicMock(delta=MagicMock(content='{"score": 7}'))])
        ]
        client = ZaiClient(api_key="test_key")
        with patch.object(client, "_log_response"):
            client.generate_content("Rate AAPL.", response_schema=_SCHEMA)

        kwargs = create.call_args.kwargs
        self.assertEqual(kwargs["response_format"], {"type": "json_object"})
        prompt = kwargs["messages"][0]["content"]
        self.assertIn("Rate AAPL.", prompt)
        self.assertIn('"required": [\n    "score"\n  ]', prompt)


if __name__ == "__main__":
    unittest.main()
