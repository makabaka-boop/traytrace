from __future__ import annotations

from .models import Batch


def batch_to_dict(b: Batch) -> dict:
    ratio = None
    if b.quantity and b.broken_count is not None and b.quantity > 0:
        ratio = round(b.broken_count / b.quantity, 6)
    return {
        "id": b.id,
        "batch_no": b.batch_no,
        "cleaning_line_id": b.cleaning_line_id,
        "dish_type_id": b.dish_type_id,
        "team_id": b.team_id,
        "status": b.status,
        "previous_status": b.previous_status,
        "cleaning_start_time": b.cleaning_start_time,
        "disinfection_finish_time": b.disinfection_finish_time,
        "quantity": b.quantity,
        "broken_count": b.broken_count,
        "breakage_ratio": ratio,
        "exception_note": b.exception_note,
        "kitchen_submit_time": b.kitchen_submit_time,
        "kitchen_user_id": b.kitchen_user_id,
        "inspector_user_id": b.inspector_user_id,
        "inspect_quantity": b.inspect_quantity,
        "cleanliness_score": b.cleanliness_score,
        "breakage_recheck": b.breakage_recheck,
        "release_decision": b.release_decision,
        "handling_opinion": b.handling_opinion,
        "inspect_time": b.inspect_time,
        "created_at": b.created_at,
        "updated_at": b.updated_at,
        "anomalies": [
            {
                "id": a.id,
                "anomaly_type": a.anomaly_type,
                "severity": a.severity,
                "description": a.description,
                "detected_at": a.detected_at,
                "resolved": a.resolved,
                "resolved_at": a.resolved_at,
            }
            for a in b.anomalies
        ],
    }
