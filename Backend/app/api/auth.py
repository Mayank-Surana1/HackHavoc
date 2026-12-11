import hashlib
import hmac
import secrets
import pyotp
from datetime import timedelta
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user
from ..models import AuditEvent, CentreProfile, CentreStatus, LoginThrottle, RefreshSession, Role, User, now_utc
from ..rate_limit import limiter
from ..schemas import CentreRegistration, LoginIn
from ..security import (
    DUMMY_PASSWORD_HASH,
    create_token,
    decrypt_mfa_secret,
    encrypt_mfa_secret,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["authentication"])
LOGIN_WINDOW_MINUTES = 15
LOGIN_LOCKOUT_MINUTES = 15
MAX_FAILED_LOGINS = 5
REFRESH_COOKIE_PATH = "/api/auth"


def _login_identifier(user: User) -> str:
    # HMAC prevents the throttle table from becoming an email-address lookup list.
    message = f"user:{user.id}".encode("utf-8")
    return hmac.new(settings.jwt_secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _get_lockout_row(db: Session, user: User) -> LoginThrottle:
    key = _login_identifier(user)
    db.execute(
        insert(LoginThrottle)
        .values(identifier_hash=key, failed_attempts=0, window_started_at=now_utc())
        .on_conflict_do_nothing(index_elements=[LoginThrottle.identifier_hash])
    )
    return db.scalar(
        select(LoginThrottle)
        .where(LoginThrottle.identifier_hash == key)
        .with_for_update()
    )


def _reset_expired_window(row: LoginThrottle, now) -> None:
    if row.window_started_at < now - timedelta(minutes=LOGIN_WINDOW_MINUTES):
        row.failed_attempts = 0
        row.window_started_at = now
        row.locked_until = None
    elif row.locked_until and row.locked_until <= now:
        row.failed_attempts = 0
        row.window_started_at = now
        row.locked_until = None


def _record_failed_login(db: Session, user: User, row: LoginThrottle, now) -> None:
    row.failed_attempts += 1
    if row.failed_attempts >= MAX_FAILED_LOGINS:
        row.locked_until = now + timedelta(minutes=LOGIN_LOCKOUT_MINUTES)
    db.add(AuditEvent(
        actor_id=user.id,
        action="auth.login_failed",
        object_type="user",
        object_id=str(user.id),
    ))
    db.commit()


def _hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_refresh_session(
    user_id,
    now,
    family_id=None,
    family_expires_at=None,
) -> tuple[str, RefreshSession]:
    family_id = family_id or uuid4()
    family_expires_at = family_expires_at or now + timedelta(days=settings.refresh_session_days)
    expires_at = min(now + timedelta(days=settings.refresh_token_days), family_expires_at)
    raw_token = secrets.token_urlsafe(48)
    session = RefreshSession(
        user_id=user_id,
        token_hash=_hash_refresh_token(raw_token),
        family_id=family_id,
        expires_at=expires_at,
        family_expires_at=family_expires_at,
    )
    return raw_token, session


def _set_refresh_cookie(response: Response, token: str, expires_at, now) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=token,
        max_age=max(0, int((expires_at - now).total_seconds())),
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=settings.refresh_cookie_samesite,
        path=REFRESH_COOKIE_PATH,
    )


def _require_same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    allowed = {value.strip() for value in settings.allowed_origins.split(",") if value.strip()}
    if not origin or origin not in allowed:
        raise HTTPException(403, "Request origin is not allowed")


@router.post("/register-centre", status_code=201)
@limiter.limit("5/hour")
def register_centre(
    request: Request,
    response: Response,
    payload: CentreRegistration,
    db: Session = Depends(get_db),
):
    email = str(payload.email).strip().lower()
    email_exists = db.scalar(select(User.id).where(func.lower(User.email) == email))
    registration_exists = db.scalar(
        select(CentreProfile.user_id).where(
            CentreProfile.registration_id == payload.registration_id.strip()
        )
    )
    if email_exists:
        raise HTTPException(409, "Email is already registered")
    if registration_exists:
        raise HTTPException(409, "Registration ID is already in use")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=Role.CENTRE,
    )
    db.add(user)
    db.flush()
    db.add(CentreProfile(
        user_id=user.id,
        centre_name=payload.centre_name.strip(),
        registration_id=payload.registration_id.strip(),
        status=CentreStatus.PENDING,
    ))
    db.add(AuditEvent(
        actor_id=user.id,
        action="centre.registered",
        object_type="centre",
        object_id=str(user.id),
    ))
    db.commit()
    return {"status": CentreStatus.PENDING.value}


@router.post("/login")
@limiter.limit("5/minute")
def login(
    request: Request,
    response: Response,
    payload: LoginIn,
    db: Session = Depends(get_db),
):
    email = str(payload.email).strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))

    if not user:
        verify_password(payload.password, DUMMY_PASSWORD_HASH)
        raise HTTPException(401, "Invalid email or password")

    now = now_utc()
    lockout = _get_lockout_row(db, user)
    _reset_expired_window(lockout, now)
    if lockout.locked_until and lockout.locked_until > now:
        verify_password(payload.password, DUMMY_PASSWORD_HASH)
        db.rollback()
        raise HTTPException(401, "Invalid email or password")

    # Use Argon2 for every known-account password check to reduce timing differences.
    password_is_valid = verify_password(payload.password, user.password_hash)
    if not user.is_active or not password_is_valid:
        _record_failed_login(db, user, lockout, now)
        raise HTTPException(401, "Invalid email or password")

    if user.mfa_enabled:
        secret = decrypt_mfa_secret(user.mfa_secret or "")
        if not payload.totp_code or not pyotp.TOTP(secret).verify(payload.totp_code, valid_window=1):
            _record_failed_login(db, user, lockout, now)
            raise HTTPException(401, "Invalid email or password")

    lockout.failed_attempts = 0
    lockout.locked_until = None
    lockout.window_started_at = now
    centre = db.get(CentreProfile, user.id) if user.role == Role.CENTRE else None
    db.add(AuditEvent(
        actor_id=user.id,
        action="auth.login_succeeded",
        object_type="user",
        object_id=str(user.id),
        metadata_json={"role": user.role.value, "mfa_verified": user.mfa_enabled},
    ))
    raw_refresh_token, refresh_session = _new_refresh_session(user.id, now)
    db.add(refresh_session)
    db.commit()
    _set_refresh_cookie(response, raw_refresh_token, refresh_session.expires_at, now)

    return {
        "access_token": create_token(str(user.id), user.role.value),
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "role": user.role.value,
        "name": user.full_name,
        "mfa_setup_required": user.role in (Role.ADMIN, Role.TRUSTEE, Role.CENTRE) and not user.mfa_enabled,
        "centre_status": centre.status.value if centre else None,
    }


@router.post("/refresh")
@limiter.limit("10/minute")
def refresh_access_token(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    _require_same_origin(request)
    raw_token = request.cookies.get(settings.refresh_cookie_name)
    if not raw_token:
        raise HTTPException(401, "Refresh session is missing")

    current = db.scalar(
        select(RefreshSession)
        .where(RefreshSession.token_hash == _hash_refresh_token(raw_token))
        .with_for_update()
    )
    if not current:
        raise HTTPException(401, "Refresh session is invalid")

    now = now_utc()
    if current.revoked_at:
        # Reuse of a rotated token signals possible theft; revoke its whole family.
        db.execute(
            update(RefreshSession)
            .where(RefreshSession.family_id == current.family_id, RefreshSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        db.commit()
        raise HTTPException(401, "Refresh session is no longer valid")

    if current.expires_at <= now or current.family_expires_at <= now:
        current.revoked_at = now
        db.commit()
        raise HTTPException(401, "Refresh session has expired")

    user = db.get(User, current.user_id)
    if not user or not user.is_active:
        current.revoked_at = now
        db.commit()
        raise HTTPException(401, "Refresh session is no longer valid")

    raw_next_token, next_session = _new_refresh_session(
        user.id,
        now,
        family_id=current.family_id,
        family_expires_at=current.family_expires_at,
    )
    current.revoked_at = now
    current.replaced_by_hash = next_session.token_hash
    db.add(next_session)
    db.add(AuditEvent(
        actor_id=user.id,
        action="auth.session_refreshed",
        object_type="user",
        object_id=str(user.id),
    ))
    db.commit()
    _set_refresh_cookie(response, raw_next_token, next_session.expires_at, now)

    return {
        "access_token": create_token(str(user.id), user.role.value),
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
    }


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    _require_same_origin(request)
    raw_token = request.cookies.get(settings.refresh_cookie_name)
    if raw_token:
        current = db.scalar(
            select(RefreshSession)
            .where(RefreshSession.token_hash == _hash_refresh_token(raw_token))
            .with_for_update()
        )
        if current and not current.revoked_at:
            current.revoked_at = now_utc()
            db.add(AuditEvent(
                actor_id=current.user_id,
                action="auth.logged_out",
                object_type="user",
                object_id=str(current.user_id),
            ))
            db.commit()

    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="strict",
    )
    return {"status": "signed_out"}


@router.post("/mfa/enroll")
@limiter.limit("5/hour")
def enroll_mfa(
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.mfa_enabled:
        raise HTTPException(409, "MFA is already enabled")

    # Reuse a pending seed if enrollment is retried; replacing it would invalidate
    # any authenticator account the user already added.
    if user.mfa_secret:
        secret = decrypt_mfa_secret(user.mfa_secret)
    else:
        secret = pyotp.random_base32()
        user.mfa_secret = encrypt_mfa_secret(secret)
        db.add(AuditEvent(
            actor_id=user.id,
            action="mfa.enrollment_started",
            object_type="user",
            object_id=str(user.id),
        ))
        db.commit()
    return {
        "otpauth_uri": pyotp.TOTP(secret).provisioning_uri(
            user.email,
            issuer_name="Ghost Paper",
        ),
    }


@router.post("/mfa/confirm")
@limiter.limit("5/minute")
def confirm_mfa(
    request: Request,
    response: Response,
    code: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if len(code) != 6 or not code.isdigit() or not user.mfa_secret:
        raise HTTPException(400, "Enter a valid six-digit authenticator code")

    secret = decrypt_mfa_secret(user.mfa_secret)
    if not pyotp.TOTP(secret).verify(code, valid_window=1):
        db.add(AuditEvent(
            actor_id=user.id,
            action="mfa.enrollment_verification_failed",
            object_type="user",
            object_id=str(user.id),
        ))
        db.commit()
        raise HTTPException(400, "Invalid authenticator code")

    user.mfa_enabled = True
    db.add(AuditEvent(
        actor_id=user.id,
        action="mfa.enabled",
        object_type="user",
        object_id=str(user.id),
    ))
    db.commit()
    return {"mfa_enabled": True}


