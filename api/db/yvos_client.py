"""Database access for the YourVoiceOS add-ons (fork, add-only).

All queries for the ``yvos_*`` tables live here, as the db-layer boundary
test requires. Sessions come from the shared ``db_client`` so tests that
swap its session factory also cover this client.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Iterable

from sqlalchemy import and_, delete, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError

from api.db.models import (
    APIKeyModel,
    OrganizationModel,
    UserModel,
    WorkflowModel,
    WorkflowRunModel,
)
from api.db.models import organization_users_association as org_users
from api.db.yvos_access_models import YvosUserBlockModel
from api.db.yvos_models import (
    YvosBillingAccountModel,
    YvosBillingLedgerModel,
    YvosBillingOrderModel,
    YvosBillingPlanModel,
    YvosCounterModel,
    YvosDeletionLogModel,
    YvosEmailLogModel,
    YvosInvoiceModel,
    YvosOrgSettingsModel,
    YvosPasswordResetModel,
    YvosPlatformConnectionModel,
    YvosProviderRateModel,
)
from api.enums import WorkflowStatus


def _session():
    from api.db import db_client

    return db_client.async_session()


def _white_label_ids():
    """Workspaces with white label on; a deleted one no longer counts."""
    return (
        select(YvosOrgSettingsModel.organization_id)
        .join(
            OrganizationModel,
            OrganizationModel.id == YvosOrgSettingsModel.organization_id,
        )
        .where(
            YvosOrgSettingsModel.white_label_enabled.is_(True),
            OrganizationModel.deleted_at.is_(None),
        )
    )


def _like(value: str) -> str:
    """A "contains" pattern where % and _ in the search mean themselves."""
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _run_seconds():
    return func.coalesce(
        func.sum(WorkflowRunModel.usage_info["call_duration_seconds"].as_float()), 0
    )


class YvosClient:
    # ------------------------------------------------------------------ #
    # Per-workspace settings (white-label, suspension)
    # ------------------------------------------------------------------ #
    async def get_org_settings(
        self, organization_id: int
    ) -> YvosOrgSettingsModel | None:
        async with _session() as s:
            return await s.get(
                YvosOrgSettingsModel, organization_id, populate_existing=True
            )

    async def upsert_org_settings(
        self, organization_id: int, **fields: Any
    ) -> YvosOrgSettingsModel:
        async with _session() as s:
            row = await s.get(
                YvosOrgSettingsModel, organization_id, populate_existing=True
            )
            if row is None:
                row = YvosOrgSettingsModel(organization_id=organization_id, branding={})
                s.add(row)
            for key, value in fields.items():
                setattr(row, key, value)
            row.updated_at = datetime.now(UTC)
            await s.commit()
            await s.refresh(row)
            return row

    async def get_org_settings_by_domain(
        self, domain: str
    ) -> YvosOrgSettingsModel | None:
        async with _session() as s:
            res = await s.execute(
                select(YvosOrgSettingsModel).where(
                    YvosOrgSettingsModel.custom_domain == domain
                )
            )
            return res.scalar_one_or_none()

    # ------------------------------------------------------------------ #
    # Plans
    # ------------------------------------------------------------------ #
    async def list_plans(self, active_only: bool = False) -> list[YvosBillingPlanModel]:
        async with _session() as s:
            q = select(YvosBillingPlanModel).order_by(YvosBillingPlanModel.id)
            if active_only:
                q = q.where(YvosBillingPlanModel.is_active.is_(True))
            return list((await s.execute(q)).scalars())

    async def get_plan(self, plan_id: int) -> YvosBillingPlanModel | None:
        async with _session() as s:
            return await s.get(YvosBillingPlanModel, plan_id, populate_existing=True)

    async def get_default_plan(self) -> YvosBillingPlanModel | None:
        async with _session() as s:
            res = await s.execute(
                select(YvosBillingPlanModel)
                .where(
                    YvosBillingPlanModel.is_default.is_(True),
                    YvosBillingPlanModel.is_active.is_(True),
                )
                .order_by(YvosBillingPlanModel.id)
                .limit(1)
            )
            return res.scalar_one_or_none()

    async def save_plan(
        self, plan_id: int | None, **fields: Any
    ) -> YvosBillingPlanModel:
        async with _session() as s:
            if fields.get("is_default"):
                await s.execute(update(YvosBillingPlanModel).values(is_default=False))
            if plan_id is None:
                row = YvosBillingPlanModel(**fields)
                s.add(row)
            else:
                row = await s.get(YvosBillingPlanModel, plan_id, populate_existing=True)
                if row is None:
                    raise LookupError("plan not found")
                for key, value in fields.items():
                    setattr(row, key, value)
            await s.commit()
            await s.refresh(row)
            return row

    # ------------------------------------------------------------------ #
    # Billing accounts and the ledger
    # ------------------------------------------------------------------ #
    async def get_billing_account(
        self, organization_id: int
    ) -> YvosBillingAccountModel | None:
        async with _session() as s:
            return await s.get(
                YvosBillingAccountModel, organization_id, populate_existing=True
            )

    async def create_billing_account(
        self,
        organization_id: int,
        plan_id: int,
        opening_credit_paise: int = 0,
        created_by: int | None = None,
    ) -> YvosBillingAccountModel:
        """Create the wallet; idempotent (returns the existing one)."""
        async with _session() as s:
            existing = await s.get(
                YvosBillingAccountModel, organization_id, populate_existing=True
            )
            if existing is not None:
                return existing
            row = YvosBillingAccountModel(
                organization_id=organization_id,
                plan_id=plan_id,
                balance_paise=opening_credit_paise,
                billing_started_at=datetime.now(UTC),
            )
            s.add(row)
            if opening_credit_paise:
                s.add(
                    YvosBillingLedgerModel(
                        organization_id=organization_id,
                        kind="trial",
                        amount_paise=opening_credit_paise,
                        balance_after_paise=opening_credit_paise,
                        description="Opening credit",
                        created_by=created_by,
                    )
                )
            try:
                await s.commit()
            except IntegrityError:
                await s.rollback()
                return await s.get(
                    YvosBillingAccountModel, organization_id, populate_existing=True
                )
            await s.refresh(row)
            return row

    async def list_unbilled_org_ids(self, created_since: datetime) -> list[int]:
        async with _session() as s:
            has_account = select(YvosBillingAccountModel.organization_id).where(
                YvosBillingAccountModel.organization_id == OrganizationModel.id
            )
            res = await s.execute(
                select(OrganizationModel.id).where(
                    OrganizationModel.created_at >= created_since,
                    OrganizationModel.deleted_at.is_(None),
                    ~has_account.exists(),
                )
            )
            return [r[0] for r in res.all()]

    async def list_orgs_awaiting_platform_keys(
        self, created_since: datetime, exclude_org_id: int
    ) -> list[int]:
        """Workspaces created since ``created_since`` whose wallet pays the
        providers but that have no platform key yet."""
        async with _session() as s:
            has_key = select(YvosPlatformConnectionModel.id).where(
                YvosPlatformConnectionModel.organization_id == OrganizationModel.id
            )
            res = await s.execute(
                select(OrganizationModel.id)
                .join(
                    YvosBillingAccountModel,
                    YvosBillingAccountModel.organization_id == OrganizationModel.id,
                )
                .where(
                    OrganizationModel.created_at >= created_since,
                    OrganizationModel.deleted_at.is_(None),
                    OrganizationModel.id != exclude_org_id,
                    YvosBillingAccountModel.platform_pays_providers.is_(True),
                    ~has_key.exists(),
                )
                .order_by(OrganizationModel.id)
            )
            return [r[0] for r in res.all()]

    async def update_billing_account(
        self, organization_id: int, **fields: Any
    ) -> YvosBillingAccountModel | None:
        async with _session() as s:
            row = await s.get(
                YvosBillingAccountModel, organization_id, populate_existing=True
            )
            if row is None:
                return None
            for key, value in fields.items():
                setattr(row, key, value)
            row.updated_at = datetime.now(UTC)
            await s.commit()
            await s.refresh(row)
            return row

    async def apply_ledger_entry(
        self,
        organization_id: int,
        kind: str,
        amount_paise: int,
        *,
        workflow_run_id: int | None = None,
        billed_seconds: int | None = None,
        description: str | None = None,
        created_by: int | None = None,
        cost_paise: int | None = None,
        cost_detail: dict | None = None,
    ) -> tuple[YvosBillingLedgerModel, YvosBillingAccountModel] | None:
        """Add one entry and move the balance, atomically.

        Returns None when the account does not exist, or when this call was
        already charged (the unique run id makes charging idempotent).
        """
        async with _session() as s:
            res = await s.execute(
                select(YvosBillingAccountModel)
                .where(YvosBillingAccountModel.organization_id == organization_id)
                .with_for_update()
            )
            account = res.scalar_one_or_none()
            if account is None:
                return None
            if workflow_run_id is not None:
                dup = await s.execute(
                    select(YvosBillingLedgerModel.id).where(
                        YvosBillingLedgerModel.workflow_run_id == workflow_run_id
                    )
                )
                if dup.first() is not None:
                    return None
            account.balance_paise = int(account.balance_paise) + int(amount_paise)
            account.updated_at = datetime.now(UTC)
            entry = YvosBillingLedgerModel(
                organization_id=organization_id,
                kind=kind,
                amount_paise=amount_paise,
                balance_after_paise=account.balance_paise,
                workflow_run_id=workflow_run_id,
                billed_seconds=billed_seconds,
                description=description,
                created_by=created_by,
                cost_paise=cost_paise,
                cost_detail=cost_detail,
            )
            s.add(entry)
            try:
                await s.commit()
            except IntegrityError:
                await s.rollback()
                return None
            await s.refresh(entry)
            await s.refresh(account)
            return entry, account

    async def list_ledger(
        self, organization_id: int, limit: int = 50, offset: int = 0
    ) -> tuple[list[YvosBillingLedgerModel], int]:
        async with _session() as s:
            base = YvosBillingLedgerModel.organization_id == organization_id
            total = (
                await s.execute(
                    select(func.count(YvosBillingLedgerModel.id)).where(base)
                )
            ).scalar_one()
            rows = (
                await s.execute(
                    select(YvosBillingLedgerModel)
                    .where(base)
                    .order_by(
                        YvosBillingLedgerModel.created_at.desc(),
                        YvosBillingLedgerModel.id.desc(),
                    )
                    .limit(limit)
                    .offset(offset)
                )
            ).scalars()
            return list(rows), int(total)

    async def usage_summary(
        self, organization_id: int, since: datetime
    ) -> dict[str, int]:
        async with _session() as s:
            res = await s.execute(
                select(
                    func.count(YvosBillingLedgerModel.id),
                    func.coalesce(func.sum(YvosBillingLedgerModel.billed_seconds), 0),
                    func.coalesce(func.sum(YvosBillingLedgerModel.amount_paise), 0),
                ).where(
                    YvosBillingLedgerModel.organization_id == organization_id,
                    YvosBillingLedgerModel.kind == "call",
                    YvosBillingLedgerModel.created_at >= since,
                )
            )
            calls, seconds, amount = res.one()
            return {
                "calls": int(calls),
                "seconds": int(seconds),
                "spent_paise": -int(amount),
            }

    async def find_unbilled_runs(
        self, limit: int = 200, exclude_modes: Iterable[str] = ()
    ) -> list[dict[str, Any]]:
        """Completed runs of billed workspaces that have no charge yet."""
        async with _session() as s:
            charged = select(YvosBillingLedgerModel.workflow_run_id).where(
                YvosBillingLedgerModel.workflow_run_id == WorkflowRunModel.id
            )
            q = (
                select(
                    WorkflowRunModel.id,
                    WorkflowModel.organization_id,
                    WorkflowRunModel.usage_info,
                    WorkflowRunModel.mode,
                )
                .join(WorkflowModel, WorkflowModel.id == WorkflowRunModel.workflow_id)
                .join(
                    YvosBillingAccountModel,
                    YvosBillingAccountModel.organization_id
                    == WorkflowModel.organization_id,
                )
                .where(
                    WorkflowRunModel.is_completed.is_(True),
                    WorkflowRunModel.created_at
                    >= YvosBillingAccountModel.billing_started_at,
                    ~charged.exists(),
                )
                .order_by(WorkflowRunModel.id)
                .limit(limit)
            )
            modes = list(exclude_modes)
            if modes:
                q = q.where(WorkflowRunModel.mode.not_in(modes))
            rows = (await s.execute(q)).all()
            return [
                {
                    "workflow_run_id": r[0],
                    "organization_id": r[1],
                    "usage_info": r[2] or {},
                    "mode": r[3],
                }
                for r in rows
            ]

    # ------------------------------------------------------------------ #
    # Razorpay orders and invoices
    # ------------------------------------------------------------------ #
    async def create_order(self, **fields: Any) -> YvosBillingOrderModel:
        async with _session() as s:
            row = YvosBillingOrderModel(**fields)
            s.add(row)
            await s.commit()
            await s.refresh(row)
            return row

    async def get_order(
        self, razorpay_order_id: str, organization_id: int | None = None
    ) -> YvosBillingOrderModel | None:
        async with _session() as s:
            q = select(YvosBillingOrderModel).where(
                YvosBillingOrderModel.razorpay_order_id == razorpay_order_id
            )
            if organization_id is not None:
                q = q.where(YvosBillingOrderModel.organization_id == organization_id)
            return (await s.execute(q)).scalar_one_or_none()

    async def settle_order(
        self,
        razorpay_order_id: str,
        razorpay_payment_id: str,
        invoice_fields: dict[str, Any],
        invoice_prefix: str,
    ) -> tuple[YvosBillingOrderModel, YvosInvoiceModel | None, bool]:
        """Mark an order paid, credit the wallet and issue its invoice, in one
        transaction. Safe to call twice: the second call changes nothing.

        Returns (order, invoice, newly_settled).
        """
        async with _session() as s:
            res = await s.execute(
                select(YvosBillingOrderModel)
                .where(YvosBillingOrderModel.razorpay_order_id == razorpay_order_id)
                .with_for_update()
            )
            order = res.scalar_one_or_none()
            if order is None:
                raise LookupError("order not found")
            if order.status == "paid":
                inv = (
                    await s.execute(
                        select(YvosInvoiceModel).where(
                            YvosInvoiceModel.order_id == order.id
                        )
                    )
                ).scalar_one_or_none()
                return order, inv, False

            acc = (
                await s.execute(
                    select(YvosBillingAccountModel)
                    .where(
                        YvosBillingAccountModel.organization_id == order.organization_id
                    )
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if acc is None:
                raise LookupError("billing account not found")

            now = datetime.now(UTC)
            order.status = "paid"
            order.razorpay_payment_id = razorpay_payment_id
            order.paid_at = now
            acc.balance_paise = int(acc.balance_paise) + int(order.amount_paise)
            acc.updated_at = now
            s.add(
                YvosBillingLedgerModel(
                    organization_id=order.organization_id,
                    kind="topup",
                    amount_paise=order.amount_paise,
                    balance_after_paise=acc.balance_paise,
                    order_id=order.id,
                    description=f"Wallet top-up ({razorpay_payment_id})",
                    created_by=order.created_by,
                )
            )

            counter_name = f"invoice:{invoice_prefix}"
            await s.execute(
                text(
                    "INSERT INTO yvos_counters (name, value) VALUES (:n, 0) "
                    "ON CONFLICT (name) DO NOTHING"
                ),
                {"n": counter_name},
            )
            seq = (
                await s.execute(
                    update(YvosCounterModel)
                    .where(YvosCounterModel.name == counter_name)
                    .values(value=YvosCounterModel.value + 1)
                    .returning(YvosCounterModel.value)
                )
            ).scalar_one()
            invoice = YvosInvoiceModel(
                organization_id=order.organization_id,
                number=f"{invoice_prefix}/{seq:05d}",
                order_id=order.id,
                issued_at=now,
                **invoice_fields,
            )
            s.add(invoice)
            await s.commit()
            await s.refresh(order)
            await s.refresh(invoice)
            return order, invoice, True

    async def list_invoices(self, organization_id: int) -> list[YvosInvoiceModel]:
        async with _session() as s:
            res = await s.execute(
                select(YvosInvoiceModel)
                .where(YvosInvoiceModel.organization_id == organization_id)
                .order_by(YvosInvoiceModel.issued_at.desc())
            )
            return list(res.scalars())

    async def get_invoice(
        self, invoice_id: int, organization_id: int | None
    ) -> YvosInvoiceModel | None:
        async with _session() as s:
            q = select(YvosInvoiceModel).where(YvosInvoiceModel.id == invoice_id)
            if organization_id is not None:
                q = q.where(YvosInvoiceModel.organization_id == organization_id)
            return (await s.execute(q)).scalar_one_or_none()

    async def list_platform_invoices(
        self,
        limit: int,
        offset: int,
        organization_id: int | None = None,
        white_label: bool = False,
    ) -> tuple[list[tuple[YvosInvoiceModel, str | None]], int]:
        """Invoices of every customer, newest first, with the workspace name."""
        async with _session() as s:
            q = select(YvosInvoiceModel, OrganizationModel.name).outerjoin(
                OrganizationModel,
                OrganizationModel.id == YvosInvoiceModel.organization_id,
            )
            if organization_id is not None:
                q = q.where(YvosInvoiceModel.organization_id == organization_id)
            if white_label:
                q = q.where(YvosInvoiceModel.organization_id.in_(_white_label_ids()))
            total = await s.scalar(
                select(func.count()).select_from(
                    q.with_only_columns(YvosInvoiceModel.id).subquery()
                )
            )
            rows = await s.execute(
                q.order_by(
                    YvosInvoiceModel.issued_at.desc(), YvosInvoiceModel.id.desc()
                )
                .limit(limit)
                .offset(offset)
            )
            return [(inv, name) for inv, name in rows], int(total or 0)

    async def accounts_with_owner(self, ids: list[int]) -> list[dict[str, Any]]:
        """These workspaces with their owner, newest first, without deleted ones."""
        async with _session() as s:
            owner = (
                select(func.min(UserModel.email))
                .join(org_users, org_users.c.user_id == UserModel.id)
                .where(
                    org_users.c.organization_id == OrganizationModel.id,
                    org_users.c.role == "owner",
                )
                .correlate(OrganizationModel)
                .scalar_subquery()
            )
            rows = await s.execute(
                select(
                    OrganizationModel.id,
                    OrganizationModel.name,
                    owner,
                    OrganizationModel.created_at,
                )
                .where(
                    OrganizationModel.id.in_(ids),
                    OrganizationModel.deleted_at.is_(None),
                )
                .order_by(OrganizationModel.id.desc())
            )
            return [
                {
                    "organization_id": org_id,
                    "name": name,
                    "owner_email": email,
                    "created_at": created,
                }
                for org_id, name, email, created in rows
            ]

    async def white_label_customers(self) -> dict[int, dict[str, Any]]:
        """Saved brand and invoice totals of each workspace with white label on."""
        async with _session() as s:
            settings = (
                await s.execute(
                    select(
                        YvosOrgSettingsModel.organization_id,
                        YvosOrgSettingsModel.branding,
                        YvosOrgSettingsModel.custom_domain,
                    ).where(YvosOrgSettingsModel.white_label_enabled.is_(True))
                )
            ).all()
            billed = {
                r[0]: (int(r[1]), int(r[2] or 0))
                for r in await s.execute(
                    select(
                        YvosInvoiceModel.organization_id,
                        func.count(YvosInvoiceModel.id),
                        func.sum(YvosInvoiceModel.total_paise),
                    )
                    .where(YvosInvoiceModel.organization_id.in_(_white_label_ids()))
                    .group_by(YvosInvoiceModel.organization_id)
                )
            }
        return {
            org_id: {
                "branding": dict(brand or {}),
                "custom_domain": domain,
                "invoices": billed.get(org_id, (0, 0))[0],
                "invoiced_paise": billed.get(org_id, (0, 0))[1],
            }
            for org_id, brand, domain in settings
        }

    # ------------------------------------------------------------------ #
    # Admin customer list
    # ------------------------------------------------------------------ #
    async def list_customers(
        self, since: datetime, exclude_modes: tuple[str, ...] = ()
    ) -> list[dict[str, Any]]:
        """Every workspace with its owner, wallet and this period's usage.
        Runs whose mode is in ``exclude_modes`` (text chats) are not calls."""
        async with _session() as s:
            orgs = (
                (
                    await s.execute(
                        select(OrganizationModel).order_by(OrganizationModel.id)
                    )
                )
                .scalars()
                .all()
            )
            accounts = {
                a.organization_id: a
                for a in (await s.execute(select(YvosBillingAccountModel))).scalars()
            }
            plans = {
                p.id: p
                for p in (await s.execute(select(YvosBillingPlanModel))).scalars()
            }
            owners_rows = (
                await s.execute(
                    select(
                        org_users.c.organization_id,
                        UserModel.email,
                        org_users.c.role,
                    ).join(UserModel, UserModel.id == org_users.c.user_id)
                )
            ).all()
            members: dict[int, list[tuple[str | None, str | None]]] = {}
            for org_id, email, role in owners_rows:
                members.setdefault(org_id, []).append((email, role))

            run_rows = (
                await s.execute(
                    select(
                        WorkflowModel.organization_id,
                        func.count(WorkflowRunModel.id),
                        _run_seconds(),
                    )
                    .join(
                        WorkflowModel, WorkflowModel.id == WorkflowRunModel.workflow_id
                    )
                    .where(WorkflowRunModel.created_at >= since)
                    .where(WorkflowRunModel.mode.not_in(exclude_modes or ("",)))
                    .group_by(WorkflowModel.organization_id)
                )
            ).all()
            runs = {r[0]: (int(r[1]), int(r[2] or 0)) for r in run_rows}
            last_rows = (
                await s.execute(
                    select(
                        WorkflowModel.organization_id,
                        func.max(WorkflowRunModel.created_at),
                    )
                    .join(
                        WorkflowModel, WorkflowModel.id == WorkflowRunModel.workflow_id
                    )
                    .where(WorkflowRunModel.mode.not_in(exclude_modes or ("",)))
                    .group_by(WorkflowModel.organization_id)
                )
            ).all()
            last_call = {r[0]: r[1] for r in last_rows}
            spend_rows = (
                await s.execute(
                    select(
                        YvosBillingLedgerModel.organization_id,
                        func.coalesce(
                            func.sum(YvosBillingLedgerModel.billed_seconds), 0
                        ),
                        func.coalesce(func.sum(YvosBillingLedgerModel.amount_paise), 0),
                    )
                    .where(
                        YvosBillingLedgerModel.kind == "call",
                        YvosBillingLedgerModel.created_at >= since,
                    )
                    .group_by(YvosBillingLedgerModel.organization_id)
                )
            ).all()
            spend = {r[0]: (int(r[1]), -int(r[2])) for r in spend_rows}

            flag_rows = (
                await s.execute(
                    select(
                        YvosOrgSettingsModel.organization_id,
                        YvosOrgSettingsModel.suspended_at,
                        YvosOrgSettingsModel.white_label_enabled,
                    )
                )
            ).all()
            suspended_ids = {r[0] for r in flag_rows if r[1] is not None}
            white_label_ids = {r[0] for r in flag_rows if r[2]}
            out = []
            for org in orgs:
                acc = accounts.get(org.id)
                plan = plans.get(acc.plan_id) if acc else None
                mem = members.get(org.id, [])
                # The customer is the owner; members are never shown here.
                owner = next((e for e, r in mem if r == "owner"), None)
                out.append(
                    {
                        "organization_id": org.id,
                        "name": getattr(org, "name", None),
                        "created_at": getattr(org, "created_at", None),
                        "deleted": getattr(org, "deleted_at", None) is not None,
                        "owner_email": owner,
                        "members": len(mem),
                        "billing_enabled": acc is not None,
                        "plan_id": acc.plan_id if acc else None,
                        "own_price_paise": acc.own_price_paise if acc else None,
                        "plan_name": plan.name if plan else None,
                        "balance_paise": int(acc.balance_paise) if acc else None,
                        "paused": bool(acc.paused) if acc else False,
                        "suspended": org.id in suspended_ids,
                        "white_label": org.id in white_label_ids,
                        "low_balance": bool(
                            acc
                            and not acc.paused
                            and acc.balance_paise <= acc.low_balance_paise
                        ),
                        "calls_this_period": runs.get(org.id, (0, 0))[0],
                        "seconds_this_period": runs.get(org.id, (0, 0))[1],
                        "billed_seconds_this_period": spend.get(org.id, (0, 0))[0],
                        "spent_paise_this_period": spend.get(org.id, (0, 0))[1],
                        "last_call_at": last_call.get(org.id),
                    }
                )
            return out

    # ------------------------------------------------------------------ #
    # Platform admin panel
    # ------------------------------------------------------------------ #
    async def platform_overview(
        self,
        today: datetime,
        week: datetime,
        month: datetime,
        days_back: datetime,
        exclude_modes: Iterable[str] = (),
        tz_name: str = "UTC",
    ) -> dict[str, Any]:
        """Platform-wide numbers for the admin overview. Days are calendar
        days in ``tz_name``; deleted workspaces are left out of the counts."""
        modes = list(exclude_modes)
        duration = _run_seconds()

        def _calls(since: datetime):
            q = select(func.count(WorkflowRunModel.id), duration).where(
                WorkflowRunModel.created_at >= since
            )
            if modes:
                q = q.where(WorkflowRunModel.mode.not_in(modes))
            return q

        async with _session() as s:
            workspaces = await s.scalar(
                select(func.count(OrganizationModel.id)).where(
                    OrganizationModel.deleted_at.is_(None)
                )
            )
            users = await s.scalar(select(func.count(UserModel.id)))
            new_users = await s.scalar(
                select(func.count(UserModel.id)).where(UserModel.created_at >= month)
            )
            new_workspaces = await s.scalar(
                select(func.count(OrganizationModel.id)).where(
                    OrganizationModel.created_at >= month,
                    OrganizationModel.deleted_at.is_(None),
                )
            )
            calls = {}
            for key, since in (("today", today), ("week", week), ("month", month)):
                count, secs = (await s.execute(_calls(since))).one()
                calls[key] = {"calls": int(count or 0), "seconds": int(secs or 0)}

            day = func.date_trunc(
                "day", func.timezone(tz_name, WorkflowRunModel.created_at)
            )
            daily_q = (
                select(day, func.count(WorkflowRunModel.id), duration)
                .where(WorkflowRunModel.created_at >= days_back)
                .group_by(day)
                .order_by(day)
            )
            if modes:
                daily_q = daily_q.where(WorkflowRunModel.mode.not_in(modes))
            daily = [
                {"day": r[0], "calls": int(r[1] or 0), "seconds": int(r[2] or 0)}
                for r in (await s.execute(daily_q)).all()
            ]

            live_orgs = select(OrganizationModel.id).where(
                OrganizationModel.deleted_at.is_(None)
            )
            accounts = list(
                (
                    await s.execute(
                        select(YvosBillingAccountModel).where(
                            YvosBillingAccountModel.organization_id.in_(live_orgs)
                        )
                    )
                ).scalars()
            )
            topups = await s.scalar(
                select(
                    func.coalesce(func.sum(YvosBillingLedgerModel.amount_paise), 0)
                ).where(
                    YvosBillingLedgerModel.kind == "topup",
                    YvosBillingLedgerModel.created_at >= month,
                )
            )
            charged = await s.scalar(
                select(
                    func.coalesce(func.sum(YvosBillingLedgerModel.amount_paise), 0)
                ).where(
                    YvosBillingLedgerModel.kind == "call",
                    YvosBillingLedgerModel.created_at >= month,
                )
            )
            invoiced = await s.scalar(
                select(func.coalesce(func.sum(YvosInvoiceModel.total_paise), 0)).where(
                    YvosInvoiceModel.issued_at >= month
                )
            )
            suspended = await s.scalar(
                select(func.count(YvosOrgSettingsModel.organization_id)).where(
                    YvosOrgSettingsModel.suspended_at.is_not(None),
                    YvosOrgSettingsModel.organization_id.in_(live_orgs),
                )
            )
            return {
                "workspaces": int(workspaces or 0),
                "users": int(users or 0),
                "new_users_this_month": int(new_users or 0),
                "new_workspaces_this_month": int(new_workspaces or 0),
                "calls": calls,
                "daily": daily,
                "billing_enabled": len(accounts),
                "wallet_total_paise": sum(int(a.balance_paise) for a in accounts),
                "paused": sum(1 for a in accounts if a.paused),
                "low_balance": sum(
                    1
                    for a in accounts
                    if not a.paused and a.balance_paise <= a.low_balance_paise
                ),
                "suspended": int(suspended or 0),
                "topups_this_month_paise": int(topups or 0),
                "charged_this_month_paise": -int(charged or 0),
                "invoiced_this_month_paise": int(invoiced or 0),
            }

    async def list_platform_users(
        self,
        limit: int,
        offset: int,
        search: str | None,
        organization_id: int | None = None,
        role: str | None = None,
        status: str | None = None,
        white_label: bool = False,
    ):
        """``status``: only "admins" (of the platform) or "blocked" people.
        ``white_label``: only people in a workspace with white label on."""
        async with _session() as s:
            q = select(UserModel)
            if status == "admins":
                q = q.where(UserModel.is_superuser.is_(True))
            elif status == "blocked":
                q = q.where(UserModel.id.in_(select(YvosUserBlockModel.user_id)))
            if search:
                q = q.where(UserModel.email.ilike(_like(search.strip()), escape="\\"))
            if organization_id is not None or role or white_label:
                member = select(org_users.c.user_id)
                if white_label:
                    member = member.where(
                        org_users.c.organization_id.in_(_white_label_ids())
                    )
                if organization_id is not None:
                    member = member.where(
                        org_users.c.organization_id == organization_id
                    )
                if role:
                    member = member.where(org_users.c.role == role)
                q = q.where(UserModel.id.in_(member))
            total = await s.scalar(select(func.count()).select_from(q.subquery()))
            users = list(
                (
                    await s.execute(
                        q.order_by(UserModel.id.desc()).limit(limit).offset(offset)
                    )
                ).scalars()
            )
            ids = [u.id for u in users]
            memberships: dict[int, list[dict[str, Any]]] = {}
            blocks: dict[int, YvosUserBlockModel] = {}
            if ids:
                blocks = {
                    b.user_id: b
                    for b in (
                        await s.execute(
                            select(YvosUserBlockModel).where(
                                YvosUserBlockModel.user_id.in_(ids)
                            )
                        )
                    ).scalars()
                }
                rows = (
                    await s.execute(
                        select(
                            org_users.c.user_id,
                            OrganizationModel.id,
                            OrganizationModel.name,
                            org_users.c.role,
                        )
                        .join(
                            OrganizationModel,
                            OrganizationModel.id == org_users.c.organization_id,
                        )
                        .where(org_users.c.user_id.in_(ids))
                    )
                ).all()
                for user_id, org_id, org_name, role in rows:
                    memberships.setdefault(user_id, []).append(
                        {"organization_id": org_id, "name": org_name, "role": role}
                    )
            return [
                {
                    "id": u.id,
                    "email": u.email,
                    "created_at": u.created_at,
                    "is_superuser": bool(u.is_superuser),
                    "blocked_at": blocks[u.id].blocked_at if u.id in blocks else None,
                    "blocked_reason": blocks[u.id].reason if u.id in blocks else None,
                    "workspaces": memberships.get(u.id, []),
                }
                for u in users
            ], int(total or 0)

    async def workspace_detail(
        self, organization_id: int, month: datetime, exclude_modes: tuple[str, ...] = ()
    ) -> dict[str, Any] | None:
        """Calls counts leave out ``exclude_modes`` (text chats); the recent
        list shows calls and chats."""
        async with _session() as s:
            org = await s.get(OrganizationModel, organization_id)
            if org is None:
                return None
            members = [
                {
                    "user_id": r[0],
                    "email": r[1],
                    "role": r[2],
                    "is_superuser": bool(r[3]),
                    "opens_here": r[4] == organization_id,
                }
                for r in (
                    await s.execute(
                        select(
                            UserModel.id,
                            UserModel.email,
                            org_users.c.role,
                            UserModel.is_superuser,
                            UserModel.selected_organization_id,
                        )
                        .join(UserModel, UserModel.id == org_users.c.user_id)
                        .where(org_users.c.organization_id == organization_id)
                        .order_by(UserModel.id)
                    )
                ).all()
            ]
            agents = await s.scalar(
                select(func.count(WorkflowModel.id)).where(
                    WorkflowModel.organization_id == organization_id,
                    WorkflowModel.status == WorkflowStatus.ACTIVE.value,
                )
            )
            run_base = (
                select(WorkflowRunModel.id)
                .join(WorkflowModel, WorkflowModel.id == WorkflowRunModel.workflow_id)
                .where(WorkflowModel.organization_id == organization_id)
                .where(WorkflowRunModel.mode.not_in(exclude_modes or ("",)))
            )
            calls_total = await s.scalar(
                select(func.count()).select_from(run_base.subquery())
            )
            calls_month = await s.scalar(
                select(func.count()).select_from(
                    run_base.where(WorkflowRunModel.created_at >= month).subquery()
                )
            )
            api_keys = await s.scalar(
                select(func.count(APIKeyModel.id)).where(
                    APIKeyModel.organization_id == organization_id,
                    APIKeyModel.archived_at.is_(None),
                )
            )
            recent = [
                {
                    "id": r[0],
                    "agent": r[1],
                    "mode": r[2],
                    "created_at": r[3],
                    "seconds": int(
                        float((r[4] or {}).get("call_duration_seconds") or 0)
                    ),
                    "workflow_id": r[5],
                }
                for r in (
                    await s.execute(
                        select(
                            WorkflowRunModel.id,
                            WorkflowModel.name,
                            WorkflowRunModel.mode,
                            WorkflowRunModel.created_at,
                            WorkflowRunModel.usage_info,
                            WorkflowModel.id,
                        )
                        .join(
                            WorkflowModel,
                            WorkflowModel.id == WorkflowRunModel.workflow_id,
                        )
                        .where(WorkflowModel.organization_id == organization_id)
                        .order_by(WorkflowRunModel.id.desc())
                        .limit(20)
                    )
                ).all()
            ]
            return {
                "organization_id": org.id,
                "name": getattr(org, "name", None),
                "created_at": org.created_at,
                "deleted": org.deleted_at is not None,
                "members": members,
                "agents": int(agents or 0),
                "api_keys": int(api_keys or 0),
                "calls_total": int(calls_total or 0),
                "calls_this_month": int(calls_month or 0),
                "recent_calls": recent,
            }

    async def list_platform_calls(
        self,
        limit: int,
        offset: int,
        organization_id: int | None = None,
        modes: Iterable[str] | None = None,
        search: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Calls and chats of every workspace, newest first. The workspace is
        the one that owns the agent, whoever built it."""
        run, agent, org = WorkflowRunModel, WorkflowModel, OrganizationModel
        where = []
        if organization_id is not None:
            where.append(agent.organization_id == organization_id)
        if modes is not None:
            where.append(run.mode.in_(list(modes)))
        if since is not None:
            where.append(run.created_at >= since)
        if until is not None:
            where.append(run.created_at < until)
        text_search = (search or "").strip()
        if text_search:
            like = _like(text_search)
            matches = [
                agent.name.ilike(like, escape="\\"),
                *(
                    run.initial_context[key].as_string().ilike(like, escape="\\")
                    for key in ("caller_number", "called_number", "phone_number")
                ),
            ]
            number = text_search.lstrip("#")
            if number.isascii() and number.isdigit() and int(number) <= 2**31 - 1:
                matches.append(run.id == int(number))
            where.append(or_(*matches))
        async with _session() as s:
            total = await s.scalar(
                select(func.count(run.id))
                .join(agent, agent.id == run.workflow_id)
                .where(*where)
            )
            rows = (
                await s.execute(
                    select(
                        run.id,
                        run.workflow_id,
                        agent.name,
                        agent.organization_id,
                        org.name,
                        run.mode,
                        run.call_type,
                        run.is_completed,
                        run.usage_info,
                        run.initial_context,
                        run.gathered_context,
                        run.recording_url,
                        run.transcript_url,
                        run.created_at,
                        YvosBillingLedgerModel.amount_paise,
                    )
                    .join(agent, agent.id == run.workflow_id)
                    .outerjoin(org, org.id == agent.organization_id)
                    .outerjoin(
                        YvosBillingLedgerModel,
                        YvosBillingLedgerModel.workflow_run_id == run.id,
                    )
                    .where(*where)
                    .order_by(run.created_at.desc(), run.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
        out = []
        for r in rows:
            initial, gathered = r[9] or {}, r[10] or {}
            call_type = getattr(r[6], "value", r[6])
            other = (
                initial.get("caller_number")
                if call_type == "inbound"
                else initial.get("called_number")
            )
            outcome = gathered.get("mapped_call_disposition")
            out.append(
                {
                    "id": r[0],
                    "workflow_id": r[1],
                    "agent": r[2],
                    "organization_id": r[3],
                    "organization_name": r[4],
                    "mode": r[5],
                    "call_type": call_type,
                    "is_completed": bool(r[7]),
                    "seconds": int(
                        float((r[8] or {}).get("call_duration_seconds") or 0)
                    ),
                    "phone_number": str(other or initial.get("phone_number") or "")
                    or None,
                    "outcome": str(outcome) if outcome else None,
                    "recording_url": r[11],
                    "transcript_url": r[12],
                    "created_at": r[13],
                    "charged_paise": -int(r[14]) if r[14] is not None else None,
                }
            )
        return out, int(total or 0)

    async def ping(self) -> None:
        async with _session() as s:
            await s.execute(text("SELECT 1"))

    # ------------------------------------------------------------------ #
    # Data deletion
    # ------------------------------------------------------------------ #
    async def get_run_storage_info(
        self, workflow_run_id: int, organization_id: int
    ) -> dict[str, Any] | None:
        async with _session() as s:
            res = await s.execute(
                select(
                    WorkflowRunModel.id,
                    WorkflowRunModel.recording_url,
                    WorkflowRunModel.transcript_url,
                    WorkflowRunModel.extra,
                    WorkflowRunModel.storage_backend,
                    WorkflowRunModel.is_completed,
                    WorkflowRunModel.state,
                    WorkflowRunModel.created_at,
                )
                .join(WorkflowModel, WorkflowModel.id == WorkflowRunModel.workflow_id)
                .where(
                    WorkflowRunModel.id == workflow_run_id,
                    WorkflowModel.organization_id == organization_id,
                )
            )
            r = res.first()
            if r is None:
                return None
            return {
                "id": r[0],
                "recording_url": r[1],
                "transcript_url": r[2],
                "extra": r[3] or {},
                "storage_backend": r[4],
                "is_completed": bool(r[5]),
                "state": r[6],
                "created_at": r[7],
            }

    async def delete_run(
        self,
        workflow_run_id: int,
        organization_id: int,
        actor_user_id: int | None,
        details: dict[str, Any],
    ) -> bool:
        async with _session() as s:
            owned = await s.execute(
                select(WorkflowRunModel.id)
                .join(WorkflowModel, WorkflowModel.id == WorkflowRunModel.workflow_id)
                .where(
                    WorkflowRunModel.id == workflow_run_id,
                    WorkflowModel.organization_id == organization_id,
                )
            )
            if owned.first() is None:
                return False
            await s.execute(
                delete(WorkflowRunModel).where(WorkflowRunModel.id == workflow_run_id)
            )
            s.add(
                YvosDeletionLogModel(
                    organization_id=organization_id,
                    actor_user_id=actor_user_id,
                    kind="call",
                    target=str(workflow_run_id),
                    details=details,
                )
            )
            await s.commit()
            return True

    async def list_deletion_log(
        self, organization_id: int
    ) -> list[YvosDeletionLogModel]:
        async with _session() as s:
            res = await s.execute(
                select(YvosDeletionLogModel)
                .where(YvosDeletionLogModel.organization_id == organization_id)
                .order_by(YvosDeletionLogModel.created_at.desc())
                .limit(200)
            )
            return list(res.scalars())

    # ------------------------------------------------------------------ #
    # Account emails (welcome once per user, admin sign-up alert)
    # ------------------------------------------------------------------ #
    async def get_counter(self, name: str) -> int | None:
        async with _session() as s:
            row = await s.get(YvosCounterModel, name, populate_existing=True)
            return int(row.value) if row else None

    async def users_without_email(
        self, kind: str, created_after: datetime, limit: int = 50
    ) -> list[dict[str, Any]]:
        """New users (created after ``created_after``) with an email address
        and no ``kind`` email yet, with their first workspace and role."""
        async with _session() as s:
            sent = select(YvosEmailLogModel.user_id).where(
                YvosEmailLogModel.kind == kind
            )
            users = list(
                (
                    await s.execute(
                        select(UserModel)
                        .where(
                            UserModel.created_at > created_after,
                            UserModel.email.is_not(None),
                            UserModel.id.not_in(sent),
                        )
                        .order_by(UserModel.id)
                        .limit(limit)
                    )
                ).scalars()
            )
            out = []
            for u in users:
                first = (
                    await s.execute(
                        select(
                            OrganizationModel.name,
                            org_users.c.role,
                            OrganizationModel.id,
                        )
                        .join(
                            OrganizationModel,
                            OrganizationModel.id == org_users.c.organization_id,
                        )
                        .where(org_users.c.user_id == u.id)
                        .order_by(org_users.c.organization_id)
                        .limit(1)
                    )
                ).first()
                out.append(
                    {
                        "id": u.id,
                        "email": u.email,
                        "created_at": u.created_at,
                        "workspace": first[0] if first else None,
                        "role": first[1] if first else None,
                        "organization_id": first[2] if first else None,
                    }
                )
            return out

    async def claim_email(self, user_id: int, kind: str) -> bool:
        """Record that ``kind`` goes to this user. False when already taken
        (another worker sent it), so each email is sent at most once."""
        async with _session() as s:
            s.add(YvosEmailLogModel(user_id=user_id, kind=kind))
            try:
                await s.commit()
                return True
            except IntegrityError:
                await s.rollback()
                return False

    async def release_email(self, user_id: int, kind: str) -> None:
        """Undo a claim after a failed send, so the next sweep retries."""
        async with _session() as s:
            await s.execute(
                delete(YvosEmailLogModel).where(
                    YvosEmailLogModel.user_id == user_id,
                    YvosEmailLogModel.kind == kind,
                )
            )
            await s.commit()

    async def platform_admin_emails(self) -> list[str]:
        async with _session() as s:
            res = await s.execute(
                select(UserModel.email).where(
                    UserModel.is_superuser.is_(True), UserModel.email.is_not(None)
                )
            )
            return [e for e in res.scalars() if e]

    # ------------------------------------------------------------------ #
    # Password reset links
    # ------------------------------------------------------------------ #
    async def count_password_resets(self, user_id: int, since: datetime) -> int:
        async with _session() as s:
            return int(
                await s.scalar(
                    select(func.count(YvosPasswordResetModel.id)).where(
                        YvosPasswordResetModel.user_id == user_id,
                        YvosPasswordResetModel.created_at >= since,
                    )
                )
                or 0
            )

    async def create_password_reset(
        self, user_id: int, token_hash: str, expires_at: datetime
    ) -> None:
        async with _session() as s:
            s.add(
                YvosPasswordResetModel(
                    user_id=user_id,
                    token_hash=token_hash,
                    expires_at=expires_at,
                    created_at=datetime.now(UTC),
                )
            )
            await s.commit()

    async def open_password_reset(self, token_hash: str) -> int | None:
        """The user id of an unused, unexpired link, without using it."""
        async with _session() as s:
            return await s.scalar(
                select(YvosPasswordResetModel.user_id).where(
                    YvosPasswordResetModel.token_hash == token_hash,
                    YvosPasswordResetModel.used_at.is_(None),
                    YvosPasswordResetModel.expires_at > datetime.now(UTC),
                )
            )

    async def use_password_reset(self, token_hash: str) -> int | None:
        """Use a link once (atomic) and cancel the user's other open links.
        Returns the user id, or None if the link is used, expired or unknown."""
        now = datetime.now(UTC)
        async with _session() as s:
            user_id = await s.scalar(
                update(YvosPasswordResetModel)
                .where(
                    YvosPasswordResetModel.token_hash == token_hash,
                    YvosPasswordResetModel.used_at.is_(None),
                    YvosPasswordResetModel.expires_at > now,
                )
                .values(used_at=now)
                .returning(YvosPasswordResetModel.user_id)
            )
            if user_id is not None:
                await s.execute(
                    update(YvosPasswordResetModel)
                    .where(
                        YvosPasswordResetModel.user_id == user_id,
                        YvosPasswordResetModel.used_at.is_(None),
                    )
                    .values(used_at=now)
                )
            await s.commit()
            return user_id

    # ------------------------------------------------------------------ #
    # Provider rate card and profit (fork, add-only)
    # ------------------------------------------------------------------ #
    async def list_rates(
        self, active_only: bool = False
    ) -> list[YvosProviderRateModel]:
        async with _session() as s:
            q = select(YvosProviderRateModel).order_by(
                YvosProviderRateModel.kind, YvosProviderRateModel.match
            )
            if active_only:
                q = q.where(YvosProviderRateModel.is_active.is_(True))
            return list((await s.execute(q)).scalars())

    async def save_rate(
        self, rate_id: int | None, **fields: Any
    ) -> YvosProviderRateModel:
        """Create (rate_id None) or update a rate. Raises ValueError on a
        duplicate kind+match or an unknown id."""
        async with _session() as s:
            if "kind" in fields and "match" in fields:
                clash = await s.scalar(
                    select(YvosProviderRateModel.id).where(
                        YvosProviderRateModel.kind == fields["kind"],
                        YvosProviderRateModel.match == fields["match"],
                    )
                )
                if clash is not None and clash != rate_id:
                    raise ValueError(
                        "A rate for this service and model already exists."
                    )
            if rate_id is None:
                row = YvosProviderRateModel(**fields)
                s.add(row)
            else:
                row = await s.get(YvosProviderRateModel, rate_id)
                if row is None:
                    raise ValueError("Rate not found.")
                for key, value in fields.items():
                    setattr(row, key, value)
                row.updated_at = datetime.now(UTC)
            try:
                await s.commit()
            except IntegrityError:
                await s.rollback()
                raise ValueError("A rate for this service and model already exists.")
            await s.refresh(row)
            return row

    async def delete_rate(self, rate_id: int) -> bool:
        async with _session() as s:
            res = await s.execute(
                delete(YvosProviderRateModel).where(YvosProviderRateModel.id == rate_id)
            )
            await s.commit()
            return bool(res.rowcount)

    async def profit_report(
        self, since: datetime, until: datetime, tz_name: str = "UTC"
    ) -> dict[str, Any]:
        """Call revenue, provider cost and margin, by day (in ``tz_name``) and by workspace,
        plus money collected through top-ups (wallet amount, before GST)."""
        L = YvosBillingLedgerModel
        window = and_(L.created_at >= since, L.created_at < until)
        calls = and_(window, L.kind == "call")
        revenue = func.coalesce(func.sum(-L.amount_paise), 0)
        cost = func.coalesce(func.sum(L.cost_paise), 0)
        seconds = func.coalesce(func.sum(L.billed_seconds), 0)
        unknown = func.count(L.id).filter(L.cost_paise.is_(None))
        async with _session() as s:
            total = (
                await s.execute(
                    select(func.count(L.id), seconds, revenue, cost, unknown).where(
                        calls
                    )
                )
            ).one()
            day = func.date_trunc("day", func.timezone(tz_name, L.created_at))
            daily = (
                await s.execute(
                    select(day, func.count(L.id), seconds, revenue, cost)
                    .where(calls)
                    .group_by(day)
                    .order_by(day)
                )
            ).all()
            by_org = (
                await s.execute(
                    select(
                        L.organization_id,
                        OrganizationModel.name,
                        func.count(L.id),
                        seconds,
                        revenue,
                        cost,
                    )
                    .outerjoin(
                        OrganizationModel, OrganizationModel.id == L.organization_id
                    )
                    .where(calls)
                    .group_by(L.organization_id, OrganizationModel.name)
                    .order_by(revenue.desc())
                )
            ).all()
            topups = (
                await s.execute(
                    select(
                        func.count(YvosBillingOrderModel.id),
                        func.coalesce(func.sum(YvosBillingOrderModel.amount_paise), 0),
                        func.coalesce(func.sum(YvosBillingOrderModel.gst_paise), 0),
                        func.coalesce(func.sum(YvosBillingOrderModel.total_paise), 0),
                    ).where(
                        YvosBillingOrderModel.status == "paid",
                        YvosBillingOrderModel.paid_at >= since,
                        YvosBillingOrderModel.paid_at < until,
                    )
                )
            ).one()
            details = (
                await s.execute(
                    select(L.cost_detail).where(calls, L.cost_detail.is_not(None))
                )
            ).scalars()
            by_service: dict[str, int] = {}
            unpriced: dict[str, int] = {}
            for detail in details:
                for line in (detail or {}).get("lines", []):
                    kind = str(line.get("kind"))
                    by_service[kind] = by_service.get(kind, 0) + float(
                        line.get("paise") or 0
                    )
                for item in (detail or {}).get("unpriced", []):
                    key = f"{item.get('kind')}: {item.get('model')}"
                    unpriced[key] = unpriced.get(key, 0) + 1

        def row(count, secs, rev, cst):
            return {
                "calls": int(count or 0),
                "seconds": int(secs or 0),
                "revenue_paise": int(rev or 0),
                "cost_paise": int(cst or 0),
                "margin_paise": int(rev or 0) - int(cst or 0),
            }

        return {
            "totals": {**row(*total[:4]), "calls_without_cost": int(total[4] or 0)},
            "daily": [{"day": r[0], **row(*r[1:])} for r in daily],
            "customers": [
                {
                    "organization_id": r[0],
                    "name": r[1] or f"Workspace {r[0]}",
                    **row(*r[2:]),
                }
                for r in by_org
            ],
            "topups": {
                "count": int(topups[0] or 0),
                "wallet_paise": int(topups[1] or 0),
                "gst_paise": int(topups[2] or 0),
                "collected_paise": int(topups[3] or 0),
            },
            "cost_by_service_paise": {k: int(round(v)) for k, v in by_service.items()},
            "unpriced": [
                {"service": k, "calls": v}
                for k, v in sorted(unpriced.items(), key=lambda kv: -kv[1])
            ],
        }

    # ------------------------------------------------------------------ #
    # Provider keys the platform shares with customer workspaces
    # ------------------------------------------------------------------ #
    async def list_platform_connections(
        self, organization_id: int | None = None
    ) -> list[YvosPlatformConnectionModel]:
        async with _session() as s:
            q = select(YvosPlatformConnectionModel).order_by(
                YvosPlatformConnectionModel.id
            )
            if organization_id is not None:
                q = q.where(
                    YvosPlatformConnectionModel.organization_id == organization_id
                )
            return list((await s.execute(q)).scalars())

    async def platform_connection_uuids(self) -> set[str]:
        async with _session() as s:
            rows = await s.execute(select(YvosPlatformConnectionModel.connection_uuid))
            return {str(r[0]) for r in rows.all()}

    async def get_platform_connection(
        self, organization_id: int, source_connection_uuid: str
    ) -> YvosPlatformConnectionModel | None:
        async with _session() as s:
            return await s.scalar(
                select(YvosPlatformConnectionModel).where(
                    YvosPlatformConnectionModel.organization_id == organization_id,
                    YvosPlatformConnectionModel.source_connection_uuid
                    == source_connection_uuid,
                )
            )

    async def add_platform_connection(
        self, **fields: Any
    ) -> YvosPlatformConnectionModel:
        async with _session() as s:
            row = YvosPlatformConnectionModel(**fields)
            s.add(row)
            await s.commit()
            await s.refresh(row)
            return row

    async def set_platform_connection_revision(
        self, row_id: int, revision: int
    ) -> None:
        async with _session() as s:
            await s.execute(
                update(YvosPlatformConnectionModel)
                .where(YvosPlatformConnectionModel.id == row_id)
                .values(source_revision=revision)
            )
            await s.commit()

    async def remove_platform_connection(self, row_id: int) -> None:
        async with _session() as s:
            await s.execute(
                delete(YvosPlatformConnectionModel).where(
                    YvosPlatformConnectionModel.id == row_id
                )
            )
            await s.commit()


yvos_db = YvosClient()

__all__ = ["YvosClient", "yvos_db", "and_", "or_"]
