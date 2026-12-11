
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import AuditEvent, Paper, PaperAccessGrant, TrusteeApproval, Vote
from ..schemas import PaperOut


def record_audit(
    db: Session,
    actor_id: UUID | None,
    action: str,
    object_type: str,
    object_id: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEvent(
            actor_id=actor_id,
            action=action,
            object_type=object_type,
            object_id=object_id,
            metadata_json=metadata or {},
        )
    )


def paper_outputs(db: Session, papers: list[Paper]) -> list[PaperOut]:
    if not papers:
        return []

    paper_ids = [paper.id for paper in papers]
    counts: dict[tuple[UUID, int], dict[Vote, int]] = {}

    rows = db.execute(
        select(
            TrusteeApproval.paper_id,
            TrusteeApproval.paper_version,
            TrusteeApproval.vote,
            func.count(),
        )
        .join(Paper, Paper.id == TrusteeApproval.paper_id)
        .where(
            Paper.id.in_(paper_ids),
            TrusteeApproval.paper_version == Paper.version,
        )
        .group_by(
            TrusteeApproval.paper_id,
            TrusteeApproval.paper_version,
            TrusteeApproval.vote,
        )
    )

    for paper_id, version, vote, count in rows:
        counts.setdefault((paper_id, version), {})[vote] = count

    recipient_counts = dict(
        db.execute(
            select(PaperAccessGrant.paper_id, func.count())
            .where(PaperAccessGrant.paper_id.in_(paper_ids))
            .group_by(PaperAccessGrant.paper_id)
        ).all()
    )

    output = []

    for paper in papers:
        votes = counts.get((paper.id, paper.version), {})

        output.append(
            PaperOut(
                id=paper.id,
                batch_id=paper.batch_id,
                candidate_number=paper.candidate_number,
                centre_id=paper.centre_id,
                version=paper.version,
                status=paper.status,
                release_at=paper.release_at,
                exam_start_at=paper.exam_start_at,
                approvals=votes.get(Vote.APPROVE, 0),
                rejections=votes.get(Vote.REJECT, 0),
                recipient_count=recipient_counts.get(paper.id, 0),
            )
        )

    return output
