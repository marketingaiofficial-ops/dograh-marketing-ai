"""Database access for the YourVoiceOS launch add-ons (fork, add-only):
wallet warning emails and simulator test cases."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select

from api.db.models import OrganizationModel, UserModel
from api.db.models import organization_users_association as org_users
from api.db.yvos_launch_models import YvosBalanceAlertModel, YvosTestCaseModel
from api.db.yvos_models import YvosBillingAccountModel, YvosBillingLedgerModel

LOW = "low"
EMPTY = "empty"


def _session():
    from api.db import db_client

    return db_client.async_session()


def _level(balance_paise: int, low_balance_paise: int) -> str | None:
    if balance_paise <= 0:
        return EMPTY
    return LOW if balance_paise <= low_balance_paise else None


class YvosLaunchClient:
    # ------------------------------------------------------------------ #
    # Wallet warnings
    # ------------------------------------------------------------------ #
    async def orgs_with_balance_change(self) -> list[int]:
        """Workspaces whose wallet state differs from the last warning.

        A wallet that never held money is left alone: a workspace that has
        just been given an empty wallet has nothing to be warned about.
        """
        account, alert = YvosBillingAccountModel, YvosBalanceAlertModel
        funded = (
            select(YvosBillingLedgerModel.id)
            .where(
                YvosBillingLedgerModel.organization_id == account.organization_id,
                YvosBillingLedgerModel.amount_paise > 0,
            )
            .exists()
        )
        async with _session() as s:
            rows = (
                await s.execute(
                    select(
                        account.organization_id,
                        account.balance_paise,
                        account.low_balance_paise,
                        alert.level,
                    )
                    .join(
                        OrganizationModel,
                        OrganizationModel.id == account.organization_id,
                    )
                    .outerjoin(alert, alert.organization_id == account.organization_id)
                    .where(OrganizationModel.deleted_at.is_(None), funded)
                )
            ).all()
        return [
            org_id
            for org_id, balance, low, level in rows
            if _level(int(balance), int(low)) != level
        ]

    async def claim_balance_alert(
        self, organization_id: int
    ) -> tuple[str, str | None, int] | None:
        """Record the wallet's current state and return
        ``(level, previous_level, balance_paise)`` when a warning must go out.

        The account row is locked, so two workers never send the same warning.
        Going back from empty to merely low (a small top-up) is recorded
        without an email: whoever paid knows.
        """
        async with _session() as s:
            account = (
                await s.execute(
                    select(YvosBillingAccountModel)
                    .where(YvosBillingAccountModel.organization_id == organization_id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalar_one_or_none()
            if account is None:
                return None
            balance = int(account.balance_paise)
            level = _level(balance, int(account.low_balance_paise))
            row = await s.get(
                YvosBalanceAlertModel, organization_id, populate_existing=True
            )
            previous = row.level if row else None
            if level == previous:
                return None
            if level is None:
                await s.delete(row)
            elif row is None:
                s.add(
                    YvosBalanceAlertModel(
                        organization_id=organization_id,
                        level=level,
                        balance_paise=balance,
                    )
                )
            else:
                row.level, row.balance_paise = level, balance
                row.sent_at = datetime.now(UTC)
            await s.commit()
        if level is None or (previous == EMPTY and level == LOW):
            return None
        return level, previous, balance

    async def release_balance_alert(
        self, organization_id: int, previous: str | None
    ) -> None:
        """Undo a claim after every send failed, so the next sweep retries."""
        async with _session() as s:
            if previous is None:
                await s.execute(
                    delete(YvosBalanceAlertModel).where(
                        YvosBalanceAlertModel.organization_id == organization_id
                    )
                )
            else:
                row = await s.get(YvosBalanceAlertModel, organization_id)
                if row is not None:
                    row.level = previous
            await s.commit()

    async def billing_contacts(self, organization_id: int) -> tuple[str, list[str]]:
        """Workspace name and the addresses billing emails go to: the billing
        email when the customer set one, otherwise its owners and admins."""
        async with _session() as s:
            org = await s.get(OrganizationModel, organization_id)
            account = await s.get(YvosBillingAccountModel, organization_id)
            name = (org.name if org else None) or "your workspace"
            if account is not None and (account.billing_email or "").strip():
                return name, [account.billing_email.strip()]
            res = await s.execute(
                select(UserModel.email)
                .join(org_users, org_users.c.user_id == UserModel.id)
                .where(
                    org_users.c.organization_id == organization_id,
                    org_users.c.role.in_(("owner", "admin")),
                    UserModel.email.is_not(None),
                )
                .order_by(UserModel.id)
                .limit(10)
            )
            return name, [e for e in res.scalars() if e]

    # ------------------------------------------------------------------ #
    # Simulator test cases
    # ------------------------------------------------------------------ #
    async def list_test_cases(
        self, organization_id: int, workflow_id: int
    ) -> list[YvosTestCaseModel]:
        async with _session() as s:
            res = await s.execute(
                select(YvosTestCaseModel)
                .where(
                    YvosTestCaseModel.organization_id == organization_id,
                    YvosTestCaseModel.workflow_id == workflow_id,
                )
                .order_by(YvosTestCaseModel.id)
            )
            return list(res.scalars())

    async def count_test_cases(self, organization_id: int, workflow_id: int) -> int:
        async with _session() as s:
            return int(
                await s.scalar(
                    select(func.count(YvosTestCaseModel.id)).where(
                        YvosTestCaseModel.organization_id == organization_id,
                        YvosTestCaseModel.workflow_id == workflow_id,
                    )
                )
                or 0
            )

    async def create_test_case(self, **fields: Any) -> YvosTestCaseModel:
        async with _session() as s:
            row = YvosTestCaseModel(**fields)
            s.add(row)
            await s.commit()
            await s.refresh(row)
            return row

    async def update_test_case(
        self, organization_id: int, workflow_id: int, case_id: int, **fields: Any
    ) -> YvosTestCaseModel | None:
        async with _session() as s:
            row = await self._case(s, organization_id, workflow_id, case_id)
            if row is None:
                return None
            for key, value in fields.items():
                setattr(row, key, value)
            await s.commit()
            await s.refresh(row)
            return row

    async def delete_test_case(
        self, organization_id: int, workflow_id: int, case_id: int
    ) -> bool:
        async with _session() as s:
            row = await self._case(s, organization_id, workflow_id, case_id)
            if row is None:
                return False
            await s.delete(row)
            await s.commit()
            return True

    @staticmethod
    async def _case(s, organization_id: int, workflow_id: int, case_id: int):
        res = await s.execute(
            select(YvosTestCaseModel).where(
                YvosTestCaseModel.id == case_id,
                YvosTestCaseModel.organization_id == organization_id,
                YvosTestCaseModel.workflow_id == workflow_id,
            )
        )
        return res.scalar_one_or_none()


yvos_launch_db = YvosLaunchClient()
