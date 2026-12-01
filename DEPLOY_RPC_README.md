# دليل تثبيت تطبيق Electrical Shop المستقل على Odoo 20 عبر RPC / External API

يبني السكريبت `deploy_electrical_shop_rpc.py` نظام **Electrical Shop** كاملاً كنظام مستقل (`x_es_*`) داخل **Odoo 20 Enterprise** بدون الاعتماد على تطبيقات Sales أو Inventory أو Purchase أو Point of Sale أو Invoicing، وباستخدام مكتبات Python 3 القياسية فقط (بدون `pip install`).

---

## طريقتا المصادقة والتشغيل

### الطريقة 1: استخدام API Key (الطريقة الرسمية في Odoo 19/20 — JSON-2 API)
> **ملاحظة:** الوصول إلى External JSON-2 API أو XML-RPC/JSON-RPC يتطلب باقة Odoo Online **Custom** (لا يتوفر على باقات One App Free أو Standard أو بعض قواعد التجربة/التعليم).

1. افتح قاعدة بيانات Odoo وسجّل الدخول كمدير نظام.
2. اضغط على صورة الحساب أعلى اليمين ← **My Profile / Preferences** ← تبويب **Account Security**.
3. اضغط **New API Key**، اكتب اسماً (مثل `Electrical Shop Deployer`) وانسخ المفتاح.
4. شغّل الفحص ثم التثبيت:

```bash
export ODOO_API_KEY="ضع_مفتاح_API_هنا"

# 1) فحص الاتصال وتوافق الحقول بدون تعديل أي بيانات
python3 deploy_electrical_shop_rpc.py \
  --url https://edu-hashtech.odoo.com \
  --check

# 2) بناء التطبيق بالكامل
python3 deploy_electrical_shop_rpc.py \
  --url https://edu-hashtech.odoo.com
```

---

### الطريقة 2: استخدام البريد الإلكتروني وكلمة المرور (`--protocol web`)
مناسبة لقواعد البيانات التعليمية أو التجريبية (مثل `https://edu-hashtech.odoo.com`) عبر جلسة الويب الرسمية `/web/login` + `/web/dataset/call_kw`:

```bash
export ODOO_USERNAME="بريد_تسجيل_الدخول"
export ODOO_PASSWORD="كلمة_المرور"

# 1) فحص الاتصال أولاً
python3 deploy_electrical_shop_rpc.py \
  --url https://edu-hashtech.odoo.com \
  --protocol web \
  --check

# 2) تنفيذ التثبيت الكامل
python3 deploy_electrical_shop_rpc.py \
  --url https://edu-hashtech.odoo.com \
  --protocol web
```

---

## خيارات إضافية مفيدة

- **تقسيم القوائم وعزل الصلاحيات (الإعداد الافتراضي)**:
  ينشئ السكريبت افتراضياً **4 تطبيقات مستقلة** بأيقوناتها الأصلية (`نقطة البيع`، `المخزون`، `المشتريات`، `جهات الاتصال`) ويقصر قوائم Odoo الأخرى (`Discuss`، `Apps`، `Settings`، إلخ) على مدير النظام فقط، بحيث لا يرى المستخدم العادي (`مستخدم / كاشير`) إلا هذه التطبيقات الأربعة.
- **تحديث القوائم والصلاحيات وعزل الواجهة النظيفة للمستخدم العادي فقط (`--menus-and-security-only`)**:
  ```bash
  python3 deploy_electrical_shop_rpc.py --url https://edu-hashtech.odoo.com --protocol web --menus-and-security-only
  ```
- **تحديث قوالب الطباعة والتقارير وإعدادات الورق فقط (`--reports-only`)**:
  ```bash
  python3 deploy_electrical_shop_rpc.py --url https://edu-hashtech.odoo.com --protocol web --reports-only
  ```
- **تشغيل اختبارات الوحدة المحلية قبل الرفع**:
  ```bash
  python3 -m py_compile deploy_electrical_shop_rpc.py seed_electrical_shop_demo.py test_deploy_electrical_shop_rpc.py
  python3 -m unittest test_deploy_electrical_shop_rpc.py -v
  ```
- **المزامنة المشتركة بين الأجهزة (Antigravity):** راجع `AGENTS.md` (قواعد المشروع والقيود التقنية لـ Odoo 20) و `.agents/SYNC_STATE.md` (الحالة المستقرة الحالية على Odoo Online وسجل التسليم).
- **دمج التطبيقات الأربعة في أيقونة واحدة باسم `Electrical Shop` (`--single-root`)** أو **عدم إخفاء القوائم الأخرى (`--no-hide-other-menus`)**:
  ```bash
  python3 deploy_electrical_shop_rpc.py --url https://edu-hashtech.odoo.com --single-root --no-hide-other-menus
  ```
- **التحقق فقط من اكتمال العناصر المنشأة (`--verify-only`)**:
  ```bash
  python3 deploy_electrical_shop_rpc.py --url https://edu-hashtech.odoo.com --verify-only
  ```
- **إزالة جميع نماذج وعناصر `x_es_*` بالكامل (`--cleanup --yes`)**:
  ```bash
  python3 deploy_electrical_shop_rpc.py --url https://edu-hashtech.odoo.com --cleanup --yes
  ```

---

## التحقق السريع بعد التثبيت داخل واجهة Odoo

1. حدّث المتصفح بالكامل (`Ctrl + Shift + R`).
2. ستظهر لك **4 تطبيقات مستقلة** في الشاشة الرئيسية: **نقطة البيع**، **المخزون**، **المشتريات**، **جهات الاتصال** (المستخدم العادي يراها فقط دون بقية قوائم أودو).
3. اتبع دورة الاختبار الأساسية:
   - **الفروع والمخازن**: أضف فرعاً (مثل `الفرع الرئيسي`) ومخزناً.
   - **المنتجات والأجهزة**: أنشئ منتجاً مع باركود وسعر بيع (الكود `PRD-00001` يُولَّد تلقائياً).
   - **الموردون والمشتريات**: أنشئ مورداً وفاتورة شراء، ثم اضغط **تأكيد الاستلام وتحديث التكلفة (AVCO)** وتحقق من زيادة رصيد المخزن وتحديث `سعر التكلفة`.
   - **نقطة البيع (المبيعات)**: أنشئ عميلاً وفاتورة بيع، امسح الباركود في حقل `مسح الباركود السريع`، اضغط **إتمام البيع وخصم المخزون**، ثم **تسجيل دفعة نقدية** و**طباعة إيصال (80mm)**.
   - **التحويلات والتوالف**: جرّب تحويلاً مخزنياً بين موقعين وتسجيل صنف تالف وخصمه، وجرّب طباعة ملصقات الباركود `38x25mm`.
