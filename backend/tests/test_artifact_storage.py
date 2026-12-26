"""Filesystem-only regression tests; temporary directories, no real artifacts."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID

from backend.app.core.exceptions import KaryaError
from backend.app.services.artifact_storage import (
    ArtifactStorage, DOCX_MIME_TYPE, validate_document_filename,
)


class ArtifactStorageTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "artifacts"
        self.storage = ArtifactStorage(self.root)
        self.data = b"Synthetic document bytes for storage testing only."

    def write(self):
        return self.storage.write_document(self.data, filename="Python notes.docx")

    def test_round_trip(self):
        stored = self.write()
        self.assertEqual(stored.mime_type, DOCX_MIME_TYPE)
        self.assertEqual(stored.file_size, len(self.data))
        self.assertEqual(len(stored.checksum_sha256), 64)
        self.assertEqual(self.storage.read_document(stored), self.data)

    def test_disk_name_is_backend_generated(self):
        stored = self.write()
        self.assertEqual(stored.storage_path, UUID(stored.id).hex + ".docx")
        self.assertNotEqual(stored.filename, stored.storage_path)

    def test_invalid_display_filenames(self):
        for name in ("../notes.docx", "a/b.docx", "C:\\notes.docx", "x.exe",
                     "CON.docx", "NUL.docx", "COM1.notes.docx", "x\n.docx",
                     "a:stream.docx", "notes .docx", "x" * 140 + ".docx"):
            with self.subTest(name=name), self.assertRaises(KaryaError):
                validate_document_filename(name)

    def test_empty_and_non_bytes_rejected(self):
        for content in (b"", "not bytes", bytearray(b"data")):
            with self.subTest(content=type(content)), self.assertRaises(KaryaError):
                self.storage.write_document(content)
        self.assertFalse(self.root.exists())

    def test_bounded_file_size(self):
        with patch("backend.app.services.artifact_storage.MAX_ARTIFACT_BYTES", 4):
            with self.assertRaises(KaryaError):
                self.storage.write_document(b"12345")
        self.assertFalse(self.root.exists())

    def test_two_writes_do_not_overwrite(self):
        first = self.write()
        second = self.write()
        self.assertNotEqual(first.id, second.id)
        self.assertEqual(len(list(self.root.iterdir())), 2)

    def test_collision_never_overwrites(self):
        first = self.write()
        with patch("backend.app.services.artifact_storage.uuid4", return_value=UUID(first.id)):
            with self.assertRaises(KaryaError):
                self.storage.write_document(b"replacement")
        self.assertEqual(self.storage.read_document(first), self.data)

    def test_modified_file_rejected(self):
        stored = self.write()
        (self.root / stored.storage_path).write_bytes(b"x" * len(self.data))
        with self.assertRaises(KaryaError) as error:
            self.storage.read_document(stored)
        self.assertEqual(error.exception.code, "ARTIFACT_VERIFICATION_FAILED")

    def test_missing_file_rejected(self):
        stored = self.write()
        (self.root / stored.storage_path).unlink()
        with self.assertRaises(KaryaError):
            self.storage.read_document(stored)

    def test_forged_path_rejected(self):
        stored = self.write()
        outside = self.root.parent / "outside.docx"
        outside.write_bytes(self.data)
        for path in ("../outside.docx", str(outside), "different.docx", "..\\outside.docx"):
            with self.subTest(path=path), self.assertRaises(KaryaError):
                self.storage.read_document(replace(stored, storage_path=path))
        self.assertEqual(outside.read_bytes(), self.data)

    def test_forged_metadata_rejected(self):
        stored = self.write()
        for item in (replace(stored, file_size=1), replace(stored, checksum_sha256="0" * 64),
                     replace(stored, mime_type="text/html"), replace(stored, filename="bad.exe")):
            with self.subTest(item=item), self.assertRaises(KaryaError):
                self.storage.read_document(item)

    def test_rollback_cleanup_is_limited_to_registered_name(self):
        stored = self.write()
        self.assertFalse(self.storage.discard_document(replace(stored, storage_path="../test.docx")))
        self.assertTrue((self.root / stored.storage_path).exists())
        self.assertTrue(self.storage.discard_document(stored))
        self.assertFalse((self.root / stored.storage_path).exists())

    def test_write_failure_cleans_partial_file(self):
        with patch("backend.app.services.artifact_storage.os.fsync", side_effect=OSError("test failure")):
            with self.assertRaises(KaryaError) as error:
                self.write()
        self.assertEqual(error.exception.code, "ARTIFACT_STORAGE_FAILED")
        self.assertEqual(list(self.root.iterdir()), [])
