from unittest.mock import patch

import jwt
from django.test import SimpleTestCase
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APIClient


SUBJECT = "11111111-1111-1111-1111-111111111111"
OTHER_SUBJECT = "22222222-2222-2222-2222-222222222222"


def claims(app_metadata=None):
    return {
        "sub": SUBJECT,
        "role": "authenticated",
        "aud": "authenticated",
        "iss": "https://psgxcwajooouhzstmtao.supabase.co/auth/v1",
        "exp": 4102444800,
        "email": "user@example.com",
        "app_metadata": app_metadata or {},
    }


class SupabaseAPIAuthenticationTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    @patch("core.supabase_auth.SupabaseTokenVerifier.verify")
    def test_valid_token_populates_supabase_context(self, verify):
        verify.return_value = claims()
        self.client.credentials(HTTP_AUTHORIZATION="Bearer valid-token")

        response = self.client.get("/api/v1/me/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["supabase_user_id"], SUBJECT)

    @patch(
        "core.supabase_auth.SupabaseTokenVerifier.verify",
        side_effect=AuthenticationFailed("Invalid bearer token."),
    )
    def test_invalid_token_returns_401(self, verify):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer invalid-token")

        response = self.client.get("/api/v1/me/")

        self.assertEqual(response.status_code, 401)

    @patch(
        "core.supabase_auth.SupabaseTokenVerifier.verify",
        side_effect=AuthenticationFailed("Bearer token has expired."),
    )
    def test_expired_token_returns_401(self, verify):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer expired-token")

        response = self.client.get("/api/v1/me/")

        self.assertEqual(response.status_code, 401)
        self.assertIn("expired", response.json()["detail"].lower())

    @patch("core.supabase_auth.SupabaseTokenVerifier.verify")
    def test_user_cannot_access_another_subject(self, verify):
        verify.return_value = claims()
        self.client.credentials(HTTP_AUTHORIZATION="Bearer valid-token")

        response = self.client.get(f"/api/v1/users/{OTHER_SUBJECT}/")

        self.assertEqual(response.status_code, 403)

    @patch("core.supabase_auth.SupabaseTokenVerifier.verify")
    def test_admin_claim_authorization(self, verify):
        verify.return_value = claims({"role": "admin"})
        self.client.credentials(HTTP_AUTHORIZATION="Bearer valid-admin-token")

        response = self.client.get("/api/v1/admin-check/")

        self.assertEqual(response.status_code, 200)

    @patch("core.supabase_auth.SupabaseTokenVerifier.verify")
    def test_missing_admin_claim_returns_403(self, verify):
        verify.return_value = claims()
        self.client.credentials(HTTP_AUTHORIZATION="Bearer valid-user-token")

        response = self.client.get("/api/v1/admin-check/")

        self.assertEqual(response.status_code, 403)


class SupabaseTokenVerifierTests(SimpleTestCase):
    @patch("core.supabase_auth.get_jwk_client")
    @patch("core.supabase_auth.jwt.decode")
    @patch("core.supabase_auth.jwt.get_unverified_header")
    def test_expired_signature_is_rejected(self, header, decode, jwk_client):
        header.return_value = {"alg": "ES256", "kid": "test-key"}
        signing_key = type("SigningKey", (), {"algorithm_name": "ES256", "key": "public-key"})()
        jwk_client.return_value.get_signing_key_from_jwt.return_value = signing_key
        decode.side_effect = jwt.ExpiredSignatureError

        from core.supabase_auth import SupabaseTokenVerifier

        with self.assertRaises(AuthenticationFailed) as error:
            SupabaseTokenVerifier().verify("token")

        self.assertIn("expired", str(error.exception))
