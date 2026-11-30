# -*- coding: utf-8 -*-

from odoo import models, fields, api


class EsPaymentMixin(models.AbstractModel):
    _name = 'es.payment.mixin'
    _description = 'Shared payment/total computation for sale and purchase orders'

    amount_paid = fields.Float(
        string='المدفوع',
        digits=(16, 2),
        tracking=True,
    )
    amount_due = fields.Float(
        string='المتبقي',
        compute='_compute_totals',
        store=True,
        digits=(16, 2),
        tracking=True,
    )
    payment_state = fields.Selection(
        selection=[
            ('not_paid', 'غير مدفوع'),
            ('partial', 'مدفوع جزئياً'),
            ('paid', 'مدفوع بالكامل'),
        ],
        compute='_compute_payment_state',
        store=True,
        string='حالة السداد',
        tracking=True,
    )

    @api.depends('amount_paid')
    def _compute_totals(self):
        raise NotImplementedError  # each model overrides to set total_amount + amount_due

    @api.depends('total_amount', 'amount_paid', 'state')
    def _compute_payment_state(self):
        for order in self:
            if order.state == 'cancelled':
                order.payment_state = 'not_paid'
            elif order.amount_paid <= 0:
                order.payment_state = 'not_paid'
            elif order.amount_paid >= order.total_amount:
                order.payment_state = 'paid'
            else:
                order.payment_state = 'partial'
