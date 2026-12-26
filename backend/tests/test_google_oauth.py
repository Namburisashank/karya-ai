import unittest

from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from backend.app.core.exceptions import KaryaError

from backend.app.services.google_oauth import (
    GOOGLE_SCOPES,
    REDIRECT_URI,
    GoogleOAuthService,
    OAuthStateStore,
    pkce_challenge,
)


class GoogleOAuthTests(unittest.TestCase):

    def setUp(self):

        self.settings = SimpleNamespace(
            GOOGLE_CLIENT_ID="test-client-id",
            GOOGLE_CLIENT_SECRET="test-client-secret",
            GOOGLE_REDIRECT_URI=REDIRECT_URI,
        )

        self.store = OAuthStateStore()

        self.service = GoogleOAuthService(
            settings=self.settings,
            state_store=self.store,
        )

    def begin(self):
        start = self.service.begin("user-1")
        query = parse_qs(
            urlparse(start.authorization_url).query
        )
        return start, query

    def payload(self):
        return {
            "access_token": "test-access-token",
            "refresh_token": "test-refresh-token",
            "id_token": "test-id-token",
            "expires_in": 3600,
            "token_type": "Bearer",
            "scope": " ".join(GOOGLE_SCOPES),
        }

    def identity(self, query):
        return {
            "sub": "google-user-123",
            "email": "user@example.com",
            "email_verified": True,
            "nonce": query["nonce"][0],
        }

    def finish(self, start, query):

        return self.service.complete(
            state=query["state"][0],
            browser_binding=start.browser_binding,
            code="test-code",
        )

    def test_authorization_url(self):

        start, query = self.begin()

        self.assertEqual(
            urlparse(start.authorization_url).hostname,
            "accounts.google.com",
        )

        self.assertEqual(query["response_type"], ["code"])
        self.assertEqual(query["access_type"], ["offline"])
        self.assertEqual(query["code_challenge_method"], ["S256"])

        self.assertEqual(
            set(query["scope"][0].split()),
            set(GOOGLE_SCOPES),
        )

        self.assertNotIn(
            "test-client-secret",
            start.authorization_url,
        )

        self.assertNotIn(
            start.browser_binding,
            start.authorization_url,
        )

    def test_state_and_nonce_randomized(self):

        _, first = self.begin()
        _, second = self.begin()

        self.assertNotEqual(first["state"], second["state"])
        self.assertNotEqual(first["nonce"], second["nonce"])

    def test_pkce_challenge(self):

        start, query = self.begin()

        record = self.store.consume(
            query["state"][0],
            start.browser_binding,
        )

        self.assertEqual(
            query["code_challenge"][0],
            pkce_challenge(record.verifier),
        )

        self.assertEqual(record.user_id, "user-1")

    def test_state_cannot_be_reused(self):

        start, query = self.begin()

        self.store.consume(
            query["state"][0],
            start.browser_binding,
        )

        with self.assertRaises(KaryaError):
            self.store.consume(
                query["state"][0],
                start.browser_binding,
            )

    def test_wrong_browser_rejected(self):

        start, query = self.begin()

        with self.assertRaises(KaryaError):
            self.store.consume(
                query["state"][0],
                "wrong-browser-binding-value",
            )

        record = self.store.consume(
            query["state"][0],
            start.browser_binding,
        )

        self.assertEqual(record.user_id, "user-1")

    def test_expired_state_rejected(self):

        store = OAuthStateStore(ttl_seconds=0)

        state, binding, _ = store.create("user-1")

        with self.assertRaises(KaryaError):
            store.consume(state, binding)

    def test_state_capacity(self):

        store = OAuthStateStore(capacity=1)

        store.create("user-1")

        with self.assertRaises(KaryaError):
            store.create("user-2")

    def test_invalid_redirect_rejected(self):

        self.settings.GOOGLE_REDIRECT_URI = (
            "https://untrusted.example/callback"
        )

        with self.assertRaises(KaryaError):
            self.service.begin("user-1")

    def test_successful_token_exchange(self):

        start, query = self.begin()

        with (
            patch.object(
                self.service,
                "_exchange",
                return_value=self.payload(),
            ) as exchange,
            patch.object(
                self.service,
                "_verify_identity",
                return_value=self.identity(query),
            ),
        ):
            grant = self.finish(start, query)

        self.assertEqual(grant.user_id, "user-1")
        self.assertEqual(grant.subject, "google-user-123")
        self.assertEqual(grant.email, "user@example.com")

        self.assertNotIn(
            grant.access_token,
            repr(grant),
        )

        self.assertNotIn(
            grant.refresh_token,
            repr(grant),
        )

        exchange.assert_called_once()

    def test_wrong_nonce_rejected(self):

        start, query = self.begin()

        identity = self.identity(query)
        identity["nonce"] = "invalid-nonce"

        with (
            patch.object(
                self.service,
                "_exchange",
                return_value=self.payload(),
            ),
            patch.object(
                self.service,
                "_verify_identity",
                return_value=identity,
            ),
            self.assertRaises(KaryaError),
        ):
            self.finish(start, query)

    def test_unverified_email_rejected(self):

        start, query = self.begin()

        identity = self.identity(query)
        identity["email_verified"] = False

        with (
            patch.object(
                self.service,
                "_exchange",
                return_value=self.payload(),
            ),
            patch.object(
                self.service,
                "_verify_identity",
                return_value=identity,
            ),
            self.assertRaises(KaryaError),
        ):
            self.finish(start, query)

    def test_missing_permissions_rejected(self):

        start, query = self.begin()

        payload = self.payload()
        payload["scope"] = "openid"

        with (
            patch.object(
                self.service,
                "_exchange",
                return_value=payload,
            ),
            self.assertRaises(KaryaError),
        ):
            self.finish(start, query)

    def test_excess_permissions_rejected(self):

        start, query = self.begin()

        payload = self.payload()

        payload["scope"] += (
            " https://www.googleapis.com/auth/drive"
        )

        with (
            patch.object(
                self.service,
                "_exchange",
                return_value=payload,
            ),
            self.assertRaises(KaryaError),
        ):
            self.finish(start, query)

    def test_provider_error_does_not_expose_secrets(self):

        start, query = self.begin()

        with patch.object(
            self.service,
            "_exchange",
            side_effect=RuntimeError("private-token-value"),
        ) as exchange:

            with self.assertRaises(KaryaError) as raised:
                self.finish(start, query)

        self.assertNotIn(
            "private-token-value",
            raised.exception.message,
        )

        exchange.assert_called_once()

    def test_failed_exchange_cannot_be_replayed(self):

        start, query = self.begin()

        with patch.object(
            self.service,
            "_exchange",
            side_effect=RuntimeError("Provider failure"),
        ) as exchange:

            with self.assertRaises(KaryaError):
                self.finish(start, query)

            with self.assertRaises(KaryaError):
                self.finish(start, query)

        exchange.assert_called_once()
