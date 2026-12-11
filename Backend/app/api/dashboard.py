from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import allow_roles
from ..models import (
    AuditEvent,
    CentreProfile,
    CentreStatus,
    Paper,
    PaperAccessGrant,
    PaperStatus,
    Question,
    Role,
    TrusteeApproval,
    User,
    Vote,
)

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def count_rows(db: Session, model, *conditions) -> int:
    statement = select(func.count()).select_from(model)
    if conditions:
        statement = statement.where(*conditions)
    return int(db.scalar(statement) or 0)


def card(label: str, value: str | int, note: str) -> dict[str, str | int]:
    return {"label": label, "value": value, "note": note}


@router.get("/summary")
def dashboard_summary(
    user: User = Depends(allow_roles(Role.ADMIN, Role.SETTER, Role.CENTRE, Role.TRUSTEE)),
    db: Session = Depends(get_db),
) -> dict[str, list[dict[str, str | int]]]:
    if user.role == Role.ADMIN:
        month_start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        cards = [
            card("Questions in review", count_rows(db, Question, Question.status == "submitted"), "Submitted by setters"),
            card("Papers awaiting review", count_rows(db, Paper, Paper.status == PaperStatus.AWAITING_REVIEW), "Trustee decision pending"),
            card("Centre requests", count_rows(db, CentreProfile, CentreProfile.status == CentreStatus.PENDING), "Awaiting your decision"),
            card(
                "Released this month",
                count_rows(db, AuditEvent, AuditEvent.action == "paper.released", AuditEvent.created_at >= month_start),
                "Recorded release actions",
            ),
        ]
    elif user.role == Role.TRUSTEE:
        approvals = count_rows(db, TrusteeApproval, TrusteeApproval.trustee_id == user.id)
        approvals_given = count_rows(
            db,
            TrusteeApproval,
            TrusteeApproval.trustee_id == user.id,
            TrusteeApproval.vote == Vote.APPROVE,
        )
        already_voted = select(TrusteeApproval.paper_id).where(
            TrusteeApproval.trustee_id == user.id,
            TrusteeApproval.paper_version == Paper.version,
        )
        pending_for_trustee = select(func.count()).select_from(Paper).where(
            Paper.status == PaperStatus.AWAITING_REVIEW,
            Paper.id.not_in(already_voted),
        )
        cards = [
            card("Awaiting your review", int(db.scalar(pending_for_trustee) or 0), "Papers you have not voted on"),
            card("Votes recorded", approvals, f"{approvals_given} approvals from you"),
            card("Approved papers", count_rows(db, Paper, Paper.status == PaperStatus.APPROVED), "Ready for admin release"),
            card("Account MFA", "Enabled" if user.mfa_enabled else "Not enabled", "Authenticator status"),
        ]
    elif user.role == Role.SETTER:
        own_questions = Question.setter_id == user.id
        total = count_rows(db, Question, own_questions)
        topics = int(db.scalar(select(func.count(func.distinct(Question.topic))).where(own_questions)) or 0)
        cards = [
            card("My questions", total, "Questions submitted by you"),
            card("Awaiting review", count_rows(db, Question, own_questions, Question.status == "submitted"), "Submitted to admin"),
            card("Approved questions", count_rows(db, Question, own_questions, Question.status == "approved"), "Available for paper generation"),
            card("Topics represented", f"{topics} / 10", "Distinct topics in your submissions"),
        ]
    else:
        profile = db.get(CentreProfile, user.id)
        if profile and profile.status == CentreStatus.APPROVED:
            centre_paper_ids = select(PaperAccessGrant.paper_id).where(
                PaperAccessGrant.centre_id == user.id
            )
            released = int(
                db.scalar(
                    select(func.count()).select_from(Paper).where(
                        Paper.id.in_(centre_paper_ids),
                        Paper.status == PaperStatus.RELEASED,
                    )
                )
                or 0
            )
            scheduled = db.scalars(
                select(Paper.release_at)
                .join(PaperAccessGrant, PaperAccessGrant.paper_id == Paper.id)
                .where(
                    PaperAccessGrant.centre_id == user.id,
                    Paper.status == PaperStatus.APPROVED,
                )
                .order_by(Paper.release_at.asc())
            ).all()
            next_release = scheduled[0].isoformat() if scheduled else "—"
            scheduled_note = "Approved papers awaiting release" if scheduled else "No paper scheduled"
        else:
            released, scheduled, next_release, scheduled_note = 0, [], "—", "Centre approval required"
        cards = [
            card("Available papers", released, "Released for your centre"),
            card("Scheduled papers", len(scheduled), scheduled_note),
            card("Next release", next_release, "Shown in your local time" if scheduled else "No upcoming release"),
            card("Account MFA", "Enabled" if user.mfa_enabled else "Not enabled", "Authenticator status"),
        ]

    return {"cards": cards}
