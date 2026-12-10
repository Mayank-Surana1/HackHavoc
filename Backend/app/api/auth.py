import hashlib
from datetime import datetime, timedelta, timezone

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import CentreProfile, LoginThrottle, Role, User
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
from .common import record_audit

router = APIRouter(prefix="/auth", tags=["auth"])

_FAILURE_WINDOW = timedelta(minutes=15)
_LOCKOUT_TIME = timedelta(minutes=15)
_MAX_FAILURES = 5


def _failure_key(email: str) -> str:
    return hashlib.sha256(email.casefold().encode("utf-8")).hexdigest()


def _record_failed_login(db: Session, identifier: str, now: datetime) -> None:
    throttle = db.get(LoginThrottle, identifier)
    if throttle is None:
        throttle = LoginThrottle(
            identifier_hash=identifier,
            failed_attempts=0,
            window_started_at=now,
        )
        db.add(throttle)
    elif now - throttle.window_started_at >= _FAILURE_WINDOW:
        throttle.failed_attempts = 0
        throttle.window_started_at = now
        throttle.locked_until = None

    throttle.failed_attempts += 1
    if throttle.failed_attempts >= _MAX_FAILURES:
        throttle.locked_until = now + _LOCKOUT_TIME
    db.commit()


def _session_response(user: User, centre: CentreProfile | None) -> dict[str, object]:
    mfa_setup_required = user.role in (Role.ADMIN, Role.TRUSTEE) and not user.mfa_enabled
    return {
        "access_token": create_token(str(user.id), user.role.value),
        "token_type": "bearer",
        "role": user.role.value,
        "name": user.full_name,
        "mfa_setup_required": mfa_setup_required,
        "centre_status": centre.status.value if centre else None,
    }


@router.post("/register-centre", status_code=201)
def register_centre(payload: CentreRegistration, db: Session = Depends(get_db)) -> dict[str, str]:
    email = str(payload.email).casefold()
    existing_user = db.scalar(select(User.id).where(User.email == email))
    existing_registration = db.scalar(
        select(CentreProfile.user_id).where(
            CentreProfile.registration_id == payload.registration_id
        )
    )
    if existing_user or existing_registration:
        raise HTTPException(409, "Email or registration reference is already registered")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=Role.CENTRE,
    )
    db.add(user)
    db.flush()
    profile = CentreProfile(
        user_id=user.id,
        centre_name=payload.centre_name.strip(),
        registration_id=payload.registration_id.strip(),
    )
    db.add(profile)
    record_audit(
        db,
        user.id,
        "centre_registered",
        "centre",
        str(user.id),
    )
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "Email or registration reference is already registered") from error
    return {"status": profile.status.value}


@router.post("/login")
@limiter.limit("10/minute")
def login(
    request: Request,
    payload: LoginIn,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    now = datetime.now(timezone.utc)
    identifier = _failure_key(str(payload.email))
    throttle = db.get(LoginThrottle, identifier)
    if throttle and throttle.locked_until and throttle.locked_until > now:
        raise HTTPException(429, "Too many failed sign-in attempts; try again later")

    email = str(payload.email).casefold()
    user = db.scalar(select(User).where(User.email == email))
    password_hash = user.password_hash if user else DUMMY_PASSWORD_HASH
    password_valid = verify_password(payload.password, password_hash)
    authenticated = bool(user and user.is_active and password_valid)

    if authenticated and user and user.role in (Role.ADMIN, Role.TRUSTEE) and user.mfa_enabled:
        if not payload.totp_code or not user.mfa_secret:
            authenticated = False
        else:
            secret = decrypt_mfa_secret(user.mfa_secret)
            authenticated = pyotp.TOTP(secret).verify(payload.totp_code, valid_window=1)

    if not authenticated or user is None:
        _record_failed_login(db, identifier, now)
        raise HTTPException(401, "Invalid email, password, or authenticator code")

    if throttle:
        db.delete(throttle)
    record_audit(db, user.id, "login_succeeded", "user", str(user.id))
    db.commit()
    centre = db.get(CentreProfile, user.id) if user.role == Role.CENTRE else None
    return _session_response(user, centre)


@router.post("/mfa/enroll")
def begin_mfa_enrollment(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if user.role not in (Role.ADMIN, Role.TRUSTEE):
        raise HTTPException(403, "MFA enrollment is only available to administrators and trustees")
    if user.mfa_enabled:
        raise HTTPException(409, "MFA is already enabled for this account")

    secret = pyotp.random_base32()
    user.mfa_secret = encrypt_mfa_secret(secret)
    record_audit(db, user.id, "mfa_enrollment_started", "user", str(user.id))
    db.commit()
    uri = pyotp.TOTP(secret).provisioning_uri(
        name=user.email,
        issuer_name="Ghost Paper",
    )
    return {"otpauth_uri": uri}


@router.post("/mfa/confirm")
def confirm_mfa_enrollment(
    code: str = Query(pattern=r"^\d{6}$"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if user.role not in (Role.ADMIN, Role.TRUSTEE):
        raise HTTPException(403, "MFA enrollment is only available to administrators and trustees")
    if user.mfa_enabled:
        raise HTTPException(409, "MFA is already enabled for this account")
    if not user.mfa_secret:
        raise HTTPException(409, "Start MFA enrollment before confirming a code")

    secret = decrypt_mfa_secret(user.mfa_secret)
    if not pyotp.TOTP(secret).verify(code, valid_window=1):
        raise HTTPException(400, "Invalid authenticator code")

    user.mfa_enabled = True
    record_audit(db, user.id, "mfa_enabled", "user", str(user.id))
    db.commit()
    return {"status": "enabled"}
