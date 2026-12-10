
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Paper,
    PaperAccessCode,
    PaperStatus,
    CentreProfile,
    User
)
from app.services.access_code_service import (
    generate_access_code,
    hash_access_code,
)
from app.services.email_service import send_security_code_email


logger = logging.getLogger(__name__)

CODE_VALIDITY_MINUTES = 10
EXAM_DURATION_HOURS = 3
EMAIL_LEAD_TIME_HOURS = 1


def process_due_access_codes(db: Session) -> int:
    """
    Find examinations whose one-hour-before-exam email window
    is currently active and send their security codes.

    Run this function from one dedicated scheduler worker.
    """

    now = datetime.now(timezone.utc)

    # The code must be sent within its 10-minute validity window.
    window_start = now - timedelta(minutes=CODE_VALIDITY_MINUTES)
    window_end = now + timedelta(hours=EMAIL_LEAD_TIME_HOURS)

    statement = (
        select(Paper, CentreProfile, User)
        .join(
            CentreProfile,
            CentreProfile.user_id == Paper.centre_id,
        )
        .join(
            User,
            User.id == CentreProfile.user_id,
        )
        .where(
            Paper.exam_start_at.is_not(None),
            Paper.exam_start_at > window_start + timedelta(
                hours=EMAIL_LEAD_TIME_HOURS
            ),
            Paper.exam_start_at <= window_end,
            Paper.status.in_([
                PaperStatus.APPROVED,
                PaperStatus.RELEASED,
            ]),
        )
        .with_for_update(of=Paper, skip_locked=True)
    )

    due_papers = db.execute(statement).all()

    emails_sent = 0

    for paper, centre, user in due_papers:

        valid_from = paper.exam_start_at - timedelta(
            hours=EMAIL_LEAD_TIME_HOURS
        )

        expires_at = valid_from + timedelta(
            minutes=CODE_VALIDITY_MINUTES
        )

        access_expires_at = paper.exam_start_at + timedelta(
            hours=EXAM_DURATION_HOURS
        )

        # Do not send a code after its 10-minute window.
        if not (valid_from <= now < expires_at):
            continue

        existing = db.scalar(
            select(PaperAccessCode)
            .where(
                PaperAccessCode.paper_id == paper.id,
                PaperAccessCode.centre_id == paper.centre_id,
            )
            .with_for_update()
        )

        # Avoid sending an already delivered code again.
        if existing and existing.email_status == "sent":
            continue

        code = generate_access_code()

        code_hash = hash_access_code(
            code,
            str(paper.id),
            str(paper.centre_id),
        )

        if existing:
            # Reissue: invalidate the previous code.
            existing.code_hash = code_hash
            existing.valid_from = valid_from
            existing.expires_at = expires_at
            existing.access_expires_at = access_expires_at
            existing.failed_attempts = 0
            existing.max_attempts = 3
            existing.verified_at = None
            existing.sent_at = None
            existing.invalidated_at = None
            existing.email_status = "pending"

            access_record = existing

        else:
            access_record = PaperAccessCode(
                paper_id=paper.id,
                centre_id=paper.centre_id,
                code_hash=code_hash,
                valid_from=valid_from,
                expires_at=expires_at,
                access_expires_at=access_expires_at,
                failed_attempts=0,
                max_attempts=3,
                email_status="pending",
            )

            db.add(access_record)

        try:
            # Send the code to the registered centre email.
            send_security_code_email(
                recipient_email=user.email,
                center_name=centre.centre_name,
                exam_name="GHOST PAPER Examination",
                security_code=code,
            )

            access_record.sent_at = datetime.now(timezone.utc)
            access_record.email_status = "sent"

            db.commit()
            emails_sent += 1

        except Exception:
            db.rollback()

            logger.exception(
                "Security-code email delivery failed for paper %s",
                paper.id,
            )

    return emails_sent
