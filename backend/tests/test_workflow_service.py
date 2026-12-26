"""Integration tests against isolated SQLite; no live inference or tool calls."""
from types import SimpleNamespace
import unittest
from uuid import uuid4

from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from backend.app.core.enums import ActionStatus, RiskLevel, WorkflowStatus
from backend.app.core.exceptions import KaryaError
from backend.app.db.base import Base
from backend.app.models import Action, ExecutionLog, User, Workflow
from backend.app.schemas.agent import AgentPlanningRequest
from backend.app.schemas.planner import ExecutionPlan
from backend.app.schemas.workflow import WorkflowCreateRequest
from backend.app.services.workflow_service import WorkflowService


REQUEST = "Prepare Python notes and a draft to friend@example.com. Do not send."


def make_plan(*, language="en-IN", action_type="prepare_email", recipient="friend@example.com"):
    return ExecutionPlan.model_validate({
        "title": "Python interview notes",
        "intent": "Prepare Python notes and an email draft.",
        "summary": "Prepare notes and a local draft.",
        "language": language,
        "actions": [
            {
                "sequence_number": 1,
                "action_type": "generate_document",
                "title": "Generate notes",
                "description": "Prepare Python interview notes.",
                "parameters": {"topics": ["Python", "OOP"]},
                "depends_on": [],
            },
            {
                "sequence_number": 2,
                "action_type": action_type,
                "title": "Prepare email",
                "description": "Prepare an email for review.",
                "parameters": {
                    "recipient": recipient,
                    "subject": "Notes",
                    "body": "Notes attached.",
                    "attachment_reference": "Python notes",
                },
                "depends_on": [1],
            },
        ],
    })


class FakePlanner:
    def __init__(self, plan, error=None):
        self.proposed_plan = plan
        self.error = error
        self.calls = []

    def plan(self, request):
        self.calls.append(request)
        if self.error:
            raise self.error
        return SimpleNamespace(plan=self.proposed_plan)


class WorkflowServiceTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _record):
            cursor = connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
            finally:
                cursor.close()

        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        self.owner = User(email="owner@example.com", full_name="Test Owner")
        self.other = User(email="other@example.com", full_name="Other User")
        self.db.add_all([self.owner, self.other])
        self.db.commit()
        self.service = WorkflowService()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def persist(self, plan=None, request=None, user_id=None):
        return self.service.persist_plan(
            self.db,
            user_id=self.owner.id if user_id is None else user_id,
            request=AgentPlanningRequest(request=REQUEST) if request is None else request,
            plan=make_plan() if plan is None else plan,
        )

    def actions(self, workflow):
        return self.service.list_actions(
            self.db, user_id=self.owner.id, workflow_id=workflow.id,
        )

    def count(self, model):
        return self.db.scalar(select(func.count()).select_from(model))

    def test_persist_and_load_workflow(self):
        workflow = self.persist()
        self.db.commit()
        self.db.expire_all()
        loaded = self.service.get_workflow(
            self.db, user_id=self.owner.id, workflow_id=workflow.id,
        )
        self.assertEqual(loaded.original_request, REQUEST)
        self.assertEqual(loaded.user_id, self.owner.id)
        self.assertEqual(loaded.status, WorkflowStatus.READY.value)
        self.assertEqual(len(self.actions(loaded)), 2)

    def test_dependency_is_persisted_as_action_id(self):
        workflow = self.persist()
        doc, email = self.actions(workflow)
        self.assertEqual(doc.depends_on, [])
        self.assertEqual(email.depends_on, [doc.id])
        self.assertEqual(email.status, ActionStatus.BLOCKED.value)
        self.assertEqual(doc.status, ActionStatus.PENDING.value)
        self.assertNotEqual(doc.idempotency_key, email.idempotency_key)
        self.assertEqual(len(doc.idempotency_key), 64)

    def test_approval_and_risk_are_backend_controlled(self):
        # This is an isolated proposal policy test, not authorization.
        request = AgentPlanningRequest(request="Prepare notes and email friend@example.com.")
        workflow = self.persist(make_plan(action_type="send_email"), request)
        doc, send = self.actions(workflow)
        self.assertFalse(doc.requires_approval)
        self.assertTrue(send.requires_approval)
        self.assertEqual(send.risk_level, RiskLevel.HIGH.value)
        self.assertIsNone(send.approved_by_user_id)
        self.assertIsNone(send.approval_payload_hash)

    def test_proposal_does_not_fake_execution(self):
        workflow = self.persist()
        self.assertIsNone(workflow.started_at)
        for action in self.actions(workflow):
            self.assertEqual(action.attempt_count, 0)
            self.assertFalse(action.is_first_move)
            self.assertIsNone(action.started_at)
            self.assertIsNone(action.completed_at)
            self.assertIsNone(action.result)

    def test_invalid_parameters_preserve_independent_action(self):
        plan = make_plan()
        plan.actions[1].parameters.pop("body")
        workflow = self.persist(plan)
        doc, email = self.actions(workflow)
        self.assertEqual(workflow.status, WorkflowStatus.NEEDS_INPUT.value)
        self.assertTrue(workflow.missing_information)
        self.assertEqual(doc.status, ActionStatus.PENDING.value)
        self.assertEqual(email.status, ActionStatus.BLOCKED.value)
        self.assertEqual(email.parameters, {})
        self.assertIsNotNone(email.error_message)

    def test_invented_recipient_guard_reapplied(self):
        workflow = self.persist(make_plan(recipient="invented@example.com"))
        self.assertEqual(workflow.status, WorkflowStatus.NEEDS_INPUT.value)
        self.assertEqual(len(self.actions(workflow)), 1)
        self.assertEqual(self.actions(workflow)[0].action_type, "generate_document")

    def test_attachment_reference_remains_deferred(self):
        workflow = self.persist()
        _, email = self.actions(workflow)
        self.assertEqual(email.parameters["attachment_reference"], "Python notes")
        self.assertEqual(email.parameters["attachment_artifact_ids"], [])

    def test_model_artifact_id_is_not_persisted_as_executable(self):
        plan = make_plan()
        plan.actions[1].parameters["attachment_artifact_ids"] = [str(uuid4())]
        workflow = self.persist(plan)
        self.assertEqual(workflow.status, WorkflowStatus.NEEDS_INPUT.value)
        self.assertEqual(self.actions(workflow)[1].parameters, {})

    def test_document_uses_workflow_language(self):
        request = AgentPlanningRequest(request=REQUEST, language="te-IN")
        workflow = self.persist(make_plan(language="te-IN"), request)
        self.assertEqual(self.actions(workflow)[0].parameters["language"], "te-IN")

    def test_language_mismatch_rejected_without_writes(self):
        with self.assertRaises(KaryaError):
            self.persist(make_plan(language="hi-IN"))
        self.assertEqual(self.count(Workflow), 0)
        self.assertEqual(self.count(Action), 0)

    def test_clarification_only_workflow(self):
        plan = make_plan()
        payload = plan.model_dump(mode="json")
        payload["actions"] = []
        payload["missing_information"] = ["What topic should the notes cover?"]
        workflow = self.persist(ExecutionPlan.model_validate(payload))
        self.assertEqual(workflow.status, WorkflowStatus.NEEDS_INPUT.value)
        self.assertEqual(self.actions(workflow), [])

    def test_revalidates_mutated_plan(self):
        plan = make_plan()
        plan.actions[0].depends_on = [2]
        with self.assertRaises(KaryaError) as caught:
            self.persist(plan)
        self.assertEqual(caught.exception.code, "INVALID_WORKFLOW_PLAN")
        self.assertEqual(self.count(Workflow), 0)

    def test_rejects_nonfinite_plan_values(self):
        plan = make_plan()
        plan.actions[0].parameters["bad"] = float("inf")
        with self.assertRaises(KaryaError):
            self.persist(plan)
        self.assertEqual(self.count(Workflow), 0)

    def test_other_user_cannot_read_workflow_or_actions(self):
        workflow = self.persist()
        for method in (self.service.get_workflow, self.service.list_actions):
            with self.subTest(method=method.__name__):
                with self.assertRaises(KaryaError) as caught:
                    method(self.db, user_id=self.other.id, workflow_id=workflow.id)
                self.assertEqual(caught.exception.code, "WORKFLOW_NOT_FOUND")

    def test_missing_user_cannot_create(self):
        with self.assertRaises(KaryaError):
            self.persist(user_id=str(uuid4()))
        self.assertEqual(self.count(Workflow), 0)

    def test_inactive_user_cannot_read_or_create(self):
        workflow = self.persist()
        self.owner.is_active = False
        self.db.flush()
        with self.assertRaises(KaryaError):
            self.persist()
        with self.assertRaises(KaryaError):
            self.service.get_workflow(
                self.db, user_id=self.owner.id, workflow_id=workflow.id,
            )

    def test_log_records_counts_without_request_or_parameters(self):
        workflow = self.persist()
        log = self.db.scalar(select(ExecutionLog).where(
            ExecutionLog.workflow_id == workflow.id
        ))
        self.assertEqual(log.event_type, "workflow_planned")
        self.assertEqual(log.details["action_count"], 2)
        self.assertNotIn("friend@example.com", str(log.details))
        self.assertNotIn(REQUEST, log.message)

    def test_caller_rollback_removes_all_pending_records(self):
        self.persist()
        self.assertEqual(self.count(Action), 2)
        self.db.rollback()
        self.assertEqual(self.count(Workflow), 0)
        self.assertEqual(self.count(Action), 0)
        self.assertEqual(self.count(ExecutionLog), 0)

    def test_create_workflow_with_mock_planner(self):
        planner = FakePlanner(make_plan())
        service = WorkflowService(planner=planner)
        workflow = service.create_workflow(
            self.db,
            user_id=self.owner.id,
            request=WorkflowCreateRequest(request=REQUEST, input_type="voice"),
        )
        self.assertEqual(len(planner.calls), 1)
        self.assertEqual(planner.calls[0].request, REQUEST)
        self.assertEqual(workflow.input_type, "voice")

    def test_unauthorized_user_does_not_call_planner(self):
        planner = FakePlanner(make_plan())
        with self.assertRaises(KaryaError):
            WorkflowService(planner=planner).create_workflow(
                self.db, user_id=str(uuid4()),
                request=WorkflowCreateRequest(request=REQUEST),
            )
        self.assertEqual(planner.calls, [])

    def test_provider_failure_leaves_no_partial_workflow(self):
        planner = FakePlanner(make_plan(), error=KaryaError("Provider unavailable."))
        with self.assertRaises(KaryaError):
            WorkflowService(planner=planner).create_workflow(
                self.db, user_id=self.owner.id,
                request=WorkflowCreateRequest(request=REQUEST),
            )
        self.assertEqual(self.count(Workflow), 0)
        self.assertEqual(self.count(Action), 0)
        self.assertEqual(self.count(ExecutionLog), 0)
