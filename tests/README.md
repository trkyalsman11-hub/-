# اختبارات المنصة
تعمل على نسخة محلية بقاعدة بيانات نظيفة (كل ملف يحتاج قاعدة جديدة):

```bash
DB_PATH=/tmp/t.db python app.py &        # في نافذة أو بالخلفية
python tests/e2e_smoke.py               # 32 فحصًا: الأدوار والطلبات والتتبع والصلاحيات
DB_PATH=/tmp/t.db python tests/otp_test.py   # 16 فحصًا لرمز التحقق (على قاعدة نظيفة)
python tests/hardening_test.py          # 19 فحصًا: التحقق من المدخلات وحد المحاولات وCSRF والترويسات
```

الواجهة البرمجية (على قاعدة نظيفة، مع إيقاف رمز التحقق لتسهيل الدخول):
```bash
OTP_MODE=off DB_PATH=/tmp/api.db python app.py &
python tests/api_test.py                # 26 فحصًا للـ API
```
