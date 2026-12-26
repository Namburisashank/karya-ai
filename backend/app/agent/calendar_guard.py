import re

from ..core.enums import ActionType
from ..schemas.agent import AgentPlanningRequest
from ..schemas.planner import ExecutionPlan
from ..schemas.tool_parameters import (
    CheckCalendarAvailabilityParameters,
)


ISO_TIMESTAMP = (
    r"\d{4}-\d{2}-\d{2}T"
    r"\d{2}:\d{2}:\d{2}"
    r"(?:Z|[+-]\d{2}:\d{2})"
)

EXPLICIT_RANGE = re.compile(
    rf"\bfrom\s+({ISO_TIMESTAMP})"
    rf"\s+to\s+({ISO_TIMESTAMP})"
    r"\s+in\s+([A-Za-z_]+(?:/[A-Za-z_]+)+)"
    r"(?=[\s.,;!?]|$)",
    re.IGNORECASE,
)

CALENDAR_ACTIONS = {
    ActionType.CHECK_CALENDAR_AVAILABILITY,
    ActionType.CREATE_CALENDAR_EVENT,
}


def guard_calendar_timestamps(
    plan: ExecutionPlan,
    request: AgentPlanningRequest,
) -> ExecutionPlan:

    if request.context.clarifications:
        return plan

    matches = list(
        EXPLICIT_RANGE.finditer(request.request)
    )

    timestamps = re.findall(
        ISO_TIMESTAMP,
        request.request,
    )

    if len(matches) != 1 or len(timestamps) != 2:
        return plan

    match = matches[0]

    start_time, end_time, timezone = match.groups()

    try:
        validated = (
            CheckCalendarAvailabilityParameters.model_validate({
                "start_time": start_time,
                "end_time": end_time,
                "timezone": timezone,
            })
        )
    except ValueError:
        return plan

    calendar_actions = [
        action
        for action in plan.actions
        if action.action_type in CALENDAR_ACTIONS
    ]

    if not calendar_actions:
        return plan

    if len(calendar_actions) > 2:
        return plan

    if len(calendar_actions) == 2:
        availability, event = calendar_actions

        if (
            availability.action_type
            != ActionType.CHECK_CALENDAR_AVAILABILITY
            or event.action_type
            != ActionType.CREATE_CALENDAR_EVENT
            or availability.sequence_number
            not in event.depends_on
        ):
            return plan

        if not re.search(
            r"\b(?:exactly\s+the\s+same|same)\s+start\s+time",
            request.request,
            re.IGNORECASE,
        ):
            return plan

    elif len(plan.actions) != 1:
        return plan

    trusted_parameters = validated.model_dump(
        mode="json"
    )

    payload = plan.model_dump(mode="python")

    for action in payload["actions"]:

        if action["action_type"] in CALENDAR_ACTIONS:
            action["parameters"] = {
                **action["parameters"],
                **trusted_parameters,
            }

    return ExecutionPlan.model_validate(payload)
