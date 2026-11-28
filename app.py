"""منصة «بناء وتأثيث» — تطبيق الويب (Flask)

تشغيل محلي:
    pip install -r requirements.txt
    python app.py                      # SQLite محلي على http://127.0.0.1:5000

الإنتاج (Render): يقرأ DATABASE_URL ويعمل على PostgreSQL تلقائيًا.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import datetime
from functools import wraps
from zoneinfo import ZoneInfo

from flask import (Flask, g, jsonify, redirect, render_template, request, session,
                   url_for, flash, abort)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import generate_password_hash, check_password_hash

import database
import notifications

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE, "platform.db"))
PRODUCTION = database.IS_PG
TZ = ZoneInfo("Asia/Riyadh")

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.secret_key = os.environ.get("SECRET_KEY") or "dev-only-change-me"
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=PRODUCTION and os.environ.get("INSECURE_COOKIES") != "1")

# ───────────────────────── الأدوار والصلاحيات ─────────────────────────
ROLES = {
    "admin": "مدير النظام",
    "owner": "المالك",
    "developer": "المطور العقاري",
    "office": "المكتب الهندسي",
    "client": "العميل",
}

PERMISSIONS = {
    "admin":     {"view_all", "create", "assign", "update_status", "comment", "manage_users", "dashboard"},
    "owner":     {"create", "comment", "choose_office"},
    "client":    {"create", "comment", "choose_office"},
    "developer": {"update_status", "comment", "assign"},
    "office":    {"update_status", "comment"},
}

STATUSES = ["جديد", "قيد الدراسة", "بانتظار المكتب الهندسي", "تم تقديم عرض السعر",
            "معتمد", "قيد التنفيذ", "مكتمل", "ملغي"]
REQUEST_TYPES = ["تصميم هندسي", "إشراف هندسي", "مقاولات", "تأثيث وديكور", "تطوير عقاري"]
STYLES = ["حديث", "نجدي", "كلاسيكي", "مودرن كلاسيك", "غير محدد"]

# بيانات المكاتب الأولية (تُستخدم إذا لم يوجد ملف data/offices_data.xlsx)
SEED_OFFICES = [
    ("المباركية للاستشارات الهندسية", "0553948576", "الرياض", 320, 5),
    ("مكتب مشعل للخدمات الهندسية", "0546378921", "الرياض", 330, 4.5),
    ("مكتب المنصور للهندسة والعمران", "0546783920", "شقراء", 280, 5),
    ("الفهيد للخدمات الهندسية", "0567384950", "شقراء", 260, 4.3),
    ("الاعمار والبناء للخدمات الهندسية", "0546773645", "الرياض", 400, 4.4),
    ("مشرف المشرف للاشراف الهندسي", "0566477838", "شقراء", 325, 4.2),
    ("ميم صاد للخدمات الهندسية", "0555434367", "الرياض", 380, 4),
    ("حاء قاف للاشراف الهندسي", "0555554637", "الرياض", 450, 3.9),
    ("ميم نون للاشراف الهندسي", "0554433676", "شقراء", 220, 3.7),
    ("الغالية للخدمات الهندسية", "0556789876", "الرياض", 410, 4.8),
]


def actor_role():
    """دور المستخدم الحالي: من مفتاح API (g.api_user) أو من جلسة الموقع."""
    api = g.get("api_user")
    return api["role"] if api else session.get("role")


def actor_id():
    api = g.get("api_user")
    return api["id"] if api else session.get("user_id")


def can(perm):
    return perm in PERMISSIONS.get(actor_role(), set())


def status_class(s):
    if s in ("مكتمل", "معتمد"):
        return "s-done"
    if s == "ملغي":
        return "s-bad"
    if s.startswith("بانتظار") or s.startswith("تم تقديم"):
        return "s-wait"
    return ""


FLOW = STATUSES[:7]  # مراحل مؤشر التقدم (بدون «ملغي»)

# رسمة الدور الثلاثية الأبعاد المناسبة لكل نوع خدمة (templates/illus/*.svg)
ILLUS_BY_TYPE = {"تصميم هندسي": "office", "إشراف هندسي": "office", "مقاولات": "contractor",
                 "تأثيث وديكور": "furnish", "تطوير عقاري": "developer"}


# الصورة الحقيقية المناسبة لكل نوع خدمة (static/img/*.webp)
PHOTO_BY_TYPE = {"تصميم هندسي": "step-office", "إشراف هندسي": "step-site", "مقاولات": "step-site",
                 "تأثيث وديكور": "step-majlis", "تطوير عقاري": "step-site"}
PHOTO_ALT = {"step-office": "مالكة ومهندس يراجعان مخطط فيلا في مكتب هندسي",
             "step-site": "المالكان مع مهندس الموقع أمام بيت تحت الإنشاء",
             "step-majlis": "زوجان يختاران أثاث المجلس",
             "hero-owner-m": "مالك يحمل مفتاح بيته أمام فيلته"}


def status_step(s):
    """رقم المرحلة من 1 إلى 7، و0 للطلب الملغي."""
    return FLOW.index(s) + 1 if s in FLOW else 0


app.jinja_env.globals.update(can=can, ROLES=ROLES, STATUSES=STATUSES, FLOW=FLOW, status_class=status_class,
                             status_step=status_step, ILLUS_BY_TYPE=ILLUS_BY_TYPE,
                             PHOTO_BY_TYPE=PHOTO_BY_TYPE, PHOTO_ALT=PHOTO_ALT)


# ───────────────────────── التحقق من المدخلات ─────────────────────────
class Invalid(Exception):
    """خطأ إدخال يُعرض للمستخدم برسالة عربية بدل إسقاط الصفحة."""


PHONE_RE = re.compile(r"^05\d{8}$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,30}$")


def clean_text(value, label, min_len=0, max_len=200):
    v = " ".join((value or "").split())
    if len(v) < min_len:
        raise Invalid(f"{label} مطلوب" if min_len <= 1 else f"{label} {min_len} أحرف على الأقل")
    if len(v) > max_len:
        raise Invalid(f"{label} أطول من المسموح ({max_len} حرفًا)")
    return v


def clean_number(value, label, lo=0.0, hi=1e10, required=False):
    v = (value or "").strip().replace(",", "")
    if not v:
        if required:
            raise Invalid(f"{label} مطلوب")
        return 0.0
    try:
        n = float(v)
    except ValueError:
        raise Invalid(f"{label} يجب أن يكون رقمًا")
    if n != n or n < lo or n > hi:
        raise Invalid(f"{label} خارج النطاق المسموح")
    return n


def clean_id(value, label):
    try:
        n = int((value or "").strip())
    except ValueError:
        raise Invalid(f"{label} غير صحيح")
    if n <= 0:
        raise Invalid(f"{label} غير صحيح")
    return n


def clean_phone(value, required=True):
    v = "".join(ch for ch in (value or "") if ch.isdigit())
    if not v and not required:
        return ""
    if not PHONE_RE.match(v):
        raise Invalid("رقم الجوال يجب أن يكون 10 أرقام ويبدأ بـ 05")
    return v


# ───────────────────────── حد المحاولات ─────────────────────────
def rate_over(bucket, limit, window):
    """هل تجاوز هذا المفتاح الحد خلال النافذة (بالثواني)؟ لا يسجّل محاولة."""
    t = int(time.time())
    return db().execute("SELECT COUNT(*) FROM rate_hits WHERE bucket=? AND created_at>?",
                        (bucket, t - window)).fetchone()[0] >= limit


def rate_hit(bucket):
    t = int(time.time())
    db().execute("INSERT INTO rate_hits (bucket, created_at) VALUES (?, ?)", (bucket, t))
    if secrets.randbelow(50) == 0:   # تنظيف دوري للسجلات القديمة
        db().execute("DELETE FROM rate_hits WHERE created_at<?", (t - 86400,))
    db().commit()


def rate_limited(bucket, limit, window):
    """يسجّل محاولة ويعيد True إذا كانت فوق الحد. مشترك بين عمّال الخادم لأنه في قاعدة البيانات."""
    if rate_over(bucket, limit, window):
        return True
    rate_hit(bucket)
    return False


def client_ip():
    return request.remote_addr or "?"


# ───────────────────────── حماية النماذج (CSRF) ─────────────────────────
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


app.jinja_env.globals.update(csrf_token=csrf_token)


@app.before_request
def check_csrf():
    if request.method == "POST" and not request.path.startswith("/api/"):
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
        if not sent or not hmac.compare_digest(sent, session.get("csrf", "")):
            abort(400, description="csrf")


@app.after_request
def security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    resp.headers.setdefault("Content-Security-Policy",
                            "default-src 'self'; img-src 'self' data:; "
                            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                            "font-src 'self' https://fonts.gstatic.com; script-src 'self' 'unsafe-inline'; "
                            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    if PRODUCTION:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return resp


# ───────────────────────── قاعدة البيانات ─────────────────────────
def db():
    if "db" not in g:
        g.db = database.Conn(DB_PATH)
    return g.db


@app.teardown_appcontext
def close_db(exc):
    conn = g.pop("db", None)
    if conn:
        if exc:
            conn.rollback()
        conn.close()


def now():
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M")


def init_db():
    conn = database.Conn(DB_PATH)
    conn.executescript(database.SCHEMA)
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM offices").fetchone()[0] == 0:
        xlsx = os.path.join(BASE, "data", "offices_data.xlsx")
        rows = read_offices_xlsx(xlsx) if os.path.exists(xlsx) else SEED_OFFICES
        for r in rows:
            conn.execute("INSERT INTO offices (name,phone,city,price_per_m2,rating) VALUES (?,?,?,?,?)", r)
    if conn.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0] == 0:
        admin_pw = os.environ.get("ADMIN_PASSWORD") or ("" if PRODUCTION else "123456")
        if admin_pw:
            conn.execute(
                "INSERT INTO users (username,password,full_name,role,phone,office_id,created_at) VALUES (?,?,?,?,?,?,?)",
                (os.environ.get("ADMIN_USERNAME", "admin"), generate_password_hash(admin_pw),
                 "مدير النظام", "admin", os.environ.get("ADMIN_PHONE", ""), None, now()))
    # حسابات تجريبية: محليًا دائمًا، وفي الإنتاج فقط إذا DEMO_USERS=1
    if (not PRODUCTION or os.environ.get("DEMO_USERS") == "1") and \
            conn.execute("SELECT COUNT(*) FROM users WHERE username='owner'").fetchone()[0] == 0:
        pw = generate_password_hash("123456")
        first_office = conn.execute("SELECT MIN(id) FROM offices").fetchone()[0]
        for u, n, r, p, o in [
            ("owner", "مالك تجريبي", "owner", "0500000002", None),
            ("developer", "مطور تجريبي", "developer", "0500000003", None),
            ("office", "المباركية للاستشارات الهندسية", "office", "0553948576", first_office),
            ("client", "عميل تجريبي", "client", "0500000005", None),
        ]:
            conn.execute(
                "INSERT INTO users (username,password,full_name,role,phone,office_id,created_at) VALUES (?,?,?,?,?,?,?)",
                (u, pw, n, r, p, o, now()))
    conn.commit()
    conn.close()


def read_offices_xlsx(path):
    """يقرأ المكاتب من Excel: اسم المكتب، رقم التواصل، المدينة، السعر للمتر، التقييم."""
    import openpyxl
    ws = openpyxl.load_workbook(path, data_only=True).active
    out = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[0]:
            continue
        name, phone, city, price, rating = row[:5]
        phone = str(phone or "")
        if phone and not phone.startswith("0"):
            phone = "0" + phone
        out.append((str(name).strip(), phone, str(city).strip(), float(price or 0), float(rating or 0)))
    return out


def next_req_no():
    """رقم طلب تسلسلي بالصيغة BT-2026-00001"""
    year = datetime.now(TZ).year
    prefix = f"BT-{year}-"
    last = db().execute("SELECT req_no FROM requests WHERE req_no LIKE ? ORDER BY id DESC LIMIT 1",
                        (prefix + "%",)).fetchone()
    seq = int(last["req_no"].split("-")[-1]) + 1 if last else 1
    return f"{prefix}{seq:05d}"


# ───────────────────────── محرك الترشيح ─────────────────────────
def match_offices(req, limit=3):
    """المدينة 40% + التقييم 35% + السعر 25%."""
    offices = db().execute("SELECT * FROM offices").fetchall()
    if not offices:
        return []
    prices = [o["price_per_m2"] for o in offices]
    pmin, pmax = min(prices), max(prices)
    results = []
    for o in offices:
        reasons = []
        city_score = 40 if (req["city"] or "").strip() == o["city"] else 10
        if city_score == 40:
            reasons.append(f"في نفس المدينة ({o['city']})")
        rating_score = (o["rating"] / 5) * 35
        if o["rating"] >= 4.5:
            reasons.append(f"تقييم مرتفع {o['rating']} من 5")
        price_score = 25 * (1 - (o["price_per_m2"] - pmin) / (pmax - pmin)) if pmax > pmin else 25
        if price_score >= 15:
            reasons.append(f"سعر تنافسي {o['price_per_m2']:.0f} ريال/م²")
        est = (o["price_per_m2"] * req["area_m2"]) if req["area_m2"] else None
        if est and req["budget"] and est > req["budget"] * 0.1:
            price_score *= 0.7
        results.append({"office": o, "score": round(city_score + rating_score + price_score),
                        "reasons": reasons or ["خيار متوازن"], "estimate": est})
    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:limit]


# ───────────────────────── الإشعارات ─────────────────────────
def notify_requester(req, new_status, note=""):
    """يرسل واتساب/SMS للمستفيد صاحب الطلب ويسجّل النتيجة."""
    phone = req["contact_phone"]
    track = url_for("track", _external=True) + f"?no={req['req_no']}"
    msg = notifications.build_message(req["req_no"], new_status, note, track)
    channel = os.environ.get("NOTIFY_CHANNEL", "whatsapp")
    ok, detail = notifications.send(phone, msg, channel)
    db().execute(
        "INSERT INTO notifications (request_id,phone,channel,message,success,detail,created_at) VALUES (?,?,?,?,?,?,?)",
        (req["id"], phone, channel, msg, int(ok), detail, now()))


# ───────────────────────── المصادقة ─────────────────────────
def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if "user_id" not in session:
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        return f(*a, **kw)
    return wrapper


def require(perm):
    def deco(f):
        @wraps(f)
        def wrapper(*a, **kw):
            if not can(perm):
                abort(403)
            return f(*a, **kw)
        return login_required(wrapper)
    return deco


def current_user():
    if g.get("api_user"):
        return g.api_user
    if "user_id" not in session:
        return None
    if "user" not in g:
        g.user = db().execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    return g.user


app.jinja_env.globals.update(current_user=current_user)


def safe_next(target):
    return target if target and target.startswith("/") and not target.startswith("//") else None


# ───────────────────────── رمز التحقق (OTP) ─────────────────────────
OTP_TTL = 300            # صلاحية الرمز: 5 دقائق
OTP_MAX_ATTEMPTS = 5     # محاولات إدخال لكل رمز
OTP_RESEND_WAIT = 60     # ثوانٍ بين كل إرسال وآخر
OTP_MAX_PER_HOUR = 5     # أقصى عدد رموز في الساعة لكل مستخدم وغرض
OTP_PENDING_TTL = 600    # مهلة إكمال خطوة التحقق بعد كلمة المرور


def otp_provider_live():
    return os.environ.get("NOTIFY_PROVIDER", "console").lower() != "console"


def otp_enabled():
    """OTP_MODE: on | off | auto (الافتراضي).
    في auto يعمل محليًا دائمًا، وفي الإنتاج فقط إذا رُبط مزود رسائل حقيقي — حتى لا يُقفل الدخول على الجميع."""
    mode = os.environ.get("OTP_MODE", "auto").lower()
    if mode in ("on", "off"):
        return mode == "on"
    return otp_provider_live() or not PRODUCTION


def otp_demo():
    """محليًا بلا مزود رسائل: نعرض الرمز على الصفحة للتجربة فقط. لا يحدث في الإنتاج أبدًا."""
    return not PRODUCTION and not otp_provider_live()


def otp_hash(uid, purpose, code):
    return hmac.new(app.secret_key.encode(), f"{uid}:{purpose}:{code}".encode(), hashlib.sha256).hexdigest()


def mask_phone(phone):
    p = (phone or "").strip()
    return f"{p[:2]}•••••{p[-4:]}" if len(p) >= 6 else "الجوال المسجّل"


def otp_issue(user, purpose):
    """ينشئ رمزًا من 6 أرقام ويرسله لجوال المستخدم. يعيد (نجح؟, رسالة الخطأ)."""
    t = int(time.time())
    q = db().execute("SELECT COUNT(*), MAX(created_at) FROM otp_codes WHERE user_id=? AND purpose=? AND created_at>?",
                     (user["id"], purpose, t - 3600)).fetchone()
    count, last = q[0] or 0, q[1] or 0
    if count >= OTP_MAX_PER_HOUR:
        return False, "تجاوزت عدد الرموز المسموح في الساعة. حاول بعد ساعة."
    if last and t - last < OTP_RESEND_WAIT:
        return False, f"انتظر {OTP_RESEND_WAIT - (t - last)} ثانية قبل طلب رمز جديد."
    code = f"{secrets.randbelow(10**6):06d}"
    db().execute("UPDATE otp_codes SET used=1 WHERE user_id=? AND purpose=? AND used=0", (user["id"], purpose))
    db().execute("INSERT INTO otp_codes (user_id,purpose,code_hash,expires_at,attempts,used,created_at) VALUES (?,?,?,?,0,0,?)",
                 (user["id"], purpose, otp_hash(user["id"], purpose, code), t + OTP_TTL, t))
    db().commit()
    # أقل من 70 حرفًا عربيًا = رسالة SMS واحدة (أطول من ذلك تُحسب رسالتين)
    msg = f"رمز التحقق: {code}\nبناء وتأثيث. صالح 5 دقائق، لا تشاركه."
    ok, detail = notifications.send(user["phone"], msg, os.environ.get("OTP_CHANNEL", "sms"))
    if not ok:
        print(f"[OTP] send failed for user {user['id']}: {detail}", flush=True)   # يظهر في Logs على Render
        return False, "تعذّر إرسال الرمز إلى جوالك. حاول لاحقًا أو تواصل مع إدارة المنصة."
    if otp_demo():
        session["otp_demo_code"] = code
    return True, ""


def otp_check(uid, purpose, code):
    """يتحقق من الرمز. يعيد (صحيح؟, رسالة)."""
    row = db().execute("SELECT * FROM otp_codes WHERE user_id=? AND purpose=? AND used=0 ORDER BY id DESC LIMIT 1",
                       (uid, purpose)).fetchone() if uid else None
    if not row or row["expires_at"] < int(time.time()):
        return False, "انتهت صلاحية الرمز أو لا يوجد رمز. اطلب رمزًا جديدًا."
    if row["attempts"] >= OTP_MAX_ATTEMPTS:
        db().execute("UPDATE otp_codes SET used=1 WHERE id=?", (row["id"],)); db().commit()
        return False, "تجاوزت عدد المحاولات. اطلب رمزًا جديدًا."
    if not hmac.compare_digest(row["code_hash"], otp_hash(uid, purpose, (code or "").strip())):
        db().execute("UPDATE otp_codes SET attempts=attempts+1 WHERE id=?", (row["id"],)); db().commit()
        left = OTP_MAX_ATTEMPTS - row["attempts"] - 1
        return False, f"الرمز غير صحيح. المحاولات المتبقية: {left}." if left > 0 else "الرمز غير صحيح. اطلب رمزًا جديدًا."
    db().execute("UPDATE otp_codes SET used=1 WHERE id=?", (row["id"],)); db().commit()
    session.pop("otp_demo_code", None)
    return True, ""


def finish_login(u, nxt=None):
    session.clear()
    session.update(user_id=u["id"], role=u["role"])
    return redirect(safe_next(nxt) or url_for("home"))


app.jinja_env.globals.update(otp_enabled=otp_enabled)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        uname, pw = request.form.get("username", "").strip(), request.form.get("password", "")
        if rate_over(f"login-ip:{client_ip()}", 30, 900) or rate_over(f"login-user:{uname.lower()}", 10, 900):
            flash("محاولات دخول كثيرة. انتظر 15 دقيقة ثم حاول مرة أخرى.", "error")
            return render_template("login.html", demo=not PRODUCTION or os.environ.get("DEMO_USERS") == "1"), 429
        u = db().execute("SELECT * FROM users WHERE username=?", (uname,)).fetchone()
        if u and pw and check_password_hash(u["password"], pw):
            nxt = request.args.get("next")
            if otp_enabled() and (u["phone"] or "").strip():
                session.clear()
                ok, err = otp_issue(u, "login")
                if not ok:
                    flash(err, "error")
                    return render_template("login.html", demo=not PRODUCTION or os.environ.get("DEMO_USERS") == "1")
                session["otp_login"] = {"uid": u["id"], "next": safe_next(nxt), "t": int(time.time())}
                return redirect(url_for("login_verify"))
            resp = finish_login(u, nxt)
            if otp_enabled():
                flash("حسابك بلا رقم جوال، فلم نتمكن من إرسال رمز التحقق. أضف رقمك من إدارة المنصة.", "error")
            return resp
        rate_hit(f"login-ip:{client_ip()}"); rate_hit(f"login-user:{uname.lower()}")   # نحسب المحاولات الفاشلة فقط
        flash("اسم المستخدم أو كلمة المرور غير صحيحة", "error")
    return render_template("login.html", demo=not PRODUCTION or os.environ.get("DEMO_USERS") == "1")


def pending_login_user():
    p = session.get("otp_login")
    if not p or int(time.time()) - p.get("t", 0) > OTP_PENDING_TTL:
        return None, None
    return db().execute("SELECT * FROM users WHERE id=?", (p["uid"],)).fetchone(), p


@app.route("/login/verify", methods=["GET", "POST"])
def login_verify():
    u, p = pending_login_user()
    if not u:
        flash("انتهت مهلة التحقق. سجّل دخولك من جديد.", "error")
        return redirect(url_for("login"))
    if request.method == "POST":
        if request.form.get("action") == "resend":
            ok, err = otp_issue(u, "login")
            flash("أرسلنا رمزًا جديدًا." if ok else err, "ok" if ok else "error")
            return redirect(url_for("login_verify"))
        if rate_limited(f"otp-ip:{client_ip()}", 30, 900):
            flash("محاولات كثيرة. انتظر 15 دقيقة.", "error")
            return redirect(url_for("login"))
        ok, err = otp_check(u["id"], "login", request.form.get("code"))
        if ok:
            return finish_login(u, p.get("next"))
        flash(err, "error")
    return render_template("otp_verify.html", purpose="login", phone=mask_phone(u["phone"]),
                           demo_code=session.get("otp_demo_code") if otp_demo() else None)


@app.route("/forgot", methods=["GET", "POST"])
def forgot():
    """استرجاع كلمة المرور برمز يُرسل للجوال المسجّل. الرد واحد سواء وُجد الحساب أم لا."""
    if not otp_enabled():
        return render_template("forgot.html", disabled=True)
    if request.method == "POST":
        if rate_limited(f"forgot-ip:{client_ip()}", 10, 3600):
            flash("طلبات كثيرة. حاول بعد ساعة.", "error")
            return render_template("forgot.html", disabled=False), 429
        ident = request.form.get("ident", "").strip()
        u = db().execute("SELECT * FROM users WHERE username=?", (ident,)).fetchone()
        if not u and ident:
            rows = db().execute("SELECT * FROM users WHERE phone=?", (ident,)).fetchall()
            u = rows[0] if len(rows) == 1 else None
        session.pop("otp_reset", None)
        if u and (u["phone"] or "").strip():
            ok, err = otp_issue(u, "reset")
            if not ok and "انتظر" in err or not ok and "تجاوزت" in err:
                flash(err, "error")
                return render_template("forgot.html", disabled=False)
        session["otp_reset"] = {"uid": u["id"] if u else None, "t": int(time.time()),
                                "phone": mask_phone(u["phone"]) if u else "الجوال المسجّل"}
        flash("إذا كان الحساب موجودًا فقد أرسلنا رمز التحقق إلى الجوال المسجّل فيه.", "ok")
        return redirect(url_for("forgot_verify"))
    return render_template("forgot.html", disabled=False)


@app.route("/password/change")
@login_required
def change_password():
    """تغيير كلمة المرور من داخل الحساب: نرسل رمزًا لجوال المستخدم ثم ننقله لصفحة الرمز."""
    if not otp_enabled():
        return render_template("forgot.html", disabled=True)
    u = current_user()
    if not (u["phone"] or "").strip():
        flash("لا يوجد رقم جوال في حسابك. تواصل مع إدارة المنصة لإضافته.", "error")
        return redirect(url_for("home"))
    ok, err = otp_issue(u, "reset")
    if not ok:
        flash(err, "error")
        return redirect(url_for("home"))
    session["otp_reset"] = {"uid": u["id"], "t": int(time.time()), "phone": mask_phone(u["phone"])}
    return redirect(url_for("forgot_verify"))


@app.route("/forgot/verify", methods=["GET", "POST"])
def forgot_verify():
    p = session.get("otp_reset")
    if not p or int(time.time()) - p.get("t", 0) > OTP_PENDING_TTL:
        flash("انتهت المهلة. اطلب رمزًا جديدًا.", "error")
        return redirect(url_for("forgot"))
    if request.method == "POST":
        if request.form.get("action") == "resend":
            u = db().execute("SELECT * FROM users WHERE id=?", (p["uid"],)).fetchone() if p["uid"] else None
            ok, err = otp_issue(u, "reset") if u else (True, "")
            flash("إذا كان الحساب موجودًا فقد أرسلنا رمزًا جديدًا." if ok else err, "ok" if ok else "error")
            return redirect(url_for("forgot_verify"))
        pw, pw2 = request.form.get("password", ""), request.form.get("password2", "")
        if len(pw) < 6:
            flash("كلمة المرور 6 أحرف على الأقل.", "error")
        elif pw != pw2:
            flash("كلمتا المرور غير متطابقتين.", "error")
        else:
            ok, err = otp_check(p["uid"], "reset", request.form.get("code"))
            if ok:
                db().execute("UPDATE users SET password=? WHERE id=?", (generate_password_hash(pw), p["uid"]))
                db().commit()
                session.clear()
                flash("تم تغيير كلمة المرور. سجّل دخولك بالكلمة الجديدة.", "ok")
                return redirect(url_for("login"))
            flash(err, "error")
    return render_template("otp_verify.html", purpose="reset", phone=p.get("phone"),
                           demo_code=session.get("otp_demo_code") if otp_demo() else None)


@app.route("/register", methods=["GET", "POST"])
def register():
    offices_list = db().execute("SELECT id, name, city FROM offices ORDER BY name").fetchall()
    if request.method == "POST":
        f = request.form
        try:
            role = f.get("role")
            if role not in ("owner", "client", "developer", "office"):
                raise Invalid("اختر نوع الحساب")
            full_name = clean_text(f.get("full_name"), "الاسم الكامل", 2, 80)
            phone = clean_phone(f.get("phone"))
            username = f.get("username", "").strip()
            if not USERNAME_RE.match(username):
                raise Invalid("اسم المستخدم من 3 إلى 30 حرفًا إنجليزيًا أو أرقامًا (مسموح . _ -)")
            password = f.get("password", "")
            if len(password) < 6 or len(password) > 128:
                raise Invalid("كلمة المرور 6 أحرف على الأقل")
            office_id = None
            if role == "office":
                if not f.get("office_id"):
                    raise Invalid("اختر مكتبك من القائمة")
                office_id = clean_id(f.get("office_id"), "المكتب")
                if not db().execute("SELECT 1 FROM offices WHERE id=?", (office_id,)).fetchone():
                    raise Invalid("المكتب المختار غير موجود")
            if rate_limited(f"register-ip:{client_ip()}", 10, 3600):
                raise Invalid("محاولات تسجيل كثيرة من جهازك. حاول بعد ساعة.")
        except Invalid as e:
            flash(str(e), "error")
            return render_template("register.html", offices=offices_list), 400
        try:
            db().execute(
                "INSERT INTO users (username,password,full_name,role,phone,office_id,created_at) VALUES (?,?,?,?,?,?,?)",
                (username, generate_password_hash(password), full_name, role, phone, office_id, now()))
            db().commit()
            flash("تم إنشاء الحساب، سجّل دخولك", "ok")
            return redirect(url_for("login"))
        except database.IntegrityError:
            db().rollback()
            flash("اسم المستخدم مستخدم مسبقًا، اختر اسمًا آخر", "error")
    return render_template("register.html", offices=offices_list)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# ───────────────────────── الصفحات ─────────────────────────
# ───────────────────────── محركات البحث ─────────────────────────
PUBLIC_PAGES = ["index", "offices", "track", "register"]   # الصفحات التي تظهر في جوجل
PRIVATE_PATHS = ["/home", "/requests/", "/dashboard", "/users", "/logout"]


def site_url():
    """عنوان الموقع الأساسي: SITE_URL إن وُجد، وإلا من الطلب الحالي (ProxyFix يضبط https)."""
    return (os.environ.get("SITE_URL") or request.url_root).rstrip("/")


app.jinja_env.globals.update(site_url=site_url,
                             google_verification=os.environ.get("GOOGLE_SITE_VERIFICATION", ""))


@app.route("/robots.txt")
def robots():
    lines = ["User-agent: *", "Allow: /"] + [f"Disallow: {p}" for p in PRIVATE_PATHS] + \
            ["", f"Sitemap: {site_url()}/sitemap.xml", ""]
    return app.response_class("\n".join(lines), mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap():
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    urls = "".join(
        f"<url><loc>{site_url()}{url_for(ep)}</loc><lastmod>{today}</lastmod>"
        f"<priority>{'1.0' if ep == 'index' else '0.7'}</priority></url>" for ep in PUBLIC_PAGES)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>')
    return app.response_class(xml, mimetype="application/xml")


@app.route("/healthz")
def healthz():
    db().execute("SELECT 1").fetchone()
    return "ok"


@app.route("/")
def index():
    one = lambda q: db().execute(q).fetchone()[0]
    stats = {
        "offices": one("SELECT COUNT(*) FROM offices"),
        "requests": one("SELECT COUNT(*) FROM requests"),
        "active": one("SELECT COUNT(*) FROM requests WHERE status IN ('معتمد','قيد التنفيذ','مكتمل')"),
    }
    top = db().execute("SELECT * FROM offices ORDER BY rating DESC, price_per_m2 ASC LIMIT 3").fetchall()
    # مثال الترشيح يُحسب من بيانات المكاتب الفعلية (لا نسب مخترعة)
    example = {"city": "شقراء", "area_m2": 600, "budget": 0}
    cities = [r[0] for r in db().execute("SELECT DISTINCT city FROM offices ORDER BY city").fetchall()]
    return render_template("index.html", stats=stats, top=top, example=example, example_matches=match_offices(example),
                           types=REQUEST_TYPES, cities=cities)


def visible_requests_query():
    """شرط SQL حسب صلاحية المستخدم — كل دور يرى ما يخصه فقط."""
    role, uid = actor_role(), actor_id()
    if role == "admin":
        return "1=1", ()
    if role in ("owner", "client"):
        return "r.created_by=?", (uid,)
    if role == "developer":
        return "(r.developer_id=? OR r.developer_id IS NULL)", (uid,)
    if role == "office":
        return "r.office_id=?", (current_user()["office_id"],)
    return "1=0", ()


PAGE_SIZE = 30


@app.route("/home")
@login_required
def home():
    where, params = visible_requests_query()
    status = request.args.get("status")
    if status not in STATUSES:
        status = None
    page = max(1, request.args.get("page", 1, type=int) or 1)
    base = f"""FROM requests r LEFT JOIN offices o ON o.id=r.office_id
               LEFT JOIN users u ON u.id=r.created_by WHERE {where}"""
    counts = {r["status"]: r["c"] for r in
              db().execute(f"SELECT r.status AS status, COUNT(*) AS c {base} GROUP BY r.status", params).fetchall()}
    q_params = params + ((status,) if status else ())
    filt = " AND r.status=?" if status else ""
    total = db().execute(f"SELECT COUNT(*) {base}{filt}", q_params).fetchone()[0]
    rows = db().execute(f"SELECT r.*, o.name AS office_name, u.full_name AS owner_name {base}{filt} "
                        f"ORDER BY r.id DESC LIMIT {PAGE_SIZE} OFFSET {(page - 1) * PAGE_SIZE}", q_params).fetchall()
    pages = max(1, -(-total // PAGE_SIZE))
    return render_template("home.html", rows=rows, status=status, counts=counts, total=total, page=page, pages=pages)


def validate_new_request(data, user):
    """يتحقق من بيانات طلب جديد (مشترك بين الموقع والـ API). يرفع Invalid برسالة عربية."""
    req_type = data.get("req_type")
    if req_type not in REQUEST_TYPES:
        raise Invalid("اختر نوع الخدمة من القائمة")
    return {
        "title": clean_text(data.get("title"), "عنوان الطلب", 3, 120),
        "req_type": req_type,
        "style": data.get("style") if data.get("style") in STYLES else "غير محدد",
        "city": clean_text(data.get("city"), "المدينة", 2, 40),
        "area_m2": clean_number(str(data.get("area_m2") or ""), "مساحة الأرض", 0, 1_000_000),
        "budget": clean_number(str(data.get("budget") or ""), "الميزانية", 0, 10_000_000_000),
        "description": clean_text(data.get("description"), "الوصف", 0, 2000),
        "contact_phone": clean_phone(data.get("contact_phone"), required=False) or (user["phone"] or ""),
    }


def create_request(user, v, commit=True):
    """ينشئ الطلب برقم BT-السنة-الرقم، ويسجّل أول تحديث، ويشعر المستفيد. يعيد صف الطلب أو None."""
    req_no = None
    for attempt in range(3):  # حماية من تكرار الرقم عند إرسال طلبين بنفس اللحظة
        candidate = next_req_no()
        try:
            db().execute(
                """INSERT INTO requests (req_no,title,req_type,city,area_m2,budget,style,description,status,
                   created_by,contact_phone,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (candidate, v["title"], v["req_type"], v["city"], v["area_m2"], v["budget"], v["style"],
                 v["description"], STATUSES[0], user["id"], v["contact_phone"], now(), now()))
            req_no = candidate
            break
        except database.IntegrityError:
            db().rollback()
    if not req_no:
        return None
    req = db().execute("SELECT * FROM requests WHERE req_no=?", (req_no,)).fetchone()
    db().execute("INSERT INTO request_updates (request_id,user_id,new_status,note,created_at) VALUES (?,?,?,?,?)",
                 (req["id"], user["id"], STATUSES[0], "تم إنشاء الطلب", now()))
    notify_requester(req, STATUSES[0], "تم استلام طلبك بنجاح")
    if commit:
        db().commit()
    return req


@app.route("/requests/new", methods=["GET", "POST"])
@require("create")
def new_request():
    cities = [r[0] for r in db().execute("SELECT DISTINCT city FROM offices").fetchall()]
    pre = {"type": request.args.get("type") if request.args.get("type") in REQUEST_TYPES else REQUEST_TYPES[0],
           "city": request.args.get("city", "").strip()[:40]}
    if request.method == "POST":
        f = request.form
        user = current_user()
        try:
            v = validate_new_request(f, user)
        except Invalid as e:
            flash(str(e), "error")
            pre = {"type": f.get("req_type") if f.get("req_type") in REQUEST_TYPES else REQUEST_TYPES[0],
                   "city": (f.get("city") or "")[:40]}
            return render_template("new_request.html", types=REQUEST_TYPES, styles=STYLES, cities=cities, pre=pre,
                                   form=f), 400
        req = create_request(user, v)
        if not req:
            flash("تعذّر إنشاء الطلب الآن، حاول مرة أخرى.", "error")
            return render_template("new_request.html", types=REQUEST_TYPES, styles=STYLES, cities=cities, pre=pre,
                                   form=f), 503
        flash(f"تم إنشاء الطلب رقم {req['req_no']}", "ok")
        return redirect(url_for("request_detail", req_no=req["req_no"]))
    return render_template("new_request.html", types=REQUEST_TYPES, styles=STYLES, cities=cities, pre=pre, form={})


def load_visible_request(req_no):
    where, params = visible_requests_query()
    req = db().execute(f"SELECT r.* FROM requests r WHERE r.req_no=? AND {where}", (req_no,) + params).fetchone()
    if not req:
        abort(404)
    return req


@app.route("/requests/<req_no>")
@login_required
def request_detail(req_no):
    req = load_visible_request(req_no)
    updates = db().execute(
        """SELECT ru.*, u.full_name, u.role FROM request_updates ru JOIN users u ON u.id=ru.user_id
           WHERE request_id=? ORDER BY ru.id DESC""", (req["id"],)).fetchall()
    office = db().execute("SELECT * FROM offices WHERE id=?", (req["office_id"],)).fetchone() if req["office_id"] else None
    matches = match_offices(req) if not req["office_id"] else []
    developers = db().execute("SELECT id, full_name FROM users WHERE role='developer'").fetchall()
    offices_list = db().execute("SELECT id, name, city FROM offices ORDER BY name").fetchall()
    notes = db().execute("SELECT * FROM notifications WHERE request_id=? ORDER BY id DESC LIMIT 10",
                         (req["id"],)).fetchall() if can("view_all") else []
    return render_template("request_detail.html", req=req, updates=updates, office=office, matches=matches,
                           developers=developers, offices=offices_list, notes=notes, step=status_step(req["status"]))


@app.route("/requests/<req_no>/update", methods=["POST"])
@login_required
def update_request(req_no):
    req = load_visible_request(req_no)
    f = request.form
    user = current_user()
    new_status = f.get("status") or req["status"]
    note = f.get("note", "").strip()
    office_id, developer_id = req["office_id"], req["developer_id"]

    if new_status != req["status"] and not can("update_status"):
        abort(403)
    if new_status not in STATUSES:
        abort(400)
    try:
        note = clean_text(note, "الملاحظة", 0, 1000)
    except Invalid as e:
        flash(str(e), "error")
        return redirect(url_for("request_detail", req_no=req_no))
    # المالك يختار المكتب مرة واحدة فقط؛ بعد الإسناد يغيّره المدير أو المطور
    may_set_office = can("assign") or (can("choose_office") and not req["office_id"])
    if f.get("office_id") and f.get("office_id") != str(req["office_id"] or "") and not may_set_office:
        flash("تم إسناد الطلب لمكتب. لتغييره تواصل مع إدارة المنصة.", "error")
        return redirect(url_for("request_detail", req_no=req_no))
    if f.get("office_id") and may_set_office:
        try:
            new_office = clean_id(f["office_id"], "المكتب")
        except Invalid as e:
            flash(str(e), "error")
            return redirect(url_for("request_detail", req_no=req_no))
        if new_office != office_id:
            office_id = new_office
            o = db().execute("SELECT name FROM offices WHERE id=?", (office_id,)).fetchone()
            if not o:
                abort(400)
            note = (note + " — " if note else "") + f"تم إسناد الطلب إلى {o['name']}"
            if new_status == STATUSES[0]:
                new_status = "بانتظار المكتب الهندسي"
    if f.get("developer_id") and can("assign"):
        try:
            developer_id = clean_id(f["developer_id"], "المطور")
        except Invalid as e:
            flash(str(e), "error")
            return redirect(url_for("request_detail", req_no=req_no))
        if not db().execute("SELECT 1 FROM users WHERE id=? AND role='developer'", (developer_id,)).fetchone():
            flash("المطور المختار غير موجود", "error")
            return redirect(url_for("request_detail", req_no=req_no))
    if not note and new_status == req["status"] and office_id == req["office_id"] and developer_id == req["developer_id"]:
        flash("لا يوجد تغيير للحفظ", "error")
        return redirect(url_for("request_detail", req_no=req_no))

    db().execute("UPDATE requests SET status=?, office_id=?, developer_id=?, updated_at=? WHERE id=?",
                 (new_status, office_id, developer_id, now(), req["id"]))
    db().execute("INSERT INTO request_updates (request_id,user_id,old_status,new_status,note,created_at) VALUES (?,?,?,?,?,?)",
                 (req["id"], user["id"], req["status"], new_status, note, now()))
    notify_requester(req, new_status, note)   # ← الربط التلقائي مع المستفيد
    db().commit()
    flash("تم التحديث وإشعار المستفيد", "ok")
    return redirect(url_for("request_detail", req_no=req_no))


@app.route("/offices")
def offices():
    city = request.args.get("city", "")
    sort = request.args.get("sort", "rating")
    order = {"rating": "rating DESC", "price": "price_per_m2 ASC"}.get(sort, "rating DESC")
    q, params = "SELECT * FROM offices", ()
    if city:
        q, params = q + " WHERE city=?", (city,)
    rows = db().execute(f"{q} ORDER BY {order}", params).fetchall()
    cities = [r[0] for r in db().execute("SELECT DISTINCT city FROM offices").fetchall()]
    return render_template("offices.html", rows=rows, cities=cities, city=city, sort=sort)


@app.route("/track")
def track():
    """متابعة عامة برقم الطلب + آخر 4 أرقام من الجوال (بدون تسجيل دخول)."""
    no, digits = request.args.get("no", "").strip().upper(), request.args.get("phone4", "").strip()
    req, updates = None, []
    if no and digits:
        if rate_limited(f"track-ip:{client_ip()}", 20, 600) or rate_limited(f"track-no:{no}", 10, 3600):
            flash("محاولات كثيرة. انتظر قليلًا ثم حاول مرة أخرى.", "error")
            return render_template("track.html", req=None, updates=[], no=no, searched=True), 429
        r = db().execute("SELECT * FROM requests WHERE req_no=?", (no,)).fetchone()
        if r and len(digits) == 4 and (r["contact_phone"] or "").endswith(digits):
            req = r
            updates = db().execute(
                "SELECT new_status, note, created_at FROM request_updates WHERE request_id=? ORDER BY id DESC",
                (r["id"],)).fetchall()
        else:
            flash("لم نجد طلبًا بهذا الرقم، أو آخر 4 أرقام من الجوال غير مطابقة", "error")
    return render_template("track.html", req=req, updates=updates, no=no, searched=bool(no and digits))


@app.route("/dashboard")
@require("dashboard")
def dashboard():
    one = lambda q: db().execute(q).fetchone()[0]
    owners = one("SELECT COUNT(*) FROM users WHERE role IN ('owner','client')")
    total = one("SELECT COUNT(*) FROM requests")
    by_status = {r["status"]: r["c"] for r in
                 db().execute("SELECT status, COUNT(*) AS c FROM requests GROUP BY status").fetchall()}
    kpi = {
        "owners": owners, "requests": total,
        "contracts": one("SELECT COUNT(*) FROM requests WHERE status IN ('معتمد','قيد التنفيذ','مكتمل')"),
        "assigned": one("SELECT COUNT(*) FROM requests WHERE office_id IS NOT NULL"),
        "conversion": round(total / owners * 100) if owners else 0,
        "notify_ok": one("SELECT COUNT(*) FROM notifications WHERE success=1"),
        "notify_fail": one("SELECT COUNT(*) FROM notifications WHERE success=0"),
    }
    mx = max([1] + list(by_status.values()))
    return render_template("dashboard.html", kpi=kpi, by_status=by_status, mx=mx)


@app.route("/users")
@require("manage_users")
def users():
    rows = db().execute("""SELECT u.*, o.name AS office_name FROM users u
                           LEFT JOIN offices o ON o.id=u.office_id ORDER BY u.id""").fetchall()
    offices_list = db().execute("SELECT id, name, city FROM offices ORDER BY name").fetchall()
    return render_template("users.html", rows=rows, offices=offices_list)


@app.route("/users/<int:uid>/update", methods=["POST"])
@require("manage_users")
def update_user(uid):
    """تعديل حساب من مدير النظام: الاسم، اسم المستخدم، الجوال، الدور، المكتب، وكلمة مرور جديدة اختيارية."""
    u = db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        abort(404)
    f = request.form
    full_name, username = f.get("full_name", "").strip(), f.get("username", "").strip()
    phone, role, password = f.get("phone", "").strip(), f.get("role", u["role"]), f.get("password", "")
    office_id = None
    if role == "office" and f.get("office_id"):
        try:
            office_id = clean_id(f["office_id"], "المكتب")
        except Invalid:
            office_id = None
    error = None
    if not full_name or not username:
        error = "الاسم واسم المستخدم مطلوبان"
    elif role not in ROLES:
        error = "دور غير معروف"
    elif uid == session["user_id"] and role != u["role"]:
        error = "لا يمكنك تغيير دور حسابك أنت، حتى لا تفقد صلاحية الإدارة"
    elif role == "office" and not office_id:
        error = "حساب المكتب الهندسي يجب أن يرتبط بمكتب من القائمة"
    elif phone and not (len(phone) == 10 and phone.startswith("05") and phone.isdigit()):
        error = "رقم الجوال يجب أن يكون 10 أرقام ويبدأ بـ 05"
    elif password and len(password) < 6:
        error = "كلمة المرور 6 أحرف على الأقل"
    if error:
        flash(error, "error")
        return redirect(url_for("users"))
    try:
        db().execute("UPDATE users SET full_name=?, username=?, phone=?, role=?, office_id=? WHERE id=?",
                     (full_name, username, phone, role, office_id, uid))
        if password:
            db().execute("UPDATE users SET password=? WHERE id=?", (generate_password_hash(password), uid))
        db().commit()
    except database.IntegrityError:
        db().rollback()
        flash("اسم المستخدم مستخدم لحساب آخر", "error")
        return redirect(url_for("users"))
    flash(f"تم تحديث حساب {full_name}", "ok")
    return redirect(url_for("users"))


# ═════════════════════════ واجهة برمجية (API v1) ═════════════════════════
# التوثيق: docs/api.md. المفتاح يعمل بنفس دور صاحبه وصلاحياته في الموقع تمامًا.

API_RATE = (120, 60)          # 120 طلبًا في الدقيقة لكل مفتاح
API_MAX_PER_PAGE = 100


def api_key_hash(key):
    return hashlib.sha256(key.encode()).hexdigest()


def api_error(status, code, message, **extra):
    body = {"error": {"code": code, "message": message, **extra}}
    return jsonify(body), status


def ser_request(r, office_name=None):
    return {
        "req_no": r["req_no"], "title": r["title"], "req_type": r["req_type"], "city": r["city"],
        "area_m2": r["area_m2"], "budget": r["budget"], "style": r["style"], "description": r["description"],
        "status": r["status"], "step": status_step(r["status"]), "steps": len(FLOW),
        "office_id": r["office_id"], "office_name": office_name, "developer_id": r["developer_id"],
        "created_at": r["created_at"], "updated_at": r["updated_at"],
    }


def ser_office(o):
    return {"id": o["id"], "name": o["name"], "city": o["city"], "phone": o["phone"],
            "price_per_m2": o["price_per_m2"], "rating": o["rating"]}


def api_auth(perm=None):
    """يتحقق من مفتاح Authorization: Bearer، ويطبّق الحد والصلاحية، ويضع صاحب المفتاح في g.api_user."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            auth = request.headers.get("Authorization", "")
            key = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            if not key:
                return api_error(401, "missing_api_key", "أرسل المفتاح في الترويسة: Authorization: Bearer <key>")
            row = db().execute(
                """SELECT k.id AS key_id, k.prefix, k.revoked, u.* FROM api_keys k JOIN users u ON u.id=k.user_id
                   WHERE k.key_hash=?""", (api_key_hash(key),)).fetchone()
            if not row or row["revoked"]:
                return api_error(401, "invalid_api_key", "المفتاح غير صحيح أو ملغى")
            g.api_user, g.api_key_id, g.api_key_prefix = row, row["key_id"], row["prefix"]
            if rate_limited(f"api:{row['key_id']}", *API_RATE):
                resp, status = api_error(429, "rate_limited", "تجاوزت 120 طلبًا في الدقيقة")
                resp.headers["Retry-After"] = "60"
                return resp, status
            db().execute("UPDATE api_keys SET last_used_at=? WHERE id=?", (now(), row["key_id"]))
            db().commit()
            if perm and not can(perm):
                return api_error(403, "forbidden", "صلاحيات هذا الحساب لا تسمح بهذه العملية")
            return fn(*a, **kw)
        return wrapper
    return deco


@app.before_request
def api_start_timer():
    if request.path.startswith("/api/"):
        g.api_t0 = time.perf_counter()


@app.after_request
def api_log(resp):
    if request.path.startswith("/api/") and "api_t0" in g:
        ms = (time.perf_counter() - g.api_t0) * 1000
        print(f'[API] key={g.get("api_key_prefix", "-")} {request.method} {request.path} '
              f'status={resp.status_code} ms={ms:.0f}', flush=True)
        resp.headers["Cache-Control"] = "no-store"
    return resp


def api_json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise Invalid("أرسل جسم الطلب بصيغة JSON (Content-Type: application/json)")
    return data


@app.route("/api/v1/me")
@api_auth()
def api_me():
    u = g.api_user
    return jsonify({"id": u["id"], "username": u["username"], "full_name": u["full_name"], "role": u["role"],
                    "role_label": ROLES.get(u["role"]), "office_id": u["office_id"],
                    "permissions": sorted(PERMISSIONS.get(u["role"], set()))})


@app.route("/api/v1/offices")
@api_auth()
def api_offices():
    city = request.args.get("city", "").strip()
    order = {"rating": "rating DESC", "price": "price_per_m2 ASC"}.get(request.args.get("sort", "rating"), "rating DESC")
    q, params = "SELECT * FROM offices", ()
    if city:
        q, params = q + " WHERE city=?", (city,)
    return jsonify({"data": [ser_office(o) for o in db().execute(f"{q} ORDER BY {order}", params).fetchall()]})


@app.route("/api/v1/requests", methods=["GET"])
@api_auth()
def api_requests():
    where, params = visible_requests_query()
    status = request.args.get("status")
    if status and status not in STATUSES:
        return api_error(400, "validation_error", "حالة غير معروفة", allowed=STATUSES)
    page = max(1, request.args.get("page", 1, type=int) or 1)
    per_page = min(API_MAX_PER_PAGE, max(1, request.args.get("per_page", 30, type=int) or 30))
    filt, q_params = (" AND r.status=?", params + (status,)) if status else ("", params)
    base = f"FROM requests r LEFT JOIN offices o ON o.id=r.office_id WHERE {where}{filt}"
    total = db().execute(f"SELECT COUNT(*) {base}", q_params).fetchone()[0]
    rows = db().execute(f"SELECT r.*, o.name AS office_name {base} ORDER BY r.id DESC LIMIT {per_page} "
                        f"OFFSET {(page - 1) * per_page}", q_params).fetchall()
    return jsonify({"data": [ser_request(r, r["office_name"]) for r in rows],
                    "page": page, "per_page": per_page, "total": total})


@app.route("/api/v1/requests", methods=["POST"])
@api_auth("create")
def api_create_request():
    """إنشاء طلب. ترويسة Idempotency-Key اختيارية: إعادة الإرسال بنفس المفتاح تعيد نفس الطلب دون تكرار."""
    try:
        data = api_json_body()
        v = validate_new_request(data, g.api_user)
    except Invalid as e:
        return api_error(400, "validation_error", str(e))
    idem = request.headers.get("Idempotency-Key", "").strip()[:100]
    body_hash = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if idem:
        # نحجز المفتاح أولًا: طلبان متزامنان بنفس المفتاح لا يُنشئان طلبين ولا يُرسلان رسالتين
        try:
            db().execute("INSERT INTO api_idempotency (key_id,idem_key,body_hash,req_no,created_at) VALUES (?,?,?,'',?)",
                         (g.api_key_id, idem, body_hash, int(time.time())))
            db().commit()
        except database.IntegrityError:
            db().rollback()
            prev = db().execute("SELECT * FROM api_idempotency WHERE key_id=? AND idem_key=?",
                                (g.api_key_id, idem)).fetchone()
            if prev["body_hash"] != body_hash:
                return api_error(409, "idempotency_conflict", "استُخدم Idempotency-Key نفسه مع بيانات مختلفة")
            if not prev["req_no"]:
                return api_error(409, "in_progress", "طلب بنفس Idempotency-Key قيد التنفيذ، أعد المحاولة بعد لحظات")
            r = db().execute("SELECT * FROM requests WHERE req_no=?", (prev["req_no"],)).fetchone()
            return jsonify({"data": ser_request(r), "replayed": True}), 200
    req = create_request(g.api_user, v, commit=False)
    if not req:
        db().rollback()
        if idem:   # نحرر المفتاح ليمكن إعادة المحاولة
            db().execute("DELETE FROM api_idempotency WHERE key_id=? AND idem_key=? AND req_no=''", (g.api_key_id, idem))
            db().commit()
        return api_error(503, "try_again", "تعذّر إنشاء الطلب الآن، أعد المحاولة")
    if idem:
        db().execute("UPDATE api_idempotency SET req_no=? WHERE key_id=? AND idem_key=?",
                     (req["req_no"], g.api_key_id, idem))
    db().commit()
    resp = jsonify({"data": ser_request(req)})
    resp.headers["Location"] = url_for("api_request_detail", req_no=req["req_no"])
    return resp, 201


def api_visible_request(req_no):
    where, params = visible_requests_query()
    return db().execute(f"SELECT r.* FROM requests r WHERE r.req_no=? AND {where}", (req_no,) + params).fetchone()


@app.route("/api/v1/requests/<req_no>")
@api_auth()
def api_request_detail(req_no):
    r = api_visible_request(req_no)
    if not r:
        return api_error(404, "not_found", "الطلب غير موجود")
    office = db().execute("SELECT name FROM offices WHERE id=?", (r["office_id"],)).fetchone() if r["office_id"] else None
    updates = db().execute(
        """SELECT ru.old_status, ru.new_status, ru.note, ru.created_at, u.full_name, u.role
           FROM request_updates ru JOIN users u ON u.id=ru.user_id WHERE request_id=? ORDER BY ru.id DESC""",
        (r["id"],)).fetchall()
    out = ser_request(r, office["name"] if office else None)
    out["contact_phone"] = r["contact_phone"]
    out["updates"] = [{"old_status": u["old_status"], "new_status": u["new_status"], "note": u["note"],
                       "by": u["full_name"], "by_role": u["role"], "at": u["created_at"]} for u in updates]
    return jsonify({"data": out})


@app.route("/api/v1/requests/<req_no>/matches")
@api_auth()
def api_request_matches(req_no):
    r = api_visible_request(req_no)
    if not r:
        return api_error(404, "not_found", "الطلب غير موجود")
    if not (can("choose_office") or can("assign")):
        return api_error(403, "forbidden", "صلاحيات هذا الحساب لا تسمح بهذه العملية")
    return jsonify({"data": [{"office": ser_office(m["office"]), "score": m["score"], "reasons": m["reasons"],
                              "estimate": m["estimate"]} for m in match_offices(r)],
                    "weights": {"city": 40, "rating": 35, "price": 25}})


@app.route("/api/v1/requests/<req_no>/updates", methods=["POST"])
@api_auth()
def api_update_request(req_no):
    """تحديث طلب بنفس قواعد الموقع: الحالة، ملاحظة، المكتب، المطور. كل تحديث يُسجَّل ويُشعر المستفيد."""
    r = api_visible_request(req_no)
    if not r:
        return api_error(404, "not_found", "الطلب غير موجود")
    try:
        data = api_json_body()
        note = clean_text(data.get("note"), "الملاحظة", 0, 1000)
        new_status = data.get("status") or r["status"]
        if new_status not in STATUSES:
            raise Invalid("حالة غير معروفة")
        office_id, developer_id = r["office_id"], r["developer_id"]
        if new_status != r["status"] and not can("update_status"):
            return api_error(403, "forbidden", "هذا الحساب لا يملك صلاحية تغيير الحالة")
        if data.get("office_id") is not None and str(data.get("office_id")) != str(r["office_id"] or ""):
            if not (can("assign") or (can("choose_office") and not r["office_id"])):
                return api_error(403, "forbidden", "تم إسناد الطلب لمكتب؛ تغييره من صلاحية الإدارة")
            office_id = clean_id(str(data["office_id"]), "المكتب")
            o = db().execute("SELECT name FROM offices WHERE id=?", (office_id,)).fetchone()
            if not o:
                raise Invalid("المكتب غير موجود")
            note = (note + " — " if note else "") + f"تم إسناد الطلب إلى {o['name']}"
            if new_status == STATUSES[0]:
                new_status = "بانتظار المكتب الهندسي"
        if data.get("developer_id") is not None:
            if not can("assign"):
                return api_error(403, "forbidden", "هذا الحساب لا يملك صلاحية الإسناد")
            developer_id = clean_id(str(data["developer_id"]), "المطور")
            if not db().execute("SELECT 1 FROM users WHERE id=? AND role='developer'", (developer_id,)).fetchone():
                raise Invalid("المطور غير موجود")
    except Invalid as e:
        return api_error(400, "validation_error", str(e))
    if not note and new_status == r["status"] and office_id == r["office_id"] and developer_id == r["developer_id"]:
        return api_error(400, "no_change", "لا يوجد تغيير للحفظ")
    db().execute("UPDATE requests SET status=?, office_id=?, developer_id=?, updated_at=? WHERE id=?",
                 (new_status, office_id, developer_id, now(), r["id"]))
    db().execute("INSERT INTO request_updates (request_id,user_id,old_status,new_status,note,created_at) VALUES (?,?,?,?,?,?)",
                 (r["id"], g.api_user["id"], r["status"], new_status, note, now()))
    notify_requester(r, new_status, note)
    db().commit()
    fresh = api_visible_request(req_no) or db().execute("SELECT * FROM requests WHERE id=?", (r["id"],)).fetchone()
    return jsonify({"data": ser_request(fresh)}), 200


# ───── إدارة المفاتيح (للمدير فقط) ─────
@app.route("/admin/api-keys", methods=["GET", "POST"])
@require("manage_users")
def api_keys_admin():
    new_key = None
    if request.method == "POST":
        action = request.form.get("action")
        if action == "create":
            try:
                uid = clean_id(request.form.get("user_id"), "المستخدم")
                name = clean_text(request.form.get("name"), "اسم المفتاح", 2, 60)
                if not db().execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
                    raise Invalid("المستخدم غير موجود")
            except Invalid as e:
                flash(str(e), "error")
                return redirect(url_for("api_keys_admin"))
            new_key = "bt_" + secrets.token_urlsafe(32)
            db().execute("INSERT INTO api_keys (user_id,name,prefix,key_hash,created_at,revoked) VALUES (?,?,?,?,?,0)",
                         (uid, name, new_key[:10], api_key_hash(new_key), now()))
            db().commit()
        elif action == "revoke":
            try:
                kid = clean_id(request.form.get("key_id"), "المفتاح")
            except Invalid as e:
                flash(str(e), "error")
                return redirect(url_for("api_keys_admin"))
            db().execute("UPDATE api_keys SET revoked=1 WHERE id=?", (kid,))
            db().commit()
            flash("أُلغي المفتاح، ولن يعمل بعد الآن.", "ok")
            return redirect(url_for("api_keys_admin"))
    keys = db().execute("""SELECT k.*, u.full_name, u.username, u.role FROM api_keys k JOIN users u ON u.id=k.user_id
                           ORDER BY k.revoked, k.id DESC""").fetchall()
    users_list = db().execute("SELECT id, full_name, username, role FROM users ORDER BY full_name").fetchall()
    return render_template("api_keys.html", keys=keys, users=users_list, new_key=new_key)


@app.errorhandler(400)
def bad_request(e):
    if request.path.startswith("/api/"):
        return api_error(400, "bad_request", "طلب غير صالح")
    if getattr(e, "description", "") == "csrf":
        return render_template("message.html", title="انتهت صلاحية الصفحة",
                               text="لحمايتك، انتهت صلاحية هذا النموذج. حدّث الصفحة وأعد المحاولة."), 400
    return render_template("message.html", title="طلب غير صالح", text="تعذّر فهم البيانات المرسلة. ارجع وحاول مرة أخرى."), 400


@app.errorhandler(405)
def not_allowed(_):
    if request.path.startswith("/api/"):
        return api_error(405, "method_not_allowed", "هذه الطريقة غير مدعومة لهذا المسار")
    return render_template("message.html", title="غير متاح", text="هذه العملية غير متاحة بهذه الطريقة."), 405


@app.errorhandler(500)
def server_error(_):
    if request.path.startswith("/api/"):
        return api_error(500, "server_error", "حدث خطأ غير متوقع")
    try:
        return render_template("message.html", title="حدث خطأ غير متوقع",
                               text="نعتذر، حدث خلل من جهتنا. حاول مرة أخرى بعد قليل."), 500
    except Exception:
        return "حدث خطأ غير متوقع. حاول مرة أخرى بعد قليل.", 500


@app.errorhandler(403)
def forbidden(_):
    return render_template("message.html", title="غير مصرح", text="ليس لديك صلاحية لهذه الصفحة"), 403


@app.errorhandler(404)
def not_found(_):
    if request.path.startswith("/api/"):
        return api_error(404, "not_found", "المسار غير موجود")
    return render_template("message.html", title="غير موجود", text="الصفحة أو الطلب غير موجود"), 404


init_db()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
