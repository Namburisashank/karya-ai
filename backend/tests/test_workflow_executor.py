"""SQLite integration tests: isolated mock local handlers, no live calls."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import hashlib
import unittest

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from backend.app.core.enums import ActionType
from backend.app.core.exceptions import KaryaError
from backend.app.db.base import Base
from backend.app.models import Action, Artifact, ExecutionLog, User, Workflow
from backend.app.schemas.execution import ToolExecutionResult
from backend.app.services.workflow_executor import WorkflowExecutor
from backend.app.tools.dispatcher import ToolDispatcher
from backend.app.tools.registry import ToolRegistry, tool_registry


class WorkflowExecutorTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.engine = create_engine("sqlite:///:memory:")
        @event.listens_for(self.engine, "connect")
        def foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.factory() as db:
            user = User(email="owner@example.com", full_name="Test Owner")
            other = User(email="other@example.com", full_name="Other Owner")
            db.add_all([user, other])
            db.flush()
            workflow = Workflow(user_id=user.id, title="Notes", original_request="Prepare notes.",
                                status="ready", language="en-IN")
            db.add(workflow)
            db.commit()
            self.user_id, self.other_id, self.workflow_id = user.id, other.id, workflow.id
        self.registry = ToolRegistry([replace(tool_registry.get("generate_document"), implemented=True)])
        self.calls = []
        self.dispatcher = ToolDispatcher(self.registry, {ActionType.GENERATE_DOCUMENT: self.handler})
        self.executor = WorkflowExecutor(artifact_root=self.root, dispatcher=self.dispatcher)

    def tearDown(self):
        self.engine.dispose()
        self.temp.cleanup()

    def add(self, number=1, **overrides):
        fields = dict(workflow_id=self.workflow_id, sequence_number=number,
                      action_type="generate_document", title="Notes", description="Generate test notes.",
                      status="pending", risk_level="low", requires_approval=False,
                      parameters={"topic": "Python"}, depends_on=[], idempotency_key=uuid4().hex * 2,
                      attempt_count=0, is_first_move=False)
        fields.update(overrides)
        with self.factory() as db:
            action = Action(**fields)
            db.add(action)
            db.commit()
            return action.id

    def handler(self, context, _params):
        self.calls.append(context.action_id)
        name = context.action_id + ".txt"
        data = b"synthetic verified test artifact"
        (self.root / name).write_bytes(data)
        with self.factory() as db:
            artifact = Artifact(action_id=context.action_id, artifact_type="document",
                                filename=name, storage_path=name, mime_type="text/plain",
                                file_size=len(data), checksum_sha256=hashlib.sha256(data).hexdigest())
            db.add(artifact)
            db.commit()
            return ToolExecutionResult(success=True, message="Generated test artifact.", artifact_ids=[artifact.id])

    def run_next(self, executor=None, user_id=None):
        return (executor or self.executor).run_next(
            self.factory, user_id=user_id or self.user_id, workflow_id=self.workflow_id,
        )

    def row(self, action_id):
        with self.factory() as db:
            return db.get(Action, action_id)

    def mock_executor(self, handler):
        return WorkflowExecutor(artifact_root=self.root, dispatcher=ToolDispatcher(
            self.registry, {ActionType.GENERATE_DOCUMENT: handler},
        ))

    def test_verified_artifact_completes_firstmove(self):
        aid = self.add()
        result = self.run_next()
        self.assertEqual(result.status.value, "completed")
        self.assertEqual(result.completed_actions, 1)
        self.assertTrue(result.action.result.success)
        self.assertTrue(self.row(aid).is_first_move)
        self.assertEqual(self.row(aid).status, "completed")
        self.assertEqual(self.calls, [aid])
        self.run_next()
        self.assertEqual(self.calls, [aid])

    def test_dependency_runs_on_next_call(self):
        first = self.add()
        second = self.add(2, status="blocked", depends_on=[first])
        self.assertEqual(self.run_next().status.value, "ready")
        self.assertEqual(self.calls, [first])
        self.assertEqual(self.run_next().status.value, "completed")
        self.assertEqual(self.calls, [first, second])
        self.assertFalse(self.row(second).is_first_move)

    def test_missing_information_still_allows_firstmove(self):
        self.add()
        with self.factory() as db:
            workflow = db.get(Workflow, self.workflow_id)
            workflow.missing_information = ["Missing recipient"]
            workflow.status = "needs_input"
            db.commit()
        result = self.run_next()
        self.assertEqual(result.status.value, "needs_input")
        self.assertEqual(result.completed_actions, 1)

    def test_missing_proof_is_failure(self):
        aid = self.add()
        result = self.run_next(self.mock_executor(lambda *_: ToolExecutionResult(success=True, message="No file.")))
        self.assertEqual(result.status.value, "failed")
        self.assertEqual(self.row(aid).result["error_code"], "ARTIFACT_VERIFICATION_FAILED")

    def test_cross_action_artifact_cannot_prove_success(self):
        other = self.add(2, requires_approval=True, risk_level="high")
        self.add()
        def wrong(context, params):
            from dataclasses import replace
            return self.handler(replace(context, action_id=other), params)
        result = self.run_next(self.mock_executor(wrong))
        self.assertFalse(result.action.result.success)

    def test_failure_skips_dependent_and_preserves_independent(self):
        first = self.add()
        dependent = self.add(2, depends_on=[first], status="blocked")
        independent = self.add(3)
        failure = self.mock_executor(lambda *_: ToolExecutionResult(
            success=False, message="Synthetic failure.", error_code="TEST_FAILURE",
        ))
        self.run_next(failure)
        self.assertEqual(self.row(dependent).status, "skipped")
        self.assertEqual(self.row(independent).status, "pending")
        self.assertEqual(self.run_next().status.value, "partially_completed")

    def test_default_dispatcher_has_no_handlers(self):
        aid = self.add()
        result = self.run_next(WorkflowExecutor(artifact_root=self.root))
        self.assertIsNone(result.action)
        self.assertEqual(self.row(aid).attempt_count, 0)

    def test_other_owner_rejected(self):
        self.add()
        with self.assertRaises(KaryaError):
            self.run_next(user_id=self.other_id)
        self.assertEqual(self.calls, [])

    def test_running_action_prevents_second_claim(self):
        first = self.add()
        second = self.add(2)
        # Direct dispatcher intentionally leaves the first claim RUNNING.
        self.dispatcher.dispatch(self.factory, user_id=self.user_id,
                                 workflow_id=self.workflow_id, action_id=first)
        result = self.run_next()
        self.assertEqual(result.status.value, "running")
        with self.assertRaises(KaryaError):
            self.dispatcher.dispatch(self.factory, user_id=self.user_id,
                                     workflow_id=self.workflow_id, action_id=second)
        self.assertEqual(self.calls, [first])

    def test_finalization_logs_no_content(self):
        self.add()
        self.run_next()
        with self.factory() as db:
            log = db.scalar(select(ExecutionLog).where(ExecutionLog.event_type == "action_completed"))
            self.assertEqual(log.details, {"success": True})

    def test_cancelled_workflow_does_not_run(self):
        self.add()
        with self.factory() as db:
            workflow = db.get(Workflow, self.workflow_id)
            workflow.status = "cancelled"
            db.commit()
        self.assertEqual(self.run_next().status.value, "cancelled")
        self.assertEqual(self.calls, [])
