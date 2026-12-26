"""DB integration tests with synthetic owners and mock local handlers only."""
from dataclasses import replace
from datetime import datetime, timezone
from unittest import TestCase
from uuid import uuid4

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.enums import ActionType
from backend.app.core.exceptions import KaryaError
from backend.app.db.base import Base
from backend.tests.google_test_helpers import seed_google_connection
from backend.app.models import Action, ExecutionLog, User, Workflow
from backend.app.schemas.action import ActionApprovalRequest
from backend.app.schemas.execution import ToolExecutionResult
from backend.app.services.approval_service import ApprovalService
from backend.app.tools.dispatcher import ToolDispatcher
from backend.app.tools.registry import ToolRegistry, tool_registry


class ApprovalDispatcherTests(TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")

        @event.listens_for(self.engine, "connect")
        def foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.db = self.factory()
        owner = User(email="owner@example.com", full_name="Test Owner")
        other = User(email="other@example.com", full_name="Other User")
        self.db.add_all([owner, other])
        self.db.flush()
        self.owner_id, self.other_id = owner.id, other.id
        self.google_connection = seed_google_connection(
            self.db, self.owner_id,
        )
        workflow = Workflow(
            user_id=owner.id, title="Preparation", original_request="Prepare notes.",
            language="en-IN", status="ready",
        )
        self.db.add(workflow)
        self.db.commit()
        self.workflow_id = workflow.id
        self.approvals = ApprovalService()
        self.calls = []

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def add_action(self, action_type="send_email", *, registry=tool_registry, **kwargs):
        definition = registry.get(action_type)
        parameters = {"topic": "Python"} if action_type == "generate_document" else {
            "recipient": "friend@example.com", "subject": "Notes", "body": "Review these notes."
        }
        values = dict(
            workflow_id=self.workflow_id, sequence_number=1,
            action_type=action_type, title="Prepare action", description="Test only.",
            status="pending", risk_level=definition.risk_level.value,
            requires_approval=definition.requires_approval, parameters=parameters,
            depends_on=[], idempotency_key=uuid4().hex + uuid4().hex,
            attempt_count=0, is_first_move=False,
        )
        values.update(kwargs)
        action = Action(**values)
        self.db.add(action)
        self.db.commit()
        return action

    def ids(self, action, user_id=None):
        return dict(user_id=user_id or self.owner_id, workflow_id=self.workflow_id, action_id=action.id)

    def preview(self, action, user_id=None, service=None):
        return (service or self.approvals).preview(self.db, **self.ids(action, user_id))

    def decide(self, action, digest, decision="approve", service=None, user_id=None):
        return (service or self.approvals).decide(
            self.db, **self.ids(action, user_id),
            request=ActionApprovalRequest(decision=decision, payload_hash=digest),
        )

    def fake_handler(self, context, parameters):
        self.calls.append((context, parameters))
        return ToolExecutionResult(success=True, message="Synthetic handler result")

    def local_registry(self, approval=False):
        return ToolRegistry([
            replace(tool_registry.get("generate_document"), implemented=True, requires_approval=approval)
        ])


    def test_preview_contains_google_account(self):
        action = self.add_action()
        preview = self.preview(action)

        self.assertEqual(
            str(preview.connection_id),
            self.google_connection.id,
        )
        self.assertEqual(
            preview.connection_email,
            self.google_connection.account_email,
        )

    def test_disconnected_google_blocks_preview(self):
        self.google_connection.status = "disconnected"
        self.db.flush()

        action = self.add_action()

        with self.assertRaises(KaryaError) as error:
            self.preview(action)

        self.assertEqual(
            error.exception.code,
            "GOOGLE_CONNECTION_REQUIRED",
        )

    def test_google_account_switch_invalidates_preview(self):
        action = self.add_action()
        preview = self.preview(action)

        self.google_connection.status = "disconnected"

        seed_google_connection(
            self.db,
            self.owner_id,
            subject="different-google-account",
            email="different@example.invalid",
        )

        with self.assertRaises(KaryaError) as error:
            self.decide(action, preview.payload_hash)

        self.assertEqual(
            error.exception.code,
            "APPROVAL_PAYLOAD_MISMATCH",
        )

    def test_token_rotation_preserves_approval(self):
        action = self.add_action()
        preview = self.preview(action)

        from cryptography.fernet import Fernet
        from backend.app.services.token_encryption import TokenEncryption

        encryption = TokenEncryption(
            Fernet.generate_key().decode("ascii")
        )

        self.google_connection.encrypted_access_token = (
            encryption.encrypt("rotated-synthetic-access")
        )
        self.google_connection.encrypted_refresh_token = (
            encryption.encrypt("rotated-synthetic-refresh")
        )
        self.db.flush()

        result = self.decide(action, preview.payload_hash)

        self.assertEqual(result.status.value, "approved")

    def test_google_email_change_invalidates_preview(self):
        action = self.add_action()
        preview = self.preview(action)

        self.google_connection.account_email = (
            "changed@example.invalid"
        )
        self.db.flush()

        with self.assertRaises(KaryaError) as error:
            self.decide(action, preview.payload_hash)

        self.assertEqual(
            error.exception.code,
            "APPROVAL_PAYLOAD_MISMATCH",
        )

    def test_disconnection_after_preview_blocks_approval(self):
        action = self.add_action()
        preview = self.preview(action)

        self.google_connection.status = "disconnected"
        self.db.flush()

        with self.assertRaises(KaryaError) as error:
            self.decide(action, preview.payload_hash)

        self.assertEqual(
            error.exception.code,
            "GOOGLE_CONNECTION_REQUIRED",
        )

    def test_preview_records_hash_and_state(self):
        action = self.add_action()
        preview = self.preview(action)
        self.db.commit()
        self.assertEqual(action.status, "awaiting_approval")
        self.assertEqual(preview.parameters["recipient"], "friend@example.com")
        self.assertEqual(action.approval_payload_hash, preview.payload_hash)
        self.assertEqual(len(preview.payload_hash), 64)

    def test_approve_records_owner_and_time(self):
        action = self.add_action()
        preview = self.preview(action)
        result = self.decide(action, preview.payload_hash)
        self.db.commit()
        self.assertEqual(result.status.value, "approved")
        self.assertEqual(action.approved_by_user_id, self.owner_id)
        self.assertIsNotNone(action.approved_at)
        self.assertIsNone(action.started_at)
        self.assertEqual(action.attempt_count, 0)

    def test_reject_is_terminal_for_approval(self):
        action = self.add_action()
        preview = self.preview(action)
        self.decide(action, preview.payload_hash, "reject")
        self.db.commit()
        self.assertEqual(action.status, "rejected")
        self.assertIsNotNone(action.rejected_at)
        with self.assertRaises(KaryaError):
            self.preview(action)

    def test_no_preview_cannot_approve(self):
        action = self.add_action()
        with self.assertRaises(KaryaError):
            self.decide(action, "0" * 64)

    def test_wrong_hash_denied(self):
        action = self.add_action()
        self.preview(action)
        with self.assertRaises(KaryaError):
            self.decide(action, "0" * 64)

    def test_changed_recipient_invalidates_approval(self):
        action = self.add_action()
        preview = self.preview(action)
        action.parameters = {**action.parameters, "recipient": "other@example.com"}
        self.db.flush()
        with self.assertRaises(KaryaError) as error:
            self.decide(action, preview.payload_hash)
        self.assertEqual(error.exception.code, "APPROVAL_PAYLOAD_MISMATCH")

    def test_changed_preview_can_be_refreshed(self):
        action = self.add_action()
        old = self.preview(action)
        action.parameters = {**action.parameters, "subject": "Updated"}
        self.db.flush()
        new = self.preview(action)
        self.assertNotEqual(old.payload_hash, new.payload_hash)
        self.decide(action, new.payload_hash)

    def test_approval_replay_denied(self):
        action = self.add_action()
        preview = self.preview(action)
        self.decide(action, preview.payload_hash)
        self.db.commit()
        with self.assertRaises(KaryaError):
            self.decide(action, preview.payload_hash)

    def test_other_owner_cannot_preview_or_decide(self):
        action = self.add_action()
        preview = self.preview(action)
        with self.assertRaises(KaryaError):
            self.preview(action, self.other_id)
        with self.assertRaises(KaryaError):
            self.decide(action, preview.payload_hash, user_id=self.other_id)

    def test_dependency_must_finish_before_preview(self):
        action = self.add_action(depends_on=[str(uuid4())])
        with self.assertRaises(KaryaError):
            self.preview(action)

    def test_local_no_approval_action_does_not_get_preview(self):
        action = self.add_action("generate_document")
        with self.assertRaises(KaryaError):
            self.preview(action)

    def test_approval_rollback(self):
        action = self.add_action()
        self.preview(action)
        self.db.rollback()
        self.db.refresh(action)
        self.assertEqual(action.status, "pending")
        self.assertIsNone(action.approval_payload_hash)

    def test_default_dispatcher_does_not_execute(self):
        action = self.add_action("generate_document")
        with self.assertRaises(KaryaError):
            ToolDispatcher().dispatch(self.factory, **self.ids(action))
        self.db.refresh(action)
        self.assertEqual(action.attempt_count, 0)

    def test_local_mock_dispatch_and_replay_protection(self):
        registry = self.local_registry()
        action = self.add_action("generate_document", registry=registry)
        dispatcher = ToolDispatcher(registry, {ActionType.GENERATE_DOCUMENT: self.fake_handler})
        result = dispatcher.dispatch(self.factory, **self.ids(action))
        self.assertTrue(result.success)
        self.assertEqual(len(self.calls), 1)
        self.db.refresh(action)
        self.assertEqual(action.status, "running")
        self.assertEqual(action.attempt_count, 1)
        self.assertEqual(self.calls[0][0].action_id, action.id)
        with self.assertRaises(KaryaError):
            dispatcher.dispatch(self.factory, **self.ids(action))
        self.assertEqual(len(self.calls), 1)

    def test_no_handler_no_claim(self):
        registry = self.local_registry()
        action = self.add_action("generate_document", registry=registry)
        with self.assertRaises(KaryaError):
            ToolDispatcher(registry).dispatch(self.factory, **self.ids(action))
        self.db.refresh(action)
        self.assertEqual(action.attempt_count, 0)

    def test_other_owner_no_claim(self):
        registry = self.local_registry()
        action = self.add_action("generate_document", registry=registry)
        dispatcher = ToolDispatcher(registry, {ActionType.GENERATE_DOCUMENT: self.fake_handler})
        with self.assertRaises(KaryaError):
            dispatcher.dispatch(self.factory, **self.ids(action, self.other_id))
        self.assertEqual(self.calls, [])

    def test_mock_approval_gated_local_handler(self):
        registry = self.local_registry(approval=True)
        action = self.add_action("generate_document", registry=registry)
        dispatcher = ToolDispatcher(registry, {ActionType.GENERATE_DOCUMENT: self.fake_handler})
        with self.assertRaises(KaryaError):
            dispatcher.dispatch(self.factory, **self.ids(action))
        service = ApprovalService(registry)
        preview = self.preview(action, service=service)
        self.decide(action, preview.payload_hash, service=service)
        self.db.commit()
        self.assertTrue(dispatcher.dispatch(self.factory, **self.ids(action)).success)

    def test_changed_parameters_after_approval_no_claim(self):
        registry = self.local_registry(approval=True)
        action = self.add_action("generate_document", registry=registry)
        service = ApprovalService(registry)
        preview = self.preview(action, service=service)
        self.decide(action, preview.payload_hash, service=service)
        self.db.commit()
        action.parameters = {"topic": "Changed"}
        self.db.commit()
        dispatcher = ToolDispatcher(registry, {ActionType.GENERATE_DOCUMENT: self.fake_handler})
        with self.assertRaises(KaryaError):
            dispatcher.dispatch(self.factory, **self.ids(action))
        self.assertEqual(self.calls, [])

    def test_connected_handler_registration_disabled(self):
        registry = ToolRegistry([replace(tool_registry.get("send_email"), implemented=True)])
        with self.assertRaises(KaryaError):
            ToolDispatcher(registry, {ActionType.SEND_EMAIL: self.fake_handler})

    def test_approved_connected_action_still_disabled(self):
        action = self.add_action()
        preview = self.preview(action)
        self.decide(action, preview.payload_hash)
        self.db.commit()
        with self.assertRaises(KaryaError) as error:
            ToolDispatcher().dispatch(self.factory, **self.ids(action))
        self.assertEqual(error.exception.code, "CONNECTED_EXECUTION_DISABLED")

    def test_handler_exception_is_sanitized_and_nonretryable(self):
        registry = self.local_registry()
        action = self.add_action("generate_document", registry=registry)
        def failing(_ctx, _params):
            raise RuntimeError("PRIVATE_TEST_ERROR")
        result = ToolDispatcher(registry, {ActionType.GENERATE_DOCUMENT: failing}).dispatch(
            self.factory, **self.ids(action)
        )
        self.assertFalse(result.success)
        self.assertFalse(result.retryable)
        self.assertNotIn("PRIVATE_TEST_ERROR", result.message)

    def test_invalid_handler_result_rejected(self):
        registry = self.local_registry()
        action = self.add_action("generate_document", registry=registry)
        result = ToolDispatcher(registry, {ActionType.GENERATE_DOCUMENT: lambda *_: {"success": True}}).dispatch(
            self.factory, **self.ids(action)
        )
        self.assertFalse(result.success)

    def test_registration_requires_implemented_definition(self):
        with self.assertRaises(ValueError):
            ToolDispatcher(handlers={ActionType.GENERATE_DOCUMENT: self.fake_handler})

    def test_cancelled_workflow_not_dispatchable(self):
        action = self.add_action("generate_document")
        workflow = self.db.get(Workflow, self.workflow_id)
        workflow.status = "cancelled"
        self.db.commit()
        with self.assertRaises(KaryaError):
            ToolDispatcher().dispatch(self.factory, **self.ids(action))

    def test_claim_log_omits_parameters(self):
        registry = self.local_registry()
        action = self.add_action("generate_document", registry=registry)
        ToolDispatcher(registry, {ActionType.GENERATE_DOCUMENT: self.fake_handler}).dispatch(
            self.factory, **self.ids(action)
        )
        log = self.db.scalar(select(ExecutionLog).where(ExecutionLog.event_type == "action_claimed"))
        self.assertEqual(log.details, {"attempt": 1})
