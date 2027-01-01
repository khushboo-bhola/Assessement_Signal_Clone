import mimetypes
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from app.core.config import UPLOAD_DIR, settings

CHUNK = 65536


class DatabaseAttachmentResponse(FileResponse):
    """Serve stored bytes with the same Range and disposition behavior as disk files."""

    def __init__(self, data: bytes, **kwargs):
        super().__init__("", **kwargs)
        self.data = data

    async def __call__(self, scope, receive, send):
        with TemporaryDirectory(dir=UPLOAD_DIR) as directory:
            path = Path(directory) / "attachment"
            await run_in_threadpool(path.write_bytes, self.data)
            self.path = path
            # The response owns the temporary file, even on a disconnected client.
            extensions = dict(scope.get("extensions", {}))
            extensions.pop("http.response.pathsend", None)
            await super().__call__({**scope, "extensions": extensions}, receive, send)


ACTIVE_EXTENSIONS = {".html", ".htm", ".svg", ".js", ".mjs", ".xml", ".xhtml"}
ACTIVE_MIMES = {
    "text/html",
    "image/svg+xml",
    "text/javascript",
    "application/javascript",
    "application/xhtml+xml",
    "application/xml",
    "text/xml",
}
GENERIC_MIME = "application/octet-stream"


def filename(raw: str | None) -> str:
    value = (raw or "attachment").replace("\\", "/").split("/")[-1]
    value = re.sub(r"[\x00-\x1f\x7f]", "", value).strip(" .")
    if len(value) > 120:
        suffix = Path(value).suffix
        if suffix and len(suffix) < 20:
            stem = value[: 120 - len(suffix)].rstrip(" .")
            value = f"{stem or 'attachment'}{suffix}"[:120]
        else:
            value = value[:120].rstrip(" .")
    return value or "attachment"


def classify(data: bytes, name: str, requested: str, content_type: str | None):
    declared = (content_type or "").partition(";")[0].strip().lower()
    extension = Path(name).suffix.lower()
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        raster = "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        raster = "image/jpeg"
    elif data.startswith((b"GIF87a", b"GIF89a")):
        raster = "image/gif"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        raster = "image/webp"
    else:
        raster = None

    if requested == "image" and raster and extension not in ACTIVE_EXTENSIONS:
        return "image", raster
    if (
        not re.fullmatch(r"[a-z0-9!#$&^_.+-]+/[a-z0-9!#$&^_.+-]+", declared)
        or len(declared) > 100
        or declared == GENERIC_MIME
    ):
        declared = mimetypes.guess_type(name)[0] or GENERIC_MIME
    return "file", download_mime(name, raster or declared)


def download_mime(name: str, mime: str) -> str:
    if Path(name).suffix.lower() in ACTIVE_EXTENSIONS or mime in ACTIVE_MIMES:
        return GENERIC_MIME
    return mime


def target(key: str) -> Path:
    root = UPLOAD_DIR.resolve()
    path = (root / key).resolve()
    if not path.is_relative_to(root):
        raise HTTPException(404, "Attachment unavailable")
    return path


def cloudinary_public_id(namespace: str, owner_id: str) -> str:
    return f"signal/{namespace}/{owner_id}/{uuid4().hex}"


async def save(upload: UploadFile, requested: str) -> tuple[str, str, str, int, str]:
    if requested not in {"image", "file"}:
        raise HTTPException(400, "Invalid attachment type")
    name = filename(upload.filename)
    limit = settings.max_file_size_mb * 1024 * 1024
    first = await upload.read(CHUNK)
    if not first:
        raise HTTPException(400, "Empty attachment")
    actual_type, mime = classify(first, name, requested, upload.content_type)
    key = str(uuid4())
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = target(key)
    size = 0
    try:
        with path.open("xb") as output:
            os.chmod(path, 0o600)
            chunk = first
            while chunk:
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, "Attachment exceeds size limit")
                await run_in_threadpool(output.write, chunk)
                chunk = await upload.read(CHUNK)
        return key, name, mime, size, actual_type
    except BaseException:
        path.unlink(missing_ok=True)
        raise
