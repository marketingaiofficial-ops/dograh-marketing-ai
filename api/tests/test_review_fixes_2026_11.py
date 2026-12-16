"""Tenant-isolation checks for campaign CSV sources and signed storage URLs."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from api.routes.s3_signed_url import get_signed_url
from api.services.authz.context import AuthContext
from api.services.authz.permissions import Perm
from api.services.campaign.sources.csv import CSVSyncService


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "source_id",
    [
        "campaigns/2/abc_contacts.csv",
        "campaigns/1/../2/abc_contacts.csv",
        "campaigns/10/abc_contacts.csv",
    ],
)
async def test_csv_source_from_another_org_is_rejected(source_id):
    service = CSVSyncService()
    with patch.object(service, "_fetch_csv_data", new=AsyncMock()) as fetch:
        result = await service.validate_source(source_id, organization_id=1)

    assert not result.is_valid
    fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_csv_source_from_own_org_is_read():
    service = CSVSyncService()
    rows = [["phone_number"], ["+15551230001"]]
    with patch.object(service, "_fetch_csv_data", new=AsyncMock(return_value=rows)):
        result = await service.validate_source(
            "campaigns/1/abc_contacts.csv", organization_id=1
        )

    assert result.is_valid


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "key",
    [
        "campaigns/1/../../recordings/55.wav",
        "/campaigns/1/x.csv",
    ],
)
async def test_signed_url_rejects_path_climbing_keys(key):
    user = SimpleNamespace(is_superuser=False, selected_organization_id=1)
    # Dograh 1.55 also checks workspace permissions; an owner holds them all.
    context = AuthContext(
        user=user, organization_id=1, role="owner", permissions=frozenset(Perm)
    )
    with pytest.raises(HTTPException) as exc:
        await get_signed_url(
            key=key,
            expires_in=60,
            inline=False,
            storage_backend=None,
            user=user,
            context=context,
        )
    assert exc.value.status_code == 400
