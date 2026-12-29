"""Sign in with Google (YourVoiceOS fork, add-only). See
``api/services/yvos/google_sign_in.py`` for how the steps fit together.
Included by ``api/routes/yvos.py``."""

from __future__ import annotations

import secrets
from collections.abc import Awaitable, Callable
from functools import wraps

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from loguru import logger
from pydantic import BaseModel, Field, SecretStr
from redis.exceptions import RedisError

from api.db import db_client
from api.db.models import UserModel
from api.routes import auth
from api.routes.secret_safe import SecretSafeRoute
from api.routes.yvos_admin_access import signed_in_superuser
from api.schemas.auth import SignupRequest, UserResponse
from api.services.auth.depends import get_superuser, require_local_auth
from api.services.yvos import brand_signup
from api.services.yvos import google_sign_in as google

public_router = APIRouter(
    prefix="/google",
    route_class=SecretSafeRoute,
    dependencies=[Depends(require_local_auth)],
)
admin_router = APIRouter(route_class=SecretSafeRoute)


class GoogleAvailableOut(BaseModel):
    available: bool


class GoogleStartIn(BaseModel):
    host: str = Field(max_length=253)
    # SHA-256 (hex) of the secret this browser keeps.
    challenge: str = Field(pattern=r"^[0-9a-f]{64}$")


class GoogleFinishIn(BaseModel):
    state: str = Field(min_length=20, max_length=200)
    # Missing when the person pressed Cancel at Google.
    id_token: SecretStr | None = Field(default=None, max_length=8000)


class GoogleNextOut(BaseModel):
    url: str


class GoogleCompleteIn(BaseModel):
    ticket: str = Field(min_length=20, max_length=200)
    verifier: SecretStr = Field(min_length=20, max_length=200)


class GoogleLinkIn(GoogleCompleteIn):
    password: SecretStr = Field(min_length=1, max_length=200)


class GoogleSessionOut(BaseModel):
    """Signed in (token and user), or: ask the password of ``password_for``
    once and send it with the new ticket."""

    token: str | None = None
    user: UserResponse | None = None
    password_for: str | None = None
    ticket: str | None = None


class GoogleSettingsOut(BaseModel):
    client_id: str | None = None
    return_address: str


class GoogleSettingsIn(BaseModel):
    client_id: str | None = Field(default=None, max_length=200)


def _refusals(route: Callable[..., Awaitable]):
    @wraps(route)
    async def wrapped(*args, **kwargs):
        try:
            return await route(*args, **kwargs)
        except google.GoogleSignInError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except RedisError as exc:
            logger.error("Google sign-in needs Redis: {}", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail="Google sign-in is not working right now."
            )

    return wrapped


def _session(user: UserModel) -> GoogleSessionOut:
    made = auth._local_session(user, user.password_version or 0)
    return GoogleSessionOut(token=made.token, user=made.user)


@public_router.get("", response_model=GoogleAvailableOut)
async def google_available(
    host: str = Query(max_length=253),
) -> GoogleAvailableOut:
    return GoogleAvailableOut(available=await google.available(host))


@public_router.post("/start", response_model=GoogleNextOut)
@_refusals
async def google_start(body: GoogleStartIn) -> GoogleNextOut:
    return GoogleNextOut(url=await google.start(body.host, body.challenge))


@public_router.post("/finish", response_model=GoogleNextOut)
@_refusals
async def google_finish(body: GoogleFinishIn) -> GoogleNextOut:
    token = body.id_token.get_secret_value() if body.id_token else None
    return GoogleNextOut(url=await google.finish(body.state, token))


@public_router.post("/complete", response_model=GoogleSessionOut)
@_refusals
async def google_complete(body: GoogleCompleteIn, request: Request) -> GoogleSessionOut:
    result = await google.complete(body.ticket, body.verifier.get_secret_value())
    if isinstance(result, google.PasswordNeeded):
        return GoogleSessionOut(password_for=result.email, ticket=result.ticket)
    if isinstance(result, google.SignedIn):
        return _session(result.user)

    await google.allow_new_account(request.scope)
    # The ordinary sign-up with a password nobody knows. "Forgot password"
    # sets a real one, and blocking and everything else work as usual.
    made = await auth.signup(
        SignupRequest(
            email=result.email, name=result.name, password=secrets.token_urlsafe(32)
        )
    )
    await google.remember_new_account(made.user.id, result.google_id)
    owner_id, _ = await brand_signup.brand_owner_for_host(result.host)
    if owner_id is not None:
        await brand_signup.remember_safely(made.user.organization_id, owner_id)
    user = await db_client.get_user_by_id(made.user.id)
    return _session(user)


@public_router.post("/link", response_model=GoogleSessionOut)
@_refusals
async def google_link(body: GoogleLinkIn) -> GoogleSessionOut:
    done = await google.link_with_password(
        body.ticket, body.verifier.get_secret_value(), body.password.get_secret_value()
    )
    return _session(done.user)


@admin_router.get("/google-sign-in", response_model=GoogleSettingsOut)
async def google_settings(
    _user: UserModel = Depends(get_superuser),
) -> GoogleSettingsOut:
    return GoogleSettingsOut(
        client_id=await google.client_id(), return_address=google.return_address()
    )


@admin_router.put("/google-sign-in", response_model=GoogleSettingsOut)
@_refusals
async def save_google_settings(
    body: GoogleSettingsIn, _user: UserModel = Depends(signed_in_superuser)
) -> GoogleSettingsOut:
    await google.save_client_id(body.client_id)
    return GoogleSettingsOut(
        client_id=await google.client_id(), return_address=google.return_address()
    )
