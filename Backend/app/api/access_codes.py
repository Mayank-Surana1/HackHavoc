from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import allow_roles
from ..models import Paper, PaperAccessCode, Role, User
from ..services.access_code_service import verify_access_code
from .common import record_audit

router = APIRouter(prefix="/access-codes", tags=["access-codes"])


class AccessCodeVerifyIn(BaseModel):
    code: str = Field(pattern=r"^\d{8}$")


@router.post("/{paper_id}/verify")
def verify_paper_access_code(
    paper_id: UUID,
    payload: AccessCodeVerifyIn,
    centre_user: User = Depends(allow_roles(Role.CENTRE)),
    db: Session = Depends(get_db),
) -> dict:

    now = datetime.now(timezone.utc)

    # Confirm that this paper belongs to the logged-in centre.
    paper = db.scalar(
        select(Paper).where(
            Paper.id == paper_id,
            Paper.centre_id == centre_user.id,
        )
    )

    if paper is None:
        raise HTTPException(404, "Paper not found")

    # Lock the access-code record to prevent concurrent attempts
    # from bypassing the three-attempt limit.
    access_record = db.scalar(
        select(PaperAccessCode)
        .where(
            PaperAccessCode.paper_id == paper.id,
            PaperAccessCode.centre_id == centre_user.id,
        )
        .with_for_update()
    )

    if access_record is None:
        raise HTTPException(
            409,
            "Security code has not been issued for this examination",
        )

    if access_record.invalidated_at is not None:
        raise HTTPException(410, "This security code has been invalidated")

    if access_record.email_status != "sent" or access_record.sent_at is None:
        raise HTTPException(409, "Security code email has not been delivered")

    # If already verified, retain authorization until exam end.
    if access_record.verified_at is not None:
        if (
            access_record.access_expires_at is not None
            and now < access_record.access_expires_at
        ):
            return {
                "verified": True,
                "message": "Examination access is already verified",
                "access_expires_at": access_record.access_expires_at.isoformat(),
            }

        raise HTTPException(410, "Examination access has expired")

    if access_record.failed_attempts >= access_record.max_attempts:
        raise HTTPException(
            429,
            "Maximum security-code attempts exceeded",
        )

    # The code is usable only during its 10-minute validity window.
    if (
        access_record.expires_at is None
        or now < access_record.valid_from
        or now >= access_record.expires_at
    ):
        raise HTTPException(410, "Security code has expired or is not yet valid")

    if access_record.access_expires_at is None:
        raise HTTPException(
            409,
            "Examination access expiry has not been configured",
        )

    if now >= access_record.access_expires_at:
        raise HTTPException(410, "Examination access window has ended")

    correct_code = verify_access_code(
        submitted_code=payload.code,
        stored_hash=access_record.code_hash,
        paper_id=str(paper.id),
        centre_id=str(centre_user.id),
    )

    if not correct_code:
        access_record.failed_attempts += 1

        attempts_remaining = max(
            0,
            access_record.max_attempts - access_record.failed_attempts,
        )

        if attempts_remaining == 0:
            access_record.invalidated_at = now

        record_audit(
            db,
            centre_user.id,
            "paper_access_code_failed",
            "paper",
            str(paper.id),
            {
                "failed_attempts": access_record.failed_attempts,
                "attempts_remaining": attempts_remaining,
            },
        )

        db.commit()

        if attempts_remaining == 0:
            raise HTTPException(
                429,
                "Maximum attempts reached. Security code invalidated.",
            )

        raise HTTPException(
            401,
            f"Incorrect security code. {attempts_remaining} attempt(s) remaining.",
        )

    # Correct code: authorize the centre until the examination ends.
    access_record.verified_at = now

    record_audit(
        db,
        centre_user.id,
        "paper_access_code_verified",
        "paper",
        str(paper.id),
        {
            "access_expires_at": access_record.access_expires_at.isoformat(),
        },
    )

    db.commit()

    return {
        "verified": True,
        "message": "Security code verified successfully",
        "access_expires_at": access_record.access_expires_at.isoformat(),
    }
