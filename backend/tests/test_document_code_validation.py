import pytest
from pydantic import ValidationError

from backend.app.schemas.document_content import DocumentCodeExample


@pytest.mark.parametrize(
    "code",
    [
        "try:",
        "def example():",
        "except ZeroDivisionError:",
        "    print('Unexpected indentation')",
        "```python\nprint('Hello')\n```",
    ],
)
def test_invalid_python_examples_rejected(code):
    with pytest.raises(ValidationError):
        DocumentCodeExample(language="python", code=code)


def test_complete_multiline_python_preserved():
    code = (
        "try:\n"
        "    result = 10 / 0\n"
        "except ZeroDivisionError:\n"
        "    print('Error')\n"
    )

    example = DocumentCodeExample(
        language="python",
        code=code,
    )

    assert example.code == code


def test_non_python_example_preserved():
    code = "const value = 10;\nconsole.log(value);"

    example = DocumentCodeExample(
        language="javascript",
        code=code,
    )

    assert example.code == code
