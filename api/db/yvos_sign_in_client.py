"""Database access for platform settings and Google sign-in links
(YourVoiceOS fork, add-only)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from api.db.yvos_sign_in_models import (
    YvosGoogleAccountModel,
    YvosPlatformSettingModel,
)


def _session():
    from api.db import db_client

    return db_client.async_session()


class YvosSignInClient:
    async def get_setting(self, key: str) -> Any | None:
        async with _session() as s:
            row = await s.get(YvosPlatformSettingModel, key, populate_existing=True)
            return row.value if row else None

    async def set_setting(self, key: str, value: Any | None) -> None:
        """None removes it."""
        async with _session() as s:
            row = await s.get(YvosPlatformSettingModel, key, populate_existing=True)
            if value is None:
                if row is not None:
                    await s.delete(row)
            elif row is None:
                s.add(YvosPlatformSettingModel(key=key, value=value))
            else:
                row.value = value
                row.updated_at = datetime.now(UTC)
            await s.commit()

    async def user_of_google(self, google_id: str) -> int | None:
        async with _session() as s:
            return await s.scalar(
                select(YvosGoogleAccountModel.user_id).where(
                    YvosGoogleAccountModel.google_id == google_id
                )
            )

    async def link_google(self, user_id: int, google_id: str) -> bool:
        """False when this person already uses another Google account, or this
        Google account belongs to somebody else."""
        async with _session() as s:
            row = await s.get(YvosGoogleAccountModel, user_id)
            if row is not None:
                return row.google_id == google_id
            s.add(YvosGoogleAccountModel(user_id=user_id, google_id=google_id))
            try:
                await s.commit()
            except IntegrityError:
                return False
            return True


yvos_sign_in_db = YvosSignInClient()
