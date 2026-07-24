"""End-to-end test against the running service on :8149."""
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
        print(f"  FAIL  {name}  {extra}")

def login(u, p):
    r = requests.post(f"{BASE}/api/auth/login", data={"username": u, "password": p})
    r.raise_for_status()
    return r.json()["access_token"]

def h(t):
    return {"Authorization": f"Bearer {t}"}

print("== auth ==")
admin = login("admin", "admin123")
kitchen = login("kitchen", "kitchen123")
inspector = login("inspector", "inspector123")
check("three roles login", all([admin, kitchen, inspector]))
check("wrong password rejected",
      requests.post(f"{BASE}/api/auth/login", data={"username":"admin","password":"x"}).status_code == 401)

print("== admin config ==")
# plate types
pt = requests.post(f"{BASE}/api/admin/plate-types", json={"name":"标准餐盘","code":"PT01"}, headers=h(admin))
check("create plate type", pt.status_code == 201, pt.text)
pt_id = pt.json()["id"]
pt2 = requests.post(f"{BASE}/api/admin/plate-types", json={"name":"汤碗","code":"PT02"}, headers=h(admin))
pt2_id = pt2.json()["id"]
# duplicate name -> 409 not 500 (memory bug)
dup = requests.post(f"{BASE}/api/admin/plate-types", json={"name":"标准餐盘","code":"PT09"}, headers=h(admin))
check("duplicate plate name -> 409", dup.status_code == 409, dup.text)
# update to duplicate name -> 409 not 500 (memory bug)
updup = requests.patch(f"{BASE}/api/admin/plate-types/{pt2_id}", json={"name":"标准餐盘"}, headers=h(admin))
check("update to dup name -> 409", updup.status_code == 409, updup.text)

wl = requests.post(f"{BASE}/api/admin/wash-lines", json={"name":"一号线","code":"WL01"}, headers=h(admin))
wl_id = wl.json()["id"]
check("create wash line", wl.status_code == 201, wl.text)

# crews: default CREW-A exists (id belongs to kitchen). create a second crew
crew_list = requests.get(f"{BASE}/api/admin/crews", headers=h(admin)).json()
crew_a = crew_list[0]["id"]
crew_b = requests.post(f"{BASE}/api/admin/crews", json={"name":"乙班组","code":"CREW-B"}, headers=h(admin)).json()["id"]
check("crews exist", crew_a and crew_b)

# kitchen user belongs to crew_a; verify
me = requests.get(f"{BASE}/api/auth/me", headers=h(kitchen)).json()
check("kitchen bound to crew A", me["crew_id"] == crew_a, str(me))

print("== admin permission guard ==")
guard = requests.post(f"{BASE}/api/admin/plate-types", json={"name":"x","code":"x"}, headers=h(kitchen))
check("kitchen cannot access admin -> 403", guard.status_code == 403, guard.text)

print("== kitchen batch flow (happy path) ==")
# batch number must match rule ^[A-Z]{2}-\d{8}-\d{3}$
good = {
    "batch_number":"AA-20260724-001","wash_line_id":wl_id,"plate_type_id":pt_id,"crew_id":crew_a,
    "wash_start_time":"2026-07-24T08:00:00","disinfection_complete_time":"2026-07-24T08:45:00",
    "batch_quantity":100,"breakage_quantity":2,"kitchen_exception_note":None,
}
b = requests.post(f"{BASE}/api/kitchen/batches", json=good, headers=h(kitchen))
check("create batch", b.status_code == 201, b.text)
batch_id = b.json()["id"]
check("initial status cleaning (has wash start, 45min>=30, breakage 2%<5%)",
      b.json()["status"] == "cleaning", b.json()["status"])

# bad batch number
badnum = dict(good); badnum["batch_number"]="bad"
bn = requests.post(f"{BASE}/api/kitchen/batches", json=badnum, headers=h(kitchen))
check("bad batch number -> 422", bn.status_code == 422, bn.text)

# duplicate (same wash line + batch number)
dupb = requests.post(f"{BASE}/api/kitchen/batches", json=good, headers=h(kitchen))
check("duplicate batch on same wash line -> 409", dupb.status_code == 409, dupb.text)

# crew scope: kitchen cannot create for crew_b
cross = dict(good); cross["batch_number"]="AA-20260724-002"; cross["crew_id"]=crew_b
cx = requests.post(f"{BASE}/api/kitchen/batches", json=cross, headers=h(kitchen))
check("kitchen create for other crew -> 403", cx.status_code == 403, cx.text)

# submit
sub = requests.post(f"{BASE}/api/kitchen/batches/{batch_id}/submit", headers=h(kitchen))
check("submit batch -> pending_inspection", sub.status_code==200 and sub.json()["status"]=="pending_inspection", sub.text)

print("== inspector flow ==")
pend = requests.get(f"{BASE}/api/inspector/pending", headers=h(inspector)).json()
check("batch in pending list", any(x["id"]==batch_id for x in pend), str(len(pend)))

# insufficient inspection quantity (min 10% of 100 = 10)
low = requests.post(f"{BASE}/api/inspector/batches/{batch_id}/inspect",
    json={"inspection_quantity":5,"cleanliness_result":"pass","breakage_recheck_quantity":2,"released":True},
    headers=h(inspector))
check("inspection qty too low -> 422", low.status_code == 422, low.text)

# proper pass + release
insp = requests.post(f"{BASE}/api/inspector/batches/{batch_id}/inspect",
    json={"inspection_quantity":15,"cleanliness_result":"pass","breakage_recheck_quantity":2,"released":True,"handling_opinion":"合格放行"},
    headers=h(inspector))
check("inspect+release -> releasable", insp.status_code==200 and insp.json()["status"]=="releasable", insp.text)
check("released flag true", insp.json()["released"] is True)

print("== anomaly: insufficient disinfection (severe, blocks release) ==")
b2 = requests.post(f"{BASE}/api/kitchen/batches", json={
    "batch_number":"AA-20260724-010","wash_line_id":wl_id,"plate_type_id":pt_id,"crew_id":crew_a,
    "wash_start_time":"2026-07-24T09:00:00","disinfection_complete_time":"2026-07-24T09:10:00",  # 10 min < 30
    "batch_quantity":50,"breakage_quantity":0}, headers=h(kitchen))
b2_id = b2.json()["id"]
check("severe disinfection -> exception_hold on create", b2.json()["status"]=="exception_hold", b2.json()["status"])
check("problem insufficient_disinfection detected",
      any(p["problem_type"]=="insufficient_disinfection" for p in b2.json()["problems"]))
# submit still possible, but release must be blocked
requests.post(f"{BASE}/api/kitchen/batches/{b2_id}/submit", headers=h(kitchen))
rel = requests.post(f"{BASE}/api/inspector/batches/{b2_id}/inspect",
    json={"inspection_quantity":10,"cleanliness_result":"pass","breakage_recheck_quantity":0,"released":True},
    headers=h(inspector))
check("release blocked with severe anomaly -> 409", rel.status_code==409, rel.text)

print("== anomaly: high breakage ==")
b3 = requests.post(f"{BASE}/api/kitchen/batches", json={
    "batch_number":"AA-20260724-011","wash_line_id":wl_id,"plate_type_id":pt2_id,"crew_id":crew_a,
    "wash_start_time":"2026-07-24T09:00:00","disinfection_complete_time":"2026-07-24T09:40:00",
    "batch_quantity":100,"breakage_quantity":20}, headers=h(kitchen))  # 20% > 5%
check("high breakage -> exception_hold", b3.json()["status"]=="exception_hold", b3.json()["status"])
check("problem high_breakage detected", any(p["problem_type"]=="high_breakage" for p in b3.json()["problems"]))

print("== inspection failed -> not released, missing/fail conclusion ==")
b4 = requests.post(f"{BASE}/api/kitchen/batches", json={
    "batch_number":"AA-20260724-012","wash_line_id":wl_id,"plate_type_id":pt_id,"crew_id":crew_a,
    "wash_start_time":"2026-07-24T10:00:00","disinfection_complete_time":"2026-07-24T10:40:00",
    "batch_quantity":40,"breakage_quantity":0}, headers=h(kitchen))
b4_id = b4.json()["id"]
requests.post(f"{BASE}/api/kitchen/batches/{b4_id}/submit", headers=h(kitchen))
fail_insp = requests.post(f"{BASE}/api/inspector/batches/{b4_id}/inspect",
    json={"inspection_quantity":10,"cleanliness_result":"fail","breakage_recheck_quantity":0,"released":False,"handling_opinion":"洁净度不合格"},
    headers=h(inspector))
check("fail inspection -> exception_hold", fail_insp.json()["status"]=="exception_hold", fail_insp.text)

print("== suspend / resume (previous_status restore) ==")
susp = requests.post(f"{BASE}/api/admin/batches/{b3_id if False else b3.json()['id']}/suspend", headers=h(admin))
b3_id = b3.json()["id"]
check("suspend -> suspended", susp.status_code==200 and susp.json()["status"]=="suspended", susp.text)
check("previous_status saved", susp.json()["previous_status"]=="exception_hold", susp.text)
res = requests.post(f"{BASE}/api/admin/batches/{b3_id}/resume", headers=h(admin))
check("resume restores anomaly status (not blindly pending_inspection)", res.json()["status"]=="exception_hold", res.text)

print("== queries & filters ==")
qs = requests.get(f"{BASE}/api/batches", params={"status":"exception_hold"}, headers=h(admin)).json()
check("filter by status exception_hold", all(x["status"]=="exception_hold" for x in qs) and len(qs)>=2, str(len(qs)))
qp = requests.get(f"{BASE}/api/batches", params={"problem_type":"high_breakage"}, headers=h(admin)).json()
check("filter by problem_type high_breakage", len(qp)>=1, str(len(qp)))
qwl = requests.get(f"{BASE}/api/batches", params={"wash_line_id":wl_id,"plate_type_id":pt_id}, headers=h(admin)).json()
check("filter by wash line + plate type", all(x["wash_line_id"]==wl_id and x["plate_type_id"]==pt_id for x in qwl))
# kitchen sees only own crew
kq = requests.get(f"{BASE}/api/batches", headers=h(kitchen)).json()
check("kitchen query scoped to own crew", all(x["crew_id"]==crew_a for x in kq))

print("== statistics ==")
rank = requests.get(f"{BASE}/api/stats/anomaly-ranking", headers=h(admin)).json()
check("anomaly ranking returns rows", len(rank)>=1, str(rank))
prate = requests.get(f"{BASE}/api/stats/wash-line-pass-rate", headers=h(admin)).json()
line_stat = next(x for x in prate if x["wash_line_id"]==wl_id)
check("wash line pass rate computed", line_stat["inspected_count"]>=1, str(line_stat))
pdist = requests.get(f"{BASE}/api/stats/plate-type-anomaly", headers=h(admin)).json()
check("plate type anomaly distribution", any(x["anomaly_batch_count"]>=1 for x in pdist), str(pdist))
summ = requests.get(f"{BASE}/api/stats/summary", headers=h(admin)).json()
check("summary status+problem counts", summ["total_batches"]>=4 and "problem_counts" in summ, str(summ))
# consistency: summary exception_hold count matches filter query count (memory bug: counts mismatch)
eh_summary = summ["status_counts"]["exception_hold"]["count"]
eh_query = len(requests.get(f"{BASE}/api/batches", params={"status":"exception_hold"}, headers=h(admin)).json())
check("exception_hold count consistent (summary vs query)", eh_summary == eh_query, f"{eh_summary} vs {eh_query}")

print("== FIX 1: released batch cannot be re-judged ==")
# batch_id was inspected+released earlier (releasable). Try to inspect again.
rejudge = requests.post(f"{BASE}/api/inspector/batches/{batch_id}/inspect",
    json={"inspection_quantity":15,"cleanliness_result":"fail","breakage_recheck_quantity":9,"released":False},
    headers=h(inspector))
check("re-judge released batch -> 409", rejudge.status_code==409, rejudge.text)
still = requests.get(f"{BASE}/api/batches/{batch_id}", headers=h(admin)).json()
check("released batch verdict unchanged", still["released"] is True and still["status"]=="releasable", str(still))

print("== FIX 2: kitchen cannot see other crews' statistics ==")
# create a crew_b kitchen user + a crew_b batch with an anomaly
kb = requests.post(f"{BASE}/api/admin/users",
    json={"username":"kitchenB","password":"kb123456","role":"kitchen","crew_id":crew_b}, headers=h(admin))
check("create crew-B kitchen user", kb.status_code==201, kb.text)
kitchenB = login("kitchenB","kb123456")
bB = requests.post(f"{BASE}/api/kitchen/batches", json={
    "batch_number":"BB-20260724-001","wash_line_id":wl_id,"plate_type_id":pt_id,"crew_id":crew_b,
    "wash_start_time":"2026-07-24T09:00:00","disinfection_complete_time":"2026-07-24T09:05:00",  # 5min severe
    "batch_quantity":30,"breakage_quantity":0}, headers=h(kitchenB))
check("crew-B batch created", bB.status_code==201, bB.text)

# admin summary sees all crews; kitchen A summary excludes crew B
admin_total = requests.get(f"{BASE}/api/stats/summary", headers=h(admin)).json()["total_batches"]
ka_summary = requests.get(f"{BASE}/api/stats/summary", headers=h(kitchen)).json()["total_batches"]
kb_summary = requests.get(f"{BASE}/api/stats/summary", headers=h(kitchenB)).json()["total_batches"]
check("kitchen A summary < admin total (scoped)", ka_summary < admin_total, f"A={ka_summary} admin={admin_total}")
check("kitchen A + B totals == admin total", ka_summary + kb_summary == admin_total,
      f"{ka_summary}+{kb_summary} vs {admin_total}")
# anomaly ranking scoped: kitchen A must not see BB- batch
ka_rank = requests.get(f"{BASE}/api/stats/anomaly-ranking", headers=h(kitchen)).json()
check("kitchen A ranking excludes other crew", all(r["crew_id"]==crew_a for r in ka_rank), str(ka_rank))
# wash-line pass rate scoped: kitchen counts <= admin counts
admin_line = next(x for x in requests.get(f"{BASE}/api/stats/wash-line-pass-rate", headers=h(admin)).json() if x["wash_line_id"]==wl_id)
ka_line = next(x for x in requests.get(f"{BASE}/api/stats/wash-line-pass-rate", headers=h(kitchen)).json() if x["wash_line_id"]==wl_id)
check("kitchen wash-line inspected <= admin", ka_line["inspected_count"] <= admin_line["inspected_count"])

print("== FIX 3: update validates time order ==")
# create a fresh editable (unsubmitted) batch for crew A
edit_b = requests.post(f"{BASE}/api/kitchen/batches", json={
    "batch_number":"AA-20260724-020","wash_line_id":wl_id,"plate_type_id":pt_id,"crew_id":crew_a,
    "wash_start_time":"2026-07-24T11:00:00","disinfection_complete_time":"2026-07-24T11:40:00",
    "batch_quantity":20,"breakage_quantity":0}, headers=h(kitchen))
edit_id = edit_b.json()["id"]
# try to set disinfection time earlier than wash start -> 422
bad_edit = requests.patch(f"{BASE}/api/kitchen/batches/{edit_id}",
    json={"disinfection_complete_time":"2026-07-24T10:00:00"}, headers=h(kitchen))
check("update with disinfection before wash -> 422", bad_edit.status_code==422, bad_edit.text)
# also: move wash_start after disinfection -> 422
bad_edit2 = requests.patch(f"{BASE}/api/kitchen/batches/{edit_id}",
    json={"wash_start_time":"2026-07-24T12:00:00"}, headers=h(kitchen))
check("update wash after disinfection -> 422", bad_edit2.status_code==422, bad_edit2.text)
# valid edit still works
ok_edit = requests.patch(f"{BASE}/api/kitchen/batches/{edit_id}",
    json={"disinfection_complete_time":"2026-07-24T11:50:00"}, headers=h(kitchen))
check("valid time update -> 200", ok_edit.status_code==200, ok_edit.text)

print(f"\n==== RESULT: {ok} passed, {fail} failed ====")
sys.exit(1 if fail else 0)
