
import json
import random
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from cryptography.exceptions import InvalidTag
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import allow_roles
from ..models import (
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
from ..schemas import PaperGenerate, PaperOut, VoteIn
from ..security import decrypt_paper, encrypt_paper
from ..services.pdf_service import render_question_paper_pdf
from .common import paper_outputs, record_audit


router = APIRouter(prefix="/papers", tags=["papers"])

_APPROVAL_THRESHOLD = 3
_TRUSTEE_COUNT = 5
_QUESTIONS_PER_TOPIC = 3
_TOPIC_COUNT = 10
_MAX_QUESTIONS_PER_SETTER = 6
_EXAM_DURATION_HOURS = 3


def _select_questions(db: Session) -> list[Question]:
    approved = db.scalars(
        select(Question).where(Question.status == "approved")
    ).all()

    by_topic_and_setter: dict[str, dict[UUID, list[Question]]] = defaultdict(
        lambda: defaultdict(list)
    )

    for question in approved:
        by_topic_and_setter[question.topic][question.setter_id].append(question)

    topics = sorted(
        (
            topic
            for topic, groups in by_topic_and_setter.items()
            if sum(len(questions) for questions in groups.values())
            >= _QUESTIONS_PER_TOPIC
        ),
        key=lambda topic: sum(
            len(items) for items in by_topic_and_setter[topic].values()
        ),
        reverse=True,
    )[:_TOPIC_COUNT]

    if len(topics) < _TOPIC_COUNT:
        raise HTTPException(
            409,
            "At least three approved questions in each of ten topics are required",
        )

    setters = sorted(
        {
            setter_id
            for topic in topics
            for setter_id in by_topic_and_setter[topic]
        },
        key=str,
    )

    source = 0
    topic_nodes = {topic: index + 1 for index, topic in enumerate(topics)}
    setter_offset = 1 + len(topics)

    setter_nodes = {
        setter_id: setter_offset + index
        for index, setter_id in enumerate(setters)
    }

    sink = setter_offset + len(setters)
    adjacency: dict[int, list[int]] = defaultdict(list)
    residual: dict[tuple[int, int], int] = {}
    group_capacities: dict[tuple[str, UUID], int] = {}

    def add_edge(start: int, end: int, capacity: int) -> None:
        adjacency[start].append(end)
        adjacency[end].append(start)
        residual[(start, end)] = capacity
        residual[(end, start)] = 0

    for topic in topics:
        add_edge(source, topic_nodes[topic], _QUESTIONS_PER_TOPIC)

        for setter_id, questions in by_topic_and_setter[topic].items():
            capacity = len(questions)
            group_capacities[(topic, setter_id)] = capacity
            add_edge(topic_nodes[topic], setter_nodes[setter_id], capacity)

    for setter_id in setters:
        add_edge(
            setter_nodes[setter_id],
            sink,
            _MAX_QUESTIONS_PER_SETTER,
        )

    flow = 0

    while True:
        parent: dict[int, int | None] = {source: None}
        pending = deque([source])

        while pending and sink not in parent:
            node = pending.popleft()

            for neighbor in adjacency[node]:
                if neighbor not in parent and residual[(node, neighbor)] > 0:
                    parent[neighbor] = node
                    pending.append(neighbor)

        if sink not in parent:
            break

        increment = _TOPIC_COUNT * _QUESTIONS_PER_TOPIC
        node = sink

        while parent[node] is not None:
            previous = parent[node]
            increment = min(increment, residual[(previous, node)])
            node = previous

        node = sink

        while parent[node] is not None:
            previous = parent[node]
            residual[(previous, node)] -= increment
            residual[(node, previous)] += increment
            node = previous

        flow += increment

    required = _TOPIC_COUNT * _QUESTIONS_PER_TOPIC

    if flow != required:
        raise HTTPException(
            409,
            "Approved questions cannot satisfy the three-per-topic and six-per-setter limits",
        )

    selected: list[Question] = []

    for (topic, setter_id), capacity in group_capacities.items():
        assigned = (
            capacity
            - residual[(topic_nodes[topic], setter_nodes[setter_id])]
        )

        candidates = list(by_topic_and_setter[topic][setter_id])
        random.shuffle(candidates)
        selected.extend(candidates[:assigned])

    return selected


def _vote_counts(db: Session, paper: Paper) -> tuple[int, int]:
    rows = db.execute(
        select(TrusteeApproval.vote, func.count())
        .where(
            TrusteeApproval.paper_id == paper.id,
            TrusteeApproval.paper_version == paper.version,
        )
        .group_by(TrusteeApproval.vote)
    )

    counts = {vote: count for vote, count in rows}

    return counts.get(Vote.APPROVE, 0), counts.get(Vote.REJECT, 0)


@router.post("/generate", response_model=PaperOut, status_code=201)
def generate_paper(
    payload: PaperGenerate,
    admin: User = Depends(allow_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> PaperOut:

    now = datetime.now(timezone.utc)

    # Validate release time.
    if payload.release_at.tzinfo is None or payload.release_at.utcoffset() is None:
        raise HTTPException(
            422,
            "Release time must include a timezone",
        )

    # Validate examination start time.
    if (
        payload.exam_start_at.tzinfo is None
        or payload.exam_start_at.utcoffset() is None
    ):
        raise HTTPException(
            422,
            "Exam start time must include a timezone",
        )

    if payload.release_at <= now:
        raise HTTPException(
            422,
            "Release time must be in the future",
        )

    if payload.exam_start_at <= now:
        raise HTTPException(
            422,
            "Exam start time must be in the future",
        )

    if payload.exam_start_at <= payload.release_at:
        raise HTTPException(
            422,
            "Exam start time must be after the scheduled release time",
        )

    # A missing centre_id means one shared paper for every approved centre.
    if payload.centre_id is None:
        centres = db.scalars(
            select(CentreProfile)
            .where(CentreProfile.status == CentreStatus.APPROVED)
            .order_by(CentreProfile.centre_name)
        ).all()
    else:
        centre = db.get(CentreProfile, payload.centre_id)
        centres = [centre] if centre and centre.status == CentreStatus.APPROVED else []

    if not centres:
        raise HTTPException(409, "At least one approved centre is required")

    # Validate trustees.
    trustees = db.scalars(
        select(User.id)
        .where(
            User.role == Role.TRUSTEE,
            User.is_active.is_(True),
            User.mfa_enabled.is_(True),
        )
        .order_by(User.id)
    ).all()

    if len(trustees) != _TRUSTEE_COUNT:
        raise HTTPException(
            409,
            "Exactly five active trustees with MFA enabled are required",
        )

    # Select questions.
    questions = _select_questions(db)

    content = json.dumps(
        {
            "title": "Ghost Paper",
            "topic_count": _TOPIC_COUNT,
            "questions": [
                {
                    "topic": question.topic,
                    "difficulty": question.difficulty,
                    "body": question.body,
                    "options": question.options,
                }
                for question in questions
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )

    # Encrypt paper.
    encrypted_content, wrapped_dek, fingerprint = encrypt_paper(content)

    # Create paper.
    paper = Paper(
        # Keep the existing primary-centre column populated for compatibility.
        # Centre access is determined by paper_access_grants below.
        centre_id=centres[0].user_id,
        created_by=admin.id,
        version=1,
        status=PaperStatus.AWAITING_REVIEW,
        release_at=payload.release_at,
        exam_start_at=payload.exam_start_at,
        encrypted_content=encrypted_content,
        wrapped_dek=wrapped_dek,
        content_sha256=fingerprint,
    )

    db.add(paper)
    db.flush()

    db.add_all(
        [
            PaperAccessGrant(
                paper_id=paper.id,
                centre_id=centre.user_id,
                access_expires_at=payload.exam_start_at
                + timedelta(hours=_EXAM_DURATION_HOURS),
                failed_attempts=0,
                max_attempts=3,
            )
            for centre in centres
        ]
    )

    # Audit paper generation.
    record_audit(
        db,
        admin.id,
        "paper_generated",
        "paper",
        str(paper.id),
        {
            "question_count": len(questions),
            "topics": sorted({question.topic for question in questions}),
            "recipient_count": len(centres),
        },
    )

    db.commit()
    db.refresh(paper)

    return PaperOut(
        id=paper.id,
        centre_id=paper.centre_id,
        version=paper.version,
        status=paper.status,
        release_at=paper.release_at,
        exam_start_at=paper.exam_start_at,
        approvals=0,
        rejections=0,
        recipient_count=len(centres),
    )


@router.get("/review", response_model=list[PaperOut])
def review_queue(
    _trustee: User = Depends(allow_roles(Role.TRUSTEE)),
    db: Session = Depends(get_db),
) -> list[PaperOut]:

    papers = db.scalars(
        select(Paper)
        .where(Paper.status == PaperStatus.AWAITING_REVIEW)
        .order_by(Paper.created_at)
    ).all()

    return paper_outputs(db, papers)


@router.get("/mine", response_model=list[PaperOut])
def my_released_papers(
    centre_user: User = Depends(allow_roles(Role.CENTRE)),
    db: Session = Depends(get_db),
) -> list[PaperOut]:

    now = datetime.now(timezone.utc)

    papers = db.scalars(
        select(Paper)
        .join(PaperAccessGrant, PaperAccessGrant.paper_id == Paper.id)
        .where(
            PaperAccessGrant.centre_id == centre_user.id,
            Paper.status == PaperStatus.RELEASED,
            Paper.release_at <= now,
        )
        .order_by(Paper.release_at.desc())
    ).all()

    return paper_outputs(db, papers)


@router.get("/{paper_id}/review-content")
def get_review_content(
    paper_id: UUID,
    _trustee: User = Depends(allow_roles(Role.TRUSTEE)),
    db: Session = Depends(get_db),
) -> dict[str, str]:

    paper = db.get(Paper, paper_id)

    if paper is None:
        raise HTTPException(404, "Paper not found")

    if paper.status != PaperStatus.AWAITING_REVIEW:
        raise HTTPException(
            409,
            "This paper is no longer open for review",
        )

    return {
        "content": decrypt_paper(
            paper.encrypted_content,
            paper.wrapped_dek,
        ),
    }


@router.post("/{paper_id}/vote")
def vote_on_paper(
    paper_id: UUID,
    payload: VoteIn,
    trustee: User = Depends(allow_roles(Role.TRUSTEE)),
    db: Session = Depends(get_db),
) -> dict[str, object]:

    paper = db.get(Paper, paper_id)

    if paper is None:
        raise HTTPException(404, "Paper not found")

    if paper.status != PaperStatus.AWAITING_REVIEW:
        raise HTTPException(
            409,
            "This paper is not open for voting",
        )

    existing_vote = db.scalar(
        select(TrusteeApproval.id).where(
            TrusteeApproval.paper_id == paper.id,
            TrusteeApproval.paper_version == paper.version,
            TrusteeApproval.trustee_id == trustee.id,
        )
    )

    if existing_vote:
        raise HTTPException(
            409,
            "You have already voted on this paper version",
        )

    approval = TrusteeApproval(
        paper_id=paper.id,
        paper_version=paper.version,
        trustee_id=trustee.id,
        vote=payload.vote,
        note=payload.note,
    )

    db.add(approval)
    db.flush()

    approvals, rejections = _vote_counts(db, paper)

    if approvals >= _APPROVAL_THRESHOLD:
        paper.status = PaperStatus.APPROVED

    elif rejections >= _APPROVAL_THRESHOLD:
        paper.status = PaperStatus.REVOKED

    record_audit(
        db,
        trustee.id,
        "paper_vote_recorded",
        "paper",
        str(paper.id),
        {
            "vote": payload.vote.value,
            "version": paper.version,
        },
    )

    try:
        db.commit()

    except IntegrityError as error:
        db.rollback()

        raise HTTPException(
            409,
            "You have already voted on this paper version",
        ) from error

    return {
        "status": paper.status.value,
        "approvals": approvals,
        "rejections": rejections,
    }


@router.post("/{paper_id}/release")
def release_paper(
    paper_id: UUID,
    admin: User = Depends(allow_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:

    paper = db.get(Paper, paper_id)

    if paper is None:
        raise HTTPException(404, "Paper not found")

    if paper.status != PaperStatus.APPROVED:
        raise HTTPException(
            409,
            "Paper must have three trustee approvals before release",
        )

    if paper.release_at > datetime.now(timezone.utc):
        raise HTTPException(
            409,
            "The scheduled release time has not arrived",
        )

    paper.status = PaperStatus.RELEASED

    record_audit(
        db,
        admin.id,
        "paper_released",
        "paper",
        str(paper.id),
    )

    db.commit()

    return {"status": paper.status.value}


def _get_authorized_centre_paper(
    paper_id: UUID,
    centre_user: User,
    db: Session,
) -> tuple[Paper, str]:

    now = datetime.now(timezone.utc)

    # A centre may access the shared paper only when it has an explicit grant.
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

    # Admin must have released the paper.
    if paper.status != PaperStatus.RELEASED:
        raise HTTPException(
            409,
            "This paper has not been released",
        )

    if paper.release_at > now:
        raise HTTPException(
            409,
            "The scheduled release time has not arrived",
        )

    # Retrieve this paper's authenticator access grant.
    access_grant = db.scalar(
        select(PaperAccessGrant).where(
            PaperAccessGrant.paper_id == paper.id,
            PaperAccessGrant.centre_id == centre_user.id,
        )
    )

    if access_grant is None:
        raise HTTPException(
            403,
            "Authenticator verification is required",
        )

    if access_grant.invalidated_at is not None:
        raise HTTPException(
            403,
            "Examination access has been locked",
        )

    if access_grant.verified_at is None:
        raise HTTPException(
            403,
            "Verify your authenticator code before opening this paper",
        )

    # Verified access must remain within the three-hour exam window.
    if now >= access_grant.access_expires_at:
        raise HTTPException(
            410,
            "Examination access has expired",
        )

    # Decrypt only after all access checks pass.
    try:
        content = decrypt_paper(paper.encrypted_content, paper.wrapped_dek)
    except InvalidTag as error:
        raise HTTPException(
            500,
            "This paper cannot be decrypted. APP_ENCRYPTION_KEY must match the key used when this paper was generated.",
        ) from error

    return paper, content


@router.get("/{paper_id}/content")
def get_paper_content(
    paper_id: UUID,
    centre_user: User = Depends(allow_roles(Role.CENTRE)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    paper, content = _get_authorized_centre_paper(paper_id, centre_user, db)

    record_audit(
        db,
        centre_user.id,
        "paper_viewed",
        "paper",
        str(paper.id),
    )

    db.commit()

    return {
        "content": content,
        "sha256": paper.content_sha256,
    }


@router.get("/{paper_id}/download")
def download_paper_pdf(
    paper_id: UUID,
    centre_user: User = Depends(allow_roles(Role.CENTRE)),
    db: Session = Depends(get_db),
) -> Response:
    paper, content = _get_authorized_centre_paper(paper_id, centre_user, db)
    try:
        pdf_content = render_question_paper_pdf(
            content,
            paper_id=paper.id,
            version=paper.version,
        )
    except ImportError as error:
        raise HTTPException(
            503,
            "PDF support is not installed. Run 'python -m pip install -r requirement.txt' in Backend and restart the API.",
        ) from error
    except (ValueError, TypeError) as error:
        raise HTTPException(
            500,
            "The stored paper could not be converted to PDF",
        ) from error

    record_audit(
        db,
        centre_user.id,
        "paper_pdf_downloaded",
        "paper",
        str(paper.id),
        {"version": paper.version, "sha256": paper.content_sha256},
    )
    db.commit()

    return Response(
        content=pdf_content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="question-paper-{paper.id}.pdf"',
            "Cache-Control": "no-store",
            "X-Paper-SHA256": paper.content_sha256,
        },
    )
