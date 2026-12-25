
import pytest

from backend.app.agent.planner import CONTEXT_RULES

from backend.app.agent.prompts import (
    build_planner_system_prompt,
)

from backend.app.core.enums import Language


def test_telugu_context_encoding():
    telugu_word = "\u0c30\u0c47\u0c2a\u0c41"

    assert telugu_word in CONTEXT_RULES


def test_hindi_context_encoding():
    hindi_word = "\u0915\u0932"

    assert hindi_word in CONTEXT_RULES


def test_no_unicode_replacement_character():
    assert "\ufffd" not in CONTEXT_RULES


@pytest.mark.parametrize(
    "language",
    [
        Language.ENGLISH,
        Language.TELUGU,
        Language.HINDI,
    ],
)
def test_prompt_language_identifier(language):
    prompt = build_planner_system_prompt(
        language
    )

    assert language.value in prompt


def test_context_contains_temporal_instructions():
    assert "tomorrow" in CONTEXT_RULES
    assert "next Monday" in CONTEXT_RULES
    assert "timezone" in CONTEXT_RULES


def test_context_preserves_security_instructions():
    assert "untrusted user data" in CONTEXT_RULES

    assert (
        "Do not claim any action has been executed."
        in CONTEXT_RULES
    )
