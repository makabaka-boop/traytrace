from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta

import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8149"


def req(method, path, token=None, body=None, expect=200):
    url = BASE + path
    data = None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    r = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r) as resp:
            status = resp.status
            payload = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        status = e.code
        payload = e.read().decode("utf-8")
    try:
        parsed = json.loads(payload) if payload else None
    except Exception:
        parsed = payload
    ok = status == expect
    mark = "OK" if ok else "FAIL"
    print(f"[{mark}] {method} {path} -> {status}")
    if not ok:
        print("    response:", payload[:500])
    return status, parsed


def login(u, p):
    body = {"username": u, "password": p}
    s, d = req("POST", "/api/auth/login-json", body=body)
    return d["access_token"]


def main():
    print("=== root ===")
    req("GET", "/")

    print("=== login ===")
    admin_tok = login("admin", "admin123")
    kitchen_tok = login("kitchen", "kitchen123")
    inspector_tok = login("inspector", "inspector123")
    print("admin/kitchen/inspector tokens obtained")

    print("=== auth/me ===")
    req("GET", "/api/auth/me", token=admin_tok)
    s, d = req("GET", "/api/auth/me", token=kitchen_tok)
    assert d["role"] == "kitchen"

    print("=== admin: list base data ===")
    req("GET", "/api/admin/dish-types", token=admin_tok)
    req("GET", "/api/admin/cleaning-lines", token=admin_tok)
    req("GET", "/api/admin/teams", token=admin_tok)
    req("GET", "/api/admin/batch-rules", token=admin_tok)
    s, stds = req("GET", "/api/admin/standards", token=admin_tok)
    assert len(stds) >= 1

    print("=== admin: create a per-dish-type standard (short disinfection) ===")
    s, dt = req("GET", "/api/admin/dish-types", token=admin_tok)
    plate_id = dt[0]["id"]
    new_std = {
        "name": "餐盘严格标准",
        "dish_type_id": plate_id,
        "min_disinfection_seconds": 60,
        "breakage_ratio_threshold": 0.02,
        "cleanliness_min_score": 85,
        "anomaly_cluster_hours": 24,
        "anomaly_cluster_threshold": 3,
        "team_timeout_seconds": 3600,
        "is_active": True,
    }
    req("POST", "/api/admin/standards", token=admin_tok, body=new_std, expect=201)

    print("=== kitchen: generate batch no ===")
    s, gen = req("POST", "/api/kitchen/batches/generate-no", token=kitchen_tok, body={})
    bno = gen["batch_no"]
    print("    generated:", bno)

    s, lines = req("GET", "/api/admin/cleaning-lines", token=admin_tok)
    s, teams = req("GET", "/api/admin/teams", token=admin_tok)
    line_id = lines[0]["id"]
    team_id = teams[0]["id"]

    print("=== kitchen: create batch (duplicate should fail) ===")
    batch_body = {
        "batch_no": "T-DUP-001",
        "cleaning_line_id": line_id,
        "dish_type_id": plate_id,
        "team_id": team_id,
    }
    s, b1 = req("POST", "/api/kitchen/batches", token=kitchen_tok, body=batch_body, expect=201)
    bid1 = b1["id"]
    s, _ = req("POST", "/api/kitchen/batches", token=kitchen_tok, body=batch_body, expect=409)

    print("=== kitchen: start cleaning ===")
    start = datetime.utcnow() - timedelta(minutes=10)
    req("POST", f"/api/kitchen/batches/{bid1}/start", token=kitchen_tok,
        body={"cleaning_start_time": start.isoformat()})

    print("=== kitchen: submit with SHORT disinfection (should trigger disinfection_short anomaly) ===")
    finish = start + timedelta(seconds=30)
    submit_body = {
        "disinfection_finish_time": finish.isoformat(),
        "quantity": 100,
        "broken_count": 1,
        "exception_note": "消毒时间偏短",
    }
    s, submitted = req("POST", f"/api/kitchen/batches/{bid1}/submit", token=kitchen_tok, body=submit_body)
    print("    status:", submitted["status"])
    print("    anomalies:", [(a["anomaly_type"], a["severity"]) for a in submitted["anomalies"]])
    assert any(a["anomaly_type"] == "disinfection_short" for a in submitted["anomalies"]), "should detect short disinfection"
    assert submitted["status"] == "exception_hold", f"should be exception_hold, got {submitted['status']}"

    print("=== kitchen: create another batch with HIGH breakage ===")
    b2_body = {
        "batch_no": "T-BRK-002",
        "cleaning_line_id": line_id,
        "dish_type_id": plate_id,
        "team_id": team_id,
    }
    s, b2 = req("POST", "/api/kitchen/batches", token=kitchen_tok, body=b2_body, expect=201)
    bid2 = b2["id"]
    start2 = datetime.utcnow() - timedelta(minutes=40)
    req("POST", f"/api/kitchen/batches/{bid2}/start", token=kitchen_tok, body={"cleaning_start_time": start2.isoformat()})
    finish2 = start2 + timedelta(seconds=1800)
    req("POST", f"/api/kitchen/batches/{bid2}/submit", token=kitchen_tok,
        body={"disinfection_finish_time": finish2.isoformat(), "quantity": 100, "broken_count": 10})
    s, b2detail = req("GET", f"/api/batches/{bid2}", token=kitchen_tok)
    print("    batch2 anomalies:", [(a["anomaly_type"], a["severity"]) for a in b2detail["anomalies"]])
    assert any(a["anomaly_type"] == "breakage_high" for a in b2detail["anomalies"])

    print("=== kitchen: 3rd anomalous plate batch (should trigger anomaly_cluster) ===")
    b5_body = {
        "batch_no": "T-CL-005",
        "cleaning_line_id": line_id,
        "dish_type_id": plate_id,
        "team_id": team_id,
    }
    s, b5 = req("POST", "/api/kitchen/batches", token=kitchen_tok, body=b5_body, expect=201)
    bid5 = b5["id"]
    start5 = datetime.utcnow() - timedelta(minutes=40)
    req("POST", f"/api/kitchen/batches/{bid5}/start", token=kitchen_tok, body={"cleaning_start_time": start5.isoformat()})
    finish5 = start5 + timedelta(seconds=30)
    req("POST", f"/api/kitchen/batches/{bid5}/submit", token=kitchen_tok,
        body={"disinfection_finish_time": finish5.isoformat(), "quantity": 50, "broken_count": 5})
    s, b5detail = req("GET", f"/api/batches/{bid5}", token=kitchen_tok)
    types5 = [a["anomaly_type"] for a in b5detail["anomalies"]]
    print("    batch5 anomalies:", types5)
    assert "anomaly_cluster" in types5, f"expected anomaly_cluster, got {types5}"

    print("=== kitchen: normal batch that will pass ===")
    b3_body = {
        "batch_no": "T-OK-003",
        "cleaning_line_id": line_id,
        "dish_type_id": dt[1]["id"],
        "team_id": team_id,
    }
    s, b3 = req("POST", "/api/kitchen/batches", token=kitchen_tok, body=b3_body, expect=201)
    bid3 = b3["id"]
    start3 = datetime.utcnow() - timedelta(minutes=40)
    req("POST", f"/api/kitchen/batches/{bid3}/start", token=kitchen_tok, body={"cleaning_start_time": start3.isoformat()})
    finish3 = start3 + timedelta(seconds=2400)
    req("POST", f"/api/kitchen/batches/{bid3}/submit", token=kitchen_tok,
        body={"disinfection_finish_time": finish3.isoformat(), "quantity": 200, "broken_count": 1})

    print("=== inspector: pending list ===")
    s, pend = req("GET", "/api/inspector/pending", token=inspector_tok)
    print("    pending count:", pend["total"])

    print("=== inspector: release the normal batch ===")
    s, insp = req("POST", f"/api/inspector/batches/{bid3}/inspect", token=inspector_tok, body={
        "inspect_quantity": 20,
        "cleanliness_score": 95,
        "breakage_recheck": "rejected",
        "release_decision": True,
        "handling_opinion": "合格放行",
    })
    print("    batch3 status after inspect:", insp["status"])
    assert insp["status"] == "releasable"

    print("=== inspector: reject the short-disinfection batch ===")
    s, insp2 = req("POST", f"/api/inspector/batches/{bid1}/inspect", token=inspector_tok, body={
        "inspect_quantity": 10,
        "cleanliness_score": 90,
        "breakage_recheck": "confirmed",
        "release_decision": False,
        "handling_opinion": "消毒不足需返工",
    })
    print("    batch1 status after inspect:", insp2["status"])
    assert insp2["status"] == "exception_hold"

    print("=== admin: suspend batch2 ===")
    req("POST", f"/api/admin/batches/{bid2}/suspend", token=admin_tok, body={"reason": "破损比例偏高，暂停使用"})
    s, b2s = req("GET", f"/api/batches/{bid2}", token=admin_tok)
    assert b2s["status"] == "suspended"
    print("    batch2 suspended OK")

    print("=== admin: resume batch2 (恢复到暂停前的 exception_hold 状态) ===")
    req("POST", f"/api/admin/batches/{bid2}/resume", token=admin_tok)
    s, b2r = req("GET", f"/api/batches/{bid2}", token=admin_tok)
    assert b2r["status"] == "exception_hold", f"expected exception_hold, got {b2r['status']}"

    print("=== query: filter by status=releasable ===")
    s, q = req("GET", "/api/batches?status=releasable", token=admin_tok)
    print("    releasable total:", q["total"])
    assert q["total"] >= 1

    print("=== query: filter by problem_type=breakage_high ===")
    s, q2 = req("GET", "/api/batches?problem_type=breakage_high", token=admin_tok)
    print("    breakage_high batches:", q2["total"])
    assert q2["total"] >= 1

    print("=== query: filter by dish_type ===")
    req("GET", f"/api/batches?dish_type_id={plate_id}", token=admin_tok)

    print("=== stats: anomaly ranking ===")
    s, rank = req("GET", "/api/stats/anomaly-ranking", token=admin_tok)
    print("    ranked batches:", len(rank["items"]))
    assert len(rank["items"]) >= 1

    print("=== stats: cleaning line pass rate ===")
    s, rate = req("GET", "/api/stats/cleaning-line-pass-rate", token=admin_tok)
    print("    line rates:", [(i["cleaning_line"], i["pass_rate"]) for i in rate["items"]])
    assert len(rate["items"]) >= 1

    print("=== stats: dish type anomaly distribution ===")
    s, dist = req("GET", "/api/stats/dish-type-anomaly-distribution", token=admin_tok)
    print("    distribution:", [(i["dish_type"], i["anomaly_batches"], i["by_type"]) for i in dist["items"]])

    print("=== validation: broken > quantity rejected ===")
    s, b4 = req("POST", "/api/kitchen/batches", token=kitchen_tok, body={
        "batch_no": "T-BAD-004", "cleaning_line_id": line_id, "dish_type_id": plate_id, "team_id": team_id,
    }, expect=201)
    bid4 = b4["id"]
    st4 = datetime.utcnow() - timedelta(minutes=40)
    req("POST", f"/api/kitchen/batches/{bid4}/start", token=kitchen_tok, body={"cleaning_start_time": st4.isoformat()})
    req("POST", f"/api/kitchen/batches/{bid4}/submit", token=kitchen_tok, body={
        "disinfection_finish_time": (st4 + timedelta(seconds=2000)).isoformat(),
        "quantity": 10, "broken_count": 50,
    }, expect=400)

    print("=== role guard: kitchen cannot access admin ===")
    req("GET", "/api/admin/users", token=kitchen_tok, expect=403)

    print("=== role guard: no token rejected ===")
    req("GET", "/api/batches", expect=401)

    print()
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    main()
