import base64
import logging
import hashlib
import secrets

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from threading import RLock
from time import monotonic
from urllib.parse import urlencode

import httpx

from google.auth.transport.requests import Request
from google.oauth2 import id_token

from ..core.config import get_settings
from ..core.exceptions import KaryaError


GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"

GOOGLE_SCOPES = (
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/calendar.freebusy",
    "https://www.googleapis.com/auth/calendar.events.owned",
)

REDIRECT_URI = (
    "http://localhost:8000/api/v1/connections/google/callback"
)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).decode("ascii").rstrip("=")


def secret_value(value) -> str:
    if hasattr(value, "get_secret_value"):
        value = value.get_secret_value()

    return value if isinstance(value, str) else ""


@dataclass(frozen=True, slots=True)
class OAuthState:
    user_id: str
    browser_hash: str = field(repr=False)
    verifier: str = field(repr=False)
    nonce: str = field(repr=False)
    expires_at: float


@dataclass(frozen=True, slots=True)
class OAuthStart:
    authorization_url: str = field(repr=False)
    browser_binding: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class GoogleOAuthGrant:
    user_id: str
    subject: str
    email: str
    scopes: tuple[str, ...]
    expires_at: datetime
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)


class OAuthStateStore:

    def __init__(self, ttl_seconds=600, capacity=128):
        self.ttl_seconds = ttl_seconds
        self.capacity = capacity
        self._states = {}
        self._lock = RLock()

    def _purge(self):
        now = monotonic()

        for key in list(self._states):
            if self._states[key].expires_at <= now:
                del self._states[key]

    def create(self, user_id: str):

        if not isinstance(user_id, str) or not user_id.strip():
            raise KaryaError(
                "Invalid OAuth user.",
                "OAUTH_INVALID_USER",
                400,
            )

        state = secrets.token_urlsafe(32)
        browser_binding = secrets.token_urlsafe(32)

        record = OAuthState(
            user_id=user_id,
            browser_hash=digest(browser_binding),
            verifier=secrets.token_urlsafe(64),
            nonce=secrets.token_urlsafe(32),
            expires_at=monotonic() + self.ttl_seconds,
        )

        with self._lock:
            self._purge()

            if len(self._states) >= self.capacity:
                raise KaryaError(
                    "Too many pending authorization requests.",
                    "OAUTH_STATE_LIMIT",
                    429,
                )

            self._states[digest(state)] = record

        return state, browser_binding, record

    def consume(self, state: str, browser_binding: str):

        def invalid():
            return KaryaError(
                "Invalid or expired Google authorization.",
                "OAUTH_INVALID_STATE",
                400,
            )

        if (
            not isinstance(state, str)
            or not isinstance(browser_binding, str)
            or not 20 <= len(state) <= 128
            or not 20 <= len(browser_binding) <= 128
        ):
            raise invalid()

        with self._lock:
            self._purge()

            key = digest(state)
            record = self._states.get(key)

            if record is None:
                raise invalid()

            if not secrets.compare_digest(
                record.browser_hash,
                digest(browser_binding),
            ):
                raise invalid()

            del self._states[key]

            return record


class GoogleOAuthService:

    def __init__(self, settings=None, state_store=None):
        self.settings = (
            settings if settings is not None else get_settings()
        )

        self.state_store = (
            state_store
            if state_store is not None
            else OAuthStateStore()
        )

    def _configuration(self):

        client_id = secret_value(
            self.settings.GOOGLE_CLIENT_ID
        )

        client_secret = secret_value(
            self.settings.GOOGLE_CLIENT_SECRET
        )

        redirect_uri = str(
            self.settings.GOOGLE_REDIRECT_URI
        )

        if (
            not client_id
            or not client_secret
            or redirect_uri != REDIRECT_URI
        ):
            raise KaryaError(
                "Google OAuth is not configured correctly.",
                "GOOGLE_OAUTH_NOT_CONFIGURED",
                503,
            )

        return client_id, client_secret, redirect_uri

    def begin(self, user_id: str) -> OAuthStart:

        client_id, _, redirect_uri = self._configuration()

        state, browser_binding, record = (
            self.state_store.create(user_id)
        )

        parameters = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(GOOGLE_SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
            "nonce": record.nonce,
            "code_challenge": pkce_challenge(record.verifier),
            "code_challenge_method": "S256",
        }

        return OAuthStart(
            authorization_url=(
                GOOGLE_AUTH_URL + "?" + urlencode(parameters)
            ),
            browser_binding=browser_binding,
        )

    def _exchange(self, code, verifier):

        client_id, client_secret, redirect_uri = (
            self._configuration()
        )

        with httpx.Client(
            timeout=15.0,
            follow_redirects=False,
        ) as client:

            response = client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                    "code_verifier": verifier,
                },
            )

            response.raise_for_status()

            return response.json()

    def _verify_identity(self, token):

        client_id, _, _ = self._configuration()

        return id_token.verify_oauth2_token(
            token,
            Request(),
            audience=client_id,
        )

    def complete(
        self,
        *,
        state: str,
        browser_binding: str,
        code: str,
    ) -> GoogleOAuthGrant:

        self._configuration()

        record = self.state_store.consume(
            state,
            browser_binding,
        )

        try:

            if not isinstance(code, str) or not 1 <= len(code) <= 4096:
                raise ValueError()

            stage = "token_exchange"
            payload = self._exchange(
                code,
                record.verifier,
            )

            stage = "token_fields"
            access_token = payload["access_token"]
            refresh_token = payload["refresh_token"]
            identity_token = payload["id_token"]
            expires_in = payload["expires_in"]

            for token in (
                access_token,
                refresh_token,
                identity_token,
            ):
                if (
                    not isinstance(token, str)
                    or not token.strip()
                    or len(token) > 32768
                ):
                    raise ValueError()

            stage = "token_type"
            if payload.get("token_type", "").lower() != "bearer":
                raise ValueError()

            stage = "token_expiry"
            if (
                type(expires_in) is not int
                or not 1 <= expires_in <= 86400
            ):
                raise ValueError()

            stage = "scope_validation"
            scopes = set(payload["scope"].split())

            if "email" in scopes:
                scopes.remove("email")
                scopes.add(
                    "https://www.googleapis.com/auth/userinfo.email"
                )

            if scopes != set(GOOGLE_SCOPES):
                raise ValueError()

            stage = "identity_verification"
            identity = self._verify_identity(identity_token)

            stage = "nonce_validation"
            nonce = identity.get("nonce")

            if not isinstance(nonce, str):
                raise ValueError()

            if not secrets.compare_digest(
                nonce.encode("utf-8"),
                record.nonce.encode("utf-8"),
            ):
                raise ValueError()

            client_id, _, _ = self._configuration()

            stage = "authorized_party"
            if identity.get("azp", client_id) != client_id:
                raise ValueError()

            stage = "email_verification"
            if identity.get("email_verified") is not True:
                raise ValueError()

            stage = "account_identity"
            subject = identity["sub"]
            email = identity["email"]

            if (
                not isinstance(subject, str)
                or not 1 <= len(subject) <= 255
                or not isinstance(email, str)
                or not 3 <= len(email) <= 320
                or "@" not in email
                or any(c in email for c in "\r\n")
            ):
                raise ValueError()

            return GoogleOAuthGrant(
                user_id=record.user_id,
                subject=subject,
                email=email,
                scopes=tuple(sorted(scopes)),
                access_token=access_token,
                refresh_token=refresh_token,
                expires_at=(
                    datetime.now(timezone.utc)
                    + timedelta(seconds=expires_in)
                ),
            )

        except Exception as exc:
            logging.getLogger(__name__).warning(
                "OAuth diagnostic: stage=%s error_type=%s",
                locals().get("stage", "input_validation"),
                type(exc).__name__,
            )
            raise KaryaError(
                "Google authorization could not be verified.",
                "GOOGLE_OAUTH_VERIFICATION_FAILED",
                400,
            ) from None


google_oauth_service = GoogleOAuthService()
