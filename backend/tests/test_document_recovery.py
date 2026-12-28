from io import BytesIO

import pytest
from docx import Document
from pydantic import ValidationError

from backend.app.schemas.document_content import DocumentContent
from backend.app.services.docx_builder import DOCXBuilder


def payload():
    return {
        "title": "Python Guide",
        "language": "en-IN",
        "sections": [
            {
                "heading": "Exception Handling",
                "paragraphs": ["Python supports exception handling."],
                "bullets": [],
                "code_examples": [
                    {
                        "language": "python",
                        "code": "try:",
                    },
                    {
                        "language": "python",
                        "code": "print('Hello')",
                    },
                ],
            }
        ],
    }


def test_invalid_code_does_not_destroy_document():
    result = DocumentContent.model_validate(payload())
    section = result.sections[0]

    assert len(section.code_examples) == 1
    assert section.code_examples[0].code == "print('Hello')"
    assert "omitted" in section.paragraphs[-1]


def test_recovery_notice_appears_in_word_document():
    result = DocumentContent.model_validate(payload())

    content = DOCXBuilder().build(result)
    document = Document(BytesIO(content))

    text = "\n".join(p.text for p in document.paragraphs)

    assert "Code quality notice" in text
    assert "print('Hello')" in text


def test_unsafe_code_is_not_silently_removed():
    data = payload()
    data["sections"][0]["code_examples"][0]["code"] = "abc\x00"

    with pytest.raises(ValidationError):
        DocumentContent.model_validate(data)


def test_malformed_code_schema_is_rejected():
    data = payload()
    data["sections"][0]["code_examples"][0]["extra"] = True

    with pytest.raises(ValidationError):
        DocumentContent.model_validate(data)


def test_empty_section_cannot_be_replaced_by_warning():
    data = payload()
    section = data["sections"][0]

    section["paragraphs"] = []
    section["code_examples"] = [
        {"language": "python", "code": "try:"}
    ]

    with pytest.raises(ValidationError):
        DocumentContent.model_validate(data)
