
from typing import Any

from pydantic import Field, model_validator

from ..core.enums import ActionType, Language
from .common import RequestSchema


class PlannedAction(RequestSchema):

    sequence_number: int = Field(
        ge=1,
        le=10,
    )

    action_type: ActionType

    title: str = Field(
        min_length=3,
        max_length=200,
    )

    description: str = Field(
        min_length=3,
        max_length=2000,
    )

    parameters: dict[str, Any] = Field(
        default_factory=dict,
    )

    depends_on: list[int] = Field(
        default_factory=list,
        max_length=9,
    )


class ExecutionPlan(RequestSchema):

    title: str = Field(
        min_length=3,
        max_length=200,
    )

    intent: str = Field(
        min_length=3,
        max_length=2000,
    )

    language: Language = Language.ENGLISH

    summary: str = Field(
        min_length=3,
        max_length=3000,
    )

    missing_information: list[str] = Field(
        default_factory=list,
        max_length=10,
    )

    actions: list[PlannedAction] = Field(
        default_factory=list,
        max_length=10,
    )

    @model_validator(mode="after")
    def validate_execution_plan(self):

        if not self.actions:

            if not self.missing_information:
                raise ValueError(
                    "A plan must contain actions "
                    "or missing information."
                )

            return self

        sequence_numbers = [
            action.sequence_number
            for action in self.actions
        ]

        if len(sequence_numbers) != len(
            set(sequence_numbers)
        ):
            raise ValueError(
                "Duplicate action sequence numbers."
            )

        expected_sequence = list(
            range(1, len(self.actions) + 1)
        )

        if sequence_numbers != expected_sequence:
            raise ValueError(
                "Actions must be ordered consecutively "
                "starting from 1."
            )

        valid_sequences = set(sequence_numbers)

        for action in self.actions:

            if len(action.depends_on) != len(
                set(action.depends_on)
            ):
                raise ValueError(
                    "Duplicate action dependencies."
                )

            for dependency in action.depends_on:

                if dependency not in valid_sequences:
                    raise ValueError(
                        f"Action {action.sequence_number} "
                        f"references an unknown dependency: "
                        f"{dependency}."
                    )

                if dependency >= action.sequence_number:
                    raise ValueError(
                        f"Action {action.sequence_number} "
                        "can only depend on earlier actions."
                    )

        return self
