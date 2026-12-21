from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, select

from app.api.deps import PrincipalDep, SessionDep
from app.core.config import get_settings
from app.core.enums import Role
from app.core.security import (
    Principal,
    create_access_token,
    hash_password,
    login_throttle,
    verify_password,
)
from app.models.tenant import Tenant, User
from app.schemas.auth import (
    LoginRequest,
    MeResponse,
    SignupRequest,
    TokenResponse,
    UserOut,
)
from app.services import audit
from app.services.audit import Actor
from app.services.tenants import tenant_out, unique_slug

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Verifying against a real hash keeps response time similar for unknown emails.
_DUMMY_HASH = hash_password("not-a-real-password-1")


def _token_response(user: User, tenant: Tenant) -> TokenResponse:
    principal = Principal(user.id, tenant.id, user.role, user.email)
    token, expires = create_access_token(principal)
    return TokenResponse(
        access_token=token,
        expires_at=expires,
        user=UserOut.model_validate(user),
        organization=tenant_out(tenant),
    )


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, request: Request, session: SessionDep) -> TokenResponse:
    email = body.email.lower()
    client = request.client.host if request.client else "unknown"
    key = f"{email}|{client}"
    if login_throttle.is_locked(key):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed attempts. Try again later."
        )
    user = await session.scalar(select(User).where(func.lower(User.email) == email))
    if user is None:
        verify_password(_DUMMY_HASH, body.password)
        login_throttle.fail(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if not verify_password(user.password_hash, body.password) or not user.is_active:
        login_throttle.fail(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    login_throttle.reset(key)
    user.last_login_at = datetime.now(UTC)
    tenant = await session.get_one(Tenant, user.tenant_id)
    await audit.record(
        session,
        tenant_id=tenant.id,
        actor=Actor(user.id, user.email),
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        data={"ip": client},
    )
    await session.commit()
    return _token_response(user, tenant)


@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def signup(body: SignupRequest, session: SessionDep) -> TokenResponse:
    if not get_settings().allow_signup:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Self-service signup is disabled")
    email = body.email.lower()
    if await session.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email exists")
    tenant = Tenant(
        name=body.organization_name, slug=await unique_slug(session, body.organization_name)
    )
    session.add(tenant)
    await session.flush()
    user = User(
        tenant_id=tenant.id,
        email=email,
        full_name=body.full_name,
        role=Role.ADMIN,
        password_hash=hash_password(body.password),
    )
    session.add(user)
    await session.flush()
    await audit.record(
        session,
        tenant_id=tenant.id,
        actor=Actor(user.id, user.email),
        action="organization.created",
        entity_type="tenant",
        entity_id=tenant.id,
        data={"name": tenant.name},
    )
    await session.commit()
    await session.refresh(user)
    return _token_response(user, tenant)


@router.get("/me", response_model=MeResponse)
async def me(principal: PrincipalDep, session: SessionDep) -> MeResponse:
    user = await session.get(User, principal.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account is disabled")
    tenant = await session.get_one(Tenant, principal.tenant_id)
    return MeResponse(user=UserOut.model_validate(user), organization=tenant_out(tenant))
