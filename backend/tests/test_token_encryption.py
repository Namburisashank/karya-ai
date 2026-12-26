from unittest import TestCase

from cryptography.fernet import Fernet

from backend.app.core.exceptions import KaryaError
from backend.app.services.token_encryption import TokenEncryption


class TokenEncryptionTests(TestCase):

    def setUp(self):
        self.key = Fernet.generate_key().decode("ascii")
        self.service = TokenEncryption(self.key)

    def test_round_trip(self):
        token = "synthetic-google-access-token"
        encrypted = self.service.encrypt(token)

        self.assertNotEqual(token, encrypted)
        self.assertEqual(self.service.decrypt(encrypted), token)

    def test_randomized_encryption(self):
        first = self.service.encrypt("same-token")
        second = self.service.encrypt("same-token")

        self.assertNotEqual(first, second)

    def test_wrong_key_rejected(self):
        encrypted = self.service.encrypt("test-token")

        other = TokenEncryption(
            Fernet.generate_key().decode("ascii")
        )

        with self.assertRaises(KaryaError):
            other.decrypt(encrypted)

    def test_invalid_key_rejected(self):
        with self.assertRaises(KaryaError):
            TokenEncryption("invalid-key")

    def test_tampered_ciphertext_rejected(self):
        encrypted = self.service.encrypt("test-token")

        with self.assertRaises(KaryaError):
            self.service.decrypt("!" + encrypted[1:])

    def test_empty_token_rejected(self):
        with self.assertRaises(KaryaError):
            self.service.encrypt("")

    def test_invalid_ciphertext_rejected(self):
        with self.assertRaises(KaryaError):
            self.service.decrypt("invalid-ciphertext")
