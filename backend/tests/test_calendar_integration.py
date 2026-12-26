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
from backend.app.tools.calendar_tool import CalendarTool
from backend.app.tools.registry import ToolRegistry, tool_registry
from backend.tests.google_test_helpers import seed_google_connection

from dataclasses import replace


class CalendarIntegrationTests(TestCase):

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


        self.calendar = Mock()

        self.calendar.check_availability.return_value = {
            "calendar": "primary",
            "available": True,
            "busy_periods": [],
            "start_time": "2026-12-29T10:00:00+05:30",
            "end_time": "2026-12-29T11:00:00+05:30",
            "timezone": "Asia/Kolkata",
        }

        self.calendar.create_event.side_effect = (
            lambda **kwargs: {
                "event_id": "karta" + kwargs["idempotency_key"],
                "calendar": "primary",
                "event_status": "confirmed",
                "created": True,
                "title": kwargs["parameters"].title,
            }
        )

        self.credentials = Mock()
        self.credentials.get_access_token.return_value = (
            "synthetic-access-token"
        )

        self.tool = CalendarTool(
            session_factory=self.factory,
            service=self.calendar,
            credentials_service=self.credentials,
        )

        self.registry = ToolRegistry([
            replace(item, implemented=True)
            if item.action_type in {
                ActionType.CHECK_CALENDAR_AVAILABILITY,
                ActionType.CREATE_CALENDAR_EVENT,
            }
            else item
            for item in tool_registry.list_tools()
        ])

        self.dispatcher = ToolDispatcher(
            registry=self.registry,
            handlers={
                ActionType.CHECK_CALENDAR_AVAILABILITY:
                    self.tool.check_availability,
                ActionType.CREATE_CALENDAR_EVENT:
                    self.tool.create_event,
            },
        )

        self.executor = WorkflowExecutor(
            artifact_root=self.root,
            dispatcher=self.dispatcher,
        )

        self.approvals = ApprovalService(
            registry=self.registry,
        )

    def seed(self, action_type="create_calendar_event"):

        definition = self.registry.get(action_type)

        parameters = {
            "start_time": "2026-12-29T10:00:00+05:30",
            "end_time": "2026-12-29T11:00:00+05:30",
            "timezone": "Asia/Kolkata",
        }

        if action_type == "create_calendar_event":
            parameters["title"] = "Python Interview Preparation"

        with self.factory() as db:

            workflow = Workflow(
                user_id=self.user_id,
                title="Test Calendar workflow",
                original_request="Synthetic Calendar operation",
                language="en-IN",
                status="ready",
            )

            db.add(workflow)
            db.flush()

            action = Action(
                workflow_id=workflow.id,
                sequence_number=1,
                action_type=action_type,
                title="Test Calendar action",
                description="Synthetic Calendar operation.",
                status="pending",
                risk_level=definition.risk_level.value,
                requires_approval=definition.requires_approval,
                parameters=parameters,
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
        self.calendar.check_availability.assert_not_called()
        self.calendar.create_event.assert_not_called()

    def test_availability_without_approval(self):
        self.seed("check_calendar_availability")

        result = self.run_step()

        self.assertEqual(result.status.value, "completed")
        self.calendar.check_availability.assert_called_once()
        self.calendar.create_event.assert_not_called()

        with self.factory() as db:
            action = db.get(Action, self.action_id)

            self.assertEqual(action.status, "completed")
            self.assertIsNone(action.external_reference_id)
            self.assertTrue(action.result["data"]["available"])
            self.assertIsNone(action.approved_at)

    def test_busy_availability_result(self):
        self.seed("check_calendar_availability")

        self.calendar.check_availability.return_value = {
            **self.calendar.check_availability.return_value,
            "available": False,
            "busy_periods": [{
                "start": "2026-12-29T10:00:00+05:30",
                "end": "2026-12-29T11:00:00+05:30",
            }],
        }

        result = self.run_step()

        self.assertEqual(result.status.value, "completed")

        with self.factory() as db:
            action = db.get(Action, self.action_id)
            self.assertFalse(action.result["data"]["available"])

        self.calendar.create_event.assert_not_called()

    def test_unapproved_event_is_not_created(self):
        self.seed()
        self.run_step()

        self.assert_no_external_calls()
        self.credentials.get_access_token.assert_not_called()

    def test_rejected_event_is_not_created(self):
        self.seed()
        self.approve("reject")
        self.run_step()

        self.assert_no_external_calls()

    def test_approved_event_created_once(self):
        self.seed()
        self.approve()

        result = self.run_step()

        self.assertEqual(result.status.value, "completed")

        self.run_step()

        self.calendar.create_event.assert_called_once()
        self.calendar.check_availability.assert_not_called()

        with self.factory() as db:
            action = db.get(Action, self.action_id)

            self.assertEqual(action.status, "completed")
            self.assertEqual(action.attempt_count, 1)
            self.assertEqual(
                action.external_reference_id,
                "karta" + action.idempotency_key,
            )
            self.assertTrue(action.result["data"]["created"])

    def test_modified_title_blocks_creation(self):
        self.seed()
        self.approve()

        with self.factory() as db:
            action = db.get(Action, self.action_id)

            action.parameters = {
                **action.parameters,
                "title": "Modified event",
            }

            db.commit()

        self.run_step()
        self.assert_no_external_calls()

    def test_modified_time_blocks_creation(self):
        self.seed()
        self.approve()

        with self.factory() as db:
            action = db.get(Action, self.action_id)

            action.parameters = {
                **action.parameters,
                "end_time": "2026-12-29T12:00:00+05:30",
            }

            db.commit()

        self.run_step()
        self.assert_no_external_calls()

    def test_account_switch_blocks_creation(self):
        from backend.app.models import Connection

        self.seed()
        self.approve()

        with self.factory() as db:
            old = db.get(Connection, self.connection_id)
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

    def test_disconnected_account_blocks_creation(self):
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

        self.calendar.create_event.side_effect = KaryaError(
            "Calendar outcome unknown.",
            "CALENDAR_OUTCOME_UNKNOWN",
            502,
        )

        result = self.run_step()

        self.assertEqual(result.status.value, "failed")

        self.run_step()
        self.calendar.create_event.assert_called_once()

        with self.factory() as db:
            action = db.get(Action, self.action_id)

            self.assertEqual(action.attempt_count, 1)
            self.assertIsNone(action.external_reference_id)
            self.assertFalse(action.result["success"])

    def test_untrusted_calendar_handler_rejected(self):
        with self.assertRaises(KaryaError):
            ToolDispatcher(
                registry=self.registry,
                handlers={
                    ActionType.CREATE_CALENDAR_EVENT: Mock(),
                },
            )

    def test_untrusted_availability_handler_rejected(self):
        with self.assertRaises(KaryaError):
            ToolDispatcher(
                registry=self.registry,
                handlers={
                    ActionType.CHECK_CALENDAR_AVAILABILITY: Mock(),
                },
            )


    def seed_dependent_event(self, available=True):

        self.seed()

        with self.factory() as db:

            event = db.get(Action, self.action_id)
            event.sequence_number = 2
            db.flush()

            availability = Action(
                workflow_id=self.workflow_id,
                sequence_number=1,
                action_type="check_calendar_availability",
                title="Check calendar availability",
                description="Check the requested time slot.",
                status="pending",
                risk_level="low",
                requires_approval=False,
                parameters={
                    "start_time": event.parameters["start_time"],
                    "end_time": event.parameters["end_time"],
                    "timezone": event.parameters["timezone"],
                },
                depends_on=[],
                idempotency_key=uuid4().hex + uuid4().hex,
            )

            db.add(availability)
            db.flush()

            self.availability_id = availability.id

            event.depends_on = [availability.id]

            db.commit()

        self.calendar.check_availability.return_value = {
            **self.calendar.check_availability.return_value,
            "available": available,
            "busy_periods": [] if available else [{
                "start": "2026-12-29T10:00:00+05:30",
                "end": "2026-12-29T11:00:00+05:30",
            }],
        }

        self.run_step()

        with self.factory() as db:
            availability = db.get(Action, self.availability_id)
            self.assertEqual(availability.status, "completed")

    def test_dependent_busy_slot_blocks_event(self):

        self.seed_dependent_event(available=False)
        self.approve()
        self.run_step()

        self.calendar.create_event.assert_not_called()

    def test_dependent_free_slot_allows_event(self):

        self.seed_dependent_event()
        self.approve()

        result = self.run_step()

        self.assertEqual(result.status.value, "completed")
        self.calendar.create_event.assert_called_once()

        self.assertEqual(
            self.calendar.check_availability.call_count,
            2,
        )

    def test_slot_becomes_busy_before_creation(self):

        self.seed_dependent_event()
        self.approve()

        self.calendar.check_availability.return_value = {
            **self.calendar.check_availability.return_value,
            "available": False,
            "busy_periods": [{
                "start": "2026-12-29T10:00:00+05:30",
                "end": "2026-12-29T11:00:00+05:30",
            }],
        }

        self.run_step()

        self.calendar.create_event.assert_not_called()

        self.assertEqual(
            self.calendar.check_availability.call_count,
            2,
        )

    def test_dependency_time_range_mismatch(self):

        self.seed_dependent_event()

        with self.factory() as db:

            event = db.get(Action, self.action_id)

            event.parameters = {
                **event.parameters,
                "end_time": "2026-12-29T12:00:00+05:30",
            }

            db.commit()

        self.approve()
        self.run_step()

        self.calendar.create_event.assert_not_called()

    def test_dependency_account_mismatch(self):

        self.seed_dependent_event()

        with self.factory() as db:

            availability = db.get(Action, self.availability_id)

            availability.result = {
                **availability.result,
                "data": {
                    **availability.result["data"],
                    "connection_id": str(uuid4()),
                },
            }

            db.commit()

        self.approve()
        self.run_step()

        self.calendar.create_event.assert_not_called()

    def test_fresh_availability_failure_blocks_event(self):

        self.seed_dependent_event()
        self.approve()

        self.calendar.check_availability.side_effect = KaryaError(
            "Calendar unavailable.",
            "CALENDAR_UNAVAILABLE",
            502,
        )

        self.run_step()

        self.calendar.create_event.assert_not_called()
