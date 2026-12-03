#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Offline Unit & Integration Test Suite for deploy_electrical_shop_rpc.py
========================================================================
Runs completely offline with a stateful in-memory mock Odoo 20 server.
"""

import ast
import datetime
import re
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

import deploy_electrical_shop_rpc as mod
import es_dashboard_assets as dash_assets


# ---------------------------------------------------------------------------
# Stateful In-Memory Mock Odoo 20 Server
# ---------------------------------------------------------------------------

class MockOdoo20Client:
    """Simulates Odoo 20 Enterprise metadata models and ORM operations in memory."""

    SCHEMAS: Dict[str, Dict[str, Dict[str, Any]]] = {
        "ir.model": {
            "id": {},
            "name": {},
            "model": {},
            "state": {},
            "is_mail_thread": {},
            "is_mail_activity": {},
            "transient": {},
            "order": {},
            "access_ids": {"type": "one2many", "relation": "ir.access"},
        },
        "ir.model.fields": {
            f: {} for f in (
                "id", "model_id", "name", "field_description", "ttype", "state",
                "required", "readonly", "copied", "index", "help", "relation",
                "relation_field", "on_delete", "domain", "depends", "compute",
                "store", "related", "tracking", "size", "selection_ids",
            )
        },
        "ir.model.fields.selection": {f: {} for f in ("id", "field_id", "value", "name", "sequence")},
        "ir.module.category": {f: {} for f in ("id", "name", "description", "sequence")},
        "res.groups.privilege": {f: {} for f in ("id", "name", "category_id", "sequence")},
        "res.groups": {f: {} for f in ("id", "name", "privilege_id", "implied_ids", "user_ids")},
        "ir.access": {f: {} for f in ("id", "name", "model_id", "group_id", "operation", "active")},
        "ir.sequence": {f: {} for f in ("id", "name", "code", "prefix", "padding", "number_next", "number_increment", "company_id")},
        "ir.actions.server": {f: {} for f in ("id", "name", "model_id", "state", "code", "usage", "base_automation_id")},
        "base.automation": {f: {} for f in ("id", "name", "model_id", "trigger", "trigger_field_ids", "filter_domain", "active")},
        "ir.ui.view": {f: {} for f in ("id", "name", "model", "type", "arch", "priority", "active", "key", "inherit_id", "mode")},
        "ir.actions.act_window": {f: {} for f in ("id", "name", "res_model", "view_mode", "target", "domain", "context", "search_view_id", "help")},
        "ir.actions.client": {f: {} for f in ("id", "name", "tag", "target", "params")},
        "ir.actions.report": {f: {} for f in ("id", "name", "model", "report_type", "report_name", "report_file", "print_report_name", "paperformat_id", "binding_model_id", "binding_type")},
        "report.paperformat": {f: {} for f in ("id", "name", "default", "format", "page_height", "page_width", "orientation", "margin_top", "margin_bottom", "margin_left", "margin_right", "header_line", "header_spacing", "disable_shrinking", "dpi")},
        "ir.attachment": {f: {} for f in ("id", "name", "type", "raw", "datas", "mimetype", "public", "res_model", "res_id")},
        "ir.ui.menu": {f: {} for f in ("id", "name", "parent_id", "action", "sequence", "group_ids", "web_icon_data")},
        "ir.model.data": {f: {} for f in ("id", "module", "name", "model", "res_id")},
        "res.users": {f: {} for f in ("id", "name", "login")},
        "res.currency": {f: {} for f in ("id", "name", "symbol")},
        "res.company": {f: {} for f in ("id", "name", "external_report_layout_id", "currency_id")},
        "x_es_partner": {f: {} for f in ("id", "x_name", "x_currency_id")},
        "x_es_product_category": {f: {} for f in ("id", "x_name", "x_active")},
        "x_es_product_brand": {f: {} for f in ("id", "x_name", "x_active")},
        "x_es_product": {f: {} for f in ("id", "x_name", "x_currency_id", "x_category", "x_brand", "x_category_id", "x_brand_id", "x_cost_price", "x_min_qty", "x_is_low_stock")},
        "x_es_purchase_order": {f: {} for f in ("id", "x_name", "x_currency_id")},
        "x_es_sale_order": {f: {} for f in ("id", "x_name", "x_currency_id", "x_state", "x_total_profit", "x_profit_margin")},
        "x_es_sale_line": {f: {} for f in ("id", "x_order_id", "x_product_id", "x_unit_cost", "x_profit")},
    }

    VALID_OPERATIONS = {"crud", "cru", "crd", "cud", "rud", "cr", "cu", "cd", "ru", "rd", "ud", "c", "r", "u", "d"}

    def __init__(self):
        self.protocol = "json2"
        self.uid = 2
        self.db = "mock_odoo20"
        self.user_info = {"id": 2, "name": "Admin", "login": "admin@gmail.com"}
        self._seq = 100
        self.tables: Dict[str, Dict[int, Dict[str, Any]]] = {m: {} for m in self.SCHEMAS}
        self.defaults: Dict[tuple, Any] = {}

        # Pre-seed res.users, base.group_user, base.group_system, and read-only Master Data category
        self.tables["res.users"][2] = {"id": 2, "name": "Admin", "login": "admin@gmail.com"}
        self.tables["res.groups"][1] = {"id": 1, "name": "Internal User", "user_ids": [2]}
        self.tables["res.groups"][5] = {"id": 5, "name": "Role / Administrator", "user_ids": [2]}
        self.tables["ir.module.category"][136] = {"id": 136, "name": "Master Data", "sequence": 10}
        self.tables["ir.model.data"][1] = {
            "id": 1,
            "module": "base",
            "name": "group_user",
            "model": "res.groups",
            "res_id": 1,
        }
        self.tables["ir.model.data"][2] = {
            "id": 2,
            "module": "base",
            "name": "group_system",
            "model": "res.groups",
            "res_id": 5,
        }
        # Pre-seed non-ES root menus + an old 'Electrical Shop' wrapper menu to test migration
        self.tables["ir.ui.menu"][76] = {"id": 76, "name": "Discuss", "parent_id": False, "group_ids": [1]}
        self.tables["ir.ui.menu"][1] = {"id": 1, "name": "Apps", "parent_id": False, "group_ids": [1]}
        self.tables["ir.ui.menu"][9] = {"id": 9, "name": "Settings", "parent_id": False, "group_ids": [5]}
        self.tables["ir.ui.menu"][90] = {"id": 90, "name": "Electrical Shop", "parent_id": False, "group_ids": [1]}
        self.tables["ir.ui.menu"][91] = {"id": 91, "name": "نقطة البيع", "parent_id": 90, "group_ids": [1]}
        self.tables["res.currency"][74] = {"id": 74, "name": "EGP", "symbol": "ج.م"}
        self.tables["res.company"][1] = {"id": 1, "name": "Mock Co", "external_report_layout_id": False, "currency_id": [74, "EGP"]}
        self.tables["ir.ui.view"][210] = {
            "id": 210,
            "name": "external_layout_standard",
            "type": "qweb",
            "key": "web.external_layout_standard",
            "arch": "<t/>",
        }
        self.tables["ir.ui.view"][197] = {
            "id": 197,
            "name": "web.webclient_bootstrap",
            "type": "qweb",
            "key": "web.webclient_bootstrap",
            "arch": "<t/>",
        }
        self.tables["ir.ui.view"][191] = {
            "id": 191,
            "name": "Login Layout",
            "type": "qweb",
            "key": "web.login_layout",
            "arch": "<t/>",
        }

    def _next_id(self) -> int:
        self._seq += 1
        return self._seq

    def connect(self) -> Dict[str, Any]:
        return self.user_info

    def fields_get(self, model: str, allfields: Optional[List[str]] = None) -> Dict[str, Any]:
        schema = self.SCHEMAS.get(model, {})
        if allfields is not None:
            return {k: v for k, v in schema.items() if k in allfields}
        return dict(schema)

    def _match(self, rec: Dict[str, Any], domain: List[Any]) -> bool:
        for cond in domain:
            if not isinstance(cond, (list, tuple)) or len(cond) != 3:
                continue
            field, op, val = cond
            rval = rec.get(field)
            if op == "=":
                if rval != val:
                    return False
            elif op == "!=":
                if rval == val:
                    return False
            elif op == "in":
                if rval not in val:
                    return False
            elif op == "not in":
                if rval in val:
                    return False
        return True

    def search(self, model: str, domain: List[Any], limit: Optional[int] = None, order: Optional[str] = None) -> List[int]:
        ids = [rid for rid, rec in self.tables[model].items() if self._match(rec, domain)]
        if limit is not None:
            ids = ids[:limit]
        return ids

    def search_read(
        self,
        model: str,
        domain: List[Any],
        fields: Optional[List[str]] = None,
        limit: Optional[int] = None,
        order: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        ids = self.search(model, domain, limit=limit, order=order)
        res = []
        for rid in ids:
            rec = dict(self.tables[model][rid])
            if fields is not None:
                rec = {k: rec.get(k) for k in (["id"] + [f for f in fields if f != "id"])}
            res.append(rec)
        return res

    def _apply_commands(self, current: List[int], cmds: List[Any]) -> List[int]:
        out = list(current or [])
        for cmd in cmds:
            if not isinstance(cmd, (list, tuple)):
                continue
            op = cmd[0]
            if op == 4 and cmd[1] not in out:
                out.append(cmd[1])
            elif op == 6:
                out = list(cmd[2])
        return out

    def _validate_model_order(self, model_id: int, order_str: Optional[str]) -> None:
        if not order_str:
            return
        existing_fields = {
            f["name"]
            for f in self.tables["ir.model.fields"].values()
            if f.get("model_id") == model_id and f.get("store", True)
        } | {"id", "create_date", "write_date"}
        for part in order_str.split(","):
            fname = part.strip().split()[0]
            if fname not in existing_fields:
                raise mod.OdooAPIError(
                    f"Unable to order by {fname}: fields used for ordering must be present on the model and stored."
                )

    def create(self, model: str, vals: Dict[str, Any]) -> int:
        if model == "ir.module.category":
            raise mod.OdooAPIError("You are not allowed to create 'Application' (ir.module.category) records.")
        if model == "ir.access" and vals.get("operation") not in self.VALID_OPERATIONS:
            raise mod.OdooAPIError(f"Invalid ir.access operation: {vals.get('operation')!r}")
        rid = self._next_id()
        rec = dict(vals)
        rec["id"] = rid

        # Handle selection_ids one2many command on ir.model.fields
        if model == "ir.model.fields" and "selection_ids" in rec:
            sel_cmds = rec.pop("selection_ids")
            for cmd in sel_cmds:
                if isinstance(cmd, (list, tuple)) and cmd[0] == 0:
                    svals = dict(cmd[2])
                    svals["field_id"] = rid
                    self.create("ir.model.fields.selection", svals)

        for k in ("implied_ids", "user_ids", "trigger_field_ids", "group_ids"):
            if k in rec and isinstance(rec[k], list) and rec[k] and isinstance(rec[k][0], list):
                rec[k] = self._apply_commands([], rec[k])

        self.tables[model][rid] = rec

        # Odoo automatically creates x_name on manual ir.model creation
        if model == "ir.model" and rec.get("state") == "manual":
            fid = self._next_id()
            self.tables["ir.model.fields"][fid] = {
                "id": fid,
                "model_id": rid,
                "name": "x_name",
                "field_description": "Name",
                "ttype": "char",
                "state": "manual",
                "store": True,
            }
            self._validate_model_order(rid, rec.get("order"))
        return rid

    def write(self, model: str, ids: List[int], vals: Dict[str, Any]) -> bool:
        for rid in ids:
            if rid not in self.tables[model]:
                continue
            if model == "ir.model" and "order" in vals:
                self._validate_model_order(rid, vals["order"])
            rec = self.tables[model][rid]
            for k, v in vals.items():
                if k in ("implied_ids", "user_ids", "trigger_field_ids", "group_ids") and isinstance(v, list):
                    rec[k] = self._apply_commands(rec.get(k, []), v)
                else:
                    rec[k] = v
        return True

    def unlink(self, model: str, ids: List[int]) -> bool:
        for rid in ids:
            self.tables[model].pop(rid, None)
            if model == "ir.model":
                # Cascade delete fields and ACLs belonging to deleted ir.model
                fids = [fid for fid, f in self.tables["ir.model.fields"].items() if f.get("model_id") == rid]
                for fid in fids:
                    self.tables["ir.model.fields"].pop(fid, None)
        return True

    def call(self, model: str, method: str, kwargs: Dict[str, Any]) -> Any:
        if model == "ir.default" and method == "set":
            mname = kwargs["model_name"]
            mrecs = [m for m in self.tables["ir.model"].values() if m.get("model") == mname]
            if not mrecs:
                raise mod.OdooAPIError(f"Unknown model {mname}")
            mid = mrecs[0]["id"]
            has_create_acl = any(
                a.get("model_id") == mid and "c" in (a.get("operation") or "")
                for a in self.tables["ir.access"].values()
            )
            if not has_create_acl:
                raise mod.OdooAPIError(f"You are not allowed to create '{mname}' records.")
            self.defaults[(mname, kwargs["field_name"])] = kwargs["value"]
            return True
        return None


# ---------------------------------------------------------------------------
# Test Cases
# ---------------------------------------------------------------------------

class TestElectricalShopRPC(unittest.TestCase):
    def test_url_normalization(self):
        self.assertEqual(mod.normalize_odoo_url("https://edu-hashtech.odoo.com/odoo"), "https://edu-hashtech.odoo.com")
        self.assertEqual(mod.normalize_odoo_url("https://edu-hashtech.odoo.com/odoo/"), "https://edu-hashtech.odoo.com")
        self.assertEqual(mod.normalize_odoo_url("https://edu-hashtech.odoo.com/web"), "https://edu-hashtech.odoo.com")
        self.assertEqual(mod.normalize_odoo_url("https://hash-tech.odoo.com/"), "https://hash-tech.odoo.com")

    def test_odoo20_views_and_qweb_xml_validity(self):
        dummy_btns = {act["key"]: idx + 100 for idx, act in enumerate(mod.get_button_server_actions())}
        views = mod.get_view_definitions(dummy_btns)
        rep_defs = mod.get_qweb_report_definitions()
        qwebs = rep_defs["templates"]
        for pf in rep_defs["paperformats"]:
            self.assertTrue(pf.get("disable_shrinking"), f"disable_shrinking must be True on {pf['name']}")

        forbidden_tokens = ["<tree", "</tree>", "attrs=", "oe_chatter", "kanban-box", "kanban_image"]
        emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
        for v in views:
            arch = v["arch"]
            for tok in forbidden_tokens:
                self.assertNotIn(tok, arch, f"Deprecated Odoo 16 construct {tok!r} found in view {v['name']}")
            if v["type"] == "search":
                self.assertNotIn("<group string=", arch, f"Invalid <group string=...> in search view {v['name']}")
                self.assertNotIn("expand=", arch, f"Invalid expand= in search view {v['name']}")
            root = ET.fromstring(arch)

            # Buttons must use native Odoo FontAwesome icons, not Unicode emojis
            for btn_el in root.iter("button"):
                btn_str = btn_el.attrib.get("string", "")
                self.assertIsNone(emoji_re.search(btn_str), f"Emoji found in button {btn_str!r} in {v['name']}")

            # Every view using widget="monetary" must declare x_currency_id in scope
            if 'widget="monetary"' in arch:
                self.assertIn('name="x_currency_id"', arch, f"Missing x_currency_id in monetary view {v['name']}")
                if v["type"] == "list":
                    self.assertIn('name="x_currency_id" column_invisible="1"', arch, f"List view {v['name']} must hide x_currency_id with column_invisible='1'")

            # Form views must not declare duplicate top-level fields (outside nested <list> subviews)
            if v["type"] == "form":
                top_fields: List[str] = []

                def collect_top_fields(elem: ET.Element) -> None:
                    for child in elem:
                        if child.tag == "list":
                            continue
                        if child.tag == "field" and "name" in child.attrib:
                            top_fields.append(child.attrib["name"])
                        collect_top_fields(child)

                collect_top_fields(root)
                self.assertEqual(
                    len(top_fields),
                    len(set(top_fields)),
                    f"Duplicate top-level fields in {v['name']}: {top_fields}",
                )

            # Sale cancel, reset draft, total_profit, and profit_margin must be restricted to manager group
            if v["name"] == "x_es_sale_order.form":
                cancel_id = str(dummy_btns["sale_cancel"])
                reset_id = str(dummy_btns["sale_reset_draft"])
                btns_by_name = {b.attrib.get("name"): b for b in root.iter("button")}
                self.assertEqual(btns_by_name[cancel_id].attrib.get("groups"), "x_electrical_shop.group_es_manager")
                self.assertEqual(btns_by_name[reset_id].attrib.get("groups"), "x_electrical_shop.group_es_manager")
                flds_by_name = {el.attrib.get("name"): el for el in root.iter("field")}
                self.assertEqual(flds_by_name["x_total_profit"].attrib.get("groups"), "x_electrical_shop.group_es_manager")
                self.assertEqual(flds_by_name["x_profit_margin"].attrib.get("groups"), "x_electrical_shop.group_es_manager")
            if v["name"] == "x_es_product.form":
                flds_by_name = {el.attrib.get("name"): el for el in root.iter("field")}
                self.assertIn("x_min_qty", flds_by_name)
                self.assertIn("x_is_low_stock", flds_by_name)

        # Window actions must show all sales/purchases/transfers by default (not draft-only), enable kanban/pivot/graph, and include location search
        search_map = {v["model"]: idx + 1 for idx, v in enumerate(views) if v["type"] == "search"}
        self.assertIn("x_es_location", search_map, "x_es_location must have a search view")
        self.assertIn("x_es_product_category", search_map)
        self.assertIn("x_es_product_brand", search_map)
        wa_by_key = {wa["key"]: wa for wa in mod.get_window_action_definitions(search_map)}
        for key in ("sale_order", "purchase_order", "stock_transfer"):
            self.assertNotIn("search_default_filter_draft", wa_by_key[key].get("context", ""))
        for key in ("sale_order", "purchase_order"):
            for mode in ("list", "kanban", "form", "pivot", "graph"):
                self.assertIn(mode, wa_by_key[key]["view_mode"])
        self.assertEqual(wa_by_key["location"]["search_view_id"], search_map["x_es_location"])

        # Confirm Kanban views on sale/purchase orders disable drag-and-drop and include progressbar
        views_by_name = {v["name"]: v["arch"] for v in views}
        for kv in ("x_es_sale_order.kanban", "x_es_purchase_order.kanban"):
            self.assertIn('records_draggable="0"', views_by_name[kv])
            self.assertIn("<progressbar", views_by_name[kv])
            self.assertIn('t-name="card"', views_by_name[kv])
        self.assertIn("<searchpanel>", views_by_name["x_es_product.search"])

        for q in qwebs:
            self.assertNotIn("t-esc=", q["arch"], f"Deprecated Odoo QWeb t-esc= found in {q['key']}")
            self.assertNotIn("display: flex", q["arch"], f"wkhtmltopdf-incompatible flexbox found in {q['key']}")
            ET.fromstring(q["arch"])

        for ui_ext in mod.get_clean_ui_extension_views():
            arch = ui_ext["arch"]
            self.assertNotIn("t-esc=", arch, f"Deprecated Odoo QWeb t-esc= found in {ui_ext['key']}")
            self.assertNotIn("expired_subscription_block_ui", arch)
            self.assertNotIn("db_expiration_tag_backend", arch)
            ET.fromstring(arch)

        # Executive Control Hub CSS/JS invariants (strict scoping & valid syntax)
        dash_css = dash_assets.get_executive_dashboard_css()
        self.assertIn(".es-dash-host", dash_css)
        self.assertNotRegex(dash_css, r"(?m)^\s*(?:body|html|\*)\s*\{")
        dash_js = dash_assets.get_executive_dashboard_js()
        self.assertIn(mod.DASHBOARD_CLIENT_TAG, dash_js)
        self.assertNotIn("expired_subscription_block_ui", dash_js)
        self.assertNotIn("db_expiration_tag_backend", dash_js)
        if shutil.which("node"):
            res = subprocess.run(["node", "--check"], input=dash_js.encode("utf-8"), capture_output=True)
            self.assertEqual(res.returncode, 0, res.stderr.decode("utf-8", errors="replace"))

    def test_python_safe_eval_ast_validity(self):
        # 1. Compute snippets must parse cleanly and never use bare `env[`
        computes = mod._get_field_compute_code()
        for (model_name, field_name), code in computes.items():
            ast.parse(code)
            stripped_self = code.replace("self.env[", "")
            self.assertNotIn("env[", stripped_self, f"Bare env[] in compute for {model_name}.{field_name}")

        # 2. Server actions & automations must parse cleanly and not use import / ValidationError / top-level return / raw HTML in message_post
        for act in mod.get_button_server_actions():
            tree = ast.parse(act["code"])
            for node in ast.walk(tree):
                self.assertNotIsInstance(node, (ast.Import, ast.ImportFrom), f"Import found in {act['key']}")
            for top_node in tree.body:
                self.assertNotIsInstance(top_node, ast.Return, f"Top-level return in {act['key']}")
            self.assertNotIn("ValidationError", act["code"], f"ValidationError used in {act['key']}")
            for html_tok in ("<b>", "</b>", "<br/>", "<br>"):
                self.assertNotIn(html_tok, act["code"], f"Raw HTML {html_tok!r} in server action {act['key']}")

        for auto in mod.get_automation_definitions():
            tree = ast.parse(auto["code"])
            for node in ast.walk(tree):
                self.assertNotIsInstance(node, (ast.Import, ast.ImportFrom), f"Import found in {auto['name']}")
            self.assertNotIn("ValidationError", auto["code"], f"ValidationError used in {auto['name']}")

    def test_phase1_failure_modes_and_business_logic(self):
        """Execute real safe_eval action & automation snippets against lightweight fake ORM records."""

        class FakeUserError(Exception):
            pass

        class FakeRecord:
            def __init__(self, **kwargs: Any):
                self._posts: List[str] = []
                for k, v in kwargs.items():
                    setattr(self, k, v)

            def write(self, vals: Dict[str, Any]) -> None:
                for k, v in vals.items():
                    setattr(self, k, v)
                if hasattr(self, "_on_write"):
                    self._on_write()

            def message_post(self, body: str = "") -> None:
                self._posts.append(body)

        class FakeStockModel:
            def __init__(self, lines: List[FakeRecord]):
                self.lines = lines
                self.sudo_called = False

            def sudo(self):
                self.sudo_called = True
                return self

            def search(self, domain: List[Any], limit: int = 0):
                conds = {d[0]: d[2] for d in domain if d[1] == "="}
                for ln in self.lines:
                    if ln.x_product_id == conds.get("x_product_id") and ln.x_location_id == conds.get("x_location_id"):
                        return ln
                return None

            def create(self, vals: Dict[str, Any]):
                rec = FakeRecord(**vals)
                self.lines.append(rec)
                return rec

        class FakeUser:
            def __init__(self, name: str, groups: set):
                self.id = 10
                self.name = name
                self._groups = groups

            def has_group(self, xmlid: str) -> bool:
                return xmlid in self._groups

        class FakeEnv:
            def __init__(self, models: Dict[str, Any], user: FakeUser, su: bool = False):
                self._models = models
                self.user = user
                self.su = su

            def __getitem__(self, name: str):
                return self._models[name]

        actions = {a["key"]: a["code"] for a in mod.get_button_server_actions()}
        autos = {a["name"]: a["code"] for a in mod.get_automation_definitions()}

        def run_code(code: str, env: Any, records: Optional[List[Any]] = None, record: Any = None):
            ns = {
                "env": env,
                "records": records if records is not None else ([record] if record is not None else []),
                "record": record,
                "UserError": FakeUserError,
                "datetime": datetime,
            }
            exec(code, ns)
            return ns

        # 1) Payment on draft or cancelled sale order MUST fail
        cur = FakeRecord(id=74, symbol="ج.م")
        draft_sale = FakeRecord(id=1, x_state="draft", x_total_amount=300.30, x_amount_paid=0.0, x_amount_due=300.30, x_currency_id=cur)
        env_cashier = FakeEnv({}, FakeUser("Cashier", {"x_electrical_shop.group_es_user"}))
        wiz_draft = FakeRecord(x_payment_type="sale", x_sale_order_id=draft_sale, x_purchase_order_id=None, x_payment_amount=100.0, x_payment_method="cash", x_note="")
        with self.assertRaises(FakeUserError):
            run_code(actions["payment_confirm"], env_cashier, record=wiz_draft)

        # 2) Fractional partial payments (100.10 + 200.20 = 300.30) succeed cleanly with plain-text Chatter (no HTML!)
        comp_sale = FakeRecord(id=2, x_state="completed", x_total_amount=300.30, x_amount_paid=0.0, x_amount_due=300.30, x_currency_id=cur)
        comp_sale._on_write = lambda: setattr(comp_sale, "x_amount_due", max(0.0, round(comp_sale.x_total_amount - comp_sale.x_amount_paid, 2)))
        wiz1 = FakeRecord(x_payment_type="sale", x_sale_order_id=comp_sale, x_purchase_order_id=None, x_payment_amount=100.10, x_payment_method="wallet", x_note="دفعة أولى")
        run_code(actions["payment_confirm"], env_cashier, record=wiz1)
        self.assertAlmostEqual(comp_sale.x_amount_paid, 100.10, places=2)
        self.assertAlmostEqual(comp_sale.x_amount_due, 200.20, places=2)
        self.assertNotIn("<b>", comp_sale._posts[-1])
        self.assertNotIn("<br/>", comp_sale._posts[-1])
        self.assertIn("100.10", comp_sale._posts[-1])

        wiz2 = FakeRecord(x_payment_type="sale", x_sale_order_id=comp_sale, x_purchase_order_id=None, x_payment_amount=200.20, x_payment_method="cash", x_note="")
        run_code(actions["payment_confirm"], env_cashier, record=wiz2)
        self.assertAlmostEqual(comp_sale.x_amount_paid, 300.30, places=2)
        self.assertAlmostEqual(comp_sale.x_amount_due, 0.0, places=2)

        # Overpayment after full payment MUST fail
        wiz3 = FakeRecord(x_payment_type="sale", x_sale_order_id=comp_sale, x_purchase_order_id=None, x_payment_amount=1.0, x_payment_method="cash", x_note="")
        with self.assertRaises(FakeUserError):
            run_code(actions["payment_confirm"], env_cashier, record=wiz3)

        # 3) Double-click Confirm on completed sale MUST fail
        with self.assertRaises(FakeUserError):
            run_code(actions["sale_complete"], env_cashier, records=[comp_sale])

        # 4) Cashier CANNOT cancel completed sale; Manager CAN and returns stock via sudo()
        loc = FakeRecord(id=1, x_name="فرع مدينة نصر")
        prod = FakeRecord(id=10, x_name="ثلاجة شارب", x_total_qty=5.0, x_cost_price=10000.0, x_sale_price=12000.0)
        stock_model = FakeStockModel([FakeRecord(x_product_id=10, x_location_id=1, x_qty=5.0)])
        comp_sale.x_selling_location_id = loc
        comp_sale.x_line_ids = [FakeRecord(x_product_id=prod, x_qty=2.0)]
        env_cashier_stock = FakeEnv({"x_es_stock_line": stock_model}, FakeUser("Cashier", {"x_electrical_shop.group_es_user"}))
        with self.assertRaises(FakeUserError):
            run_code(actions["sale_cancel"], env_cashier_stock, records=[comp_sale])

        env_mgr_stock = FakeEnv({"x_es_stock_line": stock_model}, FakeUser("Manager", {"x_electrical_shop.group_es_manager"}))
        run_code(actions["sale_cancel"], env_mgr_stock, records=[comp_sale])
        self.assertTrue(stock_model.sudo_called)
        self.assertEqual(comp_sale.x_state, "cancelled")
        self.assertEqual(comp_sale.x_amount_paid, 0.0)
        self.assertEqual(stock_model.lines[0].x_qty, 7.0)

        # 5) purchase_confirm validates all lines BEFORE mutating stock and computes aggregated AVCO for duplicate lines
        stock_model2 = FakeStockModel([FakeRecord(x_product_id=10, x_location_id=1, x_qty=2.0)])
        prod2 = FakeRecord(id=10, x_name="غسالة", x_total_qty=2.0, x_cost_price=100.0, x_sale_price=150.0)
        bad_po = FakeRecord(
            id=5, x_state="draft", x_receiving_location_id=loc,
            x_line_ids=[
                FakeRecord(x_product_id=prod2, x_qty=2.0, x_unit_price=200.0, x_sale_price=0.0),
                FakeRecord(x_product_id=prod2, x_qty=0.0, x_unit_price=200.0, x_sale_price=0.0),
            ],
        )
        env_po = FakeEnv({"x_es_stock_line": stock_model2}, FakeUser("Cashier", {"x_electrical_shop.group_es_user"}))
        with self.assertRaises(FakeUserError):
            run_code(actions["purchase_confirm"], env_po, records=[bad_po])
        self.assertEqual(stock_model2.lines[0].x_qty, 2.0, "Failed PO must not mutate stock")

        good_po = FakeRecord(
            id=6, x_state="draft", x_receiving_location_id=loc,
            x_line_ids=[
                FakeRecord(x_product_id=prod2, x_qty=1.0, x_unit_price=200.0, x_sale_price=0.0),
                FakeRecord(x_product_id=prod2, x_qty=1.0, x_unit_price=400.0, x_sale_price=450.0),
            ],
        )
        run_code(actions["purchase_confirm"], env_po, records=[good_po])
        # Old: 2 * 100 = 200; New: 1*200 + 1*400 = 600 -> Total 800 / 4 = 200.0
        self.assertEqual(good_po.x_state, "confirmed")
        self.assertEqual(stock_model2.lines[0].x_qty, 4.0)
        self.assertEqual(prod2.x_cost_price, 200.0)
        self.assertEqual(prod2.x_sale_price, 450.0)

        # 6) Guard automations block: line create on non-draft, done transfer unlink, negative stock, non-draft header write
        done_sale = FakeRecord(x_state="completed", x_name="POS-2026-00001")
        with self.assertRaises(FakeUserError):
            run_code(autos["[ES] Guard Sale Line Create When Non-Draft"], env_cashier, records=[FakeRecord(x_order_id=done_sale)])
        with self.assertRaises(FakeUserError):
            run_code(autos["[ES] Guard Sale Order Header Write When Non-Draft"], env_cashier, records=[done_sale])
        with self.assertRaises(FakeUserError):
            run_code(autos["[ES] Guard Stock Transfer Unlink When Done"], env_cashier, records=[FakeRecord(x_state="done", x_name="TRF-1")])
        with self.assertRaises(FakeUserError):
            run_code(autos["[ES] Validate Unique Product Per Location Stock Line"], env_cashier, records=[FakeRecord(id=1, x_qty=-1.0, x_product_id=None, x_location_id=None)])

        # 7) sale_complete freezes line x_unit_cost before leaving draft and keeps it immutable after AVCO changes
        prod3 = FakeRecord(id=11, x_name="شاشة LG", x_total_qty=5.0, x_cost_price=8000.0, x_sale_price=10000.0)
        stock_model3 = FakeStockModel([FakeRecord(x_product_id=11, x_location_id=1, x_qty=5.0)])
        sale_line3 = FakeRecord(x_product_id=prod3, x_qty=1.0, x_unit_price=10000.0, x_unit_cost=0.0)
        draft_sale3 = FakeRecord(id=7, x_name="POS-2026-00099", x_state="draft", x_selling_location_id=loc, x_line_ids=[sale_line3])
        env_sale3 = FakeEnv({"x_es_stock_line": stock_model3}, FakeUser("Cashier", {"x_electrical_shop.group_es_user"}))
        run_code(actions["sale_complete"], env_sale3, records=[draft_sale3])
        self.assertEqual(draft_sale3.x_state, "completed")
        self.assertEqual(sale_line3.x_unit_cost, 8000.0)
        self.assertEqual(stock_model3.lines[0].x_qty, 4.0)
        # Future AVCO price rise does NOT overwrite historical frozen unit_cost
        prod3.x_cost_price = 9500.0
        self.assertEqual(sale_line3.x_unit_cost, 8000.0)

    def test_end_to_end_deploy_verify_idempotency_and_cleanup(self):
        mock = MockOdoo20Client()
        deployer = mod.ElectricalShopDeployer(client=mock, logger=lambda *_args, **_kw: None)

        summary = deployer.deploy()
        self.assertEqual(summary["models"], 16)
        self.assertEqual(summary["sequences"], 5)
        self.assertEqual(summary["acls"], 32)
        self.assertEqual(len(mock.tables["ir.access"]), 32)
        self.assertEqual(len(mock.defaults), 35)
        # Verify stock_line ACL is read-only for Cashier (user) and full CRUD for Manager
        stock_model_id = deployer.model_ids["x_es_stock_line"]
        stock_acls = {a["group_id"]: a["operation"] for a in mock.tables["ir.access"].values() if a["model_id"] == stock_model_id}
        self.assertEqual(stock_acls[deployer.group_ids["user"]], "r")
        self.assertEqual(stock_acls[deployer.group_ids["manager"]], "crud")
        # Verify group XMLIDs were registered in ir.model.data
        group_xmlids = {
            (d["module"], d["name"]): d["res_id"]
            for d in mock.tables["ir.model.data"].values()
            if d["model"] == "res.groups"
        }
        self.assertEqual(group_xmlids[(mod.MODULE_NS, "group_es_user")], deployer.group_ids["user"])
        self.assertEqual(group_xmlids[(mod.MODULE_NS, "group_es_manager")], deployer.group_ids["manager"])
        for acl in mock.tables["ir.access"].values():
            self.assertIn(acl["operation"], MockOdoo20Client.VALID_OPERATIONS)
        self.assertEqual(summary["reports"], 3)
        self.assertEqual(summary["button_actions"], 16)
        self.assertTrue(summary["verify"]["ok"], f"Verify failed: {summary['verify']}")
        self.assertEqual(summary["verify"]["missing"], [])

        # Confirm button server actions were injected into views without unresolved placeholders
        for vid, vrec in mock.tables["ir.ui.view"].items():
            if vrec.get("type") == "form":
                self.assertNotRegex(vrec["arch"], r'name="\{[^}]+\}"')

        # Confirm 4 operational ES root menus + 1 manager-only 'لوحة التحكم' exist with icons, and non-ES roots restricted to [5]
        root_menus = [m for m in mock.tables["ir.ui.menu"].values() if m.get("parent_id") is False]
        root_names = {m["name"]: m for m in root_menus}
        for app_name in mod.ES_ROOT_APP_NAMES:
            self.assertIn(app_name, root_names)
            self.assertTrue(root_names[app_name].get("web_icon_data"))
            expected_groups = [deployer.group_ids["manager"]] if app_name == "لوحة التحكم" else [deployer.group_ids["user"]]
            self.assertEqual(root_names[app_name]["group_ids"], expected_groups)
        self.assertNotIn(mod.APP_NAME, root_names)
        for non_es in ("Discuss", "Apps", "Settings"):
            self.assertEqual(root_names[non_es]["group_ids"], [5])

        # Confirm المخزون has 3 direct children (المنتجات والأجهزة, الفروع والمخازن, الإعدادات) and الإعدادات has 4 children
        stock_id = root_names["المخزون"]["id"]
        stock_direct = [m for m in mock.tables["ir.ui.menu"].values() if m.get("parent_id") == stock_id]
        self.assertEqual(
            {m["name"] for m in stock_direct},
            {"المنتجات والأجهزة", "الفروع والمخازن", "الإعدادات"},
        )
        stock_settings_id = next(m["id"] for m in stock_direct if m["name"] == "الإعدادات")
        stock_settings_children = [
            m for m in mock.tables["ir.ui.menu"].values() if m.get("parent_id") == stock_settings_id
        ]
        self.assertEqual(
            {m["name"] for m in stock_settings_children},
            {"أرصدة المخزون", "التحويلات المخزنية", "التوالف والعيوب", "طباعة ملصقات الباركود", "فئات المنتجات", "الماركات والبراندات"},
        )

        # Capture counts after first deploy
        counts_first = {tbl: len(rows) for tbl, rows in mock.tables.items()}

        # Second deploy must be 100% idempotent (zero duplicate rows)
        summary2 = deployer.deploy()
        self.assertTrue(summary2["verify"]["ok"])
        counts_second = {tbl: len(rows) for tbl, rows in mock.tables.items()}
        self.assertEqual(counts_first, counts_second, "Second deploy created duplicate metadata records!")

        # --menus-and-security-only path must also succeed idempotently
        ms_summary = deployer.deploy_menus_and_security()
        self.assertTrue(ms_summary["verify"]["ok"])
        self.assertEqual(ms_summary["es_root_menus"], 5)

        # Cleanup must remove all x_es_* models and 4 ES root menus cleanly
        clean = deployer.cleanup()
        self.assertEqual(clean["models"], 16)
        remaining_es_models = [
            m for m in mock.tables["ir.model"].values() if m["model"] in mod.MODEL_NAMES
        ]
        self.assertEqual(remaining_es_models, [])
        remaining_es_roots = [
            m for m in mock.tables["ir.ui.menu"].values()
            if m.get("parent_id") is False and m["name"] in mod.ES_ROOT_APP_NAMES
        ]
        self.assertEqual(remaining_es_roots, [])
        self.assertFalse(deployer.verify()["ok"])


if __name__ == "__main__":
    unittest.main()
