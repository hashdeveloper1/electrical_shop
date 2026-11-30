# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError, UserError


class EsPurchaseOrder(models.Model):
    """
    Purchase Order / Vendor Bill.
    Confirmation strictly updates stock and recalibrates product cost_price
    using the Weighted Average Cost (AVCO) formula.
    """
    _name = 'es.purchase.order'
    _description = 'Electrical Shop Purchase Order'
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
    vendor_id = fields.Many2one(
        comodel_name='es.partner',
        string='المورد',
        required=True,
        ondelete='restrict',
        tracking=True,
        domain=[('partner_type', 'in', ['vendor', 'both'])],
        states={'confirmed': [('readonly', True)], 'cancelled': [('readonly', True)]},
    )
    receiving_location_id = fields.Many2one(
        comodel_name='es.location',
        string='موقع الاستلام',
        required=True,
        ondelete='restrict',
        tracking=True,
        help='المخزن أو الفرع الذي ستستلم فيه البضاعة.',
        states={'confirmed': [('readonly', True)], 'cancelled': [('readonly', True)]},
    )
    date = fields.Datetime(
        string='تاريخ الفاتورة',
        default=fields.Datetime.now,
        required=True,
        tracking=True,
        states={'confirmed': [('readonly', True)], 'cancelled': [('readonly', True)]},
    )
    confirmed_date = fields.Datetime(string='تاريخ التأكيد', readonly=True)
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
            ('confirmed', 'مؤكدة'),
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
        comodel_name='es.purchase.line',
        inverse_name='order_id',
        string='المنتجات المشتراة',
        states={'confirmed': [('readonly', True)], 'cancelled': [('readonly', True)]},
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
                seq = self.env['ir.sequence'].next_by_code('es.purchase.order')
                vals['name'] = seq or 'PUR-00000'
        return super().create(vals_list)

    # ─── Validations ────────────────────────────────────────────────────────
    @api.constrains('amount_paid')
    def _check_amount_paid(self):
        for rec in self:
            if rec.amount_paid < 0:
                raise ValidationError('المبلغ المدفوع لا يمكن أن يكون سالباً.')
            if rec.amount_paid > rec.total_amount:
                raise ValidationError(
                    f'المبلغ المدفوع ({rec.amount_paid}) يتجاوز إجمالي الفاتورة ({rec.total_amount}).'
                )

    # ─── Business Actions ───────────────────────────────────────────────────
    def action_confirm(self):
        """
        Confirm Purchase Order:
        1. Increase stock in receiving location.
        2. Recalculate Weighted Average Cost (AVCO) for each product:
           New Cost = ( (Current Total Qty * Current Cost) + (Purchased Qty * Purchase Price) )
                      / (Current Total Qty + Purchased Qty)
        3. Update product's cost_price and optionally sale_price.
        4. Transition state to 'confirmed'.
        """
        for order in self:
            if order.state != 'draft':
                raise UserError('يمكن تأكيد الفواتير في حالة المسودة فقط.')
            if not order.line_ids:
                raise UserError('لا يمكن تأكيد فاتورة شراء فارغة بدون منتجات.')
            if not order.receiving_location_id:
                raise ValidationError('يرجى تحديد موقع الاستلام قبل التأكيد.')

            for line in order.line_ids:
                product = line.product_id
                purchased_qty = line.qty
                purchase_unit_price = line.unit_price

                # AVCO Calculation
                current_total_qty = product.total_qty
                current_cost = product.cost_price

                new_total_qty = current_total_qty + purchased_qty
                if new_total_qty > 0:
                    current_inventory_value = max(0.0, current_total_qty) * current_cost
                    new_purchase_value = purchased_qty * purchase_unit_price
                    new_avco_cost = (current_inventory_value + new_purchase_value) / new_total_qty
                else:
                    new_avco_cost = purchase_unit_price

                # Increase stock in receiving location
                product._update_stock(
                    location_id=order.receiving_location_id.id,
                    delta_qty=purchased_qty,
                )

                # Update product cost (and sale price if provided on line)
                product_vals = {'cost_price': round(new_avco_cost, 2)}
                if line.sale_price and line.sale_price > 0:
                    product_vals['sale_price'] = line.sale_price

                product.write(product_vals)

            order.write({
                'state': 'confirmed',
                'confirmed_date': fields.Datetime.now(),
            })
            order.message_post(body='تم تأكيد فاتورة الشراء وتحديث المخزون ومتوسط التكلفة (AVCO).')

    def action_cancel(self):
        for order in self:
            if order.state == 'confirmed':
                raise UserError('لا يمكن إلغاء فاتورة شراء مؤكدة بعد استلام المخزون.')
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

    def unlink(self):
        for order in self:
            if order.state == 'confirmed':
                raise UserError(f'لا يمكن حذف فاتورة الشراء المؤكدة [{order.name}].')
        return super().unlink()

    # ─── Action: Open Payment Wizard ────────────────────────────────────────
    def action_register_payment(self):
        self.ensure_one()
        return {
            'name': 'تسجيل دفعة مورد',
            'type': 'ir.actions.act_window',
            'res_model': 'es.payment.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_payment_type': 'purchase',
                'default_purchase_order_id': self.id,
                'default_payment_amount': self.amount_due,
            },
        }


class EsPurchaseLine(models.Model):
    """Purchase Order Line item."""
    _name = 'es.purchase.line'
    _description = 'Purchase Order Line'
    _order = 'id asc'

    order_id = fields.Many2one(
        comodel_name='es.purchase.order',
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
        string='سعر الشراء للوحدة',
        required=True,
        digits=(16, 2),
    )
    sale_price = fields.Float(
        string='سعر البيع المقترح',
        digits=(16, 2),
        help='سعر البيع المقترح لتحديث المنتج مباشرة بعد الشراء.',
    )
    subtotal = fields.Float(
        string='الإجمالي الفرعي',
        compute='_compute_subtotal',
        store=True,
        digits=(16, 2),
    )

    @api.depends('qty', 'unit_price')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.qty * line.unit_price

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.unit_price = self.product_id.cost_price
            self.sale_price = self.product_id.sale_price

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
