# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError


class EsPartner(models.Model):
    """
    A unified, lean model for Customers and Vendors.
    Completely isolated from standard res.partner and accounting.
    Financial totals are computed directly from related custom models.
    """
    _name = 'es.partner'
    _description = 'Electrical Shop Partner (Customer / Vendor)'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name asc'
    _rec_name = 'name'

    # ─── Basic Information ──────────────────────────────────────────────────
    name = fields.Char(
        string='الاسم',
        required=True,
        tracking=True,
    )
    phone = fields.Char(
        string='رقم الهاتف',
        size=11,
        tracking=True,
    )
    address = fields.Char(
        string='العنوان',
        tracking=True,
    )
    partner_type = fields.Selection(
        selection=[
            ('customer', 'عميل'),
            ('vendor', 'مورد'),
            ('both', 'عميل ومورد'),
        ],
        string='النوع',
        required=True,
        default='customer',
        tracking=True,
        index=True,
    )
    note = fields.Text(string='ملاحظات')
    priority = fields.Selection(
        selection=[('0', 'عادي'), ('1', 'مميز')],
        default='0',
        string='التصنيف',
    )
    active = fields.Boolean(default=True)

    # ─── Relational Fields ──────────────────────────────────────────────────
    sale_order_ids = fields.One2many(
        comodel_name='es.sale.order',
        inverse_name='customer_id',
        string='طلبات المبيعات',
    )
    purchase_order_ids = fields.One2many(
        comodel_name='es.purchase.order',
        inverse_name='vendor_id',
        string='فواتير الشراء',
    )

    # ─── Computed Financial Totals ──────────────────────────────────────────
    total_sales = fields.Float(
        string='إجمالي المبيعات',
        compute='_compute_sales_totals',
        store=True,
        digits=(16, 2),
    )
    total_sales_paid = fields.Float(
        string='المدفوع (مبيعات)',
        compute='_compute_sales_totals',
        store=True,
        digits=(16, 2),
    )
    total_sales_due = fields.Float(
        string='المتبقي (مبيعات)',
        compute='_compute_sales_totals',
        store=True,
        digits=(16, 2),
    )
    total_purchases = fields.Float(
        string='إجمالي المشتريات',
        compute='_compute_purchase_totals',
        store=True,
        digits=(16, 2),
    )
    total_purchases_paid = fields.Float(
        string='المدفوع (مشتريات)',
        compute='_compute_purchase_totals',
        store=True,
        digits=(16, 2),
    )
    total_purchases_due = fields.Float(
        string='المتبقي (مشتريات)',
        compute='_compute_purchase_totals',
        store=True,
        digits=(16, 2),
    )
    total_due = fields.Float(
        string='إجمالي المديونية',
        compute='_compute_total_due',
        store=True,
        digits=(16, 2),
        help='صافي المتبقي للعميل أو المورد.',
    )

    # ─── Unique Constraints ─────────────────────────────────────────────────
    _sql_constraints = [
        ('unique_partner_name', 'UNIQUE(name)', 'يوجد شريك بنفس الاسم مسبقاً!'),
    ]

    # ─── Compute Methods ────────────────────────────────────────────────────
    @api.depends(
        'sale_order_ids',
        'sale_order_ids.total_amount',
        'sale_order_ids.amount_paid',
        'sale_order_ids.amount_due',
        'sale_order_ids.state',
    )
    def _compute_sales_totals(self):
        for partner in self:
            completed_sales = partner.sale_order_ids.filtered(
                lambda o: o.state == 'completed'
            )
            partner.total_sales = sum(completed_sales.mapped('total_amount'))
            partner.total_sales_paid = sum(completed_sales.mapped('amount_paid'))
            partner.total_sales_due = sum(completed_sales.mapped('amount_due'))

    @api.depends(
        'purchase_order_ids',
        'purchase_order_ids.total_amount',
        'purchase_order_ids.amount_paid',
        'purchase_order_ids.amount_due',
        'purchase_order_ids.state',
    )
    def _compute_purchase_totals(self):
        for partner in self:
            confirmed_purchases = partner.purchase_order_ids.filtered(
                lambda o: o.state == 'confirmed'
            )
            partner.total_purchases = sum(confirmed_purchases.mapped('total_amount'))
            partner.total_purchases_paid = sum(confirmed_purchases.mapped('amount_paid'))
            partner.total_purchases_due = sum(confirmed_purchases.mapped('amount_due'))

    @api.depends('total_sales_due', 'total_purchases_due', 'partner_type')
    def _compute_total_due(self):
        for partner in self:
            if partner.partner_type == 'customer':
                partner.total_due = partner.total_sales_due
            elif partner.partner_type == 'vendor':
                partner.total_due = partner.total_purchases_due
            else:
                # Both
                partner.total_due = partner.total_sales_due - partner.total_purchases_due

    # ─── Validations ────────────────────────────────────────────────────────
    @api.constrains('phone')
    def _check_phone(self):
        for rec in self:
            if rec.phone:
                if len(rec.phone) != 11:
                    raise ValidationError('رقم الهاتف يجب أن يتكون من 11 رقماً بالضبط.')
                if not rec.phone.isdigit():
                    raise ValidationError('رقم الهاتف يجب أن يحتوي على أرقام فقط.')
