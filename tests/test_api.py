import unittest

from fastapi.testclient import TestClient

from backend.api.main import app


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health_and_metadata(self):
        self.assertEqual(self.client.get("/api/health").json()["product"], "Scoutwise")
        meta = self.client.get("/api/meta").json()
        self.assertEqual({p["id"] for p in meta["platforms"]}, {"blinkit", "zepto", "instamart", "amazon", "flipkart"})
        self.assertEqual(len(meta["locations"]), 8)
        self.assertIn("do not verify", meta["location_note"].lower())

    def test_suggestion_and_estimate(self):
        result = self.client.post("/api/suggestions", json={"product": "sunscreen"})
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()["search_phrases"])
        estimate = self.client.post("/api/estimate", json={"platforms": ["blinkit"], "queries": ["sunscreen"], "locations": [{"name": "Indiranagar", "city": "Bengaluru"}], "max_items_per_query": 20, "spend_cap_usd": 2})
        self.assertEqual(estimate.status_code, 200)
        self.assertTrue(estimate.json()["within_cap"])

    def test_auth_disabled_until_supabase_configured(self):
        result = self.client.post("/api/auth/signup", json={"email": "founder@example.test", "password": "a-safe-password"})
        if not __import__("os").getenv("SUPABASE_URL"):
            self.assertEqual(result.status_code, 503)

    def test_supabase_prefixed_variable_names(self):
        from unittest import mock
        from backend.api import main
        prefixed = {"SCOUTWISE_SUPABASE_URL": "https://abc.supabase.co/", "SCOUTWISE_SUPABASE_ANON_KEY": "anon-key"}
        with mock.patch.dict("os.environ", prefixed, clear=False):
            for name in ("SUPABASE_URL", "SUPABASE_ANON_KEY"):
                __import__("os").environ.pop(name, None)
            self.assertTrue(main._supabase_configured())
            self.assertEqual(main._supabase_url("/auth/v1/signup"), "https://abc.supabase.co/auth/v1/signup")
            self.assertEqual(main._supabase_headers()["apikey"], "anon-key")
        with mock.patch.dict("os.environ", {**prefixed, "SUPABASE_URL": "https://plain.supabase.co", "SUPABASE_ANON_KEY": "plain"}, clear=False):
            self.assertEqual(main._supabase_url(""), "https://plain.supabase.co")


    def test_scan_insights_route(self):
        from unittest import mock
        from backend.api import main
        scan_id = "00000000-0000-0000-0000-000000000001"
        self.assertEqual(self.client.post(f"/api/scans/{scan_id}/insights").status_code, 401)
        items = [{"platform": "blinkit", "observed_at": None, "source_url": None, "normalized": {"product_name_raw": "A 100g", "brand_raw": "A", "price_raw": 100}, "run_scope": {"location": {"name": "Indiranagar"}}}]

        async def fake_user(request):
            return {"id": "u1"}, "token"

        async def fake_items(scan_id, user_id, access):
            return {"id": scan_id, "status": "succeeded", "scope": {"queries": ["a"]}}, items, False

        async def fake_analyse(report, scope):
            return {"headline": "h", "findings": [], "opportunities": [], "watch_outs": [], "provider": "gemini", "model": "m"}

        with mock.patch.object(main, "_require_user", fake_user), mock.patch.object(main, "_scan_items", fake_items), \
                mock.patch.object(main, "analyse_with_providers", fake_analyse):
            with mock.patch.object(main, "configured_provider_names", lambda: []):
                self.assertEqual(self.client.post(f"/api/scans/{scan_id}/insights").status_code, 503)
            with mock.patch.object(main, "configured_provider_names", lambda: ["gemini"]):
                result = self.client.post(f"/api/scans/{scan_id}/insights")
                self.assertEqual(result.status_code, 200, result.text)
                self.assertEqual(result.json()["headline"], "h")


if __name__ == "__main__":
    unittest.main()

