"""Serialization helpers to enrich ORM objects with human-readable labels."""
from app import config
from app.models import Alert, Batch, BatchDisposition, BatchRecheck
from app.schemas import (
    AlertOut,
    BatchOut,
    DispositionOut,
    ProblemOut,
    RecheckOut,
)


def serialize_disposition(d: BatchDisposition) -> DispositionOut:
    out = DispositionOut.model_validate(d)
    out.action_label = config.DISPOSITION_LABELS.get(d.action)
    return out


def serialize_recheck(r: BatchRecheck) -> RecheckOut:
    out = RecheckOut.model_validate(r)
    out.result_label = config.RECHECK_LABELS.get(r.result)
    return out


def serialize_alert(a: Alert) -> AlertOut:
    out = AlertOut.model_validate(a)
    out.problem_label = config.PROBLEM_LABELS.get(a.problem_type)
    out.status_label = config.ALERT_LABELS.get(a.status)
    return out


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
    out.dispositions = [serialize_disposition(d) for d in batch.dispositions]
    out.rechecks = [serialize_recheck(r) for r in batch.rechecks]
    return out
