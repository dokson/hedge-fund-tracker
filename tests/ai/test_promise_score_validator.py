import unittest

from app.ai.promise_score_validator import PromiseScoreValidator, normalize_weights


class TestValidateWeightValues(unittest.TestCase):
    def test_accepts_finite_non_zero_weights_with_a_positive_one(self):
        """
        Arbitrary magnitudes are fine: normalization happens downstream.
        """
        weights = {"Holder_Count": 3.0, "Net_Buyers": 0.4, "Seller_Count": -2.0}

        self.assertEqual(PromiseScoreValidator.validate_weight_values(weights), [])

    def test_rejects_zero_and_non_finite_weights(self):
        """
        Identify every metric that cannot safely be normalized.
        """
        for invalid in ({"Delta": 0.0}, {"Delta": float("nan"), "Total_Value": float("inf")}):
            with self.subTest(invalid=invalid):
                errors = PromiseScoreValidator.validate_weight_values(
                    {"Holder_Count": 1.0, **invalid}
                )
                for metric in invalid:
                    self.assertTrue(any(metric in e for e in errors))

    def test_rejects_only_negative_weights(self):
        """
        With no positive weight the score could only penalize selling.
        """
        errors = PromiseScoreValidator.validate_weight_values(
            {"Seller_Count": -1.0, "Close_Count": -0.5}
        )

        self.assertTrue(any("positive" in e for e in errors))


class TestNormalizeWeights(unittest.TestCase):
    def test_keeps_signs_with_mixed_weights(self):
        """
        Absolute values sum to 1 and each sign survives.
        """
        result = normalize_weights({"A": 6.0, "B": 2.0, "C": -2.0})

        self.assertAlmostEqual(result["A"], 0.6)
        self.assertAlmostEqual(result["B"], 0.2)
        self.assertAlmostEqual(result["C"], -0.2)
        self.assertAlmostEqual(sum(abs(v) for v in result.values()), 1.0)

    def test_raises_when_there_is_nothing_to_normalize_by(self):
        """
        All-zero and empty mappings both have a zero absolute sum.
        """
        for weights in ({"A": 0.0, "B": 0.0}, {}):
            with self.subTest(weights=weights), self.assertRaises(ValueError):
                normalize_weights(weights)


class TestPromiseScoreValidatorValidateWeightSigns(unittest.TestCase):
    def test_returns_empty_list_for_correctly_signed_weights(self):
        """
        Positive weights on positive metrics and negative weights on the
        selling metrics pass with no offenders.
        """
        weights = {"Holder_Count": 0.8, "Net_Buyers": 0.4, "Seller_Count": -0.2}

        result = PromiseScoreValidator.validate_weight_signs(weights)

        self.assertEqual(result, [])

    def test_flags_wrongly_signed_metrics(self):
        """
        Do not reward selling or penalize conviction.
        """
        for metric, weights in (
            ("Seller_Count", {"Seller_Count": 0.6, "Holder_Count": 0.4}),
            ("Close_Count", {"Close_Count": 0.6, "Holder_Count": 0.4}),
            ("High_Conviction_Count", {"High_Conviction_Count": -0.5, "Net_Buyers": 1.5}),
        ):
            with self.subTest(metric=metric):
                self.assertEqual(PromiseScoreValidator.validate_weight_signs(weights), [metric])


class TestPromiseScoreValidatorValidateMetrics(unittest.TestCase):
    def test_returns_invalid_metrics(self):
        """
        Returns a list containing only the unrecognized metric names.
        """
        metrics = ["Total_Value", "NonExistentMetric", "AnotherBadOne"]

        result = PromiseScoreValidator.validate_metrics(metrics)

        self.assertEqual(result, ["NonExistentMetric", "AnotherBadOne"])

    def test_returns_empty_list_for_empty_input(self):
        """
        Returns an empty list when given an empty metrics list.
        """
        result = PromiseScoreValidator.validate_metrics([])

        self.assertEqual(result, [])


class TestValidateMetricCount(unittest.TestCase):
    def test_accepts_counts_inside_the_range(self):
        """
        Returns an empty message for any count between MIN_METRICS and MAX_METRICS.
        """
        for count in range(
            PromiseScoreValidator.MIN_METRICS, PromiseScoreValidator.MAX_METRICS + 1
        ):
            weights = {f"Metric{i}": 0.1 for i in range(count)}

            self.assertEqual(PromiseScoreValidator.validate_metric_count(weights), "")

    def test_rejects_counts_outside_the_range(self):
        """
        Report the violated limit for counts just outside the permitted range.
        """
        for bound, limit, offset, weight in (
            ("minimum", PromiseScoreValidator.MIN_METRICS, -1, 0.2),
            ("maximum", PromiseScoreValidator.MAX_METRICS, 1, 0.05),
        ):
            with self.subTest(bound=bound):
                weights = {f"Metric{i}": weight for i in range(limit + offset)}
                message = PromiseScoreValidator.validate_metric_count(weights)
                self.assertIn(str(limit), message)
                self.assertIn(bound, message)


if __name__ == "__main__":
    unittest.main()
