
import argparse
import json

from backend.app.core.exceptions import SarvamServiceError

from backend.app.schemas.llm import (
    LLMMessage,
    LLMCompletionRequest,
)

from backend.app.schemas.planner import ExecutionPlan

from backend.app.services.structured_output import (
    structured_output_service,
)


SYSTEM_PROMPT = """
You are the planning component of Karya AI.

Karya AI converts user requests into structured
action proposals.

Return exactly one valid JSON object.

Follow the supplied JSON schema.

Rules:
1. Do not include Markdown code fences.
2. Do not include explanations outside JSON.
3. Use only supported action types.
4. Use consecutive action sequence numbers.
5. Dependencies must reference earlier actions.
6. Do not invent completed actions.
7. Do not include approval decisions.
8. Do not claim that any file has been created.
9. Use en-IN as the language.
10. Keep the plan concise.
11. Create only one generate_document action.
12. Include the document topic in parameters.
"""


USER_REQUEST = (
    "Prepare a short Python interview preparation "
    "document covering variables, loops, functions "
    "and object-oriented programming."
)


def main() -> int:

    parser = argparse.ArgumentParser(
        description="Controlled Sarvam live verification."
    )

    parser.add_argument(
        "--live",
        action="store_true",
        help="Explicitly authorize a live inference request.",
    )

    args = parser.parse_args()

    if not args.live:

        print("Dry run only.")
        print("No inference request was made.")
        print("Use --live to authorize the request.")

        return 0

    schema_json = json.dumps(
        ExecutionPlan.model_json_schema(),
        ensure_ascii=False,
    )

    request = LLMCompletionRequest(
        messages=[
            LLMMessage(
                role="system",
                content=(
                    SYSTEM_PROMPT
                    + "\nJSON schema:\n"
                    + schema_json
                ),
            ),
            LLMMessage(
                role="user",
                content=USER_REQUEST,
            ),
        ],
        temperature=0.1,
        max_tokens=2048,
        reasoning_effort="low",
        response_format="json_object",
    )

    print("=" * 60)
    print("KARYA AI - LIVE SARVAM VERIFICATION")
    print("=" * 60)

    print("\nUser request:")
    print(USER_REQUEST)

    print("\nSending inference request...")

    try:

        result = structured_output_service.generate(
            request=request,
            schema=ExecutionPlan,
        )

    except SarvamServiceError as error:

        print("\nVerification failed.")
        print("Error code:", error.code)
        print("Message:", error.message)
        print("Retryable:", error.retryable)

        return 1

    completion = result.completion
    plan = result.data

    print("\nStructured plan received.")

    print("\nValidated execution plan:")

    print(
        plan.model_dump_json(
            indent=2,
        )
    )

    print("\n" + "=" * 60)
    print("MODEL PERFORMANCE")
    print("=" * 60)

    print("Model:", completion.model)
    print("Finish reason:", completion.finish_reason)
    print("Latency (ms):", completion.latency_ms)

    print("\nToken usage:")

    print(
        completion.usage.model_dump_json(
            indent=2,
        )
    )

    print("\nPlan title:", plan.title)
    print("Language:", plan.language.value)
    print("Total planned actions:", len(plan.actions))

    print("\nPlanned actions:")

    for action in plan.actions:

        print(
            f"{action.sequence_number}. "
            f"{action.action_type.value} - "
            f"{action.title}"
        )

    if (
        len(plan.actions) != 1
        or plan.actions[0].action_type.value
        != "generate_document"
        or plan.missing_information
        or plan.language.value != "en-IN"
    ):

        print("\nVERIFICATION FAILED: Unexpected plan.")

        return 1

    print("\n" + "=" * 60)
    print("LIVE VERIFICATION PASSED")
    print("JSON parsing: PASSED")
    print("Schema validation: PASSED")
    print("Expected action: PASSED")
    print("No real-world actions were executed.")
    print("=" * 60)

    return 0


if __name__ == "__main__":

    raise SystemExit(main())
