from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.exceptions import KaryaError
from ..db.session import get_db

from ..services.artifact_service import ArtifactService

from .dev_auth import get_dev_user_id


router = APIRouter(
    prefix="/artifacts",
    tags=["Artifacts"],
)


@router.get("/{artifact_id}/download")
def download_artifact(
    artifact_id: UUID,
    user_id: str = Depends(get_dev_user_id),
    db: Session = Depends(get_db),
):

    service = ArtifactService(
        artifact_root=get_settings().ARTIFACT_DIR,
    )

    try:

        try:
            artifact = service.read_verified_document(
                db,
                user_id=user_id,
                artifact_id=str(artifact_id),
            )
        except KaryaError as error:
            if error.code != "ARTIFACT_NOT_FOUND":
                raise

            artifact = service.read_verified_email(
                db,
                user_id=user_id,
                artifact_id=str(artifact_id),
            )

    except KaryaError as error:

        raise HTTPException(
            status_code=error.status_code,
            detail={
                "code": error.code,
                "message": error.message,
            },
            headers={"Cache-Control": "no-store"},
        ) from None

    return Response(
        content=artifact.content,
        media_type=artifact.mime_type,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{artifact.filename}"'
            ),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
