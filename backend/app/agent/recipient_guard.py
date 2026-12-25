"""Conservative safety check for proposed email actions; not authorization."""

import re
from typing import Any

from ..core.enums import ActionType, Language
from ..schemas.agent import AgentPlanningRequest
from ..schemas.planner import ExecutionPlan

_EMAIL = re.compile(
    r"(?<![A-Za-z0-9.!#$%&'*+/=?^_`{|}~@-])"
    r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+"
    r"[A-Za-z]{2,63}(?![A-Za-z0-9@-])"
)

EMAIL_ACTIONS = {
    ActionType.PREPARE_EMAIL,
    ActionType.CREATE_GMAIL_DRAFT,
    ActionType.SEND_EMAIL,
}
EXTERNAL_EMAIL_ACTIONS = {
    ActionType.CREATE_GMAIL_DRAFT,
    ActionType.SEND_EMAIL,
}
_PRIMARY = {
    "recipient", "recipients", "to", "email", "emailaddress",
    "recipientemail", "recipientemails", "toemail", "toaddresses",
    "recipientaddress", "recipientaddresses",
}
_ADDRESS_KEYS = _PRIMARY | {
    "cc", "bcc", "ccemail", "bccemail", "ccaddresses", "bccaddresses",
}

_QUESTIONS = {
    Language.ENGLISH: "Please provide or confirm the recipient email address.",
    Language.TELUGU: "దయచేసి స్వీకర్త ఇమెయిల్ చిరునామాను తెలియజేయండి లేదా నిర్ధారించండి.",
    Language.HINDI: "कृपया प्राप्तकर्ता का ईमेल पता बताएं या पुष्टि करें।",
}
_SUMMARIES = {
    Language.ENGLISH: "The email step needs recipient confirmation. Any remaining independent actions are proposed work.",
    Language.TELUGU: "ఇమెయిల్ చర్యకు స్వీకర్త నిర్ధారణ అవసరం. మిగిలిన స్వతంత్ర చర్యలు ప్రతిపాదిత పనులు.",
    Language.HINDI: "ईमेल के लिए प्राप्तकर्ता की पुष्टि आवश्यक है। शेष स्वतंत्र कार्रवाइयां प्रस्तावित हैं।",
}


def find_email_addresses(text: str) -> set[str]:
    return {match.group(0) for match in _EMAIL.finditer(text)}


def _source_addresses(request: AgentPlanningRequest) -> set[str]:
    addresses = find_email_addresses(request.request)
    # Never trust the AI's clarification question as an address source.
    for exchange in request.context.clarifications:
        addresses.update(find_email_addresses(exchange.answer))
    return addresses


def _strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)


def _key(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def _address_fields(value: Any):
    if isinstance(value, dict):
        for key, item in value.items():
            if _key(key) in _ADDRESS_KEYS:
                yield _key(key), item
            yield from _address_fields(item)
    elif isinstance(value, list):
        for item in value:
            yield from _address_fields(item)


def _plain_addresses(value: Any) -> set[str] | None:
    if value is None or value == "" or value == []:
        return set()
    values = value if isinstance(value, list) else [value]
    result = set()
    for item in values:
        if not isinstance(item, str):
            return None
        # Deliberately reject ambiguous display-name or multi-address strings.
        # The future tool registry can support richer, validated address types.
        item = item.strip()
        if _EMAIL.fullmatch(item) is None:
            return None
        result.add(item)
    return result


def _email_action_allowed(action, allowed: set[str]) -> bool:
    primary = set()
    for key, value in _address_fields(action.parameters):
        addresses = _plain_addresses(value)
        if addresses is None or not addresses <= allowed:
            return False
        if key in _PRIMARY:
            primary.update(addresses)

    # Also reject ungrounded email literals under unfamiliar parameter keys.
    for value in _strings(action.parameters):
        if not find_email_addresses(value) <= allowed:
            return False

    # An unaddressed LOCAL draft is safe to propose; external actions require
    # an explicitly sourced primary recipient in this conservative MVP.
    if action.action_type in EXTERNAL_EMAIL_ACTIONS and not primary:
        return False
    return True


def guard_email_recipients(
    plan: ExecutionPlan,
    request: AgentPlanningRequest,
) -> ExecutionPlan:
    allowed = _source_addresses(request)
    removed = set()
    retained = []
    recipient_issue = False

    # The schema already requires dependencies on earlier actions only.
    for action in plan.actions:
        if any(dep in removed for dep in action.depends_on):
            removed.add(action.sequence_number)
            continue
        if action.action_type in EMAIL_ACTIONS and not _email_action_allowed(
            action, allowed
        ):
            recipient_issue = True
            removed.add(action.sequence_number)
            continue
        retained.append(action)

    if not removed:
        return plan

    sequence_map = {
        action.sequence_number: index
        for index, action in enumerate(retained, start=1)
    }
    payload = plan.model_dump(mode="json")
    payload["actions"] = [
        {
            **action.model_dump(mode="json"),
            "sequence_number": sequence_map[action.sequence_number],
            "depends_on": [sequence_map[dep] for dep in action.depends_on],
        }
        for action in retained
    ]
    if recipient_issue:
        question = _QUESTIONS[request.language]
        questions = payload["missing_information"]
        if question not in questions:
            payload["missing_information"] = questions[:9] + [question]
        payload["summary"] = _SUMMARIES[request.language]

    # Validate the revised dependency graph; do not use an unchecked copy.
    return ExecutionPlan.model_validate(payload)
