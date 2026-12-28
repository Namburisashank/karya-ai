"""Schema-only checks: document data has no executable fields."""
from copy import deepcopy
from unittest import TestCase

from pydantic import ValidationError

from backend.app.schemas.document_content import DocumentContent, has_native_prose


def payload(language="en-IN", paragraph="Python uses variables to refer to values."):
    return {
        "title": "Interview notes", "language": language,
        "sections": [{
            "heading": "Variables", "paragraphs": [paragraph],
            "bullets": ["Use descriptive names."],
            "code_examples": [{"language": "python", "code": "def example():\n    return 1\n"}],
        }],
    }


class DocumentContentSchemaTests(TestCase):
    def test_valid_document(self):
        result = DocumentContent.model_validate(payload())
        self.assertEqual(result.sections[0].heading, "Variables")
        self.assertTrue(has_native_prose(result))

    def test_telugu_preserved(self):
        text = "పైథాన్‌లో వేరియబుల్స్ విలువలను సూచిస్తాయి."
        result = DocumentContent.model_validate(payload("te-IN", text))
        self.assertEqual(result.sections[0].paragraphs[0], text)
        self.assertTrue(has_native_prose(result))

    def test_hindi_preserved(self):
        text = "पायथन में वेरिएबल मानों को संदर्भित करते हैं।"
        result = DocumentContent.model_validate(payload("hi-IN", text))
        self.assertEqual(result.sections[0].paragraphs[0], text)
        self.assertTrue(has_native_prose(result))

    def test_english_with_native_label_is_not_native_prose(self):
        data = payload("te-IN")
        data["title"] = "పైథాన్"
        data["sections"][0]["heading"] = "పైథాన్"
        self.assertFalse(has_native_prose(DocumentContent.model_validate(data)))

    def test_code_indentation_and_whitespace_preserved(self):
        data = payload()
        code = "def example():\n    result = 1\n    print(result)\n"
        data["sections"][0]["code_examples"][0]["code"] = code
        self.assertEqual(DocumentContent.model_validate(data).sections[0].code_examples[0].code, code)

    def test_missing_language_rejected(self):
        data = payload()
        del data["language"]
        with self.assertRaises(ValidationError):
            DocumentContent.model_validate(data)

    def test_bad_language_rejected(self):
        with self.assertRaises(ValidationError):
            DocumentContent.model_validate(payload("fr-FR"))

    def test_empty_document_rejected(self):
        data = payload()
        data["sections"] = []
        with self.assertRaises(ValidationError):
            DocumentContent.model_validate(data)

    def test_empty_section_rejected(self):
        data = payload()
        data["sections"][0].update(paragraphs=[], bullets=[], code_examples=[])
        with self.assertRaises(ValidationError):
            DocumentContent.model_validate(data)

    def test_blank_paragraph_rejected(self):
        with self.assertRaises(ValidationError):
            DocumentContent.model_validate(payload(paragraph="  "))

    def test_extra_execution_fields_rejected(self):
        data = payload()
        data["status"] = "completed"
        with self.assertRaises(ValidationError):
            DocumentContent.model_validate(data)

    def test_nested_file_path_rejected(self):
        data = payload()
        data["sections"][0]["storage_path"] = "C:/private/file.docx"
        with self.assertRaises(ValidationError):
            DocumentContent.model_validate(data)

    def test_invalid_xml_character_rejected(self):
        with self.assertRaises(ValidationError):
            DocumentContent.model_validate(payload(paragraph="Test\x00content."))

    def test_bidirectional_override_rejected(self):
        with self.assertRaises(ValidationError):
            DocumentContent.model_validate(payload(paragraph="Text\u202econtent."))

    def test_oversized_section_rejected(self):
        with self.assertRaises(ValidationError):
            DocumentContent.model_validate(payload(paragraph="a" * 2501))

    def test_total_document_budget(self):
        data = payload(paragraph="a" * 2000)
        data["sections"] = [deepcopy(data["sections"][0]) for _ in range(11)]
        with self.assertRaises(ValidationError):
            DocumentContent.model_validate(data)

    def test_contract_disallows_extra_fields_at_each_level(self):
        schema = DocumentContent.model_json_schema()
        self.assertIs(schema["additionalProperties"], False)
        self.assertIs(schema["$defs"]["DocumentSection"]["additionalProperties"], False)
        self.assertIs(schema["$defs"]["DocumentCodeExample"]["additionalProperties"], False)
