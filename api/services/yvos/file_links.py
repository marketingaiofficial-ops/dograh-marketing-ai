"""Private, expiring links to stored files (fork, add-only).

MinIO's own links are plain addresses of a bucket that anyone who can reach it
may read, change and empty, so MinIO must stay reachable from this machine
only. With YVOS_FILE_LINKS_URL set to the API's public origin, the links
handed to browsers point at this API instead (routes/yvos_files.py). Each one
is signed for one file, one action and one end time. Unset, nothing changes.
"""

import base64
import hmac
import json
import os
import time
from dataclasses import asdict, dataclass
from urllib.parse import quote, urlsplit

from loguru import logger

from api.constants import OSS_JWT_SECRET
from api.services.filesystem.minio import MinioFileSystem

API_PREFIX = "/api/v1"
PATH = "/public/yvos/files"
READ, WRITE = "get", "put"
MAX_UPLOAD_BYTES = 100_000_000

_MIN_SECRET_LENGTH = 16
_DEFAULT_SECRET = "change-me-in-production"


@dataclass(frozen=True)
class FileLink:
    """What one link allows. Every field is covered by the signature."""

    action: str
    key: str
    expires_at: int
    inline: bool = False
    content_type: str | None = None
    max_size: int | None = None


def _signature(body: str) -> str:
    # A key of its own, so a file link can never pass for a sign-in token.
    key = hmac.digest(OSS_JWT_SECRET.encode(), b"yvos-file-links-v1", "sha256")
    return _b64(hmac.digest(key, body.encode(), "sha256"))


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def make_url(origin: str, link: FileLink) -> str:
    body = _b64(json.dumps(asdict(link), separators=(",", ":")).encode())
    # The name is only there so a saved file gets a sensible one.
    name = quote(link.key.rsplit("/", 1)[-1] or "file", safe="")
    return f"{origin}{API_PREFIX}{PATH}/{name}?link={body}.{_signature(body)}"


def read_link(token: str, action: str) -> FileLink | None:
    """The link a token stands for, or None unless it is ours, unexpired and
    made for this action."""
    body, _, signature = token.partition(".")
    if not hmac.compare_digest(signature.encode(), _signature(body).encode()):
        return None
    link = FileLink(
        **json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    )
    if link.action != action or link.expires_at <= time.time():
        return None
    return link


def public_origin() -> str | None:
    """Where links should point, or None when the feature is off."""
    value = (os.getenv("YVOS_FILE_LINKS_URL") or "").strip().rstrip("/")
    if not value:
        return None
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.path:
        logger.error("YVOS_FILE_LINKS_URL must be an origin such as https://x.com")
        return None
    if OSS_JWT_SECRET == _DEFAULT_SECRET or len(OSS_JWT_SECRET) < _MIN_SECRET_LENGTH:
        logger.error("File links stay off: OSS_JWT_SECRET is not a real secret")
        return None
    return value


def use_file_links() -> bool:
    """Hand browsers our signed links wherever MinIO's own would be used."""
    origin = public_origin()
    if origin is None:
        return False

    internal_url = MinioFileSystem.aget_signed_url

    async def aget_signed_url(
        self,
        file_path: str,
        expiration: int = 3600,
        force_inline: bool = False,
        use_internal_endpoint: bool = False,
    ) -> str | None:
        if use_internal_endpoint:
            return await internal_url(
                self, file_path, expiration, force_inline, use_internal_endpoint
            )
        expires_at = int(time.time()) + expiration
        return make_url(origin, FileLink(READ, file_path, expires_at, force_inline))

    async def aget_presigned_put_url(
        self,
        file_path: str,
        expiration: int = 900,
        content_type: str = "text/csv",
        max_size: int = 10_485_760,
    ) -> str | None:
        expires_at = int(time.time()) + expiration
        return make_url(
            origin,
            FileLink(
                WRITE,
                file_path,
                expires_at,
                content_type=content_type,
                max_size=min(max_size or MAX_UPLOAD_BYTES, MAX_UPLOAD_BYTES),
            ),
        )

    MinioFileSystem.aget_signed_url = aget_signed_url
    MinioFileSystem.aget_presigned_put_url = aget_presigned_put_url
    logger.info(f"Stored files open through private links on {origin}")
    return True
