import mimetypes
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cloudinary
import cloudinary.api
import cloudinary.uploader
import httpx
from cloudinary.exceptions import Error as CloudinaryError
from cloudinary.utils import private_download_url
from starlette.concurrency import run_in_threadpool

from app.core.config import settings

DELIVERY_TYPE = "authenticated"
CLOUDINARY_PREFIX = "cloudinary:"


class CloudinaryStorageError(RuntimeError):
    """A remote media operation failed."""


@dataclass(frozen=True)
class CloudinaryDownload:
    content: bytes
    status_code: int
    headers: dict[str, str]


def configure_cloudinary() -> None:
    cloudinary.config(
        cloud_name=settings.cloudinary_cloud_name,
        api_key=settings.cloudinary_api_key,
        api_secret=settings.cloudinary_api_secret,
        secure=True,
    )


def cloudinary_key(storage_key: str) -> tuple[str, str, str]:
    if not storage_key.startswith(CLOUDINARY_PREFIX):
        raise ValueError("Not a Cloudinary storage key")
    try:
        resource_type, file_format, public_id = storage_key[
            len(CLOUDINARY_PREFIX) :
        ].split(":", 2)
    except ValueError as exc:
        raise ValueError("Invalid Cloudinary storage key") from exc
    if resource_type not in {"image", "video", "raw"} or not public_id:
        raise ValueError("Invalid Cloudinary storage key")
    return resource_type, file_format, public_id


def storage_key(resource_type: str, file_format: str, public_id: str) -> str:
    return f"{CLOUDINARY_PREFIX}{resource_type}:{file_format or '-'}:{public_id}"


class CloudinaryStorageService:
    def __init__(self, cloud_name: str):
        self.cloud_name = cloud_name

    async def upload_file(self, public_id: str, path: Path, content_type: str) -> str:
        resource_type = (
            "image"
            if content_type.startswith("image/")
            else "video"
            if content_type.startswith(("video/", "audio/"))
            else "raw"
        )
        if resource_type == "raw" and Path(public_id).suffix == "":
            suffix = mimetypes.guess_extension(content_type) or ".bin"
            public_id += suffix
        try:
            result = await run_in_threadpool(
                cloudinary.uploader.upload,
                str(path),
                public_id=public_id,
                resource_type=resource_type,
                type=DELIVERY_TYPE,
                overwrite=False,
                unique_filename=False,
                timeout=30,
            )
        except CloudinaryError as exc:
            raise CloudinaryStorageError("Cloudinary upload failed") from exc
        return storage_key(
            result["resource_type"], result.get("format", ""), result["public_id"]
        )

    async def download_file(
        self, key: str, range_header: str | None = None
    ) -> CloudinaryDownload:
        resource_type, file_format, public_id = cloudinary_key(key)
        try:
            url = private_download_url(
                public_id,
                file_format if file_format != "-" else "",
                resource_type=resource_type,
                type=DELIVERY_TYPE,
                cloud_name=self.cloud_name,
                expires_at=int(time.time()) + 60,
            )
            request_headers = {"Range": range_header} if range_header else {}
            async with httpx.AsyncClient(
                follow_redirects=True,
                timeout=httpx.Timeout(30, connect=5),
            ) as client:
                response = await client.get(url, headers=request_headers)
        except (CloudinaryError, httpx.HTTPError, ValueError) as exc:
            raise CloudinaryStorageError("Cloudinary download failed") from exc
        if response.status_code not in {200, 206, 404, 416}:
            raise CloudinaryStorageError("Cloudinary download failed")
        forwarded = {
            name: response.headers[name]
            for name in ("content-length", "content-range", "accept-ranges")
            if name in response.headers
        }
        return CloudinaryDownload(response.content, response.status_code, forwarded)

    async def delete_file(self, key: str) -> None:
        resource_type, _, public_id = cloudinary_key(key)
        try:
            result = await run_in_threadpool(
                cloudinary.uploader.destroy,
                public_id,
                resource_type=resource_type,
                type=DELIVERY_TYPE,
                invalidate=True,
                timeout=15,
            )
        except CloudinaryError as exc:
            raise CloudinaryStorageError("Cloudinary delete failed") from exc
        if result.get("result") not in {"ok", "not found"}:
            raise CloudinaryStorageError("Cloudinary delete failed")

    def check_health(self) -> bool:
        configure_cloudinary()
        try:
            return cloudinary.api.ping(timeout=5).get("status") == "ok"
        except CloudinaryError:
            return False


@lru_cache
def get_cloudinary_storage() -> CloudinaryStorageService:
    configure_cloudinary()
    return CloudinaryStorageService(settings.cloudinary_cloud_name)
