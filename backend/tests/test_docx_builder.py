from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from docx import Document

from backend.app.schemas.document_content import DocumentContent

from backend.app.services.docx_builder import docx_builder

from backend.app.tools.document_tool import build_document_executor

from backend.app.tools.registry import tool_registry

from backend.app.api.router import api_router


class DOCXBuilderTests(TestCase):

    def build(self, language="en-IN", text="Python interview notes."):

        content = DocumentContent.model_validate({
            "title": "Python",
            "language": language,
            "sections": [{
                "heading": "Interview preparation",
                "paragraphs": [text],
                "bullets": ["Variables", "Loops"],
                "code_examples": [{
                    "language": "Python",
                    "code": "def test():\n    return 1",
                }],
            }],
        })

        return docx_builder.build(content)

    def test_valid_docx(self):

        data = self.build()

        self.assertTrue(data.startswith(b"PK"))

        document = Document(BytesIO(data))

        self.assertEqual(document.paragraphs[0].text, "Python")

    def test_english_content(self):

        document = Document(BytesIO(self.build()))

        text = "\n".join(p.text for p in document.paragraphs)

        self.assertIn("Python interview notes.", text)
        self.assertIn("Variables", text)

    def test_telugu_content(self):

        value = "\u0c24\u0c46\u0c32\u0c41\u0c17\u0c41"

        document = Document(
            BytesIO(self.build("te-IN", value))
        )

        self.assertTrue(
            any(value in p.text for p in document.paragraphs)
        )

    def test_hindi_content(self):

        value = "\u0939\u093f\u0928\u094d\u0926\u0940"

        document = Document(
            BytesIO(self.build("hi-IN", value))
        )

        self.assertTrue(
            any(value in p.text for p in document.paragraphs)
        )

    def test_code_indentation(self):

        document = Document(BytesIO(self.build()))

        text = "\n".join(p.text for p in document.paragraphs)

        self.assertIn("    return 1", text)

    def test_supported_handlers_registered(self):

        with TemporaryDirectory() as directory:

            executor = build_document_executor(
                session_factory=lambda: None,
                artifact_root=Path(directory),
            )

            dispatcher = executor.dispatcher

            self.assertTrue(
                dispatcher.has_handler("generate_document")
            )

            self.assertTrue(
                dispatcher.has_handler("send_email")
            )

            self.assertTrue(
                dispatcher.has_handler("create_gmail_draft")
            )

            self.assertTrue(
                dispatcher.has_handler("create_calendar_event")
            )

            self.assertTrue(
                dispatcher.has_handler("check_calendar_availability")
            )

            self.assertFalse(
                dispatcher.has_handler("generate_calendar_file")
            )

            self.assertFalse(
                tool_registry.get("generate_document").implemented
            )

    def test_download_endpoint_registered(self):

        from backend.app.main import app
        from backend.app.core.config import get_settings

        paths = app.openapi()["paths"]

        expected = (
            get_settings().API_PREFIX
            + "/artifacts/{artifact_id}/download"
        )

        self.assertIn(expected, paths)
        self.assertIn("get", paths[expected])
