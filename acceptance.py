"""验收脚本: 覆盖建档 -> 异常识别 -> 处置留痕 -> 提醒 -> 复检 -> 重新放行 -> 统计查询.

用法: 先启动服务 (见 README), 再运行:
    python3 acceptance.py
"""
import sys
import requests

BASE = "http://localhost:8149"
ok = 0
fail = 0


def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"  PASS  {name}")
    else:
        fail += 1
        print(f"  FAIL  {name}  -> {extra}")


def login(u, p):
    r = requests.post(f"{BASE}/api/auth/login", data={"username": u, "password": p})
    r.raise_for_status()
    return r.json()["access_token"]


def h(t):
    return {"Authorization": f"Bearer {t}"}


print("== 1. 鉴权: 三类账号登录 ==")
admin = login("admin", "admin123")
kitchen = login("kitchen", "kitchen123")
inspector = login("inspector", "inspector123")
check("管理员/后厨/抽检员登录成功", all([admin, kitchen, inspector]))
check("错误密码被拒绝",
      requests.post(f"{BASE}/api/auth/login", data={"username": "admin", "password": "x"}).status_code == 401)

print("== 2. 管理员维护基础配置 ==")
pt = requests.post(f"{BASE}/api/admin/plate-types", json={"name": "标准餐盘", "code": "PT01"}, headers=h(admin))
pt_id = pt.json()["id"]
wl = requests.post(f"{BASE}/api/admin/wash-lines", json={"name": "一号线", "code": "WL01"}, headers=h(admin))
wl_id = wl.json()["id"]
crew_a = requests.get(f"{BASE}/api/admin/crews", headers=h(admin)).json()[0]["id"]
crew_b = requests.post(f"{BASE}/api/admin/crews", json={"name": "乙班组", "code": "CREW-B"}, headers=h(admin)).json()["id"]
check("餐盘类型/清洗线/班组就绪", all([pt.status_code == 201, wl.status_code == 201, crew_a, crew_b]))

print("== 3. 建档 + 异常识别 (消毒时长不足) ==")
b = requests.post(f"{BASE}/api/kitchen/batches", json={
    "batch_number": "AA-20260725-001", "wash_line_id": wl_id, "plate_type_id": pt_id, "crew_id": crew_a,
    "wash_start_time": "2026-07-25T08:00:00", "disinfection_complete_time": "2026-07-25T08:10:00",  # 10min < 30
    "batch_quantity": 100, "breakage_quantity": 1}, headers=h(kitchen))
batch_id = b.json()["id"]
check("建档成功", b.status_code == 201, b.text)
check("消毒时长不足 -> 异常留置", b.json()["status"] == "exception_hold", b.json()["status"])
check("识别出 insufficient_disinfection 问题",
      any(p["problem_type"] == "insufficient_disinfection" for p in b.json()["problems"]))
# 提交进入抽检流程
requests.post(f"{BASE}/api/kitchen/batches/{batch_id}/submit", headers=h(kitchen))

print("== 4. 自动生成待处理提醒 + 班组隔离 ==")
alerts_admin = requests.get(f"{BASE}/api/alerts", headers=h(admin)).json()
check("管理员可见提醒", any(a["batch_id"] == batch_id for a in alerts_admin), str(alerts_admin))
alerts_kitchen = requests.get(f"{BASE}/api/alerts", headers=h(kitchen)).json()
check("后厨看到本班组提醒", all(a["crew_id"] == crew_a for a in alerts_kitchen) and len(alerts_kitchen) >= 1)
# 后厨B看不到甲班组提醒
kbuser = requests.post(f"{BASE}/api/admin/users",
    json={"username": "kitchenB", "password": "kb123456", "role": "kitchen", "crew_id": crew_b}, headers=h(admin))
kitchenB = login("kitchenB", "kb123456")
alerts_kb = requests.get(f"{BASE}/api/alerts", headers=h(kitchenB)).json()
check("后厨B看不到甲班组提醒", all(a["crew_id"] == crew_b for a in alerts_kb))
# 管理员按问题类型筛选
filtered = requests.get(f"{BASE}/api/alerts",
    params={"problem_type": "insufficient_disinfection", "status": "open", "crew_id": crew_a},
    headers=h(admin)).json()
check("管理员按班组/问题类型/状态筛选提醒", len(filtered) >= 1 and all(a["problem_type"] == "insufficient_disinfection" for a in filtered))

print("== 5. 放行门禁: 严重异常不可放行 ==")
blocked = requests.post(f"{BASE}/api/inspector/batches/{batch_id}/inspect",
    json={"inspection_quantity": 15, "cleanliness_result": "pass", "breakage_recheck_quantity": 1, "released": True},
    headers=h(inspector))
check("存在严重异常放行被拒 -> 409", blocked.status_code == 409, blocked.text)

print("== 6. 处置留痕 (复洗) ==")
# 后厨不能处置其它班组
cross = requests.post(f"{BASE}/api/dispositions/batches/{batch_id}",
    json={"action": "rewash", "note": "越权测试"}, headers=h(kitchenB))
check("后厨B处置甲班组批次 -> 403", cross.status_code == 403, cross.text)
disp = requests.post(f"{BASE}/api/dispositions/batches/{batch_id}",
    json={"action": "rewash", "note": "重新清洗并延长消毒"}, headers=h(kitchen))
check("处置记录创建成功", disp.status_code == 201, disp.text)
check("处置留痕进入批次详情", len(disp.json()["dispositions"]) == 1 and disp.json()["dispositions"][0]["action"] == "rewash")
check("处置人/处置时间已记录", disp.json()["dispositions"][0]["handled_by_name"] and disp.json()["dispositions"][0]["handled_at"])

print("== 7. 复检: 未处置不可复检 / 复检未通过不可放行 ==")
# 另建一个无处置的异常批次验证复检门禁
b_no_disp = requests.post(f"{BASE}/api/kitchen/batches", json={
    "batch_number": "AA-20260725-002", "wash_line_id": wl_id, "plate_type_id": pt_id, "crew_id": crew_a,
    "wash_start_time": "2026-07-25T09:00:00", "disinfection_complete_time": "2026-07-25T09:05:00",
    "batch_quantity": 40, "breakage_quantity": 0}, headers=h(kitchen)).json()
no_disp_recheck = requests.post(f"{BASE}/api/inspector/batches/{b_no_disp['id']}/recheck",
    json={"result": "pass"}, headers=h(inspector))
check("无处置记录不可复检 -> 409", no_disp_recheck.status_code == 409, no_disp_recheck.text)

# 对已处置批次: 先复检不通过
rc_fail = requests.post(f"{BASE}/api/inspector/batches/{batch_id}/recheck",
    json={"result": "fail", "quantity": 20, "note": "仍有残留"}, headers=h(inspector))
check("复检不通过记录成功", rc_fail.status_code == 200, rc_fail.text)
rr_blocked = requests.post(f"{BASE}/api/inspector/batches/{batch_id}/re-release", headers=h(inspector))
check("复检未通过不可重新放行 -> 409", rr_blocked.status_code == 409, rr_blocked.text)

print("== 8. 复检通过 -> 允许重新放行 ==")
rc_pass = requests.post(f"{BASE}/api/inspector/batches/{batch_id}/recheck",
    json={"result": "pass", "quantity": 20, "note": "复检合格"}, headers=h(inspector))
check("复检通过记录成功", rc_pass.status_code == 200, rc_pass.text)
check("复检通过后异常被清除", len(rc_pass.json()["problems"]) == 0, str(rc_pass.json()["problems"]))
rr = requests.post(f"{BASE}/api/inspector/batches/{batch_id}/re-release", headers=h(inspector))
check("复检通过后重新放行成功 -> releasable", rr.status_code == 200 and rr.json()["status"] == "releasable", rr.text)
check("复检记录纳入批次详情", len(rr.json()["rechecks"]) == 2)
check("放行后提醒自动关闭",
      all(a["status"] == "resolved" for a in requests.get(f"{BASE}/api/alerts",
          params={"crew_id": crew_a}, headers=h(admin)).json() if a["batch_id"] == batch_id),
      "有未关闭提醒")

print("== 9. 报废处置 -> 暂停使用 ==")
disp2 = requests.post(f"{BASE}/api/dispositions/batches/{b_no_disp['id']}",
    json={"action": "scrap", "note": "无法修复, 报废"}, headers=h(kitchen))
check("报废处置成功", disp2.status_code == 201, disp2.text)
check("报废 -> 暂停使用", disp2.json()["status"] == "suspended", disp2.json()["status"])
recheck_scrapped = requests.post(f"{BASE}/api/inspector/batches/{b_no_disp['id']}/recheck",
    json={"result": "pass"}, headers=h(inspector))
check("报废批次不可复检 -> 409", recheck_scrapped.status_code == 409, recheck_scrapped.text)

print("== 10. 统计查询 ==")
summ = requests.get(f"{BASE}/api/stats/summary", headers=h(admin)).json()
check("统计含处置分布", summ["disposition_counts"]["rewash"]["count"] >= 1 and summ["disposition_counts"]["scrap"]["count"] >= 1, str(summ.get("disposition_counts")))
check("统计含复检分布", summ["recheck_counts"]["pass"]["count"] >= 1 and summ["recheck_counts"]["fail"]["count"] >= 1, str(summ.get("recheck_counts")))
check("统计含提醒状态分布", "alert_counts" in summ and summ["alert_counts"]["resolved"]["count"] >= 1, str(summ.get("alert_counts")))
rank = requests.get(f"{BASE}/api/stats/anomaly-ranking", headers=h(admin)).json()
check("异常批次排行可用", isinstance(rank, list))
prate = requests.get(f"{BASE}/api/stats/wash-line-pass-rate", headers=h(admin)).json()
check("清洗线合格率可用", any(x["wash_line_id"] == wl_id for x in prate))
pdist = requests.get(f"{BASE}/api/stats/plate-type-anomaly", headers=h(admin)).json()
check("餐盘类型异常分布可用", any(x["plate_type_id"] == pt_id for x in pdist))
# 后厨统计仅本班组
ka_total = requests.get(f"{BASE}/api/stats/summary", headers=h(kitchen)).json()["total_batches"]
admin_total = summ["total_batches"]
check("后厨统计仅限本班组 (<= 全量)", ka_total <= admin_total, f"{ka_total} vs {admin_total}")

print(f"\n==== 验收结果: {ok} passed, {fail} failed ====")
sys.exit(1 if fail else 0)
