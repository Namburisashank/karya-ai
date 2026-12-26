"""Bounded, private storage for generated DOCX bytes.

This layer never accepts filesystem paths from users or the AI. It is used
only by trusted local handlers. File publication is controlled by the DB and
workflow finalizer, not by the presence of a file in this directory.
"""
from dataclasses import dataclass
import hashlib
import hmac
import os
from pathlib import Path
import re
import stat
from uuid import UUID, uuid4

from ..agent.result_policy import MAX_ARTIFACT_BYTES
from ..core.exceptions import KaryaError


DOCX_MIME_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_FILENAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,114}\.docx", re.ASCII)
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}


@dataclass(frozen=True, slots=True)
class StoredDocument:
    id: str
    filename: str
    storage_path: str
    mime_type: str
    file_size: int
    checksum_sha256: str


def _invalid():
    return KaryaError("Artifact integrity verification failed.", "ARTIFACT_VERIFICATION_FAILED", 409)


def _storage_error():
    return KaryaError("Artifact storage is unavailable.", "ARTIFACT_STORAGE_FAILED", 500)


def validate_document_filename(filename: str) -> str:
    """Portable display name; never used as a disk path."""
    if (
        not isinstance(filename, str)
        or not _FILENAME.fullmatch(filename)
        or filename.split(".", 1)[0].rstrip().upper() in _RESERVED
        or ".." in filename
        or filename.endswith(" .docx")
        or filename.endswith("..docx")
    ):
        raise KaryaError("Invalid document filename.", "INVALID_ARTIFACT_FILENAME", 422)
    return filename


def _storage_name(artifact_id: str) -> str:
    try:
        value = UUID(artifact_id)
    except (ValueError, TypeError, AttributeError):
        raise _invalid() from None
    if str(value) != artifact_id:
        raise _invalid()
    return value.hex + ".docx"



EMAIL_MIME_TYPE = "message/rfc822"


def validate_email_filename(filename: str) -> str:
    if filename != "Karya-email-draft.eml" and filename != "draft.eml":
        raise KaryaError(
            "Invalid email artifact filename.",
            "INVALID_ARTIFACT_FILENAME",
            422,
        )
    return filename


def _email_storage_name(artifact_id: str) -> str:
    return _storage_name(artifact_id).removesuffix(".docx") + ".eml"


class ArtifactStorage:
    def __init__(self, root: Path):
        self.root = Path(root)

    def _base(self, *, create=False) -> Path:
        if create:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        base = self.root.resolve(strict=True)
        if not base.is_dir():
            raise OSError("Not a directory")
        return base

    def write_document(self, content: bytes, *, filename: str = "document.docx") -> StoredDocument:
        filename = validate_document_filename(filename)
        if not isinstance(content, bytes) or not 0 < len(content) <= MAX_ARTIFACT_BYTES:
            raise KaryaError("Invalid document size or content.", "INVALID_ARTIFACT_CONTENT", 422)
        artifact_id = str(uuid4())
        name = _storage_name(artifact_id)
        path = None
        created = False
        try:
            base = self._base(create=True)
            path = base / name
            # Exclusive creation, no overwrite even if the generated ID collides.
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                         getattr(os, "O_BINARY", 0), 0o600)
            created = True
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        except (OSError, RuntimeError, ValueError):
            if created and path is not None:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise _storage_error() from None
        return StoredDocument(
            id=artifact_id, filename=filename, storage_path=name,
            mime_type=DOCX_MIME_TYPE, file_size=len(content),
            checksum_sha256=hashlib.sha256(content).hexdigest(),
        )

    def read_document(self, document: StoredDocument) -> bytes:
        """Read and verify the same bounded bytes returned to an authorized caller."""
        try:
            name = _storage_name(document.id)
            validate_document_filename(document.filename)
            if (
                document.storage_path != name
                or document.mime_type != DOCX_MIME_TYPE
                or type(document.file_size) is not int
                or not 0 < document.file_size <= MAX_ARTIFACT_BYTES
                or not isinstance(document.checksum_sha256, str)
                or re.fullmatch(r"[a-f0-9]{64}", document.checksum_sha256) is None
            ):
                raise _invalid()
            base = self._base()
            path = base / name
            if path.is_symlink() or path.resolve(strict=True) != path:
                raise _invalid()
            # Reject devices, directories and hardlinks before opening.
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise _invalid()
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) |
                         getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(fd, "rb") as stream:
                opened = os.fstat(stream.fileno())
                if (
                    not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                    or opened.st_size != document.file_size
                    or (info.st_dev, info.st_ino) != (opened.st_dev, opened.st_ino)
                ):
                    raise _invalid()
                data = stream.read(MAX_ARTIFACT_BYTES + 1)
            if len(data) != document.file_size or not hmac.compare_digest(
                hashlib.sha256(data).hexdigest(), document.checksum_sha256,
            ):
                raise _invalid()
            return data
        except (OSError, RuntimeError, ValueError, TypeError, KaryaError):
            raise _invalid() from None

    def discard_document(self, document: StoredDocument) -> bool:
        """Best-effort rollback cleanup of an internally created artifact only."""
        try:
            name = _storage_name(document.id)
            if document.storage_path != name:
                return False
            path = self._base() / name
            # Don't follow symlinks or delete content that no longer matches.
            self.read_document(document)
            path.unlink()
            return True
        except FileNotFoundError:
            return False
        except (KaryaError, OSError, RuntimeError, ValueError):
            return False

    def write_email(self, content: bytes, *, filename: str = "draft.eml") -> StoredDocument:
        filename = validate_email_filename(filename)
        if not isinstance(content, bytes) or not 0 < len(content) <= MAX_ARTIFACT_BYTES:
            raise KaryaError("Invalid document size or content.", "INVALID_ARTIFACT_CONTENT", 422)
        artifact_id = str(uuid4())
        name = _email_storage_name(artifact_id)
        path = None
        created = False
        try:
            base = self._base(create=True)
            path = base / name
            # Exclusive creation, no overwrite even if the generated ID collides.
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                         getattr(os, "O_BINARY", 0), 0o600)
            created = True
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        except (OSError, RuntimeError, ValueError):
            if created and path is not None:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise _storage_error() from None
        return StoredDocument(
            id=artifact_id, filename=filename, storage_path=name,
            mime_type=EMAIL_MIME_TYPE, file_size=len(content),
            checksum_sha256=hashlib.sha256(content).hexdigest(),
        )

    def read_email(self, document: StoredDocument) -> bytes:
        """Read and verify the same bounded bytes returned to an authorized caller."""
        try:
            name = _email_storage_name(document.id)
            validate_email_filename(document.filename)
            if (
                document.storage_path != name
                or document.mime_type != EMAIL_MIME_TYPE
                or type(document.file_size) is not int
                or not 0 < document.file_size <= MAX_ARTIFACT_BYTES
                or not isinstance(document.checksum_sha256, str)
                or re.fullmatch(r"[a-f0-9]{64}", document.checksum_sha256) is None
            ):
                raise _invalid()
            base = self._base()
            path = base / name
            if path.is_symlink() or path.resolve(strict=True) != path:
                raise _invalid()
            # Reject devices, directories and hardlinks before opening.
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise _invalid()
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) |
                         getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(fd, "rb") as stream:
                opened = os.fstat(stream.fileno())
                if (
                    not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                    or opened.st_size != document.file_size
                    or (info.st_dev, info.st_ino) != (opened.st_dev, opened.st_ino)
                ):
                    raise _invalid()
                data = stream.read(MAX_ARTIFACT_BYTES + 1)
            if len(data) != document.file_size or not hmac.compare_digest(
                hashlib.sha256(data).hexdigest(), document.checksum_sha256,
            ):
                raise _invalid()
            return data
        except (OSError, RuntimeError, ValueError, TypeError, KaryaError):
            raise _invalid() from None

    def discard_email(self, document: StoredDocument) -> bool:
        """Best-effort rollback cleanup of an internally created artifact only."""
        try:
            name = _email_storage_name(document.id)
            if document.storage_path != name:
                return False
            path = self._base() / name
            # Don't follow symlinks or delete content that no longer matches.
            self.read_email(document)
            path.unlink()
            return True
        except FileNotFoundError:
            return False
        except (KaryaError, OSError, RuntimeError, ValueError):
            return False
