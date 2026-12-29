"""Open or upload one stored file through a private link (fork, add-only).

The link is the permission: see services/yvos/file_links.py. The bucket itself
is never reachable from outside.
"""

import asyncio
import re
import tempfile
from collections.abc import Iterator
from functools import lru_cache
from pathlib import PurePosixPath
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from minio.error import S3Error

from api.enums import StorageBackend
from api.services.filesystem.minio import MinioFileSystem
from api.services.storage import get_storage_for_backend, storage_fs
from api.services.yvos import file_links

router = APIRouter(prefix=file_links.PATH, include_in_schema=False)

_CHUNK = 256 * 1024
_IN_MEMORY = 1024 * 1024
_RANGE = re.compile(r"bytes=(\d*)-(\d*)")

# Files come from customers and are served from the dashboard's own address, so
# the type is decided here and only these may open in the browser. Anything
# else, such as a web page, is always saved instead of shown.
_VIEWABLE = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".webm": "audio/webm",
    ".txt": "text/plain; charset=utf-8",
}
_HEADERS = {
    "Accept-Ranges": "bytes",
    # Never kept by the tunnel's cache, where it would outlive the link.
    "Cache-Control": "private, no-store",
    # The browser's own player needs its style and the file; nothing may run.
    "Content-Security-Policy": (
        "sandbox; default-src 'none'; media-src 'self'; style-src 'unsafe-inline'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


@lru_cache(maxsize=1)
def _minio() -> MinioFileSystem:
    if isinstance(storage_fs, MinioFileSystem):
        return storage_fs
    return get_storage_for_backend(StorageBackend.MINIO.value)


def _allowed(token: str, action: str) -> file_links.FileLink:
    link = file_links.read_link(token, action) if file_links.public_origin() else None
    if link is None:
        raise HTTPException(
            status_code=403, detail="This link is not valid or has expired"
        )
    return link


def _range(header: str | None, size: int) -> tuple[int, int] | None:
    """First and last byte asked for, or None for the whole file."""
    match = _RANGE.fullmatch(header.strip()) if header else None
    if match is None or match.group(1, 2) == ("", ""):
        return None
    first, last = match.groups()
    if first:
        start, end = int(first), min(int(last) if last else size - 1, size - 1)
        if last and int(last) < int(first):
            return None
    else:
        start, end = max(size - int(last), 0), size - 1
    if start > end:
        raise HTTPException(
            status_code=416,
            detail="That part of the file does not exist",
            headers={"Content-Range": f"bytes */{size}"},
        )
    return start, end


def _read(fs: MinioFileSystem, key: str, start: int, length: int) -> Iterator[bytes]:
    if not length:
        return
    reply = fs.client.get_object(fs.bucket_name, key, offset=start, length=length)
    try:
        yield from reply.stream(_CHUNK)
    finally:
        reply.close()
        reply.release_conn()


@router.api_route("/{name}", methods=["GET", "HEAD"])
async def open_file(name: str, request: Request, link: str = Query()) -> Response:
    allowed = _allowed(link, file_links.READ)
    fs = await asyncio.to_thread(_minio)
    try:
        stat = await asyncio.to_thread(
            fs.client.stat_object, fs.bucket_name, allowed.key
        )
    except S3Error as error:
        if error.code in ("NoSuchKey", "NoSuchObject"):
            raise HTTPException(status_code=404, detail="File not found")
        raise

    part = _range(request.headers.get("range"), stat.size)
    start, end = part or (0, stat.size - 1)
    length = end - start + 1
    path = PurePosixPath(allowed.key)
    viewable = _VIEWABLE.get(path.suffix.lower())
    shown = "inline" if viewable and allowed.inline else "attachment"
    headers = {
        **_HEADERS,
        "Content-Length": str(length),
        "Content-Disposition": f"{shown}; filename*=UTF-8''{quote(path.name, safe='')}",
    }
    if part:
        headers["Content-Range"] = f"bytes {start}-{end}/{stat.size}"
    status = 206 if part else 200
    media_type = viewable or "application/octet-stream"
    if request.method == "HEAD":
        return Response(status_code=status, headers=headers, media_type=media_type)
    return StreamingResponse(
        _read(fs, allowed.key, start, length),
        status_code=status,
        headers=headers,
        media_type=media_type,
    )


@router.put("/{name}")
async def upload_file(name: str, request: Request, link: str = Query()) -> Response:
    allowed = _allowed(link, file_links.WRITE)
    limit = allowed.max_size or file_links.MAX_UPLOAD_BYTES
    size = 0
    # Kept aside until complete, so a dropped upload never leaves half a file.
    with tempfile.SpooledTemporaryFile(max_size=_IN_MEMORY) as body:
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                raise HTTPException(status_code=413, detail="The file is too large")
            await asyncio.to_thread(body.write, chunk)
        body.seek(0)
        fs = await asyncio.to_thread(_minio)
        await asyncio.to_thread(
            fs.client.put_object,
            fs.bucket_name,
            allowed.key,
            body,
            size,
            content_type=allowed.content_type or "application/octet-stream",
        )
    return Response(status_code=200)
