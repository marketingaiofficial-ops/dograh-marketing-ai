"""Saved secrets are encrypted in Postgres and unchanged for the app."""

import json

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text

from api.db import yvos_secrets
from api.db.models import OrganizationConfigurationModel, OrganizationModel
from api.db.secret_columns import (
    ALL,
    ENV_NAME,
    NAMED,
    PREFIX,
    TELEPHONY,
    TELEPHONY_LOOKUP_FIELDS,
    SecretKeyError,
    is_locked,
    lock,
    map_secrets,
    unlock,
)
from api.services.integrations import get_node_secret_fields
from api.services.telephony import registry


@pytest.fixture
def key(monkeypatch):
    value = Fernet.generate_key().decode()
    monkeypatch.setenv(ENV_NAME, value)
    return value


@pytest.fixture
def no_key(monkeypatch):
    monkeypatch.delenv(ENV_NAME, raising=False)


async def _org(async_session) -> int:
    org = OrganizationModel(provider_id=f"secrets-{Fernet.generate_key().decode()}")
    async_session.add(org)
    await async_session.flush()
    return org.id


async def _stored(async_session, table, column, row_id, key="id"):
    raw = await async_session.scalar(
        text(f"SELECT {column}::text FROM {table} WHERE {key} = :id"), {"id": row_id}
    )
    return raw


# --- what is locked --------------------------------------------------------


def test_lock_and_unlock_round_trip(key):
    locked = lock("sk-ключ-123")
    assert locked.startswith(PREFIX) and "123" not in locked
    assert unlock(locked) == "sk-ключ-123"
    assert lock("") == ""


def test_text_that_looks_locked_comes_back_as_typed(key):
    typed = PREFIX + "not really"
    assert unlock(lock(typed)) == typed
    # In a prompt it is neither locked nor opened.
    doc = {"prompt": typed}
    assert map_secrets(map_secrets(doc, NAMED, lock), NAMED, unlock) == doc


def test_without_a_key_values_are_stored_as_before(no_key):
    assert lock("sk-1") == "sk-1"
    assert unlock("sk-1") == "sk-1"


def test_a_locked_value_never_reaches_the_app_unopened(key, monkeypatch):
    locked = lock("sk-1")
    monkeypatch.setenv(ENV_NAME, Fernet.generate_key().decode())
    with pytest.raises(SecretKeyError):
        unlock(locked)
    monkeypatch.delenv(ENV_NAME)
    with pytest.raises(SecretKeyError):
        unlock(locked)
    monkeypatch.setenv(ENV_NAME, "nonsense")
    with pytest.raises(SecretKeyError):
        unlock(locked)


def test_the_old_key_still_opens_after_a_new_one_is_put_first(key, monkeypatch):
    locked = lock("sk-1")
    monkeypatch.setenv(ENV_NAME, f"{Fernet.generate_key().decode()},{key}")
    assert unlock(locked) == "sk-1"


def test_every_string_of_a_credentials_column_is_locked(key):
    value = {"api_key": ["a", "b"], "nested": {"password": "c"}, "n": 1, "x": None}
    out = map_secrets(value, ALL, lock)
    assert all(is_locked(v) for v in [*out["api_key"], out["nested"]["password"]])
    assert out["n"] == 1 and out["x"] is None
    assert map_secrets(out, ALL, unlock) == value


def test_agents_and_settings_lock_only_secret_fields(key):
    value = {
        "nodes": [{"data": {"prompt": "hello", "qa_api_key": "sk-1"}}],
        "status": "pending",
        "owner_token": "lease",
        "service_key": "mps",
    }
    out = map_secrets(value, NAMED, lock)
    assert is_locked(out["nodes"][0]["data"]["qa_api_key"])
    assert is_locked(out["service_key"])
    assert out["nodes"][0]["data"]["prompt"] == "hello"
    # Compared in SQL by the configuration leases.
    assert out["status"] == "pending" and out["owner_token"] == "lease"


@pytest.mark.parametrize("node_type", ["tuner", "paygent", "noveum"])
def test_every_integration_node_key_is_covered(key, node_type):
    fields = get_node_secret_fields(node_type)
    assert fields
    out = map_secrets(dict.fromkeys(fields, "x"), NAMED, lock)
    assert all(is_locked(v) for v in out.values())


def test_every_provider_account_id_stays_searchable(key):
    """Inbound routing finds the workspace by this field in SQL. A provider
    added by a Dograh update must be added to TELEPHONY_LOOKUP_FIELDS."""
    checked = 0
    for spec in registry.all_specs():
        field = spec.account_id_credential_field
        if not field:
            continue
        checked += 1
        if spec.name == "vonage":
            out = map_secrets(
                {"api_key": "id", "api_secret": "s", "private_key": "p"},
                TELEPHONY,
                lock,
            )
            assert out["api_key"] == "id"
            assert is_locked(out["api_secret"]) and is_locked(out["private_key"])
        else:
            assert field in TELEPHONY_LOOKUP_FIELDS, spec.name
    assert checked >= 9
    assert is_locked(map_secrets({"api_key": "KEY"}, TELEPHONY, lock)["api_key"])


# --- through the real database clients -------------------------------------


async def test_provider_connection(key, db_session, async_session):
    org_id = await _org(async_session)
    row = await db_session.create_provider_connection(
        org_id,
        name="Sarvam",
        provider="sarvam",
        credentials={"api_key": "sk-secret-1"},
        connection_settings={"base_url": "https://x"},
    )
    raw = await _stored(async_session, "provider_connections", "credentials", row.id)
    assert "sk-secret-1" not in raw and PREFIX in raw
    uuid = row.uuid
    async_session.expire_all()
    read = await db_session.get_provider_connection(org_id, uuid)
    assert read.credentials == {"api_key": "sk-secret-1"}
    # Saving the same key again is still "no change".
    same = await db_session.update_provider_connection(
        org_id, uuid, changes={"credentials": {"api_key": "sk-secret-1"}}
    )
    assert same.revision == 1


async def test_phone_settings_are_locked_and_still_found(
    key, db_session, async_session
):
    org_id = await _org(async_session)
    credentials = {
        "waba_id": "WABA-1",
        "access_token": "tok-secret",
        "app_secret": "app-secret",
        "webhook_verify_token": "verify-1",
    }
    row = await db_session.create_telephony_configuration(
        organization_id=org_id,
        name="wa",
        provider="whatsapp",
        credentials=credentials,
    )
    raw = await _stored(
        async_session, "telephony_configurations", "credentials", row.id
    )
    assert "tok-secret" not in raw and "app-secret" not in raw
    async_session.expire_all()
    for found in (
        await db_session.get_whatsapp_configuration_by_waba_id("WABA-1"),
        await db_session.get_whatsapp_configuration_by_verify_token("verify-1"),
    ):
        assert found.id == row.id and found.credentials == credentials


async def test_missing_secret_warnings_still_count(key, db_session, async_session):
    org_id = await _org(async_session)
    base = {"api_key": "a", "api_secret": "b", "private_key": "c"}
    for name, extra in (
        ("set", {"signature_secret": "sig"}),
        ("empty", {"signature_secret": ""}),
        ("null", {"signature_secret": None}),
        ("absent", {}),
    ):
        await db_session.create_telephony_configuration(
            organization_id=org_id,
            name=name,
            provider="vonage",
            credentials=base | extra,
        )
    count = await db_session.count_vonage_configs_missing_signature_secret(org_id)
    assert count == 3


async def test_settings_and_leases(key, db_session, async_session):
    from datetime import timedelta

    org_id = await _org(async_session)
    row = await db_session.upsert_configuration(
        org_id, "LANGFUSE_CREDENTIALS", {"host": "h", "secret_key": "sk-lf"}
    )
    raw = await _stored(async_session, "organization_configurations", "value", row.id)
    assert "sk-lf" not in raw and json.loads(raw)["host"] == "h"
    assert row.value["secret_key"] == "sk-lf"
    token = await db_session.claim_configuration_lease(
        org_id, "LEASE", timedelta(minutes=5)
    )
    assert token
    assert not await db_session.claim_configuration_lease(
        org_id, "LEASE", timedelta(minutes=5)
    )


async def test_none_is_stored_like_a_plain_json_column(key, async_session):
    org_id = await _org(async_session)
    row = OrganizationConfigurationModel(organization_id=org_id, key="N", value=None)
    async_session.add(row)
    await async_session.flush()
    raw = await _stored(async_session, "organization_configurations", "value", row.id)
    assert raw == "null"


# --- converting saved data, and the way back --------------------------------


async def test_encrypt_rotate_and_decrypt_saved_rows(
    no_key, db_session, async_session, db_connection, monkeypatch
):
    org_id = await _org(async_session)
    connection = await db_session.create_provider_connection(
        org_id,
        name="Old",
        provider="google",
        credentials={"api_key": ["k1", "k2"]},
        connection_settings={},
    )
    phone = await db_session.create_telephony_configuration(
        organization_id=org_id,
        name="vobiz",
        provider="vobiz",
        credentials={"auth_id": "MA_1", "auth_token": "t-1"},
    )
    await async_session.flush()
    changed_at = phone.updated_at

    async def raw():
        return (
            await _stored(
                async_session, "provider_connections", "credentials", connection.id
            ),
            await _stored(
                async_session, "telephony_configurations", "credentials", phone.id
            ),
        )

    before = await raw()
    assert json.loads(before[0]) == {"api_key": ["k1", "k2"]}
    with pytest.raises(SecretKeyError):
        await yvos_secrets.convert(db_connection, encrypt=True)

    first = Fernet.generate_key().decode()
    monkeypatch.setenv(ENV_NAME, first)
    changed = await yvos_secrets.convert(db_connection, encrypt=True)
    assert changed["provider_connections.credentials"] >= 1
    locked = await raw()
    assert '"k1"' not in locked[0] and "t-1" not in locked[1]
    assert json.loads(locked[1])["auth_id"] == "MA_1"
    counts = await yvos_secrets.status(db_connection)
    assert all(count["readable"] == 0 for count in counts.values())
    # Running it again changes nothing.
    again = await yvos_secrets.convert(db_connection, encrypt=True)
    assert not any(again.values()) and await raw() == locked

    # A new key in front re-locks every value, after which the old one can go.
    second = Fernet.generate_key().decode()
    monkeypatch.setenv(ENV_NAME, f"{second},{first}")
    await yvos_secrets.convert(db_connection, encrypt=True)
    monkeypatch.setenv(ENV_NAME, second)
    await async_session.refresh(phone)
    assert phone.credentials == {"auth_id": "MA_1", "auth_token": "t-1"}
    assert phone.updated_at == changed_at

    await yvos_secrets.convert(db_connection, encrypt=False)
    after = await raw()
    assert [json.loads(v) for v in after] == [json.loads(v) for v in before]


def test_the_converter_covers_every_encrypted_column():
    assert {f"{c.table.name}.{c.name}" for c in yvos_secrets.secret_columns()} == {
        "external_credentials.credential_data",
        "integrations.connection_details",
        "organization_configurations.value",
        "provider_connections.credentials",
        "telephony_configurations.credentials",
        "user_configurations.configuration",
        "workflow_builder_conversations.start_definition",
        "workflow_builder_conversations.undo_definition",
        "workflow_definitions.workflow_configurations",
        "workflow_definitions.workflow_json",
        "workflows.workflow_configurations",
        "workflows.workflow_definition",
    }
