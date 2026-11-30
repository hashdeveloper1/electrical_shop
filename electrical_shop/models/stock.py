# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError, UserError


class EsLocation(models.Model):
    """
    Physical storage location: Branch showroom or Warehouse.
    """
    _name = 'es.location'
    _description = 'Electrical Shop Location (Branch / Warehouse)'
    _order = 'name asc'
    _rec_name = 'name'

    name = fields.Char(string='اسم الموقع', required=True)
    location_type = fields.Selection(
        selection=[
            ('branch', 'فرع / معرض'),
            ('warehouse', 'مخزن رئيسي / فرعي'),
        ],
        string='النوع',
        required=True,
        default='branch',
    )
    note = fields.Text(string='ملاحظات')
    active = fields.Boolean(default=True)

    stock_line_ids = fields.One2many(
        comodel_name='es.stock.line',
        inverse_name='location_id',
        string='المخزون المتوفر',
        readonly=True,
    )

    _sql_constraints = [
        ('unique_location_name', 'UNIQUE(name)', 'يوجد موقع بنفس الاسم مسبقاً!'),
    ]


class EsStockTransfer(models.Model):
    """
    Internal inventory transfers between locations with strict real-time stock verification.
    """
    _name = 'es.stock.transfer'
    _description = 'Internal Stock Transfer'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    _rec_name = 'name'

    # ─── Header ─────────────────────────────────────────────────────────────
    name = fields.Char(
        string='المرجع',
        readonly=True,
        copy=False,
        default='New',
    )
    from_location_id = fields.Many2one(
        comodel_name='es.location',
        string='الموقع المصدر',
        required=True,
        ondelete='restrict',
        tracking=True,
        states={'done': [('readonly', True)], 'cancelled': [('readonly', True)]},
    )
    to_location_id = fields.Many2one(
        comodel_name='es.location',
        string='الموقع الوجهة',
        required=True,
        ondelete='restrict',
        tracking=True,
        states={'done': [('readonly', True)], 'cancelled': [('readonly', True)]},
    )
    date = fields.Datetime(
        string='تاريخ التحويل',
        default=fields.Datetime.now,
        required=True,
        tracking=True,
    )
    note = fields.Text(string='ملاحظات', tracking=True)
    user_id = fields.Many2one(
        comodel_name='res.users',
        string='المسؤول',
        default=lambda self: self.env.user,
        readonly=True,
    )
    state = fields.Selection(
        selection=[
            ('draft', 'مسودة'),
            ('done', 'تم التحويل'),
            ('cancelled', 'ملغي'),
        ],
        default='draft',
        string='الحالة',
        tracking=True,
        copy=False,
        index=True,
    )

    # ─── Lines ──────────────────────────────────────────────────────────────
    line_ids = fields.One2many(
        comodel_name='es.stock.transfer.line',
        inverse_name='transfer_id',
        string='المنتجات المحولة',
        states={'done': [('readonly', True)], 'cancelled': [('readonly', True)]},
    )

    # ─── CRUD Override: Sequence ────────────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                seq = self.env['ir.sequence'].next_by_code('es.stock.transfer')
                vals['name'] = seq or 'TRF-00000'
        return super().create(vals_list)

    # ─── Validation ─────────────────────────────────────────────────────────
    @api.constrains('from_location_id', 'to_location_id')
    def _check_different_locations(self):
        for rec in self:
            if rec.from_location_id == rec.to_location_id:
                raise ValidationError('يجب أن يكون الموقع المصدر مختلفاً تماماً عن الموقع الوجهة.')

    # ─── Business Actions ───────────────────────────────────────────────────
    def action_confirm(self):
        """
        Execute atomic stock transfer:
        1. Strict Real-time verification of all product lines against source location.
        2. Deduct from source and add to destination.
        """
        for transfer in self:
            if transfer.state != 'draft':
                raise UserError('يمكن تأكيد التحويلات في حالة "مسودة" فقط.')

            if not transfer.line_ids:
                raise ValidationError('يرجى إضافة منتج واحد على الأقل قبل التأكيد.')

            # ── Pass 1: Strict atomic validation ──
            for line in transfer.line_ids:
                if line.qty <= 0:
                    raise ValidationError(
                        f'الكمية يجب أن تكون أكبر من صفر للمنتج: {line.product_id.name}'
                    )
                available = line.product_id.get_qty_at_location(transfer.from_location_id.id)
                if line.qty > available:
                    raise ValidationError(
                        f'رصيد المنتج [{line.product_id.name}] في [{transfer.from_location_id.name}] غير كافٍ!\n'
                        f'المتوفر حالياً: {available} | المطلوب تحويله: {line.qty}'
                    )

            # ── Pass 2: Apply stock adjustments ──
            for line in transfer.line_ids:
                line.product_id._update_stock(transfer.from_location_id.id, -line.qty)
                line.product_id._update_stock(transfer.to_location_id.id, line.qty)

            transfer.state = 'done'

    def action_cancel(self):
        for transfer in self:
            if transfer.state == 'done':
                raise UserError('لا يمكن إلغاء تحويل تم إتمامه بالفعل. يمكنك إنشاء تحويل عكسي.')
            transfer.state = 'cancelled'

    def action_reset_to_draft(self):
        for transfer in self:
            if transfer.state != 'cancelled':
                raise UserError('يمكن إعادة التحويلات الملغاة فقط إلى المسودة.')
            transfer.state = 'draft'

    def action_reset_draft(self):
        return self.action_reset_to_draft()


class EsStockTransferLine(models.Model):
    """Line item for internal stock transfer."""
    _name = 'es.stock.transfer.line'
    _description = 'Stock Transfer Line'
    _order = 'id asc'

    transfer_id = fields.Many2one(
        comodel_name='es.stock.transfer',
        string='أمر التحويل',
        required=True,
        ondelete='cascade',
    )
    product_id = fields.Many2one(
        comodel_name='es.product',
        string='المنتج',
        required=True,
        ondelete='restrict',
    )
    qty = fields.Float(
        string='الكمية',
        required=True,
        default=1.0,
        digits=(16, 2),
    )
    available_qty = fields.Float(
        string='المتوفر بالمصدر',
        compute='_compute_available_qty',
        digits=(16, 2),
    )

    @api.depends('product_id', 'transfer_id.from_location_id')
    def _compute_available_qty(self):
        for line in self:
            if line.product_id and line.transfer_id.from_location_id:
                line.available_qty = line.product_id.get_qty_at_location(
                    line.transfer_id.from_location_id.id
                )
            else:
                line.available_qty = 0.0

    def write(self, vals):
        for line in self:
            if line.transfer_id.state != 'draft':
                raise UserError('لا يمكن تعديل بنود تحويل غير مسودة.')
        return super().write(vals)

    def unlink(self):
        for line in self:
            if line.transfer_id.state != 'draft':
                raise UserError('لا يمكن حذف بنود تحويل غير مسودة.')
        return super().unlink()
