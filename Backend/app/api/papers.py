
import json
import random
import secrets
from collections import Counter, defaultdict, deque
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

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


def _select_questions(
    db: Session,
    excluded_ids: set[UUID] | None = None,
    approved_questions: list[Question] | None = None,
) -> list[Question]:
    if approved_questions is None:
        approved_questions = db.scalars(
            select(Question).where(Question.status == "approved")
        ).all()
    approved = [
        question
        for question in approved_questions
        if not excluded_ids or question.id not in excluded_ids
    ]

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


def _select_matching_candidate(
    approved_questions: list[Question],
    topics: list[str],
    target_difficulty: tuple[int, int, int, int, int],
    excluded_ids: set[UUID],
) -> list[Question] | None:
    """Allocate a valid paper by topic, difficulty and setter capacities."""
    topic_set = set(topics)
    by_topic_difficulty_setter: dict[
        tuple[str, int], dict[UUID, list[Question]]
    ] = defaultdict(lambda: defaultdict(list))

    for question in approved_questions:
        if (
            question.topic in topic_set
            and question.id not in excluded_ids
            and 1 <= question.difficulty <= 5
        ):
            by_topic_difficulty_setter[(question.topic, question.difficulty)][
                question.setter_id
            ].append(question)

    choices_by_topic: list[list[tuple[int, int, int, int, int]]] = []
    for topic in topics:
        available = [
            sum(
                len(by_topic_difficulty_setter[(topic, level)].get(setter_id, []))
                for setter_id in by_topic_difficulty_setter[(topic, level)]
            )
            for level in range(1, 6)
        ]
        choices: list[tuple[int, int, int, int, int]] = []

        def build_topic_choices(
            level: int,
            remaining: int,
            vector: list[int],
        ) -> None:
            if level == 6:
                if remaining == 0:
                    choices.append(tuple(vector))
                return

            for count in range(min(remaining, available[level - 1]) + 1):
                vector[level - 1] = count
                build_topic_choices(level + 1, remaining - count, vector)
            vector[level - 1] = 0

        build_topic_choices(1, _QUESTIONS_PER_TOPIC, [0, 0, 0, 0, 0])
        random.shuffle(choices)
        choices_by_topic.append(choices)

    @lru_cache(maxsize=None)
    def can_finish(
        topic_index: int,
        remaining: tuple[int, int, int, int, int],
    ) -> bool:
        if topic_index == len(topics):
            return remaining == (0, 0, 0, 0, 0)

        for choice in choices_by_topic[topic_index]:
            next_remaining = tuple(
                remaining[index] - choice[index] for index in range(5)
            )
            if min(next_remaining) >= 0 and can_finish(topic_index + 1, next_remaining):
                return True
        return False

    def quota_allocations(
        topic_index: int,
        remaining: tuple[int, int, int, int, int],
        selected: tuple[tuple[int, int, int, int, int], ...] = (),
    ):
        if topic_index == len(topics):
            if remaining == (0, 0, 0, 0, 0):
                yield selected
            return

        for choice in choices_by_topic[topic_index]:
            next_remaining = tuple(
                remaining[index] - choice[index] for index in range(5)
            )
            if min(next_remaining) < 0 or not can_finish(topic_index + 1, next_remaining):
                continue
            yield from quota_allocations(
                topic_index + 1,
                next_remaining,
                (*selected, choice),
            )

    if not can_finish(0, target_difficulty):
        return None

    setters = sorted(
        {
            setter_id
            for groups in by_topic_difficulty_setter.values()
            for setter_id in groups
        },
        key=str,
    )

    for allocation in quota_allocations(0, target_difficulty):
        source = 0
        topic_difficulty_nodes: dict[tuple[str, int], int] = {}
        next_node = 1
        for topic_index, topic in enumerate(topics):
            for level, quota in enumerate(allocation[topic_index], start=1):
                if quota:
                    topic_difficulty_nodes[(topic, level)] = next_node
                    next_node += 1

        setter_nodes = {setter_id: next_node + index for index, setter_id in enumerate(setters)}
        sink = next_node + len(setters)
        adjacency: dict[int, list[int]] = defaultdict(list)
        residual: dict[tuple[int, int], int] = {}
        edge_capacity: dict[tuple[int, int], int] = {}

        def add_edge(start: int, end: int, capacity: int) -> None:
            adjacency[start].append(end)
            adjacency[end].append(start)
            residual[(start, end)] = capacity
            residual[(end, start)] = 0
            edge_capacity[(start, end)] = capacity

        for topic_index, topic in enumerate(topics):
            for level, quota in enumerate(allocation[topic_index], start=1):
                if not quota:
                    continue
                node = topic_difficulty_nodes[(topic, level)]
                add_edge(source, node, quota)
                for setter_id, questions in by_topic_difficulty_setter[
                    (topic, level)
                ].items():
                    add_edge(node, setter_nodes[setter_id], len(questions))

        for setter_id in setters:
            add_edge(setter_nodes[setter_id], sink, _MAX_QUESTIONS_PER_SETTER)

        flow = 0
        required = _TOPIC_COUNT * _QUESTIONS_PER_TOPIC
        while True:
            parent: dict[int, int | None] = {source: None}
            pending = deque([source])
            while pending and sink not in parent:
                node = pending.popleft()
                neighbors = adjacency[node][:]
                random.shuffle(neighbors)
                for neighbor in neighbors:
                    if neighbor not in parent and residual[(node, neighbor)] > 0:
                        parent[neighbor] = node
                        pending.append(neighbor)
            if sink not in parent:
                break

            increment = required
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

        if flow != required:
            continue

        selected_questions: list[Question] = []
        for (topic, level), node in topic_difficulty_nodes.items():
            for setter_id, setter_node in setter_nodes.items():
                capacity = edge_capacity.get((node, setter_node), 0)
                assigned = capacity - residual.get((node, setter_node), 0)
                if assigned:
                    selected_questions.extend(
                        random.sample(
                            by_topic_difficulty_setter[(topic, level)][setter_id],
                            assigned,
                        )
                    )
        return selected_questions

    return None


def _select_question_pair(db: Session) -> tuple[list[Question], list[Question]]:
    approved_questions = db.scalars(
        select(Question).where(Question.status == "approved")
    ).all()

    topic_counts = Counter(question.topic for question in approved_questions)
    topics = sorted(
        (topic for topic, count in topic_counts.items() if count >= _QUESTIONS_PER_TOPIC),
        key=lambda topic: topic_counts[topic],
        reverse=True,
    )[:_TOPIC_COUNT]

    if len(topics) < _TOPIC_COUNT:
        raise HTTPException(
            409,
            "At least three approved questions in each of ten topics are required",
        )

    for _ in range(30):
        first = _select_questions(db, approved_questions=approved_questions)
        target = tuple(
            Counter(question.difficulty for question in first).get(level, 0)
            for level in range(1, 6)
        )
        first_ids = {question.id for question in first}

        second = _select_matching_candidate(
            approved_questions, topics, target, excluded_ids=first_ids
        )
        if second is not None:
            return first, second

        # If a fully disjoint pair is impossible, retain at least 15 different
        # questions in each candidate while keeping all topic, difficulty and
        # setter limits intact.
        second = _select_matching_candidate(
            approved_questions, topics, target, excluded_ids=set()
        )
        if second is not None and len(first_ids - {q.id for q in second}) >= 15:
            return first, second

    topic_counts = Counter(question.topic for question in approved_questions)
    difficulty_counts = Counter(
        question.difficulty
        for question in approved_questions
        if 1 <= question.difficulty <= 5
    )
    topic_summary = ", ".join(
        f"{topic}={topic_counts.get(topic, 0)}"
        for topic in sorted(topic_counts)
    ) or "none"
    difficulty_summary = ", ".join(
        f"L{level}={difficulty_counts.get(level, 0)}"
        for level in range(1, 6)
    )

    raise HTTPException(
        409,
        "Could not form two 30-question papers with matching difficulty counts "
        "and at least 15 different questions in each candidate. The pool needs "
        "approved questions, at least 6 per selected topic, and enough alternatives "
        "to respect the 6-per-setter limit. "
        f"Found {len(approved_questions)} approved questions. "
        f"By topic: {topic_summary}. By difficulty: {difficulty_summary}.",
    )


def _new_watermark_code() -> str:
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    return "".join(secrets.choice(alphabet) for _ in range(10))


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


@router.post("/generate", response_model=list[PaperOut], status_code=201)
def generate_paper(
    payload: PaperGenerate,
    admin: User = Depends(allow_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> list[PaperOut]:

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

    questions_by_candidate = _select_question_pair(db)
    difficulty_profile = dict(Counter(q.difficulty for q in questions_by_candidate[0]))
    batch_id = uuid4()
    papers: list[Paper] = []

    for candidate_number, questions in enumerate(questions_by_candidate, start=1):
        content = json.dumps(
            {
                "title": "Ghost Paper",
                "candidate": candidate_number,
                "topic_count": _TOPIC_COUNT,
                "difficulty_profile": difficulty_profile,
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
        encrypted_content, wrapped_dek, fingerprint = encrypt_paper(content)
        papers.append(
            Paper(
                batch_id=batch_id,
                candidate_number=candidate_number,
                # Keep the legacy primary-centre field populated. Actual access is
                # determined by each centre's explicit access grant.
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
        )

    db.add_all(papers)
    db.flush()

    used_codes: set[str] = set()
    grants: list[PaperAccessGrant] = []
    for paper in papers:
        for centre in centres:
            code = _new_watermark_code()
            while code in used_codes:
                code = _new_watermark_code()
            used_codes.add(code)
            grants.append(
                PaperAccessGrant(
                    paper_id=paper.id,
                    centre_id=centre.user_id,
                    access_expires_at=payload.exam_start_at
                    + timedelta(hours=_EXAM_DURATION_HOURS),
                    watermark_code=code,
                    failed_attempts=0,
                    max_attempts=3,
                )
            )
    db.add_all(grants)

    record_audit(
        db,
        admin.id,
        "paper_batch_generated",
        "paper_batch",
        str(batch_id),
        {
            "candidate_ids": [str(paper.id) for paper in papers],
            "question_count_per_candidate": len(questions_by_candidate[0]),
            "difficulty_profile": difficulty_profile,
            "recipient_count": len(centres),
        },
    )
    for paper in papers:
        record_audit(
            db,
            admin.id,
            "paper_generated",
            "paper",
            str(paper.id),
            {
                "candidate_number": paper.candidate_number,
                "batch_id": str(batch_id),
            },
        )

    db.commit()
    for paper in papers:
        db.refresh(paper)

    return paper_outputs(db, papers)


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

    candidate = db.get(Paper, paper_id)
    if candidate is None:
        raise HTTPException(404, "Paper not found")

    if candidate.batch_id is not None:
        # Lock the same first candidate row for every vote in this batch. This
        # serializes threshold decisions across both candidates.
        db.scalar(
            select(Paper.id)
            .where(Paper.batch_id == candidate.batch_id)
            .order_by(Paper.candidate_number)
            .limit(1)
            .with_for_update()
        )
    paper = db.scalar(
        select(Paper)
        .where(Paper.id == paper_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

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
        if paper.batch_id is not None:
            siblings = db.scalars(
                select(Paper).where(
                    Paper.batch_id == paper.batch_id,
                    Paper.id != paper.id,
                    Paper.status == PaperStatus.AWAITING_REVIEW,
                )
            ).all()
            for sibling in siblings:
                sibling.status = PaperStatus.REVOKED
                record_audit(
                    db,
                    trustee.id,
                    "paper_candidate_closed_after_peer_approval",
                    "paper",
                    str(sibling.id),
                    {
                        "batch_id": str(paper.batch_id),
                        "selected_paper_id": str(paper.id),
                    },
                )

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
            "approvals": approvals,
            "rejections": rejections,
            "batch_id": str(paper.batch_id) if paper.batch_id else None,
            "candidate_number": paper.candidate_number,
        },
    )

    try:
        db.commit()

    except IntegrityError as error:
        db.rollback()

        raise HTTPException(
            409,
            "This vote conflicts with a vote already recorded. Refresh the review queue and try again.",
        ) from error

    return {
        "status": paper.status.value,
        "batch_id": str(paper.batch_id) if paper.batch_id else None,
        "candidate_number": paper.candidate_number,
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
) -> tuple[Paper, str, PaperAccessGrant]:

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

    return paper, content, access_grant


@router.get("/{paper_id}/content")
def get_paper_content(
    paper_id: UUID,
    centre_user: User = Depends(allow_roles(Role.CENTRE)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    paper, content, access_grant = _get_authorized_centre_paper(
        paper_id, centre_user, db
    )

    record_audit(
        db,
        centre_user.id,
        "paper_viewed",
        "paper",
        str(paper.id),
    )

    db.commit()

    centre_profile = db.get(CentreProfile, centre_user.id)
    return {
        "content": content,
        "sha256": paper.content_sha256,
        "centre_name": centre_profile.centre_name if centre_profile else "Examination centre",
        "watermark_code": access_grant.watermark_code,
    }


@router.get("/{paper_id}/download")
def download_paper_pdf(
    paper_id: UUID,
    centre_user: User = Depends(allow_roles(Role.CENTRE)),
    db: Session = Depends(get_db),
) -> Response:
    paper, content, access_grant = _get_authorized_centre_paper(
        paper_id, centre_user, db
    )
    centre_profile = db.get(CentreProfile, centre_user.id)
    try:
        pdf_content = render_question_paper_pdf(
            content,
            paper_id=paper.id,
            version=paper.version,
            centre_name=centre_profile.centre_name if centre_profile else "Examination centre",
            watermark_code=access_grant.watermark_code,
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
