import argparse
import json
import sys

from backend.app.agent.planner import AgentPlanner
from backend.app.agent.recipient_guard import find_email_addresses

from backend.app.core.enums import (
    ActionType,
    Language,
)

from backend.app.core.exceptions import KaryaError

from backend.app.schemas.agent import (
    AgentPlanningRequest,
)


SCENARIOS = {
    "english": {
        "language": Language.ENGLISH,
        "request": (
            "Prepare a Python interview preparation "
            "document covering variables, loops, "
            "functions and OOP. Then prepare an email "
            "draft addressed to friend@example.com "
            "with the document attached. "
            "Do not send the email."
        ),
        "expected_actions": {
            ActionType.GENERATE_DOCUMENT,
            ActionType.PREPARE_EMAIL,
        },
        "expects_clarification": False,
    },

    "telugu": {
        "language": Language.TELUGU,
        "request": (
            "Python "
            "\u0c07\u0c02\u0c1f\u0c30\u0c4d"
            "\u0c35\u0c4d\u0c2f\u0c42 "
            "\u0c15\u0c4b\u0c38\u0c02 "
            "\u0c28\u0c4b\u0c1f\u0c4d"
            "\u0c38\u0c4d "
            "\u0c24\u0c2f\u0c3e\u0c30\u0c41 "
            "\u0c1a\u0c47\u0c2f\u0c02\u0c21\u0c3f. "
            "Variables, loops, functions, OOP."
        ),
        "expected_actions": {
            ActionType.GENERATE_DOCUMENT,
        },
        "expects_clarification": False,
    },

    "hindi": {
        "language": Language.HINDI,
        "request": (
            "Python "
            "\u0907\u0902\u091f\u0930\u0935"
            "\u094d\u092f\u0942 "
            "\u0915\u0947 "
            "\u0928\u094b\u091f\u094d\u0938 "
            "\u0924\u0948\u092f\u093e\u0930 "
            "\u0915\u0930\u0947\u0902 "
            "\u0914\u0930 "
            "\u0909\u0928\u094d\u0939\u0947\u0902 "
            "\u092e\u0947\u0930\u0947 "
            "\u0926\u094b\u0938\u094d\u0924 "
            "\u0915\u094b "
            "\u0908\u092e\u0947\u0932 "
            "\u0915\u0930\u0947\u0902\u0964"
        ),
        "expected_actions": {
            ActionType.GENERATE_DOCUMENT,
        },
        "expects_clarification": True,
    },
}


def configure_console():

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(
            encoding="utf-8",
            errors="replace",
        )


def validate_result(result, scenario):

    checks = {}

    checks["language_matches"] = (
        result.plan.language
        == scenario["language"]
    )

    action_types = {
        action.action_type
        for action in result.plan.actions
    }

    checks["expected_actions_present"] = (
        scenario["expected_actions"]
        .issubset(action_types)
    )

    checks["clarification_matches"] = (
        result.requires_clarification
        == scenario["expects_clarification"]
    )

    checks["actionable_work_present"] = (
        result.has_actionable_work
    )

    checks["dependencies_valid"] = all(
        dependency < action.sequence_number
        for action in result.plan.actions
        for dependency in action.depends_on
    )

    language = scenario["language"]

    user_facing_fields = [
        result.plan.title,
        result.plan.intent,
        result.plan.summary,
        *result.plan.missing_information,
        *[a.title for a in result.plan.actions],
        *[a.description for a in result.plan.actions],
    ]

    if language in (Language.TELUGU, Language.HINDI):
        low, high = (
            (0x0C00, 0x0C7F)
            if language == Language.TELUGU
            else (0x0900, 0x097F)
        )
        checks["native_script_present"] = all(
            any(low <= ord(char) <= high and char.isalpha()
                for char in field)
            for field in user_facing_fields
        )

    checks["no_invented_email_addresses"] = (
        find_email_addresses(json.dumps(
            result.plan.model_dump(mode="json"), ensure_ascii=False
        ))
        <= find_email_addresses(scenario["request"])
    )

    if language == Language.ENGLISH:

        checks["no_email_send_action"] = (
            ActionType.SEND_EMAIL
            not in action_types
        )

        document_sequences = {
            action.sequence_number
            for action in result.plan.actions
            if action.action_type
            == ActionType.GENERATE_DOCUMENT
        }

        email_actions = [
            action
            for action in result.plan.actions
            if action.action_type
            == ActionType.PREPARE_EMAIL
        ]

        checks["explicit_recipient_preserved"] = (
            bool(email_actions)
            and all(
                "friend@example.com" in find_email_addresses(
                    json.dumps(action.parameters, ensure_ascii=False)
                )
                for action in email_actions
            )
        )

        checks["email_depends_on_document"] = (
            bool(email_actions)
            and all(
                bool(
                    document_sequences.intersection(
                        action.depends_on
                    )
                )
                for action in email_actions
            )
        )

    if language == Language.HINDI:

        checks["missing_recipient_blocks_send"] = (
            not action_types.intersection({
                ActionType.SEND_EMAIL, ActionType.CREATE_GMAIL_DRAFT
            })
        )

    if language in (Language.ENGLISH, Language.TELUGU):
        checks["no_unexpected_actions"] = (
            action_types == scenario["expected_actions"]
        )

    return checks


def main():

    configure_console()

    parser = argparse.ArgumentParser(
        description="Verify Karya AI live agent planning."
    )

    parser.add_argument(
        "--scenario",
        choices=list(SCENARIOS),
        default="english",
    )

    parser.add_argument(
        "--live",
        action="store_true",
        help="Explicitly enable a live Sarvam request.",
    )

    args = parser.parse_args()

    scenario = SCENARIOS[args.scenario]

    print("=" * 60)
    print("KARYA AI - LIVE AGENT PLANNER VERIFICATION")
    print("=" * 60)

    print("Scenario:", args.scenario)
    print("Language:", scenario["language"].value)
    print("Request:", scenario["request"])

    if not args.live:

        print("\nDry run completed.")
        print("No Sarvam inference request was made.")
        print("Use --live to enable live verification.")

        return 0

    print("\nRequesting execution plan...")

    planner = AgentPlanner()

    try:

        result = planner.plan(
            AgentPlanningRequest(
                request=scenario["request"],
                language=scenario["language"],
            )
        )

    except KaryaError as error:

        print("\nPlanning failed.")
        print("Error code:", error.code)
        print("Message:", error.message)
        print("Retryable:", error.retryable)

        return 1

    print("\nGENERATED EXECUTION PLAN")

    print(
        json.dumps(
            result.plan.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
        )
    )

    print("\nMODEL METADATA")
    print("Model:", result.metadata.model)
    print("Prompt version:", result.metadata.prompt_version)
    print("Latency (ms):", result.metadata.latency_ms)

    usage = result.metadata.usage

    print("Prompt tokens:", usage.prompt_tokens)
    print("Completion tokens:", usage.completion_tokens)
    print("Reasoning tokens:", usage.reasoning_tokens)
    print("Total tokens:", usage.total_tokens)

    print("\nVALIDATION CHECKS")

    checks = validate_result(
        result,
        scenario,
    )

    for name, passed in checks.items():

        status = "PASS" if passed else "FAIL"

        print(f"{name}: {status}")

    print("\nNo generated actions were executed.")

    if all(checks.values()):

        print("LIVE PLANNER VERIFICATION: PASSED")

        return 0

    print("LIVE PLANNER VERIFICATION: NEEDS REVIEW")

    return 1


if __name__ == "__main__":

    raise SystemExit(main())
