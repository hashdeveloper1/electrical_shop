# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError, UserError


class EsSaleOrder(models.Model):
    """
    Lightweight POS / Sales Order tailored for Electrical Appliances.
    Supports instant barcode scanning, real-time atomic inventory verification,
    and simple custom financial tracking without standard accounting.
    """
    _name = 'es.sale.order'
    _description = 'Electrical Shop Sale Order / POS'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'es.payment.mixin']
    _order = 'id desc'
    _rec_name = 'name'

    # ─── Header ─────────────────────────────────────────────────────────────
    name = fields.Char(
        string='رقم الفاتورة',
        readonly=True,
        copy=False,
        default='New',
    )
    customer_id = fields.Many2one(
        comodel_name='es.partner',
        string='العميل',
        required=True,
        ondelete='restrict',
        tracking=True,
        domain=[('partner_type', 'in', ['customer', 'both'])],
        states={'completed': [('readonly', True)], 'cancelled': [('readonly', True)]},
    )
    selling_location_id = fields.Many2one(
        comodel_name='es.location',
        string='فرع البيع (الموقع)',
        required=True,
        ondelete='restrict',
        tracking=True,
        help='الفرع أو المعرض الذي سيتم خصم المخزون منه.',
        states={'completed': [('readonly', True)], 'cancelled': [('readonly', True)]},
    )
    date = fields.Datetime(
        string='تاريخ الفاتورة',
        default=fields.Datetime.now,
        required=True,
        tracking=True,
        states={'completed': [('readonly', True)], 'cancelled': [('readonly', True)]},
    )
    completed_date = fields.Datetime(string='تاريخ الإتمام', readonly=True)
    note = fields.Text(string='ملاحظات', tracking=True)
    user_id = fields.Many2one(
        comodel_name='res.users',
        string='الكاشير / البائع',
        default=lambda self: self.env.user,
        readonly=True,
    )

    # ─── Barcode Scan ───────────────────────────────────────────────────────
    barcode_scan = fields.Char(
        string='مسح الباركود',
        help='امسح الباركود لإضافة المنتج تلقائياً أو زيادة كميته.',
    )

    state = fields.Selection(
        selection=[
            ('draft', 'مسودة'),
            ('completed', 'مكتملة'),
            ('cancelled', 'ملغاة'),
        ],
        default='draft',
        string='الحالة',
        tracking=True,
        copy=False,
        index=True,
    )

    # ─── Lines ──────────────────────────────────────────────────────────────
    line_ids = fields.One2many(
        comodel_name='es.sale.line',
        inverse_name='order_id',
        string='المنتجات',
        states={'completed': [('readonly', True)], 'cancelled': [('readonly', True)]},
    )

    # ─── Financials ─────────────────────────────────────────────────────────
    total_amount = fields.Float(
        string='الإجمالي',
        compute='_compute_totals',
        store=True,
        digits=(16, 2),
        tracking=True,
    )

    # ─── Compute Methods ────────────────────────────────────────────────────
    @api.depends('line_ids', 'line_ids.subtotal', 'amount_paid')
    def _compute_totals(self):
        for order in self:
            order.total_amount = sum(order.line_ids.mapped('subtotal'))
            order.amount_due = max(0.0, order.total_amount - order.amount_paid)

    # ─── CRUD Override: Sequence ────────────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                seq = self.env['ir.sequence'].next_by_code('es.sale.order')
                vals['name'] = seq or 'POS-00000'
        return super().create(vals_list)

    # ─── Barcode Onchange Handler ───────────────────────────────────────────
    @api.onchange('barcode_scan')
    def _onchange_barcode_scan(self):
        if not self.barcode_scan:
            return

        barcode = self.barcode_scan.strip()
        self.barcode_scan = False

        product = self.env['es.product'].search([('barcode', '=', barcode)], limit=1)
        if not product:
            return {
                'warning': {
                    'title': 'منتج غير موجود',
                    'message': f'لا يوجد منتج مسجل بالباركود: {barcode}',
                }
            }

        existing_line = self.line_ids.filtered(lambda l: l.product_id.id == product.id)
        if existing_line:
            existing_line[0].qty += 1
        else:
            self.line_ids = [(0, 0, {
                'product_id': product.id,
                'qty': 1.0,
                'unit_price': product.sale_price,
            })]

    # ─── Stock Verification Helper ──────────────────────────────────────────
    def _check_stock_availability(self):
        """
        Verify available quantity in selling location before completing order.
        Raises ValidationError if any product has insufficient stock.
        """
        self.ensure_one()
        if not self.selling_location_id:
            raise ValidationError('يرجى تحديد فرع البيع قبل إتمام الفاتورة.')

        insufficient_items = []
        for line in self.line_ids:
            avail = line.product_id.get_qty_at_location(self.selling_location_id.id)
            if avail < line.qty:
                insufficient_items.append(
                    f'• [{line.product_id.name}]: المطلوب ({line.qty}) — المتوفر ({avail})'
                )

        if insufficient_items:
            details = '\n'.join(insufficient_items)
            raise ValidationError(
                f'لا يوجد رصيد كافٍ في [{self.selling_location_id.name}] لإتمام الفاتورة:\n{details}'
            )

    # ─── Actions / State Transitions ────────────────────────────────────────
    def action_complete(self):
        """
        Complete POS Sale Order:
        1. Check stock availability in selling location.
        2. Deduct exact quantities from es.stock.line atomically.
        3. Transition state to 'completed'.
        """
        for order in self:
            if order.state != 'draft':
                raise UserError('يمكن إتمام الفواتير في حالة المسودة فقط.')
            if not order.line_ids:
                raise UserError('لا يمكن إتمام فاتورة بيع فارغة بدون منتجات.')

            order._check_stock_availability()

            for line in order.line_ids:
                line.product_id._update_stock(
                    location_id=order.selling_location_id.id,
                    delta_qty=-line.qty,
                )

            order.write({
                'state': 'completed',
                'completed_date': fields.Datetime.now(),
            })
            order.message_post(body='تم إتمام الفاتورة وخصم المخزون بنجاح.')

    def action_cancel(self):
        """
        Cancel Sale Order:
        If order was completed, restore deducted stock quantities back to location
        and reset paid amount.
        """
        for order in self:
            if order.state == 'draft':
                raise UserError('لا يمكن إلغاء فاتورة مسودة، يمكنك حذفها أو تعديلها مباشرة.')
            if order.state == 'completed':
                for line in order.line_ids:
                    line.product_id._update_stock(
                        location_id=order.selling_location_id.id,
                        delta_qty=line.qty,
                    )
                order.message_post(body='تم إلغاء الفاتورة وإعادة الكميات إلى المخزن وإلغاء المدفوعات المسجلة.')
            order.write({
                'state': 'cancelled',
                'amount_paid': 0.0,
            })

    def action_reset_draft(self):
        for order in self:
            if order.state != 'cancelled':
                raise UserError('يمكن إعادة الفواتير الملغاة فقط إلى المسودة.')
            order.write({
                'state': 'draft',
                'amount_paid': 0.0,
            })

    def action_draft(self):
        return self.action_reset_draft()

    def unlink(self):
        for order in self:
            if order.state == 'completed':
                raise UserError(f'لا يمكن حذف فاتورة البيع المكتملة [{order.name}].')
        return super().unlink()

    # ─── Action: Open Payment Wizard ────────────────────────────────────────
    def action_register_payment(self):
        self.ensure_one()
        return {
            'name': 'تسجيل دفعة عميل',
            'type': 'ir.actions.act_window',
            'res_model': 'es.payment.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_payment_type': 'sale',
                'default_sale_order_id': self.id,
                'default_payment_amount': self.amount_due,
            },
        }

    # ─── Action: Print Thermal Receipt ──────────────────────────────────────
    def action_print_receipt(self):
        self.ensure_one()
        return self.env.ref('electrical_shop.action_report_pos_receipt').report_action(self)


class EsSaleLine(models.Model):
    """Sale Order Line item."""
    _name = 'es.sale.line'
    _description = 'Sale Order Line'
    _order = 'id asc'

    order_id = fields.Many2one(
        comodel_name='es.sale.order',
        string='الفاتورة',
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
    unit_price = fields.Float(
        string='سعر البيع للوحدة',
        required=True,
        digits=(16, 2),
    )
    subtotal = fields.Float(
        string='الإجمالي الفرعي',
        compute='_compute_subtotal',
        store=True,
        digits=(16, 2),
    )
    available_qty = fields.Float(
        string='المتوفر بالفرع',
        compute='_compute_available_qty',
        digits=(16, 2),
    )

    @api.depends('qty', 'unit_price')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.qty * line.unit_price

    @api.depends('product_id', 'order_id.selling_location_id')
    def _compute_available_qty(self):
        for line in self:
            if line.product_id and line.order_id.selling_location_id:
                line.available_qty = line.product_id.get_qty_at_location(
                    line.order_id.selling_location_id.id
                )
            else:
                line.available_qty = 0.0

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.unit_price = self.product_id.sale_price

    def write(self, vals):
        for line in self:
            if line.order_id.state != 'draft':
                raise UserError('لا يمكن تعديل بنود فاتورة غير مسودة.')
        return super().write(vals)

    def unlink(self):
        for line in self:
            if line.order_id.state != 'draft':
                raise UserError('لا يمكن حذف بنود فاتورة غير مسودة.')
        return super().unlink()
