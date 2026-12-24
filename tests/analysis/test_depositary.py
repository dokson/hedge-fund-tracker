import unittest

from app.analysis.depositary import listed_units


class TestListedUnits(unittest.TestCase):
    def test_exact_ratio_converts_ordinary_shares_to_receipts(self):
        """
        A 10% stake in a million receipts is 100,000 receipts even at exactly 5:1.
        """
        self.assertEqual(listed_units(500_000, 10.0, 1_000_000), 100_000)

    def test_converts_by_the_confirmed_ratio_when_it_is_unambiguous(self):
        # 24.7M ordinary reported as 12.7% of a class listed as 39.76M receipts
        # implies five ordinary each; the filed count divided by five is exact,
        # where the reported percentage is only good to one decimal.
        self.assertEqual(listed_units(24_699_825, 12.7, 39_759_402), 4_939_965)

    def test_falls_back_to_the_percentage_when_the_ratio_is_ambiguous(self):
        # Around 27, neighbouring integer ratios sit ~3.7% apart, inside the
        # measurement error, so no integer can be confirmed. The stake is then
        # taken straight from the percentage of the class.
        self.assertEqual(listed_units(131_628_075, 7.1, 68_861_195), 4_889_145)

    def test_a_stated_ratio_holds_when_the_shares_outstanding_drift(self):
        # The filing says four ordinary shares per receipt; the provider's count
        # moved from 708M to 784M receipts between two fetches of that filing.
        for outstanding in (707_750_758, 784_478_964):
            with self.subTest(outstanding=outstanding):
                self.assertEqual(listed_units(134_472_644, 4.75, outstanding, 4), 33_618_161)

    def test_a_stated_ratio_does_not_convert_a_count_already_in_receipts(self):
        cases = (
            ("counted in receipts", 1_331_614, 6.02, 20_589_678, 20),
            ("closer to neither unit", 8_173_090, 5.13, 100_545_220, 2),
            ("one ordinary share per receipt", 14_108_235, 5.1, 253_715_190, 1),
        )
        for name, shares, pct, outstanding, stated in cases:
            with self.subTest(name):
                self.assertIsNone(listed_units(shares, pct, outstanding, stated))

    def test_a_small_gap_that_is_no_whole_ratio_is_not_converted(self):
        # A share issue the provider has not caught up with, not a receipt.
        self.assertIsNone(listed_units(32_500_000, 5.2, 341_869_163))

    def test_ordinary_listings_and_small_discrepancies_are_not_converted(self):
        # A rounded percentage or stale count can leave a 1.2x discrepancy.
        for shares in (1_000_000, 1_200_000):
            with self.subTest(shares=shares):
                self.assertIsNone(listed_units(shares, 5.0, 20_000_000))

    def test_missing_or_invalid_stake_inputs_prevent_conversion(self):
        shares, pct, outstanding = 24_699_825, 12.7, 39_759_402
        for filed, percentage, total in (
            (shares, None, outstanding),
            (shares, float("nan"), outstanding),
            (shares, pct, None),
            (0, pct, outstanding),
            (shares, 0.0, outstanding),
            (shares, pct, 0),
            (shares, 150.0, outstanding),
        ):
            with self.subTest(shares=filed, pct=percentage, outstanding=total):
                self.assertIsNone(listed_units(filed, percentage, total))

    def test_a_stake_can_never_exceed_the_class(self):
        # A conversion implying more units than exist is not a conversion.
        self.assertIsNone(listed_units(24_699_825, 99.9, 1_000))


if __name__ == "__main__":
    unittest.main()
