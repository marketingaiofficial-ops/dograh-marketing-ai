"""Real data deletion of one call (fork, add-only).

Deletes the call's database row (and the rows that hang off it) plus its
recording and transcript files in storage. Each deletion is written to
``yvos_deletion_log`` as proof for privacy requests (India's DPDP Act).
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta
from typing import Any, Iterable

from loguru import logger

from api.db.yvos_client import yvos_db
from api.services.filesystem import MinioFileSystem, S3FileSystem
from api.services.storage import get_storage_for_backend, storage_fs


class DeletionError(Exception):
    """A deletion that must not happen now; the message is safe to show."""


def run_storage_keys(run: dict[str, Any]) -> set[tuple[str | None, str]]:
    """Every stored file of one call, as (backend, key)."""
    backend = run.get("storage_backend")
    keys: set[tuple[str | None, str]] = set()
    for key in (run.get("recording_url"), run.get("transcript_url")):
        if key and not str(key).startswith(("http://", "https://")):
            keys.add((backend, key))
    recordings = (run.get("extra") or {}).get("recordings") or {}
    if isinstance(recordings, dict):
        for meta in recordings.values():
            if isinstance(meta, dict) and meta.get("storage_key"):
                keys.add((meta.get("storage_backend") or backend, meta["storage_key"]))
    run_id = run.get("id")
    if run_id is not None:
        for key in (
            f"recordings/{run_id}.wav",
            f"recordings/{run_id}/user.wav",
            f"recordings/{run_id}/bot.wav",
            f"transcripts/{run_id}.txt",
        ):
            keys.add((backend, key))
    return keys


def _fs_for(backend: str | None):
    if not backend:
        return storage_fs
    try:
        return get_storage_for_backend(backend)
    except Exception:
        return storage_fs


async def _delete_object(fs, key: str) -> bool:
    try:
        if isinstance(fs, MinioFileSystem):
            await asyncio.to_thread(fs.client.remove_object, fs.bucket_name, key)
            return True
        if isinstance(fs, S3FileSystem):
            async with fs.session.client("s3", **fs._client_kwargs()) as client:
                await client.delete_object(Bucket=fs.bucket_name, Key=key)
            return True
        full = getattr(fs, "_get_full_path", None)
        if full is not None:
            path = full(key)
            if os.path.exists(path):
                os.remove(path)
            return True
    except Exception as exc:
        logger.warning(f"[yvos delete] could not delete {key}: {exc}")
        return False
    return False


async def delete_storage_keys(keys: Iterable[tuple[str | None, str]]) -> int:
    count = 0
    for backend, key in keys:
        if await _delete_object(_fs_for(backend), key):
            count += 1
    return count


async def delete_call(
    organization_id: int, workflow_run_id: int, actor_user_id: int | None
) -> dict[str, Any]:
    run = await yvos_db.get_run_storage_info(workflow_run_id, organization_id)
    if run is None:
        raise LookupError("Call not found.")
    created = run.get("created_at")
    recent = created is not None and datetime.now(UTC) - created < timedelta(hours=2)
    if not run["is_completed"] and run.get("state") == "running" and recent:
        raise DeletionError("This call is still in progress. Try again when it ends.")
    keys = run_storage_keys(run)
    files = await delete_storage_keys(keys)
    ok = await yvos_db.delete_run(
        workflow_run_id,
        organization_id,
        actor_user_id,
        {"files_deleted": files},
    )
    if not ok:
        raise LookupError("Call not found.")
    return {"deleted_call_id": workflow_run_id, "files_deleted": files}
