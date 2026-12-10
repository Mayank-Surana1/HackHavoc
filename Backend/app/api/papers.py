
import json
import secrets
import random
from collections import defaultdict, deque
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import allow_roles
from ..models import (
    CentreProfile,
    CentreStatus,
    Paper,
    PaperDistribution,
    PaperStatus,
    Question,
    Role,
    TrusteeApproval,
    User,
    Vote,
)
from ..schemas import (
    PaperGenerate,
    PaperOut,
    PaperDistribute,
    PaperAccessIn,
    VoteIn,
)
from ..security import (
    decrypt_paper,
    encrypt_paper,
    password_hasher,
    verify_password,
    encrypt_distribution_payload,
    decrypt_distribution_payload,
)
from .common import paper_outputs, record_audit

router = APIRouter(prefix="/papers", tags=["papers"])

_APPROVAL_THRESHOLD = 3
_TRUSTEE_COUNT = 5
_QUESTIONS_PER_TOPIC = 9
_TOPIC_COUNT = 10
_MAX_QUESTIONS_PER_SETTER = 6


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
            "At least nine approved questions in each of ten topics are required",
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
    topic_nodes = {
        topic: index + 1 for index, topic in enumerate(topics)
    }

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

            add_edge(
                topic_nodes[topic],
                setter_nodes[setter_id],
                capacity,
            )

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
                if (
                    neighbor not in parent
                    and residual[(node, neighbor)] > 0
                ):
                    parent[neighbor] = node
                    pending.append(neighbor)

        if sink not in parent:
            break

        increment = 90
        node = sink

        while parent[node] is not None:
            previous = parent[node]
            increment = min(
                increment,
                residual[(previous, node)],
            )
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
            "Approved questions cannot satisfy the ten-topic and six-per-setter limits",
        )

    selected: list[Question] = []

    for (topic, setter_id), capacity in group_capacities.items():
        assigned = capacity - residual[
            (topic_nodes[topic], setter_nodes[setter_id])
        ]

        candidates = list(
            by_topic_and_setter[topic][setter_id]
        )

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

    return (
        counts.get(Vote.APPROVE, 0),
        counts.get(Vote.REJECT, 0),
    )


# --------------------------------------------------
# GENERATE MASTER PAPER
# --------------------------------------------------

@router.post("/generate", status_code=201)
def generate_paper(
    payload: PaperGenerate,
    admin: User = Depends(allow_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, object]:

    now = datetime.now(timezone.utc)

    if (
        payload.release_at.tzinfo is None
        or payload.release_at.utcoffset() is None
    ):
        raise HTTPException(
            422,
            "Release time must include a timezone",
        )

    if payload.release_at <= now:
        raise HTTPException(
            422,
            "Release time must be in the future",
        )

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
                }
                for question in questions
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )

    encrypted_content, wrapped_dek, fingerprint = encrypt_paper(content)

    paper = Paper(
        centre_id=None,
        created_by=admin.id,
        version=1,
        status=PaperStatus.AWAITING_REVIEW,
        release_at=payload.release_at,
        encrypted_content=encrypted_content,
        wrapped_dek=wrapped_dek,
        content_sha256=fingerprint,
        lock_key_hash=None,
    )

    db.add(paper)
    db.flush()

    record_audit(
        db,
        admin.id,
        "master_paper_generated",
        "paper",
        str(paper.id),
        {
            "question_count": len(questions),
            "topics": sorted(
                {question.topic for question in questions}
            ),
        },
    )

    db.commit()
    db.refresh(paper)

    return {
        "id": str(paper.id),
        "version": paper.version,
        "status": paper.status.value,
        "release_at": paper.release_at.isoformat(),
        "approvals": 0,
        "rejections": 0,
        "message": "Master paper generated successfully",
    }


# --------------------------------------------------
# TRUSTEE REVIEW QUEUE
# --------------------------------------------------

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


# --------------------------------------------------
# CENTRE'S RELEASED PAPERS
# --------------------------------------------------

@router.get("/mine", response_model=list[PaperOut])
def my_released_papers(
    centre_user: User = Depends(allow_roles(Role.CENTRE)),
    db: Session = Depends(get_db),
) -> list[PaperOut]:

    now = datetime.now(timezone.utc)

    papers = db.scalars(
        select(Paper)
        .join(
            PaperDistribution,
            PaperDistribution.paper_id == Paper.id,
        )
        .where(
            PaperDistribution.centre_id == centre_user.id,
            Paper.status == PaperStatus.RELEASED,
            Paper.release_at <= now,
        )
        .order_by(Paper.release_at.desc())
    ).all()

    return paper_outputs(db, papers)


# --------------------------------------------------
# TRUSTEE REVIEW CONTENT
# --------------------------------------------------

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


# --------------------------------------------------
# TRUSTEE VOTING
# --------------------------------------------------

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


# --------------------------------------------------
# ADMIN RELEASE
# --------------------------------------------------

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


# --------------------------------------------------
# ADMIN DISTRIBUTE MASTER PAPER TO CENTRES
# --------------------------------------------------

@router.post("/{paper_id}/distribute", status_code=201)
def distribute_paper(
    paper_id: UUID,
    payload: PaperDistribute,
    admin: User = Depends(allow_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, object]:

    if len(payload.centre_ids) != len(set(payload.centre_ids)):
        raise HTTPException(
            422,
            "Duplicate centre IDs are not allowed",
        )

    paper = db.execute(
        select(Paper)
        .where(Paper.id == paper_id)
        .with_for_update()
    ).scalar_one_or_none()

    if paper is None:
        raise HTTPException(404, "Paper not found")

    if paper.status != PaperStatus.APPROVED:
        raise HTTPException(
            409,
            "Only an approved master paper can be distributed",
        )

    existing = db.scalar(
        select(func.count())
        .select_from(PaperDistribution)
        .where(PaperDistribution.paper_id == paper.id)
    )

    if existing:
        raise HTTPException(
            409,
            "This paper has already been distributed. Duplicate distribution is not allowed",
        )

    rows = db.execute(
        select(CentreProfile, User)
        .join(User, User.id == CentreProfile.user_id)
        .where(CentreProfile.user_id.in_(payload.centre_ids))
    ).all()

    centres = {
        profile.user_id: (profile, user)
        for profile, user in rows
    }

    if len(centres) != len(payload.centre_ids):
        raise HTTPException(
            404,
            "One or more selected centres were not found",
        )

    for centre_id in payload.centre_ids:
        profile, user = centres[centre_id]

        if (
            profile.status != CentreStatus.APPROVED
            or user.role != Role.CENTRE
            or not user.is_active
        ):
            raise HTTPException(
                409,
                f"Centre {profile.centre_name} is not approved and active",
            )

    distributions = []

    try:
        for centre_id in payload.centre_ids:
            profile, user = centres[centre_id]

            tracking_code = "GP-" + secrets.token_hex(8).upper()
            lock_key = secrets.token_urlsafe(32)

            encrypted_payload = encrypt_distribution_payload({
                "paper_id": str(paper.id),
                "centre_id": str(centre_id),
                "tracking_code": tracking_code,
                "issued_at": datetime.now(timezone.utc).isoformat(),
            })

            distribution = PaperDistribution(
                paper_id=paper.id,
                centre_id=centre_id,
                tracking_code=tracking_code,
                encrypted_payload=encrypted_payload,
                lock_key_hash=password_hasher.hash(lock_key),
            )

            db.add(distribution)

            distributions.append({
                "centre_id": str(centre_id),
                "centre_name": profile.centre_name,
                "email": user.email,
                "tracking_code": tracking_code,
                "lock_key": lock_key,
            })

        db.flush()

        record_audit(
            db,
            admin.id,
            "paper_distributed",
            "paper",
            str(paper.id),
            {
                "distribution_count": len(distributions),
                "centre_ids": [
                    str(centre_id)
                    for centre_id in payload.centre_ids
                ],
            },
        )

        db.commit()

    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            409,
            "Distribution conflict. No distributions were saved.",
        ) from error

    except Exception:
        db.rollback()
        raise

    return {
        "paper_id": str(paper.id),
        "distribution_count": len(distributions),
        "message": "Paper distributed successfully",
        "distributions": distributions,
    }


# --------------------------------------------------
# CENTRE DOWNLOAD WITH DISTRIBUTION LOCK KEY
# --------------------------------------------------

@router.post("/{paper_id}/download")
def download_paper(
    paper_id: UUID,
    payload: PaperAccessIn,
    centre_user: User = Depends(allow_roles(Role.CENTRE)),
    db: Session = Depends(get_db),
) -> dict[str, str]:

    distribution = db.execute(
        select(PaperDistribution)
        .where(
            PaperDistribution.paper_id == paper_id,
            PaperDistribution.centre_id == centre_user.id,
        )
    ).scalar_one_or_none()

    if distribution is None:
        raise HTTPException(404, "Paper not found")

    try:
        valid_key = verify_password(
            payload.lock_key,
            distribution.lock_key_hash,
        )
    except Exception:
        valid_key = False

    if not valid_key:
        raise HTTPException(403, "Invalid Lock Key")

    try:
        metadata = decrypt_distribution_payload(
            distribution.encrypted_payload
        )
    except Exception:
        raise HTTPException(
            500,
            "Distribution metadata verification failed",
        )

    if (
        metadata.get("paper_id") != str(paper_id)
        or metadata.get("centre_id") != str(centre_user.id)
        or metadata.get("tracking_code") != distribution.tracking_code
    ):
        raise HTTPException(
            500,
            "Distribution metadata does not match",
        )

    paper = db.get(Paper, paper_id)

    if paper is None:
        raise HTTPException(404, "Paper not found")

    if paper.status != PaperStatus.RELEASED:
        raise HTTPException(
            409,
            "This paper has not been released",
        )

    if paper.release_at > datetime.now(timezone.utc):
        raise HTTPException(
            409,
            "The scheduled release time has not arrived",
        )

    content = decrypt_paper(
        paper.encrypted_content,
        paper.wrapped_dek,
    )

    record_audit(
        db,
        centre_user.id,
        "paper_downloaded",
        "paper",
        str(paper.id),
        {
            "tracking_code": distribution.tracking_code,
        },
    )

    db.commit()

    return {
        "content": content,
        "sha256": paper.content_sha256,
        "tracking_code": distribution.tracking_code,
    }
