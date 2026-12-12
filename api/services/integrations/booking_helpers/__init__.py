"""Booking helpers: voice-friendly endpoints for calendar platforms.

Add-only package (no workflow node, no runtime hooks). It only adds small
HTTP endpoints under ``/api/v1/booking-helpers`` that a normal HTTP API tool
can call during a live call. They exist because some platform APIs are hard
for a voice agent to call directly, e.g. GoHighLevel's free-slots endpoint
wants epoch milliseconds and booking needs a contact id first.

The caller's own platform token is passed straight through (the tool's
credential sets the ``Authorization`` header); nothing is stored here.
"""

from __future__ import annotations

from api.services.integrations.base import IntegrationPackageSpec
from api.services.integrations.registry import register_package

from .ghl import router as ghl_router

PACKAGE = register_package(
    IntegrationPackageSpec(
        name="booking_helpers",
        routers=(ghl_router,),
    )
)
