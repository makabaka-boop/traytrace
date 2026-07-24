"""Serialization helpers to enrich ORM objects with human-readable labels."""
from app import config
from app.models import Batch
from app.schemas import BatchOut, ProblemOut


def serialize_batch(batch: Batch) -> BatchOut:
    problems = [
        ProblemOut(
            problem_type=p.problem_type,
            problem_label=config.PROBLEM_LABELS.get(p.problem_type),
            detail=p.detail,
            is_severe=p.is_severe,
            detected_at=p.detected_at,
        )
        for p in batch.problems
    ]
    out = BatchOut.model_validate(batch)
    out.status_label = config.STATUS_LABELS.get(batch.status)
    out.problems = problems
    return out
