from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import allow_roles
from ..models import (
    AuditEvent,
    CentreProfile,
    CentreStatus,
    Paper,
    PaperStatus,
    Question,
    Role,
    User,
)
from ..schemas import PaperOut, UserCreate
from ..security import hash_password
from .common import paper_outputs, record_audit

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/users", status_code=201)
def create_user(
    payload: UserCreate,
    admin: User = Depends(allow_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    try:
        role = Role(payload.role)
    except ValueError as error:
        raise HTTPException(422, "Role must be setter or trustee") from error
    if role not in (Role.SETTER, Role.TRUSTEE):
        raise HTTPException(422, "Only setter and trustee accounts can be provisioned here")

    email = str(payload.email).casefold()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")

    if role == Role.TRUSTEE:
        trustee_count = db.scalar(
            select(func.count()).select_from(User).where(
                User.role == Role.TRUSTEE,
                User.is_active.is_(True),
            )
        )
        if trustee_count >= 5:
            raise HTTPException(409, "Exactly five active trustees are supported")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=role,
    )
    db.add(user)
    db.flush()
    record_audit(
        db,
        admin.id,
        "user_created",
        "user",
        str(user.id),
        {"role": role.value},
    )
    db.commit()
    return {"email": user.email, "role": user.role.value}


@router.get("/centres")
def list_centres(
    status: CentreStatus | None = None,
    _admin: User = Depends(allow_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    statement = (
        select(CentreProfile, User)
        .join(User, User.id == CentreProfile.user_id)
        .order_by(CentreProfile.centre_name)
    )
    if status is not None:
        statement = statement.where(CentreProfile.status == status)

    return [
        {
            "id": str(profile.user_id),
            "centre_name": profile.centre_name,
            "registration_id": profile.registration_id,
            "email": user.email,
            "status": profile.status.value,
        }
        for profile, user in db.execute(statement)
    ]


@router.post("/centres/{centre_id}/decision")
def decide_centre(
    centre_id: UUID,
    approve: bool,
    admin: User = Depends(allow_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    profile = db.get(CentreProfile, centre_id)
    if profile is None:
        raise HTTPException(404, "Centre not found")
    if profile.status != CentreStatus.PENDING:
        raise HTTPException(409, "This centre request has already been reviewed")

    profile.status = CentreStatus.APPROVED if approve else CentreStatus.REJECTED
    profile.reviewed_by = admin.id
    record_audit(
        db,
        admin.id,
        "centre_approved" if approve else "centre_rejected",
        "centre",
        str(centre_id),
    )
    db.commit()
    return {"status": profile.status.value}


@router.get("/questions")
def list_questions(
    status: str = Query(default="submitted", pattern="^(submitted|approved|rejected)$"),
    _admin: User = Depends(allow_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    rows = db.execute(
        select(Question, User)
        .join(User, User.id == Question.setter_id)
        .where(Question.status == status)
        .order_by(Question.created_at.desc())
    )
    return [
        {
            "id": question.id,
            "setter_name": setter.full_name,
            "topic": question.topic,
            "difficulty": question.difficulty,
            "body": question.body,
            "status": question.status,
            "created_at": question.created_at,
        }
        for question, setter in rows
    ]


@router.post("/questions/{question_id}/decision")
def decide_question(
    question_id: UUID,
    approve: bool,
    admin: User = Depends(allow_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    question = db.get(Question, question_id)
    if question is None:
        raise HTTPException(404, "Question not found")
    if question.status != "submitted":
        raise HTTPException(409, "This question has already been reviewed")

    question.status = "approved" if approve else "rejected"
    record_audit(
        db,
        admin.id,
        "question_approved" if approve else "question_rejected",
        "question",
        str(question_id),
    )
    db.commit()
    return {"status": question.status}


@router.get("/papers", response_model=list[PaperOut])
def list_all_papers(
    _admin: User = Depends(allow_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> list[PaperOut]:
    papers = db.scalars(select(Paper).order_by(Paper.created_at.desc())).all()
    return paper_outputs(db, papers)


@router.delete("/papers/{paper_id}")
def delete_paper(
    paper_id: UUID,
    admin: User = Depends(allow_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    paper = db.get(Paper, paper_id)
    if paper is None:
        raise HTTPException(404, "Paper not found")

    if paper.status == PaperStatus.RELEASED:
        raise HTTPException(
            409,
            "Released papers cannot be deleted. Keep their release and access history intact.",
        )

    paper_id_text = str(paper.id)
    if paper.status == PaperStatus.APPROVED and paper.batch_id is not None:
        siblings = db.scalars(
            select(Paper).where(
                Paper.batch_id == paper.batch_id,
                Paper.id != paper.id,
                Paper.status == PaperStatus.REVOKED,
            )
        ).all()
        for sibling in siblings:
            peer_close_event = db.scalar(
                select(AuditEvent)
                .where(
                    AuditEvent.action == "paper_candidate_closed_after_peer_approval",
                    AuditEvent.object_type == "paper",
                    AuditEvent.object_id == str(sibling.id),
                )
                .order_by(AuditEvent.created_at.desc())
            )
            if (
                peer_close_event
                and peer_close_event.metadata_json.get("selected_paper_id")
                == paper_id_text
            ):
                sibling.status = PaperStatus.AWAITING_REVIEW
                record_audit(
                    db,
                    admin.id,
                    "paper_candidate_reopened_after_peer_deletion",
                    "paper",
                    str(sibling.id),
                    {"deleted_approved_paper_id": paper_id_text},
                )

    metadata = {
        "status_before_delete": paper.status.value,
        "batch_id": str(paper.batch_id) if paper.batch_id else None,
        "candidate_number": paper.candidate_number,
    }
    record_audit(
        db,
        admin.id,
        "paper_deleted",
        "paper",
        paper_id_text,
        metadata,
    )
    db.delete(paper)
    db.commit()

    return {"status": "deleted", "paper_id": paper_id_text}
