from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import allow_roles
from ..models import Question, Role, User
from ..schemas import QuestionIn
from .common import record_audit

router = APIRouter(prefix="/questions", tags=["questions"])


def _question_output(question: Question) -> dict[str, object]:
    return {
        "id": question.id,
        "topic": question.topic,
        "difficulty": question.difficulty,
        "body": question.body,
        "status": question.status,
        "created_at": question.created_at,
    }


@router.get("/mine")
def list_my_questions(
    user: User = Depends(allow_roles(Role.SETTER)),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    questions = db.scalars(
        select(Question)
        .where(Question.setter_id == user.id)
        .order_by(Question.created_at.desc())
    ).all()
    return [_question_output(question) for question in questions]


@router.post("", status_code=201)
def submit_question(
    payload: QuestionIn,
    user: User = Depends(allow_roles(Role.SETTER)),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    question = Question(
        setter_id=user.id,
        topic=payload.topic.strip(),
        difficulty=payload.difficulty,
        body=payload.body.strip(),
        status="submitted",
    )
    db.add(question)
    db.flush()
    record_audit(
        db,
        user.id,
        "question_submitted",
        "question",
        str(question.id),
    )
    db.commit()
    db.refresh(question)
    return _question_output(question)
