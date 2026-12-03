# Electrical Shop — Shared Sync State & Handoff Log

> **الغرض من هذا الملف:** مساحة عمل وحالة مشتركة بينك وبين Antigravity على جميع أجهزتك عبر GitHub (`hashdeveloper1/electrical_shop`).  
> أي تعديل يستقر ويُختبر على نسخة Odoo Online يُحدَّث هنا ويُرفع مع الكود على `origin/main`.

---

## 1. البيئة الحيّة المستقرة حالياً (Live Odoo Online Baseline)

- **الرابط:** `https://edu-hashtech.odoo.com`
- **بروتوكول الاتصال المستخدم:** `--protocol web` (باستخدام متغيرات البيئة `ODOO_USERNAME` و `ODOO_PASSWORD` — بدون حفظ أي كلمات مرور حقيقية في المستودع)
- **الحالة العامة:** مستقرة وتعمل بالكامل (`[VERIFY] PASSED — missing items: 0`)
- **آخر تحديث للحالة:** 2026-12-03

### المكونات المنشورة والمُعتمدة على Odoo Online

1. **النظام الأساسي المستقل (`x_es_*`):**
   - **16 موديل مستقل (بأسماء عربية في `ir.model`):**
     `x_es_partner`, `x_es_location`, `x_es_product_category`, `x_es_product_brand`, `x_es_product`, `x_es_stock_line`, `x_es_stock_transfer`, `x_es_stock_transfer_line`, `x_es_damaged_item`, `x_es_purchase_order`, `x_es_purchase_line`, `x_es_sale_order`, `x_es_sale_line`, `x_es_payment_wizard`, `x_es_barcode_label_wizard`, `x_es_barcode_label_line`.
   - **5 تسلسلات (Sequences)**، **32 قاعدة صلاحيات (ACLs)** (`x_es_stock_line` قراءة فقط للكاشير)، **35 قيمة افتراضية (Defaults)** (شاملة عملة الشركة `x_currency_id` و`x_min_qty=3.0` و`x_unit_cost=0.0`)، **16 Server Action للأزرار**، **41 قاعدة أتمتة وحماية وتحقق**، **36 شاشة عرض Odoo 20** (شاملة `Kanban` بـ `progressbar`، و`Pivot`، و`Graph`، و`<searchpanel>`، و`x_es_location.search`)، و**15 إجراء نافذة**، و**23 قائمة**، وإجراء عميل **لوحة التحكم التنفيذية** (`x_es_executive_dashboard`).
   - **المرحلة الثانية للربحية والمخزون:** تجميد التكلفة التاريخية والربح الحقيقي (`x_es_sale_line.x_unit_cost` و`x_profit`، و`x_es_sale_order.x_total_profit` و`x_profit_margin` مقصورة للمديرين)، وحد إعادة الطلب لكل صنف (`x_es_product.x_min_qty` افتراضياً `3.0`، و`x_is_low_stock` المخزّن)، مع تعبئة تلقائية متكررة (24 منتجاً و38 سطر بيع مكتمل على `edu-hashtech.odoo.com`).
   - **5 تطبيقات رئيسية مستقلة بأيقوناتها:** `نقطة البيع`، `المخزون`، `المشتريات`، `جهات الاتصال` (للكاشير والمدير) + **`لوحة التحكم`** (مقصورة حصرياً على مدير النظام `group_es_manager`، مع قصر قوائم Odoo الأخرى على `base.group_system` فقط).

2. **المرحلة الأولى المكتملة — Odoo Quality & Stabilization + Odoo 20 Native Polish (مرفوعة ومتحققة حياً):**
   - **منطق العمليات وحالات الفشل:**
     - منع السداد على الفواتير المسودة/الملغاة (في `domain` نافذة الدفع وفي كود `payment_confirm`).
     - تقريب الأرقام العشرية (`round(..., 2)` / هامش `0.005`) في الدفعات وحالة السداد.
     - حمايات `on_create` على سطور البيع والشراء والتحويل بعد التأكيد، وحماية `on_unlink` على التحويل المنفّذ، ومنع الكميات/الأسعار السالبة والرصيد السالب (`x_qty < 0`).
     - قفل تعديل حقول الرأس (العميل/المورد/الموقع/التاريخ) على مستوى السيرفر بعد التأكيد، وتجميع/فحص سطور الشراء مسبقاً قبل تحديث المخزون و`AVCO`.
     - إصلاح رسائل الـ Chatter (نص عربي منسّق بأسطر جديدة وفواصل آلاف بدون وسوم HTML خام) + تعريب أسماء الموديلات الـ 16 في `ir.model`.
   - **الأمان والصلاحيات:**
     - تسجيل XMLIDs قياسية (`x_electrical_shop.group_es_user`، `x_electrical_shop.group_es_manager`).
     - قصر إلغاء فاتورة البيع وإعادتها لمسودة على مدير النظام فقط (`groups="x_electrical_shop.group_es_manager"` + فحص سيرفر).
     - تحويل `x_es_stock_line` لقراءة فقط للكاشير مع `.sudo()` داخل أزرار العمليات المعتمدة فقط.
   - **معايير Odoo 20 في الواجهات والـ Widgets والبنية:**
     - إضافة `x_currency_id` (`res.currency` — عملة الشركة `EGP` id=75 وتعبئتها تلقائياً للسجلات الحالية) + `widget="monetary"` في كل القوائم والنماذج والكروت.
     - ترقية الفئة والماركة إلى موديلين مستقلين (`x_es_product_category` و`x_es_product_brand` — `Many2one`) مع ترحيل تلقائي لـ 24 منتج (8 فئات + 13 ماركة) وإضافة `<searchpanel>` جانبي على المنتجات وقائمتين للإدارة تحت `المخزون > الإعدادات`.
     - إضافة شاشات `Kanban` (أسلوب Odoo 20 `<t t-name="card">` + `<progressbar>` بالألوان + `records_draggable="0"` لمنع تجاوز منطق التأكيد) وشاشات التحليل `Pivot` و`Graph` لفواتير البيع والشراء.
     - عرض جميع الفواتير والتحويلات مرتبة من الأحدث للأقدم افتراضياً، واستبدال إيموجيز الأزرار بأيقونات FontAwesome القياسية، وتوحيد `<notebook>`، وإصلاح تكرار `x_image` في التوالف وتكرار الإجماليات في الفواتير.
     - إضافة `widget="many2one_avatar_user"` للكاشير/المسؤول، `decoration-bf="1"` لأرقام الفواتير، `decoration-muted` للفواتير الملغاة، البحث بالباركود داخل فواتير البيع، `widget="phone"`، `web_ribbon` للأرشيف والملغي، `priority` في Kanban المنتج، `x_es_location.search`، وفلاتر التاريخ (`date="x_date"`) والتجميع بالشهر و`sum=`.

3. **قوالب الطباعة والتقارير (`--reports-only`, `reports: 3`):**
   - **إعدادات الورق (`report.paperformat`):** `disable_shrinking: True` و `dpi: 96` لكل من ليبل الباركود والفاتورة الحرارية، وضبط هوامش `.container / .article / body` لتجنب تصغير `wkhtmltopdf`.
   - **ليبل الباركود 38×25mm:** إطار خارجي أنيق بحواف دائرية، التفاف اسم المنتج العربي على سطرين مع `line-height` مناسب، جدول RTL بديل عن `display: flex` (شارة سعر سوداء بفواصل الآلاف مثل `24,800 ج.م` يميناً + رقم باركود ثابت العرض يساراً مع بديل تلقائي لكود المنتج)، وفصل الصفحات بـ `page-break-before: always` بدءاً من الملصق الثاني (بدون صفحة فارغة زائدة — تم التحقق بصرياً: 1 صفحة لملصق مفرد 108×71 pts، و3 صفحات بالضبط لطباعة 2+1).
   - **الفاتورة الحرارية 80mm:** بدون رموز أو أرقام وهمية، تعرض اسم الفرع (`o.x_selling_location_id.x_name`) وبيانات الشركة، شارة فاتورة بيع ضريبية مبسطة، محاذاة RTL، رأس داكن لجدول الأصناف، صندوق إجماليات مؤطر بفواصل الآلاف، وباركود الفاتورة أسفل الإيصال (تم التحقق بصرياً على `POS-2026-00015`: 1 صفحة 227×842 pts).

3. **عزل واجهة المستخدم العادي (`--menus-and-security-only`, `clean_ui_views: 2`):**
   - عبر `get_clean_ui_extension_views()` و `ensure_clean_ui_views()` على `web.webclient_bootstrap` و `web.login_layout`.
   - **للمستخدم العادي فقط (`not session_info.get('is_system')`):**
     - إزالة عناصر Systray: `ai.systray_action`، `mail.messaging_menu`، `mail.activity_menu`، `discuss.CallMenu`، `PromoteStudioSystrayItem` / `StudioSystrayItem`، `web.debug_mode_menu`، `saas_trial.rolling_release_systray`.
     - تنظيف قائمة المستخدم (User Menu): الإبقاء فقط على التفضيلات (`Preferences`) وتسجيل الخروج (`Log out`).
     - إزالة `mail.ChatHub` العائم وإخفاء الـ Chatter داخل النماذج.
     - تغيير عنوان تبويب المتصفح إلى `معرض الأجهزة الكهربائية` وإخفاء روابط `odoo.com`.
   - **صفحة الدخول (`/web/login`):** إزالة رابط `Powered by Odoo`.
   - **الأدمن (`is_system = True`):** لا تُحقن له أي قواعد إخفاء ويحتفظ بكامل أدوات Odoo.

4. **لوحة التحكم التنفيذية للمديرين (`--dashboard-only` / `es_dashboard_assets.py`):**
   - تطبيق خامس مستقل (`لوحة التحكم` — Client Action `x_es_executive_dashboard` id=303، مرفقات عامة `ir.attachment` بـ `raw` + `mimetype`، وقالب QWeb `x_electrical_shop.webclient_executive_dashboard`).
   - **4 محاور تفاعلية ومؤشرات المرحلة الثانية:** `نظرة تنفيذية`، `المبيعات والعملاء`، `المخزون والحركات`، `المشتريات والموردون` — شاملة **أعمار مستحقات العملاء** (`0–15 يوم` / `16–30 يوم` / `+30 يوم`)، و**صافي السيولة النقدية**، و**شريط صحة التحصيل**، و**صافي الربح الحقيقي المجمّد** (`x_unit_cost` / `x_profit`)، وتنبيهات **حد الطلب المرن** (`x_min_qty` / `x_is_low_stock`) مع جدول **طلبات الشراء المقترحة**، وفلترة `x_date` على الخادم (`toOdooUtc`)، وحارس تعدد العملات.
   - **الأمان:** متاح حصرياً لمدير النظام (`admin@gmail.com` و`manager2@gmail.com`) ومخفي تماماً مع حقول الربح عن الكاشيرين (`cashier1@gmail.com`).

5. **البيانات التجريبية وحسابات الاختبار (`seed_electrical_shop_demo.py`):**
   - بيانات عربية واقعية تشمل الفروع والمخازن و24 منتجاً بصور 400×400 وفواتير شراء وبيع وتحويلات وتوالف.
   - حسابات اختبار تجريبية (لا تُستخدم في الإنتاج): `cashier1@gmail.com`، `cashier2@gmail.com`، `storekeeper@gmail.com`، `manager2@gmail.com`.

---

## 2. خارطة التطويرات القادمة (Approved Backlog)

التطويرات الـ 3 الهيكلية المقترحة والجاهزة للتنفيذ عند الطلب:

- [ ] **1. سجل حركات المخزون (`x_es_stock_move`):** مقترح قيد الدراسة — تتبع كامل لكل حركة دخول/خروج/تحويل/تالف/إلغاء مع الرصيد والمرجع والمستخدم والوقت.
- [ ] **2. سجل المدفوعات والخزينة (`x_es_payment`):** مقترح قيد الدراسة — تسجيل فعلي لكل دفعة بيع/شراء مرتبطة بـ `x_es_payment_wizard` لتقارير الخزينة واليوميات والتحصيل.
- [x] **3. ربط وتنسيق العملة (`x_currency_id` + `widget="monetary"`):** تم التنفيذ والنشر الحي والتعبئة التلقائية على جميع السجلات (2026-12-01).

---

## 3. سجل التسليم والمزامنة بين الأجهزة (Handoff Log)

| التاريخ | الجهاز / المصدر | ما تم إنجازه وتثبيته | التحقق |
| :--- | :--- | :--- | :--- |
| 2026-11-30 | الجهاز الأول (`hash`) | إعادة تصميم ورفع ليبل الباركود 38×25mm والفاتورة الحرارية 80mm (`--reports-only`) | Unit tests 4/4 + معاينة PDF حية |
| 2026-11-30 | الجهاز الأول (`hash`) | تطبيق عزل الواجهة النظيفة للمستخدم العادي + تنظيف `/web/login` (`--menus-and-security-only`) | Unit tests 4/4 + تحقق حي بحساب الكاشير والأدمن |
| 2026-12-01 | الجهاز الثاني (`pc@hash`) | تأسيس مساحة العمل المشتركة (`AGENTS.md`, `.agents/SYNC_STATE.md`, `.gitignore`) وتوحيد مسارات `DEPLOY_RPC_README.md` وتجهيز الرفع لـ GitHub | `py_compile` + `unittest` 4/4 |
| 2026-12-01 | الجهاز الثاني (`pc@hash`) | تنفيذ ونشر المرحلة الأولى (`Odoo Quality & Stabilization`): تحصين المنطق وحالات الفشل، قصر إلغاء البيع للمدير، قفل `x_es_stock_line` للكاشير، إصلاح Chatter، `x_currency_id` + `monetary`، وترقية واجهات Odoo 20 بالكامل | `unittest` 5/5 + `verify_ok: True` + تحقق حي بالأدمن والكاشير |
| 2026-12-01 | الجهاز الثاني (`pc@hash`) | استكمال معايير Odoo 20 Native: جداول الفئات (`8`) والماركات (`13`) بـ `Many2one` + ترحيل 24 منتج + `<searchpanel>` + شاشات `Kanban` (`progressbar`) و`Pivot` و`Graph` للمبيعات والمشتريات + `many2one_avatar_user` والبحث بالباركود | `unittest` 5/5 + `verify_ok: True` + تحقق حي لـ 36 View بالأدمن والكاشير |
| 2026-12-03 | الجهاز الأول (`hash`) | بناء ونشر تطبيق **لوحة التحكم التنفيذية (`لوحة التحكم` / `x_es_executive_dashboard`)** للمديرين فقط عبر `es_dashboard_assets.py` فوق نفس الجداول الحالية دون تعديل Schema (تصميم Control Hub داكن/فاتح + 4 محاور + Chart.js + Drill-down) | `unittest` 5/5 + `node --check` + تحقق حي لـ Admin و`manager2` و`cashier1` + `--verify-only` |
| 2026-12-03 | الجهاز الأول (`hash`) | تنفيذ ونشر **المرحلة الثانية للربحية والمخزون**: تجميد `x_unit_cost` و`x_profit` / `x_total_profit` / `x_profit_margin` (مقصورة للمديرين)، وحد إعادة الطلب `x_min_qty` و`x_is_low_stock`، وتعبئة 24 منتجاً و38 سطر بيع مكتمل، وترقية لوحة التحكم (أعمار الديون Aging، صافي السيولة النقدية، شريط صحة التحصيل، طلبات الشراء المقترحة، فلترة الخادم `toOdooUtc`، وحارس تعدد العملات) | `py_compile` + `unittest` 5/5 + `node --check` + `--verify-only` + تحقق حي لـ 14 فاتورة و24 منتجاً و17 حارساً وحسابات `manager2` و`cashier1` |
