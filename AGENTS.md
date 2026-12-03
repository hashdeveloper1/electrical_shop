# Electrical Shop (Odoo 20 Standalone RPC) — Project Rules & Agent Guide

This repository is the single source of truth for the standalone **Electrical Shop (`x_es_*`)** system deployed to **Odoo 20 Enterprise / Odoo Online**, and serves as the shared workspace across machines and Antigravity sessions.

## 1. Mandatory Cross-Device Sync Protocol

1. **At the start of every session:**
   - Check `git status` and run `git pull` (if working tree is clean) to pull the latest state from `origin/main`.
   - Read `.agents/SYNC_STATE.md` immediately to see what is currently live and verified on Odoo Online, what demo/test accounts exist, and what roadmap items are next.
2. **Before deploying to Odoo Online:**
   - Always compile-check and run the full unit test suite first:
     ```bash
     python3 -m py_compile deploy_electrical_shop_rpc.py seed_electrical_shop_demo.py test_deploy_electrical_shop_rpc.py
     python3 -m unittest test_deploy_electrical_shop_rpc.py -v
     ```
3. **After settling & verifying any change on Odoo Online:**
   - Update `.agents/SYNC_STATE.md` (live baseline, verification summary, roadmap status, and handoff log).
   - Ensure unit tests cover any new models, views, QWeb rules, or invariants and pass 100%.
   - Stage, commit, and push to `origin/main` so other devices immediately see the settled state.

## 2. Security & Credentials

- **NEVER** hardcode or commit real admin passwords (`ODOO_PASSWORD`), API keys (`ODOO_API_KEY`), session cookies, or `.env` files.
- Always pass credentials via environment variables at runtime:
  ```bash
  export ODOO_URL="https://edu-hashtech.odoo.com"
  export ODOO_USERNAME="admin_email"
  export ODOO_PASSWORD="admin_password"
  # Or on Custom plans with External API keys:
  export ODOO_API_KEY="your_api_key"
  ```
- Note: `seed_electrical_shop_demo.py` creates synthetic demo users (e.g., `cashier1@gmail.com`) with a throwaway demo password for testing UI isolation on the sandbox/education DB only. Never put real admin credentials in code or docs.

## 3. Repository Architecture

- `deploy_electrical_shop_rpc.py`: Pure Python 3 standard-library deployer (zero third-party dependencies). Builds and maintains the entire standalone `x_es_*` system on Odoo 20 Enterprise without requiring standard Sales, Inventory, Purchase, POS, or Invoicing apps.
  - Supports `--protocol auto|json2|web|jsonrpc|xmlrpc` (use `--protocol web` for educational/trial Odoo Online instances such as `https://edu-hashtech.odoo.com`).
  - Key flags: `--check`, `--verify-only`, `--reports-only`, `--menus-and-security-only`, `--dashboard-only`, `--single-root`, `--no-hide-other-menus`, `--cleanup --yes`.
  - Current baseline: 16 `x_es_*` models (Arabic display names, including `x_es_product_category` & `x_es_product_brand`), 5 sequences, 32 ACLs (`x_es_stock_line` read-only for Cashier), 35 defaults (including company currency `x_currency_id`, `x_es_product.x_min_qty=3.0`, and `x_es_sale_line.x_unit_cost=0.0`), 16 button server actions, 41 automations, 36 Odoo 20 XML views (including Sale/Purchase `kanban` with `progressbar` + `pivot` + `graph`, Product `<searchpanel>`, `x_es_location.search`, manager-only frozen profit fields `x_unit_cost`/`x_profit`/`x_total_profit`/`x_profit_margin`, and per-product reorder threshold `x_min_qty`/`x_is_low_stock`), 15 window actions, 1 OWL 3 Client Action (`x_es_executive_dashboard` with Receivables Aging, Net Cash Flow, Payment Health, Suggested Purchase Orders, server-side `toOdooUtc` date filtering, and multi-currency guard), 23 menus, 3 QWeb reports + 2 custom paperformats, 2 Clean UI QWeb extensions, 4 operational Arabic root apps (`نقطة البيع`, `المخزون`, `المشتريات`, `جهات الاتصال`) + 1 manager-only Executive Dashboard root app (`لوحة التحكم`).
- `es_dashboard_assets.py`: Pure stdlib asset module generating the 128×128 PNG dashboard app icon, strictly scoped `.es-dash-host` dark/light Control Hub CSS, and Odoo 20 OWL 3 Client Action JS (`x_es_executive_dashboard`) stored in `ir.attachment` via `raw` + `mimetype`.
- `seed_electrical_shop_demo.py`: Safely wipes `x_es_*` transactional/master data and seeds realistic Arabic demo records + 400×400 Pillow-rendered product images by executing the live Odoo 20 actions/automations.
- `test_deploy_electrical_shop_rpc.py`: Offline test suite using `MockOdoo20Client` that validates URL normalization, Odoo 20 XML/QWeb rules, `safe_eval` AST constraints, full deployment, idempotency (zero duplicate rows on re-deploy), partial deploy (`--menus-and-security-only`), and clean `--cleanup`.
- `DEPLOY_RPC_README.md`: Arabic operational runbook for deploying and verifying the system.
- `.agents/SYNC_STATE.md`: Living shared handoff log of what is currently live on Odoo Online and what is planned next.
- `electrical_shop/`: Original custom Odoo addon source (including app icons under `electrical_shop/static/description/` used by `deploy_electrical_shop_rpc.py`).

## 4. Strict Odoo 20 & wkhtmltopdf Invariants

All changes to `deploy_electrical_shop_rpc.py` MUST obey these rules (enforced by `test_deploy_electrical_shop_rpc.py`):

- **Views XML (Odoo 20):**
  - NEVER use `<tree>` / `</tree>` (use `<list>`).
  - NEVER use `attrs=` (use inline `invisible="..."`, `readonly="..."`, `required="..."`).
  - NEVER use `oe_chatter` (use `<chatter/>`), `kanban-box` (use `<t t-name="card">`), or `kanban_image`.
  - Search views MUST NOT contain `<group string=...>` or `expand=`.
  - Every view XML must parse cleanly with `xml.etree.ElementTree.fromstring`.
  - NEVER duplicate top-level `<field>` tags inside the same `<form>` view; use native FontAwesome `icon="fa-..."` on buttons (never Unicode emojis); declare `x_currency_id` (`column_invisible="1"` in `<list>`, `invisible="1"` in `<form>`) whenever `widget="monetary"` is used.
  - NEVER pass raw HTML tags (`<b>`, `<br/>`) in `message_post(body=...)` strings (Odoo 18–20 escapes plain `str`; use clean `\n` plain text).
- **QWeb Reports & Paperformats (`wkhtmltopdf`):**
  - NEVER use deprecated `t-esc=` (always use `t-out=`).
  - NEVER use `display: flex` in PDF report templates (unsupported/broken in `wkhtmltopdf`; use RTL HTML tables).
  - Always set `disable_shrinking: True` and `dpi: 96` on label (38×25mm) and thermal receipt (80mm) `report.paperformat` records.
  - For multi-label barcode printing, use `page-break-before: always` starting from the 2nd label to avoid trailing blank pages.
- **Clean UI Isolation (`get_clean_ui_extension_views`):**
  - Only inject UI hiding rules on `web.webclient_bootstrap` for non-system users (`not session_info.get('is_system')`). System Administrators (`is_system = True`) must keep full Odoo UI (AI Chat, Discuss, Chatter, Studio, Settings).
  - NEVER touch or suppress `expired_subscription_block_ui` or `db_expiration_tag_backend`.
- **Python `safe_eval` (Computes, Server Actions, Automations):**
  - Compute snippets (`_get_field_compute_code`): NEVER use bare `env[` — always use `self.env[`.
  - Server actions & automations: NO `import` / `from ... import`, NO `ValidationError` (use `UserError`), NO top-level `return` in button server actions.
- **Idempotency:**
  - Every deploy mode (full, `--menus-and-security-only`, `--reports-only`) must be 100% idempotent with zero duplicate records on repeated runs.

## 5. Common Commands

```bash
# 1. Syntax check + unit tests (always run before deploy or commit)
python3 -m py_compile deploy_electrical_shop_rpc.py es_dashboard_assets.py seed_electrical_shop_demo.py test_deploy_electrical_shop_rpc.py
python3 -m unittest test_deploy_electrical_shop_rpc.py -v

# 2. Read-only connection / verification check on Odoo Online
python3 deploy_electrical_shop_rpc.py --url https://edu-hashtech.odoo.com --protocol web --check
python3 deploy_electrical_shop_rpc.py --url https://edu-hashtech.odoo.com --protocol web --verify-only

# 3. Targeted live updates
python3 deploy_electrical_shop_rpc.py --url https://edu-hashtech.odoo.com --protocol web --dashboard-only
python3 deploy_electrical_shop_rpc.py --url https://edu-hashtech.odoo.com --protocol web --reports-only
python3 deploy_electrical_shop_rpc.py --url https://edu-hashtech.odoo.com --protocol web --menus-and-security-only

# 4. Full idempotent deploy
python3 deploy_electrical_shop_rpc.py --url https://edu-hashtech.odoo.com --protocol web
```
