from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
)

from ..core.exceptions import KaryaError
from ..schemas.voice import (
    VoiceLanguage,
    TranscriptionResponse,
)
from ..services.stt_service import (
    MAX_AUDIO_BYTES,
    stt_service,
)
from .dev_auth import get_dev_user_id


router = APIRouter(
    prefix="/voice",
    tags=["Voice"],
)


@router.post(
    "/transcribe",
    response_model=TranscriptionResponse,
)
def transcribe_audio(
    response: Response,
    audio: UploadFile = File(...),
    language: VoiceLanguage = Form("unknown"),
    user_id: str = Depends(get_dev_user_id),
):

    response.headers["Cache-Control"] = "no-store"

    try:

        content = audio.file.read(
            MAX_AUDIO_BYTES + 1
        )

        return stt_service.transcribe(
            audio=content,
            content_type=audio.content_type or "",
            language=language,
        )

    except KaryaError as exc:

        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "code": exc.code,
                "message": exc.message,
                "retryable": exc.retryable,
            },
            headers={
                "Cache-Control": "no-store"
            },
        ) from None

    finally:
        audio.file.close()


from ..schemas.voice import SynthesisRequest
from ..services.tts_service import tts_service


@router.post(
    "/synthesize",
    response_class=Response,
    responses={
        200: {
            "content": {
                "audio/wav": {
                    "schema": {
                        "type": "string",
                        "format": "binary",
                    }
                }
            },
            "description": "Generated speech audio",
        }
    },
)
def synthesize_speech(
    request: SynthesisRequest,
    user_id: str = Depends(get_dev_user_id),
):

    try:

        result = tts_service.synthesize(request)

        return Response(
            content=result.audio,
            media_type="audio/wav",
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": (
                    'inline; filename="karya-speech.wav"'
                ),
                "X-Karya-Model": result.model,
                "X-Karya-Language": result.language_code,
                "X-Karya-Speaker": result.speaker,
                "X-Karya-Latency-Ms": str(
                    result.latency_ms
                ),
            },
        )

    except KaryaError as exc:

        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "code": exc.code,
                "message": exc.message,
                "retryable": exc.retryable,
            },
            headers={
                "Cache-Control": "no-store"
            },
        ) from None
