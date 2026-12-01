# Electrical Shop — Shared Sync State & Handoff Log

> **الغرض من هذا الملف:** مساحة عمل وحالة مشتركة بينك وبين Antigravity على جميع أجهزتك عبر GitHub (`hashdeveloper1/electrical_shop`).  
> أي تعديل يستقر ويُختبر على نسخة Odoo Online يُحدَّث هنا ويُرفع مع الكود على `origin/main`.

---

## 1. البيئة الحيّة المستقرة حالياً (Live Odoo Online Baseline)

- **الرابط:** `https://edu-hashtech.odoo.com`
- **بروتوكول الاتصال المستخدم:** `--protocol web` (باستخدام متغيرات البيئة `ODOO_USERNAME` و `ODOO_PASSWORD` — بدون حفظ أي كلمات مرور حقيقية في المستودع)
- **الحالة العامة:** مستقرة وتعمل بالكامل (`[VERIFY] PASSED — missing items: 0`)
- **آخر تحديث للحالة:** 2026-12-01

### المكونات المنشورة والمُعتمدة على Odoo Online

1. **النظام الأساسي المستقل (`x_es_*`):**
   - **14 موديل مستقل:**
     `x_es_partner`, `x_es_location`, `x_es_product`, `x_es_stock_line`, `x_es_stock_transfer`, `x_es_stock_transfer_line`, `x_es_damaged_item`, `x_es_purchase_order`, `x_es_purchase_line`, `x_es_sale_order`, `x_es_sale_line`, `x_es_payment_wizard`, `x_es_barcode_label_wizard`, `x_es_barcode_label_line`.
   - **5 تسلسلات (Sequences)**، **28 قاعدة صلاحيات (ACLs)**، **27 قيمة افتراضية (Defaults)**، **16 Server Action للأزرار**، وأتمتة AVCO وخصم/إضافة المخزون.
   - **4 تطبيقات رئيسية مستقلة بأيقوناتها:** `نقطة البيع`، `المخزون`، `المشتريات`، `جهات الاتصال` (مع قصر قوائم Odoo الأخرى على مدير النظام فقط).

2. **قوالب الطباعة والتقارير (`--reports-only`, `reports: 3`):**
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

4. **البيانات التجريبية وحسابات الاختبار (`seed_electrical_shop_demo.py`):**
   - بيانات عربية واقعية تشمل الفروع والمخازن و24 منتجاً بصور 400×400 وفواتير شراء وبيع وتحويلات وتوالف.
   - حسابات اختبار تجريبية (لا تُستخدم في الإنتاج): `cashier1@gmail.com`، `cashier2@gmail.com`، `storekeeper@gmail.com`، `manager2@gmail.com`.

---

## 2. خارطة التطويرات القادمة (Approved Backlog)

التطويرات الـ 3 الهيكلية المقترحة والجاهزة للتنفيذ عند الطلب:

- [ ] **1. سجل حركات المخزون (`x_es_stock_move`):** تتبع كامل لكل حركة دخول/خروج/تحويل/تالف/إلغاء مع الرصيد والمرجع والمستخدم والوقت.
- [ ] **2. سجل المدفوعات والخزينة (`x_es_payment`):** تسجيل فعلي لكل دفعة بيع/شراء مرتبطة بـ `x_es_payment_wizard` لتقارير الخزينة واليوميات والتحصيل.
- [ ] **3. ربط وتنسيق العملة (`x_currency_id`):** دعم `res.currency` وتنسيق المبالغ (`monetary`) بشكل موحد في الواجهات والتقارير.

---

## 3. سجل التسليم والمزامنة بين الأجهزة (Handoff Log)

| التاريخ | الجهاز / المصدر | ما تم إنجازه وتثبيته | التحقق |
| :--- | :--- | :--- | :--- |
| 2026-11-30 | الجهاز الأول (`hash`) | إعادة تصميم ورفع ليبل الباركود 38×25mm والفاتورة الحرارية 80mm (`--reports-only`) | Unit tests 4/4 + معاينة PDF حية |
| 2026-11-30 | الجهاز الأول (`hash`) | تطبيق عزل الواجهة النظيفة للمستخدم العادي + تنظيف `/web/login` (`--menus-and-security-only`) | Unit tests 4/4 + تحقق حي بحساب الكاشير والأدمن |
| 2026-12-01 | الجهاز الثاني (`pc@hash`) | تأسيس مساحة العمل المشتركة (`AGENTS.md`, `.agents/SYNC_STATE.md`, `.gitignore`) وتوحيد مسارات `DEPLOY_RPC_README.md` وتجهيز الرفع لـ GitHub | `py_compile` + `unittest` 4/4 |
