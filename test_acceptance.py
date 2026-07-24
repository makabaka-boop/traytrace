"""验收脚本：建档 → 异常识别 → 处置 → 复检 → 放行 → 统计查询"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8149"
PASS = 0
FAIL = 0


def req(method, path, token=None, body=None, expect=None):
    global PASS, FAIL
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
    try:
        parsed = json.loads(payload) if payload else None
    except Exception:
        parsed = payload
    ok = expect is None or status == expect
    if ok:
        PASS += 1
        print(f"  [PASS] {method} {path} -> {status}")
    else:
        FAIL += 1
        print(f"  [FAIL] {method} {path} -> {status} (expected {expect})")
        print(f"         {payload[:300]}")
    return status, parsed


def login(u, p):
    s, d = req("POST", "/api/auth/login-json", body={"username": u, "password": p}, expect=200)
    return d["access_token"]


def section(title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


def main():
    section("1. 登录三类账号")
    admin = login("admin", "admin123")
    kitchen = login("kitchen", "kitchen123")
    inspector = login("inspector", "inspector123")
    print("  admin/kitchen/inspector tokens OK")

    section("2. 获取基础数据")
    s, dts = req("GET", "/api/admin/dish-types", token=admin, expect=200)
    s, lines = req("GET", "/api/admin/cleaning-lines", token=admin, expect=200)
    s, teams = req("GET", "/api/admin/teams", token=admin, expect=200)
    plate_id = dts[0]["id"]
    line_id = lines[0]["id"]
    team_id = teams[0]["id"]

    # Set standard with short disinfection to trigger anomaly easily
    s, stds = req("GET", "/api/admin/standards", token=admin, expect=200)
    std = stds[0]
    std_fields = {k: v for k, v in std.items() if k not in ("id", "created_at", "updated_at")}
    req("PUT", f"/api/admin/standards/{std['id']}", token=admin,
        body={**std_fields, "min_disinfection_seconds": 60}, expect=200)

    section("3. 后厨建档 + 提交消毒不足批次")
    s, b = req("POST", "/api/kitchen/batches", token=kitchen, body={
        "batch_no": "ACC-001",
        "cleaning_line_id": line_id,
        "dish_type_id": plate_id,
        "team_id": team_id,
    }, expect=201)
    bid = b["id"]
    t_start = datetime.utcnow() - timedelta(seconds=50)
    req("POST", f"/api/kitchen/batches/{bid}/start", token=kitchen,
        body={"cleaning_start_time": t_start.isoformat()}, expect=200)
    s, submitted = req("POST", f"/api/kitchen/batches/{bid}/submit", token=kitchen, body={
        "disinfection_finish_time": (t_start + timedelta(seconds=30)).isoformat(),
        "quantity": 100,
        "broken_count": 0,
        "exception_note": "测试消毒不足",
    }, expect=200)
    print(f"  批次状态: {submitted['status']}")
    assert submitted["status"] == "exception_hold", f"预期 exception_hold，实际 {submitted['status']}"
    anomaly_types = [a["anomaly_type"] for a in submitted["anomalies"]]
    assert "disinfection_short" in anomaly_types, f"未识别消毒不足: {anomaly_types}"
    print(f"  自动识别异常: {anomaly_types}")

    section("4. 验证自动生成提醒")
    s, detail = req("GET", f"/api/batches/{bid}", token=admin, expect=200)
    assert len(detail["alerts"]) > 0, "未自动生成提醒"
    alert = detail["alerts"][0]
    print(f"  提醒: type={alert['anomaly_type']}, severity={alert['severity']}, status={alert['status']}, team={alert['team_name']}")
    assert alert["status"] == "pending"
    assert alert["assigned_team_id"] == team_id

    section("5. 后厨查看本班组提醒")
    s, kitchen_alerts = req("GET", "/api/kitchen/alerts", token=kitchen, expect=200)
    print(f"  后厨看到提醒数: {kitchen_alerts['total']}")
    assert kitchen_alerts["total"] >= 1
    alert_ids = [a["id"] for a in kitchen_alerts["items"]]

    section("6. 管理员按筛选条件查看全部提醒")
    s, all_alerts = req("GET", "/api/admin/alerts?status=pending", token=admin, expect=200)
    print(f"  管理员看到 pending 提醒: {all_alerts['total']}")
    assert all_alerts["total"] >= 1
    s, filtered = req("GET", f"/api/admin/alerts?problem_type=disinfection_short&team_id={team_id}", token=admin, expect=200)
    print(f"  按问题类型+班组筛选: {filtered['total']}")
    assert filtered["total"] >= 1

    section("7. 后厨记录处置动作(复洗)")
    s, disp = req("POST", f"/api/kitchen/batches/{bid}/disposals", token=kitchen, body={
        "action": "rewash",
        "team_confirmed": False,
        "note": "已安排复洗，重新走清洗消毒流程",
    }, expect=201)
    did = disp["id"]
    print(f"  处置记录: id={did}, action={disp['action']}, handler={disp['handler_name']}")
    assert disp["action"] == "rewash"
    assert disp["handler_name"] is not None

    # After rewash, batch should go back to pending_cleaning
    s, b_after = req("GET", f"/api/batches/{bid}", token=admin, expect=200)
    print(f"  复洗后批次状态: {b_after['status']}")
    assert b_after["status"] == "pending_cleaning"
    # Alerts should be marked processing
    for a in b_after["alerts"]:
        if a["status"] != "resolved":
            assert a["status"] == "processing", f"提醒应变为 processing，实际 {a['status']}"

    section("8. 责任班组确认处置")
    s, confirmed = req("POST", f"/api/disposals/{did}/confirm", token=kitchen, body={
        "team_confirmed": True,
        "note": "班组确认复洗完成",
    }, expect=200)
    assert confirmed["team_confirmed"] is True
    print(f"  班组确认: {confirmed['team_confirmed']}")

    section("9. 重新清洗消毒后提交(合格)")
    t2 = datetime.utcnow() - timedelta(seconds=40)
    req("POST", f"/api/kitchen/batches/{bid}/start", token=kitchen,
        body={"cleaning_start_time": t2.isoformat()}, expect=200)
    req("POST", f"/api/kitchen/batches/{bid}/submit", token=kitchen, body={
        "disinfection_finish_time": (t2 + timedelta(seconds=2000)).isoformat(),
        "quantity": 100,
        "broken_count": 1,
    }, expect=200)
    s, b2 = req("GET", f"/api/batches/{bid}", token=admin, expect=200)
    print(f"  重新提交后状态: {b2['status']}")

    section("10. 尝试直接放行(应被拦截 - 无复检记录)")
    s, blocked = req("POST", f"/api/inspector/batches/{bid}/inspect", token=inspector, body={
        "inspect_quantity": 20,
        "cleanliness_score": 95,
        "breakage_recheck": "pending",
        "release_decision": True,
        "handling_opinion": "直接放行",
    }, expect=400)
    print(f"  放行被拦截: {blocked.get('detail', '')}")

    section("11. 抽检员发起复检")
    s, re = req("POST", f"/api/inspector/batches/{bid}/reinspect", token=inspector, body={
        "disposal_id": did,
        "result": "passed",
        "score": 92,
        "note": "复洗后复检合格",
    }, expect=201)
    print(f"  复检结果: result={re['result']}, score={re['score']}, inspector={re['inspector_name']}")
    assert re["result"] == "passed"

    s, b_after_re = req("GET", f"/api/batches/{bid}", token=admin, expect=200)
    print(f"  复检通过后状态: {b_after_re['status']}")
    assert b_after_re['latest_reinspection_result'] == 'passed'

    section("12. 复检通过后允许放行")
    s, released = req("POST", f"/api/inspector/batches/{bid}/inspect", token=inspector, body={
        "inspect_quantity": 20,
        "cleanliness_score": 95,
        "breakage_recheck": "pending",
        "release_decision": True,
        "handling_opinion": "复检合格，放行",
    }, expect=200)
    print(f"  放行后状态: {released['status']}")
    assert released["status"] == "releasable"

    section("13. 验证批次详情包含完整处置/复检/提醒记录")
    s, detail = req("GET", f"/api/batches/{bid}", token=admin, expect=200)
    print(f"  anomalies: {len(detail['anomalies'])}")
    print(f"  disposals: {len(detail['disposals'])}")
    print(f"  alerts: {len(detail['alerts'])}")
    print(f"  reinspections: {len(detail['reinspections'])}")
    print(f"  disposal_count: {detail['disposal_count']}")
    assert len(detail["disposals"]) >= 1
    assert len(detail["reinspections"]) >= 1
    assert detail["disposal_count"] >= 1

    section("14. 复检不通过场景验证")
    s, b_fail = req("POST", "/api/kitchen/batches", token=kitchen, body={
        "batch_no": "ACC-002",
        "cleaning_line_id": line_id,
        "dish_type_id": plate_id,
        "team_id": team_id,
    }, expect=201)
    bid2 = b_fail["id"]
    t3 = datetime.utcnow() - timedelta(seconds=30)
    req("POST", f"/api/kitchen/batches/{bid2}/start", token=kitchen,
        body={"cleaning_start_time": t3.isoformat()}, expect=200)
    req("POST", f"/api/kitchen/batches/{bid2}/submit", token=kitchen, body={
        "disinfection_finish_time": (t3 + timedelta(seconds=10)).isoformat(),
        "quantity": 50,
        "broken_count": 5,
    }, expect=200)
    s, bf = req("GET", f"/api/batches/{bid2}", token=admin, expect=200)
    print(f"  不合格批次状态: {bf['status']}, 异常数: {len(bf['anomalies'])}")
    # disposal: scrap
    s, d2 = req("POST", f"/api/kitchen/batches/{bid2}/disposals", token=kitchen, body={
        "action": "scrap",
        "team_confirmed": True,
        "note": "破损严重，报废处理",
    }, expect=201)
    s, bs = req("GET", f"/api/batches/{bid2}", token=admin, expect=200)
    print(f"  报废后状态: {bs['status']}")
    assert bs["status"] == "suspended"

    section("15. 处置记录列表查询")
    s, all_disp = req("GET", "/api/admin/disposals", token=admin, expect=200)
    print(f"  全部处置记录数: {len(all_disp)}")
    assert len(all_disp) >= 2
    s, rewash_disp = req("GET", "/api/admin/disposals?action=rewash", token=admin, expect=200)
    print(f"  复洗处置数: {len(rewash_disp)}")
    assert any(d["action"] == "rewash" for d in rewash_disp)

    section("16. 处置与复检综合统计")
    s, ext = req("GET", "/api/stats/disposal-reinspection", token=admin, expect=200)
    print(f"  总处置数: {ext['total_disposals']}")
    print(f"  总复检数: {ext['total_reinspections']}")
    print(f"  总提醒数: {ext['total_alerts']}")
    print(f"  复检通过率: {ext['reinspection_pass_rate']}")
    print(f"  处置动作分布: {[(d['action'], d['count']) for d in ext['disposal_stats']]}")
    print(f"  班组提醒统计: {[(t['team_name'], t['pending'], t['resolved']) for t in ext['team_alert_stats']]}")
    assert ext["total_disposals"] >= 2
    assert ext["total_reinspections"] >= 1
    assert ext["reinspection_pass_rate"] > 0

    section("17. 原有统计接口仍正常")
    s, rank = req("GET", "/api/stats/anomaly-ranking", token=admin, expect=200)
    print(f"  异常排行: {len(rank['items'])} 个批次")
    s, rate = req("GET", "/api/stats/cleaning-line-pass-rate", token=admin, expect=200)
    print(f"  清洗线合格率: {rate['items']}")
    s, dist = req("GET", "/api/stats/dish-type-anomaly-distribution", token=admin, expect=200)
    print(f"  餐盘类型分布: {len(dist['items'])} 种")

    section("18. 角色权限验证")
    req("GET", "/api/admin/disposals", token=kitchen, expect=403)
    req("GET", "/api/admin/alerts", token=inspector, expect=403)
    req("POST", f"/api/kitchen/batches/{bid}/disposals", token=inspector, body={
        "action": "rewash", "note": "无权操作"
    }, expect=403)
    print("  权限拦截验证通过")

    section("19. 解决提醒")
    s, ka = req("GET", "/api/kitchen/alerts", token=kitchen, expect=200)
    if ka["total"] > 0:
        aid = ka["items"][0]["id"]
        req("POST", f"/api/alerts/{aid}/resolve", token=kitchen, body={
            "resolution_note": "已处置完成",
            "status": "resolved",
        }, expect=200)
        print(f"  提醒 {aid} 已解决")

    section("20. 复检不通过阻止放行(二次复检)")
    # Create another anomaly batch for fail reinspect test
    s, b3 = req("POST", "/api/kitchen/batches", token=kitchen, body={
        "batch_no": "ACC-003",
        "cleaning_line_id": line_id,
        "dish_type_id": plate_id,
        "team_id": team_id,
    }, expect=201)
    bid3 = b3["id"]
    t4 = datetime.utcnow() - timedelta(seconds=30)
    req("POST", f"/api/kitchen/batches/{bid3}/start", token=kitchen,
        body={"cleaning_start_time": t4.isoformat()}, expect=200)
    req("POST", f"/api/kitchen/batches/{bid3}/submit", token=kitchen, body={
        "disinfection_finish_time": (t4 + timedelta(seconds=10)).isoformat(),
        "quantity": 80, "broken_count": 0,
    }, expect=200)
    # dispose
    s, d3 = req("POST", f"/api/kitchen/batches/{bid3}/disposals", token=kitchen, body={
        "action": "redisinfect", "team_confirmed": True, "note": "重新消毒"
    }, expect=201)
    # reinspect FAIL
    s, rf = req("POST", f"/api/inspector/batches/{bid3}/reinspect", token=inspector, body={
        "disposal_id": d3["id"], "result": "failed", "score": 50, "note": "复检不合格"
    }, expect=201)
    assert rf["result"] == "failed"
    s, b3_after = req("GET", f"/api/batches/{bid3}", token=admin, expect=200)
    assert b3_after["status"] == "exception_hold"
    print(f"  复检不通过后状态: {b3_after['status']} (应保持exception_hold)")
    # try release without passing reinspect
    req("POST", f"/api/inspector/batches/{bid3}/inspect", token=inspector, body={
        "inspect_quantity": 10, "cleanliness_score": 90,
        "breakage_recheck": "pending", "release_decision": True,
        "handling_opinion": "尝试放行",
    }, expect=400)
    print("  无通过复检时放行被拦截 ✓")
    # second reinspect PASS
    s, d3b = req("POST", f"/api/kitchen/batches/{bid3}/disposals", token=kitchen, body={
        "action": "redisinfect", "team_confirmed": True, "note": "再次消毒"
    }, expect=201)
    s, rp = req("POST", f"/api/inspector/batches/{bid3}/reinspect", token=inspector, body={
        "disposal_id": d3b["id"], "result": "passed", "score": 90, "note": "二次复检通过"
    }, expect=201)
    s, b3_final = req("POST", f"/api/inspector/batches/{bid3}/inspect", token=inspector, body={
        "inspect_quantity": 10, "cleanliness_score": 90,
        "breakage_recheck": "pending", "release_decision": True,
        "handling_opinion": "复检通过，放行",
    }, expect=200)
    assert b3_final["status"] == "releasable"
    print(f"  二次复检通过后放行: {b3_final['status']} ✓")

    print(f"\n{'='*60}")
    print(f"  验收完成: {PASS} 通过, {FAIL} 失败")
    print(f"{'='*60}")
    if FAIL > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
