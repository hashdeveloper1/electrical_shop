#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Electrical Shop Management — Standalone Odoo 20 Enterprise External API (RPC) Deployer
======================================================================================
Rebuilds the entire `electrical_shop` custom module as a 100% independent Studio/Custom
Models application (`x_es_*`) inside Odoo 20 Enterprise via External JSON-2 API
(with automatic or explicit fallback to legacy `/jsonrpc` and `/xmlrpc/2`).

Zero standard business apps (Sales, Inventory, Purchase, POS, Invoicing) are required.
Uses Python 3 standard library only (no third-party packages required).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.cookiejar
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xmlrpc.client
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_REPO_DIR = str(Path(__file__).resolve().parent)
if _REPO_DIR not in sys.path:
    sys.path.insert(0, _REPO_DIR)

from es_dashboard_assets import (  # noqa: E402
    get_executive_dashboard_css,
    get_executive_dashboard_icon_b64,
    get_executive_dashboard_js,
)


def normalize_odoo_url(url: str) -> str:
    """Strip trailing slashes and '/odoo' or '/web' app paths from an Odoo instance URL."""
    cleaned = (url or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme and parsed.netloc:
        path = parsed.path.rstrip("/")
        for suffix in ("/odoo", "/web"):
            if path == suffix:
                path = ""
                break
        cleaned = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))
    return cleaned.rstrip("/")


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MODULE_NS = "x_electrical_shop"
APP_NAME = "Electrical Shop"
DEFAULT_URL = "https://hash-tech.odoo.com"
ICON_DIR = Path(__file__).resolve().parent / "electrical_shop" / "static" / "description"
DEFAULT_ICON_PATH = ICON_DIR / "icon.png"
ES_ROOT_APP_NAMES = ["لوحة التحكم", "نقطة البيع", "المخزون", "المشتريات", "جهات الاتصال"]
DASHBOARD_CLIENT_TAG = "x_es_executive_dashboard"
DASHBOARD_VIEW_KEY = f"{MODULE_NS}.webclient_executive_dashboard"
DASHBOARD_ASSET_NAMES = ("x_es_executive_dashboard.css", "x_es_executive_dashboard.js")


def _load_icon_b64(filename: str) -> Optional[str]:
    """Read an app icon PNG from electrical_shop/static/description as base64."""
    path = ICON_DIR / filename
    if not path.exists() and DEFAULT_ICON_PATH.exists():
        path = DEFAULT_ICON_PATH
    if path.exists():
        return base64.b64encode(path.read_bytes()).decode("ascii")
    return None

MODEL_NAMES = [
    "x_es_partner",
    "x_es_location",
    "x_es_product_category",
    "x_es_product_brand",
    "x_es_product",
    "x_es_stock_line",
    "x_es_stock_transfer",
    "x_es_stock_transfer_line",
    "x_es_damaged_item",
    "x_es_purchase_order",
    "x_es_purchase_line",
    "x_es_sale_order",
    "x_es_sale_line",
    "x_es_payment_wizard",
    "x_es_barcode_label_wizard",
    "x_es_barcode_label_line",
]


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class OdooAPIError(RuntimeError):
    """Raised when an Odoo External API / RPC request fails."""

    def __init__(self, message: str, status_code: Optional[int] = None, raw: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.raw = raw


# ---------------------------------------------------------------------------
# Transport Client (JSON-2 + JSON-RPC + XML-RPC)
# ---------------------------------------------------------------------------

class OdooClient:
    """
    Unified Odoo client supporting:
      - `json2`: Odoo 19/20 External JSON-2 API (`POST /json/2/<model>/<method>`)
      - `web`: Browser-style `/web/login` + `/web/dataset/call_kw` (works with email + password)
      - `jsonrpc`: Legacy `/jsonrpc` (`object.execute_kw`)
      - `xmlrpc`: Legacy `/xmlrpc/2/common` + `/xmlrpc/2/object`
      - `auto`: Uses `json2` when API key is provided (falling back to `jsonrpc`), or `web` when username+password are provided.
    """

    def __init__(
        self,
        url: str,
        api_key: Optional[str] = None,
        db: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        protocol: str = "auto",
        timeout: int = 60,
    ):
        self.url = normalize_odoo_url(url)
        self.api_key = api_key
        self.db = db
        self.username = username
        self.password = password
        self.requested_protocol = protocol
        self.protocol = protocol
        self.timeout = timeout
        self.uid: Optional[int] = None
        self.user_info: Dict[str, Any] = {}
        self._xml_object = None
        self._rpc_id = 0
        self._web_opener = None

    def connect(self) -> Dict[str, Any]:
        """Verify credentials, select active protocol, and return current user info."""
        if self.requested_protocol == "auto":
            if self.api_key:
                try:
                    self.protocol = "json2"
                    return self._probe_json2()
                except OdooAPIError as exc:
                    if exc.status_code in (404, 405) and self.username:
                        self.protocol = "jsonrpc"
                        return self._connect_legacy()
                    if self.username and self.password:
                        self.protocol = "web"
                        return self._connect_web()
                    raise
            elif self.username and self.password:
                self.protocol = "web"
                return self._connect_web()
            else:
                raise OdooAPIError("Provide --api-key (or ODOO_API_KEY) or --username + --password.")
        elif self.requested_protocol == "json2":
            if not self.api_key:
                raise OdooAPIError("Protocol 'json2' requires --api-key (or ODOO_API_KEY).")
            self.protocol = "json2"
            return self._probe_json2()
        elif self.requested_protocol == "web":
            self.protocol = "web"
            return self._connect_web()
        elif self.requested_protocol in ("jsonrpc", "xmlrpc"):
            self.protocol = self.requested_protocol
            return self._connect_legacy()
        else:
            raise ValueError(f"Unsupported protocol: {self.requested_protocol}")

    def _probe_json2(self) -> Dict[str, Any]:
        # Context uid lookup via res.users search_read with current user login if known,
        # or via res.users.context_get / read_group / search_read.
        # In Odoo 19/20 JSON-2, calling res.users/search_read works when authenticated.
        domain: List[Any] = []
        if self.username:
            domain = [["login", "=", self.username]]
        users = self.search_read(
            "res.users",
            domain=domain,
            fields=["id", "name", "login"],
            limit=10,
            order="id asc",
        )
        if not users:
            raise OdooAPIError("Connected via JSON-2, but could not find matching res.users record.")

        # Prefer exact username match, else first user with id != 1 (or id=2 admin) or first record
        chosen = users[0]
        if not self.username and len(users) > 1:
            non_bot = [u for u in users if u.get("id") not in (1,)]
            if non_bot:
                chosen = non_bot[0]
        self.uid = int(chosen["id"])
        self.user_info = chosen
        return chosen

    def _connect_legacy(self) -> Dict[str, Any]:
        if not self.username:
            raise OdooAPIError(
                "Legacy jsonrpc/xmlrpc protocols require --username (or ODOO_USERNAME)."
            )
        db_name = self.db or self._infer_db_from_url()
        if not db_name:
            raise OdooAPIError(
                "Legacy jsonrpc/xmlrpc protocols require --db (or ODOO_DB)."
            )
        self.db = db_name

        secret = self.api_key or self.password
        if not secret:
            raise OdooAPIError("Legacy jsonrpc/xmlrpc protocols require --api-key or --password.")
        if self.protocol == "jsonrpc":
            uid = self._jsonrpc_call("common", "authenticate", [self.db, self.username, secret, {}])
            if not uid:
                raise OdooAPIError("JSON-RPC authentication failed. Check db, username, and credentials.")
            self.uid = int(uid)
        else:
            common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common", allow_none=True)
            uid = common.authenticate(self.db, self.username, secret, {})
            if not uid:
                raise OdooAPIError("XML-RPC authentication failed. Check db, username, and credentials.")
            self.uid = int(uid)
            self._xml_object = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object", allow_none=True)

        users = self.search_read("res.users", [["id", "=", self.uid]], fields=["id", "name", "login"], limit=1)
        self.user_info = users[0] if users else {"id": self.uid, "login": self.username, "name": self.username}
        return self.user_info

    def _infer_db_from_url(self) -> Optional[str]:
        host = urllib.parse.urlparse(self.url).hostname or ""
        if host.endswith(".odoo.com"):
            return host.split(".")[0]
        return None

    # ---- Raw transport callers ----

    def _json2_request(self, model: str, method: str, payload: Dict[str, Any]) -> Any:
        endpoint = f"{self.url}/json/2/{model}/{method}"
        headers = {
            "Authorization": f"bearer {self.api_key}",
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "ElectricalShopDeployer/1.0",
        }
        if self.db:
            headers["X-Odoo-Database"] = self.db

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(endpoint, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as err:
            body = err.read().decode("utf-8", errors="replace")
            detail = body
            try:
                parsed = json.loads(body)
                if isinstance(parsed, dict):
                    detail = parsed.get("message") or parsed.get("name") or body
                    if parsed.get("debug"):
                        detail = f"{detail}\n{parsed['debug']}"
            except Exception:
                pass
            raise OdooAPIError(
                f"HTTP {err.code} calling /json/2/{model}/{method}: {detail}",
                status_code=err.code,
                raw=body,
            ) from err
        except urllib.error.URLError as err:
            raise OdooAPIError(f"Network error calling {endpoint}: {err.reason}") from err

    def _jsonrpc_call(self, service: str, method: str, args: List[Any]) -> Any:
        self._rpc_id += 1
        endpoint = f"{self.url}/jsonrpc"
        payload = {
            "jsonrpc": "2.0",
            "method": "call",
            "params": {"service": service, "method": method, "args": args},
            "id": self._rpc_id,
        }
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "ElectricalShopDeployer/1.0",
        }
        req = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                parsed = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            body = err.read().decode("utf-8", errors="replace")
            raise OdooAPIError(f"HTTP {err.code} calling /jsonrpc: {body}", status_code=err.code) from err
        except urllib.error.URLError as err:
            raise OdooAPIError(f"Network error calling {endpoint}: {err.reason}") from err

        if "error" in parsed:
            err_obj = parsed["error"]
            msg = err_obj.get("data", {}).get("message") or err_obj.get("message") or str(err_obj)
            raise OdooAPIError(f"JSON-RPC error: {msg}", raw=err_obj)
        return parsed.get("result")

    def _connect_web(self) -> Dict[str, Any]:
        if not self.username or not self.password:
            raise OdooAPIError("Web protocol requires both --username and --password.")
        cj = http.cookiejar.CookieJar()
        self._web_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

        try:
            with self._web_opener.open(f"{self.url}/web/login", timeout=self.timeout) as resp:
                login_html = resp.read().decode("utf-8", errors="replace")
        except urllib.error.URLError as err:
            raise OdooAPIError(f"Network error opening {self.url}/web/login: {err.reason}") from err

        csrf_match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', login_html)
        if not csrf_match:
            raise OdooAPIError("Could not locate CSRF token on /web/login page.")

        form = urllib.parse.urlencode(
            {
                "csrf_token": csrf_match.group(1),
                "login": self.username,
                "password": self.password,
                "type": "password",
                "redirect": "/odoo",
            }
        ).encode("utf-8")
        req = urllib.request.Request(f"{self.url}/web/login", data=form, method="POST")
        try:
            with self._web_opener.open(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as err:
            err_body = err.read().decode("utf-8", errors="replace")
            raise OdooAPIError(f"HTTP {err.code} during /web/login: {err_body[:300]}", status_code=err.code) from err
        except urllib.error.URLError as err:
            raise OdooAPIError(f"Network error submitting /web/login: {err.reason}") from err

        session_match = re.search(r"odoo\.__session_info__\s*=\s*(\{.*?\});", body, re.S)
        session_info = json.loads(session_match.group(1)) if session_match else {}
        uid = session_info.get("uid")
        if not uid:
            raise OdooAPIError("Web login failed: wrong login/password or 2FA enabled.")

        self.uid = int(uid)
        if session_info.get("db"):
            self.db = session_info["db"]
        self.user_info = {
            "id": self.uid,
            "login": session_info.get("username") or self.username,
            "name": session_info.get("name") or self.username,
        }
        return self.user_info

    def _web_call_kw(
        self,
        model: str,
        method: str,
        args: List[Any],
        kwargs: Optional[Dict[str, Any]] = None,
    ) -> Any:
        if self._web_opener is None:
            raise OdooAPIError("Web session is not initialized. Call connect() first.")
        self._rpc_id += 1
        endpoint = f"{self.url}/web/dataset/call_kw/{model}/{method}"
        payload = {
            "jsonrpc": "2.0",
            "method": "call",
            "id": self._rpc_id,
            "params": {
                "model": model,
                "method": method,
                "args": args,
                "kwargs": kwargs or {},
            },
        }
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        try:
            with self._web_opener.open(req, timeout=self.timeout) as resp:
                parsed = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            body = err.read().decode("utf-8", errors="replace")
            raise OdooAPIError(f"HTTP {err.code} calling {endpoint}: {body}", status_code=err.code) from err
        except urllib.error.URLError as err:
            raise OdooAPIError(f"Network error calling {endpoint}: {err.reason}") from err

        if "error" in parsed:
            err_obj = parsed["error"]
            msg = err_obj.get("data", {}).get("message") or err_obj.get("message") or str(err_obj)
            raise OdooAPIError(f"Web call_kw error on {model}.{method}: {msg}", raw=err_obj)
        return parsed.get("result")

    def _execute_kw(self, model: str, method: str, args: List[Any], kwargs: Optional[Dict[str, Any]] = None) -> Any:
        kwargs = kwargs or {}
        if self.protocol == "web":
            return self._web_call_kw(model, method, args, kwargs)
        if self.protocol == "jsonrpc":
            secret = self.api_key or self.password
            return self._jsonrpc_call(
                "object",
                "execute_kw",
                [self.db, self.uid, secret, model, method, args, kwargs],
            )
        elif self.protocol == "xmlrpc":
            secret = self.api_key or self.password
            if self._xml_object is None:
                self._xml_object = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object", allow_none=True)
            return self._xml_object.execute_kw(
                self.db, self.uid, secret, model, method, args, kwargs
            )
        raise OdooAPIError(f"Unsupported legacy protocol: {self.protocol}")

    # ---- High-level ORM operations ----

    def search(
        self,
        model: str,
        domain: List[Any],
        limit: Optional[int] = None,
        order: Optional[str] = None,
    ) -> List[int]:
        if self.protocol == "json2":
            payload: Dict[str, Any] = {"domain": domain}
            if limit is not None:
                payload["limit"] = limit
            if order is not None:
                payload["order"] = order
            return self._json2_request(model, "search", payload) or []
        kw: Dict[str, Any] = {}
        if limit is not None:
            kw["limit"] = limit
        if order is not None:
            kw["order"] = order
        return self._execute_kw(model, "search", [domain], kw) or []

    def search_read(
        self,
        model: str,
        domain: List[Any],
        fields: Optional[List[str]] = None,
        limit: Optional[int] = None,
        order: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if self.protocol == "json2":
            payload: Dict[str, Any] = {"domain": domain}
            if fields is not None:
                payload["fields"] = fields
            if limit is not None:
                payload["limit"] = limit
            if order is not None:
                payload["order"] = order
            return self._json2_request(model, "search_read", payload) or []
        kw: Dict[str, Any] = {}
        if fields is not None:
            kw["fields"] = fields
        if limit is not None:
            kw["limit"] = limit
        if order is not None:
            kw["order"] = order
        return self._execute_kw(model, "search_read", [domain], kw) or []

    def create(self, model: str, vals: Dict[str, Any]) -> int:
        if self.protocol == "json2":
            res = self._json2_request(model, "create", {"vals_list": [vals]})
            if isinstance(res, list):
                return int(res[0])
            return int(res)
        res = self._execute_kw(model, "create", [vals])
        if isinstance(res, list):
            return int(res[0])
        return int(res)

    def write(self, model: str, ids: List[int], vals: Dict[str, Any]) -> bool:
        if not ids:
            return True
        if self.protocol == "json2":
            return bool(self._json2_request(model, "write", {"ids": ids, "vals": vals}))
        return bool(self._execute_kw(model, "write", [ids, vals]))

    def unlink(self, model: str, ids: List[int]) -> bool:
        if not ids:
            return True
        if self.protocol == "json2":
            return bool(self._json2_request(model, "unlink", {"ids": ids}))
        return bool(self._execute_kw(model, "unlink", [ids]))

    def fields_get(self, model: str, allfields: Optional[List[str]] = None) -> Dict[str, Any]:
        if self.protocol == "json2":
            payload: Dict[str, Any] = {}
            if allfields is not None:
                payload["allfields"] = allfields
            return self._json2_request(model, "fields_get", payload) or {}
        args = [allfields] if allfields is not None else []
        return self._execute_kw(model, "fields_get", args) or {}

    def call(self, model: str, method: str, kwargs: Dict[str, Any]) -> Any:
        if self.protocol == "json2":
            return self._json2_request(model, method, kwargs)
        return self._execute_kw(model, method, [], kwargs)


# ---------------------------------------------------------------------------
# Code & View Definitions (Odoo 20 Compatible)
# ---------------------------------------------------------------------------

def _get_field_compute_code() -> Dict[Tuple[str, str], str]:
    """
    Python compute snippets for `ir.model.fields`.
    CRITICAL: Odoo's manual field compute safe_eval provides `self` (NOT bare `env`).
    Every recordset lookup inside a compute expression MUST use `self.env[...]`.
    """
    return {
        ("x_es_partner", "x_total_sales"): """
for record in self:
    completed = record.x_sale_order_ids.filtered(lambda o: o.x_state == 'completed')
    record['x_total_sales'] = sum(completed.mapped('x_total_amount'))
""",
        ("x_es_partner", "x_total_sales_paid"): """
for record in self:
    completed = record.x_sale_order_ids.filtered(lambda o: o.x_state == 'completed')
    record['x_total_sales_paid'] = sum(completed.mapped('x_amount_paid'))
""",
        ("x_es_partner", "x_total_sales_due"): """
for record in self:
    completed = record.x_sale_order_ids.filtered(lambda o: o.x_state == 'completed')
    record['x_total_sales_due'] = sum(completed.mapped('x_amount_due'))
""",
        ("x_es_partner", "x_total_purchases"): """
for record in self:
    confirmed = record.x_purchase_order_ids.filtered(lambda o: o.x_state == 'confirmed')
    record['x_total_purchases'] = sum(confirmed.mapped('x_total_amount'))
""",
        ("x_es_partner", "x_total_purchases_paid"): """
for record in self:
    confirmed = record.x_purchase_order_ids.filtered(lambda o: o.x_state == 'confirmed')
    record['x_total_purchases_paid'] = sum(confirmed.mapped('x_amount_paid'))
""",
        ("x_es_partner", "x_total_purchases_due"): """
for record in self:
    confirmed = record.x_purchase_order_ids.filtered(lambda o: o.x_state == 'confirmed')
    record['x_total_purchases_due'] = sum(confirmed.mapped('x_amount_due'))
""",
        ("x_es_partner", "x_total_due"): """
for record in self:
    if record.x_partner_type == 'customer':
        record['x_total_due'] = record.x_total_sales_due
    elif record.x_partner_type == 'vendor':
        record['x_total_due'] = record.x_total_purchases_due
    else:
        record['x_total_due'] = record.x_total_sales_due - record.x_total_purchases_due
""",
        ("x_es_product", "x_total_qty"): """
for record in self:
    record['x_total_qty'] = sum(record.x_stock_line_ids.mapped('x_qty'))
""",
        ("x_es_stock_line", "x_name"): """
for record in self:
    p_name = record.x_product_id.x_name or ''
    l_name = record.x_location_id.x_name or ''
    record['x_name'] = (p_name + ' @ ' + l_name).strip(' @')
""",
        ("x_es_stock_transfer_line", "x_available_qty"): """
for record in self:
    if record.x_product_id and record.x_transfer_id and record.x_transfer_id.x_from_location_id:
        line = self.env['x_es_stock_line'].search([
            ('x_product_id', '=', record.x_product_id.id),
            ('x_location_id', '=', record.x_transfer_id.x_from_location_id.id),
        ], limit=1)
        record['x_available_qty'] = line.x_qty if line else 0.0
    else:
        record['x_available_qty'] = 0.0
""",
        ("x_es_damaged_item", "x_available_qty"): """
for record in self:
    if record.x_product_id and record.x_location_id:
        line = self.env['x_es_stock_line'].search([
            ('x_product_id', '=', record.x_product_id.id),
            ('x_location_id', '=', record.x_location_id.id),
        ], limit=1)
        record['x_available_qty'] = line.x_qty if line else 0.0
    else:
        record['x_available_qty'] = 0.0
""",
        ("x_es_product", "x_is_low_stock"): """
for record in self:
    record['x_is_low_stock'] = (record.x_total_qty or 0.0) <= (record.x_min_qty or 0.0)
""",
        ("x_es_purchase_line", "x_subtotal"): """
for record in self:
    record['x_subtotal'] = round((record.x_qty or 0.0) * (record.x_unit_price or 0.0), 2)
""",
        ("x_es_purchase_order", "x_total_amount"): """
for record in self:
    record['x_total_amount'] = round(sum(record.x_line_ids.mapped('x_subtotal')), 2)
""",
        ("x_es_purchase_order", "x_amount_due"): """
for record in self:
    total = round(sum(record.x_line_ids.mapped('x_subtotal')), 2)
    paid = round(record.x_amount_paid or 0.0, 2)
    due = round(total - paid, 2)
    record['x_amount_due'] = 0.0 if due <= 0.005 else due
""",
        ("x_es_purchase_order", "x_payment_state"): """
for record in self:
    total = round(record.x_total_amount or 0.0, 2)
    paid = round(record.x_amount_paid or 0.0, 2)
    if record.x_state == 'cancelled' or paid <= 0.005:
        record['x_payment_state'] = 'not_paid'
    elif total > 0.0 and paid + 0.005 >= total:
        record['x_payment_state'] = 'paid'
    else:
        record['x_payment_state'] = 'partial'
""",
        ("x_es_sale_line", "x_subtotal"): """
for record in self:
    record['x_subtotal'] = round((record.x_qty or 0.0) * (record.x_unit_price or 0.0), 2)
""",
        ("x_es_sale_line", "x_profit"): """
for record in self:
    rev = round((record.x_qty or 0.0) * (record.x_unit_price or 0.0), 2)
    cost = round((record.x_qty or 0.0) * (record.x_unit_cost or 0.0), 2)
    record['x_profit'] = round(rev - cost, 2)
""",
        ("x_es_sale_line", "x_available_qty"): """
for record in self:
    if record.x_product_id and record.x_order_id and record.x_order_id.x_selling_location_id:
        line = self.env['x_es_stock_line'].search([
            ('x_product_id', '=', record.x_product_id.id),
            ('x_location_id', '=', record.x_order_id.x_selling_location_id.id),
        ], limit=1)
        record['x_available_qty'] = line.x_qty if line else 0.0
    else:
        record['x_available_qty'] = 0.0
""",
        ("x_es_sale_order", "x_total_amount"): """
for record in self:
    record['x_total_amount'] = round(sum(record.x_line_ids.mapped('x_subtotal')), 2)
""",
        ("x_es_sale_order", "x_amount_due"): """
for record in self:
    total = round(sum(record.x_line_ids.mapped('x_subtotal')), 2)
    paid = round(record.x_amount_paid or 0.0, 2)
    due = round(total - paid, 2)
    record['x_amount_due'] = 0.0 if due <= 0.005 else due
""",
        ("x_es_sale_order", "x_payment_state"): """
for record in self:
    total = round(record.x_total_amount or 0.0, 2)
    paid = round(record.x_amount_paid or 0.0, 2)
    if record.x_state == 'cancelled' or paid <= 0.005:
        record['x_payment_state'] = 'not_paid'
    elif total > 0.0 and paid + 0.005 >= total:
        record['x_payment_state'] = 'paid'
    else:
        record['x_payment_state'] = 'partial'
""",
        ("x_es_sale_order", "x_total_profit"): """
for record in self:
    if record.x_state == 'cancelled':
        record['x_total_profit'] = 0.0
    else:
        record['x_total_profit'] = round(sum(record.x_line_ids.mapped('x_profit')), 2)
""",
        ("x_es_sale_order", "x_profit_margin"): """
for record in self:
    total = round(record.x_total_amount or 0.0, 2)
    profit = round(record.x_total_profit or 0.0, 2)
    if total > 0.0 and record.x_state != 'cancelled':
        record['x_profit_margin'] = round((profit / total) * 100.0, 2)
    else:
        record['x_profit_margin'] = 0.0
""",
        ("x_es_payment_wizard", "x_currency_id"): """
for record in self:
    if record.x_payment_type == 'sale' and record.x_sale_order_id and record.x_sale_order_id.x_currency_id:
        record['x_currency_id'] = record.x_sale_order_id.x_currency_id.id
    elif record.x_payment_type == 'purchase' and record.x_purchase_order_id and record.x_purchase_order_id.x_currency_id:
        record['x_currency_id'] = record.x_purchase_order_id.x_currency_id.id
    else:
        record['x_currency_id'] = self.env.company.currency_id.id
""",
        ("x_es_payment_wizard", "x_partner_id"): """
for record in self:
    if record.x_payment_type == 'sale' and record.x_sale_order_id:
        record['x_partner_id'] = record.x_sale_order_id.x_customer_id.id
    elif record.x_payment_type == 'purchase' and record.x_purchase_order_id:
        record['x_partner_id'] = record.x_purchase_order_id.x_vendor_id.id
    else:
        record['x_partner_id'] = False
""",
        ("x_es_payment_wizard", "x_total_amount"): """
for record in self:
    if record.x_payment_type == 'sale' and record.x_sale_order_id:
        record['x_total_amount'] = record.x_sale_order_id.x_total_amount
    elif record.x_payment_type == 'purchase' and record.x_purchase_order_id:
        record['x_total_amount'] = record.x_purchase_order_id.x_total_amount
    else:
        record['x_total_amount'] = 0.0
""",
        ("x_es_payment_wizard", "x_amount_paid_previously"): """
for record in self:
    if record.x_payment_type == 'sale' and record.x_sale_order_id:
        record['x_amount_paid_previously'] = record.x_sale_order_id.x_amount_paid
    elif record.x_payment_type == 'purchase' and record.x_purchase_order_id:
        record['x_amount_paid_previously'] = record.x_purchase_order_id.x_amount_paid
    else:
        record['x_amount_paid_previously'] = 0.0
""",
        ("x_es_payment_wizard", "x_amount_due"): """
for record in self:
    if record.x_payment_type == 'sale' and record.x_sale_order_id:
        record['x_amount_due'] = record.x_sale_order_id.x_amount_due
    elif record.x_payment_type == 'purchase' and record.x_purchase_order_id:
        record['x_amount_due'] = record.x_purchase_order_id.x_amount_due
    else:
        record['x_amount_due'] = 0.0
""",
    }


def get_model_definitions() -> List[Dict[str, Any]]:
    """Return ordered list of all 14 standalone models."""
    return [
        {
            "model": "x_es_partner",
            "name": "جهة اتصال (عميل / مورد)",
            "is_mail_thread": True,
            "is_mail_activity": True,
            "transient": False,
            "order": "x_name asc",
        },
        {
            "model": "x_es_location",
            "name": "فرع / مخزن",
            "is_mail_thread": False,
            "is_mail_activity": False,
            "transient": False,
            "order": "x_name asc",
        },
        {
            "model": "x_es_product_category",
            "name": "فئة المنتج",
            "is_mail_thread": False,
            "is_mail_activity": False,
            "transient": False,
            "order": "x_name asc",
        },
        {
            "model": "x_es_product_brand",
            "name": "ماركة / براند",
            "is_mail_thread": False,
            "is_mail_activity": False,
            "transient": False,
            "order": "x_name asc",
        },
        {
            "model": "x_es_product",
            "name": "منتج / جهاز كهربائي",
            "is_mail_thread": True,
            "is_mail_activity": True,
            "transient": False,
            "order": "x_name asc",
        },
        {
            "model": "x_es_stock_line",
            "name": "رصيد مخزون بالموقع",
            "is_mail_thread": False,
            "is_mail_activity": False,
            "transient": False,
            "order": "x_product_id, x_location_id",
        },
        {
            "model": "x_es_stock_transfer",
            "name": "تحويل مخزني داخلي",
            "is_mail_thread": True,
            "is_mail_activity": True,
            "transient": False,
            "order": "id desc",
        },
        {
            "model": "x_es_stock_transfer_line",
            "name": "بند تحويل مخزني",
            "is_mail_thread": False,
            "is_mail_activity": False,
            "transient": False,
            "order": "id asc",
        },
        {
            "model": "x_es_damaged_item",
            "name": "سجل تلف / عيب",
            "is_mail_thread": True,
            "is_mail_activity": True,
            "transient": False,
            "order": "id desc",
        },
        {
            "model": "x_es_purchase_order",
            "name": "فاتورة شراء",
            "is_mail_thread": True,
            "is_mail_activity": True,
            "transient": False,
            "order": "id desc",
        },
        {
            "model": "x_es_purchase_line",
            "name": "بند فاتورة شراء",
            "is_mail_thread": False,
            "is_mail_activity": False,
            "transient": False,
            "order": "id asc",
        },
        {
            "model": "x_es_sale_order",
            "name": "فاتورة بيع",
            "is_mail_thread": True,
            "is_mail_activity": True,
            "transient": False,
            "order": "id desc",
        },
        {
            "model": "x_es_sale_line",
            "name": "بند فاتورة بيع",
            "is_mail_thread": False,
            "is_mail_activity": False,
            "transient": False,
            "order": "id asc",
        },
        {
            "model": "x_es_payment_wizard",
            "name": "معالج تسجيل الدفعات",
            "is_mail_thread": False,
            "is_mail_activity": False,
            "transient": True,
            "order": "id desc",
        },
        {
            "model": "x_es_barcode_label_wizard",
            "name": "معالج طباعة ملصقات الباركود",
            "is_mail_thread": False,
            "is_mail_activity": False,
            "transient": True,
            "order": "id desc",
        },
        {
            "model": "x_es_barcode_label_line",
            "name": "بند طباعة باركود",
            "is_mail_thread": False,
            "is_mail_activity": False,
            "transient": True,
            "order": "id asc",
        },
    ]


def get_field_definitions() -> List[Dict[str, Any]]:
    """Return all fields across the 14 models in clean dependency passes."""
    computes = _get_field_compute_code()

    def c(model: str, name: str) -> str:
        return computes[(model, name)].strip()

    # Pass 2: Scalar + Many2one fields (must exist before One2many inverses)
    scalar_and_m2o: List[Dict[str, Any]] = [
        # ---- x_es_partner ----
        {"model": "x_es_partner", "name": "x_name", "field_description": "الاسم", "ttype": "char", "required": True, "tracking": 1},
        {"model": "x_es_partner", "name": "x_phone", "field_description": "رقم الهاتف", "ttype": "char", "size": 11, "tracking": 1},
        {"model": "x_es_partner", "name": "x_address", "field_description": "العنوان", "ttype": "char", "tracking": 1},
        {"model": "x_es_partner", "name": "x_partner_type", "field_description": "النوع", "ttype": "selection", "required": True, "index": True, "tracking": 1, "selection": [("customer", "عميل"), ("vendor", "مورد"), ("both", "عميل ومورد")], "default": "customer"},
        {"model": "x_es_partner", "name": "x_note", "field_description": "ملاحظات", "ttype": "text"},
        {"model": "x_es_partner", "name": "x_priority", "field_description": "التصنيف", "ttype": "selection", "selection": [("0", "عادي"), ("1", "مميز")], "default": "0"},
        {"model": "x_es_partner", "name": "x_active", "field_description": "نشط", "ttype": "boolean", "default": True},
        {"model": "x_es_partner", "name": "x_currency_id", "field_description": "العملة", "ttype": "many2one", "relation": "res.currency", "on_delete": "set null"},
        {"model": "x_es_partner", "name": "x_total_sales", "field_description": "إجمالي المبيعات", "ttype": "float", "readonly": True, "store": True},
        {"model": "x_es_partner", "name": "x_total_sales_paid", "field_description": "المدفوع (مبيعات)", "ttype": "float", "readonly": True, "store": True},
        {"model": "x_es_partner", "name": "x_total_sales_due", "field_description": "المتبقي (مبيعات)", "ttype": "float", "readonly": True, "store": True},
        {"model": "x_es_partner", "name": "x_total_purchases", "field_description": "إجمالي المشتريات", "ttype": "float", "readonly": True, "store": True},
        {"model": "x_es_partner", "name": "x_total_purchases_paid", "field_description": "المدفوع (مشتريات)", "ttype": "float", "readonly": True, "store": True},
        {"model": "x_es_partner", "name": "x_total_purchases_due", "field_description": "المتبقي (مشتريات)", "ttype": "float", "readonly": True, "store": True},
        {"model": "x_es_partner", "name": "x_total_due", "field_description": "إجمالي المديونية", "ttype": "float", "readonly": True, "store": True, "help": "صافي المتبقي للعميل أو المورد."},

        # ---- x_es_location ----
        {"model": "x_es_location", "name": "x_name", "field_description": "اسم الموقع", "ttype": "char", "required": True},
        {"model": "x_es_location", "name": "x_location_type", "field_description": "النوع", "ttype": "selection", "required": True, "selection": [("branch", "فرع / معرض"), ("warehouse", "مخزن رئيسي / فرعي")], "default": "branch"},
        {"model": "x_es_location", "name": "x_note", "field_description": "ملاحظات", "ttype": "text"},
        {"model": "x_es_location", "name": "x_active", "field_description": "نشط", "ttype": "boolean", "default": True},

        # ---- x_es_product_category ----
        {"model": "x_es_product_category", "name": "x_name", "field_description": "اسم الفئة", "ttype": "char", "required": True},
        {"model": "x_es_product_category", "name": "x_active", "field_description": "نشط", "ttype": "boolean", "default": True},

        # ---- x_es_product_brand ----
        {"model": "x_es_product_brand", "name": "x_name", "field_description": "اسم الماركة / البراند", "ttype": "char", "required": True},
        {"model": "x_es_product_brand", "name": "x_active", "field_description": "نشط", "ttype": "boolean", "default": True},

        # ---- x_es_product ----
        {"model": "x_es_product", "name": "x_name", "field_description": "اسم المنتج", "ttype": "char", "required": True, "tracking": 1},
        {"model": "x_es_product", "name": "x_barcode", "field_description": "الباركود", "ttype": "char", "copied": False, "index": True},
        {"model": "x_es_product", "name": "x_code", "field_description": "الكود", "ttype": "char", "readonly": True, "copied": False, "default": "New"},
        {"model": "x_es_product", "name": "x_category_id", "field_description": "الفئة / التصنيف", "ttype": "many2one", "relation": "x_es_product_category", "on_delete": "set null", "index": True, "tracking": 1, "help": "مثال: تكييفات، غسالات، ثلاجات، شاشات، كابلات..."},
        {"model": "x_es_product", "name": "x_brand_id", "field_description": "الماركة / البراند", "ttype": "many2one", "relation": "x_es_product_brand", "on_delete": "set null", "index": True, "tracking": 1},
        {"model": "x_es_product", "name": "x_category", "field_description": "الفئة (نصي)", "ttype": "char", "help": "حقل نصي متوافق للخلفية؛ يُفضل استخدام الفئة (Many2one)."},
        {"model": "x_es_product", "name": "x_brand", "field_description": "الماركة (نصي)", "ttype": "char", "help": "حقل نصي متوافق للخلفية؛ يُفضل استخدام الماركة (Many2one)."},
        {"model": "x_es_product", "name": "x_image", "field_description": "صورة المنتج", "ttype": "binary"},
        {"model": "x_es_product", "name": "x_note", "field_description": "ملاحظات", "ttype": "text"},
        {"model": "x_es_product", "name": "x_priority", "field_description": "التصنيف", "ttype": "selection", "selection": [("0", "عادي"), ("1", "مميز")], "default": "0"},
        {"model": "x_es_product", "name": "x_active", "field_description": "نشط", "ttype": "boolean", "default": True},
        {"model": "x_es_product", "name": "x_currency_id", "field_description": "العملة", "ttype": "many2one", "relation": "res.currency", "on_delete": "set null"},
        {"model": "x_es_product", "name": "x_cost_price", "field_description": "سعر التكلفة", "ttype": "float", "tracking": 1, "help": "سعر التكلفة (يتم تحديثه تلقائياً بطريقة المتوسط المرجح AVCO عند الشراء)."},
        {"model": "x_es_product", "name": "x_sale_price", "field_description": "سعر البيع", "ttype": "float", "tracking": 1},
        {"model": "x_es_product", "name": "x_min_qty", "field_description": "حد إعادة الطلب", "ttype": "float", "default": 3.0, "tracking": 1, "help": "الحد الأدنى للمخزون الذي يظهر بعده تنبيه إعادة الطلب."},
        {"model": "x_es_product", "name": "x_is_low_stock", "field_description": "تحت حد الطلب", "ttype": "boolean", "readonly": True, "store": True},
        {"model": "x_es_product", "name": "x_total_qty", "field_description": "إجمالي الكمية", "ttype": "float", "readonly": True, "store": True},

        # ---- x_es_stock_line ----
        {"model": "x_es_stock_line", "name": "x_product_id", "field_description": "المنتج", "ttype": "many2one", "relation": "x_es_product", "required": True, "on_delete": "cascade", "index": True},
        {"model": "x_es_stock_line", "name": "x_location_id", "field_description": "الموقع / الفرع", "ttype": "many2one", "relation": "x_es_location", "required": True, "on_delete": "restrict", "index": True},
        {"model": "x_es_stock_line", "name": "x_qty", "field_description": "الكمية المتوفرة", "ttype": "float", "default": 0.0},
        {"model": "x_es_stock_line", "name": "x_name", "field_description": "الوصف", "ttype": "char", "readonly": True, "store": True, "depends": "x_product_id.x_name,x_location_id.x_name", "compute": c("x_es_stock_line", "x_name")},

        # ---- x_es_stock_transfer ----
        {"model": "x_es_stock_transfer", "name": "x_name", "field_description": "المرجع", "ttype": "char", "readonly": True, "copied": False, "default": "New"},
        {"model": "x_es_stock_transfer", "name": "x_from_location_id", "field_description": "الموقع المصدر", "ttype": "many2one", "relation": "x_es_location", "required": True, "on_delete": "restrict", "tracking": 1},
        {"model": "x_es_stock_transfer", "name": "x_to_location_id", "field_description": "الموقع الوجهة", "ttype": "many2one", "relation": "x_es_location", "required": True, "on_delete": "restrict", "tracking": 1},
        {"model": "x_es_stock_transfer", "name": "x_date", "field_description": "تاريخ التحويل", "ttype": "datetime", "required": False, "tracking": 1},
        {"model": "x_es_stock_transfer", "name": "x_note", "field_description": "ملاحظات", "ttype": "text", "tracking": 1},
        {"model": "x_es_stock_transfer", "name": "x_user_id", "field_description": "المسؤول", "ttype": "many2one", "relation": "res.users", "readonly": True},
        {"model": "x_es_stock_transfer", "name": "x_state", "field_description": "الحالة", "ttype": "selection", "selection": [("draft", "مسودة"), ("done", "تم التحويل"), ("cancelled", "ملغي")], "default": "draft", "copied": False, "index": True, "tracking": 1},

        # ---- x_es_stock_transfer_line ----
        {"model": "x_es_stock_transfer_line", "name": "x_transfer_id", "field_description": "أمر التحويل", "ttype": "many2one", "relation": "x_es_stock_transfer", "required": True, "on_delete": "cascade"},
        {"model": "x_es_stock_transfer_line", "name": "x_product_id", "field_description": "المنتج", "ttype": "many2one", "relation": "x_es_product", "required": True, "on_delete": "restrict"},
        {"model": "x_es_stock_transfer_line", "name": "x_qty", "field_description": "الكمية", "ttype": "float", "required": True, "default": 1.0},
        {"model": "x_es_stock_transfer_line", "name": "x_available_qty", "field_description": "المتوفر بالمصدر", "ttype": "float", "readonly": True, "store": False, "depends": "x_product_id,x_transfer_id.x_from_location_id", "compute": c("x_es_stock_transfer_line", "x_available_qty")},

        # ---- x_es_damaged_item ----
        {"model": "x_es_damaged_item", "name": "x_name", "field_description": "المرجع", "ttype": "char", "readonly": True, "copied": False, "default": "New"},
        {"model": "x_es_damaged_item", "name": "x_product_id", "field_description": "المنتج التالف", "ttype": "many2one", "relation": "x_es_product", "required": True, "on_delete": "restrict", "tracking": 1},
        {"model": "x_es_damaged_item", "name": "x_location_id", "field_description": "الموقع", "ttype": "many2one", "relation": "x_es_location", "required": True, "on_delete": "restrict", "tracking": 1, "help": "الموقع الذي سيتم خصم الكمية التالفة منه."},
        {"model": "x_es_damaged_item", "name": "x_qty_damaged", "field_description": "الكمية التالفة", "ttype": "float", "required": True, "default": 1.0, "tracking": 1},
        {"model": "x_es_damaged_item", "name": "x_reason", "field_description": "سبب الإتلاف / العيب", "ttype": "text", "required": True, "tracking": 1},
        {"model": "x_es_damaged_item", "name": "x_image", "field_description": "صورة التلف / العيب", "ttype": "binary"},
        {"model": "x_es_damaged_item", "name": "x_date", "field_description": "تاريخ التسجيل", "ttype": "datetime", "readonly": True},
        {"model": "x_es_damaged_item", "name": "x_confirmed_date", "field_description": "تاريخ الخصم الفعلي", "ttype": "datetime", "readonly": True},
        {"model": "x_es_damaged_item", "name": "x_user_id", "field_description": "المسؤول", "ttype": "many2one", "relation": "res.users", "readonly": True},
        {"model": "x_es_damaged_item", "name": "x_confirmed_by_id", "field_description": "تم التأكيد بواسطة", "ttype": "many2one", "relation": "res.users", "readonly": True},
        {"model": "x_es_damaged_item", "name": "x_state", "field_description": "الحالة", "ttype": "selection", "selection": [("draft", "مسودة"), ("deducted", "تم الخصم من المخزون")], "default": "draft", "copied": False, "tracking": 1},
        {"model": "x_es_damaged_item", "name": "x_available_qty", "field_description": "المتوفر حالياً بالموقع", "ttype": "float", "readonly": True, "store": False, "depends": "x_product_id,x_location_id", "compute": c("x_es_damaged_item", "x_available_qty")},

        # ---- x_es_purchase_order ----
        {"model": "x_es_purchase_order", "name": "x_name", "field_description": "رقم الفاتورة", "ttype": "char", "readonly": True, "copied": False, "default": "New"},
        {"model": "x_es_purchase_order", "name": "x_vendor_id", "field_description": "المورد", "ttype": "many2one", "relation": "x_es_partner", "required": True, "on_delete": "restrict", "domain": "[('x_partner_type', 'in', ['vendor', 'both'])]", "tracking": 1},
        {"model": "x_es_purchase_order", "name": "x_receiving_location_id", "field_description": "موقع الاستلام", "ttype": "many2one", "relation": "x_es_location", "required": True, "on_delete": "restrict", "tracking": 1, "help": "المخزن أو الفرع الذي ستستلم فيه البضاعة."},
        {"model": "x_es_purchase_order", "name": "x_date", "field_description": "تاريخ الفاتورة", "ttype": "datetime", "required": False, "tracking": 1},
        {"model": "x_es_purchase_order", "name": "x_confirmed_date", "field_description": "تاريخ التأكيد", "ttype": "datetime", "readonly": True},
        {"model": "x_es_purchase_order", "name": "x_note", "field_description": "ملاحظات", "ttype": "text", "tracking": 1},
        {"model": "x_es_purchase_order", "name": "x_user_id", "field_description": "المسؤول", "ttype": "many2one", "relation": "res.users", "readonly": True},
        {"model": "x_es_purchase_order", "name": "x_state", "field_description": "الحالة", "ttype": "selection", "selection": [("draft", "مسودة"), ("confirmed", "مؤكدة"), ("cancelled", "ملغاة")], "default": "draft", "copied": False, "index": True, "tracking": 1},
        {"model": "x_es_purchase_order", "name": "x_currency_id", "field_description": "العملة", "ttype": "many2one", "relation": "res.currency", "on_delete": "set null"},
        {"model": "x_es_purchase_order", "name": "x_amount_paid", "field_description": "المدفوع", "ttype": "float", "default": 0.0, "tracking": 1},
        {"model": "x_es_purchase_order", "name": "x_total_amount", "field_description": "الإجمالي", "ttype": "float", "readonly": True, "store": True, "tracking": 1},
        {"model": "x_es_purchase_order", "name": "x_amount_due", "field_description": "المتبقي", "ttype": "float", "readonly": True, "store": True, "tracking": 1},
        {"model": "x_es_purchase_order", "name": "x_payment_state", "field_description": "حالة السداد", "ttype": "selection", "selection": [("not_paid", "غير مدفوع"), ("partial", "مدفوع جزئياً"), ("paid", "مدفوع بالكامل")], "readonly": True, "store": True, "tracking": 1},

        # ---- x_es_purchase_line ----
        {"model": "x_es_purchase_line", "name": "x_order_id", "field_description": "الفاتورة", "ttype": "many2one", "relation": "x_es_purchase_order", "required": True, "on_delete": "cascade"},
        {"model": "x_es_purchase_line", "name": "x_product_id", "field_description": "المنتج", "ttype": "many2one", "relation": "x_es_product", "required": True, "on_delete": "restrict"},
        {"model": "x_es_purchase_line", "name": "x_qty", "field_description": "الكمية", "ttype": "float", "required": True, "default": 1.0},
        {"model": "x_es_purchase_line", "name": "x_unit_price", "field_description": "سعر الشراء للوحدة", "ttype": "float", "required": True, "default": 0.0},
        {"model": "x_es_purchase_line", "name": "x_sale_price", "field_description": "سعر البيع المقترح", "ttype": "float", "default": 0.0, "help": "سعر البيع المقترح لتحديث المنتج مباشرة بعد الشراء."},
        {"model": "x_es_purchase_line", "name": "x_subtotal", "field_description": "الإجمالي الفرعي", "ttype": "float", "readonly": True, "store": True, "depends": "x_qty,x_unit_price", "compute": c("x_es_purchase_line", "x_subtotal")},

        # ---- x_es_sale_order ----
        {"model": "x_es_sale_order", "name": "x_name", "field_description": "رقم الفاتورة", "ttype": "char", "readonly": True, "copied": False, "default": "New"},
        {"model": "x_es_sale_order", "name": "x_customer_id", "field_description": "العميل", "ttype": "many2one", "relation": "x_es_partner", "required": True, "on_delete": "restrict", "domain": "[('x_partner_type', 'in', ['customer', 'both'])]", "tracking": 1},
        {"model": "x_es_sale_order", "name": "x_selling_location_id", "field_description": "فرع البيع (الموقع)", "ttype": "many2one", "relation": "x_es_location", "required": True, "on_delete": "restrict", "tracking": 1, "help": "الفرع أو المعرض الذي سيتم خصم المخزون منه."},
        {"model": "x_es_sale_order", "name": "x_date", "field_description": "تاريخ الفاتورة", "ttype": "datetime", "required": False, "tracking": 1},
        {"model": "x_es_sale_order", "name": "x_completed_date", "field_description": "تاريخ الإتمام", "ttype": "datetime", "readonly": True},
        {"model": "x_es_sale_order", "name": "x_note", "field_description": "ملاحظات", "ttype": "text", "tracking": 1},
        {"model": "x_es_sale_order", "name": "x_user_id", "field_description": "الكاشير / البائع", "ttype": "many2one", "relation": "res.users", "readonly": True},
        {"model": "x_es_sale_order", "name": "x_barcode_scan", "field_description": "مسح الباركود", "ttype": "char", "help": "امسح الباركود لإضافة المنتج تلقائياً أو زيادة كميته."},
        {"model": "x_es_sale_order", "name": "x_state", "field_description": "الحالة", "ttype": "selection", "selection": [("draft", "مسودة"), ("completed", "مكتملة"), ("cancelled", "ملغاة")], "default": "draft", "copied": False, "index": True, "tracking": 1},
        {"model": "x_es_sale_order", "name": "x_currency_id", "field_description": "العملة", "ttype": "many2one", "relation": "res.currency", "on_delete": "set null"},
        {"model": "x_es_sale_order", "name": "x_amount_paid", "field_description": "المدفوع", "ttype": "float", "default": 0.0, "tracking": 1},
        {"model": "x_es_sale_order", "name": "x_total_amount", "field_description": "الإجمالي", "ttype": "float", "readonly": True, "store": True, "tracking": 1},
        {"model": "x_es_sale_order", "name": "x_amount_due", "field_description": "المتبقي", "ttype": "float", "readonly": True, "store": True, "tracking": 1},
        {"model": "x_es_sale_order", "name": "x_payment_state", "field_description": "حالة السداد", "ttype": "selection", "selection": [("not_paid", "غير مدفوع"), ("partial", "مدفوع جزئياً"), ("paid", "مدفوع بالكامل")], "readonly": True, "store": True, "tracking": 1},
        {"model": "x_es_sale_order", "name": "x_total_profit", "field_description": "صافي الربح", "ttype": "float", "readonly": True, "store": True},
        {"model": "x_es_sale_order", "name": "x_profit_margin", "field_description": "هامش الربح (%)", "ttype": "float", "readonly": True, "store": True},

        # ---- x_es_sale_line ----
        {"model": "x_es_sale_line", "name": "x_order_id", "field_description": "الفاتورة", "ttype": "many2one", "relation": "x_es_sale_order", "required": True, "on_delete": "cascade"},
        {"model": "x_es_sale_line", "name": "x_product_id", "field_description": "المنتج", "ttype": "many2one", "relation": "x_es_product", "required": True, "on_delete": "restrict"},
        {"model": "x_es_sale_line", "name": "x_qty", "field_description": "الكمية", "ttype": "float", "required": True, "default": 1.0},
        {"model": "x_es_sale_line", "name": "x_unit_price", "field_description": "سعر البيع للوحدة", "ttype": "float", "required": True, "default": 0.0},
        {"model": "x_es_sale_line", "name": "x_unit_cost", "field_description": "تكلفة الوحدة (ثابتة)", "ttype": "float", "readonly": True, "default": 0.0, "help": "متوسط التكلفة المحفوظ تلقائياً لحظة إتمام الفاتورة."},
        {"model": "x_es_sale_line", "name": "x_subtotal", "field_description": "الإجمالي الفرعي", "ttype": "float", "readonly": True, "store": True, "depends": "x_qty,x_unit_price", "compute": c("x_es_sale_line", "x_subtotal")},
        {"model": "x_es_sale_line", "name": "x_profit", "field_description": "الربح", "ttype": "float", "readonly": True, "store": True, "depends": "x_qty,x_unit_price,x_unit_cost", "compute": c("x_es_sale_line", "x_profit")},
        {"model": "x_es_sale_line", "name": "x_available_qty", "field_description": "المتوفر بالفرع", "ttype": "float", "readonly": True, "store": False, "depends": "x_product_id,x_order_id.x_selling_location_id", "compute": c("x_es_sale_line", "x_available_qty")},

        # ---- x_es_payment_wizard ----
        {"model": "x_es_payment_wizard", "name": "x_payment_type", "field_description": "نوع الدفعة", "ttype": "selection", "required": True, "selection": [("sale", "مبيعات (قبض من عميل)"), ("purchase", "مشتريات (سداد لمورد)")], "default": "sale"},
        {"model": "x_es_payment_wizard", "name": "x_sale_order_id", "field_description": "فاتورة البيع", "ttype": "many2one", "relation": "x_es_sale_order", "on_delete": "set null", "domain": "[('x_state', '=', 'completed'), ('x_amount_due', '>', 0)]"},
        {"model": "x_es_payment_wizard", "name": "x_purchase_order_id", "field_description": "فاتورة الشراء", "ttype": "many2one", "relation": "x_es_purchase_order", "on_delete": "set null", "domain": "[('x_state', '=', 'confirmed'), ('x_amount_due', '>', 0)]"},
        {"model": "x_es_payment_wizard", "name": "x_currency_id", "field_description": "العملة", "ttype": "many2one", "relation": "res.currency", "readonly": True, "store": False, "depends": "x_sale_order_id,x_purchase_order_id,x_payment_type", "compute": c("x_es_payment_wizard", "x_currency_id")},
        {"model": "x_es_payment_wizard", "name": "x_partner_id", "field_description": "الطرف الثاني", "ttype": "many2one", "relation": "x_es_partner", "readonly": True, "store": False, "depends": "x_sale_order_id,x_purchase_order_id,x_payment_type", "compute": c("x_es_payment_wizard", "x_partner_id")},
        {"model": "x_es_payment_wizard", "name": "x_total_amount", "field_description": "إجمالي الفاتورة", "ttype": "float", "readonly": True, "store": False, "depends": "x_sale_order_id,x_purchase_order_id,x_payment_type", "compute": c("x_es_payment_wizard", "x_total_amount")},
        {"model": "x_es_payment_wizard", "name": "x_amount_paid_previously", "field_description": "المدفوع مسبقاً", "ttype": "float", "readonly": True, "store": False, "depends": "x_sale_order_id,x_purchase_order_id,x_payment_type", "compute": c("x_es_payment_wizard", "x_amount_paid_previously")},
        {"model": "x_es_payment_wizard", "name": "x_amount_due", "field_description": "المتبقي للسداد", "ttype": "float", "readonly": True, "store": False, "depends": "x_sale_order_id,x_purchase_order_id,x_payment_type", "compute": c("x_es_payment_wizard", "x_amount_due")},
        {"model": "x_es_payment_wizard", "name": "x_payment_amount", "field_description": "المبلغ المدفوع الآن", "ttype": "float", "required": True, "default": 0.0},
        {"model": "x_es_payment_wizard", "name": "x_payment_date", "field_description": "تاريخ الدفع", "ttype": "datetime", "required": False},
        {"model": "x_es_payment_wizard", "name": "x_payment_method", "field_description": "طريقة الدفع", "ttype": "selection", "required": True, "selection": [("cash", "نقدي / كاش"), ("card", "بطاقة ائتمان / فيزا"), ("wallet", "محفظة إلكترونية (فودافون كاش / إنستاباي)"), ("bank", "تحويل بنكي")], "default": "cash"},
        {"model": "x_es_payment_wizard", "name": "x_note", "field_description": "ملاحظات الدفعة", "ttype": "text"},

        # ---- x_es_barcode_label_wizard ----
        {"model": "x_es_barcode_label_wizard", "name": "x_product_id", "field_description": "المنتج", "ttype": "many2one", "relation": "x_es_product", "required": True, "on_delete": "restrict"},
        {"model": "x_es_barcode_label_wizard", "name": "x_qty_to_print", "field_description": "عدد الملصقات المطلوب طباعتها", "ttype": "integer", "required": True, "default": 1},

        # ---- x_es_barcode_label_line ----
        {"model": "x_es_barcode_label_line", "name": "x_wizard_id", "field_description": "المعالج", "ttype": "many2one", "relation": "x_es_barcode_label_wizard", "required": True, "on_delete": "cascade"},
        {"model": "x_es_barcode_label_line", "name": "x_product_id", "field_description": "المنتج", "ttype": "many2one", "relation": "x_es_product", "required": True, "on_delete": "restrict"},
        {"model": "x_es_barcode_label_line", "name": "x_qty", "field_description": "العدد", "ttype": "integer", "required": True, "default": 1},
    ]

    # Pass 3: One2many & Related fields (now all inverse/target fields exist)
    o2m_and_related: List[Dict[str, Any]] = [
        {"model": "x_es_partner", "name": "x_sale_order_ids", "field_description": "طلبات المبيعات", "ttype": "one2many", "relation": "x_es_sale_order", "relation_field": "x_customer_id"},
        {"model": "x_es_partner", "name": "x_purchase_order_ids", "field_description": "فواتير الشراء", "ttype": "one2many", "relation": "x_es_purchase_order", "relation_field": "x_vendor_id"},
        {"model": "x_es_location", "name": "x_stock_line_ids", "field_description": "المخزون المتوفر", "ttype": "one2many", "relation": "x_es_stock_line", "relation_field": "x_location_id", "readonly": True},
        {"model": "x_es_product_category", "name": "x_product_ids", "field_description": "المنتجات", "ttype": "one2many", "relation": "x_es_product", "relation_field": "x_category_id", "readonly": True},
        {"model": "x_es_product_brand", "name": "x_product_ids", "field_description": "المنتجات", "ttype": "one2many", "relation": "x_es_product", "relation_field": "x_brand_id", "readonly": True},
        {"model": "x_es_product", "name": "x_stock_line_ids", "field_description": "أرصدة المخزون بالفرع والمخازن", "ttype": "one2many", "relation": "x_es_stock_line", "relation_field": "x_product_id", "readonly": True},
        {"model": "x_es_product", "name": "x_stock_qty", "field_description": "المخزون المتوفر", "ttype": "float", "related": "x_total_qty", "readonly": True, "store": True},
        {"model": "x_es_stock_transfer", "name": "x_line_ids", "field_description": "المنتجات المحولة", "ttype": "one2many", "relation": "x_es_stock_transfer_line", "relation_field": "x_transfer_id"},
        {"model": "x_es_purchase_order", "name": "x_line_ids", "field_description": "المنتجات المشتراة", "ttype": "one2many", "relation": "x_es_purchase_line", "relation_field": "x_order_id"},
        {"model": "x_es_purchase_line", "name": "x_currency_id", "field_description": "العملة", "ttype": "many2one", "relation": "res.currency", "related": "x_order_id.x_currency_id", "readonly": True, "store": False},
        {"model": "x_es_sale_order", "name": "x_line_ids", "field_description": "المنتجات", "ttype": "one2many", "relation": "x_es_sale_line", "relation_field": "x_order_id"},
        {"model": "x_es_sale_line", "name": "x_currency_id", "field_description": "العملة", "ttype": "many2one", "relation": "res.currency", "related": "x_order_id.x_currency_id", "readonly": True, "store": False},
        {"model": "x_es_barcode_label_wizard", "name": "x_currency_id", "field_description": "العملة", "ttype": "many2one", "relation": "res.currency", "related": "x_product_id.x_currency_id", "readonly": True, "store": False},
        {"model": "x_es_barcode_label_wizard", "name": "x_barcode", "field_description": "الباركود", "ttype": "char", "related": "x_product_id.x_barcode", "readonly": True},
        {"model": "x_es_barcode_label_wizard", "name": "x_code", "field_description": "كود المنتج", "ttype": "char", "related": "x_product_id.x_code", "readonly": True},
        {"model": "x_es_barcode_label_wizard", "name": "x_sale_price", "field_description": "سعر البيع", "ttype": "float", "related": "x_product_id.x_sale_price", "readonly": True},
        {"model": "x_es_barcode_label_wizard", "name": "x_line_ids", "field_description": "منتجات إضافية للطباعة المجمعة", "ttype": "one2many", "relation": "x_es_barcode_label_line", "relation_field": "x_wizard_id"},
    ]

    # Pass 4: Deferred compute/depends for fields that depend on One2many fields
    deferred_computes: List[Dict[str, Any]] = [
        {"model": "x_es_product", "name": "x_total_qty", "depends": "x_stock_line_ids,x_stock_line_ids.x_qty", "compute": c("x_es_product", "x_total_qty"), "store": True},
        {"model": "x_es_product", "name": "x_is_low_stock", "depends": "x_total_qty,x_min_qty", "compute": c("x_es_product", "x_is_low_stock"), "store": True},
        {"model": "x_es_purchase_order", "name": "x_total_amount", "depends": "x_line_ids,x_line_ids.x_subtotal", "compute": c("x_es_purchase_order", "x_total_amount"), "store": True},
        {"model": "x_es_purchase_order", "name": "x_amount_due", "depends": "x_line_ids,x_line_ids.x_subtotal,x_amount_paid", "compute": c("x_es_purchase_order", "x_amount_due"), "store": True},
        {"model": "x_es_purchase_order", "name": "x_payment_state", "depends": "x_total_amount,x_amount_paid,x_state", "compute": c("x_es_purchase_order", "x_payment_state"), "store": True},
        {"model": "x_es_sale_order", "name": "x_total_amount", "depends": "x_line_ids,x_line_ids.x_subtotal", "compute": c("x_es_sale_order", "x_total_amount"), "store": True},
        {"model": "x_es_sale_order", "name": "x_amount_due", "depends": "x_line_ids,x_line_ids.x_subtotal,x_amount_paid", "compute": c("x_es_sale_order", "x_amount_due"), "store": True},
        {"model": "x_es_sale_order", "name": "x_payment_state", "depends": "x_total_amount,x_amount_paid,x_state", "compute": c("x_es_sale_order", "x_payment_state"), "store": True},
        {"model": "x_es_sale_order", "name": "x_total_profit", "depends": "x_line_ids,x_line_ids.x_profit,x_state", "compute": c("x_es_sale_order", "x_total_profit"), "store": True},
        {"model": "x_es_sale_order", "name": "x_profit_margin", "depends": "x_total_amount,x_total_profit,x_state", "compute": c("x_es_sale_order", "x_profit_margin"), "store": True},
        {"model": "x_es_partner", "name": "x_total_sales", "depends": "x_sale_order_ids,x_sale_order_ids.x_total_amount,x_sale_order_ids.x_state", "compute": c("x_es_partner", "x_total_sales"), "store": True},
        {"model": "x_es_partner", "name": "x_total_sales_paid", "depends": "x_sale_order_ids,x_sale_order_ids.x_amount_paid,x_sale_order_ids.x_state", "compute": c("x_es_partner", "x_total_sales_paid"), "store": True},
        {"model": "x_es_partner", "name": "x_total_sales_due", "depends": "x_sale_order_ids,x_sale_order_ids.x_amount_due,x_sale_order_ids.x_state", "compute": c("x_es_partner", "x_total_sales_due"), "store": True},
        {"model": "x_es_partner", "name": "x_total_purchases", "depends": "x_purchase_order_ids,x_purchase_order_ids.x_total_amount,x_purchase_order_ids.x_state", "compute": c("x_es_partner", "x_total_purchases"), "store": True},
        {"model": "x_es_partner", "name": "x_total_purchases_paid", "depends": "x_purchase_order_ids,x_purchase_order_ids.x_amount_paid,x_purchase_order_ids.x_state", "compute": c("x_es_partner", "x_total_purchases_paid"), "store": True},
        {"model": "x_es_partner", "name": "x_total_purchases_due", "depends": "x_purchase_order_ids,x_purchase_order_ids.x_amount_due,x_purchase_order_ids.x_state", "compute": c("x_es_partner", "x_total_purchases_due"), "store": True},
        {"model": "x_es_partner", "name": "x_total_due", "depends": "x_total_sales_due,x_total_purchases_due,x_partner_type", "compute": c("x_es_partner", "x_total_due"), "store": True},
    ]

    for item in scalar_and_m2o:
        item["_pass"] = 2
    for item in o2m_and_related:
        item["_pass"] = 3
    for item in deferred_computes:
        item["_pass"] = 4

    return scalar_and_m2o + o2m_and_related + deferred_computes


def get_sequence_definitions() -> List[Dict[str, Any]]:
    return [
        {"code": "x_es_sale_order", "name": "Electrical Shop Sale Order Sequence", "prefix": "POS-%(year)s-", "padding": 5},
        {"code": "x_es_purchase_order", "name": "Electrical Shop Purchase Order Sequence", "prefix": "PUR-%(year)s-", "padding": 5},
        {"code": "x_es_damaged_item", "name": "Electrical Shop Damaged Item Sequence", "prefix": "DAM-%(year)s-", "padding": 5},
        {"code": "x_es_stock_transfer", "name": "Electrical Shop Stock Transfer Sequence", "prefix": "TRF-%(year)s-", "padding": 5},
        {"code": "x_es_product", "name": "Electrical Shop Product Code Sequence", "prefix": "PRD-", "padding": 5},
    ]


def get_acl_matrix() -> List[Tuple[str, Tuple[int, int, int, int], Tuple[int, int, int, int]]]:
    """(model_name, user_perms(r,w,c,u), manager_perms(r,w,c,u))"""
    return [
        ("x_es_partner", (1, 1, 1, 0), (1, 1, 1, 1)),
        ("x_es_product_category", (1, 1, 1, 0), (1, 1, 1, 1)),
        ("x_es_product_brand", (1, 1, 1, 0), (1, 1, 1, 1)),
        ("x_es_product", (1, 1, 1, 0), (1, 1, 1, 1)),
        ("x_es_stock_line", (1, 0, 0, 0), (1, 1, 1, 1)),
        ("x_es_location", (1, 0, 0, 0), (1, 1, 1, 1)),
        ("x_es_stock_transfer", (1, 1, 1, 0), (1, 1, 1, 1)),
        ("x_es_stock_transfer_line", (1, 1, 1, 1), (1, 1, 1, 1)),
        ("x_es_damaged_item", (1, 1, 1, 0), (1, 1, 1, 1)),
        ("x_es_purchase_order", (1, 1, 1, 0), (1, 1, 1, 1)),
        ("x_es_purchase_line", (1, 1, 1, 1), (1, 1, 1, 1)),
        ("x_es_sale_order", (1, 1, 1, 0), (1, 1, 1, 1)),
        ("x_es_sale_line", (1, 1, 1, 1), (1, 1, 1, 1)),
        ("x_es_payment_wizard", (1, 1, 1, 1), (1, 1, 1, 1)),
        ("x_es_barcode_label_wizard", (1, 1, 1, 1), (1, 1, 1, 1)),
        ("x_es_barcode_label_line", (1, 1, 1, 1), (1, 1, 1, 1)),
    ]


def get_qweb_report_definitions() -> Dict[str, Any]:
    paperformats = [
        {
            "name": "80mm Thermal Receipt (POS)",
            "default": False,
            "format": "custom",
            "page_height": 297,
            "page_width": 80,
            "orientation": "Portrait",
            "margin_top": 2,
            "margin_bottom": 2,
            "margin_left": 2,
            "margin_right": 2,
            "header_line": False,
            "header_spacing": 0,
            "disable_shrinking": True,
            "dpi": 96,
        },
        {
            "name": "38x25mm Barcode Label Sticker",
            "default": False,
            "format": "custom",
            "page_height": 25,
            "page_width": 38,
            "orientation": "Portrait",
            "margin_top": 1,
            "margin_bottom": 1,
            "margin_left": 1,
            "margin_right": 1,
            "header_line": False,
            "header_spacing": 0,
            "disable_shrinking": True,
            "dpi": 96,
        },
    ]

    pos_receipt_arch = """<?xml version="1.0"?>
<t t-name="x_electrical_shop.report_pos_receipt_template">
    <t t-call="web.basic_layout">
        <style type="text/css">
            html, body, body.container, main, .container, .article {
                margin: 0 !important;
                padding: 0 !important;
                width: 100% !important;
                max-width: 100% !important;
                background-color: #ffffff !important;
            }
            .es-receipt-page + .es-receipt-page {
                page-break-before: always;
            }
            .es-clean-table, .es-clean-table tr, .es-clean-table th, .es-clean-table td {
                border: none !important;
                box-shadow: none !important;
            }
        </style>
        <t t-foreach="docs" t-as="o">
            <div class="page es-receipt-page" style="width: 100%; box-sizing: border-box; font-family: 'DejaVu Sans', 'Liberation Sans', sans-serif; font-size: 8.5pt; line-height: 1.35; direction: rtl; color: #000000; padding: 0.5mm 0;">
                <div style="text-align: center; border-top: 1.2mm solid #111111; border-bottom: 0.4mm solid #111111; padding: 2mm 1mm; margin-bottom: 2.5mm;">
                    <div style="font-size: 12pt; font-weight: bold; color: #000000; line-height: 1.3;">
                        معرض الأجهزة والمعدات الكهربائية
                    </div>
                    <div t-if="o.x_selling_location_id" style="font-size: 8.2pt; font-weight: bold; color: #333333; margin-top: 0.8mm;">
                        <t t-out="o.x_selling_location_id.x_name"/>
                    </div>
                    <div t-if="o.env.company.phone or o.env.company.street" style="font-size: 7.5pt; color: #444444; margin-top: 0.8mm;">
                        <t t-if="o.env.company.street"><t t-out="o.env.company.street"/></t>
                        <t t-if="o.env.company.street and o.env.company.phone"> | </t>
                        <t t-if="o.env.company.phone">هاتف: <t t-out="o.env.company.phone"/></t>
                    </div>
                    <div style="margin-top: 1.5mm; text-align: center;">
                        <span style="display: inline-block; padding: 0.7mm 3.5mm; background-color: #111111; color: #ffffff; font-size: 7.2pt; font-weight: bold; border-radius: 0.7mm; white-space: nowrap;">
                            فاتورة بيع ضريبية مبسطة
                        </span>
                    </div>
                </div>

                <table class="es-clean-table" style="width: 100%; border-collapse: collapse; font-size: 8pt; margin-bottom: 2.5mm; border-bottom: 0.3mm dashed #666666;">
                    <tr style="border-bottom: 0.15mm solid #eeeeee !important;">
                        <td style="text-align: right; color: #555555; padding: 0.8mm 0; width: 35%;">رقم الفاتورة:</td>
                        <td style="text-align: left; font-weight: bold; color: #000000; padding: 0.8mm 0; width: 65%; direction: ltr;"><t t-out="o.x_name"/></td>
                    </tr>
                    <tr style="border-bottom: 0.15mm solid #eeeeee !important;">
                        <td style="text-align: right; color: #555555; padding: 0.8mm 0;">التاريخ والوقت:</td>
                        <td style="text-align: left; font-weight: bold; color: #000000; padding: 0.8mm 0; direction: ltr;"><t t-out="o.x_date.strftime('%Y-%m-%d %H:%M') if o.x_date else ''"/></td>
                    </tr>
                    <tr style="border-bottom: 0.15mm solid #eeeeee !important;">
                        <td style="text-align: right; color: #555555; padding: 0.8mm 0;">الفرع:</td>
                        <td style="text-align: left; font-weight: bold; color: #000000; padding: 0.8mm 0;"><t t-out="o.x_selling_location_id.x_name"/></td>
                    </tr>
                    <tr style="border-bottom: 0.15mm solid #eeeeee !important;">
                        <td style="text-align: right; color: #555555; padding: 0.8mm 0;">الكاشير / البائع:</td>
                        <td style="text-align: left; font-weight: bold; color: #000000; padding: 0.8mm 0;"><t t-out="o.x_user_id.name"/></td>
                    </tr>
                    <tr>
                        <td style="text-align: right; color: #555555; padding: 0.8mm 0 1.2mm 0;">العميل:</td>
                        <td style="text-align: left; font-weight: bold; color: #000000; padding: 0.8mm 0 1.2mm 0;"><t t-out="o.x_customer_id.x_name"/></td>
                    </tr>
                    <tr t-if="o.x_customer_id and o.x_customer_id.x_phone">
                        <td style="text-align: right; color: #555555; padding: 0 0 1.4mm 0;">هاتف العميل:</td>
                        <td style="text-align: left; font-weight: bold; color: #000000; padding: 0 0 1.4mm 0; direction: ltr;"><t t-out="o.x_customer_id.x_phone"/></td>
                    </tr>
                </table>

                <table class="es-clean-table" style="width: 100%; border-collapse: collapse; font-size: 7.8pt; margin-bottom: 2.5mm; table-layout: fixed;">
                    <thead>
                        <tr style="background-color: #111111; color: #ffffff;">
                            <th style="text-align: right; vertical-align: middle; padding: 1.4mm 1mm; font-weight: bold; width: 44%; color: #ffffff;">الصنف</th>
                            <th style="text-align: center; vertical-align: middle; padding: 1.4mm 0.4mm; font-weight: bold; width: 13%; color: #ffffff;">الكمية</th>
                            <th style="text-align: left; vertical-align: middle; padding: 1.4mm 0.8mm; font-weight: bold; width: 21%; color: #ffffff;">السعر</th>
                            <th style="text-align: left; vertical-align: middle; padding: 1.4mm 1mm; font-weight: bold; width: 22%; color: #ffffff;">الإجمالي</th>
                        </tr>
                    </thead>
                    <tbody>
                        <t t-foreach="o.x_line_ids" t-as="line">
                            <tr style="border-bottom: 0.25mm solid #dddddd !important;">
                                <td style="text-align: right; vertical-align: middle; padding: 1.3mm 0.8mm; font-weight: bold; word-wrap: break-word;">
                                    <t t-out="line.x_product_id.x_name"/>
                                </td>
                                <td style="text-align: center; vertical-align: middle; padding: 1.3mm 0.4mm; font-weight: bold;">
                                    <t t-out="int(line.x_qty) if line.x_qty and float(line.x_qty).is_integer() else line.x_qty"/>
                                </td>
                                <td style="text-align: left; vertical-align: middle; padding: 1.3mm 0.6mm; direction: ltr; white-space: nowrap;">
                                    <t t-out="'{:,.2f}'.format(line.x_unit_price or 0.0)"/>
                                </td>
                                <td style="text-align: left; vertical-align: middle; padding: 1.3mm 0.8mm; font-weight: bold; direction: ltr; white-space: nowrap;">
                                    <t t-out="'{:,.2f}'.format(line.x_subtotal or 0.0)"/>
                                </td>
                            </tr>
                        </t>
                    </tbody>
                </table>

                <div style="background-color: #f4f4f4; border: 0.35mm solid #111111; border-radius: 1mm; padding: 1.8mm 2.2mm; margin-bottom: 2.5mm;">
                    <table class="es-clean-table" style="width: 100%; border-collapse: collapse;">
                        <tr style="border-bottom: 0.3mm solid #bbbbbb !important;">
                            <td style="text-align: right; padding: 0.8mm 0 1.2mm 0; font-size: 10pt; font-weight: bold; width: 46%;">الإجمالي النهائي:</td>
                            <td style="text-align: left; padding: 0.8mm 0 1.2mm 0; font-size: 10.5pt; font-weight: bold; width: 54%;"><t t-out="'{:,.2f}'.format(o.x_total_amount or 0.0)"/> ج.م</td>
                        </tr>
                        <tr>
                            <td style="text-align: right; padding: 1mm 0 0.5mm 0; font-size: 8.5pt; font-weight: bold; color: #333333;">المدفوع:</td>
                            <td style="text-align: left; padding: 1mm 0 0.5mm 0; font-size: 8.5pt; font-weight: bold;"><t t-out="'{:,.2f}'.format(o.x_amount_paid or 0.0)"/> ج.م</td>
                        </tr>
                        <tr>
                            <td style="text-align: right; padding: 0.5mm 0; font-size: 8.5pt; font-weight: bold; color: #333333;">المتبقي:</td>
                            <td style="text-align: left; padding: 0.5mm 0; font-size: 8.5pt; font-weight: bold;"><t t-out="'{:,.2f}'.format(o.x_amount_due or 0.0)"/> ج.م</td>
                        </tr>
                        <tr>
                            <td style="text-align: right; padding: 0.8mm 0 0.2mm 0; font-size: 8pt; font-weight: bold; color: #333333;">حالة السداد:</td>
                            <td style="text-align: left; padding: 0.8mm 0 0.2mm 0; font-size: 8pt; font-weight: bold;">
                                <t t-if="o.x_payment_state == 'paid'">
                                    <span style="display: inline-block; background-color: #111111; color: #ffffff; padding: 0.5mm 2mm; border-radius: 0.6mm;">تم السداد بالكامل</span>
                                </t>
                                <t t-if="o.x_payment_state == 'partial'">
                                    <span style="display: inline-block; border: 0.25mm solid #111111; padding: 0.4mm 2mm; border-radius: 0.6mm;">سداد جزئي</span>
                                </t>
                                <t t-if="o.x_payment_state == 'not_paid'">
                                    <span style="display: inline-block; border: 0.25mm dashed #111111; padding: 0.4mm 2mm; border-radius: 0.6mm;">غير مدفوع</span>
                                </t>
                            </td>
                        </tr>
                    </table>
                </div>

                <div style="text-align: center; margin-top: 2mm;">
                    <img t-att-src="'/report/barcode/?barcode_type=Code128&amp;value=%s&amp;width=280&amp;height=44' % (o.x_name or '')"
                         style="width: 52mm; height: 9mm; margin: 0 auto; display: block;" alt="Barcode"/>
                    <div style="font-family: 'DejaVu Sans Mono', monospace; font-size: 7.5pt; margin-top: 0.6mm; font-weight: bold; text-align: center; direction: ltr;">
                        <t t-out="o.x_name"/>
                    </div>
                </div>

                <div style="text-align: center; margin-top: 2.2mm; border-top: 0.3mm dashed #666666; padding-top: 1.5mm; font-size: 7.5pt; color: #333333; line-height: 1.4;">
                    <div style="font-weight: bold; font-size: 8pt; color: #000000;">شكراً لزيارتكم ونسعد بخدمتكم دائماً</div>
                    <div style="margin-top: 0.4mm;">البضاعة المباعة تُستبدل أو تُسترجع خلال 14 يوماً بأصل الفاتورة</div>
                </div>
            </div>
        </t>
    </t>
</t>"""

    subtemplate_arch = """<?xml version="1.0"?>
<t t-name="x_electrical_shop.report_single_barcode_label_subtemplate">
    <t t-set="bc_val" t-value="product.x_barcode or product.x_code or ''"/>
    <t t-set="p_val" t-value="float(product.x_sale_price or 0.0)"/>
    <div class="page es-label-page" style="width: 35.4mm; height: 22mm; margin: 0.2mm auto 0 auto; box-sizing: border-box; border: 0.28mm solid #111111; border-radius: 1mm; padding: 0.6mm 1mm 0.7mm 1mm; font-family: 'DejaVu Sans', 'Liberation Sans', sans-serif; direction: rtl; color: #000000; background-color: #ffffff; overflow: hidden; page-break-inside: avoid;">
        <table class="es-clean-table" style="width: 100%; height: 20.3mm; border-collapse: collapse; table-layout: fixed; border: none !important;">
            <tr>
                <td style="text-align: center; vertical-align: middle; height: 6.2mm; max-height: 6.2mm; overflow: hidden; padding: 0 0 0.4mm 0; border-top: none !important; border-left: none !important; border-right: none !important; border-bottom: 0.2mm solid #cccccc !important;">
                    <div style="font-size: 6.8pt; font-weight: bold; line-height: 1.25; max-height: 5.6mm; overflow: hidden; color: #000000;">
                        <t t-out="product.x_name"/>
                    </div>
                </td>
            </tr>
            <tr>
                <td style="text-align: center; vertical-align: middle; height: 8.6mm; padding: 0.4mm 0 0.2mm 0; border: none !important;">
                    <img t-if="bc_val"
                         t-att-src="'/report/barcode/?barcode_type=Code128&amp;value=%s&amp;width=360&amp;height=65' % bc_val"
                         style="width: 32mm; height: 7.6mm; display: block; margin: 0 auto;" alt="Barcode"/>
                </td>
            </tr>
            <tr>
                <td style="vertical-align: middle; padding: 0.2mm 0 0 0; height: 5.1mm; border: none !important;">
                    <table class="es-clean-table" style="width: 100%; border-collapse: collapse; table-layout: fixed; border: none !important;">
                        <tr>
                            <td style="text-align: right; vertical-align: middle; width: 45%; padding: 0; border: none !important;">
                                <span style="display: inline-block; background-color: #111111; color: #ffffff; padding: 0.4mm 1mm 0.55mm 1mm; border-radius: 0.65mm; font-size: 6.2pt; font-weight: bold; white-space: nowrap; line-height: 1.2;">
                                    <t t-out="('{:,.0f}' if p_val.is_integer() else '{:,.2f}').format(p_val)"/> ج.م
                                </span>
                            </td>
                            <td style="text-align: left; vertical-align: middle; width: 55%; padding: 0 1.5mm 0 0; direction: ltr; font-family: 'DejaVu Sans Mono', monospace; font-size: 5.1pt; font-weight: bold; color: #222222; white-space: nowrap; overflow: hidden; border: none !important;">
                                <t t-out="bc_val"/>
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </div>
</t>"""

    wizard_barcode_arch = """<?xml version="1.0"?>
<t t-name="x_electrical_shop.report_product_barcode_template">
    <t t-call="web.basic_layout">
        <style type="text/css">
            html, body, body.container, main, .container, .article {
                margin: 0 !important;
                padding: 0 !important;
                width: 100% !important;
                max-width: 100% !important;
                background-color: #ffffff !important;
            }
            .es-labels-container > .es-label-page + .es-label-page {
                page-break-before: always;
            }
            .es-clean-table, .es-clean-table tr, .es-clean-table th, .es-clean-table td {
                border: none !important;
                box-shadow: none !important;
            }
        </style>
        <div class="es-labels-container">
            <t t-foreach="docs" t-as="wizard">
                <t t-if="wizard.x_product_id and wizard.x_qty_to_print and wizard.x_qty_to_print &gt; 0">
                    <t t-set="product" t-value="wizard.x_product_id"/>
                    <t t-foreach="range(int(wizard.x_qty_to_print))" t-as="i">
                        <t t-call="x_electrical_shop.report_single_barcode_label_subtemplate"/>
                    </t>
                </t>
                <t t-foreach="wizard.x_line_ids" t-as="line">
                    <t t-if="line.x_product_id and line.x_qty and line.x_qty &gt; 0">
                        <t t-set="product" t-value="line.x_product_id"/>
                        <t t-foreach="range(int(line.x_qty))" t-as="j">
                            <t t-call="x_electrical_shop.report_single_barcode_label_subtemplate"/>
                        </t>
                    </t>
                </t>
            </t>
        </div>
    </t>
</t>"""

    direct_barcode_arch = """<?xml version="1.0"?>
<t t-name="x_electrical_shop.report_single_product_barcode_template">
    <t t-call="web.basic_layout">
        <style type="text/css">
            html, body, body.container, main, .container, .article {
                margin: 0 !important;
                padding: 0 !important;
                width: 100% !important;
                max-width: 100% !important;
                background-color: #ffffff !important;
            }
            .es-labels-container > .es-label-page + .es-label-page {
                page-break-before: always;
            }
            .es-clean-table, .es-clean-table tr, .es-clean-table th, .es-clean-table td {
                border: none !important;
                box-shadow: none !important;
            }
        </style>
        <div class="es-labels-container">
            <t t-foreach="docs" t-as="product">
                <t t-call="x_electrical_shop.report_single_barcode_label_subtemplate"/>
            </t>
        </div>
    </t>
</t>"""

    templates = [
        {"key": f"{MODULE_NS}.report_pos_receipt_template", "name": "Electrical Shop POS Receipt Template", "arch": pos_receipt_arch},
        {"key": f"{MODULE_NS}.report_single_barcode_label_subtemplate", "name": "Electrical Shop Single Barcode Label Subtemplate", "arch": subtemplate_arch},
        {"key": f"{MODULE_NS}.report_product_barcode_template", "name": "Electrical Shop Batch Barcode Label Template", "arch": wizard_barcode_arch},
        {"key": f"{MODULE_NS}.report_single_product_barcode_template", "name": "Electrical Shop Direct Product Barcode Template", "arch": direct_barcode_arch},
    ]

    reports = [
        {
            "name": "إيصال استلام حراري (80mm)",
            "model": "x_es_sale_order",
            "report_name": f"{MODULE_NS}.report_pos_receipt_template",
            "paperformat": "80mm Thermal Receipt (POS)",
            "print_report_name": "'إيصال_' + (object.x_name or 'طلب')",
            "bind": True,
        },
        {
            "name": "طباعة لاصقات الباركود (38x25mm)",
            "model": "x_es_barcode_label_wizard",
            "report_name": f"{MODULE_NS}.report_product_barcode_template",
            "paperformat": "38x25mm Barcode Label Sticker",
            "print_report_name": "'باركود_ملصقات'",
            "bind": False,
        },
        {
            "name": "طباعة لاصقة باركود واحدة",
            "model": "x_es_product",
            "report_name": f"{MODULE_NS}.report_single_product_barcode_template",
            "paperformat": "38x25mm Barcode Label Sticker",
            "print_report_name": "'باركود_' + (object.x_name or 'منتج')",
            "bind": True,
        },
    ]

    return {"paperformats": paperformats, "templates": templates, "reports": reports}


def get_clean_ui_extension_views() -> List[Dict[str, Any]]:
    """
    Return QWeb extension views that hide AI chat, messaging/chatter, Studio promo,
    and external Odoo.com links from regular (non-admin) users while preserving full
    administrator access (`session_info.is_system`).
    """
    webclient_clean_ui_arch = """<?xml version="1.0"?>
<data>
    <xpath expr="//t[@t-call='web.conditional_assets_tests']" position="after">
        <t t-if="not session_info.get('is_system')">
            <style type="text/css">
                .o-mail-Form-chatter,
                .o-mail-ChatterContainer,
                .o-mail-Chatter,
                .o-mail-ActionPanel-chatter,
                .o-mail-ChatHub,
                .o_ai_icon,
                .o_ai_prompt,
                .o-mail-MessagingMenu,
                .o-mail-ActivityMenu,
                a[href*="odoo.com"],
                .o_doc_link,
                .o_brand_promotion {
                    display: none !important;
                }
            </style>
            <script type="text/javascript">
                (function () {
                    "use strict";
                    try {
                        var si = window.odoo ? window.odoo.__session_info__ : null;
                        if (!si || si.is_system) {
                            return;
                        }
                        var BRAND_NAME = "\u0645\u0639\u0631\u0636 \u0627\u0644\u0623\u062c\u0647\u0632\u0629 \u0627\u0644\u0643\u0647\u0631\u0628\u0627\u0626\u064a\u0629";
                        var BLOCKED_SYSTRAY = [
                            "ai.systray_action",
                            "mail.messaging_menu",
                            "mail.activity_menu",
                            "discuss.CallMenu",
                            "PromoteStudioSystrayItem",
                            "StudioSystrayItem",
                            "web.debug_mode_menu",
                            "saas_trial.rolling_release_systray"
                        ];
                        var BLOCKED_USER_MENU = [
                            "documentation",
                            "support",
                            "odoo_account",
                            "mysubscription_user_menu",
                            "install_pwa",
                            "shortcuts",
                            "im_status",
                            "share_url",
                            "separator",
                            "separator3",
                            "web_mobile.shortcut",
                            "web_mobile.switch"
                        ];
                        var BLOCKED_MAIN = [
                            "mail.ChatHub"
                        ];

                        function stripCategory(rootReg, catName, blockedKeys) {
                            if (!rootReg || !rootReg.category) {
                                return;
                            }
                            var cat = rootReg.category(catName);
                            blockedKeys.forEach(function (k) {
                                if (cat.contains(k)) {
                                    cat.remove(k);
                                }
                            });
                            if (cat.addEventListener) {
                                cat.addEventListener("UPDATE", function (ev) {
                                    var detail = ev ? ev.detail : null;
                                    if (!detail || detail.operation !== "add") {
                                        return;
                                    }
                                    if (blockedKeys.indexOf(detail.key) !== -1) {
                                        cat.remove(detail.key);
                                    }
                                });
                            }
                        }

                        function applyRegistryCleanups() {
                            var loader = window.odoo ? window.odoo.loader : null;
                            if (!loader || !loader.modules) {
                                return;
                            }
                            var regMod = loader.modules.get("@web/core/registry");
                            if (!regMod || !regMod.registry) {
                                return;
                            }
                            var reg = regMod.registry;
                            stripCategory(reg, "systray", BLOCKED_SYSTRAY);
                            stripCategory(reg, "user_menuitems", BLOCKED_USER_MENU);
                            stripCategory(reg, "main_components", BLOCKED_MAIN);
                        }

                        applyRegistryCleanups();

                        function cleanTitle() {
                            var t = document.title || "";
                            if (t.indexOf("Odoo") !== -1) {
                                document.title = t.replace(/Odoo/g, BRAND_NAME);
                            } else if (!t) {
                                document.title = BRAND_NAME;
                            }
                        }

                        if (document.readyState === "loading") {
                            document.addEventListener("DOMContentLoaded", function () {
                                cleanTitle();
                                var titleEl = document.querySelector("title");
                                if (titleEl) {
                                    if (window.MutationObserver) {
                                        new window.MutationObserver(cleanTitle).observe(titleEl, {
                                            childList: true,
                                            characterData: true,
                                            subtree: true
                                        });
                                    }
                                }
                            });
                        } else {
                            cleanTitle();
                        }
                    } catch (_err) {
                        // Never block Odoo webclient boot
                    }
                })();
            </script>
        </t>
    </xpath>
</data>"""

    login_hide_odoo_arch = """<?xml version="1.0"?>
<data>
    <xpath expr="//a[contains(@href, 'odoo.com')]" position="replace"/>
</data>"""

    return [
        {
            "key": f"{MODULE_NS}.webclient_regular_user_clean_ui",
            "name": "Electrical Shop: Regular User Clean UI",
            "inherit_key": "web.webclient_bootstrap",
            "arch": webclient_clean_ui_arch,
        },
        {
            "key": f"{MODULE_NS}.login_hide_odoo_link",
            "name": "Electrical Shop: Hide Odoo Link on Login",
            "inherit_key": "web.login_layout",
            "arch": login_hide_odoo_arch,
        },
    ]


def get_button_server_actions() -> List[Dict[str, Any]]:
    """
    Return the 16 button server action definitions.
    All Python blocks use safe_eval globals (`env`, `record`, `UserError`, `datetime`).
    """
    return [
        {
            "key": "product_print_barcode",
            "name": "[ES] طباعة باركود المنتج",
            "model": "x_es_product",
            "code": """
action = {
    'name': 'طباعة باركود المنتج',
    'type': 'ir.actions.act_window',
    'res_model': 'x_es_barcode_label_wizard',
    'view_mode': 'form',
    'target': 'new',
    'context': {
        'default_x_product_id': record.id,
        'default_x_qty_to_print': 1,
    },
}
""".strip(),
        },
        {
            "key": "purchase_confirm",
            "name": "[ES] تأكيد الاستلام وتحديث التكلفة (AVCO)",
            "model": "x_es_purchase_order",
            "code": """
for order in records:
    if order.x_state != 'draft':
        raise UserError('يمكن تأكيد الفواتير في حالة المسودة فقط.')
    if not order.x_line_ids:
        raise UserError('لا يمكن تأكيد فاتورة شراء فارغة بدون منتجات.')
    if not order.x_receiving_location_id:
        raise UserError('يرجى تحديد موقع الاستلام قبل التأكيد.')

    # Pass 1: Validate all lines and aggregate quantities/values per product
    qty_by_product = {}
    val_by_product = {}
    sale_price_by_product = {}
    products_by_id = {}
    for line in order.x_line_ids:
        product = line.x_product_id
        purchased_qty = line.x_qty or 0.0
        if purchased_qty <= 0:
            raise UserError('الكمية المشتراة يجب أن تكون أكبر من صفر للمنتج: ' + (product.x_name or ''))
        purchase_unit_price = line.x_unit_price or 0.0
        if purchase_unit_price < 0:
            raise UserError('سعر الشراء لا يمكن أن يكون سالباً للمنتج: ' + (product.x_name or ''))
        if (line.x_sale_price or 0.0) < 0:
            raise UserError('سعر البيع المقترح لا يمكن أن يكون سالباً للمنتج: ' + (product.x_name or ''))
        pid = product.id
        products_by_id[pid] = product
        qty_by_product[pid] = qty_by_product.get(pid, 0.0) + purchased_qty
        val_by_product[pid] = val_by_product.get(pid, 0.0) + (purchased_qty * purchase_unit_price)
        if line.x_sale_price and line.x_sale_price > 0:
            sale_price_by_product[pid] = line.x_sale_price

    # Pass 2: Apply stock updates and AVCO recalculation atomically
    StockLine = env['x_es_stock_line'].sudo()
    for pid, purchased_qty in qty_by_product.items():
        product = products_by_id[pid]
        new_purchase_value = val_by_product[pid]
        current_total_qty = product.x_total_qty or 0.0
        current_cost = product.x_cost_price or 0.0
        new_total_qty = current_total_qty + purchased_qty
        if new_total_qty > 0:
            current_inventory_value = max(0.0, current_total_qty) * current_cost
            new_avco_cost = (current_inventory_value + new_purchase_value) / new_total_qty
        else:
            new_avco_cost = new_purchase_value / purchased_qty

        stock_line = StockLine.search([
            ('x_product_id', '=', pid),
            ('x_location_id', '=', order.x_receiving_location_id.id),
        ], limit=1)
        if stock_line:
            stock_line.write({'x_qty': (stock_line.x_qty or 0.0) + purchased_qty})
        else:
            StockLine.create({
                'x_product_id': pid,
                'x_location_id': order.x_receiving_location_id.id,
                'x_qty': purchased_qty,
            })

        product_vals = {'x_cost_price': round(new_avco_cost, 2)}
        if pid in sale_price_by_product:
            product_vals['x_sale_price'] = sale_price_by_product[pid]
        product.write(product_vals)

    order.write({
        'x_state': 'confirmed',
        'x_confirmed_date': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    })
    order.message_post(body='تم تأكيد فاتورة الشراء وتحديث المخزون ومتوسط التكلفة (AVCO).')
""".strip(),
        },
        {
            "key": "purchase_register_payment",
            "name": "[ES] تسجيل دفعة مورد",
            "model": "x_es_purchase_order",
            "code": """
action = {
    'name': 'تسجيل دفعة مورد',
    'type': 'ir.actions.act_window',
    'res_model': 'x_es_payment_wizard',
    'view_mode': 'form',
    'target': 'new',
    'context': {
        'default_x_payment_type': 'purchase',
        'default_x_purchase_order_id': record.id,
        'default_x_payment_amount': record.x_amount_due,
    },
}
""".strip(),
        },
        {
            "key": "purchase_cancel",
            "name": "[ES] إلغاء فاتورة الشراء",
            "model": "x_es_purchase_order",
            "code": """
for order in records:
    if order.x_state == 'confirmed':
        raise UserError('لا يمكن إلغاء فاتورة شراء مؤكدة بعد استلام المخزون.')
    order.write({
        'x_state': 'cancelled',
        'x_amount_paid': 0.0,
    })
""".strip(),
        },
        {
            "key": "purchase_reset_draft",
            "name": "[ES] إعادة فاتورة الشراء إلى مسودة",
            "model": "x_es_purchase_order",
            "code": """
for order in records:
    if order.x_state != 'cancelled':
        raise UserError('يمكن إعادة الفواتير الملغاة فقط إلى المسودة.')
    order.write({
        'x_state': 'draft',
        'x_amount_paid': 0.0,
    })
""".strip(),
        },
        {
            "key": "sale_complete",
            "name": "[ES] إتمام البيع وخصم المخزون",
            "model": "x_es_sale_order",
            "code": """
for order in records:
    if order.x_state != 'draft':
        raise UserError('يمكن إتمام الفواتير في حالة المسودة فقط.')
    if not order.x_line_ids:
        raise UserError('لا يمكن إتمام فاتورة بيع فارغة بدون منتجات.')
    if not order.x_selling_location_id:
        raise UserError('يرجى تحديد فرع البيع قبل إتمام الفاتورة.')

    # Aggregate quantities per product to catch duplicate lines accurately
    qty_by_product = {}
    products_by_id = {}
    for line in order.x_line_ids:
        if (line.x_qty or 0.0) <= 0:
            raise UserError('الكمية يجب أن تكون أكبر من صفر للمنتج: ' + (line.x_product_id.x_name or ''))
        pid = line.x_product_id.id
        products_by_id[pid] = line.x_product_id
        qty_by_product[pid] = qty_by_product.get(pid, 0.0) + line.x_qty

    insufficient = []
    stock_map = {}
    StockLine = env['x_es_stock_line'].sudo()
    for pid, req_qty in qty_by_product.items():
        stock_line = StockLine.search([
            ('x_product_id', '=', pid),
            ('x_location_id', '=', order.x_selling_location_id.id),
        ], limit=1)
        avail = stock_line.x_qty if stock_line else 0.0
        stock_map[pid] = (stock_line, avail)
        if avail < req_qty:
            prod = products_by_id[pid]
            insufficient.append('• [' + (prod.x_name or '') + ']: المطلوب (' + str(req_qty) + ') — المتوفر (' + str(avail) + ')')

    if insufficient:
        raise UserError('لا يوجد رصيد كافٍ في [' + (order.x_selling_location_id.x_name or '') + '] لإتمام الفاتورة:\\n' + '\\n'.join(insufficient))

    for pid, req_qty in qty_by_product.items():
        stock_line, avail = stock_map[pid]
        stock_line.write({'x_qty': avail - req_qty})

    # Freeze AVCO cost on each sale line before transitioning out of draft
    for line in order.x_line_ids:
        line.write({'x_unit_cost': round(line.x_product_id.x_cost_price or 0.0, 2)})

    order.write({
        'x_state': 'completed',
        'x_completed_date': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    })
    order.message_post(body='تم إتمام الفاتورة وخصم المخزون بنجاح.')
""".strip(),
        },
        {
            "key": "sale_register_payment",
            "name": "[ES] تسجيل دفعة عميل",
            "model": "x_es_sale_order",
            "code": """
action = {
    'name': 'تسجيل دفعة عميل',
    'type': 'ir.actions.act_window',
    'res_model': 'x_es_payment_wizard',
    'view_mode': 'form',
    'target': 'new',
    'context': {
        'default_x_payment_type': 'sale',
        'default_x_sale_order_id': record.id,
        'default_x_payment_amount': record.x_amount_due,
    },
}
""".strip(),
        },
        {
            "key": "sale_print_receipt",
            "name": "[ES] طباعة إيصال حراري (80mm)",
            "model": "x_es_sale_order",
            "code": """
report = env['ir.actions.report'].search([
    ('report_name', '=', 'x_electrical_shop.report_pos_receipt_template')
], limit=1)
if not report:
    raise UserError('لم يتم العثور على قالب الإيصال الحراري.')
action = report.report_action(record)
""".strip(),
        },
        {
            "key": "sale_cancel",
            "name": "[ES] إلغاء فاتورة البيع وإرجاع المخزون",
            "model": "x_es_sale_order",
            "code": """
if not (env.su or env.user.has_group('x_electrical_shop.group_es_manager') or env.user.has_group('base.group_system')):
    raise UserError('صلاحية إلغاء فواتير البيع المكتملة مقتصرة على مدير النظام فقط.')
StockLine = env['x_es_stock_line'].sudo()
for order in records:
    if order.x_state == 'draft':
        raise UserError('لا يمكن إلغاء فاتورة مسودة، يمكنك حذفها أو تعديلها مباشرة.')
    if order.x_state == 'cancelled':
        raise UserError('هذه الفاتورة ملغاة بالفعل.')
    if order.x_state == 'completed':
        qty_by_product = {}
        for line in order.x_line_ids:
            pid = line.x_product_id.id
            qty_by_product[pid] = qty_by_product.get(pid, 0.0) + (line.x_qty or 0.0)
        for pid, ret_qty in qty_by_product.items():
            stock_line = StockLine.search([
                ('x_product_id', '=', pid),
                ('x_location_id', '=', order.x_selling_location_id.id),
            ], limit=1)
            if stock_line:
                stock_line.write({'x_qty': (stock_line.x_qty or 0.0) + ret_qty})
            else:
                StockLine.create({
                    'x_product_id': pid,
                    'x_location_id': order.x_selling_location_id.id,
                    'x_qty': ret_qty,
                })
        order.message_post(body='تم إلغاء الفاتورة وإعادة الكميات إلى المخزن وتصفير المدفوعات المسجلة.')
    order.write({
        'x_state': 'cancelled',
        'x_amount_paid': 0.0,
    })
""".strip(),
        },
        {
            "key": "sale_reset_draft",
            "name": "[ES] إعادة فاتورة البيع إلى مسودة",
            "model": "x_es_sale_order",
            "code": """
if not (env.su or env.user.has_group('x_electrical_shop.group_es_manager') or env.user.has_group('base.group_system')):
    raise UserError('صلاحية إعادة الفاتورة الملغاة إلى مسودة مقتصرة على مدير النظام فقط.')
for order in records:
    if order.x_state != 'cancelled':
        raise UserError('يمكن إعادة الفواتير الملغاة فقط إلى المسودة.')
    order.write({
        'x_state': 'draft',
        'x_amount_paid': 0.0,
    })
""".strip(),
        },
        {
            "key": "transfer_confirm",
            "name": "[ES] تأكيد التحويل المخزني",
            "model": "x_es_stock_transfer",
            "code": """
for transfer in records:
    if transfer.x_state != 'draft':
        raise UserError('يمكن تأكيد التحويلات في حالة "مسودة" فقط.')
    if not transfer.x_line_ids:
        raise UserError('يرجى إضافة منتج واحد على الأقل قبل التأكيد.')
    if transfer.x_from_location_id.id == transfer.x_to_location_id.id:
        raise UserError('يجب أن يكون الموقع المصدر مختلفاً تماماً عن الموقع الوجهة.')

    qty_by_product = {}
    products_by_id = {}
    for line in transfer.x_line_ids:
        if (line.x_qty or 0.0) <= 0:
            raise UserError('الكمية يجب أن تكون أكبر من صفر للمنتج: ' + (line.x_product_id.x_name or ''))
        pid = line.x_product_id.id
        products_by_id[pid] = line.x_product_id
        qty_by_product[pid] = qty_by_product.get(pid, 0.0) + line.x_qty

    src_map = {}
    StockLine = env['x_es_stock_line'].sudo()
    for pid, req_qty in qty_by_product.items():
        src_line = StockLine.search([
            ('x_product_id', '=', pid),
            ('x_location_id', '=', transfer.x_from_location_id.id),
        ], limit=1)
        avail = src_line.x_qty if src_line else 0.0
        if req_qty > avail:
            prod = products_by_id[pid]
            raise UserError(
                'رصيد المنتج [' + (prod.x_name or '') + '] في [' + (transfer.x_from_location_id.x_name or '') + '] غير كافٍ!\\n'
                + 'المتوفر حالياً: ' + str(avail) + ' | المطلوب تحويله: ' + str(req_qty)
            )
        src_map[pid] = (src_line, avail)

    for pid, req_qty in qty_by_product.items():
        src_line, avail = src_map[pid]
        src_line.write({'x_qty': avail - req_qty})

        dst_line = StockLine.search([
            ('x_product_id', '=', pid),
            ('x_location_id', '=', transfer.x_to_location_id.id),
        ], limit=1)
        if dst_line:
            dst_line.write({'x_qty': (dst_line.x_qty or 0.0) + req_qty})
        else:
            StockLine.create({
                'x_product_id': pid,
                'x_location_id': transfer.x_to_location_id.id,
                'x_qty': req_qty,
            })

    transfer.write({'x_state': 'done'})
    transfer.message_post(body='تم تنفيذ التحويل المخزني بنجاح.')
""".strip(),
        },
        {
            "key": "transfer_cancel",
            "name": "[ES] إلغاء التحويل المخزني",
            "model": "x_es_stock_transfer",
            "code": """
for transfer in records:
    if transfer.x_state == 'done':
        raise UserError('لا يمكن إلغاء تحويل تم إتمامه بالفعل. يمكنك إنشاء تحويل عكسي.')
    transfer.write({'x_state': 'cancelled'})
""".strip(),
        },
        {
            "key": "transfer_reset_draft",
            "name": "[ES] إعادة التحويل المخزني إلى مسودة",
            "model": "x_es_stock_transfer",
            "code": """
for transfer in records:
    if transfer.x_state != 'cancelled':
        raise UserError('يمكن إعادة التحويلات الملغاة فقط إلى المسودة.')
    transfer.write({'x_state': 'draft'})
""".strip(),
        },
        {
            "key": "damaged_confirm",
            "name": "[ES] تأكيد خصم التالف من المخزون",
            "model": "x_es_damaged_item",
            "code": """
for rec in records:
    if rec.x_state != 'draft':
        raise UserError('تم خصم هذا السجل بالفعل.')
    if (rec.x_qty_damaged or 0.0) <= 0:
        raise UserError('الكمية التالفة يجب أن تكون أكبر من صفر.')

    StockLine = env['x_es_stock_line'].sudo()
    stock_line = StockLine.search([
        ('x_product_id', '=', rec.x_product_id.id),
        ('x_location_id', '=', rec.x_location_id.id),
    ], limit=1)
    available = stock_line.x_qty if stock_line else 0.0
    if rec.x_qty_damaged > available:
        raise UserError(
            'لا يمكن إتمام الخصم!\\n'
            + 'الكمية التالفة المطلوبة: ' + str(rec.x_qty_damaged) + '\\n'
            + 'المتوفر الفعلي في [' + (rec.x_location_id.x_name or '') + ']: ' + str(available)
        )

    stock_line.write({'x_qty': available - rec.x_qty_damaged})
    rec.write({
        'x_state': 'deducted',
        'x_confirmed_date': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'x_confirmed_by_id': env.user.id,
    })
    rec.message_post(body='تم تأكيد خصم الكمية التالفة من المخزون بنجاح.')
""".strip(),
        },
        {
            "key": "payment_confirm",
            "name": "[ES] تأكيد السداد وحفظ الدفعة",
            "model": "x_es_payment_wizard",
            "code": """
pay_amt = round(record.x_payment_amount or 0.0, 2)
if pay_amt <= 0.0:
    raise UserError('مبلغ الدفعة يجب أن يكون أكبر من صفر.')

method_labels = {
    'cash': 'نقدي / كاش',
    'card': 'بطاقة ائتمان / فيزا',
    'wallet': 'محفظة إلكترونية (فودافون كاش / إنستاباي)',
    'bank': 'تحويل بنكي',
}
method_name = method_labels.get(record.x_payment_method, record.x_payment_method or '')

if record.x_payment_type == 'sale':
    order = record.x_sale_order_id
    if not order:
        raise UserError('يرجى تحديد فاتورة البيع أولاً.')
    if order.x_state != 'completed':
        raise UserError('لا يمكن تسجيل دفعة إلا على فاتورة بيع مكتملة فقط.')
    due = round(order.x_amount_due or 0.0, 2)
    if due <= 0.0:
        raise UserError('هذه الفاتورة مسددة بالكامل ولا يوجد عليها مبلغ متبقٍ.')
    if pay_amt > due + 0.005:
        raise UserError('المبلغ المدفوع (' + ('{:,.2f}'.format(pay_amt)) + ') يتجاوز المتبقي على الفاتورة (' + ('{:,.2f}'.format(due)) + ').')
    total = round(order.x_total_amount or 0.0, 2)
    new_paid = min(total, round((order.x_amount_paid or 0.0) + pay_amt, 2))
    order.write({'x_amount_paid': new_paid})
    cur_sym = (order.x_currency_id.symbol or 'ج.م') if order.x_currency_id else 'ج.م'
    lines = [
        'تم تسجيل دفعة عميل: ' + ('{:,.2f}'.format(pay_amt)) + ' ' + cur_sym,
        'طريقة الدفع: ' + method_name,
        'المتبقي الجديد: ' + ('{:,.2f}'.format(round(order.x_amount_due or 0.0, 2))) + ' ' + cur_sym,
        'بواسطة: ' + (env.user.name or ''),
    ]
    if record.x_note:
        lines.append('ملاحظات: ' + record.x_note)
    order.message_post(body='\\n'.join(lines))
elif record.x_payment_type == 'purchase':
    order = record.x_purchase_order_id
    if not order:
        raise UserError('يرجى تحديد فاتورة الشراء أولاً.')
    if order.x_state != 'confirmed':
        raise UserError('لا يمكن تسجيل سداد إلا على فاتورة شراء مؤكدة فقط.')
    due = round(order.x_amount_due or 0.0, 2)
    if due <= 0.0:
        raise UserError('هذه الفاتورة مسددة بالكامل ولا يوجد عليها مبلغ متبقٍ للمورد.')
    if pay_amt > due + 0.005:
        raise UserError('المبلغ المدفوع (' + ('{:,.2f}'.format(pay_amt)) + ') يتجاوز المتبقي للمورد (' + ('{:,.2f}'.format(due)) + ').')
    total = round(order.x_total_amount or 0.0, 2)
    new_paid = min(total, round((order.x_amount_paid or 0.0) + pay_amt, 2))
    order.write({'x_amount_paid': new_paid})
    cur_sym = (order.x_currency_id.symbol or 'ج.م') if order.x_currency_id else 'ج.م'
    lines = [
        'تم تسجيل سداد للمورد: ' + ('{:,.2f}'.format(pay_amt)) + ' ' + cur_sym,
        'طريقة الدفع: ' + method_name,
        'المتبقي الجديد: ' + ('{:,.2f}'.format(round(order.x_amount_due or 0.0, 2))) + ' ' + cur_sym,
        'بواسطة: ' + (env.user.name or ''),
    ]
    if record.x_note:
        lines.append('ملاحظات: ' + record.x_note)
    order.message_post(body='\\n'.join(lines))

action = {'type': 'ir.actions.act_window_close'}
""".strip(),
        },
        {
            "key": "barcode_wizard_print",
            "name": "[ES] طباعة ملصقات الباركود الآن",
            "model": "x_es_barcode_label_wizard",
            "code": """
items = []
if record.x_product_id and (record.x_qty_to_print or 0) > 0:
    items.append(record.x_product_id)
for line in record.x_line_ids:
    if line.x_product_id and (line.x_qty or 0) > 0:
        items.append(line.x_product_id)

if not items:
    raise UserError('يرجى تحديد منتج واحد على الأقل للطباعة.')
for prod in items:
    if not prod.x_barcode:
        raise UserError('المنتج [' + (prod.x_name or '') + '] لا يحتوي على باركود مسجل!')

report = env['ir.actions.report'].search([
    ('report_name', '=', 'x_electrical_shop.report_product_barcode_template')
], limit=1)
if not report:
    raise UserError('لم يتم العثور على قالب ملصقات الباركود.')
action = report.report_action(record)
""".strip(),
        },
    ]


def get_automation_definitions() -> List[Dict[str, Any]]:
    """Return all base.automation rules replicating sequences, defaults, constraints, and onchanges."""
    return [
        # ---- Sequences & Creation Defaults ----
        {
            "name": "[ES] Auto Defaults - Partner",
            "model": "x_es_partner",
            "trigger": "on_create",
            "code": """
comp_cur_id = env.company.currency_id.id
for rec in records:
    if not rec.x_currency_id and comp_cur_id:
        rec.write({'x_currency_id': comp_cur_id})
""".strip(),
        },
        {
            "name": "[ES] Auto Sequence & Defaults - Product",
            "model": "x_es_product",
            "trigger": "on_create",
            "code": """
comp_cur_id = env.company.currency_id.id
CatModel = env['x_es_product_category']
BrandModel = env['x_es_product_brand']
for rec in records:
    vals = {}
    if not rec.x_code or rec.x_code == 'New':
        seq = env['ir.sequence'].next_by_code('x_es_product')
        vals['x_code'] = seq or 'PRD-00000'
    if not rec.x_currency_id and comp_cur_id:
        vals['x_currency_id'] = comp_cur_id
    if not rec.x_category_id and rec.x_category:
        cname = rec.x_category.strip()
        if cname:
            cat = CatModel.search([('x_name', '=', cname)], limit=1)
            if not cat:
                cat = CatModel.create({'x_name': cname})
            vals['x_category_id'] = cat.id
    elif rec.x_category_id and rec.x_category != rec.x_category_id.x_name:
        vals['x_category'] = rec.x_category_id.x_name
    if not rec.x_brand_id and rec.x_brand:
        bname = rec.x_brand.strip()
        if bname:
            br = BrandModel.search([('x_name', '=', bname)], limit=1)
            if not br:
                br = BrandModel.create({'x_name': bname})
            vals['x_brand_id'] = br.id
    elif rec.x_brand_id and rec.x_brand != rec.x_brand_id.x_name:
        vals['x_brand'] = rec.x_brand_id.x_name
    if vals:
        rec.write(vals)
""".strip(),
        },
        {
            "name": "[ES] Auto Sequence & Defaults - Sale Order",
            "model": "x_es_sale_order",
            "trigger": "on_create",
            "code": """
now_str = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
comp_cur_id = env.company.currency_id.id
for rec in records:
    vals = {}
    if not rec.x_name or rec.x_name == 'New':
        vals['x_name'] = env['ir.sequence'].next_by_code('x_es_sale_order') or 'POS-00000'
    if not rec.x_date:
        vals['x_date'] = now_str
    if not rec.x_user_id:
        vals['x_user_id'] = env.user.id
    if not rec.x_currency_id and comp_cur_id:
        vals['x_currency_id'] = comp_cur_id
    if vals:
        rec.write(vals)
""".strip(),
        },
        {
            "name": "[ES] Auto Sequence & Defaults - Purchase Order",
            "model": "x_es_purchase_order",
            "trigger": "on_create",
            "code": """
now_str = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
comp_cur_id = env.company.currency_id.id
for rec in records:
    vals = {}
    if not rec.x_name or rec.x_name == 'New':
        vals['x_name'] = env['ir.sequence'].next_by_code('x_es_purchase_order') or 'PUR-00000'
    if not rec.x_date:
        vals['x_date'] = now_str
    if not rec.x_user_id:
        vals['x_user_id'] = env.user.id
    if not rec.x_currency_id and comp_cur_id:
        vals['x_currency_id'] = comp_cur_id
    if vals:
        rec.write(vals)
""".strip(),
        },
        {
            "name": "[ES] Auto Sequence & Defaults - Stock Transfer",
            "model": "x_es_stock_transfer",
            "trigger": "on_create",
            "code": """
now_str = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
for rec in records:
    vals = {}
    if not rec.x_name or rec.x_name == 'New':
        vals['x_name'] = env['ir.sequence'].next_by_code('x_es_stock_transfer') or 'TRF-00000'
    if not rec.x_date:
        vals['x_date'] = now_str
    if not rec.x_user_id:
        vals['x_user_id'] = env.user.id
    if vals:
        rec.write(vals)
""".strip(),
        },
        {
            "name": "[ES] Auto Sequence & Defaults - Damaged Item",
            "model": "x_es_damaged_item",
            "trigger": "on_create",
            "code": """
now_str = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
for rec in records:
    vals = {}
    if not rec.x_name or rec.x_name == 'New':
        vals['x_name'] = env['ir.sequence'].next_by_code('x_es_damaged_item') or 'DAM-00000'
    if not rec.x_date:
        vals['x_date'] = now_str
    if not rec.x_user_id:
        vals['x_user_id'] = env.user.id
    if vals:
        rec.write(vals)
""".strip(),
        },
        {
            "name": "[ES] Auto Defaults - Payment Wizard",
            "model": "x_es_payment_wizard",
            "trigger": "on_create",
            "code": """
now_str = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
for rec in records:
    if not rec.x_payment_date:
        rec.write({'x_payment_date': now_str})
""".strip(),
        },

        # ---- Constraints & Validations ----
        {
            "name": "[ES] Validate Partner Name & 11-Digit Phone",
            "model": "x_es_partner",
            "trigger": "on_create_or_write",
            "code": """
for rec in records:
    if rec.x_name:
        dup = env['x_es_partner'].search([('x_name', '=', rec.x_name), ('id', '!=', rec.id)], limit=1)
        if dup:
            raise UserError('يوجد شريك بنفس الاسم مسبقاً!')
    if rec.x_phone:
        if len(rec.x_phone) != 11:
            raise UserError('رقم الهاتف يجب أن يتكون من 11 رقماً بالضبط.')
        if not rec.x_phone.isdigit():
            raise UserError('رقم الهاتف يجب أن يحتوي على أرقام فقط.')
""".strip(),
        },
        {
            "name": "[ES] Validate Unique Location Name",
            "model": "x_es_location",
            "trigger": "on_create_or_write",
            "code": """
for rec in records:
    if rec.x_name:
        dup = env['x_es_location'].search([('x_name', '=', rec.x_name), ('id', '!=', rec.id)], limit=1)
        if dup:
            raise UserError('يوجد موقع بنفس الاسم مسبقاً!')
""".strip(),
        },
        {
            "name": "[ES] Validate Unique Product Category Name",
            "model": "x_es_product_category",
            "trigger": "on_create_or_write",
            "code": """
for rec in records:
    if rec.x_name:
        dup = env['x_es_product_category'].search([('x_name', '=', rec.x_name), ('id', '!=', rec.id)], limit=1)
        if dup:
            raise UserError('توجد فئة منتج بنفس الاسم مسبقاً!')
""".strip(),
        },
        {
            "name": "[ES] Validate Unique Product Brand Name",
            "model": "x_es_product_brand",
            "trigger": "on_create_or_write",
            "code": """
for rec in records:
    if rec.x_name:
        dup = env['x_es_product_brand'].search([('x_name', '=', rec.x_name), ('id', '!=', rec.id)], limit=1)
        if dup:
            raise UserError('توجد ماركة بنفس الاسم مسبقاً!')
""".strip(),
        },
        {
            "name": "[ES] Validate Product Unique Barcode & Non-Negative Prices",
            "model": "x_es_product",
            "trigger": "on_create_or_write",
            "code": """
for rec in records:
    if rec.x_barcode:
        dup = env['x_es_product'].search([('x_barcode', '=', rec.x_barcode), ('id', '!=', rec.id)], limit=1)
        if dup:
            raise UserError('يوجد منتج بنفس الباركود مسبقاً!')
    if (rec.x_sale_price or 0.0) < 0:
        raise UserError('سعر البيع لا يمكن أن يكون سالباً.')
    if (rec.x_cost_price or 0.0) < 0:
        raise UserError('سعر التكلفة لا يمكن أن يكون سالباً.')
    if (rec.x_min_qty or 0.0) < 0:
        raise UserError('حد إعادة الطلب لا يمكن أن يكون سالباً.')
""".strip(),
        },
        {
            "name": "[ES] Validate Unique Product Per Location Stock Line",
            "model": "x_es_stock_line",
            "trigger": "on_create_or_write",
            "code": """
for rec in records:
    if (rec.x_qty or 0.0) < 0:
        raise UserError('لا يمكن أن تكون كمية المخزون سالبة.')
    if rec.x_product_id and rec.x_location_id:
        dup = env['x_es_stock_line'].search([
            ('x_product_id', '=', rec.x_product_id.id),
            ('x_location_id', '=', rec.x_location_id.id),
            ('id', '!=', rec.id),
        ], limit=1)
        if dup:
            raise UserError('يوجد رصيد مسجل لهذا المنتج في هذا الموقع مسبقاً!')
""".strip(),
        },
        {
            "name": "[ES] Validate Stock Transfer Different Locations",
            "model": "x_es_stock_transfer",
            "trigger": "on_create_or_write",
            "code": """
for rec in records:
    if rec.x_from_location_id and rec.x_to_location_id and rec.x_from_location_id.id == rec.x_to_location_id.id:
        raise UserError('يجب أن يكون الموقع المصدر مختلفاً تماماً عن الموقع الوجهة.')
""".strip(),
        },
        {
            "name": "[ES] Validate Damaged Qty Positive",
            "model": "x_es_damaged_item",
            "trigger": "on_create_or_write",
            "code": """
for rec in records:
    if (rec.x_qty_damaged or 0.0) <= 0:
        raise UserError('الكمية التالفة يجب أن تكون أكبر من صفر.')
""".strip(),
        },
        {
            "name": "[ES] Validate Sale Line Positive Qty & Price",
            "model": "x_es_sale_line",
            "trigger": "on_create_or_write",
            "code": """
for line in records:
    if (line.x_qty or 0.0) <= 0:
        raise UserError('الكمية يجب أن تكون أكبر من صفر.')
    if (line.x_unit_price or 0.0) < 0:
        raise UserError('سعر البيع للوحدة لا يمكن أن يكون سالباً.')
""".strip(),
        },
        {
            "name": "[ES] Validate Purchase Line Positive Qty & Price",
            "model": "x_es_purchase_line",
            "trigger": "on_create_or_write",
            "code": """
for line in records:
    if (line.x_qty or 0.0) <= 0:
        raise UserError('الكمية المشتراة يجب أن تكون أكبر من صفر.')
    if (line.x_unit_price or 0.0) < 0:
        raise UserError('سعر الشراء للوحدة لا يمكن أن يكون سالباً.')
    if (line.x_sale_price or 0.0) < 0:
        raise UserError('سعر البيع المقترح لا يمكن أن يكون سالباً.')
""".strip(),
        },
        {
            "name": "[ES] Validate Transfer Line Positive Qty",
            "model": "x_es_stock_transfer_line",
            "trigger": "on_create_or_write",
            "code": """
for line in records:
    if (line.x_qty or 0.0) <= 0:
        raise UserError('كمية التحويل يجب أن تكون أكبر من صفر.')
""".strip(),
        },
        {
            "name": "[ES] Validate Purchase Amount Paid Bounds",
            "model": "x_es_purchase_order",
            "trigger": "on_create_or_write",
            "code": """
for rec in records:
    paid = round(rec.x_amount_paid or 0.0, 2)
    total = round(rec.x_total_amount or 0.0, 2)
    if paid < -0.005:
        raise UserError('المبلغ المدفوع لا يمكن أن يكون سالباً.')
    if paid > total + 0.005:
        raise UserError('المبلغ المدفوع (' + ('{:,.2f}'.format(paid)) + ') يتجاوز إجمالي الفاتورة (' + ('{:,.2f}'.format(total)) + ').')
""".strip(),
        },
        {
            "name": "[ES] Validate Sale Amount Paid Bounds",
            "model": "x_es_sale_order",
            "trigger": "on_create_or_write",
            "code": """
for rec in records:
    paid = round(rec.x_amount_paid or 0.0, 2)
    total = round(rec.x_total_amount or 0.0, 2)
    if paid < -0.005:
        raise UserError('المبلغ المدفوع لا يمكن أن يكون سالباً.')
    if paid > total + 0.005:
        raise UserError('المبلغ المدفوع (' + ('{:,.2f}'.format(paid)) + ') يتجاوز إجمالي الفاتورة (' + ('{:,.2f}'.format(total)) + ').')
""".strip(),
        },

        # ---- Line & Header Deletion / Edit Guards ----
        {
            "name": "[ES] Guard Sale Order Unlink When Completed",
            "model": "x_es_sale_order",
            "trigger": "on_unlink",
            "code": """
for order in records:
    if order.x_state == 'completed':
        raise UserError('لا يمكن حذف فاتورة البيع المكتملة [' + (order.x_name or '') + '].')
""".strip(),
        },
        {
            "name": "[ES] Guard Purchase Order Unlink When Confirmed",
            "model": "x_es_purchase_order",
            "trigger": "on_unlink",
            "code": """
for order in records:
    if order.x_state == 'confirmed':
        raise UserError('لا يمكن حذف فاتورة الشراء المؤكدة [' + (order.x_name or '') + '].')
""".strip(),
        },
        {
            "name": "[ES] Guard Stock Transfer Unlink When Done",
            "model": "x_es_stock_transfer",
            "trigger": "on_unlink",
            "code": """
for transfer in records:
    if transfer.x_state == 'done':
        raise UserError('لا يمكن حذف التحويل المخزني المنفّذ [' + (transfer.x_name or '') + '].')
""".strip(),
        },
        {
            "name": "[ES] Guard Damaged Item Unlink When Deducted",
            "model": "x_es_damaged_item",
            "trigger": "on_unlink",
            "code": """
for rec in records:
    if rec.x_state == 'deducted':
        raise UserError('لا يمكن حذف سجل الإتلاف المؤكد [' + (rec.x_name or '') + '].')
""".strip(),
        },
        {
            "name": "[ES] Guard Sale Order Header Write When Non-Draft",
            "model": "x_es_sale_order",
            "trigger": "on_write",
            "trigger_field_names": ["x_customer_id", "x_selling_location_id", "x_date"],
            "code": """
for order in records:
    if order.x_state != 'draft':
        raise UserError('لا يمكن تعديل العميل أو فرع البيع أو التاريخ بعد إتمام أو إلغاء الفاتورة.')
""".strip(),
        },
        {
            "name": "[ES] Guard Purchase Order Header Write When Non-Draft",
            "model": "x_es_purchase_order",
            "trigger": "on_write",
            "trigger_field_names": ["x_vendor_id", "x_receiving_location_id", "x_date"],
            "code": """
for order in records:
    if order.x_state != 'draft':
        raise UserError('لا يمكن تعديل المورد أو موقع الاستلام أو التاريخ بعد تأكيد أو إلغاء الفاتورة.')
""".strip(),
        },
        {
            "name": "[ES] Guard Stock Transfer Header Write When Non-Draft",
            "model": "x_es_stock_transfer",
            "trigger": "on_write",
            "trigger_field_names": ["x_from_location_id", "x_to_location_id", "x_date"],
            "code": """
for transfer in records:
    if transfer.x_state != 'draft':
        raise UserError('لا يمكن تعديل الموقع المصدر أو الوجهة أو التاريخ بعد تنفيذ أو إلغاء التحويل.')
""".strip(),
        },
        {
            "name": "[ES] Guard Damaged Item Write When Deducted",
            "model": "x_es_damaged_item",
            "trigger": "on_write",
            "trigger_field_names": ["x_product_id", "x_location_id", "x_qty_damaged", "x_reason"],
            "code": """
for rec in records:
    if rec.x_state == 'deducted':
        raise UserError('لا يمكن تعديل بيانات سجل إتلاف بعد خصمه من المخزون.')
""".strip(),
        },
        {
            "name": "[ES] Guard Sale Line Create When Non-Draft",
            "model": "x_es_sale_line",
            "trigger": "on_create",
            "code": """
for line in records:
    if line.x_order_id and line.x_order_id.x_state != 'draft':
        raise UserError('لا يمكن إضافة بنود جديدة لفاتورة غير مسودة.')
""".strip(),
        },
        {
            "name": "[ES] Guard Sale Line Write When Non-Draft",
            "model": "x_es_sale_line",
            "trigger": "on_write",
            "code": """
for line in records:
    if line.x_order_id and line.x_order_id.x_state != 'draft':
        raise UserError('لا يمكن تعديل بنود فاتورة غير مسودة.')
""".strip(),
        },
        {
            "name": "[ES] Guard Sale Line Unlink When Non-Draft",
            "model": "x_es_sale_line",
            "trigger": "on_unlink",
            "code": """
for line in records:
    if line.x_order_id and line.x_order_id.x_state != 'draft':
        raise UserError('لا يمكن حذف بنود فاتورة غير مسودة.')
""".strip(),
        },
        {
            "name": "[ES] Guard Purchase Line Create When Non-Draft",
            "model": "x_es_purchase_line",
            "trigger": "on_create",
            "code": """
for line in records:
    if line.x_order_id and line.x_order_id.x_state != 'draft':
        raise UserError('لا يمكن إضافة بنود جديدة لفاتورة شراء غير مسودة.')
""".strip(),
        },
        {
            "name": "[ES] Guard Purchase Line Write When Non-Draft",
            "model": "x_es_purchase_line",
            "trigger": "on_write",
            "code": """
for line in records:
    if line.x_order_id and line.x_order_id.x_state != 'draft':
        raise UserError('لا يمكن تعديل بنود فاتورة غير مسودة.')
""".strip(),
        },
        {
            "name": "[ES] Guard Purchase Line Unlink When Non-Draft",
            "model": "x_es_purchase_line",
            "trigger": "on_unlink",
            "code": """
for line in records:
    if line.x_order_id and line.x_order_id.x_state != 'draft':
        raise UserError('لا يمكن حذف بنود فاتورة غير مسودة.')
""".strip(),
        },
        {
            "name": "[ES] Guard Transfer Line Create When Non-Draft",
            "model": "x_es_stock_transfer_line",
            "trigger": "on_create",
            "code": """
for line in records:
    if line.x_transfer_id and line.x_transfer_id.x_state != 'draft':
        raise UserError('لا يمكن إضافة بنود جديدة لتحويل غير مسودة.')
""".strip(),
        },
        {
            "name": "[ES] Guard Transfer Line Write When Non-Draft",
            "model": "x_es_stock_transfer_line",
            "trigger": "on_write",
            "code": """
for line in records:
    if line.x_transfer_id and line.x_transfer_id.x_state != 'draft':
        raise UserError('لا يمكن تعديل بنود تحويل غير مسودة.')
""".strip(),
        },
        {
            "name": "[ES] Guard Transfer Line Unlink When Non-Draft",
            "model": "x_es_stock_transfer_line",
            "trigger": "on_unlink",
            "code": """
for line in records:
    if line.x_transfer_id and line.x_transfer_id.x_state != 'draft':
        raise UserError('لا يمكن حذف بنود تحويل غير مسودة.')
""".strip(),
        },

        # ---- On-UI-Change Automations ----
        {
            "name": "[ES] Onchange Sale Barcode Scanner",
            "model": "x_es_sale_order",
            "trigger": "on_change",
            "trigger_field_names": ["x_barcode_scan"],
            "code": """
if record.x_barcode_scan:
    barcode = record.x_barcode_scan.strip()
    record['x_barcode_scan'] = False
    product = env['x_es_product'].search([('x_barcode', '=', barcode)], limit=1)
    if not product:
        raise UserError('لا يوجد منتج مسجل بالباركود: ' + barcode)
    existing = record.x_line_ids.filtered(lambda l: l.x_product_id.id == product.id)
    if existing:
        existing[0]['x_qty'] = (existing[0].x_qty or 0.0) + 1.0
    else:
        record['x_line_ids'] = [(0, 0, {
            'x_product_id': product.id,
            'x_qty': 1.0,
            'x_unit_price': product.x_sale_price or 0.0,
        })]
""".strip(),
        },
        {
            "name": "[ES] Onchange Sale Line Product Price",
            "model": "x_es_sale_line",
            "trigger": "on_change",
            "trigger_field_names": ["x_product_id"],
            "code": """
if record.x_product_id:
    record['x_unit_price'] = record.x_product_id.x_sale_price or 0.0
""".strip(),
        },
        {
            "name": "[ES] Onchange Purchase Line Product Price",
            "model": "x_es_purchase_line",
            "trigger": "on_change",
            "trigger_field_names": ["x_product_id"],
            "code": """
if record.x_product_id:
    record['x_unit_price'] = record.x_product_id.x_cost_price or 0.0
    record['x_sale_price'] = record.x_product_id.x_sale_price or 0.0
""".strip(),
        },
        {
            "name": "[ES] Onchange Payment Wizard Order Due Amount",
            "model": "x_es_payment_wizard",
            "trigger": "on_change",
            "trigger_field_names": ["x_sale_order_id", "x_purchase_order_id"],
            "code": """
if record.x_payment_type == 'sale' and record.x_sale_order_id:
    record['x_payment_amount'] = record.x_sale_order_id.x_amount_due or 0.0
elif record.x_payment_type == 'purchase' and record.x_purchase_order_id:
    record['x_payment_amount'] = record.x_purchase_order_id.x_amount_due or 0.0
""".strip(),
        },
    ]


def get_view_definitions(btn: Dict[str, int]) -> List[Dict[str, Any]]:
    """
    Return all Odoo 20 XML view definitions (`list`, `form`, `kanban`, `search`).
    `btn` maps button keys to created `ir.actions.server` record IDs.
    """
    return [
        # ==================== PARTNER ====================
        {
            "name": "x_es_partner.list",
            "model": "x_es_partner",
            "type": "list",
            "arch": """<list class="text-center">
    <field name="x_currency_id" column_invisible="1"/>
    <field name="x_name" string="الاسم"/>
    <field name="x_phone" string="الهاتف" widget="phone"/>
    <field name="x_partner_type" string="النوع" widget="badge"
        decoration-success="x_partner_type == 'customer'"
        decoration-info="x_partner_type == 'vendor'"
        decoration-warning="x_partner_type == 'both'"/>
    <field name="x_total_sales" string="إجمالي مشترياته" widget="monetary" options="{'currency_field': 'x_currency_id'}" sum="إجمالي المبيعات"
        decoration-info="x_partner_type in ('customer','both')" optional="show"/>
    <field name="x_total_sales_due" string="المتبقي عليه" widget="monetary" options="{'currency_field': 'x_currency_id'}" sum="إجمالي المتبقي على العملاء"
        decoration-danger="x_total_sales_due &gt; 0"
        decoration-success="x_total_sales_due == 0" optional="show"/>
    <field name="x_total_purchases_due" string="المتبقي له (موردين)" widget="monetary" options="{'currency_field': 'x_currency_id'}" sum="إجمالي المستحق للموردين"
        decoration-danger="x_total_purchases_due &gt; 0" optional="show"/>
    <field name="x_priority" widget="priority" string="تصنيف"/>
</list>""",
        },
        {
            "name": "x_es_partner.form",
            "model": "x_es_partner",
            "type": "form",
            "arch": """<form>
    <sheet>
        <field name="x_active" invisible="1"/>
        <field name="x_currency_id" invisible="1"/>
        <widget name="web_ribbon" title="مؤرشف" bg_color="bg-danger" invisible="x_active"/>
        <div class="oe_title">
            <h1>
                <div class="d-flex">
                    <field name="x_priority" widget="priority" class="me-3"/>
                    <field class="text-break" name="x_name" placeholder="اسم العميل أو المورد..."/>
                </div>
            </h1>
        </div>
        <group>
            <group string="البيانات الأساسية">
                <field name="x_partner_type" string="النوع" widget="radio" options="{'horizontal': true}"/>
                <field name="x_phone" string="رقم الهاتف" widget="phone"/>
                <field name="x_address" string="العنوان"/>
            </group>
            <group string="ملخص الحساب المالي">
                <field name="x_total_sales" string="إجمالي المبيعات" widget="monetary" options="{'currency_field': 'x_currency_id'}" readonly="1"
                    invisible="x_partner_type == 'vendor'"/>
                <field name="x_total_sales_paid" string="المسدد من العميل" widget="monetary" options="{'currency_field': 'x_currency_id'}" readonly="1"
                    invisible="x_partner_type == 'vendor'"/>
                <field name="x_total_sales_due" string="المتبقي على العميل" widget="monetary" options="{'currency_field': 'x_currency_id'}" readonly="1"
                    decoration-danger="x_total_sales_due &gt; 0"
                    decoration-success="x_total_sales_due == 0"
                    class="fw-bold"
                    invisible="x_partner_type == 'vendor'"/>
                <field name="x_total_purchases" string="إجمالي فواتير التوريد" widget="monetary" options="{'currency_field': 'x_currency_id'}" readonly="1"
                    invisible="x_partner_type == 'customer'"/>
                <field name="x_total_purchases_paid" string="المدفوع للمورد" widget="monetary" options="{'currency_field': 'x_currency_id'}" readonly="1"
                    invisible="x_partner_type == 'customer'"/>
                <field name="x_total_purchases_due" string="المستحق للمورد" widget="monetary" options="{'currency_field': 'x_currency_id'}" readonly="1"
                    decoration-danger="x_total_purchases_due &gt; 0"
                    decoration-success="x_total_purchases_due == 0"
                    class="fw-bold"
                    invisible="x_partner_type == 'customer'"/>
                <field name="x_total_due" string="صافي المديونية" widget="monetary" options="{'currency_field': 'x_currency_id'}" readonly="1"
                    class="fw-bold"
                    invisible="x_partner_type != 'both'"/>
            </group>
        </group>
        <notebook>
            <page string="فواتير البيع" name="sales" invisible="x_partner_type == 'vendor'">
                <field name="x_sale_order_ids" readonly="1">
                    <list>
                        <field name="x_currency_id" column_invisible="1"/>
                        <field name="x_name" string="رقم الفاتورة"/>
                        <field name="x_date" string="التاريخ"/>
                        <field name="x_total_amount" string="الإجمالي" widget="monetary" options="{'currency_field': 'x_currency_id'}"/>
                        <field name="x_amount_paid" string="المدفوع" widget="monetary" options="{'currency_field': 'x_currency_id'}"/>
                        <field name="x_amount_due" string="المتبقي" widget="monetary" options="{'currency_field': 'x_currency_id'}"
                            decoration-danger="x_amount_due &gt; 0"
                            decoration-success="x_amount_due == 0"/>
                        <field name="x_state" string="الحالة" widget="badge"
                            decoration-success="x_state == 'completed'"
                            decoration-warning="x_state == 'draft'"
                            decoration-danger="x_state == 'cancelled'"/>
                    </list>
                </field>
            </page>
            <page string="فواتير الشراء" name="purchases" invisible="x_partner_type == 'customer'">
                <field name="x_purchase_order_ids" readonly="1">
                    <list>
                        <field name="x_currency_id" column_invisible="1"/>
                        <field name="x_name" string="رقم الفاتورة"/>
                        <field name="x_date" string="التاريخ"/>
                        <field name="x_total_amount" string="الإجمالي" widget="monetary" options="{'currency_field': 'x_currency_id'}"/>
                        <field name="x_amount_paid" string="المدفوع" widget="monetary" options="{'currency_field': 'x_currency_id'}"/>
                        <field name="x_amount_due" string="المتبقي" widget="monetary" options="{'currency_field': 'x_currency_id'}"
                            decoration-danger="x_amount_due &gt; 0"
                            decoration-success="x_amount_due == 0"/>
                        <field name="x_state" string="الحالة" widget="badge"
                            decoration-success="x_state == 'confirmed'"
                            decoration-warning="x_state == 'draft'"
                            decoration-danger="x_state == 'cancelled'"/>
                    </list>
                </field>
            </page>
            <page string="ملاحظات" name="notes">
                <field name="x_note" placeholder="ملاحظات حول العميل أو المورد..."/>
            </page>
        </notebook>
    </sheet>
    <chatter/>
</form>""",
        },
        {
            "name": "x_es_partner.search",
            "model": "x_es_partner",
            "type": "search",
            "arch": """<search>
    <field name="x_name" string="الاسم"/>
    <field name="x_phone" string="الهاتف"/>
    <field name="x_address" string="العنوان"/>
    <separator/>
    <filter name="filter_customer" string="العملاء" domain="[('x_partner_type','in',['customer','both'])]"/>
    <filter name="filter_vendor" string="الموردون" domain="[('x_partner_type','in',['vendor','both'])]"/>
    <separator/>
    <filter name="filter_has_due" string="عليه متبقي (عملاء)" domain="[('x_total_sales_due','&gt;',0)]"/>
    <filter name="filter_vendor_due" string="له مستحقات (موردين)" domain="[('x_total_purchases_due','&gt;',0)]"/>
    <filter name="filter_favorite" string="مميز" domain="[('x_priority','=','1')]"/>
    <separator/>
    <filter name="filter_archived" string="مؤرشف" domain="[('x_active','=',False)]"/>
    <group>
        <filter name="group_type" string="النوع" context="{'group_by':'x_partner_type'}"/>
    </group>
</search>""",
        },

        # ==================== PRODUCT CATEGORY & BRAND ====================
        {
            "name": "x_es_product_category.list",
            "model": "x_es_product_category",
            "type": "list",
            "arch": """<list editable="bottom">
    <field name="x_name" string="اسم الفئة"/>
    <field name="x_active" string="نشط" optional="show"/>
</list>""",
        },
        {
            "name": "x_es_product_category.search",
            "model": "x_es_product_category",
            "type": "search",
            "arch": """<search>
    <field name="x_name" string="اسم الفئة"/>
    <filter name="filter_archived" string="مؤرشف" domain="[('x_active','=',False)]"/>
</search>""",
        },
        {
            "name": "x_es_product_brand.list",
            "model": "x_es_product_brand",
            "type": "list",
            "arch": """<list editable="bottom">
    <field name="x_name" string="اسم الماركة / البراند"/>
    <field name="x_active" string="نشط" optional="show"/>
</list>""",
        },
        {
            "name": "x_es_product_brand.search",
            "model": "x_es_product_brand",
            "type": "search",
            "arch": """<search>
    <field name="x_name" string="اسم الماركة"/>
    <filter name="filter_archived" string="مؤرشف" domain="[('x_active','=',False)]"/>
</search>""",
        },

        # ==================== PRODUCT & STOCK LINE ====================
        {
            "name": "x_es_product.list",
            "model": "x_es_product",
            "type": "list",
            "arch": """<list class="text-center">
    <field name="x_currency_id" column_invisible="1"/>
    <field name="x_is_low_stock" column_invisible="1"/>
    <field name="x_code" string="الكود" decoration-bf="1"/>
    <field name="x_name" string="اسم المنتج"/>
    <field name="x_barcode" string="الباركود" optional="show"/>
    <field name="x_brand_id" string="الماركة" optional="show"/>
    <field name="x_category_id" string="الفئة" optional="show"/>
    <field name="x_cost_price" string="سعر التكلفة (AVCO)" widget="monetary" options="{'currency_field': 'x_currency_id'}" optional="show"/>
    <field name="x_sale_price" string="سعر البيع" widget="monetary" options="{'currency_field': 'x_currency_id'}"/>
    <field name="x_min_qty" string="حد الطلب" optional="hide"/>
    <field name="x_total_qty" string="إجمالي المخزون" sum="إجمالي الوحدات"
        decoration-danger="x_total_qty &lt;= 0"
        decoration-warning="x_total_qty &gt; 0 and x_is_low_stock"
        decoration-success="not x_is_low_stock"/>
    <field name="x_priority" widget="priority" string="تصنيف"/>
</list>""",
        },
        {
            "name": "x_es_product.kanban",
            "model": "x_es_product",
            "type": "kanban",
            "arch": """<kanban class="o_kanban_mobile">
    <field name="x_name"/>
    <field name="x_code"/>
    <field name="x_brand_id"/>
    <field name="x_category_id"/>
    <field name="x_barcode"/>
    <field name="x_currency_id"/>
    <field name="x_sale_price"/>
    <field name="x_cost_price"/>
    <field name="x_total_qty"/>
    <field name="x_image"/>
    <field name="x_priority"/>
    <templates>
        <t t-name="card" class="flex-row gap-2">
            <aside class="d-flex align-items-center justify-content-center" style="width: 68px;">
                <field name="x_image" widget="image" options="{'img_class': 'rounded object-fit-contain'}" invisible="not x_image"/>
                <div invisible="x_image" class="bg-light rounded d-flex align-items-center justify-content-center w-100" style="height:68px;">
                    <i class="fa fa-plug fa-2x text-muted"/>
                </div>
            </aside>
            <main class="ps-2 flex-grow-1">
                <div class="d-flex justify-content-between align-items-start gap-1">
                    <strong class="o_kanban_record_title">
                        <field name="x_name"/>
                    </strong>
                    <field name="x_priority" widget="priority"/>
                </div>
                <div class="text-muted" style="font-size:11px;">
                    <field name="x_brand_id"/>
                    <span invisible="not x_category_id"> · <field name="x_category_id"/></span>
                    <span invisible="not x_barcode"> | <field name="x_barcode"/></span>
                </div>
                <div class="mt-2 d-flex flex-wrap gap-1 align-items-center">
                    <span class="badge text-bg-success">
                        <field name="x_sale_price" widget="monetary" options="{'currency_field': 'x_currency_id'}"/>
                    </span>
                    <span t-attf-class="badge #{record.x_total_qty.raw_value == 0 ? 'text-bg-danger' : record.x_total_qty.raw_value &lt; 5 ? 'text-bg-warning' : 'text-bg-info'}">
                        متاح: <field name="x_total_qty"/>
                    </span>
                </div>
            </main>
        </t>
    </templates>
</kanban>""",
        },
        {
            "name": "x_es_product.form",
            "model": "x_es_product",
            "type": "form",
            "arch": f"""<form>
    <header>
        <button name="{btn['product_print_barcode']}" type="action"
            string="طباعة لاصقة الباركود" icon="fa-barcode" class="btn-primary"/>
    </header>
    <sheet>
        <field name="x_currency_id" invisible="1"/>
        <field name="x_is_low_stock" invisible="1"/>
        <widget name="web_ribbon" title="مؤرشف" bg_color="bg-danger" invisible="x_active"/>
        <field name="x_image" widget="image" class="oe_avatar" options="{{'preview_image': 'x_image', 'size': [90,90]}}"/>
        <div class="oe_title">
            <h1>
                <div class="d-flex">
                    <field name="x_priority" widget="priority" class="me-3"/>
                    <field class="text-break" name="x_name" placeholder="اسم الجهاز أو المنتج..."/>
                </div>
            </h1>
        </div>
        <group>
            <group string="بيانات المنتج">
                <field name="x_code" string="الكود التلقائي" readonly="1"/>
                <field name="x_barcode" string="الباركود الدولي / المحلي"/>
                <field name="x_brand_id" string="الماركة / البراند"/>
                <field name="x_category_id" string="الفئة"/>
                <field name="x_active" string="نشط"/>
            </group>
            <group string="الأسعار والمخزون">
                <field name="x_cost_price" string="سعر التكلفة (AVCO)" widget="monetary" options="{{'currency_field': 'x_currency_id'}}" readonly="1"/>
                <field name="x_sale_price" string="سعر البيع للجمهور" widget="monetary" options="{{'currency_field': 'x_currency_id'}}"/>
                <field name="x_min_qty" string="حد إعادة الطلب (الحد الأدنى)"/>
                <field name="x_total_qty" string="إجمالي الرصيد (كل الفروع والمخازن)" readonly="1"
                    decoration-danger="x_total_qty &lt;= 0"
                    decoration-warning="x_total_qty &gt; 0 and x_is_low_stock"
                    decoration-success="not x_is_low_stock"
                    class="fw-bold"/>
            </group>
        </group>
        <notebook>
            <page string="أرصدة المخزون حسب الموقع" name="stock">
                <field name="x_stock_line_ids" readonly="1">
                    <list>
                        <field name="x_location_id" string="الموقع / الفرع"/>
                        <field name="x_qty" string="الكمية المتوفرة" sum="إجمالي الكمية"
                            decoration-danger="x_qty == 0"
                            decoration-warning="x_qty &gt; 0 and x_qty &lt; 5"
                            decoration-success="x_qty &gt;= 5"/>
                    </list>
                </field>
            </page>
            <page string="ملاحظات ومواصفات" name="notes">
                <field name="x_note" placeholder="ملاحظات ومواصفات الجهاز..."/>
            </page>
        </notebook>
    </sheet>
    <chatter/>
</form>""",
        },
        {
            "name": "x_es_product.search",
            "model": "x_es_product",
            "type": "search",
            "arch": """<search>
    <field name="x_name" string="اسم المنتج"/>
    <field name="x_barcode" string="الباركود"/>
    <field name="x_code" string="الكود"/>
    <field name="x_brand_id" string="الماركة"/>
    <field name="x_category_id" string="الفئة"/>
    <separator/>
    <filter name="filter_out_of_stock" string="نفدت الكمية" domain="[('x_total_qty','=',0)]"/>
    <filter name="filter_low_stock" string="تحت حد إعادة الطلب" domain="[('x_total_qty','&gt;',0),('x_is_low_stock','=',True)]"/>
    <filter name="filter_favorite" string="مميز" domain="[('x_priority','=','1')]"/>
    <separator/>
    <filter name="filter_active" string="نشط" domain="[('x_active','=',True)]"/>
    <filter name="filter_archived" string="مؤرشف" domain="[('x_active','=',False)]"/>
    <group>
        <filter name="group_brand" string="الماركة" context="{'group_by':'x_brand_id'}"/>
        <filter name="group_category" string="الفئة" context="{'group_by':'x_category_id'}"/>
    </group>
    <searchpanel>
        <field name="x_category_id" string="الفئات" icon="fa-tags" enable_counters="1"/>
        <field name="x_brand_id" string="الماركات" icon="fa-star" enable_counters="1"/>
    </searchpanel>
</search>""",
        },
        {
            "name": "x_es_stock_line.list",
            "model": "x_es_stock_line",
            "type": "list",
            "arch": """<list string="أرصدة المخزون التفصيلية" create="false" delete="false" edit="false">
    <field name="x_product_id" string="اسم المنتج"/>
    <field name="x_location_id" string="الموقع / الفرع"/>
    <field name="x_qty" string="الكمية المتوفرة" sum="إجمالي الكمية"
        decoration-danger="x_qty == 0"
        decoration-warning="x_qty &gt; 0 and x_qty &lt; 5"
        decoration-success="x_qty &gt;= 5"/>
</list>""",
        },
        {
            "name": "x_es_stock_line.search",
            "model": "x_es_stock_line",
            "type": "search",
            "arch": """<search string="بحث في أرصدة المخزون">
    <field name="x_product_id" string="اسم المنتج"/>
    <field name="x_location_id" string="الموقع / الفرع"/>
    <separator/>
    <filter name="filter_available" string="متوفر بالمخزن" domain="[('x_qty', '&gt;', 0)]"/>
    <filter name="filter_out_of_stock" string="نفدت الكمية" domain="[('x_qty', '=', 0)]"/>
    <group>
        <filter name="group_product" string="المنتج" context="{'group_by': 'x_product_id'}"/>
        <filter name="group_location" string="الموقع / الفرع" context="{'group_by': 'x_location_id'}"/>
    </group>
</search>""",
        },

        # ==================== LOCATION & STOCK TRANSFER ====================
        {
            "name": "x_es_location.list",
            "model": "x_es_location",
            "type": "list",
            "arch": """<list>
    <field name="x_name" string="الموقع"/>
    <field name="x_location_type" string="النوع" widget="badge"
        decoration-info="x_location_type == 'branch'"
        decoration-warning="x_location_type == 'warehouse'"/>
    <field name="x_note" string="ملاحظات" optional="show"/>
    <field name="x_active" string="نشط"/>
</list>""",
        },
        {
            "name": "x_es_location.form",
            "model": "x_es_location",
            "type": "form",
            "arch": """<form>
    <sheet>
        <widget name="web_ribbon" title="مؤرشف" bg_color="bg-danger" invisible="x_active"/>
        <div class="oe_title">
            <h1><field name="x_name" placeholder="اسم الموقع..."/></h1>
        </div>
        <group>
            <field name="x_location_type" string="نوع الموقع" widget="radio" options="{'horizontal': true}"/>
            <field name="x_active" string="نشط"/>
        </group>
        <notebook>
            <page string="المخزون الحالي" name="stock">
                <field name="x_stock_line_ids" readonly="1">
                    <list>
                        <field name="x_product_id" string="المنتج"/>
                        <field name="x_qty" string="الكمية" sum="إجمالي الكمية"
                            decoration-danger="x_qty == 0"
                            decoration-warning="x_qty &gt; 0 and x_qty &lt; 5"
                            decoration-success="x_qty &gt;= 5"/>
                    </list>
                </field>
            </page>
            <page string="ملاحظات" name="notes">
                <field name="x_note" placeholder="ملاحظات حول الفرع أو المخزن..."/>
            </page>
        </notebook>
    </sheet>
</form>""",
        },
        {
            "name": "x_es_location.search",
            "model": "x_es_location",
            "type": "search",
            "arch": """<search>
    <field name="x_name" string="اسم الموقع"/>
    <separator/>
    <filter name="filter_branch" string="الفروع والمعارض" domain="[('x_location_type','=','branch')]"/>
    <filter name="filter_warehouse" string="المخازن" domain="[('x_location_type','=','warehouse')]"/>
    <separator/>
    <filter name="filter_archived" string="مؤرشف" domain="[('x_active','=',False)]"/>
    <group>
        <filter name="group_type" string="نوع الموقع" context="{'group_by':'x_location_type'}"/>
    </group>
</search>""",
        },
        {
            "name": "x_es_stock_transfer.list",
            "model": "x_es_stock_transfer",
            "type": "list",
            "arch": """<list class="text-center"
    decoration-success="x_state == 'done'"
    decoration-warning="x_state == 'draft'"
    decoration-muted="x_state == 'cancelled'">
    <field name="x_name" string="المرجع" decoration-bf="1"/>
    <field name="x_from_location_id" string="من"/>
    <field name="x_to_location_id" string="إلى"/>
    <field name="x_date" string="التاريخ"/>
    <field name="x_user_id" string="المسؤول" widget="many2one_avatar_user" optional="show"/>
    <field name="x_state" string="الحالة" widget="badge"
        decoration-success="x_state == 'done'"
        decoration-warning="x_state == 'draft'"
        decoration-danger="x_state == 'cancelled'"/>
</list>""",
        },
        {
            "name": "x_es_stock_transfer.form",
            "model": "x_es_stock_transfer",
            "type": "form",
            "arch": f"""<form>
    <header>
        <button name="{btn['transfer_confirm']}" type="action"
            string="تأكيد التحويل" icon="fa-check" class="btn-success"
            invisible="x_state != 'draft'"/>
        <button name="{btn['transfer_cancel']}" type="action"
            string="إلغاء" icon="fa-times" class="btn-danger"
            invisible="x_state != 'draft'"/>
        <button name="{btn['transfer_reset_draft']}" type="action"
            string="إعادة إلى مسودة" icon="fa-undo" class="btn-warning"
            invisible="x_state != 'cancelled'"/>
        <field name="x_state" widget="statusbar" statusbar_visible="draft,done,cancelled"/>
    </header>
    <sheet>
        <widget name="web_ribbon" title="تم التحويل" bg_color="bg-success" invisible="x_state != 'done'"/>
        <widget name="web_ribbon" title="ملغي" bg_color="bg-secondary" invisible="x_state != 'cancelled'"/>
        <div class="oe_title">
            <h1><field name="x_name" readonly="1"/></h1>
        </div>
        <group>
            <group string="مصدر ووجهة التحويل">
                <field name="x_from_location_id" string="من الموقع" options="{{'no_create': True}}"
                    readonly="x_state != 'draft'"/>
                <field name="x_to_location_id" string="إلى الموقع" options="{{'no_create': True}}"
                    readonly="x_state != 'draft'"/>
            </group>
            <group string="بيانات التحويل">
                <field name="x_date" string="تاريخ التحويل" readonly="x_state != 'draft'"/>
                <field name="x_user_id" string="المسؤول" readonly="1"/>
            </group>
        </group>
        <notebook>
            <page string="المنتجات المحولة" name="lines">
                <field name="x_line_ids" readonly="x_state != 'draft'">
                    <list editable="bottom">
                        <field name="x_product_id" string="المنتج" options="{{'no_create': True, 'no_quick_create': True}}"/>
                        <field name="x_qty" string="الكمية" sum="إجمالي المحول"/>
                        <field name="x_available_qty" string="المتوفر بالمصدر" readonly="1"
                            decoration-danger="x_available_qty == 0"
                            decoration-warning="x_available_qty &gt; 0 and x_available_qty &lt; x_qty"
                            decoration-success="x_available_qty &gt;= x_qty"/>
                    </list>
                </field>
            </page>
            <page string="ملاحظات" name="notes">
                <field name="x_note" placeholder="ملاحظات التحويل..." readonly="x_state != 'draft'"/>
            </page>
        </notebook>
    </sheet>
    <chatter/>
</form>""",
        },
        {
            "name": "x_es_stock_transfer.search",
            "model": "x_es_stock_transfer",
            "type": "search",
            "arch": """<search>
    <field name="x_name" string="المرجع"/>
    <field name="x_from_location_id" string="من الموقع"/>
    <field name="x_to_location_id" string="إلى الموقع"/>
    <separator/>
    <filter name="filter_draft" string="مسودة" domain="[('x_state','=','draft')]"/>
    <filter name="filter_done" string="تم التحويل" domain="[('x_state','=','done')]"/>
    <filter name="filter_cancelled" string="ملغي" domain="[('x_state','=','cancelled')]"/>
    <separator/>
    <filter name="filter_date" string="التاريخ" date="x_date"/>
    <group>
        <filter name="group_from" string="الموقع المصدر" context="{'group_by':'x_from_location_id'}"/>
        <filter name="group_to" string="الموقع الوجهة" context="{'group_by':'x_to_location_id'}"/>
        <filter name="group_state" string="الحالة" context="{'group_by':'x_state'}"/>
        <filter name="group_date" string="الشهر" context="{'group_by':'x_date:month'}"/>
    </group>
</search>""",
        },

        # ==================== DAMAGED ITEM ====================
        {
            "name": "x_es_damaged_item.list",
            "model": "x_es_damaged_item",
            "type": "list",
            "arch": """<list class="text-center"
    decoration-success="x_state == 'deducted'"
    decoration-warning="x_state == 'draft'">
    <field name="x_name" string="المرجع" decoration-bf="1"/>
    <field name="x_product_id" string="المنتج التالف"/>
    <field name="x_location_id" string="الموقع"/>
    <field name="x_qty_damaged" string="الكمية التالفة" sum="إجمالي التوالف"/>
    <field name="x_date" string="تاريخ التسجيل"/>
    <field name="x_confirmed_date" string="تاريخ الخصم" optional="show"/>
    <field name="x_user_id" string="المسؤول" widget="many2one_avatar_user" optional="show"/>
    <field name="x_state" string="الحالة" widget="badge"
        decoration-success="x_state == 'deducted'"
        decoration-warning="x_state == 'draft'"/>
</list>""",
        },
        {
            "name": "x_es_damaged_item.form",
            "model": "x_es_damaged_item",
            "type": "form",
            "arch": f"""<form>
    <header>
        <button name="{btn['damaged_confirm']}" type="action"
            string="تأكيد الخصم من المخزون" icon="fa-exclamation-triangle" class="btn-danger"
            invisible="x_state != 'draft'"
            confirm="هل أنت متأكد من خصم هذه الكمية التالفة؟ هذا الإجراء لا يمكن التراجع عنه!"/>
        <field name="x_state" widget="statusbar" statusbar_visible="draft,deducted"/>
    </header>
    <sheet>
        <widget name="web_ribbon" title="تم الخصم" bg_color="bg-success" invisible="x_state != 'deducted'"/>
        <widget name="web_ribbon" title="مسودة" bg_color="bg-warning" invisible="x_state != 'draft'"/>
        <field name="x_image" widget="image" class="oe_avatar" options="{{'preview_image': 'x_image', 'size': [100, 100]}}"
            readonly="x_state == 'deducted'"/>
        <div class="oe_title">
            <label for="x_name"/>
            <h1><field name="x_name" readonly="1"/></h1>
        </div>
        <group>
            <group string="تفاصيل التلف">
                <field name="x_product_id" string="المنتج التالف" options="{{'no_create': True}}"
                    readonly="x_state == 'deducted'"/>
                <field name="x_location_id" string="الموقع" options="{{'no_create': True}}"
                    readonly="x_state == 'deducted'"/>
                <field name="x_qty_damaged" string="الكمية التالفة" readonly="x_state == 'deducted'"/>
                <field name="x_available_qty" string="المتوفر حالياً في الموقع" readonly="1"
                    decoration-danger="x_available_qty &lt; x_qty_damaged"
                    decoration-success="x_available_qty &gt;= x_qty_damaged"/>
            </group>
            <group string="بيانات التسجيل">
                <field name="x_date" string="تاريخ التسجيل" readonly="1"/>
                <field name="x_user_id" string="المسجِّل" readonly="1"/>
                <field name="x_confirmed_date" string="تاريخ الخصم" readonly="1" invisible="x_state != 'deducted'"/>
                <field name="x_confirmed_by_id" string="تم الخصم بواسطة" readonly="1" invisible="x_state != 'deducted'"/>
            </group>
        </group>
        <notebook>
            <page string="سبب الإتلاف / العيب" name="reason">
                <field name="x_reason" placeholder="اكتب سبب الإتلاف بالتفصيل..."
                    readonly="x_state == 'deducted'"/>
            </page>
        </notebook>
    </sheet>
    <chatter/>
</form>""",
        },
        {
            "name": "x_es_damaged_item.search",
            "model": "x_es_damaged_item",
            "type": "search",
            "arch": """<search>
    <field name="x_name" string="المرجع"/>
    <field name="x_product_id" string="المنتج"/>
    <field name="x_location_id" string="الموقع"/>
    <separator/>
    <filter name="filter_draft" string="مسودة" domain="[('x_state','=','draft')]"/>
    <filter name="filter_deducted" string="تم الخصم" domain="[('x_state','=','deducted')]"/>
    <separator/>
    <filter name="filter_date" string="تاريخ التسجيل" date="x_date"/>
    <group>
        <filter name="group_product" string="المنتج" context="{'group_by':'x_product_id'}"/>
        <filter name="group_location" string="الموقع" context="{'group_by':'x_location_id'}"/>
        <filter name="group_date" string="الشهر" context="{'group_by':'x_date:month'}"/>
    </group>
</search>""",
        },

        # ==================== PURCHASE ORDER ====================
        {
            "name": "x_es_purchase_order.list",
            "model": "x_es_purchase_order",
            "type": "list",
            "arch": """<list class="text-center"
    decoration-success="x_state == 'confirmed'"
    decoration-warning="x_state == 'draft'"
    decoration-muted="x_state == 'cancelled'">
    <field name="x_currency_id" column_invisible="1"/>
    <field name="x_name" string="رقم الفاتورة" decoration-bf="1"/>
    <field name="x_vendor_id" string="المورد"/>
    <field name="x_receiving_location_id" string="موقع الاستلام"/>
    <field name="x_date" string="التاريخ"/>
    <field name="x_user_id" string="المسؤول" widget="many2one_avatar_user" optional="show"/>
    <field name="x_total_amount" string="الإجمالي" widget="monetary" options="{'currency_field': 'x_currency_id'}" sum="الإجمالي"/>
    <field name="x_amount_paid" string="المدفوع" widget="monetary" options="{'currency_field': 'x_currency_id'}" sum="المدفوع"
        decoration-danger="x_amount_paid == 0"
        decoration-warning="x_amount_paid &gt; 0 and x_amount_paid &lt; x_total_amount"
        decoration-success="x_amount_paid == x_total_amount"/>
    <field name="x_amount_due" string="المتبقي" widget="monetary" options="{'currency_field': 'x_currency_id'}" sum="المتبقي"
        decoration-danger="x_amount_due &gt; 0"
        decoration-success="x_amount_due == 0"/>
    <field name="x_payment_state" string="حالة السداد" widget="badge"
        decoration-success="x_payment_state == 'paid'"
        decoration-warning="x_payment_state == 'partial'"
        decoration-danger="x_payment_state == 'not_paid'"/>
    <field name="x_state" string="الحالة" widget="badge"
        decoration-success="x_state == 'confirmed'"
        decoration-warning="x_state == 'draft'"
        decoration-danger="x_state == 'cancelled'"/>
</list>""",
        },
        {
            "name": "x_es_purchase_order.kanban",
            "model": "x_es_purchase_order",
            "type": "kanban",
            "arch": """<kanban default_group_by="x_state" class="o_kanban_small_column" records_draggable="0">
    <field name="x_name"/>
    <field name="x_vendor_id"/>
    <field name="x_receiving_location_id"/>
    <field name="x_date"/>
    <field name="x_user_id"/>
    <field name="x_state"/>
    <field name="x_payment_state"/>
    <field name="x_currency_id"/>
    <field name="x_total_amount"/>
    <field name="x_amount_due"/>
    <progressbar field="x_payment_state" colors='{"paid": "success", "partial": "warning", "not_paid": "danger"}' sum_field="x_total_amount"/>
    <templates>
        <t t-name="card">
            <div class="d-flex justify-content-between align-items-center mb-1">
                <strong class="o_kanban_record_title"><field name="x_name"/></strong>
                <field name="x_payment_state" widget="badge"
                    decoration-success="x_payment_state == 'paid'"
                    decoration-warning="x_payment_state == 'partial'"
                    decoration-danger="x_payment_state == 'not_paid'"/>
            </div>
            <div class="text-muted small">
                <i class="fa fa-truck me-1"/> <field name="x_vendor_id"/>
            </div>
            <div class="text-muted small">
                <i class="fa fa-map-marker me-1"/> <field name="x_receiving_location_id"/>
            </div>
            <footer class="pt-2 mt-2 border-top d-flex justify-content-between align-items-center">
                <div>
                    <strong class="text-primary">
                        <field name="x_total_amount" widget="monetary" options="{'currency_field': 'x_currency_id'}"/>
                    </strong>
                    <div class="text-danger small" invisible="x_amount_due &lt;= 0">
                        متبقي: <field name="x_amount_due" widget="monetary" options="{'currency_field': 'x_currency_id'}"/>
                    </div>
                </div>
                <field name="x_user_id" widget="many2one_avatar_user"/>
            </footer>
        </t>
    </templates>
</kanban>""",
        },
        {
            "name": "x_es_purchase_order.pivot",
            "model": "x_es_purchase_order",
            "type": "pivot",
            "arch": """<pivot string="تقرير المشتريات المحوري" sample="1">
    <field name="x_vendor_id" type="row"/>
    <field name="x_state" type="col"/>
    <field name="x_total_amount" type="measure"/>
    <field name="x_amount_paid" type="measure"/>
    <field name="x_amount_due" type="measure"/>
</pivot>""",
        },
        {
            "name": "x_es_purchase_order.graph",
            "model": "x_es_purchase_order",
            "type": "graph",
            "arch": """<graph string="تحليل المشتريات" type="bar" sample="1">
    <field name="x_vendor_id"/>
    <field name="x_total_amount" type="measure"/>
</graph>""",
        },
        {
            "name": "x_es_purchase_order.form",
            "model": "x_es_purchase_order",
            "type": "form",
            "arch": f"""<form>
    <header>
        <button name="{btn['purchase_confirm']}" type="action"
            string="تأكيد الاستلام وتحديث التكلفة (AVCO)" icon="fa-check" class="btn-success"
            invisible="x_state != 'draft'"/>
        <button name="{btn['purchase_register_payment']}" type="action"
            string="سداد دفعة للمورد" icon="fa-credit-card" class="btn-primary"
            invisible="x_state != 'confirmed' or x_amount_due &lt;= 0"/>
        <button name="{btn['purchase_cancel']}" type="action"
            string="إلغاء الفاتورة" icon="fa-times" class="btn-danger"
            invisible="x_state != 'draft'"/>
        <button name="{btn['purchase_reset_draft']}" type="action"
            string="إعادة إلى مسودة" icon="fa-undo" class="btn-warning"
            invisible="x_state != 'cancelled'"/>
        <field name="x_state" widget="statusbar" statusbar_visible="draft,confirmed,cancelled"/>
    </header>
    <sheet>
        <field name="x_currency_id" invisible="1"/>
        <widget name="web_ribbon" title="مسددة بالكامل" bg_color="bg-success"
            invisible="x_state != 'confirmed' or x_payment_state != 'paid'"/>
        <widget name="web_ribbon" title="سداد جزئي" bg_color="bg-warning"
            invisible="x_state != 'confirmed' or x_payment_state != 'partial'"/>
        <widget name="web_ribbon" title="غير مسددة" bg_color="bg-danger"
            invisible="x_state != 'confirmed' or x_payment_state != 'not_paid'"/>
        <widget name="web_ribbon" title="ملغاة" bg_color="bg-secondary"
            invisible="x_state != 'cancelled'"/>
        <div class="oe_title">
            <h1><field name="x_name" readonly="1"/></h1>
        </div>
        <group>
            <group string="بيانات الفاتورة">
                <field name="x_vendor_id" string="المورد" options="{{'no_create': True}}" readonly="x_state != 'draft'"/>
                <field name="x_receiving_location_id" string="موقع الاستلام" options="{{'no_create': True}}" readonly="x_state != 'draft'"/>
                <field name="x_date" string="التاريخ" readonly="x_state != 'draft'"/>
            </group>
            <group string="حالة السداد والتأكيد">
                <field name="x_payment_state" string="حالة السداد" widget="badge" readonly="1"
                    decoration-success="x_payment_state == 'paid'"
                    decoration-warning="x_payment_state == 'partial'"
                    decoration-danger="x_payment_state == 'not_paid'"/>
                <field name="x_user_id" string="المسؤول" readonly="1"/>
                <field name="x_confirmed_date" string="تاريخ التأكيد" readonly="1" invisible="x_state != 'confirmed'"/>
            </group>
        </group>
        <notebook>
            <page string="بنود الفاتورة" name="lines">
                <field name="x_line_ids" readonly="x_state != 'draft'">
                    <list editable="bottom">
                        <field name="x_currency_id" column_invisible="1"/>
                        <field name="x_product_id" string="المنتج" options="{{'no_create': True, 'no_quick_create': True}}"/>
                        <field name="x_qty" string="الكمية"/>
                        <field name="x_unit_price" string="سعر الشراء للوحدة" widget="monetary" options="{{'currency_field': 'x_currency_id'}}"/>
                        <field name="x_sale_price" string="سعر البيع المقترح" widget="monetary" options="{{'currency_field': 'x_currency_id'}}"/>
                        <field name="x_subtotal" string="الإجمالي الفرعي" widget="monetary" options="{{'currency_field': 'x_currency_id'}}" readonly="1"/>
                    </list>
                </field>
                <group class="oe_subtotal_footer oe_right">
                    <field name="x_total_amount" string="إجمالي الفاتورة" widget="monetary" options="{{'currency_field': 'x_currency_id'}}" readonly="1"/>
                    <field name="x_amount_paid" string="المدفوع" widget="monetary" options="{{'currency_field': 'x_currency_id'}}" readonly="1"/>
                    <field name="x_amount_due" string="المتبقي للمورد" widget="monetary" options="{{'currency_field': 'x_currency_id'}}" readonly="1"
                        decoration-danger="x_amount_due &gt; 0"
                        decoration-success="x_amount_due == 0"
                        class="oe_subtotal_footer_separator fw-bold"/>
                </group>
            </page>
            <page string="معلومات إضافية" name="other_info">
                <field name="x_note" placeholder="ملاحظات الشراء..." readonly="x_state != 'draft'"/>
            </page>
        </notebook>
    </sheet>
    <chatter/>
</form>""",
        },
        {
            "name": "x_es_purchase_order.search",
            "model": "x_es_purchase_order",
            "type": "search",
            "arch": """<search>
    <field name="x_name" string="رقم الفاتورة"/>
    <field name="x_vendor_id" string="المورد"/>
    <field name="x_receiving_location_id" string="موقع الاستلام"/>
    <separator/>
    <filter name="filter_draft" string="مسودة" domain="[('x_state','=','draft')]"/>
    <filter name="filter_confirmed" string="مؤكدة" domain="[('x_state','=','confirmed')]"/>
    <filter name="filter_cancelled" string="ملغاة" domain="[('x_state','=','cancelled')]"/>
    <separator/>
    <filter name="filter_has_due" string="لديها متبقي للمورد" domain="[('x_amount_due','&gt;',0),('x_state','=','confirmed')]"/>
    <filter name="filter_date" string="التاريخ" date="x_date"/>
    <group>
        <filter name="group_vendor" string="المورد" context="{'group_by':'x_vendor_id'}"/>
        <filter name="group_location" string="موقع الاستلام" context="{'group_by':'x_receiving_location_id'}"/>
        <filter name="group_user" string="المسؤول" context="{'group_by':'x_user_id'}"/>
        <filter name="group_state" string="الحالة" context="{'group_by':'x_state'}"/>
        <filter name="group_date" string="الشهر" context="{'group_by':'x_date:month'}"/>
    </group>
</search>""",
        },

        # ==================== SALE ORDER ====================
        {
            "name": "x_es_sale_order.list",
            "model": "x_es_sale_order",
            "type": "list",
            "arch": """<list class="text-center"
    decoration-success="x_state == 'completed'"
    decoration-warning="x_state == 'draft'"
    decoration-muted="x_state == 'cancelled'">
    <field name="x_currency_id" column_invisible="1"/>
    <field name="x_name" string="رقم الفاتورة" decoration-bf="1"/>
    <field name="x_customer_id" string="العميل"/>
    <field name="x_selling_location_id" string="الفرع"/>
    <field name="x_date" string="التاريخ"/>
    <field name="x_user_id" string="الكاشير" widget="many2one_avatar_user" optional="show"/>
    <field name="x_total_amount" string="الإجمالي" widget="monetary" options="{'currency_field': 'x_currency_id'}" sum="الإجمالي"/>
    <field name="x_amount_paid" string="المدفوع" widget="monetary" options="{'currency_field': 'x_currency_id'}" sum="المدفوع"
        decoration-danger="x_amount_paid == 0 and x_state == 'completed'"
        decoration-warning="x_amount_paid &gt; 0 and x_amount_due &gt; 0"
        decoration-success="x_amount_due == 0 and x_state == 'completed'"/>
    <field name="x_amount_due" string="المتبقي" widget="monetary" options="{'currency_field': 'x_currency_id'}" sum="المتبقي"
        decoration-danger="x_amount_due &gt; 0"
        decoration-success="x_amount_due == 0"/>
    <field name="x_payment_state" string="حالة السداد" widget="badge"
        decoration-success="x_payment_state == 'paid'"
        decoration-warning="x_payment_state == 'partial'"
        decoration-danger="x_payment_state == 'not_paid'"/>
    <field name="x_state" string="الحالة" widget="badge"
        decoration-success="x_state == 'completed'"
        decoration-warning="x_state == 'draft'"
        decoration-danger="x_state == 'cancelled'"/>
</list>""",
        },
        {
            "name": "x_es_sale_order.kanban",
            "model": "x_es_sale_order",
            "type": "kanban",
            "arch": """<kanban default_group_by="x_state" class="o_kanban_small_column" records_draggable="0">
    <field name="x_name"/>
    <field name="x_customer_id"/>
    <field name="x_selling_location_id"/>
    <field name="x_date"/>
    <field name="x_user_id"/>
    <field name="x_state"/>
    <field name="x_payment_state"/>
    <field name="x_currency_id"/>
    <field name="x_total_amount"/>
    <field name="x_amount_due"/>
    <progressbar field="x_payment_state" colors='{"paid": "success", "partial": "warning", "not_paid": "danger"}' sum_field="x_total_amount"/>
    <templates>
        <t t-name="card">
            <div class="d-flex justify-content-between align-items-center mb-1">
                <strong class="o_kanban_record_title"><field name="x_name"/></strong>
                <field name="x_payment_state" widget="badge"
                    decoration-success="x_payment_state == 'paid'"
                    decoration-warning="x_payment_state == 'partial'"
                    decoration-danger="x_payment_state == 'not_paid'"/>
            </div>
            <div class="text-muted small">
                <i class="fa fa-user me-1"/> <field name="x_customer_id"/>
            </div>
            <div class="text-muted small">
                <i class="fa fa-map-marker me-1"/> <field name="x_selling_location_id"/>
            </div>
            <footer class="pt-2 mt-2 border-top d-flex justify-content-between align-items-center">
                <div>
                    <strong class="text-primary">
                        <field name="x_total_amount" widget="monetary" options="{'currency_field': 'x_currency_id'}"/>
                    </strong>
                    <div class="text-danger small" invisible="x_amount_due &lt;= 0">
                        متبقي: <field name="x_amount_due" widget="monetary" options="{'currency_field': 'x_currency_id'}"/>
                    </div>
                </div>
                <field name="x_user_id" widget="many2one_avatar_user"/>
            </footer>
        </t>
    </templates>
</kanban>""",
        },
        {
            "name": "x_es_sale_order.pivot",
            "model": "x_es_sale_order",
            "type": "pivot",
            "arch": """<pivot string="تقرير المبيعات المحوري" sample="1">
    <field name="x_selling_location_id" type="row"/>
    <field name="x_state" type="col"/>
    <field name="x_total_amount" type="measure"/>
    <field name="x_total_profit" type="measure"/>
    <field name="x_amount_paid" type="measure"/>
    <field name="x_amount_due" type="measure"/>
</pivot>""",
        },
        {
            "name": "x_es_sale_order.graph",
            "model": "x_es_sale_order",
            "type": "graph",
            "arch": """<graph string="تحليل المبيعات" type="bar" sample="1">
    <field name="x_selling_location_id"/>
    <field name="x_total_amount" type="measure"/>
</graph>""",
        },
        {
            "name": "x_es_sale_order.form",
            "model": "x_es_sale_order",
            "type": "form",
            "arch": f"""<form>
    <header>
        <button name="{btn['sale_complete']}" type="action"
            string="إتمام البيع وخصم المخزون" icon="fa-check" class="btn-success"
            invisible="x_state != 'draft'"/>
        <button name="{btn['sale_register_payment']}" type="action"
            string="تسجيل دفعة عميل" icon="fa-money" class="btn-primary"
            invisible="x_state != 'completed' or x_amount_due &lt;= 0"/>
        <button name="{btn['sale_print_receipt']}" type="action"
            string="طباعة إيصال (80mm)" icon="fa-print" class="btn-info"
            invisible="x_state != 'completed'"/>
        <button name="{btn['sale_cancel']}" type="action"
            string="إلغاء الفاتورة" icon="fa-times" class="btn-danger"
            groups="x_electrical_shop.group_es_manager"
            invisible="x_state != 'completed'"
            confirm="هل أنت متأكد من إلغاء الفاتورة؟ سيتم إعادة الكميات للمخزون وتصفير المدفوعات المسجلة."/>
        <button name="{btn['sale_reset_draft']}" type="action"
            string="إعادة إلى مسودة" icon="fa-undo" class="btn-warning"
            groups="x_electrical_shop.group_es_manager"
            invisible="x_state != 'cancelled'"/>
        <field name="x_state" widget="statusbar" statusbar_visible="draft,completed,cancelled"/>
    </header>
    <sheet>
        <field name="x_currency_id" invisible="1"/>
        <widget name="web_ribbon" title="مدفوع بالكامل" bg_color="bg-success"
            invisible="x_state != 'completed' or x_payment_state != 'paid'"/>
        <widget name="web_ribbon" title="مدفوع جزئياً" bg_color="bg-warning"
            invisible="x_state != 'completed' or x_payment_state != 'partial'"/>
        <widget name="web_ribbon" title="غير مدفوع" bg_color="bg-danger"
            invisible="x_state != 'completed' or x_payment_state != 'not_paid'"/>
        <widget name="web_ribbon" title="ملغاة" bg_color="bg-secondary"
            invisible="x_state != 'cancelled'"/>
        <div class="oe_title">
            <h1><field name="x_name" readonly="1"/></h1>
        </div>
        <group>
            <group string="بيانات الفاتورة">
                <field name="x_customer_id" string="العميل" options="{{'no_create': True}}" readonly="x_state != 'draft'"/>
                <field name="x_selling_location_id" string="فرع البيع" options="{{'no_create': True}}" readonly="x_state != 'draft'"/>
                <field name="x_date" string="التاريخ والوقت" readonly="x_state != 'draft'"/>
            </group>
            <group string="حالة السداد والكاشير">
                <field name="x_payment_state" string="حالة السداد" widget="badge" readonly="1"
                    decoration-success="x_payment_state == 'paid'"
                    decoration-warning="x_payment_state == 'partial'"
                    decoration-danger="x_payment_state == 'not_paid'"/>
                <field name="x_user_id" string="الكاشير" readonly="1"/>
                <field name="x_completed_date" string="تاريخ الإتمام" readonly="1" invisible="x_state != 'completed'"/>
            </group>
        </group>
        <group string="مسح الباركود السريع" invisible="x_state != 'draft'">
            <field name="x_barcode_scan" string="امسح أو اكتب الباركود" nolabel="1"
                placeholder="امسح الباركود بالماسح لإضافة المنتج تلقائياً..."/>
        </group>
        <notebook>
            <page string="بنود الفاتورة" name="lines">
                <field name="x_line_ids" readonly="x_state != 'draft'">
                    <list editable="bottom">
                        <field name="x_currency_id" column_invisible="1"/>
                        <field name="x_product_id" string="المنتج" options="{{'no_create': True, 'no_quick_create': True}}"/>
                        <field name="x_qty" string="الكمية"/>
                        <field name="x_available_qty" string="المتوفر بالفرع" readonly="1"
                            decoration-danger="x_available_qty == 0"
                            decoration-warning="x_available_qty &gt; 0 and x_available_qty &lt; x_qty"
                            decoration-success="x_available_qty &gt;= x_qty"/>
                        <field name="x_unit_price" string="سعر البيع" widget="monetary" options="{{'currency_field': 'x_currency_id'}}"/>
                        <field name="x_subtotal" string="الإجمالي الفرعي" widget="monetary" options="{{'currency_field': 'x_currency_id'}}" readonly="1"/>
                    </list>
                </field>
                <group class="oe_subtotal_footer oe_right">
                    <field name="x_total_amount" string="إجمالي الفاتورة" widget="monetary" options="{{'currency_field': 'x_currency_id'}}" readonly="1"/>
                    <field name="x_amount_paid" string="المدفوع" widget="monetary" options="{{'currency_field': 'x_currency_id'}}" readonly="1"/>
                    <field name="x_amount_due" string="المتبقي" widget="monetary" options="{{'currency_field': 'x_currency_id'}}" readonly="1"
                        decoration-danger="x_amount_due &gt; 0"
                        decoration-success="x_amount_due == 0"
                        class="oe_subtotal_footer_separator fw-bold"/>
                    <field name="x_total_profit" string="صافي الربح" widget="monetary" options="{{'currency_field': 'x_currency_id'}}" readonly="1"
                        groups="x_electrical_shop.group_es_manager"
                        invisible="x_state != 'completed'"/>
                    <field name="x_profit_margin" string="هامش الربح (%)" readonly="1"
                        groups="x_electrical_shop.group_es_manager"
                        invisible="x_state != 'completed'"/>
                </group>
            </page>
            <page string="معلومات إضافية" name="other_info">
                <field name="x_note" placeholder="ملاحظات الطلب..." readonly="x_state != 'draft'"/>
            </page>
        </notebook>
    </sheet>
    <chatter/>
</form>""",
        },
        {
            "name": "x_es_sale_order.search",
            "model": "x_es_sale_order",
            "type": "search",
            "arch": """<search>
    <field name="x_name" string="رقم الفاتورة أو باركود منتج"
        filter_domain="['|', ('x_name', 'ilike', self), ('x_line_ids.x_product_id.x_barcode', '=', self)]"/>
    <field name="x_customer_id" string="العميل"/>
    <field name="x_selling_location_id" string="الفرع"/>
    <field name="x_user_id" string="الكاشير"/>
    <separator/>
    <filter name="filter_draft" string="مسودة" domain="[('x_state','=','draft')]"/>
    <filter name="filter_completed" string="مكتملة" domain="[('x_state','=','completed')]"/>
    <filter name="filter_cancelled" string="ملغاة" domain="[('x_state','=','cancelled')]"/>
    <separator/>
    <filter name="filter_not_paid" string="غير مدفوعة" domain="[('x_payment_state','=','not_paid'),('x_state','=','completed')]"/>
    <filter name="filter_partial" string="مدفوعة جزئياً" domain="[('x_payment_state','=','partial')]"/>
    <filter name="filter_paid" string="مدفوعة بالكامل" domain="[('x_payment_state','=','paid')]"/>
    <separator/>
    <filter name="filter_date" string="التاريخ" date="x_date"/>
    <group>
        <filter name="group_customer" string="العميل" context="{'group_by':'x_customer_id'}"/>
        <filter name="group_location" string="الفرع" context="{'group_by':'x_selling_location_id'}"/>
        <filter name="group_user" string="الكاشير" context="{'group_by':'x_user_id'}"/>
        <filter name="group_state" string="الحالة" context="{'group_by':'x_state'}"/>
        <filter name="group_payment" string="حالة السداد" context="{'group_by':'x_payment_state'}"/>
        <filter name="group_date" string="الشهر" context="{'group_by':'x_date:month'}"/>
    </group>
</search>""",
        },

        # ==================== WIZARDS ====================
        {
            "name": "x_es_payment_wizard.form",
            "model": "x_es_payment_wizard",
            "type": "form",
            "arch": f"""<form string="تسجيل دفعة نقدية / بنكية">
    <sheet>
        <field name="x_currency_id" invisible="1"/>
        <div class="alert alert-info text-center" role="alert">
            <strong>نافذة سداد الدفعات المالية</strong> — تسجيل الدفعات النقدية والتحويلات للعملاء والموردين
        </div>
        <group>
            <group string="بيانات الفاتورة">
                <field name="x_payment_type" widget="radio" options="{{'horizontal': true}}"/>
                <field name="x_sale_order_id"
                    domain="[('x_state', '=', 'completed'), ('x_amount_due', '&gt;', 0)]"
                    invisible="x_payment_type != 'sale'"
                    required="x_payment_type == 'sale'"
                    options="{{'no_create': True}}"/>
                <field name="x_purchase_order_id"
                    domain="[('x_state', '=', 'confirmed'), ('x_amount_due', '&gt;', 0)]"
                    invisible="x_payment_type != 'purchase'"
                    required="x_payment_type == 'purchase'"
                    options="{{'no_create': True}}"/>
                <field name="x_partner_id" readonly="1" string="الطرف المستفيد"/>
            </group>
            <group string="الملخص المالي">
                <field name="x_total_amount" readonly="1" string="إجمالي الفاتورة" widget="monetary" options="{{'currency_field': 'x_currency_id'}}"/>
                <field name="x_amount_paid_previously" readonly="1" string="المدفوع مسبقاً" widget="monetary" options="{{'currency_field': 'x_currency_id'}}"/>
                <field name="x_amount_due" readonly="1" string="المتبقي المستحق" widget="monetary" options="{{'currency_field': 'x_currency_id'}}"
                    decoration-danger="x_amount_due &gt; 0"
                    decoration-success="x_amount_due == 0"/>
            </group>
        </group>
        <separator string="بيانات الدفعة الحالية"/>
        <group>
            <group>
                <field name="x_payment_amount" string="المبلغ المسدد الآن" widget="monetary" options="{{'currency_field': 'x_currency_id'}}" class="fw-bold text-success"/>
                <field name="x_payment_method" string="طريقة الدفع" widget="radio"/>
            </group>
            <group>
                <field name="x_payment_date" string="تاريخ ووقت السداد"/>
                <field name="x_note" string="ملاحظات الدفعة" placeholder="رقم التحويل / الشيك أو اسم المستلم..."/>
            </group>
        </group>
    </sheet>
    <footer>
        <button name="{btn['payment_confirm']}" type="action"
            string="تأكيد السداد وحفظ الدفعة" icon="fa-check" class="btn-success"/>
        <button string="إلغاء" class="btn-secondary" special="cancel"/>
    </footer>
</form>""",
        },
        {
            "name": "x_es_barcode_label_wizard.form",
            "model": "x_es_barcode_label_wizard",
            "type": "form",
            "arch": f"""<form string="طباعة ملصقات الباركود">
    <sheet>
        <field name="x_currency_id" invisible="1"/>
        <div class="alert alert-info text-center" role="alert">
            <strong>طباعة باركود للمنتجات</strong> — مخصص لطابعات الباركود الحرارية (مقاس 38 × 25 مم)
        </div>
        <group>
            <group string="المنتج الأساسي">
                <field name="x_product_id" options="{{'no_create': True}}"/>
                <field name="x_code" readonly="1"/>
                <field name="x_barcode" readonly="1"/>
                <field name="x_sale_price" widget="monetary" options="{{'currency_field': 'x_currency_id'}}" readonly="1"/>
            </group>
            <group string="إعدادات الطباعة">
                <field name="x_qty_to_print" widget="integer" class="fw-bold text-primary"/>
            </group>
        </group>
        <notebook>
            <page string="طباعة مجمعة لعدة منتجات (اختياري)" name="batch_lines">
                <field name="x_line_ids">
                    <list editable="bottom">
                        <field name="x_product_id" options="{{'no_create': True}}"/>
                        <field name="x_qty" widget="integer"/>
                    </list>
                </field>
            </page>
        </notebook>
    </sheet>
    <footer>
        <button name="{btn['barcode_wizard_print']}" type="action"
            string="طباعة الملصقات الآن" icon="fa-print" class="btn-primary"/>
        <button string="إلغاء" class="btn-secondary" special="cancel"/>
    </footer>
</form>""",
        },
    ]


def get_window_action_definitions(search_views: Dict[str, int]) -> List[Dict[str, Any]]:
    return [
        {
            "key": "sale_order",
            "name": "فواتير البيع",
            "res_model": "x_es_sale_order",
            "view_mode": "list,kanban,form,pivot,graph",
            "search_view_id": search_views.get("x_es_sale_order"),
            "help": "<p class='o_view_nocontent_smiling_face'>قم بإنشاء أول فاتورة بيع / نقطة بيع جديدة!</p><p>يمكنك تسجيل عمليات البيع ومسح الباركود وخصم المخزون فورياً مع طباعة إيصالات حرارية.</p>",
        },
        {
            "key": "purchase_order",
            "name": "فواتير الشراء",
            "res_model": "x_es_purchase_order",
            "view_mode": "list,kanban,form,pivot,graph",
            "search_view_id": search_views.get("x_es_purchase_order"),
            "help": "<p class='o_view_nocontent_smiling_face'>قم بإنشاء أول فاتورة مشتريات وتوريد جديدة!</p><p>يمكنك استلام البضائع من الموردين وتحديث التكلفة (AVCO) وزيادة أرصدة المخازن فورياً.</p>",
        },
        {
            "key": "product_category",
            "name": "فئات المنتجات",
            "res_model": "x_es_product_category",
            "view_mode": "list",
            "search_view_id": search_views.get("x_es_product_category"),
            "help": "<p class='o_view_nocontent_smiling_face'>أضف فئات الأجهزة الكهربائية (تكييفات، ثلاجات، غسالات، شاشات...).</p>",
        },
        {
            "key": "product_brand",
            "name": "الماركات والبراندات",
            "res_model": "x_es_product_brand",
            "view_mode": "list",
            "search_view_id": search_views.get("x_es_product_brand"),
            "help": "<p class='o_view_nocontent_smiling_face'>أضف ماركات الأجهزة الكهربائية (شارب، إل جي، تورنيدو، فريش، توشيبا...).</p>",
        },
        {
            "key": "product",
            "name": "المنتجات والأجهزة",
            "res_model": "x_es_product",
            "view_mode": "kanban,list,form",
            "search_view_id": search_views.get("x_es_product"),
            "context": "{'search_default_filter_active': 1}",
            "help": "<p class='o_view_nocontent_smiling_face'>قم بإضافة أول منتج أو جهاز كهربائي جديد!</p><p>يمكنك تعريف الأصناف، الباركود، أسعار البيع والتكلفة، وتصنيف الأجهزة.</p>",
        },
        {
            "key": "stock_line",
            "name": "أرصدة المخزون بالكامل",
            "res_model": "x_es_stock_line",
            "view_mode": "list",
            "search_view_id": search_views.get("x_es_stock_line"),
            "help": "<p class='o_view_nocontent_smiling_face'>لا توجد أرصدة مخزون مسجلة بعد.</p><p>يتم تحديث أرصدة الفروع والمخازن تلقائياً عند تأكيد فواتير الشراء وعمليات البيع.</p>",
        },
        {
            "key": "location",
            "name": "الفروع والمخازن",
            "res_model": "x_es_location",
            "view_mode": "list,form",
            "search_view_id": search_views.get("x_es_location"),
            "help": "<p class='o_view_nocontent_smiling_face'>قم بإضافة أول فرع أو مخزن جديد!</p><p>يمكنك تعريف المعارض والفروع والمستودعات ومتابعة أرصدة كل موقع بدقة.</p>",
        },
        {
            "key": "stock_transfer",
            "name": "التحويلات الداخلية",
            "res_model": "x_es_stock_transfer",
            "view_mode": "list,form",
            "search_view_id": search_views.get("x_es_stock_transfer"),
            "help": "<p class='o_view_nocontent_smiling_face'>قم بإنشاء أول أمر تحويل بضاعة بين الفروع والمخازن!</p><p>يتم التحقق اللحظي من توفر الرصيد في الموقع المصدر قبل تحويله تلقائياً للوجهة.</p>",
        },
        {
            "key": "damaged_item",
            "name": "سجلات التلف",
            "res_model": "x_es_damaged_item",
            "view_mode": "list,form",
            "search_view_id": search_views.get("x_es_damaged_item"),
            "help": "<p class='o_view_nocontent_smiling_face'>قم بتسجيل أول صنف أو جهاز تالف!</p><p>يمكنك إثبات عيوب الصناعة وإرفاق الصور وخصم الكميات التالفة من المخزون رسمياً.</p>",
        },
        {
            "key": "partner_all",
            "name": "جميع جهات الاتصال",
            "res_model": "x_es_partner",
            "view_mode": "list,form",
            "search_view_id": search_views.get("x_es_partner"),
            "help": "<p class='o_view_nocontent_smiling_face'>قم بإضافة أول شريك (عميل أو مورد)!</p>",
        },
        {
            "key": "partner_customer",
            "name": "العملاء",
            "res_model": "x_es_partner",
            "view_mode": "list,form",
            "domain": "[('x_partner_type','in',['customer','both'])]",
            "context": "{'default_x_partner_type': 'customer'}",
            "search_view_id": search_views.get("x_es_partner"),
            "help": "<p class='o_view_nocontent_smiling_face'>قم بإضافة أول عميل جديد!</p>",
        },
        {
            "key": "partner_vendor",
            "name": "الموردون",
            "res_model": "x_es_partner",
            "view_mode": "list,form",
            "domain": "[('x_partner_type','in',['vendor','both'])]",
            "context": "{'default_x_partner_type': 'vendor'}",
            "search_view_id": search_views.get("x_es_partner"),
            "help": "<p class='o_view_nocontent_smiling_face'>قم بإضافة أول مورد جديد!</p>",
        },
        {
            "key": "payment_wizard_sale",
            "name": "تسجيل دفعة عميل",
            "res_model": "x_es_payment_wizard",
            "view_mode": "form",
            "target": "new",
            "context": "{'default_x_payment_type': 'sale'}",
        },
        {
            "key": "payment_wizard_purchase",
            "name": "سداد دفعة لمورد",
            "res_model": "x_es_payment_wizard",
            "view_mode": "form",
            "target": "new",
            "context": "{'default_x_payment_type': 'purchase'}",
        },
        {
            "key": "barcode_wizard",
            "name": "طباعة ملصقات الباركود",
            "res_model": "x_es_barcode_label_wizard",
            "view_mode": "form",
            "target": "new",
        },
    ]


# ---------------------------------------------------------------------------
# Deployer Engine
# ---------------------------------------------------------------------------

class ElectricalShopDeployer:
    """Idempotent deployer, verifier, and cleaner for Electrical Shop on Odoo 20."""

    def __init__(
        self,
        client: OdooClient,
        single_root: bool = False,
        hide_other_menus: bool = True,
        multi_root: Optional[bool] = None,
        logger=print,
    ):
        self.client = client
        if multi_root is not None:
            single_root = not multi_root
        self.single_root = single_root
        self.hide_other_menus = hide_other_menus
        self.log = logger
        self.schema_cache: Dict[str, Dict[str, Any]] = {}
        self.model_ids: Dict[str, int] = {}
        self.field_ids: Dict[Tuple[str, str], int] = {}
        self.group_ids: Dict[str, int] = {}
        self.button_action_ids: Dict[str, int] = {}
        self.paperformat_ids: Dict[str, int] = {}
        self.report_ids: Dict[str, int] = {}
        self.view_ids: Dict[str, int] = {}
        self.search_view_ids: Dict[str, int] = {}
        self.window_action_ids: Dict[str, int] = {}
        self.menu_ids: Dict[str, int] = {}
        self.dashboard_action_id: Optional[int] = None

    def _fields_for(self, model_name: str) -> Dict[str, Any]:
        if model_name not in self.schema_cache:
            self.schema_cache[model_name] = self.client.fields_get(model_name)
        return self.schema_cache[model_name]

    def _filter_writable(self, meta_model: str, vals: Dict[str, Any]) -> Dict[str, Any]:
        schema = self._fields_for(meta_model)
        if not schema:
            return vals
        return {k: v for k, v in vals.items() if k in schema}

    def _access_model(self) -> str:
        """Odoo 20 replaced ir.model.access with ir.access (check ir.model.access_ids relation)."""
        im_fields = self._fields_for("ir.model")
        rel = (im_fields.get("access_ids") or {}).get("relation")
        return "ir.access" if rel == "ir.access" else "ir.model.access"

    def check_connection(self) -> Dict[str, Any]:
        user = self.client.connect()
        self.log(f"[OK] Connected via protocol={self.client.protocol} as {user.get('login')} (uid={user.get('id')})")
        acl_model = self._access_model()
        meta_models = [
            "ir.model",
            "ir.model.fields",
            "ir.model.fields.selection",
            "res.groups",
            acl_model,
            "ir.sequence",
            "ir.actions.server",
            "base.automation",
            "ir.ui.view",
            "ir.actions.act_window",
            "ir.actions.report",
            "report.paperformat",
            "ir.ui.menu",
            "ir.model.data",
        ]
        summary: Dict[str, List[str]] = {}
        for m in meta_models:
            try:
                f = self._fields_for(m)
                summary[m] = sorted(f.keys())
            except Exception as exc:
                summary[m] = [f"ERROR: {exc}"]
        groups_schema = summary.get("res.groups", [])
        if "privilege_id" in groups_schema:
            self.log("[INFO] Detected Odoo 19/20 security schema (res.groups.privilege_id)")
        else:
            self.log("[INFO] Detected legacy security schema (res.groups.category_id)")
        return {"user": user, "protocol": self.client.protocol, "schemas": summary}

    # ---- Ensure Helpers ----

    def ensure_model(self, spec: Dict[str, Any]) -> int:
        model_name = spec["model"]
        existing = self.client.search_read("ir.model", [["model", "=", model_name]], fields=["id", "name"], limit=1)
        vals: Dict[str, Any] = {
            "name": spec["name"],
            "model": model_name,
            "state": "manual",
            "is_mail_thread": spec.get("is_mail_thread", False),
            "is_mail_activity": spec.get("is_mail_activity", False),
            "transient": spec.get("transient", False),
        }
        vals = {k: v for k, v in vals.items() if v is not None}
        filtered = self._filter_writable("ir.model", vals)

        if existing:
            rec_id = int(existing[0]["id"])
            upd = {k: v for k, v in filtered.items() if k not in ("model", "state", "transient")}
            if upd:
                self.client.write("ir.model", [rec_id], upd)
        else:
            try:
                rec_id = self.client.create("ir.model", filtered)
            except OdooAPIError as exc:
                if filtered.get("transient"):
                    self.log(f"[WARN] Creating transient model {model_name} failed ({exc}); retrying as regular manual model.")
                    filtered["transient"] = False
                    rec_id = self.client.create("ir.model", filtered)
                else:
                    raise

        self.model_ids[model_name] = rec_id
        return rec_id

    def apply_model_orders(self) -> None:
        """Apply `_order` on ir.model after all stored fields have been created."""
        if "order" not in self._fields_for("ir.model"):
            return
        for spec in get_model_definitions():
            order_val = spec.get("order")
            if not order_val:
                continue
            mid = self.model_ids.get(spec["model"])
            if mid:
                self.client.write("ir.model", [mid], {"order": order_val})

    def _sync_selection_options(self, field_id: int, options: List[Tuple[str, str]]) -> None:
        existing = self.client.search_read(
            "ir.model.fields.selection",
            [["field_id", "=", field_id]],
            fields=["id", "value", "name", "sequence"],
        )
        by_val = {row["value"]: row for row in existing}
        for idx, (val, label) in enumerate(options):
            seq = (idx + 1) * 10
            if val in by_val:
                row = by_val[val]
                if row.get("name") != label or row.get("sequence") != seq:
                    self.client.write("ir.model.fields.selection", [int(row["id"])], {"name": label, "sequence": seq})
            else:
                self.client.create(
                    "ir.model.fields.selection",
                    {"field_id": field_id, "value": val, "name": label, "sequence": seq},
                )

    def ensure_field(self, spec: Dict[str, Any]) -> int:
        model_name = spec["model"]
        field_name = spec["name"]
        model_id = self.model_ids[model_name]
        existing = self.client.search_read(
            "ir.model.fields",
            [["model_id", "=", model_id], ["name", "=", field_name]],
            fields=["id", "ttype"],
            limit=1,
        )

        # Pass 4 deferred compute update
        if spec.get("_pass") == 4:
            if not existing:
                raise RuntimeError(f"Deferred compute field missing: {model_name}.{field_name}")
            rec_id = int(existing[0]["id"])
            upd = self._filter_writable(
                "ir.model.fields",
                {
                    "depends": spec["depends"],
                    "compute": spec["compute"],
                    "store": spec.get("store", True),
                },
            )
            self.client.write("ir.model.fields", [rec_id], upd)
            self.field_ids[(model_name, field_name)] = rec_id
            return rec_id

        vals: Dict[str, Any] = {
            "model_id": model_id,
            "name": field_name,
            "field_description": spec["field_description"],
            "ttype": spec["ttype"],
            "state": "manual",
        }
        for key in (
            "required",
            "readonly",
            "copied",
            "index",
            "help",
            "relation",
            "relation_field",
            "on_delete",
            "domain",
            "depends",
            "compute",
            "store",
            "related",
            "tracking",
            "size",
        ):
            if key in spec and spec[key] is not None:
                vals[key] = spec[key]

        # Enforce Odoo constraint: required M2O cannot use set null
        if vals.get("ttype") == "many2one" and vals.get("required") and vals.get("on_delete") == "set null":
            vals["on_delete"] = "restrict"

        selection_opts = spec.get("selection")
        filtered = self._filter_writable("ir.model.fields", vals)

        if existing:
            rec_id = int(existing[0]["id"])
            upd = {k: v for k, v in filtered.items() if k not in ("model_id", "name", "state", "ttype")}
            if upd:
                self.client.write("ir.model.fields", [rec_id], upd)
            if selection_opts:
                self._sync_selection_options(rec_id, selection_opts)
        else:
            if selection_opts and "selection_ids" in self._fields_for("ir.model.fields"):
                filtered["selection_ids"] = [
                    [0, 0, {"value": val, "name": label, "sequence": (idx + 1) * 10}]
                    for idx, (val, label) in enumerate(selection_opts)
                ]
            rec_id = self.client.create("ir.model.fields", filtered)
            if selection_opts and "selection_ids" not in filtered:
                self._sync_selection_options(rec_id, selection_opts)

        self.field_ids[(model_name, field_name)] = rec_id
        return rec_id

    def ensure_default(self, model_name: str, field_name: str, value: Any) -> None:
        try:
            self.client.call(
                "ir.default",
                "set",
                {"model_name": model_name, "field_name": field_name, "value": value},
            )
        except OdooAPIError as exc:
            self.log(f"[WARN] Could not set ir.default for {model_name}.{field_name}={value!r}: {exc}")

    def ensure_sequence(self, spec: Dict[str, Any]) -> int:
        existing = self.client.search_read("ir.sequence", [["code", "=", spec["code"]]], fields=["id"], limit=1)
        vals = self._filter_writable(
            "ir.sequence",
            {
                "name": spec["name"],
                "code": spec["code"],
                "prefix": spec["prefix"],
                "padding": spec["padding"],
                "number_increment": 1,
                "company_id": False,
            },
        )
        if existing:
            rec_id = int(existing[0]["id"])
            self.client.write("ir.sequence", [rec_id], vals)
            return rec_id
        vals["number_next"] = 1
        return self.client.create("ir.sequence", vals)

    def _resolve_xmlid(self, module: str, name: str) -> Optional[int]:
        rows = self.client.search_read(
            "ir.model.data",
            [["module", "=", module], ["name", "=", name]],
            fields=["res_id"],
            limit=1,
        )
        return int(rows[0]["res_id"]) if rows else None

    def ensure_security_groups(self) -> Dict[str, int]:
        cat_name = "محل الأجهزة الكهربائية"
        cats = self.client.search_read("ir.module.category", [["name", "=", cat_name]], fields=["id"], limit=1)
        if cats:
            cat_id = int(cats[0]["id"])
        else:
            # In Odoo Online SaaS, ir.module.category is read-only for tenant admins;
            # reuse a suitable existing category (e.g. Master Data / Customizations / Services).
            fallback_cats = self.client.search_read(
                "ir.module.category",
                [["name", "in", ["Customizations", "Master Data", "Administration", "Services"]]],
                fields=["id", "name"],
                limit=1,
            )
            if not fallback_cats:
                fallback_cats = self.client.search_read("ir.module.category", [], fields=["id", "name"], limit=1)
            if fallback_cats:
                cat_id = int(fallback_cats[0]["id"])
            else:
                cat_id = self.client.create(
                    "ir.module.category",
                    self._filter_writable(
                        "ir.module.category",
                        {
                            "name": cat_name,
                            "description": "إدارة صلاحيات مستخدمي ومديري محل الأجهزة الكهربائية",
                            "sequence": 20,
                        },
                    ),
                )

        group_schema = self._fields_for("res.groups")
        uses_privilege = "privilege_id" in group_schema
        privilege_id: Optional[int] = None

        if uses_privilege:
            privs = self.client.search_read(
                "res.groups.privilege",
                [["name", "=", cat_name]],
                fields=["id"],
                limit=1,
            )
            if privs:
                privilege_id = int(privs[0]["id"])
            else:
                privilege_id = self.client.create(
                    "res.groups.privilege",
                    self._filter_writable(
                        "res.groups.privilege",
                        {"name": cat_name, "category_id": cat_id, "sequence": 20},
                    ),
                )

        base_user_gid = self._resolve_xmlid("base", "group_user")

        def upsert_group(name: str, implied: List[int]) -> int:
            domain: List[Any] = [["name", "=", name]]
            if uses_privilege and privilege_id:
                domain.append(["privilege_id", "=", privilege_id])
            elif "category_id" in group_schema:
                domain.append(["category_id", "=", cat_id])
            found = self.client.search_read("res.groups", domain, fields=["id"], limit=1)
            vals: Dict[str, Any] = {"name": name}
            if uses_privilege and privilege_id:
                vals["privilege_id"] = privilege_id
            elif "category_id" in group_schema:
                vals["category_id"] = cat_id
            if implied:
                vals["implied_ids"] = [[4, gid] for gid in implied]
            vals = self._filter_writable("res.groups", vals)
            if found:
                gid = int(found[0]["id"])
                self.client.write("res.groups", [gid], vals)
                return gid
            return self.client.create("res.groups", vals)

        user_gid = upsert_group("مستخدم / كاشير", [base_user_gid] if base_user_gid else [])
        mgr_gid = upsert_group("مدير النظام", [user_gid])

        user_field = "user_ids" if "user_ids" in group_schema else "users"
        if user_field in group_schema:
            mgr_uids = set()
            if self.client.uid:
                mgr_uids.add(int(self.client.uid))
            group_system_id = self._resolve_xmlid("base", "group_system")
            if group_system_id:
                sys_rows = self.client.search_read(
                    "res.groups",
                    [["id", "=", group_system_id]],
                    fields=[user_field],
                    limit=1,
                )
                if sys_rows:
                    for uid in sys_rows[0].get(user_field) or []:
                        mgr_uids.add(int(uid))
            if mgr_uids:
                self.client.write("res.groups", [mgr_gid], {user_field: [[4, uid] for uid in sorted(mgr_uids)]})

        self.group_ids = {"user": user_gid, "manager": mgr_gid}
        # Register stable XMLIDs for groups (enables standard groups="x_electrical_shop.group_es_manager" & has_group())
        for xml_name, gid in (("group_es_user", user_gid), ("group_es_manager", mgr_gid)):
            imd = self.client.search_read(
                "ir.model.data",
                [["module", "=", MODULE_NS], ["name", "=", xml_name]],
                fields=["id", "res_id"],
                limit=1,
            )
            if imd:
                if int(imd[0]["res_id"]) != gid:
                    self.client.write("ir.model.data", [int(imd[0]["id"])], {"model": "res.groups", "res_id": gid})
            else:
                self.client.create(
                    "ir.model.data",
                    {"module": MODULE_NS, "name": xml_name, "model": "res.groups", "res_id": gid},
                )
        return self.group_ids

    def ensure_company_currency(self) -> Optional[int]:
        """Resolve active company currency, register ir.default for x_currency_id, and backfill existing records."""
        currency_id: Optional[int] = None
        try:
            companies = self.client.search_read("res.company", [], fields=["currency_id"], limit=1)
            if companies and companies[0].get("currency_id"):
                val = companies[0]["currency_id"]
                currency_id = int(val[0] if isinstance(val, (list, tuple)) else val)
        except OdooAPIError:
            currency_id = None

        if not currency_id:
            try:
                egp = self.client.search("res.currency", [["name", "=", "EGP"]], limit=1)
                if egp:
                    currency_id = int(egp[0])
            except OdooAPIError:
                currency_id = None

        if not currency_id:
            return None

        currency_models = ("x_es_partner", "x_es_product", "x_es_purchase_order", "x_es_sale_order")
        for mname in currency_models:
            self.ensure_default(mname, "x_currency_id", currency_id)
            try:
                empty_ids = self.client.search(mname, [["x_currency_id", "=", False]])
                if empty_ids:
                    self.client.write(mname, empty_ids, {"x_currency_id": currency_id})
                    self.log(f"[CURRENCY] Backfilled x_currency_id={currency_id} on {len(empty_ids)} {mname} record(s).")
            except OdooAPIError as exc:
                self.log(f"[WARN] Could not backfill x_currency_id on {mname}: {exc}")
        return currency_id

    def ensure_category_brand_migration(self) -> Dict[str, int]:
        """Migrate legacy char x_category / x_brand values on x_es_product into Many2one records."""
        migrated = {"categories": 0, "brands": 0, "products_updated": 0}
        try:
            products = self.client.search_read(
                "x_es_product",
                [],
                fields=["id", "x_category", "x_brand", "x_category_id", "x_brand_id"],
            )
        except OdooAPIError:
            return migrated

        cat_map: Dict[str, int] = {}
        brand_map: Dict[str, int] = {}
        try:
            for row in self.client.search_read("x_es_product_category", [], fields=["id", "x_name"]):
                if row.get("x_name"):
                    cat_map[row["x_name"].strip()] = int(row["id"])
            for row in self.client.search_read("x_es_product_brand", [], fields=["id", "x_name"]):
                if row.get("x_name"):
                    brand_map[row["x_name"].strip()] = int(row["id"])
        except OdooAPIError:
            return migrated

        for p in products:
            upd: Dict[str, Any] = {}
            cat_txt = (p.get("x_category") or "").strip()
            if cat_txt and not p.get("x_category_id"):
                if cat_txt not in cat_map:
                    cid = self.client.create("x_es_product_category", {"x_name": cat_txt})
                    cat_map[cat_txt] = int(cid)
                    migrated["categories"] += 1
                upd["x_category_id"] = cat_map[cat_txt]

            brand_txt = (p.get("x_brand") or "").strip()
            if brand_txt and not p.get("x_brand_id"):
                if brand_txt not in brand_map:
                    bid = self.client.create("x_es_product_brand", {"x_name": brand_txt})
                    brand_map[brand_txt] = int(bid)
                    migrated["brands"] += 1
                upd["x_brand_id"] = brand_map[brand_txt]

            if upd:
                self.client.write("x_es_product", [int(p["id"])], upd)
                migrated["products_updated"] += 1

        if migrated["products_updated"]:
            self.log(
                f"[MIGRATION] Linked {migrated['products_updated']} product(s) to "
                f"{len(cat_map)} categories and {len(brand_map)} brands."
            )
        return migrated

    def ensure_profit_and_min_qty_backfill(self) -> Dict[str, int]:
        """Backfill x_min_qty=3.0 on existing products (first rollout) and freeze x_unit_cost on completed sale lines."""
        res = {"products_min_qty": 0, "sale_lines_cost": 0}
        try:
            products = self.client.search_read(
                "x_es_product", [], fields=["id", "x_min_qty", "x_cost_price"]
            )
        except OdooAPIError:
            return res

        prod_cost_map: Dict[int, float] = {}
        all_ids: List[int] = []
        for p in products:
            pid = int(p["id"])
            all_ids.append(pid)
            prod_cost_map[pid] = float(p.get("x_cost_price") or 0.0)

        # Backfill x_min_qty=3.0 only if all products currently sit at 0/unset (prevents overwriting explicit 0s later)
        if all_ids and all(float(p.get("x_min_qty") or 0.0) == 0.0 for p in products):
            self.client.write("x_es_product", all_ids, {"x_min_qty": 3.0})
            res["products_min_qty"] = len(all_ids)

        try:
            comp_orders = self.client.search("x_es_sale_order", [["x_state", "=", "completed"]])
            if not comp_orders:
                return res
            lines = self.client.search_read(
                "x_es_sale_line",
                [["x_order_id", "in", comp_orders]],
                fields=["id", "x_product_id", "x_unit_cost"],
            )
        except OdooAPIError:
            return res

        to_update: List[Tuple[int, float]] = []
        for ln in lines:
            cur_cost = float(ln.get("x_unit_cost") or 0.0)
            if cur_cost <= 0.0:
                p_ref = ln.get("x_product_id")
                pid = int(p_ref[0]) if isinstance(p_ref, (list, tuple)) else int(p_ref or 0)
                p_cost = round(prod_cost_map.get(pid, 0.0), 2)
                if p_cost > 0.0:
                    to_update.append((int(ln["id"]), p_cost))

        if to_update:
            guard_ids = self.client.search(
                "base.automation",
                [["name", "in", ["[ES] Guard Sale Line Write When Non-Draft"]], ["active", "=", True]],
            )
            if guard_ids:
                self.client.write("base.automation", guard_ids, {"active": False})
            try:
                for lid, p_cost in to_update:
                    self.client.write("x_es_sale_line", [lid], {"x_unit_cost": p_cost})
                    res["sale_lines_cost"] += 1
            finally:
                if guard_ids:
                    self.client.write("base.automation", guard_ids, {"active": True})

        if res["products_min_qty"] or res["sale_lines_cost"]:
            self.log(
                f"[MIGRATION] Backfilled x_min_qty on {res['products_min_qty']} product(s) "
                f"and frozen x_unit_cost on {res['sale_lines_cost']} completed sale line(s)."
            )
        return res

    def restrict_non_es_root_menus(self, es_root_ids: List[int]) -> int:
        """Hide all non-Electrical-Shop root menus from regular users (restrict to base.group_system)."""
        group_system_id = self._resolve_xmlid("base", "group_system")
        if not group_system_id:
            self.log("[WARN] Could not resolve base.group_system; skipping root menu restriction.")
            return 0
        non_es_ids = self.client.search(
            "ir.ui.menu",
            [["parent_id", "=", False], ["id", "not in", es_root_ids]],
        )
        if not non_es_ids:
            return 0
        menu_schema = self._fields_for("ir.ui.menu")
        gfield = "group_ids" if "group_ids" in menu_schema else "groups_id"
        self.client.write("ir.ui.menu", non_es_ids, {gfield: [[6, 0, [group_system_id]]]})
        self.log(f"[SECURITY] Restricted {len(non_es_ids)} non-ES root menu(s) to System Administrators only.")
        return len(non_es_ids)

    def ensure_access(
        self,
        name: str,
        model_name: str,
        group_id: int,
        perms: Tuple[int, int, int, int],
    ) -> int:
        model_id = self.model_ids[model_name]
        acl_model = self._access_model()
        existing = self.client.search_read(
            acl_model,
            [["model_id", "=", model_id], ["group_id", "=", group_id]],
            fields=["id"],
            limit=1,
        )
        if acl_model == "ir.access":
            # perms tuple is (read, write, create, unlink); Odoo 20 ir.access uses 'c','r','u','d' order
            op = (
                ("c" if perms[2] else "")
                + ("r" if perms[0] else "")
                + ("u" if perms[1] else "")
                + ("d" if perms[3] else "")
            )
            vals: Dict[str, Any] = {
                "name": name,
                "model_id": model_id,
                "group_id": group_id,
                "operation": op or "r",
                "active": True,
            }
        else:
            vals = {
                "name": name,
                "model_id": model_id,
                "group_id": group_id,
                "perm_read": bool(perms[0]),
                "perm_write": bool(perms[1]),
                "perm_create": bool(perms[2]),
                "perm_unlink": bool(perms[3]),
            }
        if existing:
            rec_id = int(existing[0]["id"])
            self.client.write(acl_model, [rec_id], vals)
            return rec_id
        return self.client.create(acl_model, vals)

    def ensure_server_action(
        self,
        name: str,
        model_name: str,
        code: str,
        automation_id: Optional[int] = None,
    ) -> int:
        model_id = self.model_ids[model_name]
        domain: List[Any] = [["name", "=", name], ["model_id", "=", model_id]]
        if automation_id is not None and "base_automation_id" in self._fields_for("ir.actions.server"):
            domain = [["base_automation_id", "=", automation_id], ["name", "=", name]]
        existing = self.client.search_read("ir.actions.server", domain, fields=["id"], limit=1)
        vals: Dict[str, Any] = {
            "name": name,
            "model_id": model_id,
            "state": "code",
            "code": code,
            "usage": "base_automation" if automation_id is not None else "ir_actions_server",
        }
        if automation_id is not None:
            vals["base_automation_id"] = automation_id
        filtered = self._filter_writable("ir.actions.server", vals)
        if existing:
            rec_id = int(existing[0]["id"])
            self.client.write("ir.actions.server", [rec_id], filtered)
            return rec_id
        return self.client.create("ir.actions.server", filtered)

    def ensure_automation(self, spec: Dict[str, Any]) -> int:
        model_name = spec["model"]
        model_id = self.model_ids[model_name]
        existing = self.client.search_read(
            "base.automation",
            [["name", "=", spec["name"]], ["model_id", "=", model_id]],
            fields=["id"],
            limit=1,
        )
        vals: Dict[str, Any] = {
            "name": spec["name"],
            "model_id": model_id,
            "trigger": spec["trigger"],
            "active": True,
        }
        if spec.get("trigger_field_names"):
            fids = [self.field_ids[(model_name, fn)] for fn in spec["trigger_field_names"]]
            vals["trigger_field_ids"] = [[6, 0, fids]]
        if spec.get("filter_domain"):
            vals["filter_domain"] = spec["filter_domain"]
        filtered = self._filter_writable("base.automation", vals)

        if existing:
            auto_id = int(existing[0]["id"])
            self.client.write("base.automation", [auto_id], filtered)
        else:
            auto_id = self.client.create("base.automation", filtered)

        self.ensure_server_action(
            name=spec["name"],
            model_name=model_name,
            code=spec["code"],
            automation_id=auto_id,
        )
        return auto_id

    def ensure_paperformat(self, spec: Dict[str, Any]) -> int:
        existing = self.client.search_read(
            "report.paperformat", [["name", "=", spec["name"]]], fields=["id"], limit=1
        )
        vals = self._filter_writable("report.paperformat", spec)
        if existing:
            pid = int(existing[0]["id"])
            self.client.write("report.paperformat", [pid], vals)
            return pid
        return self.client.create("report.paperformat", vals)

    def ensure_qweb_view(self, key: str, name: str, arch: str) -> int:
        existing = self.client.search_read(
            "ir.ui.view", [["key", "=", key], ["type", "=", "qweb"]], fields=["id"], limit=1
        )
        vals = self._filter_writable(
            "ir.ui.view",
            {"name": name, "type": "qweb", "key": key, "arch": arch, "active": True},
        )
        if existing:
            vid = int(existing[0]["id"])
            self.client.write("ir.ui.view", [vid], vals)
        else:
            vid = self.client.create("ir.ui.view", vals)

        mod, xml_name = key.split(".", 1)
        imd = self.client.search_read(
            "ir.model.data",
            [["module", "=", mod], ["name", "=", xml_name]],
            fields=["id", "res_id"],
            limit=1,
        )
        if imd:
            if int(imd[0]["res_id"]) != vid:
                self.client.write("ir.model.data", [int(imd[0]["id"])], {"model": "ir.ui.view", "res_id": vid})
        else:
            self.client.create(
                "ir.model.data",
                {"module": mod, "name": xml_name, "model": "ir.ui.view", "res_id": vid},
            )
        return vid

    def ensure_clean_ui_views(self) -> int:
        """Create/update QWeb extension views hiding AI chat, chatter/messaging, and Odoo links for regular users."""
        count = 0
        for spec in get_clean_ui_extension_views():
            parent_ids = self.client.search(
                "ir.ui.view",
                [["key", "=", spec["inherit_key"]], ["type", "=", "qweb"]],
                limit=1,
            )
            if not parent_ids:
                self.log(f"[WARN] Parent QWeb view {spec['inherit_key']!r} not found; skipping {spec['key']}.")
                continue
            parent_id = int(parent_ids[0])
            existing = self.client.search_read(
                "ir.ui.view", [["key", "=", spec["key"]], ["type", "=", "qweb"]], fields=["id"], limit=1
            )
            vals = self._filter_writable(
                "ir.ui.view",
                {
                    "name": spec["name"],
                    "type": "qweb",
                    "key": spec["key"],
                    "inherit_id": parent_id,
                    "mode": "extension",
                    "priority": 99,
                    "arch": spec["arch"],
                    "active": True,
                },
            )
            if existing:
                vid = int(existing[0]["id"])
                self.client.write("ir.ui.view", [vid], vals)
            else:
                vid = self.client.create("ir.ui.view", vals)

            mod, xml_name = spec["key"].split(".", 1)
            imd = self.client.search_read(
                "ir.model.data",
                [["module", "=", mod], ["name", "=", xml_name]],
                fields=["id", "res_id"],
                limit=1,
            )
            if imd:
                if int(imd[0]["res_id"]) != vid:
                    self.client.write("ir.model.data", [int(imd[0]["id"])], {"model": "ir.ui.view", "res_id": vid})
            else:
                self.client.create(
                    "ir.model.data",
                    {"module": mod, "name": xml_name, "model": "ir.ui.view", "res_id": vid},
                )
            count += 1
        self.log(f"[UI] Ensured {count} clean-UI extension QWeb view(s) for regular users.")
        return count

    def ensure_attachment_asset(self, name: str, content: bytes, mimetype: str) -> int:
        """Create or update a public ir.attachment asset served via `/web/content/<id>/<name>`."""
        existing = self.client.search_read(
            "ir.attachment",
            [["name", "=", name], ["res_model", "=", False]],
            fields=["id"],
            limit=1,
        )
        if not existing:
            existing = self.client.search_read(
                "ir.attachment", [["name", "=", name]], fields=["id"], limit=1
            )
        att_schema = self._fields_for("ir.attachment")
        bin_field = "raw" if "raw" in att_schema and "datas" not in att_schema else "datas"
        b64_payload = base64.b64encode(content).decode("ascii")
        vals = self._filter_writable(
            "ir.attachment",
            {
                "name": name,
                "type": "binary",
                bin_field: b64_payload,
                "mimetype": mimetype,
                "public": True,
                "res_model": False,
                "res_id": 0,
            },
        )
        if existing:
            aid = int(existing[0]["id"])
            self.client.write("ir.attachment", [aid], vals)
            return aid
        return self.client.create("ir.attachment", vals)

    def ensure_client_action(self, name: str, tag: str) -> int:
        """Create or update an ir.actions.client record by tag."""
        existing = self.client.search_read(
            "ir.actions.client", [["tag", "=", tag]], fields=["id"], limit=1
        )
        vals = self._filter_writable(
            "ir.actions.client",
            {"name": name, "tag": tag, "target": "current"},
        )
        if existing:
            cid = int(existing[0]["id"])
            self.client.write("ir.actions.client", [cid], vals)
            return cid
        return self.client.create("ir.actions.client", vals)

    def ensure_executive_dashboard(self) -> Dict[str, int]:
        """Deploy/update Executive Control Hub CSS/JS attachments, QWeb bootstrap view, and client action."""
        css_bytes = get_executive_dashboard_css().encode("utf-8")
        js_bytes = get_executive_dashboard_js().encode("utf-8")
        css_id = self.ensure_attachment_asset(DASHBOARD_ASSET_NAMES[0], css_bytes, "text/css")
        js_id = self.ensure_attachment_asset(DASHBOARD_ASSET_NAMES[1], js_bytes, "application/javascript")
        css_hash = hashlib.sha256(css_bytes).hexdigest()[:8]
        js_hash = hashlib.sha256(js_bytes).hexdigest()[:8]

        arch = (
            '<?xml version="1.0"?>\n'
            '<data>\n'
            '    <xpath expr="//t[@t-call=\'web.conditional_assets_tests\']" position="after">\n'
            f'        <link rel="stylesheet" type="text/css" href="/web/content/{css_id}/{DASHBOARD_ASSET_NAMES[0]}?v={css_hash}"/>\n'
            f'        <script type="text/javascript" src="/web/content/{js_id}/{DASHBOARD_ASSET_NAMES[1]}?v={js_hash}"/>\n'
            '    </xpath>\n'
            '</data>'
        )

        parent_ids = self.client.search(
            "ir.ui.view",
            [["key", "=", "web.webclient_bootstrap"], ["type", "=", "qweb"]],
            limit=1,
        )
        view_id = 0
        if parent_ids:
            parent_id = int(parent_ids[0])
            existing_view = self.client.search_read(
                "ir.ui.view",
                [["key", "=", DASHBOARD_VIEW_KEY], ["type", "=", "qweb"]],
                fields=["id"],
                limit=1,
            )
            vals = self._filter_writable(
                "ir.ui.view",
                {
                    "name": "Electrical Shop: Executive Control Hub Assets",
                    "type": "qweb",
                    "key": DASHBOARD_VIEW_KEY,
                    "inherit_id": parent_id,
                    "mode": "extension",
                    "priority": 98,
                    "arch": arch,
                    "active": True,
                },
            )
            if existing_view:
                view_id = int(existing_view[0]["id"])
                self.client.write("ir.ui.view", [view_id], vals)
            else:
                view_id = self.client.create("ir.ui.view", vals)

            mod, xml_name = DASHBOARD_VIEW_KEY.split(".", 1)
            imd = self.client.search_read(
                "ir.model.data",
                [["module", "=", mod], ["name", "=", xml_name]],
                fields=["id", "res_id"],
                limit=1,
            )
            if imd:
                if int(imd[0]["res_id"]) != view_id:
                    self.client.write("ir.model.data", [int(imd[0]["id"])], {"model": "ir.ui.view", "res_id": view_id})
            else:
                self.client.create(
                    "ir.model.data",
                    {"module": mod, "name": xml_name, "model": "ir.ui.view", "res_id": view_id},
                )
        else:
            self.log("[WARN] Parent view 'web.webclient_bootstrap' not found; skipping dashboard bootstrap QWeb view.")

        action_id = self.ensure_client_action("لوحة التحكم التنفيذية", DASHBOARD_CLIENT_TAG)
        self.dashboard_action_id = action_id
        self.log(f"[DASHBOARD] Ensured client action id={action_id}, css={css_id}, js={js_id}, view={view_id}.")
        return {"action_id": action_id, "css_id": css_id, "js_id": js_id, "view_id": view_id}

    def deploy_dashboard_only(self) -> Dict[str, Any]:
        """Update Executive Control Hub dashboard assets, client action, and manager-only menu."""
        self.check_connection()
        self.ensure_security_groups()
        info = self.ensure_executive_dashboard()
        if not self.single_root:
            menu_id = self.ensure_menu(
                "لوحة التحكم",
                parent_id=None,
                action_ref=f"ir.actions.client,{self.dashboard_action_id}",
                sequence=5,
                group_ids=[self.group_ids["manager"]],
                web_icon_data=get_executive_dashboard_icon_b64(),
            )
            self.menu_ids["root_dashboard"] = menu_id
            info["menu_id"] = menu_id
        return info

    def ensure_report(self, spec: Dict[str, Any]) -> int:
        existing = self.client.search_read(
            "ir.actions.report",
            [["report_name", "=", spec["report_name"]]],
            fields=["id"],
            limit=1,
        )
        vals: Dict[str, Any] = {
            "name": spec["name"],
            "model": spec["model"],
            "report_type": "qweb-pdf",
            "report_name": spec["report_name"],
            "report_file": spec["report_name"],
            "print_report_name": spec.get("print_report_name"),
            "paperformat_id": self.paperformat_ids[spec["paperformat"]],
        }
        if spec.get("bind"):
            vals["binding_model_id"] = self.model_ids[spec["model"]]
            vals["binding_type"] = "report"
        else:
            vals["binding_model_id"] = False
        vals = {k: v for k, v in vals.items() if v is not None}
        filtered = self._filter_writable("ir.actions.report", vals)
        if existing:
            rid = int(existing[0]["id"])
            self.client.write("ir.actions.report", [rid], filtered)
            return rid
        return self.client.create("ir.actions.report", filtered)

    def ensure_company_report_layout(self) -> int:
        """Ensure res.company has an external_report_layout_id so PDF Print doesn't pop up the layout configurator."""
        comp_fields = self._fields_for("res.company")
        if "external_report_layout_id" not in comp_fields:
            return 0
        unset = self.client.search("res.company", [["external_report_layout_id", "=", False]])
        if not unset:
            return 0
        layout = self.client.search(
            "ir.ui.view",
            [["key", "=", "web.external_layout_standard"]],
            limit=1,
        )
        if not layout:
            layout = self.client.search(
                "ir.ui.view",
                [["key", "like", "web.external_layout_"]],
                limit=1,
            )
        if not layout:
            self.log("[WARN] No web.external_layout_* view found; skipping company report layout assignment.")
            return 0
        self.client.write("res.company", unset, {"external_report_layout_id": int(layout[0])})
        self.log(f"[REPORT] Set default document layout (view id={layout[0]}) on {len(unset)} company/companies.")
        return len(unset)

    def deploy_reports_only(self) -> Dict[str, Any]:
        """Update paperformats, QWeb templates, report actions, and company document layout."""
        self.check_connection()
        models = self.client.search_read("ir.model", [["model", "in", MODEL_NAMES]], fields=["id", "model"])
        for m in models:
            self.model_ids[m["model"]] = int(m["id"])

        rep_defs = get_qweb_report_definitions()
        for pf in rep_defs["paperformats"]:
            self.paperformat_ids[pf["name"]] = self.ensure_paperformat(pf)
        for tpl in rep_defs["templates"]:
            self.ensure_qweb_view(tpl["key"], tpl["name"], tpl["arch"])
        for rep in rep_defs["reports"]:
            self.report_ids[rep["report_name"]] = self.ensure_report(rep)
        updated_companies = self.ensure_company_report_layout()
        return {"reports": len(self.report_ids), "updated_companies": updated_companies}

    def ensure_view(self, spec: Dict[str, Any]) -> int:
        existing = self.client.search_read(
            "ir.ui.view",
            [["name", "=", spec["name"]], ["model", "=", spec["model"]], ["type", "=", spec["type"]]],
            fields=["id"],
            limit=1,
        )
        vals = self._filter_writable(
            "ir.ui.view",
            {
                "name": spec["name"],
                "model": spec["model"],
                "type": spec["type"],
                "arch": spec["arch"],
                "priority": spec.get("priority", 16),
                "active": True,
            },
        )
        if existing:
            vid = int(existing[0]["id"])
            self.client.write("ir.ui.view", [vid], vals)
            return vid
        return self.client.create("ir.ui.view", vals)

    def ensure_window_action(self, spec: Dict[str, Any]) -> int:
        domain: List[Any] = [["name", "=", spec["name"]], ["res_model", "=", spec["res_model"]]]
        existing = self.client.search_read("ir.actions.act_window", domain, fields=["id"], limit=1)
        vals: Dict[str, Any] = {
            "name": spec["name"],
            "res_model": spec["res_model"],
            "view_mode": spec["view_mode"],
            "target": spec.get("target", "current"),
            "domain": spec.get("domain") or "[]",
            "context": spec.get("context") or "{}",
        }
        if spec.get("search_view_id"):
            vals["search_view_id"] = spec["search_view_id"]
        if spec.get("help"):
            vals["help"] = spec["help"]
        filtered = self._filter_writable("ir.actions.act_window", vals)
        if existing:
            aid = int(existing[0]["id"])
            self.client.write("ir.actions.act_window", [aid], filtered)
            return aid
        return self.client.create("ir.actions.act_window", filtered)

    def ensure_menu(
        self,
        name: str,
        parent_id: Optional[int] = None,
        action_id: Optional[int] = None,
        sequence: int = 10,
        group_ids: Optional[List[int]] = None,
        web_icon_data: Optional[str] = None,
        action_ref: Optional[str] = None,
    ) -> int:
        domain: List[Any] = [["name", "=", name], ["parent_id", "=", parent_id if parent_id else False]]
        existing = self.client.search_read("ir.ui.menu", domain, fields=["id"], limit=1)
        vals: Dict[str, Any] = {
            "name": name,
            "parent_id": parent_id if parent_id else False,
            "sequence": sequence,
        }
        if action_ref:
            vals["action"] = action_ref
        elif action_id:
            vals["action"] = f"ir.actions.act_window,{action_id}"
        if group_ids:
            menu_schema = self._fields_for("ir.ui.menu")
            gfield = "group_ids" if "group_ids" in menu_schema else "groups_id"
            vals[gfield] = [[6, 0, group_ids]]
        if web_icon_data and not parent_id:
            vals["web_icon_data"] = web_icon_data
        filtered = self._filter_writable("ir.ui.menu", vals)
        if existing:
            mid = int(existing[0]["id"])
            self.client.write("ir.ui.menu", [mid], filtered)
            return mid
        return self.client.create("ir.ui.menu", filtered)

    # ---- Orchestration ----

    def deploy(self) -> Dict[str, Any]:
        self.check_connection()

        # 1. Models (Pass 1)
        self.log("[1/8] Creating/updating 14 custom models...")
        for m in get_model_definitions():
            self.ensure_model(m)

        # 2. Fields (Passes 2, 3, 4) & Model Order
        # Pause on_write guard automations during schema/stored-compute updates so Odoo can recompute existing rows
        self.log("[2/8] Creating/updating fields, relations, and computes...")
        guard_names = [
            a["name"]
            for a in get_automation_definitions()
            if a["name"].startswith("[ES] Guard ") and a.get("trigger") == "on_write"
        ]
        write_guard_ids = self.client.search(
            "base.automation",
            [["name", "in", guard_names], ["active", "=", True]],
        )
        if write_guard_ids:
            self.client.write("base.automation", write_guard_ids, {"active": False})
        try:
            all_fields = get_field_definitions()
            for p in (2, 3, 4):
                for f in all_fields:
                    if f["_pass"] == p:
                        self.ensure_field(f)
            self.apply_model_orders()
        finally:
            if write_guard_ids:
                self.client.write("base.automation", write_guard_ids, {"active": True})

        # 3. Sequences
        self.log("[3/8] Creating/updating 5 sequences...")
        seq_count = 0
        for s in get_sequence_definitions():
            self.ensure_sequence(s)
            seq_count += 1

        # 4. Security Groups, ACLs & Field Defaults
        self.log("[4/8] Creating/updating security groups, 28 ACL rules, and field defaults...")
        self.ensure_security_groups()
        acl_count = 0
        for model_name, user_perms, mgr_perms in get_acl_matrix():
            self.ensure_access(f"{model_name} user", model_name, self.group_ids["user"], user_perms)
            self.ensure_access(f"{model_name} manager", model_name, self.group_ids["manager"], mgr_perms)
            acl_count += 2

        for model_name, field_name, val in [
            ("x_es_partner", "x_partner_type", "customer"),
            ("x_es_partner", "x_priority", "0"),
            ("x_es_partner", "x_active", True),
            ("x_es_location", "x_location_type", "branch"),
            ("x_es_location", "x_active", True),
            ("x_es_product_category", "x_active", True),
            ("x_es_product_brand", "x_active", True),
            ("x_es_product", "x_code", "New"),
            ("x_es_product", "x_priority", "0"),
            ("x_es_product", "x_active", True),
            ("x_es_product", "x_min_qty", 3.0),
            ("x_es_stock_line", "x_qty", 0.0),
            ("x_es_stock_transfer", "x_name", "New"),
            ("x_es_stock_transfer", "x_state", "draft"),
            ("x_es_stock_transfer_line", "x_qty", 1.0),
            ("x_es_damaged_item", "x_name", "New"),
            ("x_es_damaged_item", "x_qty_damaged", 1.0),
            ("x_es_damaged_item", "x_state", "draft"),
            ("x_es_purchase_order", "x_name", "New"),
            ("x_es_purchase_order", "x_state", "draft"),
            ("x_es_purchase_order", "x_amount_paid", 0.0),
            ("x_es_purchase_line", "x_qty", 1.0),
            ("x_es_sale_order", "x_name", "New"),
            ("x_es_sale_order", "x_state", "draft"),
            ("x_es_sale_order", "x_amount_paid", 0.0),
            ("x_es_sale_line", "x_qty", 1.0),
            ("x_es_sale_line", "x_unit_cost", 0.0),
            ("x_es_payment_wizard", "x_payment_type", "sale"),
            ("x_es_payment_wizard", "x_payment_method", "cash"),
            ("x_es_barcode_label_wizard", "x_qty_to_print", 1),
            ("x_es_barcode_label_line", "x_qty", 1),
        ]:
            self.ensure_default(model_name, field_name, val)
        self.ensure_company_currency()
        self.ensure_category_brand_migration()
        self.ensure_profit_and_min_qty_backfill()

        # 5. Paper Formats, QWeb Templates & Reports
        self.log("[5/8] Creating/updating paper formats, QWeb templates, and reports...")
        rep_defs = get_qweb_report_definitions()
        for pf in rep_defs["paperformats"]:
            self.paperformat_ids[pf["name"]] = self.ensure_paperformat(pf)
        for tpl in rep_defs["templates"]:
            self.ensure_qweb_view(tpl["key"], tpl["name"], tpl["arch"])
        for rep in rep_defs["reports"]:
            self.report_ids[rep["report_name"]] = self.ensure_report(rep)
        self.ensure_company_report_layout()

        # 6. Button Server Actions & Automations
        self.log("[6/8] Creating/updating 16 button server actions and automation rules...")
        for act in get_button_server_actions():
            self.button_action_ids[act["key"]] = self.ensure_server_action(
                act["name"], act["model"], act["code"]
            )
        auto_defs = get_automation_definitions()
        for auto in auto_defs:
            self.ensure_automation(auto)

        # 7. Views & Window Actions
        self.log("[7/8] Creating/updating Odoo 20 XML views and window actions...")
        for v in get_view_definitions(self.button_action_ids):
            vid = self.ensure_view(v)
            self.view_ids[v["name"]] = vid
            if v["type"] == "search":
                self.search_view_ids[v["model"]] = vid

        for wa in get_window_action_definitions(self.search_view_ids):
            self.window_action_ids[wa["key"]] = self.ensure_window_action(wa)

        # 8. Executive Dashboard, App Menus, Menu Isolation & Regular-User Clean UI
        self.log("[8/8] Creating/updating dashboard, app menus, menu visibility, and clean UI extensions...")
        self.ensure_executive_dashboard()
        self._deploy_menus()
        if self.hide_other_menus:
            self.ensure_clean_ui_views()

        ver = self.verify()
        return {
            "models": len(self.model_ids),
            "sequences": seq_count,
            "acls": acl_count,
            "reports": len(self.report_ids),
            "button_actions": len(self.button_action_ids),
            "automations": len(auto_defs),
            "views": len(self.view_ids),
            "window_actions": len(self.window_action_ids),
            "menus": len(self.menu_ids),
            "verify": ver,
        }

    def _deploy_menus(self) -> List[int]:
        """Create the 4 operational apps + manager-only Executive Control Hub (default), or a single wrapper app."""
        allowed_groups = [self.group_ids["user"]]
        manager_groups = [self.group_ids["manager"]]

        if not self.dashboard_action_id:
            found_ca = self.client.search("ir.actions.client", [["tag", "=", DASHBOARD_CLIENT_TAG]], limit=1)
            if found_ca:
                self.dashboard_action_id = int(found_ca[0])
            else:
                self.dashboard_action_id = self.ensure_client_action("لوحة التحكم التنفيذية", DASHBOARD_CLIENT_TAG)

        if not self.single_root:
            # Remove legacy single wrapper root menu ('Electrical Shop') if present
            old_wrappers = self.client.search(
                "ir.ui.menu",
                [["name", "=", APP_NAME], ["parent_id", "=", False]],
            )
            if old_wrappers:
                old_children = self.client.search("ir.ui.menu", [["parent_id", "in", old_wrappers]])
                if old_children:
                    old_grandchildren = self.client.search("ir.ui.menu", [["parent_id", "in", old_children]])
                    if old_grandchildren:
                        self.client.unlink("ir.ui.menu", old_grandchildren)
                    self.client.unlink("ir.ui.menu", old_children)
                self.client.unlink("ir.ui.menu", old_wrappers)

            m_pos = self.ensure_menu(
                "نقطة البيع",
                parent_id=None,
                sequence=1,
                group_ids=allowed_groups,
                web_icon_data=_load_icon_b64("point_of_sale.png"),
            )
            m_stock = self.ensure_menu(
                "المخزون",
                parent_id=None,
                sequence=2,
                group_ids=allowed_groups,
                web_icon_data=_load_icon_b64("stock.png"),
            )
            m_pur = self.ensure_menu(
                "المشتريات",
                parent_id=None,
                sequence=3,
                group_ids=allowed_groups,
                web_icon_data=_load_icon_b64("purchase.png"),
            )
            m_con = self.ensure_menu(
                "جهات الاتصال",
                parent_id=None,
                sequence=4,
                group_ids=allowed_groups,
                web_icon_data=_load_icon_b64("contacts.png"),
            )
            m_dash = self.ensure_menu(
                "لوحة التحكم",
                parent_id=None,
                action_ref=f"ir.actions.client,{self.dashboard_action_id}",
                sequence=5,
                group_ids=manager_groups,
                web_icon_data=get_executive_dashboard_icon_b64(),
            )
            es_root_ids = [m_dash, m_pos, m_stock, m_pur, m_con]
            self.menu_ids["root_dashboard"] = m_dash
            self.menu_ids["root_pos"] = m_pos
            self.menu_ids["root_stock"] = m_stock
            self.menu_ids["root_purchase"] = m_pur
            self.menu_ids["root_contacts"] = m_con
        else:
            root_id = self.ensure_menu(
                APP_NAME,
                parent_id=None,
                sequence=10,
                group_ids=allowed_groups,
                web_icon_data=_load_icon_b64("icon.png"),
            )
            self.menu_ids["root"] = root_id
            m_pos = self.ensure_menu("نقطة البيع", parent_id=root_id, sequence=1, group_ids=allowed_groups)
            m_stock = self.ensure_menu("المخزون", parent_id=root_id, sequence=2, group_ids=allowed_groups)
            m_pur = self.ensure_menu("المشتريات", parent_id=root_id, sequence=3, group_ids=allowed_groups)
            m_con = self.ensure_menu("جهات الاتصال", parent_id=root_id, sequence=4, group_ids=allowed_groups)
            m_dash = self.ensure_menu(
                "لوحة التحكم",
                parent_id=root_id,
                action_ref=f"ir.actions.client,{self.dashboard_action_id}",
                sequence=5,
                group_ids=manager_groups,
            )
            self.menu_ids["root_dashboard"] = m_dash
            es_root_ids = [root_id]

        # Remove any legacy flat submenus directly under m_stock before placing them in 'الإعدادات'
        legacy_stock_flat = self.client.search(
            "ir.ui.menu",
            [
                ["parent_id", "=", m_stock],
                ["name", "in", ["أرصدة المخزون", "التحويلات المخزنية", "التوالف والعيوب", "طباعة ملصقات الباركود"]],
            ],
        )
        if legacy_stock_flat:
            self.client.unlink("ir.ui.menu", legacy_stock_flat)

        m_stock_settings = self.ensure_menu(
            "الإعدادات",
            parent_id=m_stock,
            sequence=10,
            group_ids=allowed_groups,
        )
        self.menu_ids[f"{m_stock}:الإعدادات"] = m_stock_settings

        child_menus = [
            ("فواتير البيع", m_pos, "sale_order", 1),
            ("العملاء", m_pos, "partner_customer", 2),
            ("تسجيل دفعة عميل", m_pos, "payment_wizard_sale", 3),
            ("المنتجات والأجهزة", m_stock, "product", 1),
            ("الفروع والمخازن", m_stock, "location", 2),
            ("أرصدة المخزون", m_stock_settings, "stock_line", 1),
            ("التحويلات المخزنية", m_stock_settings, "stock_transfer", 2),
            ("التوالف والعيوب", m_stock_settings, "damaged_item", 3),
            ("طباعة ملصقات الباركود", m_stock_settings, "barcode_wizard", 4),
            ("فئات المنتجات", m_stock_settings, "product_category", 5),
            ("الماركات والبراندات", m_stock_settings, "product_brand", 6),
            ("فواتير الشراء", m_pur, "purchase_order", 1),
            ("الموردون", m_pur, "partner_vendor", 2),
            ("سداد دفعة لمورد", m_pur, "payment_wizard_purchase", 3),
            ("جميع جهات الاتصال", m_con, "partner_all", 1),
            ("العملاء ", m_con, "partner_customer", 2),
            ("الموردون ", m_con, "partner_vendor", 3),
        ]
        for label, parent_id, act_key, seq in child_menus:
            self.menu_ids[f"{parent_id}:{label.strip()}"] = self.ensure_menu(
                label.strip(),
                parent_id=parent_id,
                action_id=self.window_action_ids[act_key],
                sequence=seq,
                group_ids=allowed_groups,
            )

        if self.hide_other_menus:
            self.restrict_non_es_root_menus(es_root_ids)

        return es_root_ids

    def deploy_menus_and_security(self) -> Dict[str, Any]:
        """Update security groups, ACLs, 4-app root menus, and non-ES menu hiding on an existing install."""
        self.check_connection()

        # Load existing model_ids
        models = self.client.search_read("ir.model", [["model", "in", MODEL_NAMES]], fields=["id", "model"])
        for m in models:
            self.model_ids[m["model"]] = int(m["id"])

        missing_models = [m for m in MODEL_NAMES if m not in self.model_ids]
        if missing_models:
            raise OdooAPIError(f"Cannot run --menus-and-security-only; missing models: {missing_models}")

        # Update security groups & 28 ACLs
        self.log("[1/3] Updating security groups and 28 ACL rules...")
        self.ensure_security_groups()
        acl_count = 0
        for model_name, user_perms, mgr_perms in get_acl_matrix():
            self.ensure_access(f"{model_name} user", model_name, self.group_ids["user"], user_perms)
            self.ensure_access(f"{model_name} manager", model_name, self.group_ids["manager"], mgr_perms)
            acl_count += 2

        # Load existing window_action_ids
        self.log("[2/3] Loading existing window actions and rebuilding 4-app menus...")
        existing_wa = self.client.search_read(
            "ir.actions.act_window",
            [["res_model", "in", MODEL_NAMES]],
            fields=["id", "name", "res_model"],
        )
        by_name_model = {(w["name"], w["res_model"]): int(w["id"]) for w in existing_wa}
        for wa in get_window_action_definitions({}):
            aid = by_name_model.get((wa["name"], wa["res_model"]))
            if not aid:
                raise OdooAPIError(f"Missing window action {wa['name']!r} ({wa['res_model']}); run full deploy.")
            self.window_action_ids[wa["key"]] = aid

        # Update Executive Dashboard, menus & search views
        dash_info = self.ensure_executive_dashboard()
        es_root_ids = self._deploy_menus()
        clean_ui_count = self.ensure_clean_ui_views() if self.hide_other_menus else 0
        # Update search views so Cashier/Responsible group-by filters are present
        dummy_btn = {a["key"]: 1 for a in get_button_server_actions()}
        for v in get_view_definitions(dummy_btn):
            if v["type"] == "search":
                self.ensure_view(v)
        self.log("[3/3] Verifying deployed components...")
        ver = self.verify()
        return {
            "acls": acl_count,
            "es_root_menus": len(es_root_ids),
            "menus": len(self.menu_ids),
            "clean_ui_views": clean_ui_count,
            "dashboard_action": dash_info["action_id"],
            "verify": ver,
        }

    def verify(self) -> Dict[str, Any]:
        """Verify all deployed models, fields, views, actions, sequences, reports, automations, and menus exist."""
        if not self.client.uid:
            self.client.connect()

        missing: List[str] = []

        # Models
        models = self.client.search_read("ir.model", [["model", "in", MODEL_NAMES]], fields=["id", "model"])
        found_models = {m["model"]: int(m["id"]) for m in models}
        for m in MODEL_NAMES:
            if m not in found_models:
                missing.append(f"model:{m}")

        # Fields
        for f in get_field_definitions():
            if f["_pass"] in (2, 3):
                mid = found_models.get(f["model"])
                if not mid:
                    continue
                found = self.client.search("ir.model.fields", [["model_id", "=", mid], ["name", "=", f["name"]]], limit=1)
                if not found:
                    missing.append(f"field:{f['model']}.{f['name']}")

        # Sequences
        for s in get_sequence_definitions():
            if not self.client.search("ir.sequence", [["code", "=", s["code"]]], limit=1):
                missing.append(f"sequence:{s['code']}")

        # Automations
        for a in get_automation_definitions():
            if not self.client.search("base.automation", [["name", "=", a["name"]]], limit=1):
                missing.append(f"automation:{a['name']}")

        # Button server actions
        for sa in get_button_server_actions():
            if not self.client.search("ir.actions.server", [["name", "=", sa["name"]]], limit=1):
                missing.append(f"server_action:{sa['name']}")

        # Reports & QWeb templates
        rep_defs = get_qweb_report_definitions()
        for tpl in rep_defs["templates"]:
            if not self.client.search("ir.ui.view", [["key", "=", tpl["key"]], ["type", "=", "qweb"]], limit=1):
                missing.append(f"qweb:{tpl['key']}")
        for rep in rep_defs["reports"]:
            if not self.client.search("ir.actions.report", [["report_name", "=", rep["report_name"]]], limit=1):
                missing.append(f"report:{rep['report_name']}")
        if self.hide_other_menus:
            for ui_spec in get_clean_ui_extension_views():
                has_parent = self.client.search("ir.ui.view", [["key", "=", ui_spec["inherit_key"]], ["type", "=", "qweb"]], limit=1)
                if has_parent and not self.client.search("ir.ui.view", [["key", "=", ui_spec["key"]], ["type", "=", "qweb"]], limit=1):
                    missing.append(f"qweb:{ui_spec['key']}")

        # Executive Control Hub Dashboard (client action, attachments, bootstrap view)
        if not self.client.search("ir.actions.client", [["tag", "=", DASHBOARD_CLIENT_TAG]], limit=1):
            missing.append(f"client_action:{DASHBOARD_CLIENT_TAG}")
        for asset_name in DASHBOARD_ASSET_NAMES:
            if not self.client.search("ir.attachment", [["name", "=", asset_name]], limit=1):
                missing.append(f"attachment:{asset_name}")
        has_boot = self.client.search("ir.ui.view", [["key", "=", "web.webclient_bootstrap"], ["type", "=", "qweb"]], limit=1)
        if has_boot and not self.client.search("ir.ui.view", [["key", "=", DASHBOARD_VIEW_KEY], ["type", "=", "qweb"]], limit=1):
            missing.append(f"qweb:{DASHBOARD_VIEW_KEY}")

        # Views
        dummy_btn = {a["key"]: 1 for a in get_button_server_actions()}
        for v in get_view_definitions(dummy_btn):
            if not self.client.search("ir.ui.view", [["name", "=", v["name"]], ["model", "=", v["model"]]], limit=1):
                missing.append(f"view:{v['name']}")

        # Menus
        if self.single_root:
            if not self.client.search("ir.ui.menu", [["name", "=", APP_NAME], ["parent_id", "=", False]], limit=1):
                missing.append(f"menu:{APP_NAME}")
        else:
            for rname in ES_ROOT_APP_NAMES:
                if not self.client.search("ir.ui.menu", [["name", "=", rname], ["parent_id", "=", False]], limit=1):
                    missing.append(f"menu:{rname}")

        # ACLs
        acl_model = self._access_model()
        for m, _, _ in get_acl_matrix():
            mid = found_models.get(m)
            if mid:
                acls = self.client.search(acl_model, [["model_id", "=", mid]])
                if len(acls) < 2:
                    missing.append(f"acl:{m}")

        ok = len(missing) == 0
        self.log(f"[VERIFY] {'PASSED' if ok else 'FAILED'} — missing items: {len(missing)}")
        if missing:
            for item in missing:
                self.log(f"  - MISSING: {item}")
        return {"ok": ok, "missing": missing, "found_models": len(found_models)}

    def cleanup(self) -> Dict[str, int]:
        """Remove all Electrical Shop x_es_* artifacts in reverse dependency order."""
        if not self.client.uid:
            self.client.connect()

        counts: Dict[str, int] = {}

        # 1. Menus
        root_menus = self.client.search(
            "ir.ui.menu",
            [["name", "in", [APP_NAME, "لوحة التحكم", "نقطة البيع", "المخزون", "المشتريات", "جهات الاتصال"]], ["parent_id", "=", False]],
        )
        if root_menus:
            children = self.client.search("ir.ui.menu", [["parent_id", "in", root_menus]])
            if children:
                grandchildren = self.client.search("ir.ui.menu", [["parent_id", "in", children]])
                if grandchildren:
                    self.client.unlink("ir.ui.menu", grandchildren)
                self.client.unlink("ir.ui.menu", children)
            self.client.unlink("ir.ui.menu", root_menus)
            counts["menus"] = len(root_menus) + len(children)

        # 2. Window & Client Actions
        wa_ids = self.client.search("ir.actions.act_window", [["res_model", "in", MODEL_NAMES]])
        if wa_ids:
            self.client.unlink("ir.actions.act_window", wa_ids)
        counts["window_actions"] = len(wa_ids)

        ca_ids = self.client.search("ir.actions.client", [["tag", "=", DASHBOARD_CLIENT_TAG]])
        if ca_ids:
            self.client.unlink("ir.actions.client", ca_ids)
        counts["client_actions"] = len(ca_ids)

        att_ids = self.client.search("ir.attachment", [["name", "in", list(DASHBOARD_ASSET_NAMES)]])
        if att_ids:
            self.client.unlink("ir.attachment", att_ids)
        counts["attachments"] = len(att_ids)

        # 3. Reports & Paperformats
        rep_ids = self.client.search("ir.actions.report", [["model", "in", MODEL_NAMES]])
        if rep_ids:
            self.client.unlink("ir.actions.report", rep_ids)
        counts["reports"] = len(rep_ids)

        qweb_keys = [t["key"] for t in get_qweb_report_definitions()["templates"]] + [
            v["key"] for v in get_clean_ui_extension_views()
        ] + [DASHBOARD_VIEW_KEY]
        qweb_ids = self.client.search("ir.ui.view", [["key", "in", qweb_keys]])
        if qweb_ids:
            self.client.unlink("ir.ui.view", qweb_ids)

        pf_names = [p["name"] for p in get_qweb_report_definitions()["paperformats"]]
        pf_ids = self.client.search("report.paperformat", [["name", "in", pf_names]])
        if pf_ids:
            self.client.unlink("report.paperformat", pf_ids)

        # 4. Views
        view_ids = self.client.search("ir.ui.view", [["model", "in", MODEL_NAMES]])
        if view_ids:
            self.client.unlink("ir.ui.view", view_ids)
        counts["views"] = len(view_ids) + len(qweb_ids)

        # 5. Automations & Server Actions
        auto_names = [a["name"] for a in get_automation_definitions()]
        auto_ids = self.client.search("base.automation", [["name", "in", auto_names]])
        if auto_ids:
            self.client.unlink("base.automation", auto_ids)
        counts["automations"] = len(auto_ids)

        sa_names = [s["name"] for s in get_button_server_actions()] + auto_names
        sa_ids = self.client.search("ir.actions.server", [["name", "in", sa_names]])
        if sa_ids:
            self.client.unlink("ir.actions.server", sa_ids)
        counts["server_actions"] = len(sa_ids)

        # 6. ACLs & Sequences
        acl_model = self._access_model()
        model_ids = self.client.search("ir.model", [["model", "in", MODEL_NAMES]])
        if model_ids:
            acl_ids = self.client.search(acl_model, [["model_id", "in", model_ids]])
            if acl_ids:
                self.client.unlink(acl_model, acl_ids)
            counts["acls"] = len(acl_ids)

        seq_codes = [s["code"] for s in get_sequence_definitions()]
        seq_ids = self.client.search("ir.sequence", [["code", "in", seq_codes]])
        if seq_ids:
            self.client.unlink("ir.sequence", seq_ids)
        counts["sequences"] = len(seq_ids)

        # 7. Models (reverse order so dependents go before parents)
        removed_models = 0
        for mname in reversed(MODEL_NAMES):
            mids = self.client.search("ir.model", [["model", "=", mname]])
            if mids:
                self.client.unlink("ir.model", mids)
                removed_models += len(mids)
        counts["models"] = removed_models

        self.log(f"[CLEANUP] Removed: {counts}")
        return counts


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deploy standalone Electrical Shop Management (x_es_*) into Odoo 20 Enterprise via External API/RPC."
    )
    parser.add_argument("--url", default=os.environ.get("ODOO_URL", DEFAULT_URL), help=f"Odoo instance URL (default: {DEFAULT_URL})")
    parser.add_argument("--db", default=os.environ.get("ODOO_DB"), help="Database name (optional for JSON-2/web; required for legacy RPC)")
    parser.add_argument("--api-key", default=os.environ.get("ODOO_API_KEY"), help="Odoo User API Key (or set ODOO_API_KEY env var)")
    parser.add_argument("--username", default=os.environ.get("ODOO_USERNAME"), help="Odoo login/email (required for web/jsonrpc/xmlrpc)")
    parser.add_argument("--password", default=os.environ.get("ODOO_PASSWORD"), help="Odoo password (for web/jsonrpc/xmlrpc; or set ODOO_PASSWORD)")
    parser.add_argument("--protocol", choices=["auto", "json2", "web", "jsonrpc", "xmlrpc"], default="auto", help="API transport protocol (default: auto)")
    parser.add_argument("--single-root", action="store_true", help="Use 1 unified Electrical Shop app icon instead of the 4 separate apps")
    parser.add_argument("--no-hide-other-menus", action="store_true", help="Do not restrict non-Electrical-Shop root menus to System Administrators")
    parser.add_argument("--menus-and-security-only", action="store_true", help="Only update security groups, ACLs, dashboard, 5-app menus, and non-ES menu hiding")
    parser.add_argument("--dashboard-only", action="store_true", help="Only update the manager Executive Control Hub dashboard assets, client action, and menu")
    parser.add_argument("--reports-only", action="store_true", help="Only update paperformats, QWeb templates, reports, and company report layout")
    parser.add_argument("--check", action="store_true", help="Read-only connectivity & schema compatibility check")
    parser.add_argument("--verify-only", action="store_true", help="Only verify existing Electrical Shop components without modifying anything")
    parser.add_argument("--cleanup", action="store_true", help="Remove all deployed x_es_* models, views, menus, and rules")
    parser.add_argument("--yes", action="store_true", help="Confirm destructive --cleanup action")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    has_api_key = bool(args.api_key)
    has_user_pass = bool(args.username and args.password)
    if not has_api_key and not has_user_pass:
        parser.error("Missing credentials. Pass --api-key (or ODOO_API_KEY) OR both --username and --password.")

    if args.cleanup and not args.yes:
        parser.error("--cleanup is destructive. Re-run with --cleanup --yes to confirm.")

    client = OdooClient(
        url=args.url,
        api_key=args.api_key,
        db=args.db,
        username=args.username,
        password=args.password,
        protocol=args.protocol,
    )
    deployer = ElectricalShopDeployer(
        client=client,
        single_root=args.single_root,
        hide_other_menus=not args.no_hide_other_menus,
    )

    if args.check:
        deployer.check_connection()
        return 0
    if args.verify_only:
        res = deployer.verify()
        return 0 if res["ok"] else 1
    if args.cleanup:
        deployer.cleanup()
        return 0
    if args.menus_and_security_only:
        summary = deployer.deploy_menus_and_security()
        print("\n=== Menus & Security Summary ===")
        for k, v in summary.items():
            if k != "verify":
                print(f"  {k}: {v}")
        print(f"  verify_ok: {summary['verify']['ok']}")
        return 0 if summary["verify"]["ok"] else 1
    if args.dashboard_only:
        summary = deployer.deploy_dashboard_only()
        print("\n=== Dashboard Update Summary ===")
        for k, v in summary.items():
            print(f"  {k}: {v}")
        return 0
    if args.reports_only:
        summary = deployer.deploy_reports_only()
        print("\n=== Reports Update Summary ===")
        for k, v in summary.items():
            print(f"  {k}: {v}")
        return 0

    summary = deployer.deploy()
    print("\n=== Deployment Summary ===")
    for k, v in summary.items():
        if k != "verify":
            print(f"  {k}: {v}")
    print(f"  verify_ok: {summary['verify']['ok']}")
    return 0 if summary["verify"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
