from pathlib import PurePosixPath
import re
from urllib.parse import quote
from uuid import UUID

import httpx

from app.services.supabase_client import SupabaseUserClient

_SAFE_CHAR_RE = re.compile(r"[^A-Za-z0-9._-]+")
_MULTI_UNDERSCORE_RE = re.compile(r"_+")


class StorageServiceError(Exception):
    """Base error for Supabase Storage operations."""


class StorageConfigurationError(StorageServiceError):
    """Raised when storage configuration is missing or invalid."""


class StorageBucketNotFoundError(StorageConfigurationError):
    """Raised when the configured private storage bucket does not exist."""


class StoragePermissionError(StorageServiceError):
    """Raised when Supabase Storage rejects access due to RLS or token permissions."""


class StorageConflictError(StorageServiceError):
    """Raised when a storage object already exists at the target path."""


class StorageObjectNotFoundError(StorageServiceError):
    """Raised when a target object does not exist in the private storage bucket."""


class StorageOperationError(StorageServiceError):
    """Raised when an upstream Supabase Storage request fails."""


def sanitize_filename(filename: str) -> str:
    """Return a safe single-segment filename without path traversal or control characters."""
    raw = filename.replace("\\", "/").strip()
    leaf = PurePosixPath(raw).name
    if not leaf or leaf in (".", ".."):
        return "document"

    cleaned = _SAFE_CHAR_RE.sub("_", leaf)
    cleaned = _MULTI_UNDERSCORE_RE.sub("_", cleaned).strip("._")
    if not cleaned:
        return "document"

    if len(cleaned) > 120:
        stem, dot, ext = cleaned.rpartition(".")
        if dot and ext and len(ext) <= 12:
            max_stem = 120 - len(ext) - 1
            cleaned = f"{stem[:max_stem]}.{ext}"
        else:
            cleaned = cleaned[:120]

    return cleaned


def build_private_storage_path(
    *,
    user_id: str,
    poem_id: UUID,
    document_id: UUID,
    filename: str,
) -> str:
    """Construct an isolated, unique server-side storage object key."""
    safe_user = user_id.strip().strip("/")
    if not safe_user or "/" in safe_user or ".." in safe_user:
        raise StorageConfigurationError("Invalid authenticated user identifier for storage path.")
    safe_name = sanitize_filename(filename)
    return f"{safe_user}/{poem_id}/{document_id}/{safe_name}"


def _is_bucket_not_found(status_code: int, body_text: str) -> bool:
    lowered = body_text.lower()
    return status_code in (400, 404) and ("bucket not found" in lowered or "no such bucket" in lowered)


class SupabaseStorageService:
    """Private Supabase Storage service scoped strictly to the caller's SupabaseUserClient.

    Never creates or alters buckets and never exposes signed or public download URLs.
    """

    def __init__(self, *, client: SupabaseUserClient, bucket: str) -> None:
        if not isinstance(client, SupabaseUserClient):
            raise StorageConfigurationError(
                "SupabaseStorageService requires an authenticated SupabaseUserClient."
            )
        cleaned_bucket = bucket.strip()
        if not cleaned_bucket:
            raise StorageConfigurationError("SUPABASE_STORAGE_BUCKET must not be empty.")
        self._client = client
        self._bucket = cleaned_bucket

    @property
    def bucket(self) -> str:
        return self._bucket

    def _object_url(self, object_path: str) -> str:
        cleaned = object_path.lstrip("/")
        if not cleaned or ".." in cleaned.split("/"):
            raise StorageConfigurationError("Invalid storage object path.")
        encoded_bucket = quote(self._bucket, safe="")
        encoded_path = quote(cleaned, safe="/")
        return f"/storage/v1/object/{encoded_bucket}/{encoded_path}"

    async def upload_bytes(
        self,
        *,
        object_path: str,
        data: bytes,
        content_type: str,
    ) -> str:
        """Upload raw document bytes to the configured private Supabase Storage bucket."""
        url = self._object_url(object_path)
        try:
            async with self._client.create_http_client() as http:
                response = await http.post(
                    url,
                    headers={
                        "Content-Type": content_type,
                        "x-upsert": "false",
                    },
                    content=data,
                )
        except httpx.HTTPError as exc:
            raise StorageOperationError("Failed to communicate with Supabase Storage.") from exc

        if _is_bucket_not_found(response.status_code, response.text):
            raise StorageBucketNotFoundError(
                f"Configured private storage bucket '{self._bucket}' does not exist."
            )
        if response.status_code in (401, 403):
            raise StoragePermissionError("Storage upload rejected by bucket authorization policy.")
        if response.status_code == 409 or (
            response.status_code == 400 and "already exists" in response.text.lower()
        ):
            raise StorageConflictError("A stored file already exists at this storage path.")
        if response.status_code >= 400:
            raise StorageOperationError(
                f"Supabase Storage upload failed with status {response.status_code}."
            )

        return object_path

    async def download_bytes(self, *, object_path: str) -> bytes:
        """Download raw object bytes internally from the private Supabase Storage bucket."""
        url = self._object_url(object_path)
        try:
            async with self._client.create_http_client() as http:
                response = await http.get(url)
        except httpx.HTTPError as exc:
            raise StorageOperationError("Failed to communicate with Supabase Storage.") from exc

        if _is_bucket_not_found(response.status_code, response.text):
            raise StorageBucketNotFoundError(
                f"Configured private storage bucket '{self._bucket}' does not exist."
            )
        if response.status_code == 404:
            raise StorageObjectNotFoundError(
                "Retained source document object was not found in private storage."
            )
        if response.status_code in (401, 403):
            raise StoragePermissionError("Storage download rejected by bucket authorization policy.")
        if response.status_code >= 400:
            raise StorageOperationError(
                f"Supabase Storage download failed with status {response.status_code}."
            )
        return response.content

    async def delete_object(
        self,
        *,
        object_path: str,
        ignore_missing_object: bool = True,
    ) -> None:
        """Delete an object from the configured private Supabase Storage bucket."""
        url = self._object_url(object_path)
        try:
            async with self._client.create_http_client() as http:
                response = await http.delete(url)
        except httpx.HTTPError as exc:
            raise StorageOperationError("Failed to reach Supabase Storage for deletion.") from exc

        if _is_bucket_not_found(response.status_code, response.text):
            raise StorageBucketNotFoundError(
                f"Configured private storage bucket '{self._bucket}' does not exist."
            )
        if response.status_code == 404 and ignore_missing_object:
            return
        if response.status_code in (401, 403):
            raise StoragePermissionError("Storage deletion rejected by bucket authorization policy.")
        if response.status_code >= 400:
            raise StorageOperationError(
                f"Supabase Storage deletion failed with status {response.status_code}."
            )
