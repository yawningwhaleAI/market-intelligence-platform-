import unittest

from backend.api.pricing import estimate_scan, load_config
from backend.api.research import build_actor_jobs
from backend.processors.field_maps import map_item

DELHI = [
    {"name": "Vasant Kunj", "city": "New Delhi", "area": "Vasant Kunj", "lat": 28.52, "lng": 77.1591},
    {"name": "Dwarka", "city": "New Delhi", "area": "Dwarka", "lat": 28.5921, "lng": 77.046},
]
QUERIES = [f"query {i}" for i in range(7)]


class ActorJobTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config("actors.yaml")

    def jobs(self, platforms, queries=QUERIES, locations=DELHI, depth=20):
        return build_actor_jobs(platforms, queries, locations, depth, self.config)

    def test_zepto_whole_run_cap_covers_every_locality(self):
        (job,) = self.jobs(["zepto"])
        self.assertEqual(job["actor_input"]["maxItemsPerQuery"], 20)
        self.assertEqual(job["actor_input"]["maxItems"], 20 * 7 * 2)
        self.assertEqual(job["actor_input"]["locations"], ["Vasant Kunj, New Delhi", "Dwarka, New Delhi"])

    def test_blinkit_splits_queries_and_sets_whole_run_cap(self):
        jobs = self.jobs(["blinkit"])
        self.assertEqual(len(jobs), 4)  # 2 localities x (5 + 2 queries)
        self.assertEqual(sorted(len(job["queries"]) for job in jobs), [2, 2, 5, 5])
        for job in jobs:
            self.assertEqual(job["actor_input"]["maxResults"], 20 * len(job["queries"]))
            self.assertFalse(job["actor_input"]["inStockOnly"])
            self.assertIsNotNone(job["actor_input"]["latitude"])

    def test_national_and_instamart_inputs(self):
        jobs = {job["platform"]: job for job in self.jobs(["instamart", "amazon", "flipkart"], queries=QUERIES[:3], locations=DELHI[:1])}
        self.assertEqual(jobs["instamart"]["actor_input"]["city"], "Delhi")
        self.assertEqual(jobs["instamart"]["actor_input"]["maxResults"], 20)
        self.assertEqual(jobs["amazon"]["actor_input"]["maxResultsPerQuery"], 20)
        self.assertIsNone(jobs["amazon"]["location"])
        self.assertEqual(jobs["flipkart"]["actor_input"]["maxProducts"], 60)
        self.assertFalse(jobs["flipkart"]["actor_input"]["withDetails"])

    def test_estimate_run_count_matches_built_jobs(self):
        platforms = ["blinkit", "zepto", "instamart", "amazon", "flipkart"]
        estimate = estimate_scan(platforms, QUERIES, DELHI, 20, 100)
        jobs = self.jobs(platforms)
        for row in estimate["platforms"]:
            self.assertEqual(row["actor_runs"], sum(job["platform"] == row["platform"] for job in jobs), row["platform"])

    def test_unsupported_locality_is_rejected_at_launch(self):
        with self.assertRaisesRegex(ValueError, "coordinates"):
            self.jobs(["blinkit"], locations=[{"name": "Bandra West", "city": "Mumbai"}])


class FieldMapTests(unittest.TestCase):
    def test_zepto_uses_effective_price_and_row_location(self):
        row = map_item("zepto", {"name": "Milk", "sellingPrice": 27, "discountedPrice": 26, "location": "Dwarka, New Delhi"})
        self.assertEqual(row["price_raw"], 26)
        self.assertEqual(row["location_raw"], "Dwarka, New Delhi")
        self.assertEqual(map_item("zepto", {"sellingPrice": 27})["price_raw"], 27)

    def test_flipkart_brand_is_mapped(self):
        self.assertEqual(map_item("flipkart", {"brand": "Himalaya"})["brand_raw"], "Himalaya")


if __name__ == "__main__":
    unittest.main()
