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
from api.db.yvos_models import (
    YvosApiKeyScopeModel,
    YvosBillingAccountModel,
    YvosBillingLedgerModel,
    YvosBillingOrderModel,
    YvosBillingPlanModel,
    YvosCounterModel,
    YvosDeletionLogModel,
    YvosInvoiceModel,
    YvosOrgSettingsModel,
)


def _session():
    from api.db import db_client

    return db_client.async_session()


class YvosClient:
    # ------------------------------------------------------------------ #
    # API key scopes
    # ------------------------------------------------------------------ #
    async def get_api_key_scope(self, api_key_id: int) -> list[str] | None:
        async with _session() as s:
            row = await s.get(YvosApiKeyScopeModel, api_key_id, populate_existing=True)
            return list(row.permissions) if row is not None else None

    async def get_api_key_in_org(
        self, api_key_id: int, organization_id: int
    ) -> APIKeyModel | None:
        async with _session() as s:
            res = await s.execute(
                select(APIKeyModel).where(
                    APIKeyModel.id == api_key_id,
                    APIKeyModel.organization_id == organization_id,
                    APIKeyModel.archived_at.is_(None),
                )
            )
            return res.scalar_one_or_none()

    async def set_api_key_scope(
        self, api_key_id: int, permissions: list[str] | None
    ) -> None:
        async with _session() as s:
            row = await s.get(YvosApiKeyScopeModel, api_key_id, populate_existing=True)
            if permissions is None:
                if row is not None:
                    await s.delete(row)
            elif row is None:
                s.add(
                    YvosApiKeyScopeModel(api_key_id=api_key_id, permissions=permissions)
                )
            else:
                row.permissions = permissions
                row.updated_at = datetime.now(UTC)
            await s.commit()

    async def list_api_key_scopes(self, organization_id: int) -> dict[int, list[str]]:
        async with _session() as s:
            res = await s.execute(
                select(YvosApiKeyScopeModel)
                .join(APIKeyModel, APIKeyModel.id == YvosApiKeyScopeModel.api_key_id)
                .where(APIKeyModel.organization_id == organization_id)
            )
            return {r.api_key_id: list(r.permissions) for r in res.scalars()}

    # ------------------------------------------------------------------ #
    # Per-workspace settings (webhook signing, branding)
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

    # ------------------------------------------------------------------ #
    # Admin customer list
    # ------------------------------------------------------------------ #
    async def list_customers(self, since: datetime) -> list[dict[str, Any]]:
        """Every workspace with its owner, wallet and this period's usage."""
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
                        func.max(WorkflowRunModel.created_at),
                    )
                    .join(
                        WorkflowModel, WorkflowModel.id == WorkflowRunModel.workflow_id
                    )
                    .where(WorkflowRunModel.created_at >= since)
                    .group_by(WorkflowModel.organization_id)
                )
            ).all()
            runs = {r[0]: (int(r[1]), r[2]) for r in run_rows}
            last_rows = (
                await s.execute(
                    select(
                        WorkflowModel.organization_id,
                        func.max(WorkflowRunModel.created_at),
                    )
                    .join(
                        WorkflowModel, WorkflowModel.id == WorkflowRunModel.workflow_id
                    )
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

            out = []
            for org in orgs:
                acc = accounts.get(org.id)
                plan = plans.get(acc.plan_id) if acc else None
                mem = members.get(org.id, [])
                owner = next((e for e, r in mem if r == "owner"), None) or (
                    mem[0][0] if mem else None
                )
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
                        "plan_name": plan.name if plan else None,
                        "balance_paise": int(acc.balance_paise) if acc else None,
                        "paused": bool(acc.paused) if acc else False,
                        "calls_this_period": runs.get(org.id, (0, None))[0],
                        "billed_seconds_this_period": spend.get(org.id, (0, 0))[0],
                        "spent_paise_this_period": spend.get(org.id, (0, 0))[1],
                        "last_call_at": last_call.get(org.id),
                    }
                )
            return out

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

    async def list_org_run_storage_info(
        self, organization_id: int
    ) -> list[dict[str, Any]]:
        async with _session() as s:
            res = await s.execute(
                select(
                    WorkflowRunModel.id,
                    WorkflowRunModel.recording_url,
                    WorkflowRunModel.transcript_url,
                    WorkflowRunModel.extra,
                    WorkflowRunModel.storage_backend,
                )
                .join(WorkflowModel, WorkflowModel.id == WorkflowRunModel.workflow_id)
                .where(WorkflowModel.organization_id == organization_id)
            )
            return [
                {
                    "id": r[0],
                    "recording_url": r[1],
                    "transcript_url": r[2],
                    "extra": r[3] or {},
                    "storage_backend": r[4],
                }
                for r in res.all()
            ]

    async def list_org_recording_keys(
        self, organization_id: int
    ) -> list[tuple[str, str]]:
        async with _session() as s:
            res = await s.execute(
                text(
                    "SELECT storage_key, storage_backend::text FROM workflow_recordings "
                    "WHERE organization_id = :o"
                ),
                {"o": organization_id},
            )
            return [(r[0], r[1]) for r in res.all()]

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

    async def erase_workspace_content(
        self,
        organization_id: int,
        actor_user_id: int | None,
        details: dict[str, Any],
    ) -> dict[str, int]:
        """Delete every agent, call, file, credential, number and key of one
        workspace, in foreign-key order, in one transaction. Billing ledger
        and invoices stay (tax records). Returns row counts per table."""
        o = {"o": organization_id}
        wf = "SELECT id FROM workflows WHERE organization_id = :o"
        camp = "SELECT id FROM campaigns WHERE organization_id = :o"
        steps = [
            ("workflow_runs", f"DELETE FROM workflow_runs WHERE workflow_id IN ({wf})"),
            ("queued_runs", f"DELETE FROM queued_runs WHERE campaign_id IN ({camp})"),
            ("campaigns", "DELETE FROM campaigns WHERE organization_id = :o"),
            (
                "workflow_builder_runs",
                "DELETE FROM workflow_builder_runs WHERE organization_id = :o",
            ),
            (
                "workflow_builder_conversations",
                "DELETE FROM workflow_builder_conversations WHERE organization_id = :o",
            ),
            (
                "workflow_builder_agent_memory",
                "DELETE FROM workflow_builder_agent_memory WHERE organization_id = :o",
            ),
            (
                "tool_mutation_receipts",
                "DELETE FROM tool_mutation_receipts WHERE organization_id = :o",
            ),
            (
                "workflows_unrelease",
                "UPDATE workflows SET released_definition_id = NULL "
                "WHERE organization_id = :o",
            ),
            (
                "workflow_definitions",
                f"DELETE FROM workflow_definitions WHERE workflow_id IN ({wf})",
            ),
            ("workflows", "DELETE FROM workflows WHERE organization_id = :o"),
            ("integrations", "DELETE FROM integrations WHERE organization_id = :o"),
            ("folders", "DELETE FROM folders WHERE organization_id = :o"),
            (
                "knowledge_base_documents",
                "DELETE FROM knowledge_base_documents WHERE organization_id = :o",
            ),
            ("tools", "DELETE FROM tools WHERE organization_id = :o"),
            (
                "external_credentials",
                "DELETE FROM external_credentials WHERE organization_id = :o",
            ),
            (
                "model_configurations",
                "DELETE FROM model_configurations WHERE organization_id = :o",
            ),
            (
                "provider_connections",
                "DELETE FROM provider_connections WHERE organization_id = :o",
            ),
            (
                "telephony_configurations",
                "DELETE FROM telephony_configurations WHERE organization_id = :o",
            ),
            ("api_keys", "DELETE FROM api_keys WHERE organization_id = :o"),
            (
                "yvos_org_settings",
                "DELETE FROM yvos_org_settings WHERE organization_id = :o",
            ),
        ]
        counts: dict[str, int] = {}
        async with _session() as s:
            for name, sql in steps:
                res = await s.execute(text(sql), o)
                counts[name] = int(res.rowcount or 0)
            s.add(
                YvosDeletionLogModel(
                    organization_id=organization_id,
                    actor_user_id=actor_user_id,
                    kind="workspace",
                    target=str(organization_id),
                    details={**details, "rows": counts},
                )
            )
            await s.commit()
        return counts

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


yvos_db = YvosClient()

__all__ = ["YvosClient", "yvos_db", "and_", "or_"]
