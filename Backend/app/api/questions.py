from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import allow_roles
from ..models import AuditEvent, Question, Role, User
from ..schemas import QuestionIn

router = APIRouter(prefix="/questions", tags=["question bank"])


@router.post("", status_code=201)
def submit_question(payload: QuestionIn, setter: User = Depends(allow_roles(Role.SETTER)), db: Session = Depends(get_db)):
    question = Question(
        setter_id=setter.id,
        topic=payload.topic,
        difficulty=payload.difficulty,
        body=payload.body,
        options=payload.options,
    )
    db.add(question); db.flush()
    db.add(AuditEvent(actor_id=setter.id, action="question.submitted", object_type="question", object_id=str(question.id)))
    db.commit()
    return {
        "id": str(question.id),
        "status": question.status,
        "options": question.options,
    }


@router.get("/mine")
def my_questions(setter: User = Depends(allow_roles(Role.SETTER)), db: Session = Depends(get_db)):
    rows = db.scalars(select(Question).where(Question.setter_id == setter.id).order_by(Question.created_at.desc())).all()
    return [{"id": str(q.id), "topic": q.topic, "difficulty": q.difficulty, "body": q.body,
             "options": q.options,
             "status": q.status, "created_at": q.created_at.isoformat()} for q in rows]
