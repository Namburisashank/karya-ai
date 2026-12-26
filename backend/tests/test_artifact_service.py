"""Isolated DB and storage tests, no external actions or live provider calls."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from backend.app.core.enums import ActionType
from backend.app.core.exceptions import KaryaError
from backend.app.db.base import Base
from backend.app.models import Action, Artifact, User, Workflow
from backend.app.models.common import utc_now
from backend.app.schemas.execution import ToolExecutionResult
from backend.app.services.artifact_service import ArtifactService
from backend.app.services.workflow_executor import WorkflowExecutor
from backend.app.tools.dispatcher import ToolContext, ToolDispatcher
from backend.app.tools.registry import ToolRegistry, tool_registry


class ArtifactServiceTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "artifacts"
        self.engine = create_engine("sqlite:///:memory:")
        self.addCleanup(self.engine.dispose)

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, record):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.service = ArtifactService(artifact_root=self.root)
        self.data = b"Synthetic document content. Not a real Word file."
        with self.factory() as db:
            owner = User(email="owner@example.invalid", full_name="Owner")
            other = User(email="other@example.invalid", full_name="Other")
            db.add_all([owner, other])
            db.flush()
            workflow = Workflow(
                user_id=owner.id, title="Test notes", original_request="Generate test notes.",
                language="en-IN", status="running",
            )
            db.add(workflow)
            db.flush()
            action = Action(
                workflow_id=workflow.id, sequence_number=1, action_type="generate_document",
                title="Generate notes", description="Test document.", status="running",
                risk_level="low", requires_approval=False, parameters={"topic": "Python"},
                depends_on=[], idempotency_key=uuid4().hex * 2, attempt_count=1, started_at=utc_now(),
            )
            db.add(action)
            db.flush()
            self.other = other.id
            self.context = ToolContext(owner.id, workflow.id, action.id, action.idempotency_key)
            db.commit()

    def store(self, context=None):
        return self.service.store_document(
            self.factory, context=context or self.context, content=self.data, filename="Notes.docx",
        )

    def read(self, artifact_id, user_id=None):
        with self.factory() as db:
            return self.service.read_verified_document(
                db, user_id=user_id or self.context.user_id, artifact_id=artifact_id,
            )

    def update_action(self, **values):
        with self.factory() as db:
            action = db.get(Action, self.context.action_id)
            for key, value in values.items():
                setattr(action, key, value)
            db.commit()

    def finalize(self, artifact_id):
        # Simulates a finalized result for the isolated read tests. The final
        # integration test below uses the actual dispatcher and executor.
        self.update_action(
            status="completed", completed_at=utc_now(),
            result={"success": True, "artifact_ids": [artifact_id]},
        )

    def test_claimed_action_registers_artifact(self):
        aid = self.store()
        with self.factory() as db:
            row = db.get(Artifact, aid)
            self.assertEqual(row.action_id, self.context.action_id)
            self.assertEqual(row.artifact_type, "document")
            self.assertEqual(row.file_size, len(self.data))
            self.assertEqual(db.get(Action, self.context.action_id).status, "running")

    def test_unfinalized_artifact_not_readable(self):
        aid = self.store()
        with self.assertRaises(KaryaError) as error:
            self.read(aid)
        self.assertEqual(error.exception.status_code, 404)

    def test_finalized_owned_document_readable(self):
        aid = self.store()
        self.finalize(aid)
        verified = self.read(aid)
        self.assertEqual(verified.content, self.data)
        self.assertEqual(verified.filename, "Notes.docx")
        self.assertFalse(hasattr(verified, "storage_path"))

    def test_other_owner_cannot_store_or_read(self):
        with self.assertRaises(KaryaError):
            self.store(replace(self.context, user_id=self.other))
        aid = self.store()
        self.finalize(aid)
        with self.assertRaises(KaryaError) as error:
            self.read(aid, self.other)
        self.assertEqual(error.exception.status_code, 404)

    def test_wrong_claim_key(self):
        with self.assertRaises(KaryaError):
            self.store(replace(self.context, idempotency_key="0" * 64))
        self.assertFalse(self.root.exists())

    def test_action_not_running(self):
        self.update_action(status="pending", started_at=None, attempt_count=0)
        with self.assertRaises(KaryaError):
            self.store()

    def test_non_document_action_rejected(self):
        self.update_action(action_type="prepare_email")
        with self.assertRaises(KaryaError):
            self.store()

    def test_single_registration_per_claim(self):
        self.store()
        with self.assertRaises(KaryaError) as error:
            self.store()
        self.assertEqual(error.exception.code, "ARTIFACT_ALREADY_EXISTS")
        self.assertEqual(len(list(self.root.iterdir())), 1)

    def test_completed_but_unlisted_artifact_denied(self):
        aid = self.store()
        self.finalize(str(uuid4()))
        with self.assertRaises(KaryaError) as error:
            self.read(aid)
        self.assertEqual(error.exception.status_code, 404)

    def test_tampered_artifact_denied_after_completion(self):
        aid = self.store()
        self.finalize(aid)
        with self.factory() as db:
            path = db.get(Artifact, aid).storage_path
        (self.root / path).write_bytes(b"x" * len(self.data))
        with self.assertRaises(KaryaError) as error:
            self.read(aid)
        self.assertEqual(error.exception.code, "ARTIFACT_VERIFICATION_FAILED")

    def test_inactive_owner_denied(self):
        aid = self.store()
        self.finalize(aid)
        with self.factory() as db:
            db.get(User, self.context.user_id).is_active = False
            db.commit()
        with self.assertRaises(KaryaError):
            self.read(aid)

    def test_database_commit_failure_cleans_file(self):
        with self.factory() as db:
            with patch.object(db, "commit", side_effect=RuntimeError("synthetic database failure")):
                with self.assertRaises(RuntimeError):
                    self.service.store_document(lambda: db, context=self.context, content=self.data)
        self.assertEqual(list(self.root.iterdir()), [])
        with self.factory() as db:
            self.assertEqual(list(db.scalars(select(Artifact))), [])

    def test_real_executor_finalizes_registered_proof(self):
        self.update_action(status="pending", started_at=None, attempt_count=0)
        with self.factory() as db:
            db.get(Workflow, self.context.workflow_id).status = "ready"
            db.commit()
        registry = ToolRegistry([
            replace(tool_registry.get(ActionType.GENERATE_DOCUMENT), implemented=True)
        ])
        calls = []

        def handler(context, parameters):
            calls.append(context.action_id)
            aid = self.service.store_document(self.factory, context=context, content=self.data)
            return ToolExecutionResult(success=True, message="Synthetic artifact saved.", artifact_ids=[aid])

        executor = WorkflowExecutor(
            artifact_root=self.root,
            dispatcher=ToolDispatcher(registry, {ActionType.GENERATE_DOCUMENT: handler}),
        )
        result = executor.run_next(self.factory, user_id=self.context.user_id,
                                   workflow_id=self.context.workflow_id)
        self.assertEqual(result.status.value, "completed")
        self.assertTrue(result.action.result.success)
        aid = str(result.action.result.artifact_ids[0])
        self.assertEqual(self.read(aid).content, self.data)
        executor.run_next(self.factory, user_id=self.context.user_id, workflow_id=self.context.workflow_id)
        self.assertEqual(calls, [self.context.action_id])


    def create_email_action(self, document_id=None):
        with self.factory() as db:
            action = Action(
                workflow_id=self.context.workflow_id,
                sequence_number=2,
                action_type="prepare_email",
                title="Prepare email",
                description="Prepare a local email draft.",
                status="running",
                risk_level="low",
                requires_approval=False,
                parameters={
                    "recipient": "friend@example.invalid",
                    "subject": "Python notes",
                    "body": "Please review the attached notes.",
                },
                depends_on=[self.context.action_id] if document_id else [],
                idempotency_key=uuid4().hex * 2,
                attempt_count=1,
                started_at=utc_now(),
            )

            db.add(action)
            db.flush()

            context = ToolContext(
                self.context.user_id,
                self.context.workflow_id,
                action.id,
                action.idempotency_key,
            )

            db.commit()

        return context

    def execute_email(self, context, document_id=None):
        from backend.app.tools.email_tool import PrepareEmailTool
        from backend.app.schemas.tool_parameters import PrepareEmailParameters

        tool = PrepareEmailTool(
            session_factory=self.factory,
            artifact_root=self.root,
        )

        parameters = PrepareEmailParameters(
            recipient="friend@example.invalid",
            subject="Python notes",
            body="Please review the notes.",
            attachment_artifact_ids=[document_id] if document_id else [],
        )

        return tool.execute(context, parameters)

    def finalize_email(self, context, result):
        with self.factory() as db:
            action = db.get(Action, context.action_id)
            action.status = "completed"
            action.completed_at = utc_now()
            action.result = result.model_dump(mode="json")
            db.commit()

    def read_email(self, artifact_id, user_id=None):
        with self.factory() as db:
            return self.service.read_verified_email(
                db,
                user_id=user_id or self.context.user_id,
                artifact_id=str(artifact_id),
            )

    def test_email_without_attachment(self):
        context = self.create_email_action()
        result = self.execute_email(context)

        self.assertTrue(result.success)
        self.assertFalse(result.data["sent"])
        self.assertEqual(result.data["attachment_count"], 0)

        self.finalize_email(context, result)
        artifact = self.read_email(result.artifact_ids[0])

        self.assertEqual(artifact.mime_type, "message/rfc822")
        self.assertTrue(artifact.filename.endswith(".eml"))

    def test_email_contains_verified_document(self):
        from email import policy
        from email.parser import BytesParser

        document_id = self.store()
        self.finalize(document_id)

        context = self.create_email_action(document_id)
        result = self.execute_email(context, document_id)

        self.finalize_email(context, result)

        artifact = self.read_email(result.artifact_ids[0])
        message = BytesParser(policy=policy.default).parsebytes(
            artifact.content
        )

        attachments = list(message.iter_attachments())

        self.assertEqual(len(attachments), 1)
        self.assertEqual(
            attachments[0].get_payload(decode=True),
            self.data,
        )
        self.assertFalse(result.data["sent"])

    def test_email_rejects_tampered_document(self):
        document_id = self.store()
        self.finalize(document_id)

        with self.factory() as db:
            path = db.get(Artifact, document_id).storage_path

        (self.root / path).write_bytes(b"x" * len(self.data))

        context = self.create_email_action(document_id)

        with self.assertRaises(KaryaError) as error:
            self.execute_email(context, document_id)

        self.assertEqual(
            error.exception.code,
            "ARTIFACT_VERIFICATION_FAILED",
        )

        with self.factory() as db:
            self.assertIsNone(db.scalar(
                select(Artifact).where(
                    Artifact.action_id == context.action_id
                )
            ))

    def test_email_rejects_undeclared_attachment(self):
        document_id = self.store()
        self.finalize(document_id)

        context = self.create_email_action()

        with self.assertRaises(KaryaError):
            self.execute_email(context, document_id)

    def test_email_rejects_unfinished_document(self):
        document_id = self.store()
        context = self.create_email_action(document_id)

        with self.assertRaises(KaryaError):
            self.execute_email(context, document_id)

    def test_email_other_owner_cannot_execute(self):
        context = self.create_email_action()

        with self.assertRaises(KaryaError):
            self.execute_email(
                replace(context, user_id=self.other)
            )

    def test_email_unfinalized_artifact_not_readable(self):
        context = self.create_email_action()
        result = self.execute_email(context)

        with self.assertRaises(KaryaError) as error:
            self.read_email(result.artifact_ids[0])

        self.assertEqual(error.exception.status_code, 404)

    def test_email_other_owner_cannot_read(self):
        context = self.create_email_action()
        result = self.execute_email(context)

        self.finalize_email(context, result)

        with self.assertRaises(KaryaError) as error:
            self.read_email(result.artifact_ids[0], self.other)

        self.assertEqual(error.exception.status_code, 404)

    def test_email_tampered_artifact_not_readable(self):
        context = self.create_email_action()
        result = self.execute_email(context)

        self.finalize_email(context, result)

        artifact_id = str(result.artifact_ids[0])

        with self.factory() as db:
            artifact = db.get(Artifact, artifact_id)
            path = artifact.storage_path
            size = artifact.file_size

        (self.root / path).write_bytes(b"x" * size)

        with self.assertRaises(KaryaError) as error:
            self.read_email(artifact_id)

        self.assertEqual(
            error.exception.code,
            "ARTIFACT_VERIFICATION_FAILED",
        )

    def test_email_duplicate_artifact_registration_rejected(self):
        context = self.create_email_action()
        self.execute_email(context)

        with self.assertRaises(KaryaError) as error:
            self.execute_email(context)

        self.assertEqual(
            error.exception.code,
            "ARTIFACT_ALREADY_EXISTS",
        )
