from __future__ import annotations

from .models import Batch


def batch_to_dict(b: Batch) -> dict:
    ratio = None
    if b.quantity and b.broken_count is not None and b.quantity > 0:
        ratio = round(b.broken_count / b.quantity, 6)

    latest_re = None
    if b.reinspections:
        latest_re = b.reinspections[-1].result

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
        "disposals": [
            {
                "id": d.id,
                "batch_id": d.batch_id,
                "action": d.action,
                "team_confirmed": d.team_confirmed,
                "note": d.note,
                "handler_id": d.handler_id,
                "handler_name": d.handler.display_name if d.handler else None,
                "handled_at": d.handled_at,
                "created_at": d.created_at,
            }
            for d in b.disposals
        ],
        "alerts": [
            {
                "id": al.id,
                "batch_id": al.batch_id,
                "batch_no": b.batch_no,
                "anomaly_type": al.anomaly_type,
                "severity": al.severity,
                "status": al.status,
                "assigned_team_id": al.assigned_team_id,
                "team_name": al.team.name if al.team else None,
                "message": al.message,
                "created_at": al.created_at,
                "resolved_at": al.resolved_at,
                "resolved_by_id": al.resolved_by_id,
                "resolution_note": al.resolution_note,
            }
            for al in b.alerts
        ],
        "reinspections": [
            {
                "id": r.id,
                "batch_id": r.batch_id,
                "disposal_id": r.disposal_id,
                "inspector_id": r.inspector_id,
                "inspector_name": r.inspector.display_name if r.inspector else None,
                "result": r.result,
                "score": r.score,
                "note": r.note,
                "reinspected_at": r.reinspected_at,
                "created_at": r.created_at,
            }
            for r in b.reinspections
        ],
        "latest_reinspection_result": latest_re,
        "disposal_count": len(b.disposals),
    }
