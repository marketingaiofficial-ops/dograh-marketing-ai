"""Settings of the public pricing and legal pages (fork, add-only)."""

from fastapi import APIRouter
from pydantic import BaseModel

from api.services.yvos import config

router = APIRouter(prefix="/public/yvos", tags=["yourvoiceos-public"])


class PublicSiteOut(BaseModel):
    enabled: bool
    pricing: bool = False
    company: str = ""
    address: str = ""
    gstin: str = ""
    email: str = ""
    grievance_officer: str = ""
    city: str = ""
    hosting: str = ""
    gst_percent: float = 18


@router.get("/site", response_model=PublicSiteOut)
async def public_site() -> PublicSiteOut:
    if not config.public_pages_enabled():
        return PublicSiteOut(enabled=False)
    return PublicSiteOut(
        enabled=True,
        pricing=config.pricing_page_enabled(),
        gst_percent=config.gst_rate_bps() / 100,
        **config.legal_contact(),
    )
