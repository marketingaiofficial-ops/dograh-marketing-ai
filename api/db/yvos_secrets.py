"""Convert the secrets already saved in the database (fork, add-only).

    python -m api.db.yvos_secrets generate-key   print a new master key
    python -m api.db.yvos_secrets status         count, per column, what is locked
    python -m api.db.yvos_secrets encrypt        lock readable and old-key values
    python -m api.db.yvos_secrets decrypt        make everything readable again

``encrypt`` is safe to repeat. ``decrypt`` is the way back: run it with the
key still set, before returning to a version without encryption, before a
migration that reads one of these columns in SQL, and before removing the
key. Stop the app first, or it will lock new values again. Never prints a
secret.
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Iterator
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Column, text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from api.constants import DATABASE_URL
from api.db.models import Base
from api.db.secret_columns import (
    ENV_NAME,
    PREFIX,
    EncryptedJSON,
    SecretKeyError,
    ciphers,
    is_locked,
    lock,
    map_secrets,
    unlock,
)


def secret_columns() -> Iterator[Column]:
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            if isinstance(column.type, EncryptedJSON):
                yield column


def _lock_current(value: str) -> str:
    """Lock a readable value, and re-lock one that an older key locked."""
    if not is_locked(value):
        return lock(value)
    try:
        ciphers()[0].decrypt(value[len(PREFIX) :].encode())
        return value
    except InvalidToken:
        return lock(unlock(value))


def _key(column: Column) -> str:
    return column.table.primary_key.columns.values()[0].name


async def _rows(connection: AsyncConnection, column: Column) -> list[Any]:
    key = _key(column)
    result = await connection.execute(
        text(f"SELECT {key} FROM {column.table.name} ORDER BY {key}")
    )
    return list(result.scalars())


async def _read(
    connection: AsyncConnection, column: Column, row_id: Any, for_update: bool = False
) -> Any:
    """The stored value as it is, without the column type opening it."""
    raw = await connection.scalar(
        text(
            f"SELECT {column.name}::text FROM {column.table.name} "
            f"WHERE {_key(column)} = :id" + (" FOR UPDATE" if for_update else "")
        ),
        {"id": row_id},
    )
    return None if raw is None else json.loads(raw)


async def _write(
    connection: AsyncConnection, column: Column, row_id: Any, value: Any
) -> None:
    # Plain SQL, so that ``updated_at`` does not move.
    sql_type = "jsonb" if column.type.jsonb else "json"
    await connection.execute(
        text(
            f"UPDATE {column.table.name} SET {column.name} = "
            f"CAST(:value AS {sql_type}) WHERE {_key(column)} = :id"
        ),
        {"value": json.dumps(value), "id": row_id},
    )


async def status(connection: AsyncConnection) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {}
    for column in secret_columns():
        count = {"locked": 0, "readable": 0}

        def look(value: str, count: dict[str, int] = count) -> str:
            if value:
                count["locked" if is_locked(value) else "readable"] += 1
            return value

        for row_id in await _rows(connection, column):
            value = await _read(connection, column, row_id)
            if value is not None:
                map_secrets(value, column.type.mode, look)
        counts[f"{column.table.name}.{column.name}"] = count
    return counts


async def convert(connection: AsyncConnection, *, encrypt: bool) -> dict[str, int]:
    """Rewrite every row that needs it; returns the rows changed per column.

    Runs inside the caller's transaction: a value that cannot be opened stops
    the run and leaves the database as it was.
    """
    if not ciphers():
        raise SecretKeyError(f"{ENV_NAME} is not set")
    change = _lock_current if encrypt else unlock
    changed: dict[str, int] = {}
    for column in secret_columns():
        mode, done = column.type.mode, 0
        for row_id in await _rows(connection, column):
            old = await _read(connection, column, row_id, for_update=True)
            if old is None:
                continue
            new = map_secrets(old, mode, change)
            if new == old:
                continue
            name = f"{column.table.name}.{column.name}"
            if map_secrets(new, mode, unlock) != map_secrets(old, mode, unlock):
                raise RuntimeError(f"{name} row {row_id} would lose its value")
            await _write(connection, column, row_id, new)
            done += 1
        changed[f"{column.table.name}.{column.name}"] = done
    return changed


async def _main(command: str) -> int:
    engine = create_async_engine(DATABASE_URL)
    try:
        async with engine.begin() as connection:
            if command != "status":
                changed = await convert(connection, encrypt=command == "encrypt")
                for name, done in changed.items():
                    print(f"{name}: {done} rows changed")
            for name, count in (await status(connection)).items():
                print(f"{name}: {count['locked']} locked, {count['readable']} readable")
        return 0
    except SecretKeyError as exc:
        print(f"Nothing was changed: {exc}", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    if command == "generate-key":
        print(Fernet.generate_key().decode())
    elif command in ("status", "encrypt", "decrypt"):
        sys.exit(asyncio.run(_main(command)))
    else:
        sys.exit(__doc__)
