"""Show this product's own name where shared code says Dograh.

One place that renames text on its way out (API errors, the API description,
the assistant's instructions and the guides it reads), so the shared code keeps
its wording and taking an upstream release stays simple. Only the capitalised
name in prose changes: ids, keys, headers and package names are left alone.
"""

import re
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

from api.constants import BACKEND_API_ENDPOINT, UI_APP_URL

OUR_NAME = "YourVoiceOS"
HELP_URL = f"{str(UI_APP_URL).rstrip('/')}/help"

_NAME = re.compile(r"\bDograh\b")
# Text in an OpenAPI document. Names, paths and examples are the contract.
_OPENAPI_TEXT = {"title", "description", "summary"}


def with_our_name(text: str) -> str:
    return _NAME.sub(
        OUR_NAME,
        text.replace(
            "https://docs.dograh.com/integrations/telephony/dograh-sip",
            f"{HELP_URL}/integrations/telephony/sip",
        ).replace("https://docs.dograh.com", HELP_URL),
    )


def guide_with_our_name(text: str) -> str:
    """A documentation page as our customers should read it: our addresses and
    the website widget's current names too."""
    for old, new in (
        ("https://app.dograh.com", str(UI_APP_URL).rstrip("/")),
        ("https://api.dograh.com", str(BACKEND_API_ENDPOINT).rstrip("/")),
        ("DograhWidget", "YourVoiceOSWidget"),
        ("dograh-widget", "yourvoiceos-widget"),
        ("dograh-inline-container", "yourvoiceos-inline-container"),
        ("data-dograh-context", "data-yourvoiceos-context"),
    ):
        text = text.replace(old, new)
    return with_our_name(text)


def detail_with_our_name(detail: Any) -> Any:
    """Rename every text in an error detail, which may be a string or JSON."""
    if isinstance(detail, str):
        return with_our_name(detail)
    if isinstance(detail, dict):
        return {key: detail_with_our_name(value) for key, value in detail.items()}
    if isinstance(detail, list):
        return [detail_with_our_name(value) for value in detail]
    return detail


def openapi_with_our_name(node: Any) -> Any:
    """Rename the prose of an OpenAPI document."""
    if isinstance(node, dict):
        return {
            key: _NAME.sub(OUR_NAME, value)
            if key in _OPENAPI_TEXT and isinstance(value, str)
            else openapi_with_our_name(value)
            for key, value in node.items()
        }
    if isinstance(node, list):
        return [openapi_with_our_name(value) for value in node]
    return node


async def _http_exception_with_our_name(
    request: Request, exc: StarletteHTTPException
) -> Response:
    """FastAPI's own response for the error, with the name in it changed."""
    renamed = StarletteHTTPException(
        status_code=exc.status_code,
        detail=detail_with_our_name(exc.detail),
        headers=getattr(exc, "headers", None),
    )
    return await http_exception_handler(request, renamed)


def use_our_name(app: FastAPI) -> None:
    """Rename API errors and the served API description."""
    app.add_exception_handler(StarletteHTTPException, _http_exception_with_our_name)

    original_openapi = app.openapi

    def openapi() -> dict:
        if app.openapi_schema is None:
            app.openapi_schema = openapi_with_our_name(original_openapi())
        return app.openapi_schema

    app.openapi = openapi
