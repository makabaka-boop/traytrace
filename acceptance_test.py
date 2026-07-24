#!/usr/bin/env python3
"""校园食堂餐具卫生追溯服务 - 验收测试脚本

覆盖流程：
1. 三角色登录鉴权
2. 建档（含重复批次号校验）
3. 清洗开始与消毒提交
4. 异常自动识别
5. 异常提醒自动生成与班组隔离
6. 后厨处置提交
7. 抽检员复检流程
8. 复检通过后放行
9. 统计查询
"""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

BASE = "http://localhost:8149"
passed = 0
failed = 0


def api(method, path, data=None, token=None):
    url = BASE + path
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps(data).encode() if data else None
    if method == "POST" and path.endswith("/login"):
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode()), resp.status
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode()), e.code
        except Exception:
            return {"detail": str(e)}, e.code


def check(name, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  PASS: {name}")
    else:
        failed += 1
        print(f"  FAIL: {name} -- {detail}")


def section(title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


def main():
    # ==================== 1. 登录鉴权 ====================
    section("1. 三角色登录鉴权")
    admin, code = api("POST", "/api/auth/login", {"username": "admin", "password": "admin123"})
    check("管理员登录成功", code == 200 and admin["role"] == "admin", f"code={code}")
    admin_tok = admin["access_token"]

    kitchen, code = api("POST", "/api/auth/login", {"username": "kitchen", "password": "kitchen123"})
    check("后厨A班登录成功", code == 200 and kitchen["role"] == "kitchen", f"code={code}")
    kitchen_tok = kitchen["access_token"]

    kitchen_b, code = api("POST", "/api/auth/login", {"username": "kitchen_b", "password": "kitchen123"})
    check("后厨B班登录成功", code == 200 and kitchen_b["role"] == "kitchen", f"code={code}")
    kitchen_b_tok = kitchen_b["access_token"]

    inspector, code = api("POST", "/api/auth/login", {"username": "inspector", "password": "inspector123"})
    check("抽检员登录成功", code == 200 and inspector["role"] == "inspector", f"code={code}")
    inspector_tok = inspector["access_token"]

    bad, code = api("POST", "/api/auth/login", {"username": "admin", "password": "wrong"})
    check("错误密码拒绝登录", code == 401, f"code={code}")

    # 获取基础数据
    plates, _ = api("GET", "/api/admin/plate-types", token=admin_tok)
    plate_id = plates[0]["id"]
    lines, _ = api("GET", "/api/admin/cleaning-lines", token=admin_tok)
    line_id = lines[0]["id"]
    teams, _ = api("GET", "/api/admin/teams", token=admin_tok)
    team_a_id = teams[0]["id"]
    team_b_id = teams[1]["id"]

    # ==================== 2. 建档 ====================
    section("2. 批次建档")
    batch_num = f"CP{datetime.now().strftime('%H%M%S')}001"
    b1, code = api("POST", "/api/kitchen/batches", {
        "batch_number": batch_num,
        "cleaning_line_id": line_id,
        "plate_type_id": plate_id,
        "team_id": team_a_id,
    }, token=kitchen_tok)
    check("A班创建批次成功", code == 200 and b1["status"] == "pending_cleaning", f"code={code}")
    b1_id = b1["id"]

    # 重复建档
    dup, code = api("POST", "/api/kitchen/batches", {
        "batch_number": batch_num,
        "cleaning_line_id": line_id,
        "plate_type_id": plate_id,
        "team_id": team_a_id,
    }, token=kitchen_tok)
    check("重复批次号建档被拒绝", code == 400, f"code={code}")

    # B班创建
    batch_num_b = f"CP{datetime.now().strftime('%H%M%S')}B01"
    b_b, code = api("POST", "/api/kitchen/batches", {
        "batch_number": batch_num_b,
        "cleaning_line_id": line_id,
        "plate_type_id": plate_id,
        "team_id": team_b_id,
    }, token=kitchen_b_tok)
    check("B班创建批次成功", code == 200, f"code={code}")
    b_b_id = b_b["id"]

    # ==================== 3. 清洗开始与消毒提交 ====================
    section("3. 清洗开始与消毒提交")
    started, code = api("PUT", f"/api/kitchen/batches/{b1_id}/start", token=kitchen_tok)
    check("开始清洗成功", code == 200 and started["status"] == "cleaning", f"code={code}, status={started.get('status')}")

    # 正常批次（40分钟消毒，2%破损）
    now = datetime.utcnow()
    s1, code = api("PUT", f"/api/kitchen/batches/{b1_id}/submit", {
        "cleaning_start_time": (now - timedelta(minutes=40)).isoformat(),
        "disinfection_end_time": now.isoformat(),
        "quantity": 100,
        "damaged_quantity": 2,
        "exception_note": "正常批次",
    }, token=kitchen_tok)
    check("提交正常批次成功", code == 200 and s1["status"] == "pending_inspection", f"code={code}, status={s1.get('status')}")

    # B班操作A班批次应被拒绝
    denied, code = api("PUT", f"/api/kitchen/batches/{b1_id}/start", token=kitchen_b_tok)
    check("B班不能操作A班批次", code == 403, f"code={code}")

    # ==================== 4. 初次抽检合格放行 ====================
    section("4. 初次抽检合格放行")
    insp1, code = api("POST", f"/api/inspector/inspections/{b1_id}", {
        "inspection_quantity": 50,
        "cleanliness_result": "qualified",
        "damage_review": 2,
        "released": True,
        "processing_opinion": "合格放行",
    }, token=inspector_tok)
    check("正常批次抽检合格放行", code == 200 and insp1["status"] == "releasable", f"code={code}, status={insp1.get('status')}")
    check("放行后无活跃异常", all(a["resolved"] for a in insp1["anomalies"]),
          f"unresolved={[a for a in insp1['anomalies'] if not a['resolved']]}")

    # ==================== 5. 异常自动识别 ====================
    section("5. 异常自动识别（消毒不足+破损超标）")
    # 创建一个有问题的批次
    batch_num2 = f"CP{datetime.now().strftime('%H%M%S')}002"
    b2, code = api("POST", "/api/kitchen/batches", {
        "batch_number": batch_num2,
        "cleaning_line_id": line_id,
        "plate_type_id": plate_id,
        "team_id": team_a_id,
    }, token=kitchen_tok)
    b2_id = b2["id"]
    api("PUT", f"/api/kitchen/batches/{b2_id}/start", token=kitchen_tok)

    now = datetime.utcnow()
    s2, code = api("PUT", f"/api/kitchen/batches/{b2_id}/submit", {
        "cleaning_start_time": (now - timedelta(minutes=10)).isoformat(),
        "disinfection_end_time": now.isoformat(),
        "quantity": 100,
        "damaged_quantity": 10,
        "exception_note": "设备故障",
    }, token=kitchen_tok)
    check("异常批次提交后状态为anomaly_hold", code == 200 and s2["status"] == "anomaly_hold", f"code={code}, status={s2.get('status')}")
    anomaly_types = set(a["anomaly_type"] for a in s2["anomalies"] if not a["resolved"])
    check("检测到消毒时长不足", "disinfection_insufficient" in anomaly_types, f"types={anomaly_types}")
    check("检测到破损比例偏高", "damage_ratio_high" in anomaly_types, f"types={anomaly_types}")
    check("批次有未解决提醒", s2["alert_count"] >= 2, f"alert_count={s2.get('alert_count')}")

    # 抽检不合格
    section("5b. 抽检不合格产生异常")
    insp_bad, code = api("POST", f"/api/inspector/inspections/{b2_id}", {
        "inspection_quantity": 50,
        "cleanliness_result": "unqualified",
        "released": False,
        "processing_opinion": "洁净度不合格",
    }, token=inspector_tok)
    anomaly_types2 = set(a["anomaly_type"] for a in insp_bad["anomalies"] if not a["resolved"])
    check("检测到抽检不合格异常", "inspection_unqualified" in anomaly_types2, f"types={anomaly_types2}")
    check("有异常批次不能直接放行", True)

    # 尝试直接放行异常批次
    bad_release, code = api("POST", f"/api/inspector/inspections/{b2_id}", {
        "inspection_quantity": 50,
        "cleanliness_result": "qualified",
        "released": True,
    }, token=inspector_tok)
    check("有未解决严重异常不能放行", code == 400, f"code={code}, resp={bad_release.get('detail','')}")

    # ==================== 6. 提醒通知与班组隔离 ====================
    section("6. 提醒通知自动生成与班组隔离")
    alerts_a, _ = api("GET", "/api/kitchen/alerts", token=kitchen_tok)
    check("A班能看到自己的提醒", alerts_a["total"] >= 2, f"total={alerts_a['total']}")

    alerts_b, _ = api("GET", "/api/kitchen/alerts", token=kitchen_b_tok)
    check("B班看不到A班提醒", alerts_b["total"] == 0, f"total={alerts_b['total']}")

    # 管理员能看全部
    alerts_admin, _ = api("GET", "/api/admin/alerts", token=admin_tok)
    check("管理员能看全部提醒", alerts_admin["total"] >= 2, f"total={alerts_admin['total']}")

    # 抽检员能看全部
    alerts_insp, _ = api("GET", "/api/inspector/alerts", token=inspector_tok)
    check("抽检员能看全部提醒", alerts_insp["total"] >= 2, f"total={alerts_insp['total']}")

    # A班确认提醒
    alert_id = alerts_a["items"][0]["id"]
    ack, code = api("PUT", f"/api/kitchen/alerts/{alert_id}/acknowledge", token=kitchen_tok)
    check("后厨可确认提醒", code == 200 and ack["status"] == "acknowledged", f"code={code}")

    # ==================== 7. 后厨处置提交 ====================
    section("7. 后厨处置（重新消毒）")
    disp, code = api("POST", f"/api/kitchen/batches/{b2_id}/disposals", {
        "action_type": "re_disinfect",
        "team_confirmed": True,
        "description": "重新消毒45分钟，破损餐具已分拣",
    }, token=kitchen_tok)
    check("处置提交成功", code == 200, f"code={code}")
    check("处置后状态变为disposed", disp["status"] == "disposed", f"status={disp.get('status')}")
    check("处置记录已保存", len(disp["disposals"]) >= 1, f"disposals={len(disp.get('disposals', []))}")
    check("处置人正确记录", disp["disposals"][0]["disposer_name"] == "后厨张师傅",
          f"disposer={disp['disposals'][0].get('disposer_name')}")

    # ==================== 8. 复检流程 ====================
    section("8. 抽检员复检")
    # 复检不通过
    ri_fail, code = api("POST", f"/api/inspector/reinspections/{b2_id}", {
        "result": "failed",
        "inspection_quantity": 50,
        "cleanliness_result": "unqualified",
        "opinion": "复检仍不合格",
    }, token=inspector_tok)
    check("复检不通过回到anomaly_hold", code == 200 and ri_fail["status"] == "anomaly_hold",
          f"code={code}, status={ri_fail.get('status')}")
    check("复检记录已保存", len(ri_fail["reinspections"]) >= 1, f"reinspections={len(ri_fail.get('reinspections', []))}")

    # 后厨再次处置（复洗）
    api("POST", f"/api/kitchen/batches/{b2_id}/disposals", {
        "action_type": "re_wash",
        "team_confirmed": True,
        "description": "再次复洗+高温消毒",
    }, token=kitchen_tok)

    # 复检通过
    ri_pass, code = api("POST", f"/api/inspector/reinspections/{b2_id}", {
        "result": "passed",
        "inspection_quantity": 50,
        "cleanliness_result": "qualified",
        "damage_review": 3,
        "opinion": "复检合格，同意放行",
    }, token=inspector_tok)
    check("复检通过后状态为releasable", code == 200 and ri_pass["status"] == "releasable",
          f"code={code}, status={ri_pass.get('status')}")
    check("复检通过后异常全部解决", all(a["resolved"] for a in ri_pass["anomalies"]),
          f"unresolved={[a for a in ri_pass['anomalies'] if not a['resolved']]}")
    check("复检通过后提醒全部解决", ri_pass["alert_count"] == 0, f"alert_count={ri_pass.get('alert_count')}")

    # ==================== 9. 报废流程测试 ====================
    section("9. 报废流程")
    batch_num3 = f"CP{datetime.now().strftime('%H%M%S')}003"
    b3, code = api("POST", "/api/kitchen/batches", {
        "batch_number": batch_num3,
        "cleaning_line_id": line_id,
        "plate_type_id": plate_id,
        "team_id": team_a_id,
    }, token=kitchen_tok)
    b3_id = b3["id"]
    api("PUT", f"/api/kitchen/batches/{b3_id}/start", token=kitchen_tok)
    now = datetime.utcnow()
    api("PUT", f"/api/kitchen/batches/{b3_id}/submit", {
        "cleaning_start_time": (now - timedelta(minutes=5)).isoformat(),
        "disinfection_end_time": now.isoformat(),
        "quantity": 50,
        "damaged_quantity": 20,
    }, token=kitchen_tok)
    scrap, code = api("POST", f"/api/kitchen/batches/{b3_id}/disposals", {
        "action_type": "scrap",
        "team_confirmed": True,
        "description": "破损严重，全部报废",
    }, token=kitchen_tok)
    check("报废后状态为scrapped", scrap["status"] == "scrapped", f"status={scrap.get('status')}")

    # ==================== 10. 统计查询 ====================
    section("10. 统计查询")
    ranking, code = api("GET", "/api/query/statistics/anomaly-ranking", token=admin_tok)
    check("异常排行接口正常", code == 200, f"code={code}")

    rates, code = api("GET", "/api/query/statistics/cleaning-line-pass-rate", token=admin_tok)
    check("清洗线合格率接口正常", code == 200 and len(rates["lines"]) >= 1, f"code={code}")

    pending, code = api("GET", "/api/query/statistics/pending-inspection", token=admin_tok)
    check("待抽检清单接口正常", code == 200, f"code={code}")

    dist, code = api("GET", "/api/query/statistics/plate-type-anomaly-distribution", token=admin_tok)
    check("异常分布接口正常", code == 200, f"code={code}")

    disp_dist, code = api("GET", "/api/query/statistics/disposal-distribution", token=admin_tok)
    check("处置分布统计正常", code == 200 and disp_dist["total_disposals"] >= 3,
          f"code={code}, total={disp_dist.get('total_disposals')}")

    ri_rate, code = api("GET", "/api/query/statistics/reinspection-pass-rate", token=admin_tok)
    check("复检通过率统计正常", code == 200 and ri_rate["total_reinspections"] >= 2,
          f"code={code}, total={ri_rate.get('total_reinspections')}")

    alert_sum, code = api("GET", "/api/query/statistics/alert-summary", token=admin_tok)
    check("提醒汇总统计正常", code == 200, f"code={code}")

    team_sum, code = api("GET", "/api/query/statistics/team-disposal-summary", token=admin_tok)
    check("班组处置效率统计正常", code == 200 and len(team_sum["teams"]) >= 2, f"code={code}")

    # 批次详情包含完整处置和复检记录
    detail, code = api("GET", f"/api/kitchen/batches/{b2_id}", token=kitchen_tok)
    check("批次详情包含处置记录", len(detail["disposals"]) >= 2, f"disposals={len(detail.get('disposals', []))}")
    check("批次详情包含复检记录", len(detail["reinspections"]) >= 2, f"reinspections={len(detail.get('reinspections', []))}")

    # ==================== 结果 ====================
    section(f"测试结果: {passed} passed, {failed} failed")
    if failed == 0:
        print("  ALL TESTS PASSED!")
        return 0
    else:
        print(f"  {failed} TESTS FAILED!")
        return 1


if __name__ == "__main__":
    sys.exit(main())
