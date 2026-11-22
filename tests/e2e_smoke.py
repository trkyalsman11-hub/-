import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import csrf_patch
import re, requests
B="http://127.0.0.1:5000"
def S(): return requests.Session()
def chk(r, code=200, has=None, label=""):
    ok = r.status_code==code and (has is None or has in r.text)
    print(("OK  " if ok else "FAIL"), r.status_code, label or r.url, "" if ok else f"(missing: {has})")
    return r
a=S()
for p,h in [("/","من مخطط الأرض"),("/offices","المكاتب الهندسية"),("/offices?city=شقراء&sort=price","شقراء"),("/track","تتبع طلبك"),("/login","أهلًا بعودتك"),("/register?role=office","من أنت في المشروع"),("/nope","غير موجود")]:
    chk(a.get(B+p), 404 if p=="/nope" else 200, h, p)
chk(a.get(B+"/home"), 200, "أهلًا بعودتك", "/home anon -> login")
def login(u,pw="123456"):
    s=S(); r=s.post(B+"/login",data={"username":u,"password":pw})
    m=re.search(r'الرمز هو <b class="mono">(\d{6})',r.text)
    if m: r=s.post(B+"/login/verify",data={"code":m.group(1)})
    chk(r,200,None,f"login {u} (otp={'yes' if m else 'no'})"); return s
o=login("owner")
chk(o.get(B+"/home"),200,"لا توجد طلبات بعد","owner empty home")
chk(o.get(B+"/requests/new"),200,"ما نوع الخدمة","new form")
r=o.post(B+"/requests/new",data={"title":"فيلا سكنية · حي النرجس","req_type":"تصميم هندسي","city":"شقراء","style":"نجدي","area_m2":"600","budget":"3000000","contact_phone":"0551234567","description":"دوران وملحق"})
chk(r,200,"BT-2026-00001","create request")
chk(r,200,"أفضل 3 مكاتب","matches shown")
oid=re.search(r'name="office_id" value="(\d+)"',r.text).group(1)
r=o.post(B+"/requests/BT-2026-00001/update",data={"office_id":oid,"status":"جديد"}); chk(r,200,"بانتظار المكتب الهندسي","owner picks office")
chk(o.get(B+"/home"),200,"BT-2026-00001","owner home lists")
chk(o.get(B+"/dashboard"),403,None,"owner dashboard forbidden")
r=o.post(B+"/requests/BT-2026-00001/update",data={"status":"معتمد"}); chk(r,403,None,"owner can't change status")
# office: is it the assigned office? office user linked to first office
off=login("office"); r=off.get(B+"/home"); print("office sees request:", "BT-2026-00001" in r.text, "(assigned office id", oid, ")")
adm=login("admin")
r=adm.post(B+"/requests/BT-2026-00001/update",data={"status":"تم تقديم عرض السعر","office_id":oid,"note":"العرض جاهز، المدة 45 يوم عمل"}); chk(r,200,"تم التحديث وإشعار المستفيد","admin update")
chk(o.get(B+"/home"),200,"راجع العرض","owner sees quote CTA")
chk(adm.get(B+"/dashboard"),200,"لوحة المؤشرات","admin dashboard")
chk(adm.get(B+"/users"),200,"المستخدمون والصلاحيات","admin users")
chk(adm.get(B+"/home?status=ملغي"),200,"لا توجد طلبات بحالة","filter empty")
dev=login("developer"); chk(dev.get(B+"/home"),200,"الطلبات المفتوحة","developer home")
cl=login("client"); r=cl.get(B+"/requests/BT-2026-00001"); chk(r,404,None,"client can't see owner's request")
chk(a.get(B+"/track",params={"no":"bt-2026-00001","phone4":"4567"}),200,"العرض جاهز","track ok")
chk(a.get(B+"/track",params={"no":"BT-2026-00001","phone4":"0000"}),200,"لم نجد طلبًا","track wrong")
n=S(); r=n.post(B+"/register",data={"role":"office","full_name":"x","phone":"0500000009","username":"newoff","password":"123456"}); chk(r,400,"اختر مكتبك","register office w/o office")
r=n.post(B+"/register",data={"role":"owner","full_name":"تركي","phone":"0500000010","username":"turki","password":"123456"}); chk(r,200,"تم إنشاء الحساب","register owner")
