import unittest
from dataclasses import replace
from types import SimpleNamespace

from backend.app.agent.execution_policy import (
    check_policy, hashes_match, payload_hash, require_approval,
    require_local_dispatch, require_unattempted,
)
from backend.app.core.exceptions import KaryaError
from backend.app.tools.registry import tool_registry


def record(definition, **kwargs):
    fields = dict(
        action_type=definition.action_type.value, risk_level=definition.risk_level.value,
        requires_approval=definition.requires_approval, status="pending",
        attempt_count=0, started_at=None, completed_at=None, result=None,
        rejected_at=None, external_reference_id=None, error_message=None,
        approved_at=None, approved_by_user_id=None, approval_payload_hash=None,
    )
    fields.update(kwargs)
    return SimpleNamespace(**fields)


class ExecutionPolicyTests(unittest.TestCase):
    def setUp(self):
        self.doc = tool_registry.get("generate_document")
        self.send = tool_registry.get("send_email")
        self.digest = payload_hash({"recipient": "test@example.com", "subject": "Notes"})

    def test_hash_is_canonical(self):
        self.assertEqual(payload_hash({"a": 1, "b": 2}), payload_hash({"b": 2, "a": 1}))

    def test_unicode_deterministic(self):
        self.assertEqual(payload_hash({"text": "తెలుగు"}), payload_hash({"text": "తెలుగు"}))
        self.assertNotEqual(payload_hash({"text": "తెలుగు"}), payload_hash({"text": "हिंदी"}))

    def test_payload_change_changes_hash(self):
        self.assertNotEqual(self.digest, payload_hash({"recipient": "other@example.com", "subject": "Notes"}))

    def test_hash_rejects_nonfinite(self):
        with self.assertRaises(KaryaError):
            payload_hash({"value": float("inf")})

    def test_hash_rejects_non_json_value(self):
        with self.assertRaises(KaryaError):
            payload_hash({"value": object()})

    def test_hash_comparison(self):
        self.assertTrue(hashes_match(self.digest, self.digest))
        self.assertFalse(hashes_match(None, self.digest))
        self.assertFalse(hashes_match("é" * 64, self.digest))
        self.assertFalse(hashes_match("0" * 64, self.digest))

    def test_policy_matches(self):
        check_policy(record(self.doc), self.doc)

    def test_policy_downgrade_denied(self):
        with self.assertRaises(KaryaError):
            check_policy(record(self.send, requires_approval=False, risk_level="low"), self.send)

    def test_valid_local_unattempted(self):
        require_unattempted(record(self.doc))
        require_approval(record(self.doc), self.doc, "owner", self.digest)

    def test_prior_attempt_denied(self):
        for change in (
            {"attempt_count": 1}, {"started_at": object()},
            {"completed_at": object()}, {"result": {}},
            {"error_message": "invalid"}, {"rejected_at": object()},
            {"external_reference_id": "reference"},
        ):
            with self.subTest(change=change), self.assertRaises(KaryaError):
                require_unattempted(record(self.doc, **change))

    def test_approval_required_by_registry(self):
        with self.assertRaises(KaryaError):
            require_approval(record(self.send), self.send, "owner", self.digest)

    def test_matching_approval(self):
        action = record(self.send, status="approved", approved_by_user_id="owner",
                        approved_at=object(), approval_payload_hash=self.digest)
        require_approval(action, self.send, "owner", self.digest)

    def test_other_user_or_changed_hash_denied(self):
        action = record(self.send, status="approved", approved_by_user_id="owner",
                        approved_at=object(), approval_payload_hash=self.digest)
        with self.assertRaises(KaryaError):
            require_approval(action, self.send, "other", self.digest)
        with self.assertRaises(KaryaError):
            require_approval(action, self.send, "owner", "0" * 64)

    def test_local_approved_state_not_automatically_valid(self):
        with self.assertRaises(KaryaError):
            require_approval(record(self.doc, status="approved"), self.doc, "owner", self.digest)

    def test_connected_tools_are_disabled_even_if_implemented(self):
        for action in ("send_email", "create_gmail_draft", "create_calendar_event", "check_calendar_availability"):
            with self.subTest(action=action), self.assertRaises(KaryaError):
                require_local_dispatch(replace(tool_registry.get(action), implemented=True), {})

    def test_local_attachment_execution_disabled(self):
        with self.assertRaises(KaryaError):
            require_local_dispatch(tool_registry.get("prepare_email"), {"attachment_artifact_ids": ["a"]})

    def test_local_tools_allowed_by_connection_gate(self):
        for action in ("generate_document", "prepare_email", "generate_calendar_file"):
            require_local_dispatch(tool_registry.get(action), {})
