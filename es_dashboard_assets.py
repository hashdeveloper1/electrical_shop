#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Executive Control Hub Dashboard Assets for Electrical Shop (Odoo 20)
====================================================================
Pure Python standard-library asset generator providing:
  - get_executive_dashboard_icon_b64(): Crisp 128x128 PNG icon for `لوحة التحكم` root app
  - get_executive_dashboard_css(): Scoped dark/light Control Hub CSS (`.es-dash-host`)
  - get_executive_dashboard_js(): Odoo 20 OWL 3 Client Action (`x_es_executive_dashboard`)

Uses 100% existing `x_es_*` models and fields (zero schema modifications).
"""

from __future__ import annotations

import base64
import struct
import zlib


def get_executive_dashboard_icon_b64() -> str:
    """Render a crisp 128x128 RGBA PNG app icon using Python stdlib only."""
    w, h = 128, 128

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    def _inside_rounded_rect(x: int, y: int, x0: int, y0: int, x1: int, y1: int, r: int) -> bool:
        if x < x0 or x >= x1 or y < y0 or y >= y1:
            return False
        cx = x0 + r if x < x0 + r else (x1 - 1 - r if x > x1 - 1 - r else x)
        cy = y0 + r if y < y0 + r else (y1 - 1 - r if y > y1 - 1 - r else y)
        dx = x - cx
        dy = y - cy
        return (dx * dx + dy * dy) <= (r * r)

    rows = bytearray()
    # 4 vertical dashboard bars inside rounded card
    bars = [
        (26, 70, 40, 98, (0, 201, 141, 255)),    # emerald
        (48, 52, 62, 98, (79, 142, 255, 255)),   # blue
        (70, 34, 84, 98, (168, 124, 255, 255)),  # purple
        (92, 58, 106, 98, (255, 181, 71, 255)),  # amber
    ]
    for y in range(h):
        rows.append(0)  # PNG filter type None
        for x in range(w):
            if not _inside_rounded_rect(x, y, 4, 4, 124, 124, 26):
                rows.extend((0, 0, 0, 0))
                continue
            # Dark obsidian-to-indigo gradient background
            t = (x + y) / float(w + h)
            bg_r = int(11 + t * 24)
            bg_g = int(15 + t * 26)
            bg_b = int(32 + t * 54)
            r_col, g_col, b_col, a_col = bg_r, bg_g, bg_b, 255

            # Subtle border ring
            if not _inside_rounded_rect(x, y, 7, 7, 121, 121, 23):
                r_col, g_col, b_col = 79, 142, 255

            # Top accent header dots
            if 22 <= y <= 26:
                if 26 <= x <= 56:
                    r_col, g_col, b_col = 110, 140, 210
                elif 94 <= x <= 104:
                    r_col, g_col, b_col = 0, 201, 141

            # Bar chart columns
            for bx0, by0, bx1, by1, rgba in bars:
                if _inside_rounded_rect(x, y, bx0, by0, bx1, by1, 4):
                    r_col, g_col, b_col, a_col = rgba
                    break

            rows.extend((r_col, g_col, b_col, a_col))

    ihdr = struct.pack("!IIBBBBB", w, h, 8, 6, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(bytes(rows), level=9))
        + _chunk(b"IEND", b"")
    )
    return base64.b64encode(png_bytes).decode("ascii")


def get_executive_dashboard_css() -> str:
    """Return tightly scoped CSS for `.es-dash-host` modeled after All-Dashboards-Unified + inventorydashboard1."""
    return """/* Electrical Shop Executive Control Hub (strictly scoped to .es-dash-host) */
.es-dash-host {
  --es-shell-bg: #05070D;
  --es-side-bg:  #07090F;
  --es-bg:       #0D0F14;
  --es-bg2:      #13161E;
  --es-bg3:      #1A1E28;
  --es-bg4:      #222738;
  --es-bdr:      #1B2134;
  --es-bdr2:     #2B334E;
  --es-tx:       #E8EBF5;
  --es-tx2:      #8B90A8;
  --es-tx3:      #555B72;
  --es-blue:     #4F8EFF;
  --es-rose:     #FF5C8A;
  --es-green:    #00C98D;
  --es-amber:    #FFB547;
  --es-purple:   #A87CFF;
  --es-red:      #FF4E6A;
  --es-cyan:     #00D4E8;
  --es-accent:   #4F8EFF;
  --es-accent-rgb: 79, 142, 255;
  --es-font:     'Cairo', 'IBM Plex Sans Arabic', 'Segoe UI', Tahoma, sans-serif;
  --es-mono:     'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;

  position: relative;
  display: flex;
  flex-direction: row;
  width: 100%;
  height: calc(100vh - 46px);
  min-height: 540px;
  overflow: hidden;
  direction: rtl;
  text-align: right;
  font-family: var(--es-font);
  background: var(--es-shell-bg);
  color: var(--es-tx);
  box-sizing: border-box;
}
.es-dash-host *, .es-dash-host *::before, .es-dash-host *::after {
  box-sizing: border-box;
}
.es-dash-host::before {
  content: "";
  position: absolute;
  inset: 0;
  background-image: radial-gradient(circle, rgba(255,255,255,0.035) 1px, transparent 1px);
  background-size: 26px 26px;
  pointer-events: none;
  z-index: 0;
}

/* Light Executive Theme */
.es-dash-host.es-light {
  --es-shell-bg: #F1F4F9;
  --es-side-bg:  #FFFFFF;
  --es-bg:       #F7F9FC;
  --es-bg2:      #FFFFFF;
  --es-bg3:      #EFF3F9;
  --es-bg4:      #E2E8F0;
  --es-bdr:      #DCE3EE;
  --es-bdr2:     #C5D0E0;
  --es-tx:       #111827;
  --es-tx2:      #4B5565;
  --es-tx3:      #7C8798;
}
.es-dash-host.es-light::before {
  background-image: radial-gradient(circle, rgba(15,23,42,0.04) 1px, transparent 1px);
}

/* Accent theme per tab */
.es-dash-host[data-tab="overview"]  { --es-accent: #4F8EFF; --es-accent-rgb: 79, 142, 255; }
.es-dash-host[data-tab="sales"]     { --es-accent: #FF5C8A; --es-accent-rgb: 255, 92, 138; }
.es-dash-host[data-tab="inventory"] { --es-accent: #00C98D; --es-accent-rgb: 0, 201, 141; }
.es-dash-host[data-tab="purchases"] { --es-accent: #FFB547; --es-accent-rgb: 255, 181, 71; }

/* ─── SIDEBAR ─── */
.es-dash-host .es-sidebar {
  position: relative;
  z-index: 2;
  width: 224px;
  min-width: 224px;
  background: var(--es-side-bg);
  border-left: 1px solid var(--es-bdr);
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
  overflow-y: auto;
}
.es-dash-host .es-s-logo {
  padding: 16px 14px 14px;
  border-bottom: 1px solid var(--es-bdr);
  display: flex;
  align-items: center;
  gap: 10px;
}
.es-dash-host .es-s-logo-mark {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: linear-gradient(135deg, #3B6EFF 0%, #A87CFF 100%);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  font-weight: 800;
  color: #FFFFFF;
  flex-shrink: 0;
  box-shadow: 0 0 18px rgba(59,110,255,0.35);
}
.es-dash-host .es-s-logo-name { font-size: 13.5px; font-weight: 700; line-height: 1.25; }
.es-dash-host .es-s-logo-sub  { font-size: 9.5px; color: var(--es-tx2); font-family: var(--es-mono); margin-top: 2px; }
.es-dash-host .es-s-label {
  font-size: 10px;
  font-weight: 700;
  color: var(--es-tx3);
  letter-spacing: 0.6px;
  padding: 16px 14px 7px;
}
.es-dash-host .es-n-item {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 9px 12px;
  margin: 2px 8px;
  border-radius: 9px;
  cursor: pointer;
  color: var(--es-tx2);
  font-size: 12.5px;
  font-weight: 600;
  transition: all 0.16s ease;
  position: relative;
  user-select: none;
}
.es-dash-host .es-n-item:hover { background: rgba(255,255,255,0.04); color: var(--es-tx); }
.es-dash-host.es-light .es-n-item:hover { background: rgba(15,23,42,0.04); }
.es-dash-host .es-n-item.on {
  color: var(--es-tx);
  background: rgba(var(--es-accent-rgb), 0.11);
}
.es-dash-host .es-n-item.on::before {
  content: "";
  position: absolute;
  right: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 18px;
  border-radius: 2px 0 0 2px;
  background: rgb(var(--es-accent-rgb));
}
.es-dash-host .es-n-icon {
  width: 28px;
  height: 28px;
  border-radius: 7px;
  background: rgba(255,255,255,0.04);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  flex-shrink: 0;
}
.es-dash-host.es-light .es-n-icon { background: rgba(15,23,42,0.05); }
.es-dash-host .es-n-item.on .es-n-icon {
  background: rgba(var(--es-accent-rgb), 0.18);
}

.es-dash-host .es-s-footer {
  margin-top: auto;
  padding: 12px 12px;
  border-top: 1px solid var(--es-bdr);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.es-dash-host .es-s-chip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 10px;
  font-family: var(--es-mono);
  padding: 6px 9px;
  border-radius: 7px;
}
.es-dash-host .es-s-chip.live {
  color: var(--es-green);
  background: rgba(0,201,141,0.08);
  border: 1px solid rgba(0,201,141,0.2);
}
.es-dash-host .es-s-chip.date {
  color: var(--es-tx2);
  background: var(--es-bg3);
  border: 1px solid var(--es-bdr);
}
.es-dash-host .es-live-dot {
  width: 6px;
  height: 6px;
  background: var(--es-green);
  border-radius: 50%;
  display: inline-block;
  animation: esDashBlink 2s infinite;
}
@keyframes esDashBlink { 0%,100% { opacity: 1; } 50% { opacity: 0.25; } }

/* ─── MAIN AREA ─── */
.es-dash-host .es-main {
  position: relative;
  z-index: 1;
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
}

/* ─── TOPBAR + GLOBAL FILTERS ─── */
.es-dash-host .es-topbar {
  min-height: 58px;
  border-bottom: 1px solid var(--es-bdr);
  background: var(--es-side-bg);
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 8px 20px;
  flex-shrink: 0;
}
.es-dash-host .es-tb-left {
  display: flex;
  align-items: center;
  gap: 10px;
}
.es-dash-host .es-tb-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: rgb(var(--es-accent-rgb));
  box-shadow: 0 0 12px rgba(var(--es-accent-rgb), 0.65);
  flex-shrink: 0;
}
.es-dash-host .es-tb-title { font-size: 15px; font-weight: 700; }
.es-dash-host .es-tb-badge {
  font-size: 10px;
  font-family: var(--es-mono);
  padding: 3px 9px;
  border-radius: 6px;
  background: rgba(var(--es-accent-rgb), 0.12);
  border: 1px solid rgba(var(--es-accent-rgb), 0.25);
  color: var(--es-accent);
}
.es-dash-host .es-filters {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.es-dash-host .es-pill-group {
  display: inline-flex;
  background: var(--es-bg3);
  border: 1px solid var(--es-bdr);
  border-radius: 8px;
  padding: 2px;
  gap: 2px;
}
.es-dash-host .es-f-btn {
  border: none;
  background: transparent;
  color: var(--es-tx2);
  font-size: 11px;
  font-weight: 600;
  padding: 4px 9px;
  border-radius: 6px;
  cursor: pointer;
  font-family: var(--es-font);
  transition: all 0.14s ease;
}
.es-dash-host .es-f-btn:hover { color: var(--es-tx); }
.es-dash-host .es-f-btn.on {
  background: rgba(var(--es-accent-rgb), 0.18);
  color: var(--es-tx);
  box-shadow: inset 0 0 0 1px rgba(var(--es-accent-rgb), 0.35);
}
.es-dash-host .es-select {
  background: var(--es-bg3);
  color: var(--es-tx);
  border: 1px solid var(--es-bdr);
  border-radius: 8px;
  padding: 5px 10px;
  font-size: 11.5px;
  font-family: var(--es-font);
  outline: none;
  cursor: pointer;
}
.es-dash-host .es-tool-btn {
  background: var(--es-bg3);
  color: var(--es-tx);
  border: 1px solid var(--es-bdr);
  border-radius: 8px;
  padding: 5px 10px;
  font-size: 11.5px;
  font-weight: 600;
  font-family: var(--es-font);
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease;
}
.es-dash-host .es-tool-btn:hover {
  border-color: rgba(var(--es-accent-rgb), 0.55);
  background: rgba(var(--es-accent-rgb), 0.1);
}

/* ─── SCROLLABLE CANVAS ─── */
.es-dash-host .es-content {
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 18px 22px 34px;
}

/* ─── SECTION LABELS ─── */
.es-dash-host .es-sec {
  font-size: 11.5px;
  font-weight: 700;
  color: var(--es-tx2);
  margin: 4px 0 12px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.es-dash-host .es-sec::before {
  content: "";
  display: block;
  width: 3px;
  height: 14px;
  border-radius: 2px;
  background: rgb(var(--es-accent-rgb));
}

/* ─── KPI GRID ─── */
.es-dash-host .es-kpi-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 18px;
}
.es-dash-host .es-kpi {
  background: var(--es-bg2);
  border: 1px solid var(--es-bdr);
  border-radius: 12px;
  padding: 13px 14px;
  position: relative;
  overflow: hidden;
  transition: transform 0.15s ease, border-color 0.15s ease;
  cursor: pointer;
}
.es-dash-host .es-kpi:hover {
  transform: translateY(-2px);
  border-color: rgba(var(--es-accent-rgb), 0.5);
}
.es-dash-host .es-kpi-lbl {
  font-size: 11px;
  color: var(--es-tx2);
  margin-bottom: 6px;
  font-weight: 600;
}
.es-dash-host .es-kpi-val {
  font-size: 19px;
  font-weight: 700;
  font-family: var(--es-mono);
  line-height: 1.15;
  margin-bottom: 5px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.es-dash-host .es-kpi-sub {
  font-size: 10.5px;
  color: var(--es-tx2);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.es-dash-host .c-g { color: var(--es-green); }
.es-dash-host .c-r { color: var(--es-red); }
.es-dash-host .c-a { color: var(--es-amber); }
.es-dash-host .c-b { color: var(--es-blue); }
.es-dash-host .c-p { color: var(--es-purple); }
.es-dash-host .c-rose { color: var(--es-rose); }

/* ─── GRIDS & CARDS ─── */
.es-dash-host .es-g2  { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-bottom: 14px; }
.es-dash-host .es-g3  { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 14px; margin-bottom: 14px; }
.es-dash-host .es-g32 { display: grid; grid-template-columns: 3fr 2fr; gap: 14px; margin-bottom: 14px; }
.es-dash-host .es-g23 { display: grid; grid-template-columns: 2fr 3fr; gap: 14px; margin-bottom: 14px; }
.es-dash-host .es-card {
  background: var(--es-bg2);
  border: 1px solid var(--es-bdr);
  border-radius: 14px;
  padding: 15px 17px;
  min-width: 0;
}
.es-dash-host .es-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}
.es-dash-host .es-card-title {
  font-size: 13px;
  font-weight: 700;
  color: var(--es-tx);
  display: flex;
  align-items: center;
  gap: 7px;
}
.es-dash-host .es-card-sub {
  font-size: 10.5px;
  color: var(--es-tx2);
}
.es-dash-host .es-chart-box {
  position: relative;
  height: 225px;
  width: 100%;
}

/* ─── TABLES & ROWS ─── */
.es-dash-host .es-tbl-wrap { width: 100%; overflow-x: auto; }
.es-dash-host .es-tbl { width: 100%; border-collapse: collapse; }
.es-dash-host .es-tbl th {
  font-size: 10.5px;
  font-weight: 700;
  color: var(--es-tx2);
  padding: 7px 8px;
  border-bottom: 1px solid var(--es-bdr);
  text-align: right;
  white-space: nowrap;
}
.es-dash-host .es-tbl td {
  font-size: 12px;
  padding: 8px 8px;
  border-bottom: 1px solid rgba(128,140,175,0.12);
  color: var(--es-tx);
  vertical-align: middle;
}
.es-dash-host .es-tbl tr:last-child td { border-bottom: none; }
.es-dash-host .es-tbl tbody tr[data-act] { cursor: pointer; }
.es-dash-host .es-tbl tbody tr[data-act]:hover td { background: rgba(var(--es-accent-rgb), 0.06); }

.es-dash-host .es-badge {
  display: inline-flex;
  align-items: center;
  font-size: 10px;
  padding: 2px 7px;
  border-radius: 5px;
  font-weight: 700;
  font-family: var(--es-mono);
  white-space: nowrap;
}
.es-dash-host .b-g { background: rgba(0,201,141,0.13); color: var(--es-green); }
.es-dash-host .b-r { background: rgba(255,78,106,0.13); color: var(--es-red); }
.es-dash-host .b-a { background: rgba(255,181,71,0.13); color: var(--es-amber); }
.es-dash-host .b-b { background: rgba(79,142,255,0.13); color: var(--es-blue); }

.es-dash-host .es-alert-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 11px;
  border-radius: 8px;
  margin-bottom: 6px;
  border: 1px solid transparent;
  cursor: pointer;
  transition: transform 0.12s ease;
}
.es-dash-host .es-alert-row:hover { transform: translateX(-2px); }
.es-dash-host .es-alert-row.crit { background: rgba(255,78,106,0.08); border-color: rgba(255,78,106,0.25); }
.es-dash-host .es-alert-row.warn { background: rgba(255,181,71,0.08); border-color: rgba(255,181,71,0.25); }
.es-dash-host .es-alert-row.info { background: rgba(79,142,255,0.08); border-color: rgba(79,142,255,0.25); }

.es-dash-host .es-stock-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 0;
  border-bottom: 1px solid rgba(128,140,175,0.12);
  cursor: pointer;
}
.es-dash-host .es-stock-row:last-child { border-bottom: none; }
.es-dash-host .es-stock-name { font-size: 12px; width: 42%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.es-dash-host .es-bar-bg { flex: 1; height: 7px; background: var(--es-bg4); border-radius: 4px; overflow: hidden; }
.es-dash-host .es-bar-fill { height: 100%; border-radius: 4px; }
.es-dash-host .es-stock-val { font-size: 11px; font-family: var(--es-mono); font-weight: 700; min-width: 72px; text-align: left; }

/* ─── AGING BUCKETS & PAYMENT HEALTH ─── */
.es-dash-host .es-aging-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}
.es-dash-host .es-aging-box {
  background: var(--es-bg3);
  border: 1px solid var(--es-bdr);
  border-radius: 10px;
  padding: 10px 11px;
  cursor: pointer;
  transition: border-color 0.15s ease, transform 0.12s ease;
}
.es-dash-host .es-aging-box:hover {
  transform: translateY(-2px);
  border-color: rgba(var(--es-accent-rgb), 0.5);
}
.es-dash-host .es-aging-box.ok   { border-right: 3px solid var(--es-green); }
.es-dash-host .es-aging-box.warn { border-right: 3px solid var(--es-amber); }
.es-dash-host .es-aging-box.crit { border-right: 3px solid var(--es-red); }
.es-dash-host .es-aging-lbl { font-size: 10.5px; color: var(--es-tx2); font-weight: 600; margin-bottom: 4px; }
.es-dash-host .es-aging-val { font-size: 15px; font-weight: 700; font-family: var(--es-mono); margin-bottom: 2px; }
.es-dash-host .es-aging-cnt { font-size: 10px; color: var(--es-tx2); font-family: var(--es-mono); }

.es-dash-host .es-health-bar {
  display: flex;
  height: 12px;
  width: 100%;
  border-radius: 7px;
  overflow: hidden;
  background: var(--es-bg4);
  margin: 6px 0 12px;
}
.es-dash-host .es-health-seg { height: 100%; transition: width 0.35s ease; }
.es-dash-host .es-health-legend {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}
.es-dash-host .es-hl-item {
  background: var(--es-bg3);
  border: 1px solid var(--es-bdr);
  border-radius: 8px;
  padding: 8px 10px;
}
.es-dash-host .es-hl-top { font-size: 10.5px; color: var(--es-tx2); display: flex; align-items: center; gap: 5px; margin-bottom: 3px; }
.es-dash-host .es-hl-dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
.es-dash-host .es-hl-val { font-size: 13px; font-weight: 700; font-family: var(--es-mono); }

.es-dash-host .es-footnote {
  margin-top: 10px;
  font-size: 11px;
  color: var(--es-tx2);
  padding: 8px 12px;
  background: var(--es-bg2);
  border: 1px dashed var(--es-bdr2);
  border-radius: 9px;
}

.es-dash-host .es-loading {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  min-height: 360px;
  color: var(--es-tx2);
  font-size: 13px;
}
.es-dash-host .es-spin {
  width: 34px;
  height: 34px;
  border: 3px solid var(--es-bdr2);
  border-top-color: var(--es-accent);
  border-radius: 50%;
  animation: esDashSpin 0.75s linear infinite;
}
@keyframes esDashSpin { to { transform: rotate(360deg); } }

/* Scrollbar scoped */
.es-dash-host .es-content::-webkit-scrollbar { width: 5px; }
.es-dash-host .es-content::-webkit-scrollbar-thumb { background: var(--es-bdr2); border-radius: 3px; }

/* Responsive */
@media (max-width: 1200px) {
  .es-dash-host .es-kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .es-dash-host .es-g32, .es-dash-host .es-g23, .es-dash-host .es-g3 { grid-template-columns: 1fr; }
}
@media (max-width: 860px) {
  .es-dash-host .es-sidebar { width: 62px; min-width: 62px; }
  .es-dash-host .es-s-logo-name,
  .es-dash-host .es-s-logo-sub,
  .es-dash-host .es-s-label,
  .es-dash-host .es-n-lbl,
  .es-dash-host .es-s-chip-txt { display: none; }
  .es-dash-host .es-n-item { justify-content: center; padding: 10px 0; }
  .es-dash-host .es-n-item.on::before { display: none; }
  .es-dash-host .es-g2, .es-dash-host .es-kpi-grid { grid-template-columns: 1fr 1fr; }
}

@media print {
  .es-dash-host {
    height: auto !important;
    overflow: visible !important;
    background: #FFFFFF !important;
    color: #111111 !important;
  }
  .es-dash-host .es-sidebar,
  .es-dash-host .es-filters { display: none !important; }
  .es-dash-host .es-content { overflow: visible !important; }
  .es-dash-host .es-kpi,
  .es-dash-host .es-card {
    background: #FFFFFF !important;
    color: #111111 !important;
    border: 1px solid #CCCCCC !important;
    break-inside: avoid;
  }
}
"""


def get_executive_dashboard_js() -> str:
    """Return Odoo 20 OWL 3 Client Action JS registering `x_es_executive_dashboard`."""
    return r"""/* Electrical Shop Executive Control Hub — Odoo 20 OWL 3 Client Action */
(function () {
    "use strict";

    function bootRegistration() {
        var loader = window.odoo && window.odoo.loader;
        if (!loader || !loader.modules) {
            return;
        }
        var owl = loader.modules.get("@odoo/owl");
        var regMod = loader.modules.get("@web/core/registry");
        var hooksMod = loader.modules.get("@web/core/utils/hooks");
        var assetsMod = loader.modules.get("@web/core/assets");
        var actPluginMod = loader.modules.get("@web/webclient/actions/action_plugin");

        if (!owl || !regMod || !hooksMod) {
            return;
        }

        var Component = owl.Component;
        var onMounted = owl.onMounted;
        var onWillStart = owl.onWillStart;
        var onWillUnmount = owl.onWillUnmount;
        var useProps = owl.useProps;
        var xml = owl.xml;
        var registry = regMod.registry;
        var useService = hooksMod.useService;
        var loadBundle = assetsMod && assetsMod.loadBundle;
        var standardActionServiceProps = actPluginMod && actPluginMod.standardActionServiceProps;

        var STORAGE_THEME = "es_dash_theme";
        var STORAGE_TAB = "es_dash_tab";

        function esc(val) {
            if (val === null || val === undefined) {
                return "";
            }
            return String(val)
                .replace(/&/g, "&amp;")
                .replace(/</g, "&lt;")
                .replace(/>/g, "&gt;")
                .replace(/"/g, "&quot;")
                .replace(/'/g, "&#39;");
        }

        function fmtMoney(n) {
            var num = Number(n || 0);
            var absVal = Math.abs(num);
            var formatted = absVal.toLocaleString("en-US", {
                minimumFractionDigits: absVal >= 100 || Number.isInteger(num) ? 0 : 2,
                maximumFractionDigits: absVal >= 100 || Number.isInteger(num) ? 0 : 2,
            });
            return (num < 0 ? "-" : "") + formatted + " ج.م";
        }

        function fmtNum(n) {
            return Number(n || 0).toLocaleString("en-US", { maximumFractionDigits: 2 });
        }

        function m2oId(val) {
            return Array.isArray(val) ? val[0] : (val || 0);
        }

        function m2oName(val, fallback) {
            return Array.isArray(val) && val.length > 1 ? String(val[1]) : (fallback || "غير محدد");
        }

        function parseOdooDate(dtStr) {
            if (!dtStr) {
                return null;
            }
            var iso = String(dtStr).replace(" ", "T");
            var d = new Date(iso + (iso.indexOf("Z") === -1 ? "Z" : ""));
            if (isNaN(d.getTime())) {
                d = new Date(String(dtStr).replace(" ", "T"));
            }
            return isNaN(d.getTime()) ? null : d;
        }

        function toOdooUtc(d) {
            if (!d || isNaN(d.getTime())) {
                return "";
            }
            return d.toISOString().slice(0, 19).replace("T", " ");
        }

        function getPeriodBounds(periodKey) {
            if (!periodKey || periodKey === "all") {
                return { curStart: null, curEnd: null, prevStart: null, prevEnd: null, label: "كل الفترات" };
            }
            var now = new Date();
            var curEnd = now;
            var curStart;
            var prevStart;
            var prevEnd;
            var label = "";

            if (periodKey === "today") {
                curStart = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 0, 0, 0);
                prevEnd = new Date(curStart.getTime() - 1);
                prevStart = new Date(curStart.getTime() - 86400000);
                label = "اليوم";
            } else if (periodKey === "7d") {
                curStart = new Date(now.getTime() - 7 * 86400000);
                prevEnd = new Date(curStart.getTime() - 1);
                prevStart = new Date(curStart.getTime() - 7 * 86400000);
                label = "آخر 7 أيام";
            } else if (periodKey === "30d") {
                curStart = new Date(now.getTime() - 30 * 86400000);
                prevEnd = new Date(curStart.getTime() - 1);
                prevStart = new Date(curStart.getTime() - 30 * 86400000);
                label = "آخر 30 يوم";
            } else if (periodKey === "month") {
                curStart = new Date(now.getFullYear(), now.getMonth(), 1, 0, 0, 0);
                prevStart = new Date(now.getFullYear(), now.getMonth() - 1, 1, 0, 0, 0);
                prevEnd = new Date(curStart.getTime() - 1);
                label = "هذا الشهر";
            } else {
                curStart = new Date(now.getTime() - 90 * 86400000);
                prevEnd = new Date(curStart.getTime() - 1);
                prevStart = new Date(curStart.getTime() - 90 * 86400000);
                label = "آخر 3 أشهر";
            }
            return { curStart: curStart, curEnd: curEnd, prevStart: prevStart, prevEnd: prevEnd, label: label };
        }

        function inRange(dtStr, start, end) {
            if (!start || !end) {
                return true;
            }
            var d = parseOdooDate(dtStr);
            if (!d) {
                return false;
            }
            return d >= start && d <= end;
        }

        function pctDelta(cur, prev) {
            if (!prev || prev <= 0) {
                return null;
            }
            return ((cur - prev) / prev) * 100;
        }

        function deltaHtml(pct, zeroLabel) {
            if (pct === null || pct === undefined) {
                return '<span class="es-delta">' + esc(zeroLabel || "للفترة المختارة") + "</span>";
            }
            var sign = pct >= 0 ? "▲" : "▼";
            var cls = pct >= 0 ? "c-g" : "c-r";
            return '<span class="' + cls + '">' + sign + " " + Math.abs(pct).toFixed(1) + "% عن السابقة</span>";
        }

        class ExecutiveDashboardAction extends Component {
            static template = xml`<div id="es_exec_dash_root" class="es-dash-host"></div>`;

            setup() {
                if (standardActionServiceProps && useProps) {
                    this.props = useProps({ ...standardActionServiceProps });
                }
                this.orm = useService("orm");
                this.action = useService("action");
                this.charts = [];
                this.raw = null;
                this.loadedAll = false;
                this.loadedSinceMs = 0;
                this.state = {
                    tab: (window.localStorage && localStorage.getItem(STORAGE_TAB)) || "overview",
                    period: "all",
                    locationId: 0,
                    theme: (window.localStorage && localStorage.getItem(STORAGE_THEME)) || "dark",
                    loading: true,
                    error: "",
                    lastSync: "",
                };

                onWillStart(async () => {
                    if (loadBundle) {
                        try {
                            await loadBundle("web.chartjs_lib");
                        } catch (_e) {
                            // Fallback bars will still render cleanly
                        }
                    }
                });

                onMounted(() => {
                    this.rootEl = document.getElementById("es_exec_dash_root");
                    this._bindEvents();
                    this._loadAll();
                });

                onWillUnmount(() => {
                    this._destroyCharts();
                });
            }

            _destroyCharts() {
                while (this.charts.length) {
                    try {
                        this.charts.pop().destroy();
                    } catch (_e) {}
                }
            }

            _bindEvents() {
                var self = this;
                if (!this.rootEl) {
                    return;
                }
                this.rootEl.addEventListener("click", function (ev) {
                    var target = ev.target;
                    var tabEl = target.closest("[data-tab-target]");
                    if (tabEl) {
                        self.state.tab = tabEl.getAttribute("data-tab-target");
                        try {
                            localStorage.setItem(STORAGE_TAB, self.state.tab);
                        } catch (_e) {}
                        self._render();
                        return;
                    }
                    var perEl = target.closest("[data-period]");
                    if (perEl) {
                        var nextPeriod = perEl.getAttribute("data-period");
                        self.state.period = nextPeriod;
                        var nextBounds = getPeriodBounds(nextPeriod);
                        var needReload = !self.raw || (!self.loadedAll && (!nextBounds.prevStart || nextBounds.prevStart.getTime() < self.loadedSinceMs));
                        if (needReload) {
                            self._loadAll();
                        } else {
                            self._render();
                        }
                        return;
                    }
                    var toolEl = target.closest("[data-tool]");
                    if (toolEl) {
                        var cmd = toolEl.getAttribute("data-tool");
                        if (cmd === "refresh") {
                            self._loadAll();
                        } else if (cmd === "theme") {
                            self.state.theme = self.state.theme === "dark" ? "light" : "dark";
                            try {
                                localStorage.setItem(STORAGE_THEME, self.state.theme);
                            } catch (_e) {}
                            self._render();
                        } else if (cmd === "print") {
                            window.print();
                        }
                        return;
                    }
                    var actEl = target.closest("[data-act]");
                    if (actEl) {
                        var model = actEl.getAttribute("data-act");
                        var recId = Number(actEl.getAttribute("data-id") || 0);
                        var domStr = actEl.getAttribute("data-domain") || "[]";
                        var title = actEl.getAttribute("data-title") || "";
                        var dom = [];
                        try {
                            dom = JSON.parse(domStr);
                        } catch (_e) {}
                        self._openModel(model, recId, dom, title);
                    }
                });

                this.rootEl.addEventListener("change", function (ev) {
                    if (ev.target && ev.target.id === "es_filter_location") {
                        self.state.locationId = Number(ev.target.value || 0);
                        self._render();
                    }
                });
            }

            _openModel(model, recId, domain, name) {
                if (!this.action || !model) {
                    return;
                }
                if (recId > 0) {
                    this.action.doAction({
                        type: "ir.actions.act_window",
                        name: name || model,
                        res_model: model,
                        res_id: recId,
                        views: [[false, "form"]],
                        target: "current",
                    });
                    return;
                }
                this.action.doAction({
                    type: "ir.actions.act_window",
                    name: name || model,
                    res_model: model,
                    views: [[false, "list"], [false, "form"]],
                    domain: domain || [],
                    target: "current",
                });
            }

            async _loadAll() {
                this.state.loading = true;
                this.state.error = "";
                this._render();
                try {
                    var bounds = getPeriodBounds(this.state.period);
                    var dateDomain = bounds.prevStart ? [["x_date", ">=", toOdooUtc(bounds.prevStart)]] : [];
                    var res = await Promise.all([
                        this.orm.searchRead("x_es_location", [], ["id", "x_name", "x_location_type", "x_active"], { limit: 200 }),
                        this.orm.searchRead("x_es_product_category", [], ["id", "x_name"], { limit: 200 }),
                        this.orm.searchRead("x_es_product_brand", [], ["id", "x_name"], { limit: 200 }),
                        this.orm.searchRead("x_es_product", [], ["id", "x_name", "x_code", "x_barcode", "x_category_id", "x_brand_id", "x_cost_price", "x_sale_price", "x_min_qty", "x_is_low_stock", "x_total_qty", "x_active"], { limit: 2000 }),
                        this.orm.searchRead("x_es_stock_line", [], ["id", "x_product_id", "x_location_id", "x_qty"], { limit: 5000 }),
                        this.orm.searchRead("x_es_sale_order", dateDomain, ["id", "x_name", "x_customer_id", "x_selling_location_id", "x_date", "x_user_id", "x_state", "x_currency_id", "x_total_amount", "x_amount_paid", "x_amount_due", "x_payment_state", "x_total_profit", "x_profit_margin"], { limit: 5000, order: "x_date desc, id desc" }),
                        this.orm.searchRead("x_es_purchase_order", dateDomain, ["id", "x_name", "x_vendor_id", "x_receiving_location_id", "x_date", "x_user_id", "x_state", "x_currency_id", "x_total_amount", "x_amount_paid", "x_amount_due", "x_payment_state"], { limit: 5000, order: "x_date desc, id desc" }),
                        this.orm.searchRead("x_es_stock_transfer", dateDomain, ["id", "x_name", "x_from_location_id", "x_to_location_id", "x_date", "x_user_id", "x_state"], { limit: 2000, order: "x_date desc, id desc" }),
                        this.orm.searchRead("x_es_damaged_item", dateDomain, ["id", "x_name", "x_product_id", "x_location_id", "x_qty_damaged", "x_reason", "x_date", "x_state"], { limit: 2000, order: "x_date desc, id desc" }),
                        this.orm.searchRead("x_es_partner", [], ["id", "x_name", "x_phone", "x_partner_type", "x_total_sales", "x_total_sales_paid", "x_total_sales_due", "x_total_purchases", "x_total_purchases_paid", "x_total_purchases_due"], { limit: 2000 }),
                    ]);
                    var sales = res[5] || [];
                    var compIds = sales.filter(function (o) { return o.x_state === "completed"; }).map(function (o) { return o.id; });
                    var saleLines = [];
                    if (compIds.length > 0) {
                        saleLines = await this.orm.searchRead(
                            "x_es_sale_line",
                            [["x_order_id", "in", compIds]],
                            ["id", "x_order_id", "x_product_id", "x_qty", "x_unit_price", "x_unit_cost", "x_subtotal", "x_profit"],
                            { limit: 15000 }
                        );
                    }
                    this.loadedAll = !bounds.prevStart;
                    this.loadedSinceMs = bounds.prevStart ? bounds.prevStart.getTime() : 0;
                    this.raw = {
                        locations: res[0] || [],
                        categories: res[1] || [],
                        brands: res[2] || [],
                        products: res[3] || [],
                        stockLines: res[4] || [],
                        sales: sales,
                        saleLines: saleLines || [],
                        purchases: res[6] || [],
                        transfers: res[7] || [],
                        damaged: res[8] || [],
                        partners: res[9] || [],
                    };
                    var now = new Date();
                    this.state.lastSync = now.toTimeString().slice(0, 5);
                } catch (err) {
                    this.state.error = (err && (err.message || err.data && err.data.message)) || "تعذر تحميل بيانات لوحة التحكم.";
                } finally {
                    this.state.loading = false;
                    this._render();
                }
            }

            _computeMetrics() {
                var raw = this.raw;
                var locId = this.state.locationId;
                var bounds = getPeriodBounds(this.state.period);

                var prodMap = {};
                raw.products.forEach(function (p) {
                    prodMap[p.id] = p;
                });
                var locMap = {};
                raw.locations.forEach(function (l) {
                    locMap[l.id] = l;
                });

                function matchLoc(recLoc) {
                    return !locId || m2oId(recLoc) === locId;
                }

                // ── SALES ──
                var salesCur = raw.sales.filter(function (o) {
                    return matchLoc(o.x_selling_location_id) && inRange(o.x_date, bounds.curStart, bounds.curEnd);
                });
                var salesPrev = (bounds.prevStart && bounds.prevEnd)
                    ? raw.sales.filter(function (o) {
                        return matchLoc(o.x_selling_location_id) && inRange(o.x_date, bounds.prevStart, bounds.prevEnd);
                    })
                    : [];

                var completedSales = salesCur.filter(function (o) { return o.x_state === "completed"; });
                var cancelledSales = salesCur.filter(function (o) { return o.x_state === "cancelled"; });
                var draftSales = salesCur.filter(function (o) { return o.x_state === "draft"; });
                var prevCompletedSales = salesPrev.filter(function (o) { return o.x_state === "completed"; });

                var totalSales = 0;
                var totalSalesPaid = 0;
                var totalSalesDue = 0;
                var completedOrderIds = {};
                var orderMap = {};
                var primaryCurId = 0;
                var mixedCurrencyCount = 0;

                // Receivables Aging buckets & Payment Health breakdown
                var nowMs = Date.now();
                var aging = {
                    b0_15: { amount: 0, count: 0 },
                    b16_30: { amount: 0, count: 0 },
                    b30_plus: { amount: 0, count: 0 },
                };
                var payHealth = {
                    paid: { amount: 0, count: 0 },
                    partial: { amount: 0, count: 0 },
                    not_paid: { amount: 0, count: 0 },
                };

                completedSales.forEach(function (o) {
                    var cid = m2oId(o.x_currency_id);
                    if (!primaryCurId && cid) {
                        primaryCurId = cid;
                    }
                    if (cid && primaryCurId && cid !== primaryCurId) {
                        mixedCurrencyCount += 1;
                        return;
                    }
                    var tot = Number(o.x_total_amount || 0);
                    var paid = Number(o.x_amount_paid || 0);
                    var due = Number(o.x_amount_due || 0);
                    totalSales += tot;
                    totalSalesPaid += paid;
                    totalSalesDue += due;
                    completedOrderIds[o.id] = true;
                    orderMap[o.id] = o;

                    var pst = o.x_payment_state || "not_paid";
                    if (!payHealth[pst]) {
                        pst = "not_paid";
                    }
                    payHealth[pst].amount += tot;
                    payHealth[pst].count += 1;

                    if (due > 0) {
                        var od = parseOdooDate(o.x_date);
                        var ageDays = od ? Math.max(0, Math.floor((nowMs - od.getTime()) / 86400000)) : 0;
                        if (ageDays <= 15) {
                            aging.b0_15.amount += due;
                            aging.b0_15.count += 1;
                        } else if (ageDays <= 30) {
                            aging.b16_30.amount += due;
                            aging.b16_30.count += 1;
                        } else {
                            aging.b30_plus.amount += due;
                            aging.b30_plus.count += 1;
                        }
                    }
                });

                var prevTotalSales = 0;
                prevCompletedSales.forEach(function (o) {
                    var cid = m2oId(o.x_currency_id);
                    if (cid && primaryCurId && cid !== primaryCurId) {
                        return;
                    }
                    prevTotalSales += Number(o.x_total_amount || 0);
                });

                var salesCount = completedSales.length;
                var aov = salesCount > 0 ? totalSales / salesCount : 0;
                var prevAov = prevCompletedSales.length > 0 ? prevTotalSales / prevCompletedSales.length : 0;
                var collectionPct = totalSales > 0 ? (totalSalesPaid / totalSales) * 100 : 0;

                // Compute Real Profit using frozen x_unit_cost / x_profit (fallback to AVCO if unfrozen)
                var totalCogs = 0;
                var hasFrozenLines = false;
                var prodSalesAgg = {};
                var catSalesAgg = {};
                var brandSalesAgg = {};
                raw.saleLines.forEach(function (line) {
                    var oid = m2oId(line.x_order_id);
                    if (!completedOrderIds[oid]) {
                        return;
                    }
                    var pid = m2oId(line.x_product_id);
                    var prod = prodMap[pid] || {};
                    var qty = Number(line.x_qty || 0);
                    var sub = Number(line.x_subtotal || 0);
                    var frozenUnit = Number(line.x_unit_cost || 0);
                    if (frozenUnit > 0) {
                        hasFrozenLines = true;
                    }
                    var cost = frozenUnit > 0 ? (qty * frozenUnit) : (qty * Number(prod.x_cost_price || 0));
                    totalCogs += cost;

                    if (!prodSalesAgg[pid]) {
                        prodSalesAgg[pid] = {
                            id: pid,
                            name: prod.x_name || m2oName(line.x_product_id),
                            qty: 0,
                            rev: 0,
                            cost: 0,
                        };
                    }
                    prodSalesAgg[pid].qty += qty;
                    prodSalesAgg[pid].rev += sub;
                    prodSalesAgg[pid].cost += cost;

                    var catName = m2oName(prod.x_category_id, "بدون فئة");
                    catSalesAgg[catName] = (catSalesAgg[catName] || 0) + sub;

                    var brandName = m2oName(prod.x_brand_id, "بدون ماركة");
                    brandSalesAgg[brandName] = (brandSalesAgg[brandName] || 0) + sub;
                });

                var estProfit = totalSales - totalCogs;
                var profitMargin = totalSales > 0 ? (estProfit / totalSales) * 100 : 0;

                // Sales by branch / cashier / day
                var salesByBranch = {};
                var cashierAgg = {};
                var salesByDay = {};
                var customerDueMap = {};
                completedSales.forEach(function (o) {
                    var bName = m2oName(o.x_selling_location_id, "غير محدد");
                    salesByBranch[bName] = (salesByBranch[bName] || 0) + Number(o.x_total_amount || 0);

                    var uName = m2oName(o.x_user_id, "غير محدد");
                    if (!cashierAgg[uName]) {
                        cashierAgg[uName] = { name: uName, orders: 0, total: 0, paid: 0 };
                    }
                    cashierAgg[uName].orders += 1;
                    cashierAgg[uName].total += Number(o.x_total_amount || 0);
                    cashierAgg[uName].paid += Number(o.x_amount_paid || 0);

                    var dayKey = (o.x_date || "").slice(0, 10);
                    if (dayKey) {
                        salesByDay[dayKey] = (salesByDay[dayKey] || 0) + Number(o.x_total_amount || 0);
                    }

                    if (Number(o.x_amount_due || 0) > 0 && o.x_customer_id) {
                        var cid = m2oId(o.x_customer_id);
                        if (!customerDueMap[cid]) {
                            customerDueMap[cid] = { id: cid, name: m2oName(o.x_customer_id), total: 0, due: 0, count: 0 };
                        }
                        customerDueMap[cid].total += Number(o.x_total_amount || 0);
                        customerDueMap[cid].due += Number(o.x_amount_due || 0);
                        customerDueMap[cid].count += 1;
                    }
                });

                // ── PURCHASES ──
                var purCur = raw.purchases.filter(function (p) {
                    return matchLoc(p.x_receiving_location_id) && inRange(p.x_date, bounds.curStart, bounds.curEnd);
                });
                var purPrev = (bounds.prevStart && bounds.prevEnd)
                    ? raw.purchases.filter(function (p) {
                        return matchLoc(p.x_receiving_location_id) && inRange(p.x_date, bounds.prevStart, bounds.prevEnd);
                    })
                    : [];
                var confPurchases = purCur.filter(function (p) { return p.x_state === "confirmed"; });
                var draftPurchases = purCur.filter(function (p) { return p.x_state === "draft"; });
                var prevConfPurchases = purPrev.filter(function (p) { return p.x_state === "confirmed"; });

                var totalPurchases = 0;
                var totalPurPaid = 0;
                var totalPurDue = 0;
                var purByVendor = {};
                var purByBranch = {};
                var purByDay = {};
                confPurchases.forEach(function (p) {
                    var tot = Number(p.x_total_amount || 0);
                    var paid = Number(p.x_amount_paid || 0);
                    var due = Number(p.x_amount_due || 0);
                    totalPurchases += tot;
                    totalPurPaid += paid;
                    totalPurDue += due;

                    var vid = m2oId(p.x_vendor_id);
                    var vName = m2oName(p.x_vendor_id, "مورد");
                    if (!purByVendor[vid]) {
                        purByVendor[vid] = { id: vid, name: vName, orders: 0, total: 0, paid: 0, due: 0 };
                    }
                    purByVendor[vid].orders += 1;
                    purByVendor[vid].total += tot;
                    purByVendor[vid].paid += paid;
                    purByVendor[vid].due += due;

                    var bName = m2oName(p.x_receiving_location_id, "غير محدد");
                    purByBranch[bName] = (purByBranch[bName] || 0) + tot;

                    var dKey = (p.x_date || "").slice(0, 10);
                    if (dKey) {
                        purByDay[dKey] = (purByDay[dKey] || 0) + tot;
                    }
                });
                var prevTotalPurchases = 0;
                prevConfPurchases.forEach(function (p) {
                    prevTotalPurchases += Number(p.x_total_amount || 0);
                });
                var purchaseToSalesPct = totalSales > 0 ? (totalPurchases / totalSales) * 100 : 0;

                // ── INVENTORY (Snapshot for selected location or All Locations) ──
                var prodQtyInScope = {};
                raw.products.forEach(function (p) {
                    if (p.x_active !== false) {
                        prodQtyInScope[p.id] = 0;
                    }
                });
                var stockByBranch = {};
                raw.stockLines.forEach(function (sl) {
                    var lid = m2oId(sl.x_location_id);
                    var pid = m2oId(sl.x_product_id);
                    var qty = Number(sl.x_qty || 0);
                    var prod = prodMap[pid];
                    var cost = prod ? Number(prod.x_cost_price || 0) : 0;
                    var saleP = prod ? Number(prod.x_sale_price || 0) : 0;

                    if (matchLoc(sl.x_location_id)) {
                        if (pid in prodQtyInScope) {
                            prodQtyInScope[pid] += qty;
                        }
                    }
                    var lName = m2oName(sl.x_location_id, "موقع");
                    if (!stockByBranch[lName]) {
                        stockByBranch[lName] = { name: lName, qty: 0, costVal: 0, saleVal: 0 };
                    }
                    stockByBranch[lName].qty += qty;
                    stockByBranch[lName].costVal += qty * cost;
                    stockByBranch[lName].saleVal += qty * saleP;
                });

                var totalUnits = 0;
                var invCostValue = 0;
                var invSaleValue = 0;
                var outOfStock = [];
                var lowStock = [];
                var invByCat = {};
                var invByBrand = {};
                raw.products.forEach(function (p) {
                    if (p.x_active === false) {
                        return;
                    }
                    var qty = locId ? (prodQtyInScope[p.id] || 0) : Number(p.x_total_qty || prodQtyInScope[p.id] || 0);
                    var costVal = qty * Number(p.x_cost_price || 0);
                    var saleVal = qty * Number(p.x_sale_price || 0);
                    totalUnits += qty;
                    invCostValue += costVal;
                    invSaleValue += saleVal;

                    var cName = m2oName(p.x_category_id, "بدون فئة");
                    invByCat[cName] = (invByCat[cName] || 0) + costVal;
                    var bName = m2oName(p.x_brand_id, "بدون ماركة");
                    invByBrand[bName] = (invByBrand[bName] || 0) + costVal;

                    if (qty <= 0) {
                        var mQty0 = Number(p.x_min_qty || 0) > 0 ? Number(p.x_min_qty) : 3;
                        outOfStock.push({ id: p.id, name: p.x_name, code: p.x_code || "", qty: qty, minQty: mQty0, cost: Number(p.x_cost_price || 0) });
                    } else {
                        var mQty = Number(p.x_min_qty || 0);
                        var isLow = p.x_is_low_stock || (mQty > 0 ? qty <= mQty : qty <= 3);
                        if (isLow) {
                            lowStock.push({ id: p.id, name: p.x_name, code: p.x_code || "", qty: qty, minQty: mQty > 0 ? mQty : 3, cost: Number(p.x_cost_price || 0) });
                        }
                    }
                });
                lowStock.sort(function (a, b) { return a.qty - b.qty; });
                var suggestedPurchases = outOfStock.concat(lowStock).map(function (p) {
                    var target = Math.max(Math.ceil((p.minQty || 3) * 2), 2);
                    var req = Math.max(target - Math.max(0, p.qty), 1);
                    return {
                        id: p.id,
                        name: p.name,
                        code: p.code,
                        qty: p.qty,
                        minQty: p.minQty || 3,
                        reqQty: req,
                        estCost: req * (p.cost || 0),
                    };
                });

                // ── TRANSFERS & DAMAGED ──
                var transfersCur = raw.transfers.filter(function (t) {
                    var locOk = !locId || m2oId(t.x_from_location_id) === locId || m2oId(t.x_to_location_id) === locId;
                    return locOk && inRange(t.x_date, bounds.curStart, bounds.curEnd);
                });
                var damagedCur = raw.damaged.filter(function (d) {
                    return matchLoc(d.x_location_id) && inRange(d.x_date, bounds.curStart, bounds.curEnd);
                });
                var deductedDamaged = damagedCur.filter(function (d) { return d.x_state === "deducted"; });
                var damagedUnits = 0;
                var damagedCost = 0;
                deductedDamaged.forEach(function (d) {
                    var prod = prodMap[m2oId(d.x_product_id)] || {};
                    var q = Number(d.x_qty_damaged || 0);
                    damagedUnits += q;
                    damagedCost += q * Number(prod.x_cost_price || 0);
                });

                // Sort rankings
                var topProducts = Object.values(prodSalesAgg).sort(function (a, b) { return b.rev - a.rev; });
                var cashiers = Object.values(cashierAgg).sort(function (a, b) { return b.total - a.total; });
                var topDebtors = Object.values(customerDueMap).sort(function (a, b) { return b.due - a.due; });
                var topVendors = Object.values(purByVendor).sort(function (a, b) { return b.total - a.total; });

                // Merge day timeline
                var daySet = {};
                Object.keys(salesByDay).forEach(function (k) { daySet[k] = true; });
                Object.keys(purByDay).forEach(function (k) { daySet[k] = true; });
                var days = Object.keys(daySet).sort().slice(-14);

                return {
                    bounds: bounds,
                    locName: locId && locMap[locId] ? locMap[locId].x_name : "جميع الفروع والمخازن",
                    locCount: raw.locations.filter(function (l) { return l.x_active !== false; }).length,
                    totalSales: totalSales,
                    prevTotalSales: prevTotalSales,
                    salesDelta: pctDelta(totalSales, prevTotalSales),
                    salesCount: salesCount,
                    salesCountDelta: pctDelta(salesCount, prevCompletedSales.length),
                    cancelledCount: cancelledSales.length,
                    draftSalesCount: draftSales.length,
                    aov: aov,
                    aovDelta: pctDelta(aov, prevAov),
                    totalSalesPaid: totalSalesPaid,
                    totalSalesDue: totalSalesDue,
                    collectionPct: collectionPct,
                    estProfit: estProfit,
                    profitMargin: profitMargin,
                    hasFrozenLines: hasFrozenLines,
                    netCashFlow: totalSalesPaid - totalPurPaid,
                    aging: aging,
                    payHealth: payHealth,
                    mixedCurrencyCount: mixedCurrencyCount,
                    suggestedPurchases: suggestedPurchases,
                    salesByBranch: salesByBranch,
                    catSalesAgg: catSalesAgg,
                    brandSalesAgg: brandSalesAgg,
                    cashiers: cashiers,
                    topProducts: topProducts,
                    topDebtors: topDebtors,
                    totalPurchases: totalPurchases,
                    purDelta: pctDelta(totalPurchases, prevTotalPurchases),
                    confPurchasesCount: confPurchases.length,
                    draftPurchasesCount: draftPurchases.length,
                    totalPurPaid: totalPurPaid,
                    totalPurDue: totalPurDue,
                    purchaseToSalesPct: purchaseToSalesPct,
                    purByBranch: purByBranch,
                    topVendors: topVendors,
                    recentPurchases: purCur.slice(0, 10),
                    recentSales: salesCur.slice(0, 10),
                    totalUnits: totalUnits,
                    invCostValue: invCostValue,
                    invSaleValue: invSaleValue,
                    outOfStock: outOfStock,
                    lowStock: lowStock,
                    stockByBranch: stockByBranch,
                    invByCat: invByCat,
                    invByBrand: invByBrand,
                    transfersCur: transfersCur,
                    damagedCur: damagedCur,
                    damagedUnits: damagedUnits,
                    damagedCost: damagedCost,
                    days: days,
                    salesByDay: salesByDay,
                    purByDay: purByDay,
                };
            }

            _render() {
                if (!this.rootEl) {
                    return;
                }
                this._destroyCharts();
                var st = this.state;
                this.rootEl.setAttribute("data-tab", st.tab);
                this.rootEl.classList.toggle("es-light", st.theme === "light");

                var tabs = [
                    { id: "overview", lbl: "نظرة تنفيذية", icon: "⚡", badge: "Overview" },
                    { id: "sales", lbl: "المبيعات والعملاء", icon: "🛒", badge: "POS & Sales" },
                    { id: "inventory", lbl: "المخزون والحركات", icon: "📦", badge: "Inventory" },
                    { id: "purchases", lbl: "المشتريات والموردون", icon: "🏭", badge: "Purchasing" },
                ];
                var curTab = tabs.find(function (t) { return t.id === st.tab; }) || tabs[0];

                var sidebarHtml = '<aside class="es-sidebar">' +
                    '<div class="es-s-logo">' +
                    '<div class="es-s-logo-mark">⚡</div>' +
                    '<div><div class="es-s-logo-name">معرض الأجهزة</div><div class="es-s-logo-sub">Control Hub · v20</div></div>' +
                    '</div>' +
                    '<div class="es-s-label">محاور الأداء</div>';
                tabs.forEach(function (t) {
                    sidebarHtml += '<div class="es-n-item ' + (t.id === st.tab ? "on" : "") + '" data-tab-target="' + t.id + '">' +
                        '<div class="es-n-icon">' + t.icon + '</div>' +
                        '<span class="es-n-lbl">' + esc(t.lbl) + '</span>' +
                        '</div>';
                });
                sidebarHtml += '<div class="es-s-footer">' +
                    '<div class="es-s-chip live"><span class="es-s-chip-txt">بيانات حية</span><span class="es-live-dot"></span></div>' +
                    '<div class="es-s-chip date"><span class="es-s-chip-txt">' + esc(st.lastSync ? "تحديث " + st.lastSync : "Odoo 20") + '</span></div>' +
                    '</div></aside>';

                var locOptions = '<option value="0">كل الفروع والمخازن</option>';
                if (this.raw && this.raw.locations) {
                    this.raw.locations.forEach(function (l) {
                        locOptions += '<option value="' + l.id + '"' + (st.locationId === l.id ? " selected" : "") + '>' + esc(l.x_name) + '</option>';
                    });
                }

                var periods = [
                    { k: "all", l: "الكل" },
                    { k: "today", l: "اليوم" },
                    { k: "7d", l: "7 أيام" },
                    { k: "30d", l: "30 يوم" },
                    { k: "month", l: "الشهر" },
                    { k: "quarter", l: "3 أشهر" },
                ];
                var periodBtns = periods.map(function (p) {
                    return '<button type="button" class="es-f-btn ' + (st.period === p.k ? "on" : "") + '" data-period="' + p.k + '">' + p.l + '</button>';
                }).join("");

                var topbarHtml = '<header class="es-topbar">' +
                    '<div class="es-tb-left">' +
                    '<div class="es-tb-dot"></div>' +
                    '<div class="es-tb-title">' + esc(curTab.lbl) + '</div>' +
                    '<span class="es-tb-badge">' + esc(curTab.badge) + '</span>' +
                    '</div>' +
                    '<div class="es-filters">' +
                    '<div class="es-pill-group">' + periodBtns + '</div>' +
                    '<select id="es_filter_location" class="es-select">' + locOptions + '</select>' +
                    '<button type="button" class="es-tool-btn" data-tool="refresh" title="تحديث من الخادم">↻ تحديث</button>' +
                    '<button type="button" class="es-tool-btn" data-tool="theme" title="تبديل المظهر">' + (st.theme === "dark" ? "☀ فاتح" : "🌙 داكن") + '</button>' +
                    '<button type="button" class="es-tool-btn" data-tool="print" title="طباعة التقرير">🖨 طباعة</button>' +
                    '</div></header>';

                var bodyHtml = "";
                var metrics = null;
                var warnBadge = "";
                if (!st.loading && !st.error && this.raw) {
                    metrics = this._computeMetrics();
                    if (metrics.mixedCurrencyCount > 0) {
                        warnBadge = '<span class="es-badge b-a">⚠ تم تجاهل ' + metrics.mixedCurrencyCount + ' فاتورة بعملة مختلفة</span>';
                    }
                    if (st.tab === "overview") {
                        bodyHtml = this._renderOverview(metrics);
                    } else if (st.tab === "sales") {
                        bodyHtml = this._renderSales(metrics);
                    } else if (st.tab === "inventory") {
                        bodyHtml = this._renderInventory(metrics);
                    } else {
                        bodyHtml = this._renderPurchases(metrics);
                    }
                } else if (st.loading) {
                    bodyHtml = '<div class="es-loading"><div class="es-spin"></div><div>جاري تحميل المؤشرات الحية من قاعدة البيانات...</div></div>';
                } else if (st.error) {
                    bodyHtml = '<div class="es-loading"><div style="color:var(--es-red);font-weight:700;">' + esc(st.error) + '</div>' +
                        '<button type="button" class="es-tool-btn" data-tool="refresh">إعادة المحاولة</button></div>';
                }

                topbarHtml = topbarHtml.replace('</div><div class="es-filters">', warnBadge + '</div><div class="es-filters">');
                this.rootEl.innerHTML = sidebarHtml + '<div class="es-main">' + topbarHtml + '<div class="es-content">' + bodyHtml + '</div></div>';
                if (metrics) {
                    this._mountCharts(metrics);
                }
            }

            _kpiCard(opts) {
                var domAttr = opts.domain ? " data-domain='" + esc(JSON.stringify(opts.domain)) + "'" : "";
                var actAttr = opts.model ? ' data-act="' + esc(opts.model) + '" data-title="' + esc(opts.title || opts.lbl) + '"' + domAttr : "";
                return '<div class="es-kpi"' + actAttr + '>' +
                    '<div class="es-kpi-lbl">' + esc(opts.lbl) + '</div>' +
                    '<div class="es-kpi-val ' + esc(opts.cls || "") + '">' + esc(opts.val) + '</div>' +
                    '<div class="es-kpi-sub">' + opts.sub + '</div>' +
                    '</div>';
            }

            _renderOverview(m) {
                var profitLbl = m.hasFrozenLines ? "صافي الربح الحقيقي" : "الربح التقديري*";
                var profitTag = m.hasFrozenLines ? "تكلفة ثابتة" : "AVCO";
                var kpis = '<div class="es-kpi-grid">' +
                    this._kpiCard({ lbl: "إجمالي المبيعات", val: fmtMoney(m.totalSales), cls: "c-b", model: "x_es_sale_order", domain: [["x_state", "=", "completed"]], title: "فواتير البيع المكتملة", sub: deltaHtml(m.salesDelta, fmtNum(m.salesCount) + " فاتورة مكتملة") }) +
                    this._kpiCard({ lbl: profitLbl, val: fmtMoney(m.estProfit), cls: m.estProfit >= 0 ? "c-g" : "c-r", model: "x_es_sale_order", domain: [["x_state", "=", "completed"]], title: "المبيعات والأرباح", sub: '<span>هامش ' + m.profitMargin.toFixed(1) + '%</span><span>' + profitTag + '</span>' }) +
                    this._kpiCard({ lbl: "صافي السيولة النقدية", val: fmtMoney(m.netCashFlow), cls: m.netCashFlow >= 0 ? "c-g" : "c-a", model: "x_es_sale_order", domain: [["x_payment_state", "in", ["paid", "partial"]]], title: "المحصّل الفعلي", sub: '<span>محصل ' + fmtMoney(m.totalSalesPaid) + '</span><span>تحصيل ' + m.collectionPct.toFixed(0) + '%</span>' }) +
                    this._kpiCard({ lbl: "مستحقات العملاء", val: fmtMoney(m.totalSalesDue), cls: m.totalSalesDue > 0 ? "c-a" : "c-g", model: "x_es_sale_order", domain: [["x_amount_due", ">", 0], ["x_state", "=", "completed"]], title: "ذمم العملاء المدينة", sub: '<span>' + m.topDebtors.length + ' عميل متأخر</span>' }) +
                    this._kpiCard({ lbl: "قيمة المخزون (AVCO)", val: fmtMoney(m.invCostValue), cls: "c-p", model: "x_es_stock_line", title: "أرصدة المخزون", sub: '<span>' + fmtNum(m.totalUnits) + ' وحدة · ' + m.locCount + ' مواقع</span>' }) +
                    this._kpiCard({ lbl: "مستحقات الموردين", val: fmtMoney(m.totalPurDue), cls: m.totalPurDue > 0 ? "c-rose" : "c-g", model: "x_es_purchase_order", domain: [["x_amount_due", ">", 0], ["x_state", "=", "confirmed"]], title: "ذمم الموردين الدائنة", sub: '<span>الهالك: ' + fmtMoney(m.damagedCost) + '</span>' }) +
                    '</div>';

                var alerts = "";
                if (m.aging.b30_plus.amount > 0) {
                    var cut30 = toOdooUtc(new Date(Date.now() - 30 * 86400000));
                    var dom30 = JSON.stringify([["x_state", "=", "completed"], ["x_amount_due", ">", 0], ["x_date", "<", cut30]]);
                    alerts += '<div class="es-alert-row crit" data-act="x_es_sale_order" data-domain=\'' + esc(dom30) + '\' data-title="ديون عملاء متأخرة أكثر من 30 يوم">' +
                        '<div><strong>⏰ ديون متأخرة (+30 يوم)</strong><div style="font-size:10.5px;color:var(--es-tx2);">' + m.aging.b30_plus.count + ' فاتورة متأخرة تحتاج متابعة عاجلة</div></div>' +
                        '<span class="es-badge b-r">' + fmtMoney(m.aging.b30_plus.amount) + '</span></div>';
                }
                m.outOfStock.slice(0, 3).forEach(function (p) {
                    alerts += '<div class="es-alert-row crit" data-act="x_es_product" data-id="' + p.id + '" data-title="' + esc(p.name) + '">' +
                        '<div><strong>⛔ نافد: ' + esc(p.name) + '</strong><div style="font-size:10.5px;color:var(--es-tx2);">كود: ' + esc(p.code) + '</div></div>' +
                        '<span class="es-badge b-r">0 متاح</span></div>';
                });
                m.lowStock.slice(0, 3).forEach(function (p) {
                    alerts += '<div class="es-alert-row warn" data-act="x_es_product" data-id="' + p.id + '" data-title="' + esc(p.name) + '">' +
                        '<div><strong>⚠ رصيد منخفض: ' + esc(p.name) + '</strong><div style="font-size:10.5px;color:var(--es-tx2);">الحد الأدنى: ' + fmtNum(p.minQty) + '</div></div>' +
                        '<span class="es-badge b-a">' + fmtNum(p.qty) + ' قطعة</span></div>';
                });
                if (m.draftSalesCount > 0) {
                    alerts += '<div class="es-alert-row info" data-act="x_es_sale_order" data-domain="[[\x22x_state\x22,\x22=\x22,\x22draft\x22]]" data-title="مسودات البيع">' +
                        '<div><strong>📝 مسودات فواتير بيع معلّقة</strong></div><span class="es-badge b-b">' + m.draftSalesCount + ' مسودة</span></div>';
                }
                if (m.draftPurchasesCount > 0) {
                    alerts += '<div class="es-alert-row info" data-act="x_es_purchase_order" data-domain="[[\x22x_state\x22,\x22=\x22,\x22draft\x22]]" data-title="مسودات الشراء">' +
                        '<div><strong>📥 فواتير شراء مسودة بانتظار الاستلام</strong></div><span class="es-badge b-a">' + m.draftPurchasesCount + ' فاتورة</span></div>';
                }
                if (!alerts) {
                    alerts = '<div class="es-alert-row info"><div><strong>✅ الوضع مستقر</strong> — لا توجد تنبيهات حرجة حالياً.</div></div>';
                }

                var topProdsRows = m.topProducts.slice(0, 6).map(function (p) {
                    return '<tr data-act="x_es_product" data-id="' + p.id + '" data-title="' + esc(p.name) + '">' +
                        '<td><strong>' + esc(p.name) + '</strong></td>' +
                        '<td style="font-family:var(--es-mono);">' + fmtNum(p.qty) + '</td>' +
                        '<td style="font-family:var(--es-mono);font-weight:700;">' + fmtMoney(p.rev) + '</td>' +
                        '<td class="c-g" style="font-family:var(--es-mono);">' + fmtMoney(p.rev - p.cost) + '</td></tr>';
                }).join("") || '<tr><td colspan="4" style="color:var(--es-tx2);text-align:center;">لا توجد مبيعات في هذه الفترة</td></tr>';

                var cashierRows = m.cashiers.slice(0, 6).map(function (c, i) {
                    return '<tr>' +
                        '<td><span class="es-badge ' + (i === 0 ? "b-g" : "b-b") + '">#' + (i + 1) + '</span> ' + esc(c.name) + '</td>' +
                        '<td style="font-family:var(--es-mono);">' + fmtNum(c.orders) + '</td>' +
                        '<td style="font-family:var(--es-mono);font-weight:700;">' + fmtMoney(c.total) + '</td>' +
                        '<td class="c-g" style="font-family:var(--es-mono);">' + fmtMoney(c.paid) + '</td></tr>';
                }).join("") || '<tr><td colspan="4" style="color:var(--es-tx2);text-align:center;">لا توجد بيانات كاشيرين</td></tr>';

                var footNote = m.hasFrozenLines
                    ? "✓ الأرباح محسوبة بتكلفة الوحدة المحفوظة تلقائياً لحظة إتمام كل فاتورة (تكلفة تاريخية ثابتة). صافي السيولة = المحصّل من المبيعات − المدفوع للموردين."
                    : "* ملحوظة: «الربح التقديري» يُحتسب مقارنة بمتوسط التكلفة الحالي (AVCO) على البطاقة.";

                return '<div class="es-sec">المؤشرات التنفيذية الموحّدة — ' + esc(m.locName) + ' (' + esc(m.bounds.label) + ')</div>' +
                    kpis +
                    '<div class="es-g32">' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">📈 المبيعات مقابل المشتريات (أيام النشاط)</div><div class="es-card-sub">مقارنة يومية</div></div><div class="es-chart-box" id="es_chart_box_exec_trend"><canvas id="es_chart_exec_trend"></canvas></div></div>' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">🏬 حصة الفروع من المبيعات</div><div class="es-card-sub">إجمالي مكتمل</div></div><div class="es-chart-box" id="es_chart_box_exec_branch"><canvas id="es_chart_exec_branch"></canvas></div></div>' +
                    '</div>' +
                    '<div class="es-g3">' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">🚨 تنبيهات إدارية عاجلة</div><div class="es-card-sub">اضغط للفتح</div></div>' + alerts + '</div>' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">🏆 أعلى الأصناف مبيعاً وربحية</div></div><div class="es-tbl-wrap"><table class="es-tbl"><thead><tr><th>المنتج</th><th>الكمية</th><th>المبيعات</th><th>الربح</th></tr></thead><tbody>' + topProdsRows + '</tbody></table></div></div>' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">👤 أداء الكاشيرين والبائعين</div></div><div class="es-tbl-wrap"><table class="es-tbl"><thead><tr><th>الموظف</th><th>الفواتير</th><th>المبيعات</th><th>المحصّل</th></tr></thead><tbody>' + cashierRows + '</tbody></table></div></div>' +
                    '</div>' +
                    '<div class="es-footnote">' + esc(footNote) + '</div>';
            }

            _renderSales(m) {
                var kpis = '<div class="es-kpi-grid">' +
                    this._kpiCard({ lbl: "إجمالي المبيعات", val: fmtMoney(m.totalSales), cls: "c-rose", model: "x_es_sale_order", domain: [["x_state", "=", "completed"]], title: "فواتير البيع المكتملة", sub: deltaHtml(m.salesDelta, m.bounds.label) }) +
                    this._kpiCard({ lbl: "الفواتير المكتملة", val: fmtNum(m.salesCount), cls: "c-b", model: "x_es_sale_order", domain: [["x_state", "=", "completed"]], title: "الفواتير المكتملة", sub: deltaHtml(m.salesCountDelta, m.draftSalesCount + " مسودة معلقة") }) +
                    this._kpiCard({ lbl: "متوسط الفاتورة (AOV)", val: fmtMoney(m.aov), cls: "c-p", model: "x_es_sale_order", domain: [["x_state", "=", "completed"]], title: "فواتير البيع", sub: deltaHtml(m.aovDelta, "متوسط كل فاتورة") }) +
                    this._kpiCard({ lbl: "المحصّل / نسبة التحصيل", val: fmtMoney(m.totalSalesPaid), cls: "c-g", model: "x_es_sale_order", domain: [["x_payment_state", "=", "paid"]], title: "الفواتير المسددة", sub: '<span class="c-g">' + m.collectionPct.toFixed(1) + '% تحصيل</span>' }) +
                    this._kpiCard({ lbl: "الذمم المدينة (المتبقي)", val: fmtMoney(m.totalSalesDue), cls: m.totalSalesDue > 0 ? "c-a" : "c-g", model: "x_es_sale_order", domain: [["x_amount_due", ">", 0], ["x_state", "=", "completed"]], title: "متأخرات العملاء", sub: '<span>' + m.topDebtors.length + ' عميل</span>' }) +
                    this._kpiCard({ lbl: "الفواتير الملغاة", val: fmtNum(m.cancelledCount), cls: m.cancelledCount > 0 ? "c-r" : "c-g", model: "x_es_sale_order", domain: [["x_state", "=", "cancelled"]], title: "الفواتير الملغاة", sub: '<span>رقابة الكاشير</span>' }) +
                    '</div>';

                var nowMs = Date.now();
                var d15 = toOdooUtc(new Date(nowMs - 15 * 86400000));
                var d30 = toOdooUtc(new Date(nowMs - 30 * 86400000));
                var dom0_15 = JSON.stringify([["x_state", "=", "completed"], ["x_amount_due", ">", 0], ["x_date", ">=", d15]]);
                var dom16_30 = JSON.stringify([["x_state", "=", "completed"], ["x_amount_due", ">", 0], ["x_date", "<", d15], ["x_date", ">=", d30]]);
                var dom30_plus = JSON.stringify([["x_state", "=", "completed"], ["x_amount_due", ">", 0], ["x_date", "<", d30]]);

                var agingCard = '<div class="es-card"><div class="es-card-head"><div class="es-card-title">⏳ تقادم ذمم العملاء (Aging)</div><div class="es-card-sub">اضغط لفتح الفواتير</div></div>' +
                    '<div class="es-aging-grid">' +
                    '<div class="es-aging-box ok" data-act="x_es_sale_order" data-domain=\'' + esc(dom0_15) + '\' data-title="مستحقات 0-15 يوم">' +
                    '<div class="es-aging-lbl">0–15 يوم (طبيعي)</div><div class="es-aging-val c-g">' + fmtMoney(m.aging.b0_15.amount) + '</div><div class="es-aging-cnt">' + m.aging.b0_15.count + ' فاتورة</div></div>' +
                    '<div class="es-aging-box warn" data-act="x_es_sale_order" data-domain=\'' + esc(dom16_30) + '\' data-title="مستحقات 16-30 يوم">' +
                    '<div class="es-aging-lbl">16–30 يوم (متابعة)</div><div class="es-aging-val c-a">' + fmtMoney(m.aging.b16_30.amount) + '</div><div class="es-aging-cnt">' + m.aging.b16_30.count + ' فاتورة</div></div>' +
                    '<div class="es-aging-box crit" data-act="x_es_sale_order" data-domain=\'' + esc(dom30_plus) + '\' data-title="مستحقات +30 يوم">' +
                    '<div class="es-aging-lbl">+30 يوم (حرج)</div><div class="es-aging-val c-r">' + fmtMoney(m.aging.b30_plus.amount) + '</div><div class="es-aging-cnt">' + m.aging.b30_plus.count + ' فاتورة</div></div>' +
                    '</div></div>';

                var ph = m.payHealth;
                var phTot = (ph.paid.amount + ph.partial.amount + ph.not_paid.amount) || 1;
                var pPaid = (ph.paid.amount / phTot) * 100;
                var pPart = (ph.partial.amount / phTot) * 100;
                var pUnpaid = (ph.not_paid.amount / phTot) * 100;
                var payHealthCard = '<div class="es-card"><div class="es-card-head"><div class="es-card-title">💳 صحة السداد (مسدد مقابل آجل)</div><div class="es-card-sub">' + fmtNum(m.salesCount) + ' فاتورة</div></div>' +
                    '<div class="es-health-bar">' +
                    '<div class="es-health-seg" style="width:' + pPaid.toFixed(1) + '%;background:var(--es-green);" title="مسدد بالكامل"></div>' +
                    '<div class="es-health-seg" style="width:' + pPart.toFixed(1) + '%;background:var(--es-amber);" title="سداد جزئي"></div>' +
                    '<div class="es-health-seg" style="width:' + pUnpaid.toFixed(1) + '%;background:var(--es-red);" title="آجل / غير مسدد"></div>' +
                    '</div>' +
                    '<div class="es-health-legend">' +
                    '<div class="es-hl-item"><div class="es-hl-top"><span class="es-hl-dot" style="background:var(--es-green);"></span>مسدد (' + pPaid.toFixed(0) + '%)</div><div class="es-hl-val c-g">' + fmtMoney(ph.paid.amount) + '</div><div class="es-aging-cnt">' + ph.paid.count + ' فاتورة</div></div>' +
                    '<div class="es-hl-item"><div class="es-hl-top"><span class="es-hl-dot" style="background:var(--es-amber);"></span>جزئي (' + pPart.toFixed(0) + '%)</div><div class="es-hl-val c-a">' + fmtMoney(ph.partial.amount) + '</div><div class="es-aging-cnt">' + ph.partial.count + ' فاتورة</div></div>' +
                    '<div class="es-hl-item"><div class="es-hl-top"><span class="es-hl-dot" style="background:var(--es-red);"></span>غير مسدد (' + pUnpaid.toFixed(0) + '%)</div><div class="es-hl-val c-r">' + fmtMoney(ph.not_paid.amount) + '</div><div class="es-aging-cnt">' + ph.not_paid.count + ' فاتورة</div></div>' +
                    '</div></div>';

                var debtorRows = m.topDebtors.slice(0, 8).map(function (c) {
                    return '<tr data-act="x_es_partner" data-id="' + c.id + '" data-title="' + esc(c.name) + '">' +
                        '<td><strong>' + esc(c.name) + '</strong></td>' +
                        '<td style="font-family:var(--es-mono);">' + fmtNum(c.count) + '</td>' +
                        '<td style="font-family:var(--es-mono);">' + fmtMoney(c.total) + '</td>' +
                        '<td class="c-r" style="font-family:var(--es-mono);font-weight:700;">' + fmtMoney(c.due) + '</td></tr>';
                }).join("") || '<tr><td colspan="4" style="color:var(--es-tx2);text-align:center;">لا توجد مديونيات عملاء في هذه الفترة</td></tr>';

                var prodRows = m.topProducts.slice(0, 10).map(function (p, i) {
                    var profit = p.rev - p.cost;
                    var margin = p.rev > 0 ? (profit / p.rev) * 100 : 0;
                    return '<tr data-act="x_es_product" data-id="' + p.id + '" data-title="' + esc(p.name) + '">' +
                        '<td>' + (i + 1) + '. <strong>' + esc(p.name) + '</strong></td>' +
                        '<td style="font-family:var(--es-mono);">' + fmtNum(p.qty) + '</td>' +
                        '<td style="font-family:var(--es-mono);font-weight:700;">' + fmtMoney(p.rev) + '</td>' +
                        '<td class="c-g" style="font-family:var(--es-mono);">' + fmtMoney(profit) + ' (' + margin.toFixed(0) + '%)</td></tr>';
                }).join("") || '<tr><td colspan="4" style="color:var(--es-tx2);text-align:center;">لا توجد مبيعات أصناف</td></tr>';

                return '<div class="es-sec">تحليل المبيعات ونقطة البيع والعملاء — ' + esc(m.locName) + '</div>' +
                    kpis +
                    '<div class="es-g2">' + agingCard + payHealthCard + '</div>' +
                    '<div class="es-g2">' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">📊 المبيعات حسب الفئة</div></div><div class="es-chart-box" id="es_chart_box_sales_cat"><canvas id="es_chart_sales_cat"></canvas></div></div>' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">🏷 المبيعات حسب الماركة</div></div><div class="es-chart-box" id="es_chart_box_sales_brand"><canvas id="es_chart_sales_brand"></canvas></div></div>' +
                    '</div>' +
                    '<div class="es-g2">' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">💳 أعلى العملاء المتبقي عليهم سداد</div><div class="es-card-sub">اضغط لفتح العميل</div></div><div class="es-tbl-wrap"><table class="es-tbl"><thead><tr><th>العميل</th><th>فواتير آجلة</th><th>إجمالي</th><th>المتبقي</th></tr></thead><tbody>' + debtorRows + '</tbody></table></div></div>' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">⭐ أكثر 10 منتجات مبيعاً</div></div><div class="es-tbl-wrap"><table class="es-tbl"><thead><tr><th>الصنف</th><th>الكمية</th><th>الإيراد</th><th>صافي الربح</th></tr></thead><tbody>' + prodRows + '</tbody></table></div></div>' +
                    '</div>';
            }

            _renderInventory(m) {
                var potentialProfit = m.invSaleValue - m.invCostValue;
                var kpis = '<div class="es-kpi-grid">' +
                    this._kpiCard({ lbl: "إجمالي الوحدات", val: fmtNum(m.totalUnits), cls: "c-g", model: "x_es_stock_line", title: "أرصدة المخزون", sub: '<span>في ' + m.locCount + ' فروع/مخازن</span>' }) +
                    this._kpiCard({ lbl: "قيمة المخزون بالتكلفة", val: fmtMoney(m.invCostValue), cls: "c-b", model: "x_es_product", title: "المنتجات والأجهزة", sub: '<span>متوسط التكلفة AVCO</span>' }) +
                    this._kpiCard({ lbl: "القيمة البيعية المتوقعة", val: fmtMoney(m.invSaleValue), cls: "c-p", model: "x_es_product", title: "المنتجات والأجهزة", sub: '<span class="c-g">ربح كامن ' + fmtMoney(potentialProfit) + '</span>' }) +
                    this._kpiCard({ lbl: "أصناف نافدة الآن", val: fmtNum(m.outOfStock.length), cls: m.outOfStock.length > 0 ? "c-r" : "c-g", model: "x_es_product", domain: [["x_total_qty", "<=", 0]], title: "الأصناف النافدة", sub: '<span class="c-r">رصيد يساوي صفر</span>' }) +
                    this._kpiCard({ lbl: "تحت حد إعادة الطلب", val: fmtNum(m.lowStock.length), cls: m.lowStock.length > 0 ? "c-a" : "c-g", model: "x_es_product", domain: [["x_total_qty", ">", 0], ["x_is_low_stock", "=", true]], title: "أصناف تحت حد إعادة الطلب", sub: '<span>حسب حد كل صنف</span>' }) +
                    this._kpiCard({ lbl: "خسارة التوالف (AVCO)", val: fmtMoney(m.damagedCost), cls: m.damagedCost > 0 ? "c-r" : "c-g", model: "x_es_damaged_item", title: "التوالف والعيوب", sub: '<span>' + fmtNum(m.damagedUnits) + ' وحدة هالك</span>' }) +
                    '</div>';

                var alertHtml = "";
                m.outOfStock.concat(m.lowStock).slice(0, 9).forEach(function (p) {
                    var denom = Math.max(p.minQty || 3, 2) * 2;
                    var pct = p.qty <= 0 ? 4 : Math.min(100, Math.round((p.qty / denom) * 100));
                    var color = p.qty <= 0 ? "var(--es-red)" : "var(--es-amber)";
                    alertHtml += '<div class="es-stock-row" data-act="x_es_product" data-id="' + p.id + '" data-title="' + esc(p.name) + '">' +
                        '<div class="es-stock-name" title="' + esc(p.name) + '">' + esc(p.name) + '</div>' +
                        '<div class="es-bar-bg"><div class="es-bar-fill" style="width:' + pct + '%;background:' + color + ';"></div></div>' +
                        '<div class="es-stock-val" style="color:' + color + ';">' + (p.qty <= 0 ? "نافد (0)" : fmtNum(p.qty) + " / " + fmtNum(p.minQty)) + '</div>' +
                        '</div>';
                });
                if (!alertHtml) {
                    alertHtml = '<div style="color:var(--es-green);padding:16px 0;text-align:center;font-weight:700;">✅ كل الأصناف فوق حد إعادة الطلب.</div>';
                }

                var reorderRows = m.suggestedPurchases.slice(0, 10).map(function (r) {
                    return '<tr data-act="x_es_product" data-id="' + r.id + '" data-title="' + esc(r.name) + '">' +
                        '<td><strong>' + esc(r.name) + '</strong></td>' +
                        '<td class="' + (r.qty <= 0 ? "c-r" : "c-a") + '" style="font-family:var(--es-mono);font-weight:700;">' + fmtNum(r.qty) + '</td>' +
                        '<td style="font-family:var(--es-mono);">' + fmtNum(r.minQty) + '</td>' +
                        '<td><span class="es-badge b-b">+' + fmtNum(r.reqQty) + '</span></td>' +
                        '<td style="font-family:var(--es-mono);">' + fmtMoney(r.estCost) + '</td></tr>';
                }).join("") || '<tr><td colspan="5" style="color:var(--es-green);text-align:center;font-weight:700;">✅ لا توجد أصناف تحتاج لإعادة شراء حالياً</td></tr>';

                var transferRows = m.transfersCur.slice(0, 8).map(function (t) {
                    var stBadge = t.x_state === "done" ? '<span class="es-badge b-g">منفذ</span>'
                        : (t.x_state === "draft" ? '<span class="es-badge b-a">مسودة</span>' : '<span class="es-badge b-r">ملغي</span>');
                    return '<tr data-act="x_es_stock_transfer" data-id="' + t.id + '" data-title="' + esc(t.x_name) + '">' +
                        '<td style="font-family:var(--es-mono);font-weight:700;">' + esc(t.x_name) + '</td>' +
                        '<td>' + esc(m2oName(t.x_from_location_id)) + ' ← ' + esc(m2oName(t.x_to_location_id)) + '</td>' +
                        '<td>' + stBadge + '</td></tr>';
                }).join("") || '<tr><td colspan="3" style="color:var(--es-tx2);text-align:center;">لا توجد تحويلات مخزنية</td></tr>';

                return '<div class="es-sec">لوحة المخزون وحركة البضاعة — ' + esc(m.locName) + '</div>' +
                    kpis +
                    '<div class="es-g2">' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">🏪 قيمة المخزون بالتكلفة حسب الفرع/المخزن</div></div><div class="es-chart-box" id="es_chart_box_inv_branch"><canvas id="es_chart_inv_branch"></canvas></div></div>' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">📦 توزيع قيمة المخزون حسب الفئة</div></div><div class="es-chart-box" id="es_chart_box_inv_cat"><canvas id="es_chart_inv_cat"></canvas></div></div>' +
                    '</div>' +
                    '<div class="es-g2">' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">🚨 تنبيهات المخزون الحرجة (نافد / تحت الحد)</div><div class="es-card-sub">اضغط لفتح المنتج</div></div>' + alertHtml + '</div>' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">🛒 طلبات الشراء المقترحة</div><div class="es-card-sub">مقارنة بحد إعادة الطلب</div></div><div class="es-tbl-wrap"><table class="es-tbl"><thead><tr><th>الصنف</th><th>المتاح</th><th>الحد</th><th>مقترح</th><th>تكلفة تقديرية</th></tr></thead><tbody>' + reorderRows + '</tbody></table></div></div>' +
                    '</div>' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">🔁 أحدث التحويلات المخزنية</div></div><div class="es-tbl-wrap"><table class="es-tbl"><thead><tr><th>المرجع</th><th>المسار (من ← إلى)</th><th>الحالة</th></tr></thead><tbody>' + transferRows + '</tbody></table></div></div>';
            }

            _renderPurchases(m) {
                var kpis = '<div class="es-kpi-grid">' +
                    this._kpiCard({ lbl: "المشتريات المستلمة", val: fmtMoney(m.totalPurchases), cls: "c-a", model: "x_es_purchase_order", domain: [["x_state", "=", "confirmed"]], title: "فواتير الشراء المؤكدة", sub: deltaHtml(m.purDelta, fmtNum(m.confPurchasesCount) + " فاتورة مستلمة") }) +
                    this._kpiCard({ lbl: "المدفوع للموردين", val: fmtMoney(m.totalPurPaid), cls: "c-g", model: "x_es_purchase_order", domain: [["x_payment_state", "in", ["paid", "partial"]]], title: "مدفوعات الموردين", sub: '<span>نسبة السداد ' + (m.totalPurchases > 0 ? ((m.totalPurPaid / m.totalPurchases) * 100).toFixed(0) : "0") + '%</span>' }) +
                    this._kpiCard({ lbl: "الذمم الدائنة (المتبقي)", val: fmtMoney(m.totalPurDue), cls: m.totalPurDue > 0 ? "c-rose" : "c-g", model: "x_es_purchase_order", domain: [["x_amount_due", ">", 0], ["x_state", "=", "confirmed"]], title: "مستحقات الموردين", sub: '<span>فواتير شراء آجلة</span>' }) +
                    this._kpiCard({ lbl: "مسودات قيد الانتظار", val: fmtNum(m.draftPurchasesCount), cls: m.draftPurchasesCount > 0 ? "c-b" : "c-g", model: "x_es_purchase_order", domain: [["x_state", "=", "draft"]], title: "فواتير شراء مسودة", sub: '<span>لم تُستلم مخزنياً بعد</span>' }) +
                    this._kpiCard({ lbl: "نسبة الشراء للمبيعات", val: m.purchaseToSalesPct.toFixed(1) + "%", cls: m.purchaseToSalesPct > 100 ? "c-a" : "c-g", model: "x_es_purchase_order", title: "المشتريات", sub: '<span>توازن السيولة والمخزون</span>' }) +
                    this._kpiCard({ lbl: "عدد الموردين النشطين", val: fmtNum(m.topVendors.length), cls: "c-p", model: "x_es_partner", domain: [["x_partner_type", "in", ["vendor", "both"]]], title: "الموردون", sub: '<span>وردوا خلال الفترة</span>' }) +
                    '</div>';

                var vendorRows = m.topVendors.slice(0, 8).map(function (v) {
                    return '<tr data-act="x_es_partner" data-id="' + v.id + '" data-title="' + esc(v.name) + '">' +
                        '<td><strong>' + esc(v.name) + '</strong></td>' +
                        '<td style="font-family:var(--es-mono);">' + fmtNum(v.orders) + '</td>' +
                        '<td style="font-family:var(--es-mono);font-weight:700;">' + fmtMoney(v.total) + '</td>' +
                        '<td class="c-r" style="font-family:var(--es-mono);font-weight:700;">' + fmtMoney(v.due) + '</td></tr>';
                }).join("") || '<tr><td colspan="4" style="color:var(--es-tx2);text-align:center;">لا توجد مشتريات في هذه الفترة</td></tr>';

                var poRows = m.recentPurchases.slice(0, 8).map(function (po) {
                    var stBadge = po.x_state === "confirmed" ? '<span class="es-badge b-g">مستلمة</span>'
                        : (po.x_state === "draft" ? '<span class="es-badge b-a">مسودة</span>' : '<span class="es-badge b-r">ملغاة</span>');
                    return '<tr data-act="x_es_purchase_order" data-id="' + po.id + '" data-title="' + esc(po.x_name) + '">' +
                        '<td style="font-family:var(--es-mono);font-weight:700;">' + esc(po.x_name) + '</td>' +
                        '<td>' + esc(m2oName(po.x_vendor_id)) + '</td>' +
                        '<td style="font-family:var(--es-mono);">' + fmtMoney(po.x_total_amount) + '</td>' +
                        '<td>' + stBadge + '</td></tr>';
                }).join("") || '<tr><td colspan="4" style="color:var(--es-tx2);text-align:center;">لا توجد فواتير شراء</td></tr>';

                return '<div class="es-sec">أداء المشتريات والموردين والذمم الدائنة — ' + esc(m.locName) + '</div>' +
                    kpis +
                    '<div class="es-g2">' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">🏭 أكبر الموردين حسب حجم التوريد</div></div><div class="es-chart-box" id="es_chart_box_pur_vendor"><canvas id="es_chart_pur_vendor"></canvas></div></div>' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">🏬 توزيع الاستلامات حسب المخزن/الفرع</div></div><div class="es-chart-box" id="es_chart_box_pur_branch"><canvas id="es_chart_pur_branch"></canvas></div></div>' +
                    '</div>' +
                    '<div class="es-g2">' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">📒 حسابات وأرصدة الموردين</div></div><div class="es-tbl-wrap"><table class="es-tbl"><thead><tr><th>المورد</th><th>فواتير</th><th>إجمالي التوريد</th><th>المتبقي له</th></tr></thead><tbody>' + vendorRows + '</tbody></table></div></div>' +
                    '<div class="es-card"><div class="es-card-head"><div class="es-card-title">🧾 أحدث فواتير الشراء</div></div><div class="es-tbl-wrap"><table class="es-tbl"><thead><tr><th>الفاتورة</th><th>المورد</th><th>الإجمالي</th><th>الحالة</th></tr></thead><tbody>' + poRows + '</tbody></table></div></div>' +
                    '</div>';
            }

            _renderFallbackBars(boxId, labels, values, color) {
                var box = document.getElementById(boxId);
                if (!box) {
                    return;
                }
                var maxVal = Math.max.apply(null, values.concat([1]));
                var html = '<div style="display:flex;flex-direction:column;gap:8px;padding-top:6px;">';
                labels.slice(0, 7).forEach(function (lbl, idx) {
                    var v = Number(values[idx] || 0);
                    var pct = Math.max(4, Math.round((v / maxVal) * 100));
                    html += '<div class="es-stock-row">' +
                        '<div class="es-stock-name">' + esc(lbl) + '</div>' +
                        '<div class="es-bar-bg"><div class="es-bar-fill" style="width:' + pct + '%;background:' + color + ';"></div></div>' +
                        '<div class="es-stock-val">' + fmtMoney(v) + '</div></div>';
                });
                html += '</div>';
                box.innerHTML = html || '<div style="color:var(--es-tx2);text-align:center;padding-top:60px;">لا توجد بيانات</div>';
            }

            _mountCharts(m) {
                var isLight = this.state.theme === "light";
                var txColor = isLight ? "#4B5565" : "#8B90A8";
                var gridColor = isLight ? "rgba(15,23,42,0.08)" : "rgba(255,255,255,0.06)";
                var palette = ["#4F8EFF", "#00C98D", "#FF5C8A", "#FFB547", "#A87CFF", "#00D4E8", "#FB7185", "#34D399"];
                var ChartCls = window.Chart;
                var self = this;

                function makeChart(canvasId, boxId, cfg, fallbackColor) {
                    var canvas = document.getElementById(canvasId);
                    if (!ChartCls || !canvas) {
                        var labels = (cfg.data && cfg.data.labels) || [];
                        var ds = (cfg.data && cfg.data.datasets && cfg.data.datasets[0]) || { data: [] };
                        self._renderFallbackBars(boxId, labels, ds.data || [], fallbackColor || "#4F8EFF");
                        return;
                    }
                    self.charts.push(new ChartCls(canvas.getContext("2d"), cfg));
                }

                var baseScales = {
                    x: { ticks: { color: txColor, font: { size: 10 } }, grid: { color: gridColor } },
                    y: { ticks: { color: txColor, font: { size: 10 } }, grid: { color: gridColor } },
                };

                if (this.state.tab === "overview") {
                    var sDay = m.days.map(function (d) { return m.salesByDay[d] || 0; });
                    var pDay = m.days.map(function (d) { return m.purByDay[d] || 0; });
                    makeChart("es_chart_exec_trend", "es_chart_box_exec_trend", {
                        type: "bar",
                        data: {
                            labels: m.days.map(function (d) { return d.slice(5); }),
                            datasets: [
                                { label: "المبيعات", data: sDay, backgroundColor: "rgba(79,142,255,0.8)", borderRadius: 5 },
                                { label: "المشتريات", data: pDay, backgroundColor: "rgba(255,181,71,0.75)", borderRadius: 5 },
                            ],
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: { legend: { labels: { color: txColor, font: { size: 11 } } } },
                            scales: baseScales,
                        },
                    }, "#4F8EFF");

                    var bKeys = Object.keys(m.salesByBranch);
                    makeChart("es_chart_exec_branch", "es_chart_box_exec_branch", {
                        type: "doughnut",
                        data: {
                            labels: bKeys,
                            datasets: [{ data: bKeys.map(function (k) { return m.salesByBranch[k]; }), backgroundColor: palette, borderWidth: 0 }],
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            cutout: "62%",
                            plugins: { legend: { position: "bottom", labels: { color: txColor, font: { size: 10 }, boxWidth: 10 } } },
                        },
                    }, "#00C98D");
                } else if (this.state.tab === "sales") {
                    var cEntries = Object.entries(m.catSalesAgg).sort(function (a, b) { return b[1] - a[1]; }).slice(0, 8);
                    makeChart("es_chart_sales_cat", "es_chart_box_sales_cat", {
                        type: "bar",
                        data: {
                            labels: cEntries.map(function (e) { return e[0]; }),
                            datasets: [{ label: "المبيعات", data: cEntries.map(function (e) { return e[1]; }), backgroundColor: "rgba(255,92,138,0.8)", borderRadius: 5 }],
                        },
                        options: {
                            indexAxis: "y",
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: { legend: { display: false } },
                            scales: baseScales,
                        },
                    }, "#FF5C8A");

                    var brEntries = Object.entries(m.brandSalesAgg).sort(function (a, b) { return b[1] - a[1]; }).slice(0, 8);
                    makeChart("es_chart_sales_brand", "es_chart_box_sales_brand", {
                        type: "doughnut",
                        data: {
                            labels: brEntries.map(function (e) { return e[0]; }),
                            datasets: [{ data: brEntries.map(function (e) { return e[1]; }), backgroundColor: palette, borderWidth: 0 }],
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            cutout: "60%",
                            plugins: { legend: { position: "bottom", labels: { color: txColor, font: { size: 10 }, boxWidth: 10 } } },
                        },
                    }, "#A87CFF");
                } else if (this.state.tab === "inventory") {
                    var sbList = Object.values(m.stockByBranch).sort(function (a, b) { return b.costVal - a.costVal; });
                    makeChart("es_chart_inv_branch", "es_chart_box_inv_branch", {
                        type: "bar",
                        data: {
                            labels: sbList.map(function (b) { return b.name; }),
                            datasets: [{ label: "قيمة التكلفة", data: sbList.map(function (b) { return Math.round(b.costVal); }), backgroundColor: "rgba(0,201,141,0.82)", borderRadius: 5 }],
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: { legend: { display: false } },
                            scales: baseScales,
                        },
                    }, "#00C98D");

                    var icEntries = Object.entries(m.invByCat).sort(function (a, b) { return b[1] - a[1]; }).slice(0, 8);
                    makeChart("es_chart_inv_cat", "es_chart_box_inv_cat", {
                        type: "doughnut",
                        data: {
                            labels: icEntries.map(function (e) { return e[0]; }),
                            datasets: [{ data: icEntries.map(function (e) { return Math.round(e[1]); }), backgroundColor: palette, borderWidth: 0 }],
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            cutout: "60%",
                            plugins: { legend: { position: "bottom", labels: { color: txColor, font: { size: 10 }, boxWidth: 10 } } },
                        },
                    }, "#4F8EFF");
                } else if (this.state.tab === "purchases") {
                    var vTop = m.topVendors.slice(0, 8);
                    makeChart("es_chart_pur_vendor", "es_chart_box_pur_vendor", {
                        type: "bar",
                        data: {
                            labels: vTop.map(function (v) { return v.name; }),
                            datasets: [{ label: "المشتريات", data: vTop.map(function (v) { return v.total; }), backgroundColor: "rgba(255,181,71,0.82)", borderRadius: 5 }],
                        },
                        options: {
                            indexAxis: "y",
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: { legend: { display: false } },
                            scales: baseScales,
                        },
                    }, "#FFB547");

                    var pbKeys = Object.keys(m.purByBranch);
                    makeChart("es_chart_pur_branch", "es_chart_box_pur_branch", {
                        type: "doughnut",
                        data: {
                            labels: pbKeys,
                            datasets: [{ data: pbKeys.map(function (k) { return m.purByBranch[k]; }), backgroundColor: palette, borderWidth: 0 }],
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            cutout: "60%",
                            plugins: { legend: { position: "bottom", labels: { color: txColor, font: { size: 10 }, boxWidth: 10 } } },
                        },
                    }, "#FFB547");
                }
            }
        }

        if (!registry.category("actions").contains("x_es_executive_dashboard")) {
            registry.category("actions").add("x_es_executive_dashboard", ExecutiveDashboardAction);
        }
    }

    try {
        bootRegistration();
    } catch (_err) {
        // Never interrupt Odoo web client boot
    }
})();
"""
