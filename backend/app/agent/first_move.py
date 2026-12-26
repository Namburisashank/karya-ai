
from collections.abc import Sequence

from ..core.enums import (
    ActionStatus,
    Language,
    RiskLevel,
    WorkflowStatus,
)
from ..core.exceptions import KaryaError
from ..models.action import Action
from ..models.workflow import Workflow
from ..schemas.first_move import (
    FirstMoveDecision,
    FirstMoveReason,
    FirstMoveSkippedAction,
    FirstMoveSkipReason,
)
from ..tools.registry import ToolRegistry, tool_registry


class FirstMoveEngine:

    ELIGIBLE_WORKFLOW_STATUSES = frozenset({
        WorkflowStatus.READY.value,
        WorkflowStatus.NEEDS_INPUT.value,
        WorkflowStatus.AWAITING_APPROVAL.value,
    })

    ELIGIBLE_ACTION_STATUSES = frozenset({
        ActionStatus.PENDING.value,
        ActionStatus.READY.value,
    })

    def __init__(
        self,
        registry: ToolRegistry | None = None,
    ):

        self.registry = (
            registry
            if registry is not None
            else tool_registry
        )

    def select(
        self,
        workflow: Workflow,
        actions: Sequence[Action],
    ) -> FirstMoveDecision:

        if (
            workflow.status
            not in self.ELIGIBLE_WORKFLOW_STATUSES
        ):

            return self._no_selection(
                workflow.id,
                FirstMoveReason.WORKFLOW_NOT_ELIGIBLE,
                "Workflow is not eligible for FirstMove.",
            )

        if not actions:

            return self._no_selection(
                workflow.id,
                FirstMoveReason.NO_ACTIONS,
                "No actions are available.",
            )

        action_ids = [
            action.id for action in actions
        ]

        sequence_numbers = [
            action.sequence_number
            for action in actions
        ]

        if (
            any(
                not action.id
                or action.workflow_id != workflow.id
                or action.sequence_number < 1
                for action in actions
            )
            or len(action_ids) != len(set(action_ids))
            or len(sequence_numbers)
            != len(set(sequence_numbers))
        ):

            return self._no_selection(
                workflow.id,
                FirstMoveReason.NO_ELIGIBLE_ACTION,
                "Invalid workflow action collection.",
            )

        if any(
            action.is_first_move
            or action.attempt_count > 0
            or action.started_at is not None
            or action.status in {
                ActionStatus.RUNNING.value,
                ActionStatus.COMPLETED.value,
                ActionStatus.FAILED.value,
            }
            for action in actions
        ):

            return self._no_selection(
                workflow.id,
                FirstMoveReason.FIRST_MOVE_ALREADY_STARTED,
                "Workflow execution has already started.",
            )

        try:

            language = Language(workflow.language)

        except (ValueError, TypeError):

            return self._no_selection(
                workflow.id,
                FirstMoveReason.WORKFLOW_NOT_ELIGIBLE,
                "Workflow language is invalid.",
            )

        action_map = {
            action.id: action
            for action in actions
        }

        skipped_actions = []

        for action in sorted(
            actions,
            key=lambda item: item.sequence_number,
        ):

            reason = self._check_eligibility(
                action,
                action_map,
            )

            if reason is not None:

                skipped_actions.append(
                    FirstMoveSkippedAction(
                        action_id=action.id,
                        sequence_number=action.sequence_number,
                        reason=reason,
                    )
                )

                continue

            try:

                parameters = self.registry.validate_parameters(
                    action.action_type,
                    action.parameters,
                    workflow_language=language,
                )

            except KaryaError:

                skipped_actions.append(
                    FirstMoveSkippedAction(
                        action_id=action.id,
                        sequence_number=action.sequence_number,
                        reason=(
                            FirstMoveSkipReason.INVALID_PARAMETERS
                        ),
                    )
                )

                continue

            return FirstMoveDecision(
                selected=True,
                workflow_id=workflow.id,
                action_id=action.id,
                sequence_number=action.sequence_number,
                action_type=action.action_type,
                reason=FirstMoveReason.SELECTED,
                message="A safe FirstMove action is available.",
                normalized_parameters=parameters.model_dump(
                    mode="json"
                ),
                skipped_actions=skipped_actions,
            )

        return self._no_selection(
            workflow.id,
            FirstMoveReason.NO_ELIGIBLE_ACTION,
            "No safe FirstMove action is currently available.",
            skipped_actions,
        )

    def _check_eligibility(
        self,
        action: Action,
        action_map: dict[str, Action],
    ) -> FirstMoveSkipReason | None:

        if (
            action.status
            not in self.ELIGIBLE_ACTION_STATUSES
        ):

            return FirstMoveSkipReason.INVALID_STATUS

        if (
            action.attempt_count != 0
            or action.started_at is not None
            or action.completed_at is not None
            or action.result is not None
        ):

            return FirstMoveSkipReason.ALREADY_ATTEMPTED

        try:

            definition = self.registry.get(
                action.action_type
            )

        except KaryaError:

            return FirstMoveSkipReason.UNSUPPORTED_TOOL

        if (
            definition.requires_approval
            or action.requires_approval is not False
            or definition.external_side_effect
        ):

            return FirstMoveSkipReason.APPROVAL_REQUIRED

        if (
            definition.risk_level != RiskLevel.LOW
            or action.risk_level != RiskLevel.LOW.value
        ):

            return FirstMoveSkipReason.UNSAFE_RISK_LEVEL

        if definition.requires_connection:

            return FirstMoveSkipReason.CONNECTION_REQUIRED

        if not definition.implemented:

            return FirstMoveSkipReason.TOOL_NOT_IMPLEMENTED

        dependencies = action.depends_on

        if (
            not isinstance(dependencies, list)
            or not all(
                isinstance(item, str) and item
                for item in dependencies
            )
        ):

            return FirstMoveSkipReason.INVALID_DEPENDENCY

        if len(dependencies) != len(set(dependencies)):

            return FirstMoveSkipReason.INVALID_DEPENDENCY

        for dependency_id in dependencies:

            dependency = action_map.get(
                dependency_id
            )

            if (
                dependency is None
                or dependency.workflow_id != action.workflow_id
                or dependency.sequence_number
                >= action.sequence_number
            ):

                return FirstMoveSkipReason.INVALID_DEPENDENCY

            if (
                dependency.status
                != ActionStatus.COMPLETED.value
            ):

                return (
                    FirstMoveSkipReason.DEPENDENCY_NOT_COMPLETED
                )

        return None

    @staticmethod
    def _no_selection(
        workflow_id: str,
        reason: FirstMoveReason,
        message: str,
        skipped_actions: list[
            FirstMoveSkippedAction
        ] | None = None,
    ) -> FirstMoveDecision:

        return FirstMoveDecision(
            selected=False,
            workflow_id=workflow_id,
            reason=reason,
            message=message,
            skipped_actions=skipped_actions or [],
        )


first_move_engine = FirstMoveEngine()
