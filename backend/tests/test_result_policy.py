from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import hashlib
import unittest

from backend.app.agent.result_policy import workflow_state, verify_artifact_file
from backend.app.core.enums import WorkflowStatus
from backend.app.core.exceptions import KaryaError


class ResultPolicyTests(unittest.TestCase):
    def test_all_complete(self):
        self.assertEqual(workflow_state(["completed", "completed"], False), WorkflowStatus.COMPLETED)

    def test_partial(self):
        self.assertEqual(workflow_state(["completed", "failed"], False), WorkflowStatus.PARTIALLY_COMPLETED)

    def test_failed_branch(self):
        self.assertEqual(workflow_state(["failed", "skipped"], False), WorkflowStatus.FAILED)

    def test_missing_information_keeps_workflow_open(self):
        self.assertEqual(workflow_state(["completed"], True), WorkflowStatus.NEEDS_INPUT)

    def test_running_takes_priority(self):
        self.assertEqual(workflow_state(["running"], True), WorkflowStatus.RUNNING)

    def test_waiting_approval(self):
        self.assertEqual(workflow_state(["awaiting_approval"], False), WorkflowStatus.AWAITING_APPROVAL)

    def test_pending_or_blocked_is_not_complete(self):
        self.assertEqual(workflow_state(["completed", "blocked"], False), WorkflowStatus.READY)

    def test_no_actions_needs_input(self):
        self.assertEqual(workflow_state([], False), WorkflowStatus.NEEDS_INPUT)

    def verify(self, root, **changes):
        content = b"synthetic artifact"
        (root / "proof.txt").write_bytes(content)
        fields = dict(action_id="action", artifact_type="document", storage_path="proof.txt",
                      file_size=len(content), checksum_sha256=hashlib.sha256(content).hexdigest())
        fields.update(changes)
        verify_artifact_file(SimpleNamespace(**fields), root=root, action_id="action", artifact_type="document")

    def test_valid_file(self):
        with TemporaryDirectory() as directory:
            self.verify(Path(directory))

    def test_invalid_file_proof(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for change in ({"storage_path": "missing.txt"}, {"storage_path": "../proof.txt"},
                           {"storage_path": str(root / "proof.txt")}, {"file_size": 5},
                           {"checksum_sha256": "0" * 64}, {"action_id": "other"},
                           {"artifact_type": "audio"}, {"file_size": 0}):
                with self.subTest(change=change), self.assertRaises(KaryaError):
                    self.verify(root, **change)
