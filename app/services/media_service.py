"""Store uploaded images as files and expose them through a public URL."""

import uuid
from pathlib import Path

from fastapi import UploadFile

from app.config import BASE_DIR, get_settings
from app.core.exceptions import AppError

MEDIA_DIR = BASE_DIR / "uploads" / "images"
MAX_IMAGE_BYTES = 10 * 1024 * 1024

SIGNATURES: list[tuple[bytes, str, str]] = [
    (b"\x89PNG\r\n\x1a\n", ".png", "image/png"),
    (b"\xff\xd8\xff", ".jpg", "image/jpeg"),
    (b"GIF87a", ".gif", "image/gif"),
    (b"GIF89a", ".gif", "image/gif"),
    (b"\x00\x00\x01\x00", ".ico", "image/x-icon"),
]

CONTENT_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}


def detect_image(content: bytes) -> tuple[str, str] | None:
    """Return the extension and media type detected from the file signature."""
    for signature, extension, media_type in SIGNATURES:
        if content.startswith(signature):
            return extension, media_type
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return ".webp", "image/webp"
    return None


def detect_inbound_file(content: bytes) -> tuple[str, str] | None:
    """Return the extension and media type for an inbound image or PDF."""
    detected = detect_image(content)
    if detected is not None:
        return detected
    if content.startswith(b"%PDF"):
        return ".pdf", "application/pdf"
    return None


class MediaService:
    """Validates uploaded images and saves them on disk."""

    async def save_image(self, upload: UploadFile, request_base_url: str = "") -> str:
        content = await upload.read(MAX_IMAGE_BYTES + 1)
        if not content:
            raise AppError("The image file is empty", 400)
        if len(content) > MAX_IMAGE_BYTES:
            raise AppError("The image must be 10 MB or smaller", 400)
        detected = detect_image(content)
        if detected is None:
            raise AppError("Use a JPG, PNG, WebP, GIF or ICO image", 400)

        extension, _ = detected
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        filename = f"{uuid.uuid4().hex}{extension}"
        (MEDIA_DIR / filename).write_bytes(content)

        base = get_settings().api_public_url.rstrip("/")
        if request_base_url and ("localhost" in base or "127.0.0.1" in base):
            request_base = request_base_url.rstrip("/")
            if "localhost" not in request_base and "127.0.0.1" not in request_base:
                base = request_base
        prefix = get_settings().api_prefix.rstrip("/")
        return f"{base}{prefix}/media/files/{filename}"

    def save_bytes(self, content: bytes) -> str:
        """Save inbound image or PDF bytes and return the public media URL."""
        if not content:
            raise AppError("The file is empty", 400)
        if len(content) > MAX_IMAGE_BYTES:
            raise AppError("The file must be 10 MB or smaller", 400)
        detected = detect_inbound_file(content)
        if detected is None:
            raise AppError("Use a JPG, PNG, WebP, GIF, ICO or PDF file", 400)
        extension, _ = detected
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        filename = f"{uuid.uuid4().hex}{extension}"
        (MEDIA_DIR / filename).write_bytes(content)
        base = get_settings().api_public_url.rstrip("/")
        prefix = get_settings().api_prefix.rstrip("/")
        return f"{base}{prefix}/media/files/{filename}"

    def resolve_file(self, filename: str) -> tuple[Path, str]:
        if "/" in filename or "\\" in filename or ".." in filename:
            raise AppError("Image not found", 404)
        extension = Path(filename).suffix.lower()
        path = MEDIA_DIR / filename
        if extension not in CONTENT_TYPES or not path.is_file():
            raise AppError("Image not found", 404)
        return path, CONTENT_TYPES[extension]
