import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import csrf_patch
import requests, re
B="http://127.0.0.1:5000"; R=[]
def ok(c,l): R.append(c); print(("OK  " if c else "FAIL"), l)
eng=lambda t: "Internal Server Error" in t or "Werkzeug" in t or "Traceback" in t
a=requests.Session()
r=a.post(B+"/register",data={"role":"office","office_id":"x","full_name":"مكتب","phone":"0500000099","username":"off1","password":"123456"}); ok(r.status_code==400 and "المكتب غير صحيح" in r.text and not eng(r.text),"register bad office_id -> Arabic 400, no crash")
r=a.post(B+"/register",data={"role":"owner","full_name":"   ","phone":"abc","username":"u2","password":"1"}); ok(r.status_code==400 and "الاسم الكامل" in r.text,"empty name rejected server-side")
r=a.post(B+"/register",data={"role":"owner","full_name":"سعد","phone":"abc","username":"u2","password":"123456"}); ok("رقم الجوال" in r.text and r.status_code==400,"bad phone rejected")
r=a.post(B+"/register",data={"role":"owner","full_name":"سعد","phone":"0511111111","username":"u2","password":"1"}); ok("كلمة المرور" in r.text and r.status_code==400,"short password rejected")
r=a.post(B+"/register",data={"role":"owner","full_name":"سعد","phone":"0511111111","username":"a b!","password":"123456"}); ok("اسم المستخدم" in r.text and r.status_code==400,"invalid username rejected")
r=a.post(B+"/register",data={"role":"owner","full_name":"سعد","phone":"0511111111","username":"saad","password":"123456"}); ok("تم إنشاء الحساب" in r.text,"valid registration works")
# no CSRF token -> blocked
r=requests.Session().post(B+"/register",data={"role":"owner","full_name":"x","phone":"0511111112","username":"nocsrf","password":"123456"},no_csrf=True); ok(r.status_code==400 and "انتهت صلاحية" in r.text,"POST without CSRF token blocked (Arabic page)")
# owner new request validation
o=requests.Session(); r=o.post(B+"/login",data={"username":"owner","password":"123456"}); c=re.search(r'الرمز هو <b class="mono">(\d{6})',r.text)
if c: o.post(B+"/login/verify",data={"code":c.group(1)})
r=o.post(B+"/requests/new",data={"title":"فيلا","req_type":"تصميم هندسي","city":"الرياض","area_m2":"abc"}); ok(r.status_code==400 and "رقمًا" in r.text and not eng(r.text) and 'value="فيلا"' in r.text,"area='abc' -> Arabic error, form keeps values")
r=o.post(B+"/requests/new",data={"title":"  ","req_type":"نوع مخترع","city":"","area_m2":"-5"}); ok(r.status_code==400,"empty title/fake type/negative area rejected")
r=o.post(B+"/requests/new",data={"title":"فيلا سكنية","req_type":"نوع مخترع","city":"الرياض"}); ok("اختر نوع الخدمة" in r.text,"fake service type rejected")
r=o.post(B+"/requests/new",data={"title":"فيلا سكنية","req_type":"تصميم هندسي","city":"الرياض","area_m2":"600","budget":"1,500,000","contact_phone":"0551234567"}); m=re.search(r"BT-\d{4}-\d{5}",r.text); ok(m is not None,"valid request created (budget with commas accepted)")
no=m.group(0)
r=o.post(B+f"/requests/{no}/update",data={"office_id":"x","status":"جديد"}); ok(r.status_code==200 and "المكتب غير صحيح" in r.text and not eng(r.text),"update bad office_id -> Arabic message, no crash")
r=o.post(B+f"/requests/{no}/update",data={"office_id":"1","status":"جديد"}); ok("بانتظار المكتب" in r.text,"owner picks office once")
r=o.post(B+f"/requests/{no}/update",data={"office_id":"2","status":"بانتظار المكتب الهندسي"}); ok("لتغييره تواصل مع إدارة المنصة" in r.text,"owner cannot switch office after assignment")
# track brute force limited
s=requests.Session(); codes=[s.get(B+"/track",params={"no":no,"phone4":f"{d:04d}"}).status_code for d in range(25)]; ok(429 in codes,f"track guessing blocked after limit (first 429 at try {codes.index(429)+1 if 429 in codes else '-'})")
# login brute force limited
l=requests.Session(); cs=[l.post(B+"/login",data={"username":"client","password":f"bad{i}"}).status_code for i in range(12)]; ok(429 in cs,f"login lockout after failed attempts (429 at try {cs.index(429)+1 if 429 in cs else '-'})")
# headers + og
h=requests.get(B+"/"); ok(h.headers.get("X-Frame-Options")=="DENY" and "frame-ancestors 'none'" in h.headers.get("Content-Security-Policy",""),"security headers present")
ok('og:image' in h.text and requests.get(B+"/static/img/og.jpg").status_code==200,"share preview image present")
# 404/400 Arabic
ok("غير موجود" in requests.get(B+"/nope").text,"404 Arabic")
print(f"{sum(R)}/{len(R)} passed")
