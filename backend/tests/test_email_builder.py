from email import policy
from email.parser import BytesParser
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.app.core.exceptions import KaryaError
from backend.app.schemas.tool_parameters import PrepareEmailParameters
from backend.app.services.email_builder import email_builder
from backend.app.services.artifact_storage import DOCX_MIME_TYPE


def parameters(ids=None):
    return PrepareEmailParameters(
        recipient="friend@example.com",
        subject="Python interview notes",
        body="Please find the interview notes attached.",
        attachment_artifact_ids=ids or [],
    )


def test_email_without_attachment():
    content = email_builder.build(parameters())

    message = BytesParser(
        policy=policy.default
    ).parsebytes(content)

    assert message["To"] == "friend@example.com"
    assert message["Subject"] == "Python interview notes"
    assert "interview notes" in message.get_content()
    assert not message.is_multipart()


def test_email_with_attachment():
    artifact_id = str(uuid4())

    attachment = SimpleNamespace(
        artifact_id=artifact_id,
        filename="notes.docx",
        mime_type=DOCX_MIME_TYPE,
        content=b"synthetic-document-bytes",
    )

    content = email_builder.build(
        parameters([artifact_id]),
        [attachment],
    )

    message = BytesParser(
        policy=policy.default
    ).parsebytes(content)

    attachments = list(message.iter_attachments())

    assert len(attachments) == 1
    assert attachments[0].get_filename() == "notes.docx"
    assert attachments[0].get_payload(decode=True) == attachment.content


def test_missing_attachment_rejected():
    with pytest.raises(KaryaError):
        email_builder.build(
            parameters([str(uuid4())])
        )


def test_unexpected_attachment_rejected():
    attachment = SimpleNamespace(
        artifact_id=str(uuid4()),
        filename="notes.docx",
        mime_type=DOCX_MIME_TYPE,
        content=b"test",
    )

    with pytest.raises(KaryaError):
        email_builder.build(parameters(), [attachment])


def test_unsupported_attachment_rejected():
    artifact_id = str(uuid4())

    attachment = SimpleNamespace(
        artifact_id=artifact_id,
        filename="notes.exe",
        mime_type="application/octet-stream",
        content=b"test",
    )

    with pytest.raises(KaryaError):
        email_builder.build(
            parameters([artifact_id]),
            [attachment],
        )
