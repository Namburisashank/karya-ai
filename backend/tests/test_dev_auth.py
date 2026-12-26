from unittest import TestCase
from uuid import uuid4

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from backend.app.api.dev_auth import authenticate_dev_token


class DevAuthTests(TestCase):
    def setUp(self):
        self.user_id = str(uuid4())
        self.token = "a" * 64

    def authenticate(self, token=None, *, environment="development", configured=True, owner=True):
        credentials = None if token is None else HTTPAuthorizationCredentials(
            scheme="Bearer", credentials=token,
        )
        return authenticate_dev_token(
            credentials, environment=environment,
            configured_token=self.token if configured else None,
            configured_user_id=self.user_id if owner else None,
        )

    def test_valid_token_uses_configured_user(self):
        self.assertEqual(self.authenticate(self.token), self.user_id)

    def test_missing_token(self):
        with self.assertRaises(HTTPException) as error:
            self.authenticate()
        self.assertEqual(error.exception.status_code, 401)

    def test_wrong_token(self):
        with self.assertRaises(HTTPException) as error:
            self.authenticate("b" * 64)
        self.assertEqual(error.exception.status_code, 401)
        self.assertNotIn(self.token, str(error.exception.detail))

    def test_non_ascii_token(self):
        with self.assertRaises(HTTPException) as error:
            self.authenticate("é" * 64)
        self.assertEqual(error.exception.status_code, 401)

    def test_config_required(self):
        with self.assertRaises(HTTPException) as error:
            self.authenticate(self.token, configured=False)
        self.assertEqual(error.exception.status_code, 503)

    def test_owner_required(self):
        with self.assertRaises(HTTPException) as error:
            self.authenticate(self.token, owner=False)
        self.assertEqual(error.exception.status_code, 503)

    def test_production_disabled(self):
        with self.assertRaises(HTTPException) as error:
            self.authenticate(self.token, environment="production")
        self.assertEqual(error.exception.status_code, 404)

    def test_testing_environment_disabled(self):
        with self.assertRaises(HTTPException) as error:
            self.authenticate(self.token, environment="testing")
        self.assertEqual(error.exception.status_code, 404)
