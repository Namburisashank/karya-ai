"""Pure dependency tests: no database, provider, or external tool calls."""
from dataclasses import dataclass, field
import unittest
from uuid import uuid4

from backend.app.agent.action_dependencies import (
    DependencyState,
    build_dependency_map,
    check_dependencies,
    normalize_planned_parameters,
    resolve_execution_parameters,
)
from backend.app.core.enums import ActionType, Language
from backend.app.core.exceptions import KaryaError
from backend.app.schemas.planner import ExecutionPlan


def sample_plan(*, language="en-IN", email_parameters=None, dependencies=None):
    return ExecutionPlan.model_validate({
        "title": "Python preparation",
        "intent": "Prepare notes and a draft.",
        "language": language,
        "summary": "Prepare notes and a draft for review.",
        "actions": [
            {
                "sequence_number": 1,
                "action_type": "generate_document",
                "title": "Generate notes",
                "description": "Prepare Python notes.",
                "parameters": {"topics": ["Python", "OOP"]},
                "depends_on": [],
            },
            {
                "sequence_number": 2,
                "action_type": "prepare_email",
                "title": "Prepare draft",
                "description": "Prepare an email without sending.",
                "parameters": (
                    email_parameters if email_parameters is not None else {
                        "recipient": "friend@example.com",
                        "subject": "Notes",
                        "body": "Please find the notes attached.",
                        "attachment_reference": "Python notes",
                    }
                ),
                "depends_on": [1] if dependencies is None else dependencies,
            },
        ],
    })


@dataclass
class ActionRecord:
    id: str
    sequence_number: int
    workflow_id: str = "workflow-1"
    action_type: str = "generate_document"
    status: str = "pending"
    depends_on: list[str] = field(default_factory=list)
    parameters: dict = field(default_factory=lambda: {"topic": "Python"})
    result: dict | None = None


@dataclass
class ArtifactRecord:
    id: str
    action_id: str
    artifact_type: str = "document"


class DependencyTests(unittest.TestCase):
    def setUp(self):
        self.doc = ActionRecord("doc", 1)
        self.email = ActionRecord(
            "email", 2,
            action_type="prepare_email",
            depends_on=["doc"],
            parameters=normalize_planned_parameters(
                sample_plan().actions[1], sample_plan()
            ),
        )
        self.actions = [self.doc, self.email]

    def test_sequence_mapping(self):
        self.assertEqual(
            build_dependency_map(sample_plan(), {1: "doc", 2: "email"}),
            {1: [], 2: ["doc"]},
        )

    def test_mapping_rejects_missing_id(self):
        with self.assertRaises(ValueError):
            build_dependency_map(sample_plan(), {1: "doc"})

    def test_mapping_rejects_duplicate_id(self):
        with self.assertRaises(ValueError):
            build_dependency_map(sample_plan(), {1: "doc", 2: "doc"})

    def test_independent_action_ready(self):
        self.assertEqual(check_dependencies(self.doc, self.actions), DependencyState.READY)

    def test_pending_dependency_waits(self):
        self.assertEqual(check_dependencies(self.email, self.actions), DependencyState.WAITING)

    def test_completed_dependency_ready(self):
        self.doc.status = "completed"
        self.assertEqual(check_dependencies(self.email, self.actions), DependencyState.READY)

    def test_failed_dependencies(self):
        for status in ("failed", "rejected", "cancelled", "skipped"):
            with self.subTest(status=status):
                self.doc.status = status
                self.assertEqual(
                    check_dependencies(self.email, self.actions), DependencyState.FAILED
                )

    def test_unknown_dependency_status_invalid(self):
        self.doc.status = "bad_status"
        self.assertEqual(check_dependencies(self.email, self.actions), DependencyState.INVALID)

    def test_missing_dependency_invalid(self):
        self.assertEqual(check_dependencies(self.email, [self.email]), DependencyState.INVALID)

    def test_cross_workflow_dependency_invalid(self):
        self.doc.workflow_id = "different"
        self.assertEqual(check_dependencies(self.email, self.actions), DependencyState.INVALID)

    def test_self_and_forward_dependencies_invalid(self):
        self.email.depends_on = ["email"]
        self.assertEqual(check_dependencies(self.email, self.actions), DependencyState.INVALID)
        self.doc.depends_on = ["email"]
        self.assertEqual(check_dependencies(self.doc, self.actions), DependencyState.INVALID)

    def test_duplicate_dependency_invalid(self):
        self.email.depends_on = ["doc", "doc"]
        self.assertEqual(check_dependencies(self.email, self.actions), DependencyState.INVALID)

    def test_duplicate_action_id_invalid(self):
        extra = ActionRecord("doc", 3)
        self.assertEqual(
            check_dependencies(self.email, self.actions + [extra]), DependencyState.INVALID
        )

    def test_duplicate_sequence_invalid(self):
        extra = ActionRecord("other", 1)
        self.assertEqual(
            check_dependencies(self.email, self.actions + [extra]), DependencyState.INVALID
        )

    def test_document_normalizes_workflow_language(self):
        plan = sample_plan(language="te-IN")
        params = normalize_planned_parameters(plan.actions[0], plan)
        self.assertEqual(params["language"], "te-IN")
        self.assertEqual(params["topic"], "Python, OOP")

    def test_deferred_reference_preserved(self):
        plan = sample_plan()
        params = normalize_planned_parameters(plan.actions[1], plan)
        self.assertEqual(params["attachment_reference"], "Python notes")
        self.assertEqual(params["attachment_artifact_ids"], [])

    def test_model_supplied_artifact_uuid_rejected(self):
        plan = sample_plan()
        plan.actions[1].parameters["attachment_artifact_ids"] = [str(uuid4())]
        with self.assertRaises(KaryaError) as caught:
            normalize_planned_parameters(plan.actions[1], plan)
        self.assertEqual(caught.exception.code, "INVALID_ATTACHMENT_REFERENCE")

    def test_reference_without_dependency_rejected(self):
        plan = sample_plan(dependencies=[])
        with self.assertRaises(KaryaError):
            normalize_planned_parameters(plan.actions[1], plan)

    def test_ambiguous_document_dependencies_rejected(self):
        plan = sample_plan()
        payload = plan.model_dump(mode="json")
        email = payload["actions"].pop()
        payload["actions"].append({
            **payload["actions"][0], "sequence_number": 2
        })
        payload["actions"].append({
            **email, "sequence_number": 3, "depends_on": [1, 2]
        })
        plan = ExecutionPlan.model_validate(payload)
        with self.assertRaises(KaryaError):
            normalize_planned_parameters(plan.actions[2], plan)

    def test_unknown_parameter_rejected(self):
        plan = sample_plan()
        plan.actions[0].parameters["file_path"] = "../private"
        with self.assertRaises(KaryaError):
            normalize_planned_parameters(plan.actions[0], plan)

    def test_resolve_waits_for_dependency(self):
        with self.assertRaises(KaryaError) as caught:
            resolve_execution_parameters(
                self.email, self.actions, [], workflow_language=Language.ENGLISH,
            )
        self.assertEqual(caught.exception.code, "DEPENDENCIES_NOT_READY")

    def complete_document(self):
        artifact = ArtifactRecord(str(uuid4()), self.doc.id)
        self.doc.status = "completed"
        self.doc.result = {"success": True, "artifact_ids": [artifact.id]}
        return artifact

    def test_resolve_uses_actual_recorded_artifact(self):
        artifact = self.complete_document()
        params = resolve_execution_parameters(
            self.email, self.actions, [artifact], workflow_language=Language.ENGLISH,
        )
        self.assertEqual([str(value) for value in params.attachment_artifact_ids], [artifact.id])
        self.assertNotIn("attachment_reference", params.model_dump())
        self.assertIn("attachment_reference", self.email.parameters)

    def test_missing_artifact_rejected(self):
        self.complete_document()
        with self.assertRaises(KaryaError):
            resolve_execution_parameters(
                self.email, self.actions, [], workflow_language=Language.ENGLISH,
            )

    def test_wrong_source_artifact_rejected(self):
        artifact = self.complete_document()
        artifact.action_id = "another-action"
        with self.assertRaises(KaryaError):
            resolve_execution_parameters(
                self.email, self.actions, [artifact], workflow_language=Language.ENGLISH,
            )

    def test_wrong_artifact_type_rejected(self):
        artifact = self.complete_document()
        artifact.artifact_type = "audio"
        with self.assertRaises(KaryaError):
            resolve_execution_parameters(
                self.email, self.actions, [artifact], workflow_language=Language.ENGLISH,
            )

    def test_unrecorded_artifact_rejected(self):
        artifact = self.complete_document()
        self.doc.result["artifact_ids"] = [str(uuid4())]
        with self.assertRaises(KaryaError):
            resolve_execution_parameters(
                self.email, self.actions, [artifact], workflow_language=Language.ENGLISH,
            )

    def test_failed_source_result_rejected(self):
        artifact = self.complete_document()
        self.doc.result["success"] = False
        with self.assertRaises(KaryaError):
            resolve_execution_parameters(
                self.email, self.actions, [artifact], workflow_language=Language.ENGLISH,
            )

    def test_multiple_artifacts_rejected(self):
        artifact = self.complete_document()
        other = ArtifactRecord(str(uuid4()), self.doc.id)
        with self.assertRaises(KaryaError):
            resolve_execution_parameters(
                self.email, self.actions, [artifact, other], workflow_language=Language.ENGLISH,
            )

    def test_normalized_document_needs_no_artifact(self):
        result = resolve_execution_parameters(
            self.doc, self.actions, [], workflow_language=Language.HINDI,
        )
        self.assertEqual(result.language, Language.HINDI)

    def test_direct_untrusted_uuid_rejected_at_resolution(self):
        artifact = self.complete_document()
        self.email.parameters["attachment_artifact_ids"] = [artifact.id]
        with self.assertRaises(KaryaError):
            resolve_execution_parameters(
                self.email, self.actions, [artifact], workflow_language=Language.ENGLISH,
            )
