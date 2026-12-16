"""Tests for the add-only YourVoiceOS workspace setup endpoints."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.services.workspace_profile as svc
from api.routes.workspace_setup import router
from api.services.auth.depends import get_user_with_selected_organization
from api.services.authz.context import AuthContext, get_auth_context
from api.services.authz.permissions import Perm


class FakeDB:
    def __init__(self, created_at, workflows=0, stored=None):
        self.created_at = created_at
        self.workflows = workflows
        self.stored = stored
        self.writes = []

    async def get_configuration(self, organization_id, key):
        assert key == "WORKSPACE_PROFILE"
        if self.stored is None:
            return None
        return SimpleNamespace(value=self.stored)

    async def upsert_configuration(self, organization_id, key, value):
        assert key == "WORKSPACE_PROFILE"
        self.writes.append(value)
        self.stored = value

    async def get_organization_by_id(self, organization_id):
        return SimpleNamespace(id=organization_id, created_at=self.created_at)

    async def get_workflow_counts(self, organization_id=None):
        return {"total": self.workflows, "active": self.workflows, "archived": 0}


NEW = datetime(2026, 12, 14, tzinfo=UTC)
OLD = datetime(2026, 11, 1, tzinfo=UTC)


def _client(monkeypatch, db):
    monkeypatch.setattr(svc, "db_client", db)
    monkeypatch.delenv("WORKSPACE_SETUP_ENABLED", raising=False)
    monkeypatch.delenv("WORKSPACE_SETUP_SINCE", raising=False)
    app = FastAPI()
    app.include_router(router)
    user = SimpleNamespace(id=1, selected_organization_id=7)
    app.dependency_overrides[get_user_with_selected_organization] = lambda: user
    # Dograh 1.55 checks workspace permissions; the owner holds them all.
    app.dependency_overrides[get_auth_context] = lambda: AuthContext(
        user=user, organization_id=7, role="owner", permissions=frozenset(Perm)
    )
    return TestClient(app)


def test_brand_new_workspace_needs_setup(monkeypatch):
    client = _client(monkeypatch, FakeDB(NEW))
    body = client.get("/workspace/profile").json()
    assert body == {"profile": None, "needs_setup": True}


@pytest.mark.parametrize(
    "db",
    [
        FakeDB(OLD),  # existed before the feature: untouched
        FakeDB(NEW, workflows=2),  # already has agents
        FakeDB(NEW, stored={"name": "", "skipped": True}),  # skipped
        FakeDB(NEW, stored={"name": "Acme"}),  # already set up
    ],
)
def test_existing_or_done_workspaces_never_need_setup(monkeypatch, db):
    client = _client(monkeypatch, db)
    assert client.get("/workspace/profile").json()["needs_setup"] is False


def test_naive_created_at_is_treated_as_utc(monkeypatch):
    client = _client(monkeypatch, FakeDB(datetime(2026, 12, 20)))
    assert client.get("/workspace/profile").json()["needs_setup"] is True


def test_env_can_turn_setup_off(monkeypatch):
    client = _client(monkeypatch, FakeDB(NEW))
    monkeypatch.setenv("WORKSPACE_SETUP_ENABLED", "false")
    assert client.get("/workspace/profile").json()["needs_setup"] is False


def test_save_profile_cleans_and_stores(monkeypatch):
    db = FakeDB(NEW)
    client = _client(monkeypatch, db)
    response = client.put(
        "/workspace/profile",
        json={
            "name": "  Sharma Dental  ",
            "persona": "business",
            "monthly_minutes": "1k_5k",
            "human_agents": "under_20",
            "company_name": " ",
            "use_cases": ["Appointment booking", "Appointment booking", " "],
            "languages": ["Hindi", "English"],
            "heard_from": ["YouTube", "Friend / colleague"],
            "call_direction": "both",
            "team_size": "2_10",
            "timezone": "Asia/Kolkata",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["needs_setup"] is False
    profile = body["profile"]
    assert profile["name"] == "Sharma Dental"
    assert profile["company_name"] is None
    assert profile["persona"] == "business"
    assert profile["monthly_minutes"] == "1k_5k"
    assert profile["human_agents"] == "under_20"
    assert profile["use_cases"] == ["Appointment booking"]
    assert profile["languages"] == ["Hindi", "English"]
    assert profile["heard_from"] == ["YouTube", "Friend / colleague"]
    assert profile["completed_at"]
    assert profile["skipped"] is False
    assert db.writes[-1]["name"] == "Sharma Dental"
    # A later edit keeps the first completion time.
    first = profile["completed_at"]
    again = client.put("/workspace/profile", json={"name": "Sharma Dental 2"}).json()
    assert again["profile"]["completed_at"] == first
    assert again["profile"]["name"] == "Sharma Dental 2"


@pytest.mark.parametrize(
    "payload",
    [
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 61},
        {"name": "ok", "call_direction": "sideways"},
        {"name": "ok", "persona": "robot"},
        {"name": "ok", "monthly_minutes": "lots"},
        {"name": "ok", "languages": ["x" * 61]},
        {"name": "ok", "use_cases": [str(i) for i in range(21)]},
    ],
)
def test_save_profile_rejects_bad_input(monkeypatch, payload):
    db = FakeDB(NEW)
    client = _client(monkeypatch, db)
    assert client.put("/workspace/profile", json=payload).status_code == 422
    assert db.writes == []


def test_skip_then_never_asked_again_and_never_overwrites(monkeypatch):
    db = FakeDB(NEW)
    client = _client(monkeypatch, db)
    body = client.post("/workspace/profile/skip").json()
    assert body["needs_setup"] is False
    assert body["profile"]["skipped"] is True
    assert client.get("/workspace/profile").json()["needs_setup"] is False

    db2 = FakeDB(NEW, stored={"name": "Acme", "completed_at": NEW.isoformat()})
    client2 = _client(monkeypatch, db2)
    body2 = client2.post("/workspace/profile/skip").json()
    assert body2["profile"]["name"] == "Acme"
    assert db2.writes == []


def test_corrupt_stored_value_is_ignored(monkeypatch):
    client = _client(monkeypatch, FakeDB(NEW, stored={"name": 5, "skipped": "x"}))
    body = client.get("/workspace/profile").json()
    assert body["profile"] is None


def test_invited_member_without_org_manage_is_not_sent_to_setup(monkeypatch):
    client = _client(monkeypatch, FakeDB(NEW))
    user = SimpleNamespace(id=2, selected_organization_id=7)
    client.app.dependency_overrides[get_auth_context] = lambda: AuthContext(
        user=user,
        organization_id=7,
        role="editor",
        permissions=frozenset({Perm.WORKFLOWS_READ}),
    )
    assert client.get("/workspace/profile").json() == {
        "profile": None,
        "needs_setup": False,
    }
