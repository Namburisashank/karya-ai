from ..agent.execution_policy import hashes_match
from sqlalchemy import select

from ..models import Action
from ..core.enums import ActionType
from ..core.exceptions import KaryaError
from ..schemas.execution import ToolExecutionResult
from ..schemas.tool_parameters import (
    CheckCalendarAvailabilityParameters,
    CreateCalendarEventParameters,
)
from ..services.calendar_service import calendar_service
from ..services.execution_context import load_snapshot
from ..services.google_connection import google_connection_service
from ..services.google_credentials import google_credentials_service
from ..services.google_lock import serialized_google_operation
from .registry import tool_registry


class CalendarTool:

    def __init__(
        self,
        session_factory,
        service=None,
        credentials_service=None,
    ):
        self.session_factory = session_factory

        self.service = (
            service
            if service is not None
            else calendar_service
        )

        self.credentials_service = (
            credentials_service
            if credentials_service is not None
            else google_credentials_service
        )

    def check_availability(self, context, parameters):

        return self._execute(
            context,
            parameters,
            ActionType.CHECK_CALENDAR_AVAILABILITY,
        )

    def create_event(self, context, parameters):

        return self._execute(
            context,
            parameters,
            ActionType.CREATE_CALENDAR_EVENT,
        )

    @serialized_google_operation
    def _execute(
        self,
        context,
        parameters,
        action_type,
    ):

        schemas = {
            ActionType.CHECK_CALENDAR_AVAILABILITY:
                CheckCalendarAvailabilityParameters,
            ActionType.CREATE_CALENDAR_EVENT:
                CreateCalendarEventParameters,
        }

        schema = schemas[action_type]

        parameters = schema.model_validate(
            parameters.model_dump(mode="python")
        )

        if (
            not context.connection_id
            or not context.connection_email
            or not context.approval_digest
            or context.attachment_manifest
        ):
            raise KaryaError(
                "Calendar execution context is invalid.",
                "INVALID_EXECUTION_CONTEXT",
                409,
            )

        with self.session_factory() as db:

            snapshot = load_snapshot(
                db,
                user_id=context.user_id,
                workflow_id=context.workflow_id,
                action_id=context.action_id,
                registry=tool_registry,
                verify_claimed=True,
            )

            action = snapshot.action
            definition = snapshot.definition

            if (
                definition.action_type != action_type
                or action.idempotency_key
                != context.idempotency_key
                or not definition.requires_connection
                or not hashes_match(
                    context.approval_digest,
                    snapshot.digest,
                )
                or snapshot.parameters.model_dump(mode="json")
                != parameters.model_dump(mode="json")
                or snapshot.connection_id
                != context.connection_id
                or snapshot.connection_email
                != context.connection_email
                or snapshot.attachment_details
            ):
                raise KaryaError(
                    "Calendar execution inputs changed.",
                    "ACTION_CONFLICT",
                    409,
                )

            if action_type == ActionType.CREATE_CALENDAR_EVENT:

                if (
                    not definition.requires_approval
                    or not definition.external_side_effect
                    or action.approved_by_user_id
                    != context.user_id
                    or action.approved_at is None
                    or not hashes_match(
                        action.approval_payload_hash,
                        snapshot.digest,
                    )
                ):
                    raise KaryaError(
                        "Calendar event creation requires approval.",
                        "APPROVAL_REQUIRED",
                        409,
                    )

            else:

                if (
                    definition.requires_approval
                    or definition.external_side_effect
                    or action.approved_at is not None
                    or action.approved_by_user_id is not None
                    or action.approval_payload_hash is not None
                ):
                    raise KaryaError(
                        "Calendar availability policy mismatch.",
                        "ACTION_POLICY_MISMATCH",
                        409,
                    )

            connection = (
                google_connection_service.get_connected_account(
                    db,
                    user_id=context.user_id,
                )
            )

            if (
                connection.id != context.connection_id
                or connection.account_email
                != context.connection_email
            ):
                raise KaryaError(
                    "The connected Google account changed.",
                    "GOOGLE_ACCOUNT_CHANGED",
                    409,
                )

            availability_dependency = False

            if action_type == ActionType.CREATE_CALENDAR_EVENT:

                dependencies = db.scalars(
                    select(Action).where(
                        Action.workflow_id == context.workflow_id,
                        Action.id.in_(action.depends_on),
                        Action.action_type ==
                            ActionType.CHECK_CALENDAR_AVAILABILITY.value,
                    )
                ).all()

                for dependency in dependencies:

                    availability_dependency = True

                    result = dependency.result or {}
                    data = result.get("data") or {}

                    checked = (
                        CheckCalendarAvailabilityParameters.model_validate(
                            dependency.parameters
                        )
                    )

                    if (
                        dependency.status != "completed"
                        or result.get("success") is not True
                        or data.get("available") is not True
                        or data.get("busy_periods") != []
                        or data.get("connection_id") != context.connection_id
                        or data.get("account_email") != context.connection_email
                        or checked.start_time > parameters.start_time
                        or checked.end_time < parameters.end_time
                    ):
                        raise KaryaError(
                            "The requested calendar slot is not verified as free.",
                            "CALENDAR_SLOT_UNAVAILABLE",
                            409,
                        )

            access_token = (
                self.credentials_service.get_access_token(
                    db,
                    user_id=context.user_id,
                    expected_connection_id=context.connection_id,
                )
            )

            db.commit()

        account_details = {
            "connection_id": context.connection_id,
            "account_email": context.connection_email,
        }

        if action_type == ActionType.CHECK_CALENDAR_AVAILABILITY:

            result = self.service.check_availability(
                access_token=access_token,
                parameters=parameters,
            )

            if type(result.get("available")) is not bool:
                raise KaryaError(
                    "Calendar availability could not be verified.",
                    "CALENDAR_INVALID_RESPONSE",
                    502,
                )

            message = (
                "The requested calendar time is available."
                if result["available"]
                else "The requested calendar time contains busy periods."
            )

            return ToolExecutionResult(
                success=True,
                message=message,
                data={
                    **result,
                    **account_details,
                },
            )

        if availability_dependency:

            fresh_check = self.service.check_availability(
                access_token=access_token,
                parameters=CheckCalendarAvailabilityParameters(
                    start_time=parameters.start_time,
                    end_time=parameters.end_time,
                    timezone=parameters.timezone,
                ),
            )

            if (
                fresh_check.get("available") is not True
                or fresh_check.get("busy_periods") != []
            ):
                raise KaryaError(
                    "The calendar slot is no longer available.",
                    "CALENDAR_SLOT_UNAVAILABLE",
                    409,
                )

        result = self.service.create_event(
            access_token=access_token,
            parameters=parameters,
            idempotency_key=context.idempotency_key,
        )

        expected_event_id = "karta" + context.idempotency_key

        if (
            result.get("event_id") != expected_event_id
            or result.get("created") is not True
            or result.get("event_status") != "confirmed"
        ):
            raise KaryaError(
                "Calendar event creation could not be verified.",
                "CALENDAR_OUTCOME_UNKNOWN",
                502,
            )

        return ToolExecutionResult(
            success=True,
            message="Google Calendar event created successfully.",
            external_reference_id=result["event_id"],
            data={
                **result,
                **account_details,
            },
        )