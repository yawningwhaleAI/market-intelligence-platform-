import asyncio
import unittest

from backend.api.ai_providers import DEFAULT_GEMINI_FALLBACK_MODEL, DEFAULT_GEMINI_MODEL, analyse_with_providers, configured_provider_names, suggest_with_providers


class AIProviderTests(unittest.TestCase):
    def setUp(self):
        from backend.api import ai_providers
        ai_providers._SUGGEST_CACHE.clear()  # each test sees a cold cache
    def test_returns_rules_when_no_provider_is_configured(self):
        result = asyncio.run(
            suggest_with_providers(
                {"product": "cold brew coffee", "industry": "food"},
                environ={},
            )
        )

        self.assertEqual(result["source"], "rule_based_fallback")
        self.assertIn("Flavours and variants", result["suggested_segments"])

    def test_fails_over_from_openrouter_to_gemini(self):
        calls = []

        async def fake_post(url, headers, payload):
            calls.append(url)
            if "openrouter.ai" in url:
                raise RuntimeError("provider unavailable")
            return {
                "candidates": [{"content": {"parts": [{"text": '{"category_family":"Food & drink","suggested_segments":["Low sugar","Variety packs"],"comparison_attributes":["Ingredients","Price per serving"],"search_phrases":["sparkling tea","low sugar tea"],"research_angles":[]}' }]}}]
            }

        result = asyncio.run(
            suggest_with_providers(
                {"product": "sparkling tea", "industry": "beverage"},
                environ={
                    "AI_PROVIDER_ORDER": "openrouter,gemini",
                    "OPENROUTER_API_KEY": "test-openrouter-key",
                    "OPENROUTER_MODEL": "test/free-model",
                    "GEMINI_API_KEY": "test-gemini-key",
                    "GEMINI_MODEL": "test-gemini-model",
                },
                post_json=fake_post,
            )
        )

        self.assertEqual(len(calls), 2)
        self.assertEqual(result["provider"], "gemini")
        self.assertEqual(result["source"], "ai")
        self.assertEqual(result["suggested_segments"], ["Low sugar", "Variety packs"])


    def test_gemini_key_alone_uses_default_model(self):
        self.assertEqual(configured_provider_names({"GEMINI_API_KEY": "k"}), ["gemini"])
        calls = []

        async def fake_post(url, headers, payload):
            calls.append(url)
            return {"candidates": [{"content": {"parts": [{"text": '{"category_family":"Snacks","search_phrases":["makhana"]}'}]}}]}

        result = asyncio.run(suggest_with_providers({"product": "makhana"}, environ={"GEMINI_API_KEY": "k"}, post_json=fake_post))
        self.assertEqual(result["provider"], "gemini")
        # Suggestions ask the fast Flash-Lite model first; the full model is the backup.
        self.assertIn(f"/models/{DEFAULT_GEMINI_FALLBACK_MODEL}:generateContent", calls[0])

    def test_analysis_sends_only_aggregates_and_parses_reply(self):
        sent = {}

        async def fake_post(url, headers, payload):
            sent["payload"] = payload
            text = '{"headline":"Brand A is cheapest on Blinkit.","findings":["Median price Rs 120"],"opportunities":["Test a Rs 110 pack"],"watch_outs":["One locality only"]}'
            return {"candidates": [{"content": {"parts": [{"text": text}]}}]}

        report = {
            "summary": {"rows": 2, "priced_rows": 2, "median_price": 120},
            "brands": [{"brand": "A", "listings": 2, "median_price": 120, "secret_field": "x"}],
            "markets": [{"platform": "blinkit", "locality": "Indiranagar", "listings": 2}],
            "price_gaps": [{"product": "A 100g", "offers": [{"platform": "blinkit", "price": 110, "url": "https://example.com/p"}]}],
        }
        result = asyncio.run(analyse_with_providers(report, {"queries": ["makhana"]}, environ={"GEMINI_API_KEY": "k"}, post_json=fake_post))
        self.assertEqual(result["headline"], "Brand A is cheapest on Blinkit.")
        self.assertEqual(result["provider"], "gemini")
        body = sent["payload"]["contents"][0]["parts"][0]["text"]
        self.assertIn("makhana", body)
        self.assertNotIn("https://example.com", body)
        self.assertNotIn("secret_field", body)

    def test_analysis_returns_none_without_provider_or_on_failure(self):
        self.assertIsNone(asyncio.run(analyse_with_providers({"summary": {}}, environ={})))

        async def leaky(url, headers, payload):
            raise RuntimeError("bad key secret-k")

        with self.assertLogs("scoutwise.ai", "WARNING") as logs:
            self.assertIsNone(asyncio.run(analyse_with_providers({"summary": {}}, environ={"GEMINI_API_KEY": "secret-k"}, post_json=leaky)))
        self.assertIn("gemini", logs.output[0])
        self.assertNotIn("secret-k", logs.output[0])


    def test_overloaded_gemini_falls_back_to_the_other_model(self):
        calls = []

        async def fake_post(url, headers, payload):
            calls.append(url)
            if DEFAULT_GEMINI_FALLBACK_MODEL in url:
                raise RuntimeError("HTTP 503 UNAVAILABLE high demand")
            return {"candidates": [{"content": {"parts": [{"text": '{"category_family":"Snacks","search_phrases":["makhana"]}'}]}}]}

        result = asyncio.run(suggest_with_providers({"product": "makhana"}, environ={"GEMINI_API_KEY": "k"}, post_json=fake_post))
        self.assertEqual(result["source"], "ai")
        self.assertEqual(len(calls), 2)
        self.assertIn(DEFAULT_GEMINI_FALLBACK_MODEL, calls[0])
        self.assertIn(f"/models/{DEFAULT_GEMINI_MODEL}:", calls[1])
        self.assertEqual(configured_provider_names({"GEMINI_API_KEY": "k"}), ["gemini"])
        self.assertEqual(configured_provider_names({"GEMINI_API_KEY": "k", "GEMINI_FALLBACK_MODEL": "none"}), ["gemini"])

    def test_slow_main_model_leaves_time_for_the_fallback(self):
        import time
        from unittest import mock
        from backend.api import ai_providers
        calls = []

        async def fake_post(url, headers, payload):
            calls.append(url)
            if DEFAULT_GEMINI_MODEL in url:
                await asyncio.sleep(5)  # would blow the budget if it were allowed to finish
            return {"candidates": [{"content": {"parts": [{"text": '{"headline":"ok","findings":["a"]}'}]}}]}

        with mock.patch.multiple(ai_providers, AI_TOTAL_BUDGET_S=0.6, AI_FIRST_TRY_CAP_S=0.2, AI_MIN_ATTEMPT_S=0.05):
            started = time.monotonic()
            result = asyncio.run(analyse_with_providers({"summary": {}}, environ={"GEMINI_API_KEY": "k"}, post_json=fake_post))
            elapsed = time.monotonic() - started
        self.assertIsNotNone(result)
        self.assertEqual(result["model"], DEFAULT_GEMINI_FALLBACK_MODEL)
        self.assertEqual(len(calls), 2)
        self.assertLess(elapsed, 1.0)

    def test_all_attempts_stop_within_the_budget(self):
        import time
        from unittest import mock
        from backend.api import ai_providers

        async def stuck(url, headers, payload):
            await asyncio.sleep(5)

        with mock.patch.multiple(ai_providers, SUGGEST_BUDGET_S=0.5, AI_MIN_ATTEMPT_S=0.05):
            started = time.monotonic()
            result = asyncio.run(suggest_with_providers({"product": "makhana"}, environ={"GEMINI_API_KEY": "k"}, post_json=stuck))
            elapsed = time.monotonic() - started
        self.assertEqual(result["source"], "rule_based_fallback")
        self.assertLess(elapsed, 0.9)

    def test_repeat_suggestion_is_served_from_cache(self):
        calls = []

        async def fake_post(url, headers, payload):
            calls.append(url)
            return {"candidates": [{"content": {"parts": [{"text": '{"category_family":"Snacks","search_phrases":["makhana"]}'}]}}]}

        env = {"GEMINI_API_KEY": "k"}
        first = asyncio.run(suggest_with_providers({"product": "Makhana"}, environ=env, post_json=fake_post))
        second = asyncio.run(suggest_with_providers({"product": "  makhana "}, environ=env, post_json=fake_post))
        self.assertEqual(len(calls), 1)
        self.assertEqual(first, second)

    def test_rule_based_answers_are_not_cached(self):
        calls = []

        async def failing(url, headers, payload):
            calls.append(url)
            raise RuntimeError("HTTP 503")

        env = {"GEMINI_API_KEY": "k", "GEMINI_FALLBACK_MODEL": "none"}
        asyncio.run(suggest_with_providers({"product": "ghee"}, environ=env, post_json=failing))
        asyncio.run(suggest_with_providers({"product": "ghee"}, environ=env, post_json=failing))
        self.assertEqual(len(calls), 2)  # AI is retried next time rather than remembering the fallback

    def test_minimal_thinking_only_for_flash_lite(self):
        from backend.api.ai_providers import _build_request
        _, _, lite = _build_request("gemini", "k", DEFAULT_GEMINI_FALLBACK_MODEL, "s", "u", 10)
        _, _, full = _build_request("gemini", "k", DEFAULT_GEMINI_MODEL, "s", "u", 10)
        self.assertEqual(lite["generationConfig"]["thinkingConfig"], {"thinkingLevel": "minimal"})
        self.assertNotIn("thinkingConfig", full["generationConfig"])

    def test_analysis_still_tries_the_full_model_first(self):
        calls = []

        async def fake_post(url, headers, payload):
            calls.append(url)
            return {"candidates": [{"content": {"parts": [{"text": '{"headline":"ok","findings":["a"]}'}]}}]}

        asyncio.run(analyse_with_providers({"summary": {}}, environ={"GEMINI_API_KEY": "k"}, post_json=fake_post))
        self.assertIn(f"/models/{DEFAULT_GEMINI_MODEL}:", calls[0])


if __name__ == "__main__":
    unittest.main()

