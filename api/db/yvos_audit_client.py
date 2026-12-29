"""Database access for the YourVoiceOS audit log (fork, add-only).

``snapshot`` reads the current state of one item, always inside the given
workspace, so the audit log can compare an item before and after a change.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select

from api.db import models as m
from api.db.models import organization_users_association as org_users
from api.db.yvos_access_models import YvosUserBlockModel
from api.db.yvos_audit_models import YvosAuditLogModel
from api.db.yvos_launch_models import YvosTestCaseModel
from api.db.yvos_models import (
    YvosBillingAccountModel,
    YvosBillingPlanModel,
    YvosOrgSettingsModel,
    YvosProviderRateModel,
)


def _session():
    from api.db import db_client

    return db_client.async_session()


@dataclass(frozen=True)
class Snapshot:
    id: str
    name: str | None
    data: dict[str, Any]


@dataclass(frozen=True)
class _Table:
    """An item stored as one row of a workspace-scoped table."""

    model: Any
    key: str
    name: str
    columns: tuple[str, ...]


_TABLES: dict[str, _Table] = {
    "folder": _Table(m.FolderModel, "id", "name", ("name",)),
    "tool": _Table(
        m.ToolModel,
        "tool_uuid",
        "name",
        ("name", "description", "category", "status", "definition"),
    ),
    "credential": _Table(
        m.ExternalCredentialModel,
        "credential_uuid",
        "name",
        ("name", "description", "credential_type", "credential_data", "is_active"),
    ),
    "provider": _Table(
        m.ProviderConnectionModel,
        "uuid",
        "name",
        ("name", "provider", "credentials", "connection_settings", "is_active"),
    ),
    "model_configuration": _Table(
        m.NamedModelConfigurationModel,
        "uuid",
        "name",
        ("name", "configuration", "is_active"),
    ),
    "telephony": _Table(
        m.TelephonyConfigurationModel,
        "id",
        "name",
        ("name", "provider", "credentials", "is_default_outbound", "inactive"),
    ),
    "phone_number": _Table(
        m.TelephonyPhoneNumberModel,
        "id",
        "address",
        (
            "address",
            "label",
            "country_code",
            "inbound_workflow_id",
            "is_active",
            "is_default_caller_id",
        ),
    ),
    "document": _Table(
        m.KnowledgeBaseDocumentModel,
        "document_uuid",
        "filename",
        ("filename", "retrieval_mode", "source_url", "file_size_bytes", "is_active"),
    ),
    "recording": _Table(
        m.WorkflowRecordingModel,
        "id",
        "recording_id",
        ("recording_id", "transcript", "is_active"),
    ),
    # Deleted by its typed name, renamed by its number.
    "recording_by_name": _Table(
        m.WorkflowRecordingModel,
        "recording_id",
        "recording_id",
        ("recording_id", "transcript", "is_active"),
    ),
    "campaign": _Table(
        m.CampaignModel,
        "id",
        "name",
        (
            "name",
            "state",
            "workflow_id",
            "source_type",
            "source_id",
            "rate_limit_per_second",
            "max_retries",
            "retry_config",
        ),
    ),
    "api_key": _Table(m.APIKeyModel, "id", "name", ("name", "key_prefix", "is_active")),
    "invitation": _Table(
        m.OrganizationInvitationModel, "id", "email", ("email", "role")
    ),
    "billing_account": _Table(
        YvosBillingAccountModel,
        "organization_id",
        "billing_name",
        (
            "billing_name",
            "billing_email",
            "gstin",
            "billing_address",
            "state_code",
            "low_balance_paise",
            "plan_id",
            "platform_pays_providers",
        ),
    ),
    "org_settings": _Table(
        YvosOrgSettingsModel,
        "organization_id",
        "",
        ("branding", "white_label_enabled"),
    ),
    "test_case": _Table(
        YvosTestCaseModel,
        "id",
        "name",
        ("name", "persona", "criteria", "max_turns"),
    ),
}

# Platform-wide items, only ever read for platform admin routes.
_PLATFORM_TABLES: dict[str, _Table] = {
    "plan": _Table(
        YvosBillingPlanModel,
        "id",
        "name",
        (
            "name",
            "description",
            "price_per_minute_paise",
            "billing_increment_seconds",
            "is_default",
            "is_active",
        ),
    ),
    "rate": _Table(
        YvosProviderRateModel,
        "id",
        "match",
        tuple(
            c.name
            for c in YvosProviderRateModel.__table__.columns
            if c.name not in ("id", "created_at", "updated_at")
        ),
    ),
}

# Items stored as one JSON value in organization_configurations.
_ORG_CONFIGS = {
    "preferences": "ORGANIZATION_PREFERENCES",
    "workspace_profile": "WORKSPACE_PROFILE",
    "langfuse": "LANGFUSE_CREDENTIALS",
    "call_events": "CALL_EVENTS",
}


def _plain(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return getattr(value, "value", value)


def _typed(column, value: Any) -> Any:
    return int(value) if column.type.python_type is int else str(value)


class YvosAuditClient:
    # ------------------------------------------------------------------ #
    # Reading an item before and after a change
    # ------------------------------------------------------------------ #
    async def snapshot(
        self, kind: str, organization_id: int, item_id: Any
    ) -> Snapshot | None:
        """The item as it is now, or None when it is not in this workspace."""
        if item_id is None:
            return None
        async with _session() as s:
            if kind in _TABLES:
                return await self._row(s, _TABLES[kind], item_id, organization_id)
            if kind in _PLATFORM_TABLES:
                return await self._row(s, _PLATFORM_TABLES[kind], item_id, None)
            if kind in _ORG_CONFIGS:
                value = await s.scalar(
                    select(m.OrganizationConfigurationModel.value).where(
                        m.OrganizationConfigurationModel.organization_id
                        == organization_id,
                        m.OrganizationConfigurationModel.key == _ORG_CONFIGS[kind],
                    )
                )
                data = value if isinstance(value, dict) else {"value": value}
                return Snapshot(str(organization_id), None, data if value else {})
            return await getattr(self, f"_{kind}")(s, organization_id, item_id)

    @staticmethod
    async def _row(s, table: _Table, item_id, organization_id) -> Snapshot | None:
        column = getattr(table.model, table.key)
        query = select(table.model).where(column == _typed(column, item_id))
        if organization_id is not None:
            query = query.where(table.model.organization_id == organization_id)
        row = (await s.execute(query)).scalar_one_or_none()
        if row is None:
            return None
        data = {name: _plain(getattr(row, name)) for name in table.columns}
        # Say which agent, not only its number.
        if data.get("workflow_id") or data.get("inbound_workflow_id"):
            key = "workflow_id" if data.get("workflow_id") else "inbound_workflow_id"
            agent = await s.scalar(
                select(m.WorkflowModel.name).where(m.WorkflowModel.id == data[key])
            )
            data[key] = f"{agent} ({data[key]})"
        return Snapshot(
            str(item_id), getattr(row, table.name) if table.name else None, data
        )

    @staticmethod
    async def _agent(s, organization_id, item_id) -> Snapshot | None:
        """An agent with the version being edited: its draft, else what is live."""
        agent = (
            await s.execute(
                select(
                    m.WorkflowModel.id,
                    m.WorkflowModel.name,
                    m.WorkflowModel.status,
                    m.WorkflowModel.released_definition_id,
                    m.FolderModel.name.label("folder"),
                )
                .outerjoin(m.FolderModel, m.FolderModel.id == m.WorkflowModel.folder_id)
                .where(
                    m.WorkflowModel.id == int(item_id),
                    m.WorkflowModel.organization_id == organization_id,
                )
            )
        ).one_or_none()
        if agent is None:
            return None
        d = m.WorkflowDefinitionModel
        versions = {
            row.status: row
            for row in (
                await s.execute(
                    select(
                        d.id,
                        d.status,
                        d.version_number,
                        d.workflow_json,
                        d.workflow_configurations,
                        d.template_context_variables,
                    ).where(
                        d.workflow_id == agent.id,
                        or_(d.status == "draft", d.id == agent.released_definition_id),
                    )
                )
            )
        }
        live = next((v for v in versions.values() if v.status != "draft"), None)
        current = versions.get("draft") or live
        return Snapshot(
            str(agent.id),
            agent.name,
            {
                "name": agent.name,
                "status": _plain(agent.status),
                "folder": agent.folder,
                "live_version": live.version_number if live else None,
                "definition": (current.workflow_json if current else None) or {},
                "settings": (current.workflow_configurations if current else None)
                or {},
                "variables": (current.template_context_variables if current else None)
                or {},
            },
        )

    @staticmethod
    async def _call(s, organization_id, item_id) -> Snapshot | None:
        """Only the call's name: deleting a call must not keep its content."""
        run = m.WorkflowRunModel
        name = await s.scalar(
            select(run.name)
            .join(m.WorkflowModel, m.WorkflowModel.id == run.workflow_id)
            .where(
                run.id == int(item_id),
                m.WorkflowModel.organization_id == organization_id,
            )
        )
        return Snapshot(str(item_id), name, {}) if name else None

    @staticmethod
    async def _customer_terms(s, organization_id, item_id) -> Snapshot | None:
        """The price and call limit agreed with one customer."""
        from api.services.yvos import call_limits

        organization = await s.get(m.OrganizationModel, organization_id)
        if organization is None:
            return None
        account = await s.get(
            YvosBillingAccountModel, organization_id, populate_existing=True
        )
        price = account.own_price_paise if account else None
        return Snapshot(
            str(organization_id),
            organization.name,
            {
                "own_price_per_minute": None
                if price is None
                else f"₹{price / 100:.2f}",
                "calls_at_once": await call_limits.get(organization_id),
            },
        )

    @staticmethod
    async def _platform_user(s, organization_id, item_id) -> Snapshot | None:
        """A person's access to the platform, for platform admin routes."""
        user = await s.get(m.UserModel, int(item_id))
        if user is None:
            return None
        block = await s.get(YvosUserBlockModel, user.id)
        return Snapshot(
            str(user.id),
            user.email,
            {
                "platform_admin": bool(user.is_superuser),
                "blocked": block is not None,
                "block_reason": block.reason if block else None,
            },
        )

    @staticmethod
    async def _trunk(s, organization_id, item_id) -> Snapshot | None:
        trunk, config = m.TelephonyTrunkModel, m.TelephonyConfigurationModel
        row = (
            await s.execute(
                select(trunk)
                .join(config, config.id == trunk.telephony_configuration_id)
                .where(
                    trunk.id == int(item_id), config.organization_id == organization_id
                )
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        return Snapshot(
            str(row.id),
            row.name,
            {"name": row.name, "enabled": row.enabled, "settings": row.settings},
        )

    @staticmethod
    async def _embed(s, organization_id, item_id) -> Snapshot | None:
        """The website widget of one agent, named after the agent."""
        token, agent = m.EmbedTokenModel, m.WorkflowModel
        name = await s.scalar(
            select(agent.name).where(
                agent.id == int(item_id), agent.organization_id == organization_id
            )
        )
        if name is None:
            return None
        row = (
            await s.execute(
                select(token)
                .where(
                    token.workflow_id == int(item_id),
                    token.organization_id == organization_id,
                )
                .order_by(token.is_active.desc(), token.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        data = (
            {
                "allowed_domains": row.allowed_domains,
                "settings": row.settings,
                "is_active": row.is_active,
                "usage_limit": row.usage_limit,
            }
            if row
            else {}
        )
        return Snapshot(str(item_id), name, data)

    @staticmethod
    async def _member(s, organization_id, item_id) -> Snapshot | None:
        row = (
            await s.execute(
                select(m.UserModel.email, org_users.c.role)
                .join(org_users, org_users.c.user_id == m.UserModel.id)
                .where(
                    org_users.c.organization_id == organization_id,
                    m.UserModel.id == int(item_id),
                )
            )
        ).one_or_none()
        if row is None:
            return None
        return Snapshot(str(item_id), row.email, {"role": row.role})

    @staticmethod
    async def _workspace(s, organization_id, item_id) -> Snapshot | None:
        row = await s.get(m.OrganizationModel, organization_id)
        if row is None:
            return None
        return Snapshot(
            str(row.id),
            row.name,
            {"name": row.name, "default_member_role": row.default_member_role},
        )

    @staticmethod
    async def _default_model(s, organization_id, item_id) -> Snapshot | None:
        """The workspace's default model setup, by name."""
        config, setup = (
            m.OrganizationConfigurationModel,
            m.NamedModelConfigurationModel,
        )
        value = await s.scalar(
            select(config.value).where(
                config.organization_id == organization_id,
                config.key == "MODEL_CONFIGURATION_DEFAULT_UUID",
            )
        )
        if isinstance(value, dict):
            value = next(iter(value.values()), None)
        name = (
            await s.scalar(
                select(setup.name).where(
                    setup.organization_id == organization_id, setup.uuid == str(value)
                )
            )
            if value
            else None
        )
        return Snapshot(
            str(value or organization_id), name, {"default_setup": name or value}
        )

    async def conversation_agent(
        self, organization_id: int, session_id: str
    ) -> int | None:
        """The agent an AI builder conversation belongs to."""
        c = m.BuilderConversationModel
        async with _session() as s:
            return await s.scalar(
                select(c.workflow_id).where(
                    c.id == str(session_id), c.organization_id == organization_id
                )
            )

    async def builder_run(self, run_id: str) -> tuple[int, int, int | None] | None:
        """(organization_id, user_id, workflow_id) of a builder request."""
        r = m.BuilderRunModel
        async with _session() as s:
            row = (
                await s.execute(
                    select(r.organization_id, r.user_id, r.request).where(
                        r.id == str(run_id)
                    )
                )
            ).one_or_none()
        if row is None:
            return None
        return (
            row.organization_id,
            row.user_id,
            (row.request or {}).get("workflow_id"),
        )

    # ------------------------------------------------------------------ #
    # The log itself
    # ------------------------------------------------------------------ #
    async def add(self, **fields: Any) -> None:
        async with _session() as s:
            s.add(YvosAuditLogModel(**fields))
            await s.commit()

    @classmethod
    def _where(cls, organization_id: int, filters: dict[str, Any]) -> list:
        return [
            YvosAuditLogModel.organization_id == organization_id,
            *cls._filters(filters),
        ]

    @staticmethod
    def _filters(filters: dict[str, Any]) -> list:
        log = YvosAuditLogModel
        where = []
        if filters.get("start"):
            where.append(log.created_at >= filters["start"])
        if filters.get("end"):
            where.append(log.created_at < filters["end"])
        if filters.get("module"):
            where.append(log.module == filters["module"])
        if filters.get("action"):
            where.append(log.action == filters["action"])
        if filters.get("user_id"):
            where.append(log.user_id == filters["user_id"])
            if filters.get("hide_platform_admins"):
                where.append(log.source != "platform_admin")
        if search := (filters.get("search") or "").strip():
            where.append(
                or_(
                    log.resource_id.icontains(search, autoescape=True),
                    log.resource_name.icontains(search, autoescape=True),
                )
            )
        return where

    async def page(
        self, organization_id: int, *, limit: int, offset: int, **filters: Any
    ) -> tuple[list[YvosAuditLogModel], int]:
        log = YvosAuditLogModel
        where = self._where(organization_id, filters)
        async with _session() as s:
            total = await s.scalar(select(func.count(log.id)).where(*where))
            rows = (
                await s.execute(
                    select(log)
                    .where(*where)
                    .order_by(log.created_at.desc(), log.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
            ).scalars()
            return list(rows), int(total or 0)

    async def platform_page(
        self,
        *,
        limit: int,
        offset: int,
        organization_id: int | None = None,
        source: str | None = None,
        person: str | None = None,
        **filters: Any,
    ) -> tuple[list[tuple[YvosAuditLogModel, str | None]], int]:
        """Every workspace's entries with the workspace's name, newest first.
        Only ever for platform admins; customers use ``page``."""
        log = YvosAuditLogModel
        where = self._filters(filters)
        if organization_id is not None:
            where.append(log.organization_id == organization_id)
        if source:
            where.append(log.source == source)
        if person := (person or "").strip():
            where.append(log.user_email.icontains(person, autoescape=True))
        async with _session() as s:
            total = await s.scalar(select(func.count(log.id)).where(*where))
            rows = (
                await s.execute(
                    select(log, m.OrganizationModel.name)
                    .join(
                        m.OrganizationModel,
                        m.OrganizationModel.id == log.organization_id,
                    )
                    .where(*where)
                    .order_by(log.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
            return [(r[0], r[1]) for r in rows], int(total or 0)

    async def get(self, organization_id: int, log_id: int) -> YvosAuditLogModel | None:
        log = YvosAuditLogModel
        async with _session() as s:
            return (
                await s.execute(
                    select(log).where(
                        log.id == log_id, log.organization_id == organization_id
                    )
                )
            ).scalar_one_or_none()

    async def people(
        self, organization_id: int, *, include_platform_admins: bool
    ) -> list[tuple[int, str | None]]:
        """Everyone who appears in the workspace's log, for the user filter."""
        log = YvosAuditLogModel
        query = (
            select(log.user_id, func.max(log.user_email))
            .where(log.organization_id == organization_id, log.user_id.is_not(None))
            .group_by(log.user_id)
        )
        if not include_platform_admins:
            query = query.where(log.source != "platform_admin")
        async with _session() as s:
            rows = (await s.execute(query)).all()
        return sorted(((r[0], r[1]) for r in rows), key=lambda r: (r[1] or "").lower())


yvos_audit_db = YvosAuditClient()
