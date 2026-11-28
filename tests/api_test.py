"""اختبار الواجهة البرمجية API v1 (على قاعدة بيانات نظيفة، OTP_MODE=off لتسهيل الدخول)."""
import sys, os, re; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import csrf_patch  # noqa
import requests
B = "http://127.0.0.1:5000"; R = []
def ok(c, l): c = bool(c); R.append(c); print(("OK  " if c else "FAIL"), l)

def make_key(admin, user_label):
    page = admin.get(B + "/admin/api-keys").text
    uid = re.search(r'<option value="(\d+)">[^<]*' + re.escape(user_label), page).group(1)
    r = admin.post(B + "/admin/api-keys", data={"action": "create", "user_id": uid, "name": "اختبار " + user_label})
    return re.search(r'value="(bt_[^"]+)"', r.text).group(1)

adm = requests.Session(); adm.post(B + "/login", data={"username": "admin", "password": "123456"})
k_owner, k_client, k_office, k_admin = (make_key(adm, n) for n in ("مالك تجريبي", "عميل تجريبي", "المباركية", "مدير النظام"))
ok(all(k.startswith("bt_") for k in (k_owner, k_client, k_office, k_admin)), "admin creates keys (shown once)")
H = lambda k: {"Authorization": "Bearer " + k}

r = requests.get(B + "/api/v1/me"); ok(r.status_code == 401 and r.json()["error"]["code"] == "missing_api_key", "no key -> 401 JSON")
r = requests.get(B + "/api/v1/me", headers=H("bt_wrong")); ok(r.status_code == 401 and r.json()["error"]["code"] == "invalid_api_key", "bad key -> 401")
r = requests.get(B + "/api/v1/me", headers=H(k_owner)); ok(r.json()["role"] == "owner" and "create" in r.json()["permissions"], "me returns owner + permissions")
r = requests.get(B + "/api/v1/offices?city=شقراء&sort=price", headers=H(k_owner)); d = r.json()["data"]
ok(len(d) > 0 and all(o["city"] == "شقراء" for o in d) and d == sorted(d, key=lambda o: o["price_per_m2"]), "offices filter + sort")

body = {"title": "فيلا عبر API", "req_type": "تصميم هندسي", "city": "شقراء", "area_m2": 600, "budget": 2000000, "contact_phone": "0551234567"}
r = requests.post(B + "/api/v1/requests", json=body, headers={**H(k_owner), "Idempotency-Key": "abc-1"})
ok(r.status_code == 201 and re.match(r"BT-\d{4}-\d{5}$", r.json()["data"]["req_no"]) and r.headers.get("Location"), "create request 201 + Location")
no = r.json()["data"]["req_no"]
r2 = requests.post(B + "/api/v1/requests", json=body, headers={**H(k_owner), "Idempotency-Key": "abc-1"})
ok(r2.status_code == 200 and r2.json().get("replayed") and r2.json()["data"]["req_no"] == no, "same Idempotency-Key -> same request, no duplicate")
r3 = requests.post(B + "/api/v1/requests", json={**body, "title": "مختلف"}, headers={**H(k_owner), "Idempotency-Key": "abc-1"})
ok(r3.status_code == 409 and r3.json()["error"]["code"] == "idempotency_conflict", "same key + different body -> 409")
lst = requests.get(B + "/api/v1/requests", headers=H(k_owner)).json(); ok(lst["total"] == 1, "exactly one request created (no duplicates)")

r = requests.post(B + "/api/v1/requests", json={**body, "area_m2": "abc"}, headers=H(k_owner)); ok(r.status_code == 400 and r.json()["error"]["code"] == "validation_error", "validation error -> 400 JSON (Arabic message)")
r = requests.post(B + "/api/v1/requests", data="not json", headers={**H(k_owner), "Content-Type": "text/plain"}); ok(r.status_code == 400, "non-JSON body -> 400")
r = requests.post(B + "/api/v1/requests", json=body, headers=H(k_office)); ok(r.status_code == 403, "office key cannot create -> 403")

r = requests.get(B + f"/api/v1/requests/{no}", headers=H(k_client)); ok(r.status_code == 404, "other user's request hidden -> 404 (no leak)")
r = requests.get(B + f"/api/v1/requests/{no}", headers=H(k_owner)); d = r.json()["data"]
ok(d["status"] == "جديد" and d["updates"][0]["new_status"] == "جديد", "detail with updates log")
r = requests.get(B + f"/api/v1/requests/{no}/matches", headers=H(k_owner)); m = r.json()["data"]; ok(len(m) == 3 and m[0]["score"] >= m[-1]["score"], "matches: top 3 ranked")

r = requests.post(B + f"/api/v1/requests/{no}/updates", json={"status": "معتمد"}, headers=H(k_owner)); ok(r.status_code == 403, "owner cannot change status -> 403")
r = requests.post(B + f"/api/v1/requests/{no}/updates", json={"office_id": 1}, headers=H(k_owner)); ok(r.status_code == 200 and r.json()["data"]["status"] == "بانتظار المكتب الهندسي", "owner picks office once")
r = requests.post(B + f"/api/v1/requests/{no}/updates", json={"office_id": 2}, headers=H(k_owner)); ok(r.status_code == 403, "owner cannot switch office after assignment")
r = requests.post(B + f"/api/v1/requests/{no}/updates", json={"status": "تم تقديم عرض السعر", "note": "العرض جاهز"}, headers=H(k_office)); ok(r.status_code == 200 and r.json()["data"]["status"] == "تم تقديم عرض السعر", "assigned office updates status")
r = requests.post(B + f"/api/v1/requests/{no}/updates", json={}, headers=H(k_office)); ok(r.status_code == 400 and r.json()["error"]["code"] == "no_change", "empty update -> no_change")
r = requests.post(B + f"/api/v1/requests/{no}/updates", json={"status": "مزيف"}, headers=H(k_admin)); ok(r.status_code == 400, "unknown status -> 400")
d = requests.get(B + f"/api/v1/requests/{no}", headers=H(k_admin)).json()["data"]; ok(len(d["updates"]) == 3, "every API update is logged")
ok(requests.get(B + "/api/v1/nope", headers=H(k_owner)).json()["error"]["code"] == "not_found", "unknown API path -> JSON 404")
ok(requests.post(B + "/api/v1/requests", json=body, headers=H(k_owner)).status_code == 201, "API POST works without CSRF token (header auth)")

page = adm.get(B + "/admin/api-keys").text; kid = re.search(r'name="key_id" value="(\d+)"', page).group(1)
adm.post(B + "/admin/api-keys", data={"action": "revoke", "key_id": kid})
codes = [requests.get(B + "/api/v1/me", headers=H(k)).status_code for k in (k_owner, k_client, k_office, k_admin)]
ok(codes.count(401) == 1, "revoked key stops working, others keep working")
# حد الطلبات: 120 في الدقيقة لكل مفتاح
codes = [requests.get(B + "/api/v1/me", headers=H(k_client)).status_code for _ in range(125)]
ok(429 in codes, f"rate limit 120/min per key (429 at call {codes.index(429) + 1 if 429 in codes else '-'})")
print(f"{sum(R)}/{len(R)} passed")
