from email.message import EmailMessage
from email.policy import SMTP

from ..schemas.tool_parameters import PrepareEmailParameters
from ..services.artifact_storage import DOCX_MIME_TYPE
from ..agent.result_policy import MAX_ARTIFACT_BYTES
from ..core.exceptions import KaryaError


class EmailBuilder:

    def build(
        self,
        parameters: PrepareEmailParameters,
        attachments=(),
    ) -> bytes:

        parameters = PrepareEmailParameters.model_validate(
            parameters.model_dump(mode="python")
        )

        attachments = tuple(attachments)

        expected = {
            str(value)
            for value in parameters.attachment_artifact_ids
        }

        actual = {
            item.artifact_id
            for item in attachments
        }

        if expected != actual or len(actual) != len(attachments):
            raise KaryaError(
                "Email attachments do not match verified inputs.",
                "INVALID_EMAIL_ATTACHMENTS",
                422,
            )

        message = EmailMessage(policy=SMTP)

        message["To"] = parameters.recipient
        message["Subject"] = parameters.subject

        message.set_content(
            parameters.body,
            charset="utf-8",
        )

        total_size = 0

        for item in attachments:

            if item.mime_type != DOCX_MIME_TYPE:
                raise KaryaError(
                    "Unsupported attachment type.",
                    "INVALID_EMAIL_ATTACHMENT",
                    422,
                )

            total_size += len(item.content)

            if total_size > 17 * 1024 * 1024:
                raise KaryaError(
                    "Email attachments are too large.",
                    "EMAIL_SIZE_LIMIT",
                    422,
                )

            maintype, subtype = item.mime_type.split("/", 1)

            message.add_attachment(
                item.content,
                maintype=maintype,
                subtype=subtype,
                filename=item.filename,
            )

        content = message.as_bytes()

        if len(content) > MAX_ARTIFACT_BYTES:
            raise KaryaError(
                "Email draft is too large.",
                "EMAIL_SIZE_LIMIT",
                422,
            )

        return content


email_builder = EmailBuilder()
