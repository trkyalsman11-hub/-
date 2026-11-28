# الواجهة البرمجية (API v1) — منصة بناء وتأثيث

واجهة JSON تسمح لتطبيق جوال أو نظام آخر بقراءة المكاتب والطلبات، وإنشاء الطلبات وتحديثها، **بنفس قواعد الموقع تمامًا**.

- **العنوان الأساسي:** `https://bina-tatheeth.onrender.com/api/v1`
- **الصيغة:** JSON في الطلب والرد (`Content-Type: application/json`).
- **الصلاحيات:** كل مفتاح يتبع مستخدمًا، ويعمل **بدوره وصلاحياته** في المنصة. مفتاح المالك يرى طلباته فقط، ومفتاح المكتب يرى الطلبات المُسندة لمكتبه فقط، وهكذا.

---

## 1. الحصول على مفتاح
1. ادخل الموقع بحساب **مدير النظام** ← **مفاتيح API** في القائمة.
2. اختر **صاحب المفتاح** (يأخذ صلاحياته) واكتب اسمًا للمفتاح، مثل «تطبيق الجوال».
3. يظهر المفتاح **مرة واحدة فقط** (يبدأ بـ `bt_`). انسخه واحفظه في مكان آمن.
4. لإيقافه: زر **إلغاء** في نفس الصفحة، ويتوقف فورًا.

> المفتاح مثل كلمة المرور: لا تضعه في كود تطبيق جوال يُنشر للعامة، ولا ترسله في محادثة أو بريد. المنصة تحفظه مشفّرًا ولا تستطيع عرضه مرة أخرى.

## 2. المصادقة
أرسل المفتاح في كل طلب:
```
Authorization: Bearer bt_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

## 3. حد الطلبات
**120 طلبًا في الدقيقة لكل مفتاح.** عند التجاوز: `429` مع ترويسة `Retry-After: 60`.

## 4. شكل الأخطاء
كل خطأ يعود بهذا الشكل، ورسالته بالعربية:
```json
{"error": {"code": "validation_error", "message": "مساحة الأرض يجب أن يكون رقمًا"}}
```

| الحالة | `code` | المعنى |
|---|---|---|
| 400 | `validation_error` | بيانات غير صحيحة (الرسالة توضح الحقل) |
| 400 | `no_change` | التحديث لا يغيّر شيئًا |
| 401 | `missing_api_key` / `invalid_api_key` | المفتاح مفقود أو خاطئ أو ملغى |
| 403 | `forbidden` | صلاحيات الحساب لا تسمح |
| 404 | `not_found` | الطلب غير موجود **أو غير مرئي لهذا المفتاح** |
| 409 | `idempotency_conflict` / `in_progress` | تكرار مفتاح منع التكرار (انظر 6) |
| 429 | `rate_limited` | تجاوز 120 طلبًا في الدقيقة |
| 500 | `server_error` | خطأ غير متوقع |

---

## 5. المسارات

### من أنا — `GET /me`
```bash
curl -H "Authorization: Bearer $KEY" https://bina-tatheeth.onrender.com/api/v1/me
```
```json
{"id": 2, "username": "turki", "full_name": "تركي الألمعي", "role": "owner",
 "role_label": "المالك", "office_id": null, "permissions": ["choose_office", "comment", "create"]}
```

### المكاتب — `GET /offices`
معاملات اختيارية: `city` (مثل `الرياض`)، و`sort` = `rating` (الافتراضي) أو `price`.
```bash
curl -H "Authorization: Bearer $KEY" "https://bina-tatheeth.onrender.com/api/v1/offices?city=شقراء&sort=price"
```

### الطلبات — `GET /requests`
يعيد الطلبات المرئية لصاحب المفتاح فقط. معاملات: `status`، و`page` (من 1)، و`per_page` (حتى 100، الافتراضي 30).
```json
{"data": [{"req_no": "BT-2026-00001", "title": "فيلا سكنية", "status": "جديد", "step": 1, "steps": 7, "...": "..."}],
 "page": 1, "per_page": 30, "total": 1}
```

### طلب واحد — `GET /requests/{req_no}`
يعيد الطلب مع **سجل التحديثات** كاملًا (`updates`) وجوال المتابعة.

### إنشاء طلب — `POST /requests`
يحتاج صلاحية الإنشاء (المالك، العميل، المدير).
```bash
curl -X POST https://bina-tatheeth.onrender.com/api/v1/requests \
  -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -H "Idempotency-Key: order-7781" \
  -d '{"title":"فيلا سكنية في النرجس","req_type":"تصميم هندسي","city":"الرياض",
       "area_m2":600,"budget":3000000,"style":"نجدي","contact_phone":"0551234567"}'
```
| الحقل | مطلوب | القيم |
|---|---|---|
| `title` | نعم | 3–120 حرفًا |
| `req_type` | نعم | `تصميم هندسي` · `إشراف هندسي` · `مقاولات` · `تأثيث وديكور` · `تطوير عقاري` |
| `city` | نعم | 2–40 حرفًا |
| `area_m2`, `budget` | لا | أرقام موجبة |
| `style` | لا | `حديث` · `نجدي` · `كلاسيكي` · `مودرن كلاسيك` · `غير محدد` |
| `description` | لا | حتى 2000 حرف |
| `contact_phone` | لا | `05xxxxxxxx` (الافتراضي جوال صاحب الحساب) |

الرد: `201` مع الطلب، وترويسة `Location` لرابطه. يُرسل للمالك إشعار الاستلام كما في الموقع.

### ترشيح المكاتب — `GET /requests/{req_no}/matches`
أفضل 3 مكاتب للطلب مع النسبة والأسباب (المدينة 40%، التقييم 35%، السعر 25%). للمالك والعميل والمدير والمطور.

### تحديث طلب — `POST /requests/{req_no}/updates`
بنفس قواعد الموقع، وكل تحديث يُسجَّل في سجل الطلب ويُشعر المستفيد.
```bash
curl -X POST https://bina-tatheeth.onrender.com/api/v1/requests/BT-2026-00001/updates \
  -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"status":"تم تقديم عرض السعر","note":"العرض 168,000 ريال، 45 يوم عمل"}'
```
| الحقل | من يستطيع |
|---|---|
| `status` | المكتب المُسند، المطور، المدير |
| `note` | كل من يرى الطلب (حتى 1000 حرف) |
| `office_id` | المالك **مرة واحدة** قبل الإسناد؛ بعدها المدير والمطور فقط |
| `developer_id` | المدير والمطور |

الحالات المسموحة: `جديد` · `قيد الدراسة` · `بانتظار المكتب الهندسي` · `تم تقديم عرض السعر` · `معتمد` · `قيد التنفيذ` · `مكتمل` · `ملغي`.

---

## 6. منع التكرار (`Idempotency-Key`)
عند إنشاء طلب أرسل ترويسة `Idempotency-Key` بقيمة فريدة لكل عملية (مثل رقم العملية في تطبيقك). إذا انقطع الاتصال وأعدت الإرسال **بنفس القيمة ونفس البيانات**، تعيد المنصة الطلب نفسه (`"replayed": true`) **ولا تُنشئ طلبًا ثانيًا ولا ترسل رسالة ثانية**. نفس القيمة مع بيانات مختلفة = `409`.

## 7. أمثلة سريعة

**JavaScript**
```js
const res = await fetch("https://bina-tatheeth.onrender.com/api/v1/requests", {
  headers: { Authorization: `Bearer ${KEY}` },
});
const { data } = await res.json();
```

**Python**
```python
import requests
r = requests.post("https://bina-tatheeth.onrender.com/api/v1/requests",
                  headers={"Authorization": f"Bearer {KEY}", "Idempotency-Key": "order-7781"},
                  json={"title": "فيلا سكنية", "req_type": "تصميم هندسي", "city": "الرياض"})
print(r.status_code, r.json())
```

## 8. ملاحظات تشغيلية
- كل طلب API يُسجَّل في سجلات Render بسطر يبدأ بـ `[API]` فيه بادئة المفتاح والمسار والحالة والمدة.
- صفحة «مفاتيح API» تعرض **آخر استخدام** لكل مفتاح؛ ألغِ أي مفتاح لا يُستخدم.
- الموقع المجاني في Render ينام عند الخمول: أول طلب بعد فترة قد يتأخر قرابة دقيقة.
