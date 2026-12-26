"""Encryption at rest for saved secrets (fork, add-only).

``EncryptedJSON`` is a drop-in for a JSON column: secrets are locked on the way
into Postgres and unlocked on the way out, so the code that uses a key sees
exactly what it saw before. The database schema does not
change; only the secret strings inside the JSON do ("enc:v1:...").

The master key is ``YVOS_SECRETS_KEY`` (make one with
``python -m api.db.yvos_secrets generate-key``). It is one key for the
whole installation, so a platform key copied into a customer's workspace
stays readable. Several keys may be listed, comma separated: the first locks,
all of them unlock, which is how a key is replaced.

Without the variable new values are stored as before (readable), and readable
values are always accepted, so old rows keep working until they are converted
with ``python -m api.db.yvos_secrets encrypt``. A locked value that no
key opens raises ``SecretKeyError``: it is never handed on as if it were a key.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator

ENV_NAME = "YVOS_SECRETS_KEY"
PREFIX = "enc:v1:"

# Which strings inside a JSON column are secrets.
ALL = "all"  # every string: the column holds nothing but credentials
TELEPHONY = "telephony"  # every string except the ids SQL looks rows up by
NAMED = "named"  # only fields with a secret's name: agents and settings

# Provider account ids that inbound call routing compares in SQL
# (``credentials ->> field``). They name an account and open nothing. Meta's
# webhook_verify_token is looked up the same way; it only answers the one-time
# webhook handshake.
TELEPHONY_LOOKUP_FIELDS = frozenset(
    {
        "account_sid",
        "auth_id",
        "account_id",
        "domain_id",
        "waba_id",
        "connection_id",
        "webhook_verify_token",
    }
)

_SECRET_NAMES = frozenset(
    {
        "api_key",
        "credentials",
        "aws_access_key",
        "aws_secret_key",
        "aws_session_token",
        "secret_key",
        "service_key",
        "auth_token",
        "access_token",
        "bearer_token",
        "api_secret",
        "api_token",
        "app_secret",
        "app_password",
        "private_key",
        "password",
    }
)


class SecretKeyError(RuntimeError):
    """The master key is malformed, missing or not the one a value needs."""


@lru_cache(maxsize=4)
def _ciphers(raw: str) -> tuple[Fernet, ...]:
    try:
        return tuple(Fernet(k.strip()) for k in raw.split(",") if k.strip())
    except ValueError:
        raise SecretKeyError(
            f"{ENV_NAME} is not a valid key; make one with "
            "'python -m api.db.yvos_secrets generate-key'"
        ) from None


def ciphers() -> tuple[Fernet, ...]:
    return _ciphers(os.getenv(ENV_NAME, ""))


def is_locked(value: Any) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def lock(value: str) -> str:
    keys = ciphers()
    if not keys or not value:
        return value  # "" stays "": SQL checks for unset fields rely on it
    return PREFIX + keys[0].encrypt(value.encode()).decode()


def unlock(value: str) -> str:
    if not is_locked(value):
        return value
    keys = ciphers()
    if not keys:
        raise SecretKeyError(f"A saved secret is encrypted but {ENV_NAME} is not set")
    try:
        return MultiFernet(keys).decrypt(value[len(PREFIX) :].encode()).decode()
    except InvalidToken:
        raise SecretKeyError(
            f"A saved secret cannot be decrypted with this {ENV_NAME}"
        ) from None


def _is_secret_name(name: str) -> bool:
    return name in _SECRET_NAMES or name.endswith("_api_key")


def _map(value: Any, fn: Callable[[str], str]) -> Any:
    """``value`` with ``fn`` applied to every string in it."""
    if isinstance(value, str):
        return fn(value)
    if isinstance(value, dict):
        return {k: _map(v, fn) for k, v in value.items()}
    if isinstance(value, list):
        return [_map(v, fn) for v in value]
    return value


def _map_named(value: Any, fn: Callable[[str], str]) -> Any:
    if isinstance(value, dict):
        return {
            k: _map(v, fn)
            if isinstance(k, str) and _is_secret_name(k)
            else _map_named(v, fn)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_map_named(v, fn) for v in value]
    return value


def map_secrets(value: Any, mode: str, fn: Callable[[str], str]) -> Any:
    """``value`` with ``fn`` applied to the strings ``mode`` calls secret."""
    if mode == NAMED:
        return _map_named(value, fn)
    if mode == TELEPHONY and isinstance(value, dict):
        # Vonage names its account id "api_key" (the secrets are api_secret
        # and private_key); for every other provider "api_key" is the secret.
        vonage = "api_secret" in value and "private_key" in value
        return {
            k: v
            if k in TELEPHONY_LOOKUP_FIELDS or (vonage and k == "api_key")
            else _map(v, fn)
            for k, v in value.items()
        }
    return _map(value, fn)


class EncryptedJSON(TypeDecorator):
    """A JSON (or JSONB) column whose secret strings are encrypted."""

    impl = JSON
    cache_ok = True
    # Like JSON itself: a Python None is stored as JSON null, not SQL NULL.
    should_evaluate_none = True

    def __init__(self, mode: str = ALL, jsonb: bool = False):
        super().__init__()
        self.mode = mode
        self.jsonb = jsonb

    def load_dialect_impl(self, dialect):
        return dialect.type_descriptor(JSONB() if self.jsonb else JSON())

    def coerce_compared_value(self, op, value):
        # Keep ``column["key"]`` and ``column ->> 'key'`` working as on JSON.
        return self.impl.coerce_compared_value(op, value)

    def process_bind_param(self, value, dialect):
        return map_secrets(value, self.mode, lock)

    def process_result_value(self, value, dialect):
        # Only where secrets are stored: a customer who types "enc:v1:..." into
        # a prompt must get their own text back.
        return map_secrets(value, self.mode, unlock)
