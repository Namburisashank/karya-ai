"""HTTP regression tests. Private SQLite, synthetic plans, zero external calls."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.router import api_router
from backend.app.api.workflows import get_db, get_executor, get_session_factory, get_workflow_service
from backend.app.db.base import Base
from backend.tests.google_test_helpers import seed_google_connection
from backend.app.models import Action, User, Workflow
from backend.app.schemas.planner import ExecutionPlan
from backend.app.services.workflow_executor import WorkflowExecutor
from backend.app.services.workflow_service import WorkflowService
from backend.app.tools.dispatcher import ToolDispatcher


REQUEST = "Prepare Python notes for my interview."
PREFIX = "/api/v1/workflows"


class FakePlanner:
    def __init__(self):
        self.calls = []

    def plan(self, request):
        self.calls.append(request)
        return SimpleNamespace(plan=ExecutionPlan.model_validate({
            "title": "Python notes", "intent": REQUEST, "summary": "Prepare notes.",
            "language": request.language,
            "actions": [{
                "sequence_number": 1, "action_type": "generate_document",
                "title": "Generate notes", "description": "Create Python notes.",
                "parameters": {"topic": "Python"}, "depends_on": [],
            }],
        }))


class WorkflowAPITests(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:", poolclass=StaticPool,
            connect_args={"check_same_thread": False},
        )
        @event.listens_for(self.engine, "connect")
        def foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.factory() as db:
            owner = User(email="owner@example.invalid", full_name="Owner")
            other = User(email="other@example.invalid", full_name="Other")
            db.add_all([owner, other])
            db.flush()
            self.owner_id, self.other_id = owner.id, other.id
            seed_google_connection(db, self.owner_id)
            db.commit()

        self.token = "a" * 64
        self.headers = {"Authorization": "Bearer " + self.token}
        self.env = patch.dict(os.environ, {
            "KARYA_DEV_API_TOKEN": self.token, "KARYA_DEV_USER_ID": self.owner_id,
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        settings = patch("backend.app.core.config.get_settings", return_value=SimpleNamespace(APP_ENV="development", APP_NAME="Karya AI", APP_VERSION="0.1.0"))
        settings.start()
        self.addCleanup(settings.stop)

        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.engine.dispose)
        self.planner = FakePlanner()
        service = WorkflowService(planner=self.planner)
        executor = WorkflowExecutor(artifact_root=Path(self.temp.name), dispatcher=ToolDispatcher())

        def db_dependency():
            with self.factory() as db:
                try:
                    yield db
                except Exception:
                    db.rollback()
                    raise

        app = FastAPI()
        app.include_router(api_router, prefix="/api/v1")
        app.dependency_overrides[get_db] = db_dependency
        app.dependency_overrides[get_workflow_service] = lambda: service
        app.dependency_overrides[get_session_factory] = lambda: self.factory
        app.dependency_overrides[get_executor] = lambda: executor
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def create(self):
        response = self.client.post(PREFIX, json={"request": REQUEST}, headers=self.headers)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def seed(self, owner_id=None):
        with self.factory() as db:
            workflow = Workflow(
                user_id=owner_id or self.owner_id, title="Email notes",
                original_request="Send notes to friend@example.com.",
                language="en-IN", status="ready",
            )
            db.add(workflow)
            db.flush()
            action = Action(
                workflow_id=workflow.id, sequence_number=1, action_type="send_email",
                title="Send notes", description="Send notes to friend.", status="pending",
                risk_level="high", requires_approval=True,
                parameters={"recipient": "friend@example.com", "subject": "Notes", "body": "Notes."},
                depends_on=[], idempotency_key=uuid4().hex + uuid4().hex,
            )
            db.add(action)
            db.flush()
            ids = workflow.id, action.id
            db.commit()
            return ids

    def test_create_persists_only_plan(self):
        item = self.create()
        self.assertEqual(item["status"], "ready")
        self.assertEqual(len(self.planner.calls), 1)
        with self.factory() as db:
            workflow = db.get(Workflow, item["id"])
            self.assertEqual(workflow.user_id, self.owner_id)
            action = db.scalar(select(Action).where(Action.workflow_id == workflow.id))
            self.assertEqual(action.attempt_count, 0)
            self.assertIsNone(action.result)

    def test_create_requires_authentication(self):
        response = self.client.post(PREFIX, json={"request": REQUEST})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.planner.calls, [])

    def test_client_cannot_set_user_or_status(self):
        response = self.client.post(PREFIX, headers=self.headers, json={
            "request": REQUEST, "user_id": self.other_id, "status": "completed",
        })
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.planner.calls, [])

    def test_list_is_owner_scoped_and_paginated(self):
        self.create()
        self.create()
        self.seed(self.other_id)
        result = self.client.get(PREFIX + "?limit=1&offset=1", headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["total"], 2)
        self.assertEqual(len(result.json()["items"]), 1)
        self.assertEqual(result.json()["offset"], 1)

    def test_invalid_pagination(self):
        self.assertEqual(self.client.get(PREFIX + "?limit=101", headers=self.headers).status_code, 422)

    def test_detail_hides_internal_fields(self):
        item = self.create()
        result = self.client.get(PREFIX + "/" + item["id"], headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.headers["cache-control"], "no-store")
        body = result.json()
        self.assertEqual(body["total_actions"], 1)
        self.assertEqual(body["completed_actions"], 0)
        self.assertNotIn("user_id", body)
        self.assertNotIn("idempotency_key", body["actions"][0])
        self.assertNotIn("approval_payload_hash", body["actions"][0])
        self.assertEqual(body["artifacts"], [])
        self.assertEqual(body["execution_logs"][0]["event_type"], "workflow_planned")

    def test_other_owner_cannot_access_or_execute(self):
        workflow_id, action_id = self.seed(self.other_id)
        base = f"{PREFIX}/{workflow_id}"
        self.assertEqual(self.client.get(base, headers=self.headers).status_code, 404)
        self.assertEqual(self.client.post(base + "/run-next", headers=self.headers).status_code, 404)
        self.assertEqual(self.client.post(
            f"{base}/actions/{action_id}/approval-preview", headers=self.headers,
        ).status_code, 404)
        self.assertEqual(self.client.post(
            f"{base}/actions/{action_id}/approval", headers=self.headers,
            json={"decision": "approve", "payload_hash": "a" * 64},
        ).status_code, 404)

    def test_inactive_user_denied_before_planning(self):
        with self.factory() as db:
            db.get(User, self.owner_id).is_active = False
            db.commit()
        self.assertEqual(self.client.get(PREFIX, headers=self.headers).status_code, 404)
        self.assertEqual(self.client.post(PREFIX, headers=self.headers, json={"request": REQUEST}).status_code, 404)
        self.assertEqual(self.planner.calls, [])

    def test_approval_preview_and_decision_persist(self):
        workflow_id, action_id = self.seed()
        base = f"{PREFIX}/{workflow_id}/actions/{action_id}"
        preview = self.client.post(base + "/approval-preview", headers=self.headers)
        self.assertEqual(preview.status_code, 200, preview.text)
        digest = preview.json()["payload_hash"]
        response = self.client.post(base + "/approval", headers=self.headers, json={
            "decision": "approve", "payload_hash": digest,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "approved")
        with self.factory() as db:
            action = db.get(Action, action_id)
            self.assertEqual(action.approved_by_user_id, self.owner_id)
            self.assertEqual(action.attempt_count, 0)
            self.assertIsNone(action.result)

    def test_invalid_hash_does_not_approve(self):
        workflow_id, action_id = self.seed()
        base = f"{PREFIX}/{workflow_id}/actions/{action_id}"
        self.assertEqual(self.client.post(base + "/approval-preview", headers=self.headers).status_code, 200)
        response = self.client.post(base + "/approval", headers=self.headers, json={
            "decision": "approve", "payload_hash": "0" * 64,
        })
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"]["code"], "APPROVAL_PAYLOAD_MISMATCH")
        with self.factory() as db:
            self.assertEqual(db.get(Action, action_id).status, "awaiting_approval")

    def test_run_next_cannot_inject_tool_result(self):
        item = self.create()
        response = self.client.post(f"{PREFIX}/{item['id']}/run-next", headers=self.headers, json={
            "result": {"success": True}, "action_type": "send_email",
        })
        self.assertEqual(response.status_code, 422)

    def test_run_next_no_handler_does_not_claim_completion(self):
        item = self.create()
        response = self.client.post(f"{PREFIX}/{item['id']}/run-next", headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["completed_actions"], 0)
        self.assertIsNone(response.json()["action"])
        with self.factory() as db:
            action = db.scalar(select(Action).where(Action.workflow_id == item["id"]))
            self.assertEqual(action.attempt_count, 0)

    def test_approved_external_action_still_does_not_execute(self):
        workflow_id, action_id = self.seed()
        base = f"{PREFIX}/{workflow_id}/actions/{action_id}"
        preview = self.client.post(base + "/approval-preview", headers=self.headers)
        self.assertEqual(preview.status_code, 200, preview.text)
        response = self.client.post(base + "/approval", headers=self.headers, json={
            "decision": "approve", "payload_hash": preview.json()["payload_hash"],
        })
        self.assertEqual(response.status_code, 200)
        result = self.client.post(f"{PREFIX}/{workflow_id}/run-next", headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["completed_actions"], 0)
        with self.factory() as db:
            self.assertEqual(db.get(Action, action_id).attempt_count, 0)

    def test_health_remains_public(self):
        response = self.client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "healthy")
