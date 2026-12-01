#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Electrical Shop Demo Data Seeder for Odoo 20 Enterprise
=======================================================
1. Safely wipes ALL existing `x_es_*` transactional and master data on the target
   Odoo 20 database (temporarily disabling guard automations, unlinking in strict
   dependency order, resetting sequences to 1, and re-enabling all guards).
2. Populates realistic Arabic data across ALL modules (Locations, Partners,
   24 Products with bespoke 400x400 studio PNG images, Purchases with real AVCO
   and payments, Internal Transfers, POS Sales with full/partial/unpaid/cancelled/draft
   states, and Damaged Items with damage photos) by invoking the actual Odoo 20
   server actions and automations.
"""

from __future__ import annotations

import argparse
import base64
import io
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

import deploy_electrical_shop_rpc as deployer_mod


# ---------------------------------------------------------------------------
# Studio-Grade 400x400 Appliance Image Renderer (Pillow)
# ---------------------------------------------------------------------------

def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _hex_to_rgb(hx: str) -> Tuple[int, int, int]:
    hx = hx.lstrip("#")
    return tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _gradient_bg(size: int, top_hex: str, bot_hex: str) -> Image.Image:
    c1 = _hex_to_rgb(top_hex)
    c2 = _hex_to_rgb(bot_hex)
    img = Image.new("RGB", (size, size))
    draw = ImageDraw.Draw(img)
    for y in range(size):
        t = y / max(1, size - 1)
        r = int(c1[0] * (1 - t) + c2[0] * t)
        g = int(c1[1] * (1 - t) + c2[1] * t)
        b = int(c1[2] * (1 - t) + c2[2] * t)
        draw.line([(0, y), (size, y)], fill=(r, g, b))
    return img


def render_product_png(kind: str, brand: str, accent_hex: str, model_tag: str, damaged: bool = False) -> str:
    """Render a crisp 400x400 studio product image and return base64-encoded PNG."""
    size = 400
    img = _gradient_bg(size, "#F8FAFC", "#E2E8F0").convert("RGBA")
    draw = ImageDraw.Draw(img)
    accent = _hex_to_rgb(accent_hex) + (255,)
    dark = (30, 41, 59, 255)
    slate = (100, 116, 139, 255)
    light_metal = (241, 245, 249, 255)
    mid_metal = (203, 213, 225, 255)
    white = (255, 255, 255, 255)

    # Subtle studio floor shadow
    draw.ellipse([75, 315, 325, 348], fill=(148, 163, 184, 90))

    # Draw appliance silhouette by kind
    if kind == "ac":
        draw.rounded_rectangle([55, 115, 345, 215], radius=18, fill=white, outline=dark, width=4)
        draw.rounded_rectangle([72, 182, 328, 202], radius=5, fill=dark)
        draw.line([80, 192, 320, 192], fill=slate, width=3)
        draw.rounded_rectangle([270, 132, 324, 156], radius=6, fill=dark)
        draw.text((280, 136), "22°", fill=(56, 189, 248, 255), font=_load_font(15, bold=True))
        # Cool air waves
        for x in (110, 175, 240, 295):
            draw.arc([x, 225, x + 28, 265], start=20, end=160, fill=accent, width=4)
    elif kind == "fridge":
        draw.rounded_rectangle([120, 62, 280, 322], radius=14, fill=light_metal, outline=dark, width=4)
        draw.line([120, 152, 280, 152], fill=dark, width=4)
        draw.rounded_rectangle([136, 92, 144, 138], radius=3, fill=slate)
        draw.rounded_rectangle([136, 172, 144, 245], radius=3, fill=slate)
        draw.rounded_rectangle([222, 170, 260, 205], radius=6, fill=dark)
        draw.rectangle([232, 180, 250, 198], fill=(56, 189, 248, 255))
    elif kind == "freezer":
        draw.rounded_rectangle([118, 70, 282, 322], radius=12, fill=white, outline=dark, width=4)
        for y in range(106, 305, 32):
            draw.line([124, y, 276, y], fill=mid_metal, width=2)
        draw.rounded_rectangle([132, 85, 142, 280], radius=4, fill=accent)
        draw.rounded_rectangle([226, 82, 266, 100], radius=4, fill=dark)
    elif kind == "washer_front":
        draw.rounded_rectangle([105, 80, 295, 318], radius=14, fill=white, outline=dark, width=4)
        draw.line([105, 130, 295, 130], fill=mid_metal, width=3)
        draw.rounded_rectangle([120, 94, 165, 118], radius=4, fill=light_metal, outline=slate, width=2)
        draw.ellipse([186, 93, 214, 121], fill=dark, outline=accent, width=3)
        draw.rounded_rectangle([232, 95, 280, 118], radius=4, fill=dark)
        draw.ellipse([136, 152, 264, 280], fill=(30, 58, 138, 220), outline=mid_metal, width=8)
        draw.arc([152, 168, 248, 264], start=200, end=330, fill=(147, 197, 253, 200), width=5)
    elif kind == "washer_top":
        draw.rounded_rectangle([108, 84, 292, 318], radius=14, fill=white, outline=dark, width=4)
        draw.rounded_rectangle([116, 92, 284, 134], radius=8, fill=dark)
        draw.ellipse([134, 102, 156, 124], fill=accent)
        draw.rounded_rectangle([176, 104, 266, 122], radius=4, fill=(56, 189, 248, 255))
        draw.rounded_rectangle([132, 152, 268, 228], radius=10, fill=light_metal, outline=slate, width=3)
    elif kind == "tv":
        draw.rounded_rectangle([55, 95, 345, 265], radius=10, fill=dark, outline=(15, 23, 42, 255), width=4)
        draw.rectangle([67, 107, 333, 250], fill=(17, 24, 39, 255))
        # Colorful 4K screen gradient motif
        draw.polygon([(67, 250), (175, 130), (260, 205), (333, 115), (333, 250)], fill=accent)
        draw.polygon([(67, 250), (140, 175), (235, 250)], fill=(56, 189, 248, 220))
        draw.rectangle([186, 265, 214, 302], fill=dark)
        draw.rounded_rectangle([135, 298, 265, 314], radius=6, fill=dark)
    elif kind == "microwave":
        draw.rounded_rectangle([75, 122, 325, 275], radius=12, fill=dark, outline=(15, 23, 42, 255), width=4)
        draw.rounded_rectangle([92, 140, 248, 256], radius=6, fill=(51, 65, 85, 255), outline=mid_metal, width=3)
        draw.line([110, 236, 230, 236], fill=white, width=4)
        draw.rounded_rectangle([262, 142, 308, 176], radius=4, fill=(16, 185, 129, 255))
        for y in (192, 212, 232):
            draw.ellipse([274, y, 294, y + 14], fill=mid_metal)
    elif kind == "air_fryer":
        draw.rounded_rectangle([128, 92, 272, 306], radius=36, fill=dark, outline=(15, 23, 42, 255), width=4)
        draw.rounded_rectangle([156, 108, 244, 144], radius=8, fill=(30, 58, 138, 255))
        draw.text((178, 117), "200°C", fill=white, font=_load_font(15, bold=True))
        draw.line([134, 210, 266, 210], fill=accent, width=4)
        draw.rounded_rectangle([188, 222, 212, 282], radius=8, fill=mid_metal, outline=dark, width=2)
    elif kind == "blender":
        draw.polygon([(145, 95), (255, 95), (235, 215), (165, 215)], fill=(224, 242, 254, 210), outline=dark, width=4)
        draw.rounded_rectangle([140, 82, 260, 98], radius=5, fill=dark)
        draw.arc([230, 112, 278, 190], start=-80, end=80, fill=dark, width=6)
        draw.rounded_rectangle([145, 215, 255, 310], radius=16, fill=accent, outline=dark, width=4)
        draw.ellipse([184, 244, 216, 276], fill=white, outline=dark, width=3)
    elif kind == "kettle":
        draw.polygon([(135, 125), (245, 125), (262, 288), (118, 288)], fill=light_metal, outline=dark, width=4)
        draw.polygon([(135, 125), (105, 142), (130, 165)], fill=light_metal, outline=dark, width=4)
        draw.arc([232, 142, 288, 255], start=-85, end=85, fill=dark, width=10)
        draw.rounded_rectangle([114, 288, 266, 308], radius=6, fill=dark)
        draw.rectangle([178, 152, 198, 255], fill=(56, 189, 248, 180), outline=dark, width=2)
    elif kind == "fan":
        draw.ellipse([122, 74, 278, 230], fill=(248, 250, 252, 180), outline=dark, width=4)
        for ang in (0, 120, 240):
            draw.pieslice([138, 90, 262, 214], start=ang, end=ang + 52, fill=accent)
        draw.ellipse([182, 134, 218, 170], fill=dark)
        draw.rectangle([192, 230, 208, 304], fill=dark)
        draw.rounded_rectangle([142, 298, 258, 320], radius=10, fill=dark)
    elif kind == "heater":
        draw.rounded_rectangle([128, 72, 272, 298], radius=24, fill=white, outline=dark, width=4)
        draw.ellipse([174, 216, 226, 268], fill=dark, outline=accent, width=4)
        draw.text((186, 233), "65°", fill=(248, 113, 113, 255), font=_load_font(15, bold=True))
        draw.rectangle([168, 298, 180, 322], fill=(59, 130, 246, 255))
        draw.rectangle([220, 298, 232, 322], fill=(239, 68, 68, 255))
    elif kind == "dispenser":
        draw.rounded_rectangle([136, 78, 264, 318], radius=12, fill=white, outline=dark, width=4)
        draw.rounded_rectangle([156, 60, 244, 82], radius=6, fill=(147, 197, 253, 255), outline=dark, width=3)
        draw.rounded_rectangle([150, 122, 250, 192], radius=6, fill=light_metal, outline=mid_metal, width=2)
        for idx, col in enumerate(((239, 68, 68, 255), (148, 163, 184, 255), (59, 130, 246, 255))):
            draw.rectangle([164 + idx * 28, 132, 180 + idx * 28, 152], fill=col)
        draw.rounded_rectangle([152, 210, 248, 302], radius=6, fill=mid_metal, outline=slate, width=2)
    elif kind == "vacuum":
        draw.rounded_rectangle([108, 180, 275, 298], radius=45, fill=accent, outline=dark, width=4)
        draw.ellipse([215, 238, 285, 308], fill=dark, outline=mid_metal, width=5)
        draw.ellipse([110, 246, 164, 300], fill=dark, outline=mid_metal, width=4)
        draw.arc([165, 92, 310, 220], start=180, end=20, fill=dark, width=8)
        draw.line([295, 135, 325, 295], fill=slate, width=7)
        draw.rounded_rectangle([295, 290, 355, 312], radius=6, fill=dark)
    elif kind == "iron":
        draw.polygon([(95, 258), (305, 258), (275, 200), (140, 200)], fill=white, outline=dark, width=4)
        draw.line([95, 258, 305, 258], fill=mid_metal, width=8)
        draw.arc([135, 150, 275, 225], start=180, end=0, fill=accent, width=16)
        draw.polygon([(262, 212), (305, 258), (255, 258)], fill=accent)
    elif kind == "cable":
        for r, col in ((105, accent), (82, dark), (58, accent), (36, white)):
            draw.ellipse([200 - r, 192 - r, 200 + r, 192 + r], fill=col, outline=dark, width=3)
        draw.ellipse([178, 170, 222, 214], fill=(226, 232, 240, 255), outline=dark, width=3)
        draw.line([285, 242, 332, 278], fill=(180, 83, 9, 255), width=9)
    elif kind == "breaker":
        draw.rounded_rectangle([140, 84, 260, 306], radius=10, fill=white, outline=dark, width=4)
        draw.rounded_rectangle([162, 160, 238, 225], radius=6, fill=dark)
        draw.rounded_rectangle([175, 174, 225, 205], radius=5, fill=accent)
        draw.ellipse([186, 110, 214, 138], fill=light_metal, outline=dark, width=3)
        draw.ellipse([186, 252, 214, 280], fill=light_metal, outline=dark, width=3)
        draw.text((178, 228), "32A", fill=(16, 185, 129, 255), font=_load_font(16, bold=True))
    elif kind == "floodlight":
        draw.rounded_rectangle([92, 108, 308, 262], radius=14, fill=dark, outline=(15, 23, 42, 255), width=4)
        draw.rounded_rectangle([112, 126, 288, 244], radius=8, fill=(254, 249, 195, 255), outline=mid_metal, width=3)
        for gx in range(132, 275, 28):
            for gy in range(145, 235, 28):
                draw.ellipse([gx, gy, gx + 12, gy + 12], fill=(250, 204, 21, 255))
        draw.line([125, 262, 145, 308], fill=dark, width=8)
        draw.line([275, 262, 255, 308], fill=dark, width=8)
        draw.line([135, 308, 265, 308], fill=dark, width=8)

    # Top brand badge & bottom model tag
    draw.rounded_rectangle([24, 20, 178, 56], radius=18, fill=accent)
    draw.text((38, 28), brand.upper()[:14], fill=white, font=_load_font(17, bold=True))

    draw.rounded_rectangle([24, 344, 376, 380], radius=14, fill=dark)
    draw.text((40, 353), model_tag[:34], fill=white, font=_load_font(15, bold=True))

    if damaged:
        # Realistic inspection crack + red "DEFECTIVE / DAMAGED" stamp
        draw.line([(95, 95), (165, 165), (142, 215), (225, 285)], fill=(220, 38, 38, 235), width=6)
        draw.line([(165, 165), (235, 142)], fill=(220, 38, 38, 235), width=4)
        draw.rounded_rectangle([65, 168, 335, 224], radius=10, fill=(220, 38, 38, 220), outline=white, width=3)
        draw.text((104, 184), "DAMAGED / DEFECT", fill=white, font=_load_font(20, bold=True))

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


# ---------------------------------------------------------------------------
# Catalog & Workflow Definitions
# ---------------------------------------------------------------------------

PRODUCTS_CATALOG: List[Dict[str, Any]] = [
    # key, name, barcode, brand, category, sale_price, cost_price, priority, img_kind, accent, tag, note
    {"key": "p01", "name": "تكييف شارب انفرتر 1.5 حصان بارد ساخن", "barcode": "6221001001011", "brand": "Sharp", "category": "تكييفات", "sale_price": 28500.0, "cost_price": 24000.0, "priority": "1", "kind": "ac", "accent": "#0284C7", "tag": "SHARP INVERTER 1.5HP", "note": "تكييف سبليت انفرتر موفر للطاقة بضمان 5 سنوات من العربي"},
    {"key": "p02", "name": "تكييف كاريير أوبتيماكس 2.25 حصان", "barcode": "6221001001028", "brand": "Carrier", "category": "تكييفات", "sale_price": 39500.0, "cost_price": 34000.0, "priority": "1", "kind": "ac", "accent": "#0369A1", "tag": "CARRIER OPTIMAX 2.25HP", "note": "تبريد فائق السرعة مع خاصية البلازما جرين"},
    {"key": "p03", "name": "تكييف تورنيدو 3 حصان ديجيتال", "barcode": "6221001001035", "brand": "Tornado", "category": "تكييفات", "sale_price": 42000.0, "cost_price": 36500.0, "priority": "0", "kind": "ac", "accent": "#2563EB", "tag": "TORNADO 3.0HP DIGITAL", "note": "مناسب للمساحات الكبيرة حتى 28 متر مربع"},
    {"key": "p04", "name": "ثلاجة شارب ديجيتال 450 لتر نوفروست", "barcode": "6221002002018", "brand": "Sharp", "category": "ثلاجات وديب فريزر", "sale_price": 31000.0, "cost_price": 26500.0, "priority": "1", "kind": "fridge", "accent": "#0D9488", "tag": "SHARP NO-FROST 450L", "note": "أرفف زجاجية مقاومة للكسر وتكنولوجيا البلازما كلاستر"},
    {"key": "p05", "name": "ثلاجة إل جي دور إن دور 520 لتر", "barcode": "6221002002025", "brand": "LG", "category": "ثلاجات وديب فريزر", "sale_price": 44500.0, "cost_price": 36000.0, "priority": "1", "kind": "fridge", "accent": "#BE123C", "tag": "LG DOOR-IN-DOOR 520L", "note": "كمبريسور انفرتر خطي بضمان 10 سنوات"},
    {"key": "p06", "name": "ديب فريزر فريش 7 درج نوفروست", "barcode": "6221002002032", "brand": "Fresh", "category": "ثلاجات وديب فريزر", "sale_price": 24800.0, "cost_price": 21000.0, "priority": "0", "kind": "freezer", "accent": "#1D4ED8", "tag": "FRESH 7 DRAWER FREEZER", "note": "خاصية التجميد السريع وشاشة تحكم رقمية"},
    {"key": "p07", "name": "غسالة ملابس إل جي أوتوماتيك 9 كيلو بالبخار", "barcode": "6221003003015", "brand": "LG", "category": "غسالات", "sale_price": 27900.0, "cost_price": 22000.0, "priority": "1", "kind": "washer_front", "accent": "#BE123C", "tag": "LG STEAM 9KG FRONT", "note": "تنظيف بالبخار وحماية من التجاعيد وموتور ديركت درايف"},
    {"key": "p08", "name": "غسالة توشيبا فوق أوتوماتيك 10 كيلو", "barcode": "6221003003022", "brand": "Toshiba", "category": "غسالات", "sale_price": 17500.0, "cost_price": 14800.0, "priority": "0", "kind": "washer_top", "accent": "#DC2626", "tag": "TOSHIBA 10KG TOP-LOAD", "note": "تعمل بالمسحوق العادي ومزودة بطلمبة صرف"},
    {"key": "p09", "name": "شاشة إل جي سمارت 55 بوصة 4K UHD", "barcode": "6221004004012", "brand": "LG", "category": "شاشات وتلفزيونات", "sale_price": 24500.0, "cost_price": 19500.0, "priority": "1", "kind": "tv", "accent": "#BE123C", "tag": "LG 55 INCH 4K WEBOS", "note": "نظام webOS مع ريموت ماجيك ومدخلين HDMI وUSB"},
    {"key": "p10", "name": "شاشة تورنيدو سمارت 43 بوصة FHD", "barcode": "6221004004029", "brand": "Tornado", "category": "شاشات وتلفزيونات", "sale_price": 13200.0, "cost_price": 10800.0, "priority": "0", "kind": "tv", "accent": "#2563EB", "tag": "TORNADO 43 INCH FHD", "note": "ريسيفر داخلي مدمج ودقة عالية"},
    {"key": "p11", "name": "ميكروويف شارب 25 لتر بالشواية ديجيتال", "barcode": "6221005005019", "brand": "Sharp", "category": "أجهزة المطبخ", "sale_price": 6950.0, "cost_price": 5600.0, "priority": "0", "kind": "microwave", "accent": "#0F766E", "tag": "SHARP 25L GRILL 900W", "note": "قدرة 900 وات مع 8 برامج طهي جاهزة"},
    {"key": "p12", "name": "قلاية هوائية فيليبس XXL ديجيتال 7.2 لتر", "barcode": "6221005005026", "brand": "Philips", "category": "أجهزة المطبخ", "sale_price": 8900.0, "cost_price": 7300.0, "priority": "1", "kind": "air_fryer", "accent": "#4338CA", "tag": "PHILIPS XXL 7.2L", "note": "تقنية Rapid Air لطهي صحي بنسبة دهون أقل 90%"},
    {"key": "p13", "name": "خلاط مولينكس فرنساوي 800 وات بالمطحنة", "barcode": "6221005005033", "brand": "Moulinex", "category": "أجهزة المطبخ", "sale_price": 2650.0, "cost_price": 2050.0, "priority": "0", "kind": "blender", "accent": "#EA580C", "tag": "MOULINEX 800W DUO", "note": "دورق 2 لتر مع مطحنتين للتوابل والمكسرات"},
    {"key": "p14", "name": "كاتل مياه كهربائي تورنيدو ستانلس 1.7 لتر", "barcode": "6221005005040", "brand": "Tornado", "category": "أجهزة المطبخ", "sale_price": 980.0, "cost_price": 740.0, "priority": "0", "kind": "kettle", "accent": "#0284C7", "tag": "TORNADO KETTLE 1.7L", "note": "هيكل ستانلس ستيل وفصل تلقائي عند الغليان"},
    {"key": "p15", "name": "مروحة ستاند توشيبا 18 بوصة بالريموت", "barcode": "6221006006016", "brand": "Toshiba", "category": "مراوح وسخانات ومبردات", "sale_price": 2950.0, "cost_price": 2350.0, "priority": "1", "kind": "fan", "accent": "#DC2626", "tag": "TOSHIBA STAND 18 INCH", "note": "3 سرعات ومؤقت زمني حتى 8 ساعات"},
    {"key": "p16", "name": "مروحة سقف فريش 56 بوصة 3 ريشة", "barcode": "6221006006023", "brand": "Fresh", "category": "مراوح وسخانات ومبردات", "sale_price": 1950.0, "cost_price": 1520.0, "priority": "0", "kind": "fan", "accent": "#1D4ED8", "tag": "FRESH CEILING 56 INCH", "note": "ريش معدنية متوازنة وأداء هادئ"},
    {"key": "p17", "name": "سخان مياه كهربائي أريستون 50 لتر ديجيتال", "barcode": "6221006006030", "brand": "Ariston", "category": "مراوح وسخانات ومبردات", "sale_price": 6200.0, "cost_price": 5000.0, "priority": "0", "kind": "heater", "accent": "#B91C1C", "tag": "ARISTON BLU ECO 50L", "note": "حلة مطلية بالتيتانيوم وموفر للطاقة"},
    {"key": "p18", "name": "مبرد مياه فريش 3 حنفية بثلاجة سفلية", "barcode": "6221006006047", "brand": "Fresh", "category": "مراوح وسخانات ومبردات", "sale_price": 7400.0, "cost_price": 6100.0, "priority": "0", "kind": "dispenser", "accent": "#0369A1", "tag": "FRESH 3-TAP DISPENSER", "note": "بارد وساخن وعادي مع قفل أمان للأطفال"},
    {"key": "p19", "name": "مكنسة كهربائية باناسونيك 2000 وات ياباني", "barcode": "6221007007013", "brand": "Panasonic", "category": "أجهزة منزلية صغيرة", "sale_price": 6800.0, "cost_price": 5500.0, "priority": "1", "kind": "vacuum", "accent": "#1E40AF", "tag": "PANASONIC 2000W JAPAN", "note": "سعة كيس أتربة 6 لتر وفلتر مضاد للبكتيريا"},
    {"key": "p20", "name": "مكواة بخار فيليبس 2600 وات قاعدة سيراميك", "barcode": "6221007007020", "brand": "Philips", "category": "أجهزة منزلية صغيرة", "sale_price": 2450.0, "cost_price": 1900.0, "priority": "0", "kind": "iron", "accent": "#6D28D9", "tag": "PHILIPS STEAM 2600W", "note": "دفع بخار مستمر 45 جم/دقيقة وخاصية منع التنقيط"},
    {"key": "p21", "name": "لفة سلك نحاس السويدي 3 مم × 100 متر", "barcode": "6221008008010", "brand": "El Sewedy", "category": "كابلات وإضاءة وقواطع", "sale_price": 3250.0, "cost_price": 2700.0, "priority": "1", "kind": "cable", "accent": "#D97706", "tag": "ELSEWEDY 3MM 100M", "note": "نحاس نقي 100% معتمد للتأسيس الكهربائي"},
    {"key": "p22", "name": "لفة كابل نحاس السويدي 6 مم × 100 متر", "barcode": "6221008008027", "brand": "El Sewedy", "category": "كابلات وإضاءة وقواطع", "sale_price": 6100.0, "cost_price": 5150.0, "priority": "0", "kind": "cable", "accent": "#B45309", "tag": "ELSEWEDY 6MM 100M", "note": "كابل تغذية رئيسي للتكييفات والأحمال العالية"},
    {"key": "p23", "name": "قاطع كهربائي أوتوماتيك شنايدر 32 أمبير", "barcode": "6221008008034", "brand": "Schneider", "category": "كابلات وإضاءة وقواطع", "sale_price": 320.0, "cost_price": 245.0, "priority": "0", "kind": "breaker", "accent": "#15803D", "tag": "SCHNEIDER MCB 32A", "note": "مفتاح فصل أوتوماتيك لحماية الدوائر الكهربائية"},
    {"key": "p24", "name": "كشاف ليد فينوس 100 وات خارجي مقاوم للماء", "barcode": "6221008008041", "brand": "Venus", "category": "كابلات وإضاءة وقواطع", "sale_price": 590.0, "cost_price": 430.0, "priority": "0", "kind": "floodlight", "accent": "#CA8A04", "tag": "VENUS LED 100W IP66", "note": "إضاءة بيضاء 6500K مقاوم للأمطار والأتربة"},
]


# ---------------------------------------------------------------------------
# Seeder Implementation
# ---------------------------------------------------------------------------

class ElectricalShopSeeder:
    def __init__(self, client: deployer_mod.OdooClient, logger=print):
        self.client = client
        self.log = logger
        self._action_cache: Dict[str, int] = {}

    def _run_server_action(self, action_name: str, model_name: str, rec_id: int) -> Any:
        if action_name not in self._action_cache:
            ids = self.client.search(
                "ir.actions.server",
                [["name", "=", action_name], ["usage", "=", "ir_actions_server"]],
                limit=1,
            )
            if not ids:
                ids = self.client.search("ir.actions.server", [["name", "=", action_name]], limit=1)
            if not ids:
                raise RuntimeError(f"Server action not found: {action_name}")
            self._action_cache[action_name] = int(ids[0])
        aid = self._action_cache[action_name]
        return self.client._execute_kw(
            "ir.actions.server",
            "run",
            [[aid]],
            {"context": {"active_model": model_name, "active_id": rec_id, "active_ids": [rec_id]}},
        )

    def wipe_all_data(self) -> Dict[str, int]:
        """Safely delete all x_es_* records and reset sequences to 1."""
        self.log("[0/7] Wiping existing Electrical Shop data...")
        guard_ids = self.client.search(
            "base.automation",
            [
                "|",
                ["name", "like", "[ES] Guard"],
                ["name", "like", "[ES] Validate"],
                ["active", "=", True],
            ],
        )
        if guard_ids:
            self.client.write("base.automation", guard_ids, {"active": False})

        wiped: Dict[str, int] = {}
        try:
            for order_model in ("x_es_sale_order", "x_es_purchase_order"):
                oids = self.client.search(order_model, [])
                if oids:
                    self.client.write(order_model, oids, {"x_amount_paid": 0.0})

            wipe_order = [
                "x_es_payment_wizard",
                "x_es_barcode_label_line",
                "x_es_barcode_label_wizard",
                "x_es_sale_line",
                "x_es_sale_order",
                "x_es_purchase_line",
                "x_es_purchase_order",
                "x_es_stock_transfer_line",
                "x_es_stock_transfer",
                "x_es_damaged_item",
                "x_es_stock_line",
                "x_es_product",
                "x_es_partner",
                "x_es_location",
            ]
            for model in wipe_order:
                ids = self.client.search(model, [])
                if ids:
                    self.client.unlink(model, ids)
                wiped[model] = len(ids)

            seq_codes = [s["code"] for s in deployer_mod.get_sequence_definitions()]
            seq_ids = self.client.search("ir.sequence", [["code", "in", seq_codes]])
            if seq_ids:
                self.client.write("ir.sequence", seq_ids, {"number_next": 1})
        finally:
            if guard_ids:
                self.client.write("base.automation", guard_ids, {"active": True})

        self.log(f"[0/7] Wipe complete: { {k: v for k, v in wiped.items() if v} }")
        return wiped

    def seed_locations(self) -> Dict[str, int]:
        self.log("[1/7] Creating 4 locations (branches & warehouses)...")
        specs = [
            ("main", "المخزن الرئيسي - العبور", "warehouse", "المنطقة الصناعية الأولى - العبور"),
            ("nasr", "فرع مدينة نصر (المعرض الرئيسي)", "branch", "شارع عباس العقاد - مدينة نصر"),
            ("mohand", "فرع المهندسين", "branch", "شارع جامعة الدول العربية - المهندسين"),
            ("oct", "مخزن أكتوبر الفرعي", "warehouse", "المنطقة اللوجستية - 6 أكتوبر"),
        ]
        locs: Dict[str, int] = {}
        for key, name, ltype, note in specs:
            locs[key] = self.client.create(
                "x_es_location",
                {"x_name": name, "x_location_type": ltype, "x_note": note, "x_active": True},
            )
        return locs

    def seed_partners(self) -> Dict[str, int]:
        self.log("[2/7] Creating 14 partners (vendors, customers, and both)...")
        specs = [
            # Vendors
            ("v_alaraby", "مجموعة العربي للتجارة والصناعة", "01001122334", "vendor", "المنطقة الصناعية - بنها", "1", "الموزع الرسمي لأجهزة شارب وتوشيبا وتورنيدو"),
            ("v_fresh", "شركة فريش للأجهزة المنزلية", "01012233445", "vendor", "مدينة العاشر من رمضان", "1", "مورد أجهزة فريش وأريستون ومولينكس"),
            ("v_lg", "توكيل إل جي مصر للإلكترونيات", "01113344556", "vendor", "القرية الذكية - الجيزة", "1", "توريد شاشات وثلاجات وغسالات LG"),
            ("v_sewedy", "شركة السويدي للكابلات والأدوات الكهربائية", "01224455667", "vendor", "العاشر من رمضان - المنطقة A3", "1", "مورد كابلات وأسلاك النحاس المعتمدة"),
            ("v_schneider", "مؤسسة شنايدر للتوزيع الكهربائي", "01556677889", "vendor", "وسط البلد - شارع الجمهورية", "0", "مورد قواطع الحماية وإضاءة فينوس"),
            # Customers
            ("c_ahmed", "أحمد محمود عبد الرحمن", "01091234567", "customer", "مدينة نصر - الحي السابع", "1", "عميل دائم"),
            ("c_mohamed", "محمد سعيد حسن", "01122334455", "customer", "المهندسين - شارع شهاب", "0", "تجهيز شقة جديدة"),
            ("c_sara", "م. سارة خالد إبراهيم", "01233445566", "customer", "التجمع الخامس - النرجس", "1", "مهندسة ديكور - طلبات دورية"),
            ("c_amr", "عمرو طارق المنشاوي", "01055667788", "customer", "مصر الجديدة - روكسي", "0", ""),
            ("c_noor", "شركة النور للمقاولات والتشطيبات", "01188990011", "customer", "المعادي - شارع 9", "1", "عميل شركات ومقاولات كابلات وقواطع"),
            ("c_yasmin", "ياسمين عادل فوزي", "01277889900", "customer", "الدقي - ميدان المساحة", "0", ""),
            ("c_cash", "عميل نقدي (مبيعات مباشرة)", "01000000001", "customer", "المعرض", "0", "حساب مبيعات الكاش السريع"),
            # Both
            ("b_tawheed", "معرض التوحيد للأجهزة الكهربائية", "01066778899", "both", "فيصل - الجيزة", "1", "تبادل بضائع ومبيعات جملة"),
            ("b_fagr", "مكتب الفجر للتوريدات الكهربائية", "01144556677", "both", "العتبة - القاهرة", "0", "مورد وعميل أدوات كهربائية"),
        ]
        partners: Dict[str, int] = {}
        for key, name, phone, ptype, addr, prio, note in specs:
            partners[key] = self.client.create(
                "x_es_partner",
                {
                    "x_name": name,
                    "x_phone": phone,
                    "x_partner_type": ptype,
                    "x_address": addr,
                    "x_priority": prio,
                    "x_note": note,
                    "x_active": True,
                },
            )
        return partners

    def seed_products(self) -> Dict[str, int]:
        self.log("[3/7] Creating 24 electrical products with custom 400x400 PNG images...")
        products: Dict[str, int] = {}
        for spec in PRODUCTS_CATALOG:
            img_b64 = render_product_png(spec["kind"], spec["brand"], spec["accent"], spec["tag"])
            products[spec["key"]] = self.client.create(
                "x_es_product",
                {
                    "x_name": spec["name"],
                    "x_barcode": spec["barcode"],
                    "x_brand": spec["brand"],
                    "x_category": spec["category"],
                    "x_sale_price": spec["sale_price"],
                    "x_cost_price": 0.0,
                    "x_priority": spec["priority"],
                    "x_note": spec["note"],
                    "x_image": img_b64,
                    "x_active": True,
                },
            )
        return products

    def _pay_order(self, payment_type: str, order_id: int, amount: float, method: str, note: str) -> None:
        vals: Dict[str, Any] = {
            "x_payment_type": payment_type,
            "x_payment_amount": round(amount, 2),
            "x_payment_method": method,
            "x_note": note,
        }
        if payment_type == "sale":
            vals["x_sale_order_id"] = order_id
        else:
            vals["x_purchase_order_id"] = order_id
        wid = self.client.create("x_es_payment_wizard", vals)
        self._run_server_action("[ES] تأكيد السداد وحفظ الدفعة", "x_es_payment_wizard", wid)

    def seed_users(self) -> Dict[str, int]:
        self.log("[1/8] Creating/updating staff users (cashiers, storekeeper, branch manager)...")
        groups = self.client.search_read(
            "res.groups",
            [["name", "in", ["مستخدم / كاشير", "مدير النظام"]]],
            fields=["id", "name"],
        )
        gmap = {g["name"]: int(g["id"]) for g in groups}
        user_gid = gmap["مستخدم / كاشير"]
        mgr_gid = gmap["مدير النظام"]

        user_fields = self.client.fields_get("res.users")
        gfield = "group_ids" if "group_ids" in user_fields else "groups_id"

        # Reuse existing admin & user accounts
        existing = self.client.search_read(
            "res.users",
            [["login", "in", ["admin@gmail.com", "user@gmail.com"]]],
            fields=["id", "login"],
        )
        users: Dict[str, int] = {}
        for row in existing:
            if row["login"] == "admin@gmail.com":
                users["admin"] = int(row["id"])
            elif row["login"] == "user@gmail.com":
                users["user"] = int(row["id"])

        staff_specs = [
            ("cashier1", "cashier1@gmail.com", "كريم طارق - كاشير مدينة نصر", "123456", user_gid),
            ("cashier2", "cashier2@gmail.com", "منة الله عادل - كاشير المهندسين", "123456", user_gid),
            ("storekeeper", "storekeeper@gmail.com", "محمود جمال - أمين المخزن", "123456", user_gid),
            ("manager2", "manager2@gmail.com", "م. حسام الدين - مدير الفروع", "123456", mgr_gid),
        ]
        for key, login, name, pwd, gid in staff_specs:
            found = self.client.search_read("res.users", [["login", "=", login]], fields=["id"], limit=1)
            vals = {
                "name": name,
                "login": login,
                "email": login,
                "password": pwd,
                "active": True,
                gfield: [[6, 0, [gid]]],
            }
            if found:
                uid = int(found[0]["id"])
                self.client._execute_kw("res.users", "write", [[uid], vals], {"context": {"no_reset_password": True}})
            else:
                res = self.client._execute_kw("res.users", "create", [vals], {"context": {"no_reset_password": True}})
                uid = int(res[0] if isinstance(res, list) else res)
            users[key] = uid

        return users

    def seed_purchases(
        self,
        partners: Dict[str, int],
        locs: Dict[str, int],
        prods: Dict[str, int],
        users: Dict[str, int],
    ) -> List[int]:
        self.log("[5/8] Creating & confirming 9 purchase orders across staff users (AVCO + payments)...")
        cat_by_key = {p["key"]: p for p in PRODUCTS_CATALOG}

        def make_po(
            user_key: str,
            vendor_key: str,
            loc_key: str,
            lines: List[Tuple[str, float, Optional[float]]],
            note: str,
            confirm: bool,
            pay_mode: Optional[Tuple[float, str, str]],
        ) -> int:
            po_id = self.client.create(
                "x_es_purchase_order",
                {
                    "x_vendor_id": partners[vendor_key],
                    "x_receiving_location_id": locs[loc_key],
                    "x_user_id": users[user_key],
                    "x_note": note,
                    "x_line_ids": [
                        [
                            0,
                            0,
                            {
                                "x_product_id": prods[pk],
                                "x_qty": qty,
                                "x_unit_price": custom_cost if custom_cost is not None else cat_by_key[pk]["cost_price"],
                                "x_sale_price": cat_by_key[pk]["sale_price"],
                            },
                        ]
                        for pk, qty, custom_cost in lines
                    ],
                },
            )
            if confirm:
                self._run_server_action("[ES] تأكيد الاستلام وتحديث التكلفة (AVCO)", "x_es_purchase_order", po_id)
                if pay_mode is not None:
                    frac, method, pay_note = pay_mode
                    po_rec = self.client.search_read("x_es_purchase_order", [["id", "=", po_id]], fields=["x_total_amount"], limit=1)[0]
                    amt = round(float(po_rec["x_total_amount"]) * frac, 2)
                    if amt > 0:
                        self._pay_order("purchase", po_id, amt, method, pay_note)
            return po_id

        return [
            # PO 1: storekeeper -> Main Warehouse (Confirmed + Paid 100% Bank)
            make_po(
                "storekeeper",
                "v_alaraby",
                "main",
                [
                    ("p01", 20, None),
                    ("p02", 15, None),
                    ("p04", 14, None),
                    ("p05", 6, 36000.0),
                    ("p07", 8, 22000.0),
                    ("p08", 16, None),
                    ("p09", 8, 19500.0),
                    ("p10", 20, None),
                    ("p11", 20, None),
                    ("p14", 40, None),
                    ("p15", 25, None),
                ],
                "توريد افتتاحي كبير لأجهزة شارب وتوشيبا وتورنيدو",
                True,
                (1.0, "bank", "تحويل بنكي رقم #TRX-9001 لمجموعة العربي"),
            ),
            # PO 2: manager2 -> Main Warehouse (Confirmed + Paid 50% Cash)
            make_po(
                "manager2",
                "v_fresh",
                "main",
                [
                    ("p03", 12, None),
                    ("p06", 14, None),
                    ("p12", 18, None),
                    ("p13", 26, None),
                    ("p16", 30, None),
                    ("p17", 16, None),
                    ("p18", 14, None),
                    ("p20", 24, None),
                ],
                "شحنة أجهزة فريش وأريستون ومولينكس وفيليبس (سداد 50% والباقي آجل)",
                True,
                (0.5, "cash", "دفعة نقدية 50% لمندوب شركة فريش"),
            ),
            # PO 3: admin -> Nasr City Branch (2nd batch at higher prices -> tests real AVCO!)
            make_po(
                "admin",
                "v_lg",
                "nasr",
                [
                    ("p05", 8, 38000.0),
                    ("p07", 8, 24000.0),
                    ("p09", 10, 20500.0),
                    ("p19", 10, 5500.0),
                ],
                "دفعة توريد جديدة LG + Panasonic مباشرة لفرع مدينة نصر (تحديث AVCO)",
                True,
                (1.0, "bank", "سداد كامل بشيك / تحويل بنكي لتوكيل LG"),
            ),
            # PO 4: storekeeper -> Main Warehouse (Confirmed + Unpaid)
            make_po(
                "storekeeper",
                "v_sewedy",
                "main",
                [
                    ("p21", 60, None),
                    ("p22", 40, None),
                    ("p23", 120, None),
                    ("p24", 80, None),
                ],
                "توريد كابلات السويدي وقواطع وكشافات على الحساب (آجل 30 يوم)",
                True,
                None,
            ),
            # PO 5: manager2 -> Mohandessin Branch (Confirmed + Paid 100% Card)
            make_po(
                "manager2",
                "v_schneider",
                "mohand",
                [
                    ("p19", 8, 5600.0),
                    ("p23", 50, 250.0),
                    ("p24", 40, 440.0),
                ],
                "توريد سريع لفرع المهندسين",
                True,
                (1.0, "card", "سداد ببطاقة الشركة"),
            ),
            # PO 6: user -> Nasr City Branch (Confirmed + Paid 100% Cash)
            make_po(
                "user",
                "v_alaraby",
                "nasr",
                [
                    ("p01", 4, 24200.0),
                    ("p11", 6, 5650.0),
                    ("p14", 15, 750.0),
                    ("p20", 10, 1920.0),
                ],
                "تعزيز مخزون فرع مدينة نصر - استلام مباشر",
                True,
                (1.0, "cash", "سداد نقدي لمندوب التوزيع"),
            ),
            # PO 7: storekeeper -> October Warehouse (Confirmed + Paid 50% Bank)
            make_po(
                "storekeeper",
                "b_fagr",
                "oct",
                [
                    ("p02", 4, 34200.0),
                    ("p04", 4, 26600.0),
                    ("p08", 6, 14900.0),
                    ("p15", 10, 2380.0),
                ],
                "توريد مباشر لمخزن أكتوبر الفرعي من مكتب الفجر",
                True,
                (0.5, "bank", "تحويل بنكي 50% لمكتب الفجر"),
            ),
            # PO 8: admin -> Mohandessin Branch (Confirmed + Unpaid)
            make_po(
                "admin",
                "v_fresh",
                "mohand",
                [
                    ("p12", 6, 7350.0),
                    ("p13", 8, 2080.0),
                    ("p16", 10, 1540.0),
                    ("p17", 6, 5050.0),
                ],
                "طلبية أجهزة منزلية لفرع المهندسين (آجل)",
                True,
                None,
            ),
            # PO 9: user -> Main Warehouse (Draft)
            make_po(
                "user",
                "b_tawheed",
                "main",
                [
                    ("p01", 3, 24500.0),
                    ("p04", 2, 26800.0),
                    ("p12", 5, 7400.0),
                ],
                "طلب شراء مسودة قيد المراجعة مع معرض التوحيد",
                False,
                None,
            ),
        ]

    def seed_transfers(self, locs: Dict[str, int], prods: Dict[str, int], users: Dict[str, int]) -> List[int]:
        self.log("[6/8] Creating & confirming 6 internal stock transfers across staff users...")

        def make_trf(user_key: str, src: str, dst: str, lines: List[Tuple[str, float]], note: str, confirm: bool) -> int:
            tid = self.client.create(
                "x_es_stock_transfer",
                {
                    "x_from_location_id": locs[src],
                    "x_to_location_id": locs[dst],
                    "x_user_id": users[user_key],
                    "x_note": note,
                    "x_line_ids": [[0, 0, {"x_product_id": prods[pk], "x_qty": qty}] for pk, qty in lines],
                },
            )
            if confirm:
                self._run_server_action("[ES] تأكيد التحويل المخزني", "x_es_stock_transfer", tid)
            return tid

        return [
            make_trf(
                "storekeeper",
                "main",
                "nasr",
                [
                    ("p01", 6), ("p02", 5), ("p03", 4), ("p04", 5),
                    ("p06", 5), ("p08", 6), ("p10", 6), ("p11", 6),
                    ("p12", 6), ("p13", 8), ("p14", 12), ("p15", 8),
                    ("p16", 10), ("p17", 5), ("p18", 4), ("p20", 8),
                    ("p21", 15), ("p22", 10), ("p24", 20),
                ],
                "تغذية عرض ومخزون فرع مدينة نصر من المخزن الرئيسي",
                True,
            ),
            make_trf(
                "storekeeper",
                "main",
                "mohand",
                [
                    ("p01", 5), ("p02", 4), ("p03", 3), ("p04", 4),
                    ("p05", 3), ("p06", 4), ("p07", 4), ("p08", 4),
                    ("p09", 4), ("p10", 5), ("p11", 5), ("p12", 5),
                    ("p13", 6), ("p14", 10), ("p15", 6), ("p16", 8),
                    ("p17", 4), ("p18", 3), ("p20", 6), ("p21", 20),
                    ("p22", 15),
                ],
                "تغذية مخزون فرع المهندسين من المخزن الرئيسي",
                True,
            ),
            make_trf(
                "manager2",
                "main",
                "oct",
                [
                    ("p01", 2), ("p06", 2), ("p10", 3), ("p21", 8), ("p22", 6),
                ],
                "تخزين احتياطي لمخزن 6 أكتوبر الفرعي",
                True,
            ),
            make_trf(
                "manager2",
                "nasr",
                "mohand",
                [("p19", 2), ("p09", 2)],
                "تحويل عاجل من فرع مدينة نصر لفرع المهندسين",
                True,
            ),
            make_trf(
                "storekeeper",
                "main",
                "nasr",
                [("p23", 30), ("p15", 4)],
                "دفعة تكميلية قواطع ومراوح لفرع مدينة نصر",
                True,
            ),
            make_trf(
                "user",
                "nasr",
                "mohand",
                [("p14", 2), ("p24", 3)],
                "طلب تحويل مسودة بين فرع مدينة نصر وفرع المهندسين",
                False,
            ),
        ]

    def seed_sales(
        self,
        partners: Dict[str, int],
        locs: Dict[str, int],
        prods: Dict[str, int],
        users: Dict[str, int],
    ) -> List[int]:
        self.log("[7/8] Creating & completing 15 POS sale orders across all users...")
        cat_by_key = {p["key"]: p for p in PRODUCTS_CATALOG}

        def make_sale(
            user_key: str,
            cust_key: str,
            loc_key: str,
            lines: List[Tuple[str, float]],
            note: str,
            action_mode: str,
            pay_mode: Optional[Tuple[float, str, str]],
        ) -> int:
            sid = self.client.create(
                "x_es_sale_order",
                {
                    "x_customer_id": partners[cust_key],
                    "x_selling_location_id": locs[loc_key],
                    "x_user_id": users[user_key],
                    "x_note": note,
                    "x_line_ids": [
                        [
                            0,
                            0,
                            {
                                "x_product_id": prods[pk],
                                "x_qty": qty,
                                "x_unit_price": cat_by_key[pk]["sale_price"],
                            },
                        ]
                        for pk, qty in lines
                    ],
                },
            )
            if action_mode in ("complete", "cancel"):
                self._run_server_action("[ES] إتمام البيع وخصم المخزون", "x_es_sale_order", sid)
                if pay_mode is not None:
                    frac, method, pay_note = pay_mode
                    so_rec = self.client.search_read("x_es_sale_order", [["id", "=", sid]], fields=["x_total_amount"], limit=1)[0]
                    amt = round(float(so_rec["x_total_amount"]) * frac, 2)
                    if amt > 0:
                        self._pay_order("sale", sid, amt, method, pay_note)
            if action_mode == "cancel":
                self._run_server_action("[ES] إلغاء فاتورة البيع وإرجاع المخزون", "x_es_sale_order", sid)
            return sid

        return [
            # --- user@gmail.com (3 invoices) ---
            make_sale("user", "c_ahmed", "nasr", [("p01", 1), ("p04", 1), ("p13", 2)], "بيع أجهزة تكييف وثلاجة وخلاط - سداد فوري كاش", "complete", (1.0, "cash", "تحصيل نقدي كامل")),
            make_sale("user", "c_sara", "nasr", [("p02", 1), ("p05", 1), ("p11", 1)], "تجهيز مطبخ وتكييف لفيلا التجمع (دفعة 60% إنستاباي)", "complete", (0.6, "wallet", "تحويل إنستاباي مقدم 60%")),
            make_sale("user", "c_yasmin", "nasr", [("p12", 1), ("p20", 1)], "عرض سعر / فاتورة مسودة قيد التأكيد من العميلة", "draft", None),
            # --- cashier1@gmail.com (3 invoices) ---
            make_sale("cashier1", "c_cash", "nasr", [("p14", 3), ("p15", 2), ("p24", 4)], "مبيعات كاش سريعة - فرع مدينة نصر", "complete", (1.0, "cash", "سداد نقدي بالكاشير")),
            make_sale("cashier1", "c_mohamed", "nasr", [("p07", 1), ("p10", 1), ("p19", 1)], "غسالة وشاشة ومكنسة - سداد بالفيزا", "complete", (1.0, "card", "بطاقة فيزا")),
            make_sale("cashier1", "b_tawheed", "nasr", [("p08", 2), ("p16", 3)], "مبيعات جملة لمعرض التوحيد (سداد 50%)", "complete", (0.5, "bank", "تحويل بنكي 50%")),
            # --- cashier2@gmail.com (3 invoices) ---
            make_sale("cashier2", "c_mohamed", "mohand", [("p01", 1), ("p07", 1), ("p17", 1)], "فاتورة تجهيز منزلية - فرع المهندسين", "complete", (1.0, "card", "سداد ببطاقة فيزا البنك الأهلي")),
            make_sale("cashier2", "c_noor", "mohand", [("p21", 5), ("p22", 3), ("p23", 15)], "توريد كابلات وقواطع لمشروع شركة النور (آجل)", "complete", None),
            make_sale("cashier2", "c_amr", "mohand", [("p09", 1)], "فاتورة ملغاة بناءً على طلب العميل وتم إرجاع الشاشة للمخزون", "cancel", None),
            # --- manager2@gmail.com (3 invoices) ---
            make_sale("manager2", "b_fagr", "nasr", [("p21", 4), ("p22", 2), ("p23", 10)], "توريد كابلات وقواطع لمكتب الفجر - مسدد بالكامل", "complete", (1.0, "bank", "تحويل بنكي كامل")),
            make_sale("manager2", "b_tawheed", "mohand", [("p04", 1), ("p12", 2), ("p18", 1)], "طلبية معرض التوحيد - فرع المهندسين (سداد 50%)", "complete", (0.5, "bank", "تحويل بنكي 50%")),
            make_sale("manager2", "c_sara", "mohand", [("p05", 1), ("p11", 2)], "مسودة حجز ثلاجة وميكروويف للعميلة م. سارة", "draft", None),
            # --- storekeeper@gmail.com (2 invoices) ---
            make_sale("storekeeper", "c_cash", "oct", [("p02", 1), ("p08", 2), ("p15", 2)], "بيع مباشر من مخزن أكتوبر (تصفية عرض)", "complete", (1.0, "cash", "تحصيل نقدي")),
            make_sale("storekeeper", "c_noor", "oct", [("p21", 4), ("p22", 2)], "توريد كابلات إضافية لمشروع النور من مخزن أكتوبر (آجل)", "complete", None),
            # --- admin@gmail.com (1 invoice) ---
            make_sale("admin", "c_ahmed", "nasr", [("p06", 1), ("p17", 1), ("p20", 2)], "فاتورة مدير - ديب فريزر وسخان ومكواة", "complete", (1.0, "cash", "تحصيل نقدي")),
        ]

    def seed_damaged_items(self, locs: Dict[str, int], prods: Dict[str, int], users: Dict[str, int]) -> List[int]:
        self.log("[8/8] Creating & confirming 4 damaged items with photos...")
        cat_by_key = {p["key"]: p for p in PRODUCTS_CATALOG}

        specs = [
            ("storekeeper", "p10", "main", 1.0, "كسر في الشاشة أثناء التحميل والتفريغ بالمخزن الرئيسي", True),
            ("cashier1", "p14", "nasr", 2.0, "عيب تصنيع في مفتاح الفصل التلقائي بعد الفحص", True),
            ("cashier2", "p24", "mohand", 2.0, "تلف بعدسة الكشاف بسبب الرطوبة أثناء الشحن", True),
            ("user", "p15", "mohand", 1.0, "خدش بالقاعدة المعدنية (قيد المراجعة للاستبدال من المورد)", False),
        ]
        ids: List[int] = []
        for user_key, pk, loc_key, qty, reason, confirm in specs:
            p = cat_by_key[pk]
            dmg_img = render_product_png(p["kind"], p["brand"], p["accent"], p["tag"], damaged=True)
            did = self.client.create(
                "x_es_damaged_item",
                {
                    "x_product_id": prods[pk],
                    "x_location_id": locs[loc_key],
                    "x_user_id": users[user_key],
                    "x_qty_damaged": qty,
                    "x_reason": reason,
                    "x_image": dmg_img,
                },
            )
            if confirm:
                self._run_server_action("[ES] تأكيد خصم التالف من المخزون", "x_es_damaged_item", did)
            ids.append(did)
        return ids

    def seed_all(self) -> Dict[str, Any]:
        self.client.connect()
        self.wipe_all_data()
        users = self.seed_users()
        locs = self.seed_locations()
        partners = self.seed_partners()
        prods = self.seed_products()
        po_ids = self.seed_purchases(partners, locs, prods, users)
        trf_ids = self.seed_transfers(locs, prods, users)
        sale_ids = self.seed_sales(partners, locs, prods, users)
        dmg_ids = self.seed_damaged_items(locs, prods, users)

        # Verify live post-seed state
        prod_rows = self.client.search_read(
            "x_es_product",
            [],
            fields=["id", "x_code", "x_name", "x_cost_price", "x_sale_price", "x_total_qty", "x_image"],
        )
        with_images = sum(1 for r in prod_rows if bool(r.get("x_image")))
        with_cost_and_qty = sum(1 for r in prod_rows if (r.get("x_cost_price") or 0) > 0 and (r.get("x_total_qty") or 0) > 0)
        stock_lines = self.client.search("x_es_stock_line", [])
        disabled_guards = self.client.search("base.automation", [["name", "like", "[ES] Guard"], ["active", "=", False]])

        summary = {
            "staff_users": len(users),
            "locations": len(locs),
            "partners": len(partners),
            "products": len(prod_rows),
            "products_with_images": with_images,
            "products_with_cost_and_stock": with_cost_and_qty,
            "stock_lines": len(stock_lines),
            "purchase_orders": len(po_ids),
            "stock_transfers": len(trf_ids),
            "sale_orders": len(sale_ids),
            "damaged_items": len(dmg_ids),
            "disabled_guards": len(disabled_guards),
        }
        return summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Wipe and seed rich demo data into Electrical Shop on Odoo 20.")
    parser.add_argument("--url", default=os.environ.get("ODOO_URL", deployer_mod.DEFAULT_URL))
    parser.add_argument("--db", default=os.environ.get("ODOO_DB"))
    parser.add_argument("--api-key", default=os.environ.get("ODOO_API_KEY"))
    parser.add_argument("--username", default=os.environ.get("ODOO_USERNAME"))
    parser.add_argument("--password", default=os.environ.get("ODOO_PASSWORD"))
    parser.add_argument("--protocol", choices=["auto", "json2", "web", "jsonrpc", "xmlrpc"], default="auto")
    args = parser.parse_args(argv)

    if not args.api_key and not (args.username and args.password):
        parser.error("Provide --api-key (or ODOO_API_KEY) OR --username + --password.")

    client = deployer_mod.OdooClient(
        url=args.url,
        api_key=args.api_key,
        db=args.db,
        username=args.username,
        password=args.password,
        protocol=args.protocol,
    )
    seeder = ElectricalShopSeeder(client=client)
    summary = seeder.seed_all()
    print("\n=== Demo Seed Summary ===")
    for k, v in summary.items():
        print(f"  {k}: {v}")
    ok = (
        summary["products"] == 24
        and summary["products_with_images"] == 24
        and summary["products_with_cost_and_stock"] == 24
        and summary["disabled_guards"] == 0
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
