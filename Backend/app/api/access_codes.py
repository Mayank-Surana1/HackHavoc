from datetime import datetime, timezone
from uuid import UUID

import pyotp
from cryptography.exceptions import InvalidTag
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import allow_roles
from ..models import AuditEvent, Paper, PaperAccessGrant, PaperStatus, Role, User
from ..rate_limit import limiter
from ..security import decrypt_mfa_secret

router = APIRouter(prefix="/access-codes", tags=["paper access"])


class AuthenticatorCodeIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


@router.post("/{paper_id}/verify")
@limiter.limit("5/minute")
def verify_paper_access_code(
    request: Request,
    response: Response,
    paper_id: UUID,
    payload: AuthenticatorCodeIn,
    centre_user: User = Depends(allow_roles(Role.CENTRE)),
    db: Session = Depends(get_db),
) -> dict[str, str | bool]:
    now = datetime.now(timezone.utc)

    paper = db.scalar(
        select(Paper)
        .join(PaperAccessGrant, PaperAccessGrant.paper_id == Paper.id)
        .where(
            Paper.id == paper_id,
            PaperAccessGrant.centre_id == centre_user.id,
        )
    )
    if paper is None:
        raise HTTPException(404, "Paper not found")

    if paper.status != PaperStatus.RELEASED or paper.release_at > now:
        raise HTTPException(409, "This paper is not available for access yet")

    grant = db.scalar(
        select(PaperAccessGrant)
        .where(
            PaperAccessGrant.paper_id == paper.id,
            PaperAccessGrant.centre_id == centre_user.id,
        )
        .with_for_update()
    )
    if grant is None:
        raise HTTPException(409, "Paper access has not been configured")

    if grant.invalidated_at is not None:
        raise HTTPException(410, "Paper access is locked after failed attempts")

    if now >= grant.access_expires_at:
        raise HTTPException(410, "The examination access window has ended")

    if not centre_user.mfa_enabled or not centre_user.mfa_secret:
        raise HTTPException(403, "Set up an authenticator app before opening papers")

    try:
        secret = decrypt_mfa_secret(centre_user.mfa_secret)
    except InvalidTag as error:
        raise HTTPException(
            500,
            "The authenticator secret cannot be decrypted. APP_ENCRYPTION_KEY must match the key used when the centre enrolled MFA.",
        ) from error
    valid_code = pyotp.TOTP(secret).verify(payload.code, valid_window=1)
    if not valid_code:
        grant.failed_attempts += 1
        attempts_remaining = max(0, grant.max_attempts - grant.failed_attempts)
        if attempts_remaining == 0:
            grant.invalidated_at = now

        db.add(
            AuditEvent(
                actor_id=centre_user.id,
                action="paper_totp_access_failed",
                object_type="paper",
                object_id=str(paper.id),
                metadata_json={
                    "failed_attempts": grant.failed_attempts,
                    "attempts_remaining": attempts_remaining,
                },
            )
        )
        db.commit()

        if attempts_remaining == 0:
            raise HTTPException(429, "Maximum attempts reached. Paper access is locked.")
        raise HTTPException(
            401,
            f"Invalid authenticator code. {attempts_remaining} attempt(s) remaining.",
        )

    grant.verified_at = now
    db.add(
        AuditEvent(
            actor_id=centre_user.id,
            action="paper_totp_access_verified",
            object_type="paper",
            object_id=str(paper.id),
            metadata_json={"access_expires_at": grant.access_expires_at.isoformat()},
        )
    )
    db.commit()

    return {
        "verified": True,
        "message": "Authenticator code verified successfully",
        "access_expires_at": grant.access_expires_at.isoformat(),
    }
