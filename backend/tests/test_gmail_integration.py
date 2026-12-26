from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.db.base import Base
from backend.app.models import Action, User, Workflow
from backend.app.core.enums import ActionType
from backend.app.core.exceptions import KaryaError
from backend.app.schemas.action import ActionApprovalRequest
from backend.app.services.approval_service import ApprovalService
from backend.app.services.workflow_executor import WorkflowExecutor
from backend.app.tools.dispatcher import ToolDispatcher
from backend.app.tools.gmail_tool import GmailTool
from backend.app.tools.registry import ToolRegistry, tool_registry
from backend.tests.google_test_helpers import seed_google_connection

from dataclasses import replace


class GmailIntegrationTests(TestCase):

    def setUp(self):

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.root = Path(temp.name)

        self.engine = create_engine(
            f"sqlite:///{(self.root / 'test.db').as_posix()}"
        )

        self.addCleanup(self.engine.dispose)

        Base.metadata.create_all(self.engine)

        self.factory = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
        )

        with self.factory() as db:

            owner = User(
                email="owner@example.invalid",
                full_name="Test owner",
            )

            db.add(owner)
            db.flush()

            self.user_id = owner.id

            connection = seed_google_connection(
                db,
                owner.id,
            )

            self.connection_id = connection.id

            db.commit()

        self.gmail = Mock()

        self.gmail.create_draft.return_value = {
            "draft_id": "draft123",
            "message_id": "message123",
            "delivery_status": "gmail_draft",
            "sent": False,
        }

        self.gmail.send_email.return_value = {
            "message_id": "sent123",
            "delivery_status": "gmail_accepted",
            "sent": True,
        }

        self.credentials = Mock()

        self.credentials.get_access_token.return_value = (
            "synthetic-access-token"
        )

        self.tool = GmailTool(
            session_factory=self.factory,
            artifact_root=self.root,
            service=self.gmail,
            credentials_service=self.credentials,
        )

        self.registry = ToolRegistry([
            replace(item, implemented=True)
            if item.action_type in {
                ActionType.CREATE_GMAIL_DRAFT,
                ActionType.SEND_EMAIL,
            }
            else item
            for item in tool_registry.list_tools()
        ])

        self.dispatcher = ToolDispatcher(
            registry=self.registry,
            handlers={
                ActionType.CREATE_GMAIL_DRAFT:
                    self.tool.create_draft,
                ActionType.SEND_EMAIL:
                    self.tool.send_email,
            },
        )

        self.executor = WorkflowExecutor(
            artifact_root=self.root,
            dispatcher=self.dispatcher,
        )

        self.approvals = ApprovalService(
            registry=self.registry,
        )

    def seed(self, action_type="send_email"):

        definition = self.registry.get(action_type)

        with self.factory() as db:

            workflow = Workflow(
                user_id=self.user_id,
                title="Test email",
                original_request="Email friend@example.invalid",
                language="en-IN",
                status="ready",
            )

            db.add(workflow)
            db.flush()

            action = Action(
                workflow_id=workflow.id,
                sequence_number=1,
                action_type=action_type,
                title="Test Gmail action",
                description="Synthetic email operation.",
                status="pending",
                risk_level=definition.risk_level.value,
                requires_approval=True,
                parameters={
                    "recipient": "friend@example.invalid",
                    "subject": "Test subject",
                    "body": "Synthetic email body.",
                },
                depends_on=[],
                idempotency_key=uuid4().hex + uuid4().hex,
            )

            db.add(action)
            db.flush()

            self.workflow_id = workflow.id
            self.action_id = action.id

            db.commit()

    def approve(self, decision="approve"):

        with self.factory() as db:

            ids = {
                "user_id": self.user_id,
                "workflow_id": self.workflow_id,
                "action_id": self.action_id,
            }

            preview = self.approvals.preview(
                db,
                **ids,
            )

            self.approvals.decide(
                db,
                **ids,
                request=ActionApprovalRequest(
                    decision=decision,
                    payload_hash=preview.payload_hash,
                ),
            )

            db.commit()

    def run_step(self):

        return self.executor.run_next(
            self.factory,
            user_id=self.user_id,
            workflow_id=self.workflow_id,
        )

    def assert_no_external_calls(self):

        self.gmail.create_draft.assert_not_called()
        self.gmail.send_email.assert_not_called()

    def test_unapproved_email_is_not_sent(self):

        self.seed()
        self.run_step()

        self.assert_no_external_calls()
        self.credentials.get_access_token.assert_not_called()

    def test_rejected_email_is_not_sent(self):

        self.seed()
        self.approve("reject")
        self.run_step()

        self.assert_no_external_calls()

    def test_approved_draft_is_created(self):

        self.seed("create_gmail_draft")
        self.approve()

        result = self.run_step()

        self.assertEqual(result.status.value, "completed")

        self.gmail.create_draft.assert_called_once()
        self.gmail.send_email.assert_not_called()

        with self.factory() as db:

            action = db.get(Action, self.action_id)

            self.assertEqual(action.status, "completed")
            self.assertEqual(
                action.external_reference_id,
                "draft123",
            )
            self.assertFalse(
                action.result["data"]["sent"]
            )

    def test_approved_email_is_sent_once(self):

        self.seed()
        self.approve()

        result = self.run_step()

        self.assertEqual(result.status.value, "completed")

        self.run_step()

        self.gmail.send_email.assert_called_once()
        self.gmail.create_draft.assert_not_called()

        with self.factory() as db:

            action = db.get(Action, self.action_id)

            self.assertEqual(
                action.external_reference_id,
                "sent123",
            )

            self.assertEqual(action.attempt_count, 1)
            self.assertTrue(action.result["data"]["sent"])

    def test_approved_recipient_change_blocks_send(self):

        self.seed()
        self.approve()

        with self.factory() as db:

            action = db.get(Action, self.action_id)

            action.parameters = {
                **action.parameters,
                "recipient": "changed@example.invalid",
            }

            db.commit()

        self.run_step()

        self.assert_no_external_calls()

    def test_account_switch_blocks_send(self):

        from backend.app.models import Connection

        self.seed()
        self.approve()

        with self.factory() as db:

            old = db.get(
                Connection,
                self.connection_id,
            )

            old.status = "disconnected"

            seed_google_connection(
                db,
                self.user_id,
                subject="another-google-account",
                email="another@example.invalid",
            )

            db.commit()

        self.run_step()

        self.assert_no_external_calls()

    def test_disconnected_account_blocks_send(self):

        from backend.app.models import Connection

        self.seed()
        self.approve()

        with self.factory() as db:

            connection = db.get(
                Connection,
                self.connection_id,
            )

            connection.status = "disconnected"

            db.commit()

        self.run_step()

        self.assert_no_external_calls()

    def test_provider_failure_is_not_retried(self):

        self.seed()
        self.approve()

        self.gmail.send_email.side_effect = KaryaError(
            "Gmail outcome unknown.",
            "GMAIL_OUTCOME_UNKNOWN",
            502,
        )

        result = self.run_step()

        self.assertEqual(result.status.value, "failed")

        self.run_step()

        self.gmail.send_email.assert_called_once()

        with self.factory() as db:

            action = db.get(Action, self.action_id)

            self.assertIsNone(action.external_reference_id)
            self.assertEqual(action.attempt_count, 1)
            self.assertFalse(action.result["success"])

    def test_untrusted_connected_handler_is_rejected(self):

        with self.assertRaises(KaryaError):

            ToolDispatcher(
                registry=self.registry,
                handlers={
                    ActionType.SEND_EMAIL: Mock(),
                },
            )
