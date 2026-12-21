"""Upload and serve images used by the admin panel and storefronts."""

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.core.deps import get_current_user
from app.core.exceptions import AppError, raise_http
from app.models.user import User
from app.services.media_service import MediaService

router = APIRouter(prefix="/media", tags=["media"])


class MediaUploadOut(BaseModel):
    url: str


@router.post("/images", response_model=MediaUploadOut, status_code=201)
async def upload_image(
    request: Request,
    file: UploadFile = File(...),
    _: User = Depends(get_current_user),
) -> MediaUploadOut:
    forwarded_host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    forwarded_proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    request_base_url = f"{forwarded_proto}://{forwarded_host}" if forwarded_host else ""
    try:
        url = await MediaService().save_image(file, request_base_url)
    except AppError as exc:
        raise_http(exc)
    return MediaUploadOut(url=url)


@router.get("/files/{filename}")
def get_image(filename: str) -> FileResponse:
    try:
        path, media_type = MediaService().resolve_file(filename)
    except AppError as exc:
        raise_http(exc)
    return FileResponse(
        path,
        media_type=media_type,
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )
