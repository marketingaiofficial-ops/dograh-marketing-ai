"""Private, expiring links to stored files (fork, add-only)."""

from __future__ import annotations

import base64
import json
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from minio.error import S3Error

from api.routes import yvos_files
from api.services.filesystem.minio import MinioFileSystem
from api.services.yvos import file_links
from api.services.yvos.file_links import READ, WRITE, FileLink

ORIGIN = "https://voice.example.com"
AUDIO = bytes(range(256)) * 40
KEY = "recordings/7.wav"


class _Reply:
    def __init__(self, data: bytes):
        self.data = data

    def stream(self, size):
        for i in range(0, len(self.data), size):
            yield self.data[i : i + size]

    def close(self): ...

    def release_conn(self): ...


class _Bucket:
    """The three MinIO client calls the routes use."""

    def __init__(self):
        self.files = {KEY: AUDIO}

    def stat_object(self, bucket, key):
        if key not in self.files:
            raise S3Error("NoSuchKey", "gone", key, "1", "1", None)
        return SimpleNamespace(size=len(self.files[key]))

    def get_object(self, bucket, key, offset=0, length=0):
        return _Reply(self.files[key][offset : offset + length])

    def put_object(self, bucket, key, data, length, content_type):
        self.files[key] = data.read()
        assert len(self.files[key]) == length


@pytest.fixture
def bucket(monkeypatch):
    bucket = _Bucket()
    monkeypatch.setenv("YVOS_FILE_LINKS_URL", ORIGIN)
    monkeypatch.setattr(file_links, "OSS_JWT_SECRET", "a-real-secret-for-the-tests")
    monkeypatch.setattr(
        yvos_files, "_minio", lambda: SimpleNamespace(client=bucket, bucket_name="b")
    )
    # Restored after the test, because use_file_links replaces them.
    for name in ("aget_signed_url", "aget_presigned_put_url"):
        monkeypatch.setattr(MinioFileSystem, name, getattr(MinioFileSystem, name))
    return bucket


@pytest.fixture
async def client(bucket):
    app = FastAPI()
    app.include_router(yvos_files.router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app), base_url=ORIGIN) as client:
        yield client


def _url(key=KEY, action=READ, ttl=60, **extra) -> str:
    return file_links.make_url(
        ORIGIN, FileLink(action, key, int(time.time()) + ttl, **extra)
    )


def _storage() -> MinioFileSystem:
    fs = MinioFileSystem.__new__(MinioFileSystem)
    fs.bucket_name, fs.endpoint, fs.secure = "voice-audio", "minio:9000", False
    fs.public_endpoint = "http://localhost:9000"
    return fs


async def test_off_by_default_keeps_the_original_links(bucket, monkeypatch):
    monkeypatch.delenv("YVOS_FILE_LINKS_URL")
    assert file_links.use_file_links() is False
    fs = _storage()
    assert await fs.aget_signed_url(KEY) == f"http://localhost:9000/voice-audio/{KEY}"
    assert (
        await fs.aget_presigned_put_url(KEY)
        == f"http://localhost:9000/voice-audio/{KEY}"
    )


@pytest.mark.parametrize("secret", ["change-me-in-production", "short", ""])
async def test_stays_off_without_a_real_secret(bucket, client, monkeypatch, secret):
    url = _url()
    monkeypatch.setattr(file_links, "OSS_JWT_SECRET", secret)
    assert file_links.use_file_links() is False
    assert (await client.get(url)).status_code == 403


@pytest.mark.parametrize("value", ["voice.example.com", "ftp://x.com", "https://x/y"])
def test_a_wrong_address_keeps_it_off(bucket, monkeypatch, value):
    monkeypatch.setenv("YVOS_FILE_LINKS_URL", value)
    assert file_links.use_file_links() is False


async def test_storage_hands_out_links_that_work(bucket, client):
    assert file_links.use_file_links() is True
    fs = _storage()
    url = await fs.aget_signed_url(KEY, expiration=60)
    assert url.startswith(f"{ORIGIN}/api/v1/public/yvos/files/7.wav?link=")
    reply = await client.get(url)
    assert (reply.status_code, reply.content) == (200, AUDIO)

    upload = await fs.aget_presigned_put_url(
        "knowledge_base/1/u/मेनू #1.pdf", content_type="application/pdf", max_size=10
    )
    assert (await client.put(upload, content=b"%PDF")).status_code == 200
    assert bucket.files["knowledge_base/1/u/मेनू #1.pdf"] == b"%PDF"


async def test_the_server_itself_still_reads_minio_directly(bucket):
    file_links.use_file_links()
    assert (
        await _storage().aget_signed_url(KEY, use_internal_endpoint=True)
        == f"http://minio:9000/voice-audio/{KEY}"
    )


async def test_expired_changed_or_missing_links_are_refused(bucket, client):
    good = _url()
    token = parse_qs(urlsplit(good).query)["link"][0]
    body, signature = token.split(".")
    fields = json.loads(base64.urlsafe_b64decode(body + "=="))
    bucket.files["recordings/8.wav"] = b"someone else's call"

    def changed(**new) -> str:
        raw = json.dumps({**fields, **new}).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=") + "." + signature

    base = good.split("?")[0]
    for link in (
        parse_qs(urlsplit(_url(ttl=0)).query)["link"][0],
        changed(key="recordings/8.wav"),
        changed(expires_at=fields["expires_at"] + 99999),
        changed(action=WRITE),
        body,
        f"{body}.",
        f"{body}.{signature[:-2]}",
        f"{body}.é",
        "",
        "x.y",
    ):
        reply = await client.get(base, params={"link": link})
        assert reply.status_code == 403, link
    assert (await client.get(base)).status_code == 422
    assert (await client.get(good)).status_code == 200


async def test_a_link_only_does_what_it_was_made_for(bucket, client):
    assert (await client.put(_url(), content=b"x")).status_code == 403
    assert (await client.get(_url(action=WRITE))).status_code == 403
    assert (await client.delete(_url())).status_code == 405
    assert bucket.files[KEY] == AUDIO
    # The name in the address is decoration and picks nothing.
    bucket.files["recordings/8.wav"] = b"other"
    reply = await client.get(_url().replace("/7.wav?", "/8.wav?"))
    assert reply.content == AUDIO


async def test_a_sign_in_token_is_not_a_file_link(bucket, client):
    from api.utils.auth import create_jwt_token

    token = create_jwt_token(1, "a@example.com")
    reply = await client.get(_url().split("?")[0], params={"link": token})
    assert reply.status_code == 403


@pytest.mark.parametrize(
    "header, status, first, last",
    [
        ("bytes=0-", 206, 0, 10239),
        ("bytes=100-199", 206, 100, 199),
        ("bytes=10000-999999", 206, 10000, 10239),
        ("bytes=-40", 206, 10200, 10239),
        ("bytes=-999999", 206, 0, 10239),
        ("bytes=5-2", 200, 0, 10239),
        ("bytes=0-1,5-6", 200, 0, 10239),
        ("nonsense", 200, 0, 10239),
    ],
)
async def test_seeking(client, header, status, first, last):
    reply = await client.get(_url(), headers={"Range": header})
    assert reply.status_code == status
    assert reply.content == AUDIO[first : last + 1]
    assert reply.headers["content-length"] == str(last - first + 1)
    if status == 206:
        assert reply.headers["content-range"] == f"bytes {first}-{last}/10240"


@pytest.mark.parametrize("header", ["bytes=10240-", "bytes=-0"])
async def test_seeking_past_the_end(client, header):
    reply = await client.get(_url(), headers={"Range": header})
    assert reply.status_code == 416
    assert reply.headers["content-range"] == "bytes */10240"


async def test_head_empty_and_missing_files(bucket, client):
    head = await client.head(_url())
    assert (head.status_code, head.content) == (200, b"")
    assert head.headers["content-length"] == "10240"
    bucket.files["transcripts/1.txt"] = b""
    empty = await client.get(_url("transcripts/1.txt"))
    assert (empty.status_code, empty.content) == (200, b"")
    assert (await client.get(_url("recordings/9.wav"))).status_code == 404


async def test_only_audio_and_text_may_open_in_the_browser(bucket, client):
    bucket.files.update({"a/x.html": b"<script>", "a/t.txt": b"hi"})
    page = await client.get(_url("a/x.html", inline=True))
    assert page.headers["content-type"] == "application/octet-stream"
    assert page.headers["content-disposition"].startswith("attachment")
    text = await client.get(_url("a/t.txt", inline=True))
    assert text.headers["content-type"] == "text/plain; charset=utf-8"
    assert text.headers["content-disposition"].startswith("inline")
    audio = await client.get(_url())
    assert audio.headers["content-type"] == "audio/wav"
    for reply in (page, text, audio):
        assert reply.headers["cache-control"] == "private, no-store"
        assert reply.headers["x-content-type-options"] == "nosniff"
        assert "sandbox" in reply.headers["content-security-policy"]


async def test_uploads_stop_at_the_agreed_size(bucket, client):
    url = _url("campaigns/1/a.csv", WRITE, max_size=5, content_type="text/csv")
    assert (await client.put(url, content=b"123456")).status_code == 413
    assert "campaigns/1/a.csv" not in bucket.files
    assert (await client.put(url, content=b"12345")).status_code == 200


async def test_the_app_serves_the_route_without_listing_it():
    from api.app import app

    assert not any("/yvos/files" in path for path in app.openapi()["paths"])
    async with AsyncClient(transport=ASGITransport(app), base_url=ORIGIN) as client:
        reply = await client.get("/api/v1/public/yvos/files/a.wav?link=x.y")
    assert reply.status_code == 403
