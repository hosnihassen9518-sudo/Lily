from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.models.access_control import AccessSession, ServicePrincipal
from app.services.access_sessions import issue_session
from app.services.access_audit import audit
from app.services.audit_capture import active_audit
from app.core.security import (
    hash_password,
    verify_password,
)
from app.db.session import get_db
from app.models.user import User
from app.models.home import Home
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])

from pydantic import BaseModel, Field
from datetime import datetime, timezone
from app.models.device_lifecycle import MobileSession
from app.services.mobile_sessions import (
    issue_mobile_session,
    rotate_mobile_session,
    digest,
)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=256)
    request_id: str = Field(min_length=8, max_length=64)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=256)


def identify_audit(db, user=None, email=None):
    context = active_audit.get()
    if context is not None:
        context.identify(db, user, email)
    return context


def record_auth(db, action, channel, *, user=None, email=None, result='success'):
    actor_id = user.id if user else None
    username = user.email if user else email
    target = user.id if user else username or ''
    states = {
        'login': ({'session': 'signed out'}, {'session': 'active', 'channel': channel}),
        'logout': ({'session': 'active', 'channel': channel}, {'session': 'revoked'}),
    }
    before, after = states.get(action, (None, None)) if result == 'success' else (None, None)
    audit(db, actor_id, f'auth.{action}', target, result, details={
        'username': username,
        'object_type': 'Session' if action != 'register' else 'User',
        'action_type': action.capitalize(),
        'description': f'{channel.capitalize()} {action}' + (' denied' if result != 'success' else ''),
        'before': before,
        'after': after,
    })


def reject_login(db, email, channel):
    context = identify_audit(db, email=email)
    record_auth(db, 'login', channel, email=email, result='denied')
    db.commit()
    if context is not None:
        context.recorded_denial = True
    raise HTTPException(401, 'Invalid credentials')


@router.post("/mobile/login")
def mobile_login(
    payload: LoginRequest, request: Request, db: Session = Depends(get_db)
):
    from app.services.rate_limits import login_limit, failed_account

    identify_audit(db, email=payload.email.lower())
    login_limit(db, request, payload.email)
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if (
        not user
        or user.is_admin
        or db.get(ServicePrincipal, user.id)
        or not user.is_active
        or not verify_password(payload.password, user.password_hash)
    ):
        failed_account(db, payload.email)
        reject_login(db, payload.email.lower(), 'mobile')
    identify_audit(db, user)
    record_auth(db, 'login', 'mobile', user=user)
    return issue_mobile_session(db, user)


@router.post("/mobile/register")
def mobile_register(
    payload: RegisterRequest, request: Request, db: Session = Depends(get_db)
):
    user = create_account(payload, request, db)
    return issue_mobile_session(db, user)


@router.post("/mobile/refresh")
def mobile_refresh(
    payload: RefreshRequest, request: Request, db: Session = Depends(get_db)
):
    from app.services.rate_limits import public_auth_limit

    public_auth_limit(db, request)
    identify_audit(db)
    result = rotate_mobile_session(db, payload.refresh_token, payload.request_id)
    row = db.get(MobileSession, result['session_id'])
    user = db.get(User, row.user_id)
    identify_audit(db, user)
    record_auth(db, 'refresh', 'mobile', user=user)
    db.commit()
    return result


@router.post("/mobile/logout")
def mobile_logout(
    payload: LogoutRequest, request: Request, db: Session = Depends(get_db)
):
    from app.services.rate_limits import public_auth_limit

    identify_audit(db)
    public_auth_limit(db, request)
    hashed = digest(payload.refresh_token)
    row = db.scalar(
        select(MobileSession).where(
            (MobileSession.current_refresh_hash == hashed)
            | (MobileSession.previous_refresh_hash == hashed)
        ).with_for_update().execution_options(populate_existing=True)
    )
    if row:
        user = db.get(User, row.user_id)
        identify_audit(db, user)
        if not row.revoked_at:
            row.revoked_at = datetime.now(timezone.utc)
            access = db.get(AccessSession, row.id)
            if access and not access.revoked_at:
                access.revoked_at = row.revoked_at
            record_auth(db, 'logout', 'mobile', user=user)
            db.commit()
    return {"ok": True}


def create_account(
    payload: RegisterRequest,
    request: Request,
    db: Session,
):
    from app.services.rate_limits import public_auth_limit

    identify_audit(db, email=payload.email.lower())
    public_auth_limit(db, request)
    email = payload.email.lower()

    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(
            status_code=409,
            detail="Email already registered",
        )

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        first_name=payload.first_name,
        last_name=payload.last_name,
    )

    db.add(user)
    db.flush()
    db.add(Home(owner_id=user.id, name="My Home", timezone="Europe/Paris"))
    identify_audit(db, user)
    record_auth(db, 'register', 'mobile', user=user)
    return user


@router.post("/register", response_model=TokenResponse)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    user = create_account(payload, request, db)
    return TokenResponse(access_token=issue_mobile_session(db, user)["access_token"])


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    from app.services.rate_limits import login_limit, failed_account

    identify_audit(db, email=payload.email.lower())
    login_limit(db, request, payload.email)
    user = db.scalar(select(User).where(User.email == payload.email.lower()))

    if (
        not user
        or not user.is_admin
        or not user.is_active
        or db.get(ServicePrincipal, user.id)
        or not verify_password(
            payload.password,
            user.password_hash,
        )
    ):
        failed_account(db, payload.email)
        reject_login(db, payload.email.lower(), 'portal')

    identify_audit(db, user)
    record_auth(db, 'login', 'portal', user=user)
    return TokenResponse(access_token=issue_session(db, user)["access_token"])


@router.post("/logout")
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user._access.auth_method != 'portal':
        raise HTTPException(403, 'Portal session required.')
    row = db.scalar(select(AccessSession).where(
        AccessSession.id == user._access.session_id,
    ).with_for_update().execution_options(populate_existing=True))
    if row and row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        record_auth(db, 'logout', 'portal', user=user)
        db.commit()
    return {'ok': True}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {
        "id": user.id,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "is_admin": user._access.auth_method == "portal" and bool(db_role_keys(user)),
        "permissions": sorted(user._access.permissions),
        "roles": list(db_role_keys(user)),
        "session_id": user._access.session_id,
        "auth_method": user._access.auth_method,
    }


def db_role_keys(user):
    return getattr(user._access, "portal_roles", ())
