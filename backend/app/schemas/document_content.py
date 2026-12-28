"""Bounded, plain-text document contract; not a file or execution request."""
from typing import Annotated
import unicodedata
import ast
import warnings

from pydantic import ConfigDict, Field, field_validator, model_validator

from ..core.enums import Language
from .common import RequestSchema


MAX_DOCUMENT_CHARACTERS = 20000
ShortText = Annotated[str, Field(min_length=1, max_length=200)]
ParagraphText = Annotated[str, Field(min_length=1, max_length=2500)]
BulletText = Annotated[str, Field(min_length=1, max_length=500)]


def _validate_text(text: str) -> str:
    """Reject characters that cannot safely appear as plain Word XML text."""
    if not text.strip():
        raise ValueError("Document text cannot be blank.")
    for char in text:
        code = ord(char)
        if (
            not (code in (9, 10, 13) or 0x20 <= code <= 0xD7FF
                 or 0xE000 <= code <= 0xFFFD or 0x10000 <= code <= 0x10FFFF)
            or (unicodedata.category(char) == "Cc" and code not in (9, 10, 13))
            or char in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
        ):
            raise ValueError("Document text contains an unsupported character.")
    return text


class DocumentCodeExample(RequestSchema):
    # Preserve indentation and significant leading/trailing whitespace.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    language: str = Field(min_length=1, max_length=40)
    code: str = Field(min_length=1, max_length=3000)

    @field_validator("language", "code")
    @classmethod
    def safe_text(cls, value: str) -> str:
        return _validate_text(value)

    @model_validator(mode="after")
    def validate_code_example(self):
        if self.code.strip().startswith("```"):
            raise ValueError("Code must not contain Markdown fences.")

        if self.language.strip().lower() in {"python", "python3", "py"}:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", SyntaxWarning)
                    ast.parse(self.code)
            except (SyntaxError, ValueError, RecursionError):
                raise ValueError(
                    "Python code must be a complete, syntactically valid snippet."
                ) from None

        return self


class DocumentSection(RequestSchema):
    heading: ShortText
    paragraphs: list[ParagraphText] = Field(max_length=8)
    bullets: list[BulletText] = Field(max_length=12)
    code_examples: list[DocumentCodeExample] = Field(max_length=3)

    @model_validator(mode="before")
    @classmethod
    def recover_invalid_python_examples(cls, value):
        if not isinstance(value, dict):
            return value

        examples = value.get("code_examples")

        if not isinstance(examples, list) or len(examples) > 3:
            return value

        valid_examples = []
        omitted = 0

        for example in examples:
            if not isinstance(example, dict):
                valid_examples.append(example)
                continue

            language = example.get("language")
            code = example.get("code")

            # Preserve normal schema validation for malformed fields.
            if (
                set(example) != {"language", "code"}
                or not isinstance(language, str)
                or not isinstance(code, str)
                or not 1 <= len(language) <= 40
                or not 1 <= len(code) <= 3000
            ):
                valid_examples.append(example)
                continue

            # Unsafe text must still fail validation.
            _validate_text(language)
            _validate_text(code)

            if language.strip().lower() not in {
                "python", "python3", "py"
            }:
                valid_examples.append(example)
                continue

            try:
                DocumentCodeExample.model_validate(example)
            except ValueError:
                omitted += 1
            else:
                valid_examples.append(example)

        if not omitted:
            return value

        paragraphs = value.get("paragraphs")
        bullets = value.get("bullets")

        # Never replace an otherwise empty section with only a warning.
        if not isinstance(paragraphs, list) or not isinstance(bullets, list):
            return value

        if not (paragraphs or bullets or valid_examples):
            return value

        notice = (
            f"Code quality notice: {omitted} generated Python "
            "example(s) were omitted because they did not pass "
            "syntax validation."
        )

        updated = dict(value)
        updated["code_examples"] = valid_examples

        if len(paragraphs) < 8:
            updated["paragraphs"] = [*paragraphs, notice]
        elif len(bullets) < 12:
            updated["bullets"] = [*bullets, notice]
        else:
            # Do not silently remove examples without disclosure.
            return value

        return updated

    @field_validator("heading")
    @classmethod
    def safe_heading(cls, value: str) -> str:
        return _validate_text(value)

    @field_validator("paragraphs", "bullets")
    @classmethod
    def safe_items(cls, values: list[str]) -> list[str]:
        return [_validate_text(value) for value in values]

    @model_validator(mode="after")
    def contains_content(self):
        if not (self.paragraphs or self.bullets or self.code_examples):
            raise ValueError("Document section must contain content.")
        return self


class DocumentContent(RequestSchema):
    title: ShortText
    language: Language
    sections: list[DocumentSection] = Field(min_length=1, max_length=20)

    @field_validator("title")
    @classmethod
    def safe_title(cls, value: str) -> str:
        return _validate_text(value)

    @model_validator(mode="after")
    def validate_document(self):
        size = len(self.title)
        for section in self.sections:
            size += len(section.heading)
            size += sum(map(len, section.paragraphs))
            size += sum(map(len, section.bullets))
            size += sum(len(example.language) + len(example.code) for example in section.code_examples)
        if size > MAX_DOCUMENT_CHARACTERS:
            raise ValueError("Document content is too large.")
        return self


def has_native_prose(document: DocumentContent) -> bool:
    """Coarse script sanity check, not a semantic language detector."""
    ranges = {
        Language.TELUGU: (0x0C00, 0x0C7F),
        Language.HINDI: (0x0900, 0x097F),
    }
    bounds = ranges.get(document.language)
    if bounds is None:
        return True
    start, end = bounds
    # Ignore the title, code examples and headings: a token native title or
    # a code comment should not make an English-only document appear native.
    return any(
        start <= ord(char) <= end and unicodedata.category(char).startswith("L")
        for section in document.sections
        for text in (*section.paragraphs, *section.bullets)
        for char in text
    )
