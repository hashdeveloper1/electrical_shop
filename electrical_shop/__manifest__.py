# -*- coding: utf-8 -*-
{
    'name': 'Electrical Shop',
    'version': '16.0.1.0.0',
    'summary': 'Lightweight POS & Inventory Management for Electrical Appliance Stores',
    'description': """
        ⚡ Electrical Shop Management System for Odoo 16
        ================================================
        A fully custom, lightweight, and lightning-fast module tailored specifically
        for Electrical Appliances and Equipment stores.

        Design Architecture:
        - 🏢 Single-Company Design: Built intentionally as a streamlined, single-company 
          POS and inventory management solution with unified visibility across branches and staff.
        - 🛒 Barcode-based POS & Sale Orders with real-time atomic inventory verification
        - 📦 Purchases with Weighted Average Cost (AVCO) calculation
        - 🏭 Multi-Location Stock Tracking (Branch Showrooms & Warehouses)
        - 🔄 Atomic Internal Stock Transfers between locations
        - ⚠️ Damaged / Defective Goods write-off workflow
        - 👥 Comprehensive Partner Management (Customers & Vendors)
        - 💵 Universal Partial/Full Payment Wizard
        - 🏷️ Thermal Barcode Label Generator (38x25mm)
        - 🖨️ Thermal POS Receipt Printing (80mm)
    """,
    'author': 'Hashem Ahmed',
    'category': 'Custom/ElectricalShop',
    'depends': ['base', 'mail', 'web'],
    'data': [
        # 1. Security Groups & Access Control
        'security/security.xml',
        'security/ir.model.access.csv',

        # 2. Data & Sequences
        'data/sequence.xml',

        # 3. Reports & Paper Formats
        'report/pos_receipt_report.xml',
        'report/product_barcode_report.xml',

        # 4. Wizards
        'views/payment_wizard_view.xml',
        'views/barcode_label_wizard_view.xml',

        # 5. Core Views
        'views/partner_view.xml',
        'views/product_view.xml',
        'views/stock_view.xml',
        'views/damaged_item_view.xml',
        'views/purchase_view.xml',
        'views/sales_view.xml',

        # 6. Menus (MUST be last as it references all actions above)
        'views/base_menu.xml',
    ],
    'application': True,
    'installable': True,
    'auto_install': False,
    'license': 'LGPL-3',
}
