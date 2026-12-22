import unittest

from app.ai.prompts import (
    promise_score_weights_prompt,
    quantitative_scores_prompt,
    stock_due_diligence_prompt,
)


class TestPromiseScoreWeightsPrompt(unittest.TestCase):
    def setUp(self):
        self.prompt = promise_score_weights_prompt("2023Q4")

    def test_interpolates_the_quarter(self):
        """
        The quarter reaches the model: the caller passes nothing else.
        """
        self.assertIn("2023Q4", self.prompt)

    def test_has_no_worked_weights_example(self):
        """
        A single numeric example was copied verbatim by weak models; the schema carries the shape.
        """
        self.assertNotIn("EXAMPLE", self.prompt)
        self.assertNotIn('"weight": ', self.prompt)


class TestQuantitativeScoresPrompt(unittest.TestCase):
    def setUp(self):
        self.prompt = quantitative_scores_prompt("AAPL:\n  ticker: AAPL", "2023-12-31")

    def test_interpolates_the_context_and_filing_date(self):
        self.assertIn("AAPL:", self.prompt)
        self.assertIn("2023-12-31", self.prompt)


class TestStockDueDiligencePrompt(unittest.TestCase):
    def setUp(self):
        self.prompt = stock_due_diligence_prompt('ticker: "XYZ"')

    def test_interpolates_the_context(self):
        """
        The stock context reaches the model.
        """
        self.assertIn('ticker: "XYZ"', self.prompt)


# Keywords accepted by both OpenAI-style strict json_schema and Gemini's response_json_schema.
_STRICT_KEYWORDS = frozenset(
    {
        "type",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "enum",
        "description",
        "minimum",
        "maximum",
        "minItems",
        "maxItems",
    }
)
_JSON_TYPES = frozenset({"object", "array", "string", "number", "integer", "boolean", "null"})


class TestResponseSchemas(unittest.TestCase):
    """
    Each schema must stay inside the strict subset both providers enforce.
    """

    def assert_strict(self, schema: dict, path: str = "$") -> None:
        """
        Walks ``schema`` asserting the strict-mode rules at every node.
        """
        self.assertLessEqual(set(schema), _STRICT_KEYWORDS, path)
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        self.assertLessEqual(set(types), _JSON_TYPES, path)
        if "enum" in schema:
            for value in schema["enum"]:
                self.assertIn("null" if value is None else type(value).__name__, {"str", "null"})
                if value is None:
                    self.assertIn("null", types, path)
        if "object" in types:
            self.assertIs(schema["additionalProperties"], False, path)
            self.assertEqual(set(schema["required"]), set(schema["properties"]), path)
            for name, child in schema["properties"].items():
                self.assert_strict(child, f"{path}.{name}")
        if "array" in types:
            self.assert_strict(schema["items"], f"{path}[]")

    def schemas(self) -> dict:
        """
        The three response schemas, by name.
        """
        from app.ai.prompts import DUE_DILIGENCE_SCHEMA, SCORES_SCHEMA, WEIGHTS_SCHEMA

        return {
            "weights": WEIGHTS_SCHEMA,
            "scores": SCORES_SCHEMA,
            "due_diligence": DUE_DILIGENCE_SCHEMA,
        }

    def test_schemas_are_strict_and_json_serializable(self):
        """
        Root objects, closed and fully required, and serializable as sent on the wire.
        """
        import json

        for name, schema in self.schemas().items():
            with self.subTest(schema=name):
                self.assertEqual(schema["type"], "object")
                self.assert_strict(schema)
                self.assertEqual(json.loads(json.dumps(schema)), schema)

    def test_scores_schema_lists_stocks_with_bounded_integer_scores(self):
        """
        Tickers are values in a list, so hyphens and dots need no quoting rules.
        """
        stock = self.schemas()["scores"]["properties"]["stocks"]["items"]
        self.assertEqual(stock["properties"]["ticker"]["type"], "string")
        self.assertEqual(set(stock["properties"]), {"ticker", "risk_score"})
        self.assertEqual(set(stock["required"]), {"ticker", "risk_score"})
        risk = stock["properties"]["risk_score"]
        self.assertEqual((risk["type"], risk["minimum"], risk["maximum"]), ("integer", 1, 100))

    def test_due_diligence_schema_keeps_the_api_shape(self):
        """
        The frontend reads these exact keys, so the shape must not drift.
        """
        schema = self.schemas()["due_diligence"]
        self.assertEqual(
            set(schema["properties"]), {"ticker", "company", "analysis", "investment_thesis"}
        )
        analysis = schema["properties"]["analysis"]["properties"]
        self.assertEqual(
            set(analysis),
            {
                "business_summary",
                "financial_health",
                "financial_health_sentiment",
                "valuation",
                "valuation_sentiment",
                "growth_vs_risks",
                "growth_vs_risks_sentiment",
                "institutional_sentiment",
                "institutional_sentiment_sentiment",
            },
        )
        thesis = schema["properties"]["investment_thesis"]["properties"]
        self.assertEqual(set(thesis), {"overall_sentiment", "thesis", "price_target"})
        self.assertEqual(
            thesis["overall_sentiment"]["enum"], ["Bullish", "Neutral", "Bearish", None]
        )


if __name__ == "__main__":
    unittest.main()
