
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from ..core.enums import (
    ActionType,
    ConnectionProvider,
    RiskLevel,
)


@dataclass(frozen=True, slots=True)
class ToolDefinition:

    action_type: ActionType

    name: str

    description: str

    parameter_schema: type[BaseModel]

    risk_level: RiskLevel

    requires_approval: bool

    produces_artifact: bool = False

    connection_provider: ConnectionProvider | None = None

    external_side_effect: bool = False

    implemented: bool = False

    def __post_init__(self):

        if not self.name.strip():
            raise ValueError(
                "Tool name cannot be empty."
            )

        if not self.description.strip():
            raise ValueError(
                "Tool description cannot be empty."
            )

        if not issubclass(
            self.parameter_schema,
            BaseModel,
        ):
            raise TypeError(
                "Tool parameter schema must be "
                "a Pydantic model."
            )

        if (
            self.external_side_effect
            and not self.requires_approval
        ):
            raise ValueError(
                "External side effects require "
                "explicit user approval."
            )

        if (
            self.external_side_effect
            and self.connection_provider is None
        ):
            raise ValueError(
                "External tools require a "
                "connection provider."
            )

        if (
            self.risk_level == RiskLevel.HIGH
            and not self.requires_approval
        ):
            raise ValueError(
                "High-risk tools require approval."
            )

    @property
    def requires_connection(self) -> bool:

        return self.connection_provider is not None

    def validate_parameters(
        self,
        parameters: dict[str, Any],
    ) -> BaseModel:

        return self.parameter_schema.model_validate(
            parameters
        )

    def to_metadata(self) -> dict[str, Any]:

        return {
            "action_type": self.action_type.value,
            "name": self.name,
            "description": self.description,
            "risk_level": self.risk_level.value,
            "requires_approval": self.requires_approval,
            "requires_connection": self.requires_connection,
            "connection_provider": (
                self.connection_provider.value
                if self.connection_provider is not None
                else None
            ),
            "produces_artifact": self.produces_artifact,
            "external_side_effect": self.external_side_effect,
            "implemented": self.implemented,
            "parameter_schema": (
                self.parameter_schema.model_json_schema()
            ),
        }
