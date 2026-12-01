#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Offline Unit & Integration Test Suite for deploy_electrical_shop_rpc.py
========================================================================
Runs completely offline with a stateful in-memory mock Odoo 20 server.
"""

import ast
import re
import unittest
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

import deploy_electrical_shop_rpc as mod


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
        "ir.actions.report": {f: {} for f in ("id", "name", "model", "report_type", "report_name", "report_file", "print_report_name", "paperformat_id", "binding_model_id", "binding_type")},
        "report.paperformat": {f: {} for f in ("id", "name", "default", "format", "page_height", "page_width", "orientation", "margin_top", "margin_bottom", "margin_left", "margin_right", "header_line", "header_spacing", "disable_shrinking", "dpi")},
        "ir.ui.menu": {f: {} for f in ("id", "name", "parent_id", "action", "sequence", "group_ids", "web_icon_data")},
        "ir.model.data": {f: {} for f in ("id", "module", "name", "model", "res_id")},
        "res.users": {f: {} for f in ("id", "name", "login")},
        "res.company": {f: {} for f in ("id", "name", "external_report_layout_id")},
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
        self.tables["res.company"][1] = {"id": 1, "name": "Mock Co", "external_report_layout_id": False}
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
        for v in views:
            arch = v["arch"]
            for tok in forbidden_tokens:
                self.assertNotIn(tok, arch, f"Deprecated Odoo 16 construct {tok!r} found in view {v['name']}")
            if v["type"] == "search":
                self.assertNotIn("<group string=", arch, f"Invalid <group string=...> in search view {v['name']}")
                self.assertNotIn("expand=", arch, f"Invalid expand= in search view {v['name']}")
            ET.fromstring(arch)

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

    def test_python_safe_eval_ast_validity(self):
        # 1. Compute snippets must parse cleanly and never use bare `env[`
        computes = mod._get_field_compute_code()
        for (model_name, field_name), code in computes.items():
            ast.parse(code)
            stripped_self = code.replace("self.env[", "")
            self.assertNotIn("env[", stripped_self, f"Bare env[] in compute for {model_name}.{field_name}")

        # 2. Server actions & automations must parse cleanly and not use import / ValidationError / top-level return
        for act in mod.get_button_server_actions():
            tree = ast.parse(act["code"])
            for node in ast.walk(tree):
                self.assertNotIsInstance(node, (ast.Import, ast.ImportFrom), f"Import found in {act['key']}")
            for top_node in tree.body:
                self.assertNotIsInstance(top_node, ast.Return, f"Top-level return in {act['key']}")
            self.assertNotIn("ValidationError", act["code"], f"ValidationError used in {act['key']}")

        for auto in mod.get_automation_definitions():
            tree = ast.parse(auto["code"])
            for node in ast.walk(tree):
                self.assertNotIsInstance(node, (ast.Import, ast.ImportFrom), f"Import found in {auto['name']}")
            self.assertNotIn("ValidationError", auto["code"], f"ValidationError used in {auto['name']}")

    def test_end_to_end_deploy_verify_idempotency_and_cleanup(self):
        mock = MockOdoo20Client()
        deployer = mod.ElectricalShopDeployer(client=mock, logger=lambda *_args, **_kw: None)

        summary = deployer.deploy()
        self.assertEqual(summary["models"], 14)
        self.assertEqual(summary["sequences"], 5)
        self.assertEqual(summary["acls"], 28)
        self.assertEqual(len(mock.tables["ir.access"]), 28)
        self.assertEqual(len(mock.defaults), 27)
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

        # Confirm 4 separate ES root menus exist with icons, no wrapper 'Electrical Shop', and non-ES roots restricted to [5]
        root_menus = [m for m in mock.tables["ir.ui.menu"].values() if m.get("parent_id") is False]
        root_names = {m["name"]: m for m in root_menus}
        for app_name in mod.ES_ROOT_APP_NAMES:
            self.assertIn(app_name, root_names)
            self.assertTrue(root_names[app_name].get("web_icon_data"))
            self.assertEqual(root_names[app_name]["group_ids"], [deployer.group_ids["user"]])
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
            {"أرصدة المخزون", "التحويلات المخزنية", "التوالف والعيوب", "طباعة ملصقات الباركود"},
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
        self.assertEqual(ms_summary["es_root_menus"], 4)

        # Cleanup must remove all x_es_* models and 4 ES root menus cleanly
        clean = deployer.cleanup()
        self.assertEqual(clean["models"], 14)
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
