import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend.api import main
from backend.api.main import app

ENV = {"SUPABASE_URL": "https://example.supabase.co", "SUPABASE_ANON_KEY": "anon", "SCOUTWISE_SITE_URL": "https://scoutwise.test"}
TOKENS = {"access_token": "a" * 40, "refresh_token": "r" * 40, "expires_in": 3600, "user": {"email": "new@example.test"}}
NEW = {"email": "New@Example.test ", "password": "a-safe-password"}


def fake_auth(responses):
    """Replay Supabase Auth answers by path prefix and record what was asked."""
    calls = []

    async def post(path, payload, token=None):
        calls.append(path.split("?")[0] + ("?" + path.split("?")[1].split("&")[0] if "grant_type" in path else ""))
        for prefix, answer in responses.items():
            if path.startswith(prefix):
                return answer
        raise AssertionError(f"unexpected call {path}")
    return post, calls


class AuthFlowTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        patcher = mock.patch.dict("os.environ", ENV, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_flow(self, route, responses, body=NEW):
        post, calls = fake_auth(responses)
        with mock.patch.object(main, "_auth_post", post):
            return self.client.post(route, json=body), calls

    def test_signup_without_email_confirmation_signs_in_at_once(self):
        result, _ = self.run_flow("/api/auth/signup", {"/auth/v1/signup": (200, TOKENS)})
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()["authenticated"])
        self.assertIn("scoutwise_access", result.cookies)
        self.assertEqual(result.json()["email"], "new@example.test")

    def test_signup_with_confirmation_on_asks_to_check_email(self):
        user = {"id": "u1", "email": "new@example.test", "identities": [{"id": "i1"}]}
        result, _ = self.run_flow("/api/auth/signup", {"/auth/v1/signup": (200, user)})
        self.assertEqual(result.json(), {"created": True, "authenticated": False, "confirmation_required": True, "email": "new@example.test"})

    def test_existing_account_signs_in_with_the_same_password(self):
        result, calls = self.run_flow("/api/auth/signup", {
            "/auth/v1/signup": (422, {"code": 422, "error_code": "user_already_exists", "msg": "User already registered"}),
            "/auth/v1/token": (200, TOKENS),
        })
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()["existing"])
        self.assertEqual(calls, ["/auth/v1/signup", "/auth/v1/token?grant_type=password"])

    def test_existing_account_hidden_by_confirmation_is_detected(self):
        hidden = {"id": "u1", "email": "new@example.test", "identities": []}
        result, _ = self.run_flow("/api/auth/signup", {
            "/auth/v1/signup": (200, hidden),
            "/auth/v1/token": (400, {"error": "invalid_grant", "error_description": "Invalid login credentials"}),
        })
        self.assertEqual(result.status_code, 409)
        self.assertEqual(result.json()["code"], "user_already_exists")

    def test_signup_errors_get_plain_messages(self):
        cases = {
            "over_email_send_rate_limit": (429, "Too many sign-up emails"),
            "email_address_not_authorized": (422, "couldn't send a confirmation email"),
            "weak_password": (422, "stronger password"),
        }
        for code, (status, text) in cases.items():
            with self.subTest(code=code):
                result, _ = self.run_flow("/api/auth/signup", {"/auth/v1/signup": (400, {"code": 400, "error_code": code, "msg": "x"})})
                self.assertEqual(result.status_code, status)
                self.assertEqual(result.json()["code"], code)
                self.assertIn(text, result.json()["detail"])

    def test_login_explains_wrong_password_and_unconfirmed_email(self):
        result, _ = self.run_flow("/api/auth/login", {"/auth/v1/token": (400, {"error_code": "invalid_credentials", "msg": "Invalid login credentials"})})
        self.assertEqual((result.status_code, result.json()["code"]), (401, "invalid_credentials"))
        result, _ = self.run_flow("/api/auth/login", {"/auth/v1/token": (400, {"error": "invalid_grant", "error_description": "Email not confirmed"})})
        self.assertEqual((result.status_code, result.json()["code"]), (403, "email_not_confirmed"))
        result, _ = self.run_flow("/api/auth/login", {"/auth/v1/token": (200, TOKENS)})
        self.assertTrue(result.json()["authenticated"])

    def test_short_password_gets_a_readable_message(self):
        result = self.client.post("/api/auth/signup", json={"email": "new@example.test", "password": "short"})
        self.assertEqual(result.status_code, 422)
        self.assertEqual(result.json()["detail"], "Use a password of at least 8 characters.")

    def test_used_confirmation_link_points_to_sign_in(self):
        result, _ = self.run_flow("/api/auth/session", {"/auth/v1/token": (400, {"error_code": "refresh_token_not_found"})},
                                  body={"access_token": "a" * 40, "refresh_token": "r" * 40})
        self.assertEqual(result.status_code, 401)
        self.assertIn("Sign in", result.json()["detail"])


if __name__ == "__main__":
    unittest.main()
