# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError


class EsProduct(models.Model):
    """
    Core Product model for the Electrical Shop.
    Stock quantity is dynamically computed across all storage locations.
    Barcode scanning is natively supported.
    """
    _name = 'es.product'
    _description = 'Electrical Shop Product'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name asc'
    _rec_name = 'name'

    # ─── Identity ───────────────────────────────────────────────────────────
    name = fields.Char(
        string='اسم المنتج',
        required=True,
        tracking=True,
    )
    barcode = fields.Char(
        string='الباركود',
        copy=False,
        index=True,
    )
    code = fields.Char(
        string='الكود',
        readonly=True,
        copy=False,
        default='New',
    )
    category = fields.Char(
        string='الفئة / التصنيف',
        tracking=True,
        help='مثال: تكييفات، غسالات، ثلاجات، شاشات، كابلات...',
    )
    brand = fields.Char(
        string='الماركة / البراند',
        tracking=True,
    )
    image = fields.Binary(
        string='صورة المنتج',
        attachment=True,
    )
    note = fields.Text(string='ملاحظات')
    priority = fields.Selection(
        selection=[('0', 'عادي'), ('1', 'مميز')],
        default='0',
        string='التصنيف',
    )
    active = fields.Boolean(default=True)

    # ─── Pricing ────────────────────────────────────────────────────────────
    cost_price = fields.Float(
        string='سعر التكلفة',
        digits=(16, 2),
        tracking=True,
        help='سعر التكلفة (يتم تحديثه تلقائياً بطريقة المتوسط المرجح AVCO عند الشراء).',
    )
    sale_price = fields.Float(
        string='سعر البيع',
        digits=(16, 2),
        tracking=True,
    )

    # ─── Stock Quantities ───────────────────────────────────────────────────
    stock_line_ids = fields.One2many(
        comodel_name='es.stock.line',
        inverse_name='product_id',
        string='أرصدة المخزون بالفرع والمخازن',
        readonly=True,
    )
    total_qty = fields.Float(
        string='إجمالي الكمية',
        compute='_compute_total_qty',
        store=True,
        digits=(16, 2),
    )
    stock_qty = fields.Float(
        string='المخزون المتوفر',
        related='total_qty',
        store=True,
        digits=(16, 2),
    )

    # ─── Constraints ────────────────────────────────────────────────────────
    _sql_constraints = [
        ('unique_product_barcode', 'UNIQUE(barcode)', 'يوجد منتج بنفس الباركود مسبقاً!'),
    ]

    # ─── Compute Methods ────────────────────────────────────────────────────
    @api.depends('stock_line_ids', 'stock_line_ids.qty')
    def _compute_total_qty(self):
        for product in self:
            product.total_qty = sum(product.stock_line_ids.mapped('qty'))

    def name_get(self):
        result = []
        for rec in self:
            prefix = f"[{rec.code}] " if rec.code and rec.code != 'New' else ""
            result.append((rec.id, f"{prefix}{rec.name or ''}"))
        return result

    # ─── CRUD Override: Sequence ────────────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('code', 'New') == 'New':
                seq = self.env['ir.sequence'].next_by_code('es.product')
                vals['code'] = seq or 'PRD-00000'
        return super().create(vals_list)

    # ─── Name Search (Barcode & Code lookup) ─────────────────────────────────
    @api.model
    def name_search(self, name='', args=None, operator='ilike', limit=100):
        args = args or []
        domain = []
        if name:
            domain = [
                '|', '|',
                ('name', operator, name),
                ('barcode', '=', name),
                ('code', operator, name),
            ]
        products = self.search(domain + args, limit=limit)
        return products.name_get()

    # ─── Stock Helpers ──────────────────────────────────────────────────────
    def get_qty_at_location(self, location_id):
        """Return available qty for this product in a specific es.location."""
        self.ensure_one()
        stock_line = self.env['es.stock.line'].search([
            ('product_id', '=', self.id),
            ('location_id', '=', location_id),
        ], limit=1)
        return stock_line.qty if stock_line else 0.0

    def _update_stock(self, location_id, delta_qty):
        """
        Add (positive) or deduct (negative) qty at a specific location using row-level locking.
        Raises ValidationError if deduction exceeds available quantity.
        """
        self.ensure_one()
        self.env.cr.execute(
            "SELECT id, qty FROM es_stock_line "
            "WHERE product_id = %s AND location_id = %s FOR UPDATE",
            (self.id, location_id)
        )
        row = self.env.cr.fetchone()

        if row:
            stock_line_id, current_qty = row
            new_qty = current_qty + delta_qty
            if new_qty < 0:
                location = self.env['es.location'].browse(location_id)
                raise ValidationError(
                    f'الكمية المطلوبة للمنتج [{self.name}] في موقع [{location.name}] غير متوفرة!\n'
                    f'المتاح حالياً: {current_qty} | المطلوب خصمه: {abs(delta_qty)}'
                )
            self.env['es.stock.line'].browse(stock_line_id).write({'qty': new_qty})
        else:
            if delta_qty < 0:
                location = self.env['es.location'].browse(location_id)
                raise ValidationError(
                    f'لا يوجد رصيد للمنتج [{self.name}] في موقع [{location.name}].'
                )
            self.env['es.stock.line'].create({
                'product_id': self.id,
                'location_id': location_id,
                'qty': delta_qty,
            })

    # ─── Validations ────────────────────────────────────────────────────────
    @api.constrains('sale_price', 'cost_price')
    def _check_prices(self):
        for rec in self:
            if rec.sale_price < 0:
                raise ValidationError('سعر البيع لا يمكن أن يكون سالباً.')
            if rec.cost_price < 0:
                raise ValidationError('سعر التكلفة لا يمكن أن يكون سالباً.')

    # ─── Action: Print Barcode Wizard ───────────────────────────────────────
    def action_print_barcode(self):
        self.ensure_one()
        return {
            'name': 'طباعة باركود المنتج',
            'type': 'ir.actions.act_window',
            'res_model': 'es.barcode.label.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_product_id': self.id,
                'default_qty_to_print': 1,
            },
        }


class EsStockLine(models.Model):
    """
    Pivot table storing the exact quantity of each product at each location.
    """
    _name = 'es.stock.line'
    _description = 'Stock Line per Location'
    _order = 'product_id, location_id'
    _rec_name = 'product_id'

    product_id = fields.Many2one(
        comodel_name='es.product',
        string='المنتج',
        required=True,
        ondelete='cascade',
        index=True,
    )
    location_id = fields.Many2one(
        comodel_name='es.location',
        string='الموقع / الفرع',
        required=True,
        ondelete='restrict',
        index=True,
    )
    qty = fields.Float(
        string='الكمية المتوفرة',
        digits=(16, 2),
        default=0.0,
    )

    _sql_constraints = [
        ('unique_product_location', 'UNIQUE(product_id, location_id)',
         'يوجد رصيد مسجل لهذا المنتج في هذا الموقع مسبقاً!'),
    ]
