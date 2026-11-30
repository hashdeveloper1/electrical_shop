# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError, UserError


class EsPaymentWizard(models.TransientModel):
    """
    Universal payment registration wizard for Sales and Purchase orders.
    Supports full and partial payments with method tracking.
    """
    _name = 'es.payment.wizard'
    _description = 'Universal Payment Registration Wizard'

    payment_type = fields.Selection(
        selection=[
            ('sale', 'مبيعات (قبض من عميل)'),
            ('purchase', 'مشتريات (سداد لمورد)'),
        ],
        string='نوع الدفعة',
        required=True,
        default='sale',
    )
    sale_order_id = fields.Many2one(
        comodel_name='es.sale.order',
        string='فاتورة البيع',
    )
    purchase_order_id = fields.Many2one(
        comodel_name='es.purchase.order',
        string='فاتورة الشراء',
    )

    partner_id = fields.Many2one(
        comodel_name='es.partner',
        string='الطرف الثاني',
        compute='_compute_order_info',
        store=False,
    )
    total_amount = fields.Float(
        string='إجمالي الفاتورة',
        compute='_compute_order_info',
        store=False,
        digits=(16, 2),
    )
    amount_paid_previously = fields.Float(
        string='المدفوع مسبقاً',
        compute='_compute_order_info',
        store=False,
        digits=(16, 2),
    )
    amount_due = fields.Float(
        string='المتبقي للسداد',
        compute='_compute_order_info',
        store=False,
        digits=(16, 2),
    )

    payment_amount = fields.Float(
        string='المبلغ المدفوع الآن',
        required=True,
        digits=(16, 2),
    )
    payment_date = fields.Datetime(
        string='تاريخ الدفع',
        default=fields.Datetime.now,
        required=True,
    )
    payment_method = fields.Selection(
        selection=[
            ('cash', 'نقدي / كاش'),
            ('card', 'بطاقة ائتمان / فيزا'),
            ('wallet', 'محفظة إلكترونية (فودافون كاش / إنستاباي)'),
            ('bank', 'تحويل بنكي'),
        ],
        string='طريقة الدفع',
        required=True,
        default='cash',
    )
    note = fields.Text(string='ملاحظات الدفعة')

    @api.depends('sale_order_id', 'purchase_order_id', 'payment_type')
    def _compute_order_info(self):
        for rec in self:
            if rec.payment_type == 'sale' and rec.sale_order_id:
                rec.partner_id = rec.sale_order_id.customer_id
                rec.total_amount = rec.sale_order_id.total_amount
                rec.amount_paid_previously = rec.sale_order_id.amount_paid
                rec.amount_due = rec.sale_order_id.amount_due
            elif rec.payment_type == 'purchase' and rec.purchase_order_id:
                rec.partner_id = rec.purchase_order_id.vendor_id
                rec.total_amount = rec.purchase_order_id.total_amount
                rec.amount_paid_previously = rec.purchase_order_id.amount_paid
                rec.amount_due = rec.purchase_order_id.amount_due
            else:
                rec.partner_id = False
                rec.total_amount = 0.0
                rec.amount_paid_previously = 0.0
                rec.amount_due = 0.0

    @api.onchange('sale_order_id', 'purchase_order_id')
    def _onchange_orders(self):
        if self.payment_type == 'sale' and self.sale_order_id:
            self.payment_amount = self.sale_order_id.amount_due
        elif self.payment_type == 'purchase' and self.purchase_order_id:
            self.payment_amount = self.purchase_order_id.amount_due

    def action_confirm_payment(self):
        """Apply payment to order and log chatter note."""
        self.ensure_one()

        if self.payment_amount <= 0:
            raise ValidationError('مبلغ الدفعة يجب أن يكون أكبر من صفر.')

        method_labels = dict(self._fields['payment_method'].selection)
        method_name = method_labels.get(self.payment_method, self.payment_method)

        if self.payment_type == 'sale':
            order = self.sale_order_id
            if not order:
                raise UserError('يرجى تحديد فاتورة البيع أولاً.')
            if self.payment_amount > order.amount_due:
                raise ValidationError(
                    f'المبلغ المدفوع ({self.payment_amount}) يتجاوز المتبقي على الفاتورة ({order.amount_due}).'
                )

            new_paid = order.amount_paid + self.payment_amount
            order.write({'amount_paid': new_paid})

            # Post message to chatter
            msg = (
                f"💵 <b>تم تسجيل دفعة عميل:</b> {self.payment_amount:.2f} ج.م<br/>"
                f"<b>طريقة الدفع:</b> {method_name}<br/>"
                f"<b>المتبقي الجديد:</b> {order.amount_due:.2f} ج.م<br/>"
                f"<b>بواسطة:</b> {self.env.user.name}"
            )
            if self.note:
                msg += f"<br/><b>ملاحظات:</b> {self.note}"
            order.message_post(body=msg)

        elif self.payment_type == 'purchase':
            order = self.purchase_order_id
            if not order:
                raise UserError('يرجى تحديد فاتورة الشراء أولاً.')
            if self.payment_amount > order.amount_due:
                raise ValidationError(
                    f'المبلغ المدفوع ({self.payment_amount}) يتجاوز المتبقي للمورد ({order.amount_due}).'
                )

            new_paid = order.amount_paid + self.payment_amount
            order.write({'amount_paid': new_paid})

            # Post message to chatter
            msg = (
                f"💳 <b>تم تسجيل سداد للمورد:</b> {self.payment_amount:.2f} ج.م<br/>"
                f"<b>طريقة الدفع:</b> {method_name}<br/>"
                f"<b>المتبقي الجديد:</b> {order.amount_due:.2f} ج.م<br/>"
                f"<b>بواسطة:</b> {self.env.user.name}"
            )
            if self.note:
                msg += f"<br/><b>ملاحظات:</b> {self.note}"
            order.message_post(body=msg)

        return {'type': 'ir.actions.act_window_close'}
