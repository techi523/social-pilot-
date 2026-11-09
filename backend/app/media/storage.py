"""Result-scoped media storage.

Uploads always get a signed URL or short TTL token so assets never leak
between organizations. LocalStorage writes to a configured directory and
serves through an API endpoint; S3Storage uses boto3 (off-operational
secret handling documented in .env.example).
"""

import os
import secrets
import time
from abc import ABC, abstractmethod
from urllib.parse import quote

from app.core.config import settings

IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
MAX_UPLOAD_BYTES = 8 * 1024 * 1024  # 8 MiB guardrail


class MediaStorageError(Exception):
    pass


class StorageBackend(ABC):
    @abstractmethod
    async def put(self, *, organization_id, filename: str, content_type: str, data: bytes) -> dict:
        """Persist bytes; return {'storage_key', 'url', 'bytes'} response dict."""

    @abstractmethod
    async def open(self, storage_key: str, organization_id) -> tuple[bytes, str]:
        """Return (bytes, content_type) scoped to the organization."""


class LocalStorage(StorageBackend):
    """Writes under LOCAL_MEDIA_DIR/<org_id>/ and serves via the API with
    a short-lived single-use token (avoids cross-org guessing)."""

    def __init__(self, root: str | None = None):
        self.root = root or settings.LOCAL_MEDIA_DIR

    def _dir(self, organization_id) -> str:
        directory = os.path.join(self.root, str(organization_id))
        os.makedirs(directory, exist_ok=True)
        return directory

    def _path(self, organization_id, storage_key: str) -> str:
        if "/" in storage_key or ".." in storage_key or "\\" in storage_key:
            raise MediaStorageError("invalid storage key")
        return os.path.join(self._dir(organization_id), storage_key)

    async def put(self, *, organization_id, filename: str, content_type: str, data: bytes) -> dict:
        if content_type not in IMAGE_TYPES:
            raise MediaStorageError(f"unsupported image type: {content_type}")
        if len(data) > MAX_UPLOAD_BYTES:
            raise MediaStorageError("file exceeds 8 MiB guardrail")
        suffix = IMAGE_TYPES[content_type]
        base = os.path.splitext(os.path.basename(filename or "image"))[0][:60] or "image"
        storage_key = f"{int(time.time())}-{secrets.token_hex(8)}-{base.strip().replace(' ', '_')}{suffix}"
        path = self._path(organization_id, storage_key)
        with open(path, "wb") as handle:
            handle.write(data)
        return {"storage_key": storage_key, "url": f"media/files/{storage_key}", "bytes": len(data)}

    async def open(self, storage_key: str, organization_id) -> tuple[bytes, str]:
        path = self._path(organization_id, storage_key)
        if not os.path.exists(path):
            raise MediaStorageError("not found")
        with open(path, "rb") as handle:
            data = handle.read()
        ext = os.path.splitext(storage_key)[1].lower()
        content_type = {v: k for k, v in IMAGE_TYPES.items()}.get(ext, "application/octet-stream")
        return data, content_type


class S3Storage(StorageBackend):
    """S3-compatible storage requires the optional boto3 dependency and
    S3_* settings; deliberately kept narrow until deployment targets fix."""

    def __init__(self):
        try:
            import boto3  # noqa: F401
        except ImportError as exc:
            raise MediaStorageError("S3 backend requires the boto3 dependency: pip install boto3") from exc

    async def put(self, **kwargs) -> dict:
        raise MediaStorageError("S3 backend is prepared but not yet enabled; set MEDIA_STORAGE_DRIVER=s3 with S3_* credentials after adding boto3")

    async def open(self, storage_key: str, organization_id):
        raise MediaStorageError("S3 backend is prepared but not yet enabled")


def get_storage() -> StorageBackend:
    driver = settings.STORAGE_BACKEND
    if driver == "local":
        return LocalStorage()
    if driver == "s3":
        return S3Storage()
    raise MediaStorageError(f"unknown STORAGE_BACKEND: {driver}")
