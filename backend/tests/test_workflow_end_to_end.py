"""HTTP-to-persistence lifecycle tests using only private test data.

The actual FastAPI application and workflow services are used. Planning is
deterministic, execution handlers are synthetic, and all artifacts and DB rows
live in an isolated temporary directory. No live Sarvam or Google requests.
"""
import hashlib
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from backend.app.api.workflows import (
    get_db, get_executor, get_session_factory, get_workflow_service,
)
from backend.app.core.enums import ActionType
from backend.app.db.base import Base
from backend.tests.google_test_helpers import seed_google_connection
from backend.app.main import create_app
from backend.app.models import Action, Artifact, ExecutionLog, User
from backend.app.schemas.execution import ToolExecutionResult
from backend.app.schemas.planner import ExecutionPlan
from backend.app.services.workflow_executor import WorkflowExecutor
from backend.app.services.workflow_service import WorkflowService
from backend.app.tools.dispatcher import ToolDispatcher
from backend.app.tools.registry import ToolRegistry, tool_registry


def document(number=1, depends_on=None):
    return {
        "sequence_number": number, "action_type": "generate_document",
        "title": f"Generate notes {number}", "description": "Prepare synthetic interview notes.",
        "parameters": {"topic": "Python interview preparation"},
        "depends_on": depends_on or [],
    }


def email(action_type="send_email"):
    return {
        "sequence_number": 2, "action_type": action_type,
        "title": "Email notes", "description": "Prepare the requested email action.",
        "parameters": {
            "recipient": "friend@example.invalid", "subject": "Interview notes",
            "body": "Please review the notes.", "attachment_reference": "Interview notes",
        },
        "depends_on": [1],
    }


class FakePlanner:
    def __init__(self):
        self.actions = [document(), document(2, [1])]
        self.missing = []
        self.calls = []

    def plan(self, request):
        self.calls.append(request)
        return SimpleNamespace(plan=ExecutionPlan.model_validate({
            "title": "Interview preparation", "intent": request.request,
            "summary": "Prepare interview material.", "language": request.language,
            "missing_information": self.missing, "actions": self.actions,
        }))


class WorkflowEndToEndTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "artifacts"
        self.root.mkdir()
        self.engine = create_engine(
            f"sqlite:///{(Path(temp.name) / 'test.db').as_posix()}",
            connect_args={"check_same_thread": False},
        )
        self.addCleanup(self.engine.dispose)

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, record):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.factory() as db:
            owner = User(email="owner@example.invalid", full_name="Test owner")
            other = User(email="other@example.invalid", full_name="Other test owner")
            db.add_all([owner, other])
            db.flush()
            self.owner_id, self.other_id = owner.id, other.id
            seed_google_connection(db, self.owner_id)
            db.commit()

        self.token = "a" * 64
        self.headers = {"Authorization": f"Bearer {self.token}"}
        environment = patch.dict(os.environ, {
            "KARYA_DEV_API_TOKEN": self.token, "KARYA_DEV_USER_ID": self.owner_id,
        })
        environment.start()
        self.addCleanup(environment.stop)
        config = patch("backend.app.core.config.get_settings",
                       return_value=SimpleNamespace(APP_ENV="development"))
        config.start()
        self.addCleanup(config.stop)

        self.planner = FakePlanner()
        self.calls = []
        self.bad_checksum = False
        self.email_calls = []
        # Use an isolated registry; never mutate the application's default tools.
        registry = ToolRegistry([
            replace(item, implemented=True)
            if item.action_type in {ActionType.GENERATE_DOCUMENT, ActionType.PREPARE_EMAIL}
            else item
            for item in tool_registry.list_tools()
        ])
        dispatcher = ToolDispatcher(registry, {
            ActionType.GENERATE_DOCUMENT: self.generate_test_artifact,
            ActionType.PREPARE_EMAIL: self.unexpected_email_handler,
        })
        service = WorkflowService(registry=registry, planner=self.planner)
        executor = WorkflowExecutor(artifact_root=self.root, dispatcher=dispatcher)

        def db_dependency():
            with self.factory() as db:
                try:
                    yield db
                except Exception:
                    db.rollback()
                    raise

        app = create_app()
        # All application database and execution dependencies are redirected.
        app.dependency_overrides[get_db] = db_dependency
        app.dependency_overrides[get_workflow_service] = lambda: service
        app.dependency_overrides[get_session_factory] = lambda: self.factory
        app.dependency_overrides[get_executor] = lambda: executor
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.prefix = "/api/v1/workflows"

    def generate_test_artifact(self, context, parameters):
        self.calls.append(context.action_id)
        filename = context.action_id + ".txt"
        content = ("Synthetic test notes: " + parameters.topic).encode("utf-8")
        (self.root / filename).write_bytes(content)
        with self.factory() as db:
            artifact = Artifact(
                action_id=context.action_id, artifact_type="document",
                filename=filename, storage_path=filename, mime_type="text/plain",
                file_size=len(content),
                checksum_sha256=("0" * 64 if self.bad_checksum else hashlib.sha256(content).hexdigest()),
            )
            db.add(artifact)
            db.commit()
            return ToolExecutionResult(
                success=True, message="Synthetic artifact generated.", artifact_ids=[artifact.id],
            )

    def unexpected_email_handler(self, context, parameters):
        self.email_calls.append(context.action_id)
        return ToolExecutionResult(success=False, message="Test handler unexpectedly reached.",
                                   error_code="UNEXPECTED_TEST_HANDLER")

    def create(self, request="Prepare Python interview notes."):
        result = self.client.post(self.prefix, headers=self.headers, json={"request": request})
        self.assertEqual(result.status_code, 201, result.text)
        return result.json()["id"]

    def detail(self, workflow_id):
        result = self.client.get(f"{self.prefix}/{workflow_id}", headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def step(self, workflow_id):
        result = self.client.post(f"{self.prefix}/{workflow_id}/run-next", headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def approval_url(self, workflow_id):
        aid = self.detail(workflow_id)["actions"][1]["id"]
        return f"{self.prefix}/{workflow_id}/actions/{aid}"

    def preview(self, workflow_id):
        return self.client.post(self.approval_url(workflow_id) + "/approval-preview",
                                headers=self.headers)

    def decide(self, workflow_id, digest, decision="approve"):
        return self.client.post(
            self.approval_url(workflow_id) + "/approval",
            headers=self.headers, json={"decision": decision, "payload_hash": digest},
        )

    def test_complete_lifecycle_and_repeat_execution(self):
        wid = self.create()
        initial = self.detail(wid)
        first_id, second_id = [a["id"] for a in initial["actions"]]
        self.assertEqual(initial["actions"][1]["depends_on"], [first_id])
        self.assertEqual(initial["artifacts"], [])
        self.assertEqual(self.calls, [])
        first = self.step(wid)
        self.assertEqual(first["status"], "ready")
        self.assertEqual(first["completed_actions"], 1)
        self.assertEqual(self.calls, [first_id])
        second = self.step(wid)
        self.assertEqual(second["status"], "completed")
        completed = self.detail(wid)
        self.assertEqual(completed["completed_actions"], 2)
        self.assertEqual(len(completed["artifacts"]), 2)
        self.assertEqual([a["attempt_count"] for a in completed["actions"]], [1, 1])
        self.assertEqual([a["is_first_move"] for a in completed["actions"]], [True, False])
        for artifact in completed["artifacts"]:
            self.assertNotIn("storage_path", artifact)
            data = (self.root / artifact["filename"]).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), artifact["checksum_sha256"])
        self.assertEqual(self.step(wid)["status"], "completed")
        self.assertEqual(self.calls, [first_id, second_id])
        self.assertEqual(len(self.planner.calls), 1)
        with self.factory() as db:
            logs = list(db.scalars(select(ExecutionLog).where(ExecutionLog.workflow_id == wid)))
            self.assertEqual(sum(log.event_type == "action_completed" for log in logs), 2)

    def test_invalid_artifact_is_not_published_and_dependency_is_skipped(self):
        self.bad_checksum = True
        wid = self.create()
        result = self.step(wid)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["action"]["result"]["error_code"], "ARTIFACT_VERIFICATION_FAILED")
        body = self.detail(wid)
        self.assertEqual([a["status"] for a in body["actions"]], ["failed", "skipped"])
        self.assertEqual(body["artifacts"], [])
        self.step(wid)
        self.assertEqual(len(self.calls), 1)

    def test_firstmove_can_finish_while_clarification_is_pending(self):
        self.planner.actions = [document()]
        self.planner.missing = ["Please provide the recipient address."]
        wid = self.create("Prepare Python notes and email my friend.")
        self.assertEqual(self.detail(wid)["status"], "needs_input")
        result = self.step(wid)
        self.assertEqual(result["status"], "needs_input")
        self.assertEqual(result["completed_actions"], 1)
        body = self.detail(wid)
        self.assertTrue(body["missing_information"])
        self.assertEqual(len(body["artifacts"]), 1)

    def test_dependency_approval_and_external_execution_gate(self):
        self.planner.actions = [document(), email()]
        wid = self.create("Prepare notes and send them to friend@example.invalid.")
        self.assertEqual(self.preview(wid).status_code, 409)
        self.step(wid)
        artifact_id = self.detail(wid)["artifacts"][0]["id"]
        preview = self.preview(wid)
        self.assertEqual(preview.status_code, 200, preview.text)
        payload = preview.json()
        self.assertEqual(payload["parameters"]["attachment_artifact_ids"], [artifact_id])
        self.assertEqual(payload["attachment_details"][0]["id"], artifact_id)
        self.assertEqual(self.decide(wid, payload["payload_hash"]).status_code, 200)
        again = self.step(wid)
        self.assertIsNone(again["action"])
        body = self.detail(wid)
        self.assertEqual(body["actions"][1]["status"], "approved")
        self.assertEqual(body["actions"][1]["attempt_count"], 0)
        self.assertEqual(body["completed_actions"], 1)

    def test_reject_external_step_preserves_completed_local_work(self):
        self.planner.actions = [document(), email()]
        wid = self.create("Prepare notes and send them to friend@example.invalid.")
        self.step(wid)
        preview = self.preview(wid)
        self.assertEqual(preview.status_code, 200, preview.text)
        result = self.decide(wid, preview.json()["payload_hash"], "reject")
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.step(wid)["status"], "partially_completed")
        body = self.detail(wid)
        self.assertEqual(body["actions"][1]["status"], "rejected")
        self.assertEqual(len(body["artifacts"]), 1)
        self.assertEqual(len(self.calls), 1)

    def test_local_email_with_attachment_remains_disabled(self):
        self.planner.actions = [document(), email("prepare_email")]
        wid = self.create("Prepare notes and an email draft for friend@example.invalid. Do not send.")
        self.step(wid)
        self.assertIsNone(self.step(wid)["action"])
        self.assertEqual(self.email_calls, [])
        self.assertEqual(self.detail(wid)["actions"][1]["attempt_count"], 0)

    def test_other_owner_cannot_read_completed_artifacts(self):
        self.planner.actions = [document()]
        wid = self.create()
        self.step(wid)
        with patch.dict(os.environ, {"KARYA_DEV_USER_ID": self.other_id}):
            response = self.client.get(f"{self.prefix}/{wid}", headers=self.headers)
            self.assertEqual(response.status_code, 404)
            response = self.client.post(f"{self.prefix}/{wid}/run-next", headers=self.headers)
            self.assertEqual(response.status_code, 404)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.detail(wid)["artifacts"]), 1)
