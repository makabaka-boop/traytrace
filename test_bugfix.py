from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8149"


def req(method, path, token=None, body=None, expect=None):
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
            status, payload = resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        status, payload = e.code, e.read().decode("utf-8")
    parsed = json.loads(payload) if payload else None
    ok = expect is None or status == expect
    mark = "OK" if ok else "FAIL"
    print(f"[{mark}] {method} {path} -> {status}")
    if not ok:
        print("    expected", expect, "got", status, payload[:300])
    return status, parsed


def login(u, p):
    s, d = req("POST", "/api/auth/login-json", body={"username": u, "password": p})
    return d["access_token"]


def main():
    admin_tok = login("admin", "admin123")
    kitchen_tok = login("kitchen", "kitchen123")
    inspector_tok = login("inspector", "inspector123")

    s, dts = req("GET", "/api/admin/dish-types", token=admin_tok)
    s, lines = req("GET", "/api/admin/cleaning-lines", token=admin_tok)
    s, teams = req("GET", "/api/admin/teams", token=admin_tok)
    plate_id = dts[0]["id"]
    line_id = lines[0]["id"]
    team_id = teams[0]["id"]

    # Set a very short timeout so we can test timeout behavior (1 second)
    s, stds = req("GET", "/api/admin/standards", token=admin_tok)
    default_std = stds[0]
    req("PUT", f"/api/admin/standards/{default_std['id']}", token=admin_tok, body={
        **{k: v for k, v in default_std.items() if k not in ("id", "created_at", "updated_at")},
        "team_timeout_seconds": 2,
    })

    # ========== Bug 1: suspend/resume pending_cleaning batch ==========
    print("\n=== Bug 1: 暂停/恢复 pending_cleaning 批次 ===")
    s, b = req("POST", "/api/kitchen/batches", token=kitchen_tok, body={
        "batch_no": "SUSP-TEST-001",
        "cleaning_line_id": line_id,
        "dish_type_id": plate_id,
        "team_id": team_id,
    }, expect=201)
    bid = b["id"]
    assert b["status"] == "pending_cleaning", f"expected pending_cleaning, got {b['status']}"
    print(f"  创建批次 #{bid}, 状态={b['status']}")

    # Suspend
    req("POST", f"/api/admin/batches/{bid}/suspend", token=admin_tok, body={"reason": "测试暂停"})
    s, b = req("GET", f"/api/batches/{bid}", token=admin_tok)
    assert b["status"] == "suspended", f"expected suspended, got {b['status']}"
    assert b["previous_status"] == "pending_cleaning", f"expected previous=pending_cleaning, got {b.get('previous_status')}"
    print(f"  暂停后 status={b['status']}, previous_status={b['previous_status']}")

    # Resume - should go back to pending_cleaning, NOT pending_inspection
    req("POST", f"/api/admin/batches/{bid}/resume", token=admin_tok)
    s, b = req("GET", f"/api/batches/{bid}", token=admin_tok)
    assert b["status"] == "pending_cleaning", f"BUG1 REPRO: expected pending_cleaning after resume, got {b['status']}"
    assert b["previous_status"] is None
    print(f"  恢复后 status={b['status']} ✓ 未清洗批次恢复正确")

    # Verify kitchen can now start cleaning (process not stuck)
    req("POST", f"/api/kitchen/batches/{bid}/start", token=kitchen_tok, body={})
    s, b = req("GET", f"/api/batches/{bid}", token=admin_tok)
    assert b["status"] == "cleaning", f"expected cleaning, got {b['status']}"
    print(f"  开始清洗后 status={b['status']} ✓ 流程可继续")

    # Also test suspend/resume for a cleaning batch
    s, b2 = req("POST", "/api/kitchen/batches", token=kitchen_tok, body={
        "batch_no": "SUSP-TEST-002",
        "cleaning_line_id": line_id,
        "dish_type_id": plate_id,
        "team_id": team_id,
    }, expect=201)
    bid2 = b2["id"]
    req("POST", f"/api/kitchen/batches/{bid2}/start", token=kitchen_tok, body={})
    req("POST", f"/api/admin/batches/{bid2}/suspend", token=admin_tok, body={"reason": "暂停清洗中批次"})
    s, b2 = req("GET", f"/api/batches/{bid2}", token=admin_tok)
    assert b2["previous_status"] == "cleaning"
    req("POST", f"/api/admin/batches/{bid2}/resume", token=admin_tok)
    s, b2 = req("GET", f"/api/batches/{bid2}", token=admin_tok)
    assert b2["status"] == "cleaning", f"expected cleaning, got {b2['status']}"
    print(f"  清洗中批次暂停恢复: status={b2['status']} ✓")

    # ========== Bug 2: timeout batches stay in pending list ==========
    print("\n=== Bug 2: 超时批次不会从待抽检清单消失 ===")
    # Use the 2nd dish type (汤碗) to avoid triggering anomaly_cluster with plate batches
    bowl_id = dts[1]["id"]
    s, b3 = req("POST", "/api/kitchen/batches", token=kitchen_tok, body={
        "batch_no": "TIMEOUT-001",
        "cleaning_line_id": line_id,
        "dish_type_id": bowl_id,
        "team_id": team_id,
    }, expect=201)
    bid3 = b3["id"]
    t_start = datetime.utcnow() - timedelta(seconds=30)
    req("POST", f"/api/kitchen/batches/{bid3}/start", token=kitchen_tok, body={"cleaning_start_time": t_start.isoformat()})
    t_finish = t_start + timedelta(seconds=2000)
    req("POST", f"/api/kitchen/batches/{bid3}/submit", token=kitchen_tok, body={
        "disinfection_finish_time": t_finish.isoformat(),
        "quantity": 100,
        "broken_count": 0,
        # submit_time in the past so it looks like it's been waiting too long
        "submit_time": (datetime.utcnow() - timedelta(seconds=10)).isoformat(),
    })

    # Check pending list - batch should be there
    s, pend = req("GET", "/api/inspector/pending", token=inspector_tok)
    pending_ids = [i["batch_id"] for i in pend["items"]]
    print(f"  待抽检清单 batch IDs: {pending_ids}")
    assert bid3 in pending_ids, f"BUG2 REPRO: batch {bid3} should be in pending list immediately after submit"

    # Now wait >2 seconds for the timeout to trigger, then check pending list again
    print("  等待 3 秒让超时检测触发...")
    import time
    time.sleep(3)

    s, pend2 = req("GET", "/api/inspector/pending", token=inspector_tok)
    pending_ids2 = [i["batch_id"] for i in pend2["items"]]
    print(f"  超时后待抽检清单 batch IDs: {pending_ids2}")
    for i in pend2["items"]:
        if i["batch_id"] == bid3:
            print(f"  批次 {bid3}: status={i['status']}, wait={i['wait_seconds']}s, critical={i['has_critical_anomaly']}")
    assert bid3 in pending_ids2, f"BUG2 REPRO: 超时批次 {bid3} 从待抽检清单消失了! pending={pending_ids2}"
    print(f"  ✓ 超时批次仍在待抽检清单中")

    # Verify inspector can still inspect it
    s, insp = req("POST", f"/api/inspector/batches/{bid3}/inspect", token=inspector_tok, body={
        "inspect_quantity": 20,
        "cleanliness_score": 90,
        "breakage_recheck": "pending",
        "release_decision": True,
        "handling_opinion": "超时但合格",
    }, expect=200)
    assert insp["status"] == "releasable", f"expected releasable, got {insp['status']}"
    print(f"  ✓ 抽检员仍可对超时批次执行抽检，最终状态={insp['status']}")

    # Also verify exception_hold batches (from high-severity anomalies) show in pending
    print("\n=== Bonus: 高危异常留置批次仍出现在待抽检清单 ===")
    s, b4 = req("POST", "/api/kitchen/batches", token=kitchen_tok, body={
        "batch_no": "HOLD-001",
        "cleaning_line_id": line_id,
        "dish_type_id": plate_id,
        "team_id": team_id,
    }, expect=201)
    bid4 = b4["id"]
    t4s = datetime.utcnow() - timedelta(seconds=50)
    req("POST", f"/api/kitchen/batches/{bid4}/start", token=kitchen_tok, body={"cleaning_start_time": t4s.isoformat()})
    # Submit with short disinfection (high severity -> exception_hold)
    req("POST", f"/api/kitchen/batches/{bid4}/submit", token=kitchen_tok, body={
        "disinfection_finish_time": (t4s + timedelta(seconds=10)).isoformat(),
        "quantity": 100,
        "broken_count": 0,
    })
    s, b4 = req("GET", f"/api/batches/{bid4}", token=admin_tok)
    print(f"  消毒不足批次 status={b4['status']}")

    s, pend3 = req("GET", "/api/inspector/pending", token=inspector_tok)
    hold_in_pending = [i for i in pend3["items"] if i["batch_id"] == bid4]
    assert len(hold_in_pending) > 0, f"BUG: 异常留置批次 {bid4} 不在待抽检清单中!"
    print(f"  ✓ 异常留置批次 (status={hold_in_pending[0]['status']}) 在待抽检清单中可见")

    print("\n" + "=" * 50)
    print("ALL BUG FIX TESTS PASSED")


if __name__ == "__main__":
    main()
