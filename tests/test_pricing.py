import unittest

from backend.api.pricing import estimate_scan

DELHI = [
    {"name": "Vasant Kunj", "city": "New Delhi", "area": "Vasant Kunj", "lat": 28.52, "lng": 77.1591},
    {"name": "Dwarka", "city": "New Delhi", "area": "Dwarka", "lat": 28.5921, "lng": 77.046},
    {"name": "Sector 50 Noida", "city": "Noida", "area": "Sector 50 Noida", "lat": 28.571, "lng": 77.36},
]


class PricingTests(unittest.TestCase):
    def test_local_and_national_platform_costs_use_distinct_geographic_scopes(self):
        estimate = estimate_scan(
            platforms=["blinkit", "amazon"],
            queries=["face serum", "vitamin c serum"],
            locations=DELHI,
            max_items_per_query=20,
            spend_cap_usd=20,
        )
        blinkit, amazon = estimate["platforms"]
        # Blinkit: 20 results x 2 phrases x 3 localities at $0.0015, plus 3 run starts.
        self.assertAlmostEqual(blinkit["estimated_cost_usd"], 120 * 0.0015 + 3 * 0.00005, places=4)
        self.assertEqual(blinkit["actor_runs"], 3)
        self.assertEqual(blinkit["locations"], 3)
        # Amazon is national: one area, pilot rate because its current price is unconfirmed.
        self.assertEqual(amazon["locations"], 1)
        self.assertEqual(amazon["scope"], "national")
        self.assertFalse(amazon["price_verified"])
        self.assertIn("amazon", estimate["cost_basis"])
        self.assertAlmostEqual(estimate["buffered_estimate_usd"], estimate["estimated_cost_usd"] * 1.5, places=3)
        self.assertTrue(estimate["ready"])

    def test_flags_localities_an_actor_cannot_take_before_launch(self):
        estimate = estimate_scan(
            ["blinkit", "instamart"], ["sunscreen"],
            [{"name": "Bandra West", "city": "Mumbai", "area": "Bandra West"},
             {"name": "Somewhere", "city": "Shillong", "area": "Somewhere", "lat": 25.57, "lng": 91.88}],
            20, 5,
        )
        self.assertFalse(estimate["ready"])
        blinkit, instamart = estimate["platforms"]
        self.assertEqual(blinkit["locations"], 1)
        self.assertIn("coordinates", blinkit["skipped_locations"][0])
        self.assertEqual(instamart["locations"], 1)
        self.assertIn("Instamart", instamart["skipped_locations"][0])

    def test_depth_is_capped_by_the_actor_per_query_limit(self):
        estimate = estimate_scan(["zepto"], ["tea"], DELHI[:1], 100, 100)
        self.assertEqual(estimate["platforms"][0]["max_items_per_query"], 60)

    def test_rejects_unknown_platform(self):
        with self.assertRaises(ValueError):
            estimate_scan(["unknown"], ["tea"], [], 20, 5)


if __name__ == "__main__":
    unittest.main()

