"""Pure workflow aggregation and local artifact proof checks."""
import hashlib
import hmac
from pathlib import Path
from typing import Iterable

from ..core.enums import ActionStatus, ActionType, WorkflowStatus
from ..core.exceptions import KaryaError

TERMINAL = frozenset({
    ActionStatus.COMPLETED, ActionStatus.FAILED, ActionStatus.REJECTED,
    ActionStatus.SKIPPED, ActionStatus.CANCELLED,
})
ARTIFACT_TYPES = {
    ActionType.GENERATE_DOCUMENT: "document",
    ActionType.PREPARE_EMAIL: "email_draft",
    ActionType.GENERATE_CALENDAR_FILE: "calendar_file",
}
MAX_ARTIFACT_BYTES = 25 * 1024 * 1024


def workflow_state(statuses: Iterable[str], missing: bool) -> WorkflowStatus:
    states = [ActionStatus(value) for value in statuses]
    if ActionStatus.RUNNING in states:
        return WorkflowStatus.RUNNING
    if missing:
        return WorkflowStatus.NEEDS_INPUT
    if not states:
        return WorkflowStatus.NEEDS_INPUT
    if all(state in TERMINAL for state in states):
        if all(state == ActionStatus.COMPLETED for state in states):
            return WorkflowStatus.COMPLETED
        if ActionStatus.COMPLETED in states:
            return WorkflowStatus.PARTIALLY_COMPLETED
        return WorkflowStatus.FAILED
    if ActionStatus.AWAITING_APPROVAL in states:
        return WorkflowStatus.AWAITING_APPROVAL
    return WorkflowStatus.READY


def verify_artifact_file(artifact, *, root: Path, action_id: str, artifact_type: str) -> None:
    """Only read a bounded, registered file beneath the configured storage root."""
    def invalid():
        return KaryaError("Artifact verification failed.", "ARTIFACT_VERIFICATION_FAILED", 409)

    if (
        artifact.action_id != action_id or artifact.artifact_type != artifact_type
        or not isinstance(artifact.file_size, int)
        or not 0 < artifact.file_size <= MAX_ARTIFACT_BYTES
        or not isinstance(artifact.checksum_sha256, str)
        or len(artifact.checksum_sha256) != 64
        or any(c not in "0123456789abcdef" for c in artifact.checksum_sha256)
    ):
        raise invalid()
    try:
        relative = Path(artifact.storage_path)
        if relative.is_absolute() or ".." in relative.parts:
            raise invalid()
        base = root.resolve(strict=True)
        candidate = base / relative
        target = candidate.resolve(strict=True)
        if not target.is_relative_to(base) or not target.is_file():
            raise invalid()
        if target.stat().st_size != artifact.file_size:
            raise invalid()
        with target.open("rb") as stream:
            data = stream.read(MAX_ARTIFACT_BYTES + 1)
        if len(data) != artifact.file_size:
            raise invalid()
        if not hmac.compare_digest(hashlib.sha256(data).hexdigest(), artifact.checksum_sha256):
            raise invalid()
    except (OSError, RuntimeError, ValueError, TypeError):
        raise invalid() from None
