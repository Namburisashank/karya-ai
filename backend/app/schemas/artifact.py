
from pydantic import Field

from ..core.enums import ArtifactType
from .common import ResponseSchema, UTCDateTime


class ArtifactResponse(ResponseSchema):

    id: str

    action_id: str

    artifact_type: ArtifactType

    filename: str

    mime_type: str

    file_size: int = Field(ge=0)

    checksum_sha256: str = Field(
        pattern=r"^[a-f0-9]{64}$",
    )

    created_at: UTCDateTime

    updated_at: UTCDateTime


class ArtifactListResponse(ResponseSchema):

    items: list[ArtifactResponse] = Field(
        default_factory=list,
    )

    total: int = Field(ge=0)
