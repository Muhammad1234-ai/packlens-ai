import hashlib
import uuid
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from app.core.hashing import DEFAULT_CHUNK_SIZE

MediaType = Literal["image", "video"]

SNIFF_BYTES = 128

MP4_BRANDS = frozenset(
    {
        b"isom",
        b"iso2",
        b"iso3",
        b"iso4",
        b"iso5",
        b"iso6",
        b"mp41",
        b"mp42",
        b"avc1",
        b"M4V ",
        b"m4v ",
        b"MSNV",
        b"dash",
        b"f4v ",
    }
)


class AsyncReadable(Protocol):
    async def read(self, size: int = -1) -> bytes: ...


class MediaValidationError(Exception):
    """Base error raised when an uploaded file fails ingestion guardrails."""

    def __init__(self, message: str, *, error_code: str, http_status: int) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.http_status = http_status


class EmptyFileError(MediaValidationError):
    def __init__(self, message: str = "Uploaded file is empty.") -> None:
        super().__init__(message, error_code="empty_file", http_status=400)


class UnsupportedMediaError(MediaValidationError):
    def __init__(
        self,
        message: str = (
            "Unsupported file signature. Allowed formats: JPEG, PNG, WebP, MP4, MOV, WebM."
        ),
    ) -> None:
        super().__init__(message, error_code="unsupported_media_type", http_status=415)


class PayloadTooLargeError(MediaValidationError):
    def __init__(self, *, media_type: MediaType, max_bytes: int) -> None:
        max_mb = max_bytes / (1024 * 1024)
        super().__init__(
            f"{media_type.capitalize()} exceeds the maximum allowed size ({max_mb:.1f} MB).",
            error_code="payload_too_large",
            http_status=413,
        )


@dataclass(frozen=True, slots=True)
class DetectedMedia:
    media_type: MediaType
    mime_type: str
    extension: str


@dataclass(frozen=True, slots=True)
class ValidatedUpload:
    temp_path: Path
    media_type: MediaType
    mime_type: str
    file_size_bytes: int
    file_hash: str
    original_filename: str | None


def detect_media_type(header: bytes) -> DetectedMedia | None:
    """Detect allowed image/video formats strictly from magic bytes."""
    if header.startswith(b"\xff\xd8\xff"):
        return DetectedMedia(media_type="image", mime_type="image/jpeg", extension=".jpg")

    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return DetectedMedia(media_type="image", mime_type="image/png", extension=".png")

    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return DetectedMedia(media_type="image", mime_type="image/webp", extension=".webp")

    # ISO BMFF check: inspect major brand so HEIC/AVIF images are not treated as MP4 videos
    if len(header) >= 12 and header[4:8] == b"ftyp":
        brand = header[8:12]
        if brand == b"qt  ":
            return DetectedMedia(
                media_type="video", mime_type="video/quicktime", extension=".mov"
            )
        if brand in MP4_BRANDS:
            return DetectedMedia(
                media_type="video", mime_type="video/mp4", extension=".mp4"
            )

    if header.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in header[:SNIFF_BYTES].lower():
        return DetectedMedia(media_type="video", mime_type="video/webm", extension=".webm")

    return None


def sanitize_filename(filename: str | None) -> str | None:
    """Strip directory paths (Windows or Unix) for safe metadata storage."""
    if not filename:
        return None
    cleaned = filename.replace("\\", "/").split("/")[-1].strip()
    return cleaned[:255] or None


def cleanup_temp_file(path: Path | None) -> None:
    """Remove a temporary upload file without raising if it is already gone."""
    if path is None:
        return
    with suppress(OSError):
        path.unlink(missing_ok=True)


async def validate_and_store_upload(
    reader: AsyncReadable,
    *,
    tmp_dir: Path,
    max_image_bytes: int,
    max_video_bytes: int,
    original_filename: str | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> ValidatedUpload:
    """Stream an upload in bounded chunks, verify magic bytes, enforce size, and hash on the fly."""
    max_overall = max(max_image_bytes, max_video_bytes)
    header_buf = bytearray()

    while len(header_buf) < SNIFF_BYTES:
        read_size = min(chunk_size, max_overall + 1 - len(header_buf))
        if read_size <= 0:
            break
        chunk = await reader.read(read_size)
        if not chunk:
            break
        header_buf.extend(chunk)

    if not header_buf:
        raise EmptyFileError()

    detected = detect_media_type(bytes(header_buf[:SNIFF_BYTES]))
    if detected is None:
        raise UnsupportedMediaError()

    max_allowed = max_image_bytes if detected.media_type == "image" else max_video_bytes
    if len(header_buf) > max_allowed:
        raise PayloadTooLargeError(media_type=detected.media_type, max_bytes=max_allowed)

    tmp_dir.mkdir(parents=True, exist_ok=True)
    temp_path = tmp_dir / f"{uuid.uuid4().hex}{detected.extension}"
    digest = hashlib.sha256()
    total_bytes = len(header_buf)

    try:
        with temp_path.open("wb") as out_file:
            out_file.write(header_buf)
            digest.update(header_buf)

            while True:
                remaining = max_allowed - total_bytes
                read_size = min(chunk_size, max(1, remaining + 1))
                chunk = await reader.read(read_size)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_allowed:
                    raise PayloadTooLargeError(
                        media_type=detected.media_type, max_bytes=max_allowed
                    )
                digest.update(chunk)
                out_file.write(chunk)
    except BaseException:
        # `with` block closes the handle before unlink (required on Windows)
        cleanup_temp_file(temp_path)
        raise

    return ValidatedUpload(
        temp_path=temp_path,
        media_type=detected.media_type,
        mime_type=detected.mime_type,
        file_size_bytes=total_bytes,
        file_hash=digest.hexdigest(),
        original_filename=sanitize_filename(original_filename),
    )