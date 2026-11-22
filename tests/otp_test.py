import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import csrf_patch
import re, requests
B="http://127.0.0.1:5000"; R=[]
def ok(c,label): R.append(c); print(("OK  " if c else "FAIL"), label)
code=lambda t: (re.search(r'الرمز هو <b class="mono">(\d{6})',t) or [None,None])[1]
# 1) الدخول يطلب رمزًا بعد كلمة المرور الصحيحة
s=requests.Session(); r=s.post(B+"/login",data={"username":"owner","password":"123456"})
ok("أدخل رمز التحقق" in r.text and "05•••••0002" in r.text,"login -> OTP page with masked phone")
ok(s.get(B+"/home",allow_redirects=False).status_code==302,"not logged in before OTP")
c=code(r.text)
# 2) رمز خاطئ
r=s.post(B+"/login/verify",data={"code":"000000" if c!="000000" else "111111"}); ok("الرمز غير صحيح" in r.text and "المتبقية: 4" in r.text,"wrong code rejected, attempts counted")
# 3) إعادة الإرسال قبل 60 ثانية ممنوعة
r=s.post(B+"/login/verify",data={"action":"resend"}); ok("انتظر" in r.text,"resend cooldown enforced")
# 4) الرمز الصحيح يدخل
r=s.post(B+"/login/verify",data={"code":c}); ok(r.url.endswith("/home") and "طلباتي" in r.text,"correct code logs in")
# 5) نفس الرمز لا يُستخدم مرتين
s2=requests.Session(); r=s2.post(B+"/login",data={"username":"owner","password":"123456"})
ok("انتظر" in r.text,"second login within 60s blocked by cooldown (no new code spam)")
# 6) كلمة مرور خاطئة لا ترسل رمزًا
s3=requests.Session(); r=s3.post(B+"/login",data={"username":"client","password":"bad"}); ok("غير صحيحة" in r.text and "أدخل رمز" not in r.text,"wrong password -> no OTP")
# 7) 5 محاولات خاطئة تُبطل الرمز
s4=requests.Session(); r=s4.post(B+"/login",data={"username":"client","password":"123456"}); good=code(r.text)
bad="999999" if good!="999999" else "888888"
for i in range(5): r=s4.post(B+"/login/verify",data={"code":bad})
r=s4.post(B+"/login/verify",data={"code":good}); ok("تجاوزت" in r.text or "انتهت" in r.text,"code locked after 5 wrong attempts")
# 8) نسيت كلمة المرور: رد موحّد لمستخدم غير موجود
s5=requests.Session(); r=s5.post(B+"/forgot",data={"ident":"nobody_x"}); ok("إذا كان الحساب موجودًا" in r.text and code(r.text) is None,"unknown user: same message, no code")
r=s5.post(B+"/forgot/verify",data={"code":"123456","password":"abcdef","password2":"abcdef"}); ok("انتهت" in r.text or "غير صحيح" in r.text,"unknown user verify fails")
# 9) نسيت كلمة المرور لمستخدم حقيقي بالجوال
s6=requests.Session(); r=s6.post(B+"/forgot",data={"ident":"0500000003"}); c6=code(r.text); ok(c6 is not None,"reset by phone sends code")
r=s6.post(B+"/forgot/verify",data={"code":c6,"password":"newpass1","password2":"other12"}); ok("غير متطابقتين" in r.text,"password mismatch rejected")
r=s6.post(B+"/forgot/verify",data={"code":c6,"password":"newpass1","password2":"newpass1"}); ok("تم تغيير كلمة المرور" in r.text,"password reset with code")
s7=requests.Session(); r=s7.post(B+"/login",data={"username":"developer","password":"123456"}); ok("غير صحيحة" in r.text,"old password no longer works")
r=s7.post(B+"/login",data={"username":"developer","password":"newpass1"}); ok("أدخل رمز التحقق" in r.text,"new password accepted (-> OTP)")
# 10) لا تخزين للرمز نصًا
import sqlite3,os
con=sqlite3.connect(os.environ["DB_PATH"]); rows=con.execute("SELECT code_hash FROM otp_codes").fetchall(); ok(all(len(h[0])==64 for h in rows) and not any(c==h[0] for h in rows),"codes stored hashed only")
print(f"{sum(R)}/{len(R)} passed")
