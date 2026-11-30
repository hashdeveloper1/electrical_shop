# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError, UserError


class EsDamagedItem(models.Model):
    """
    Tracks damaged or defective electrical goods.
    Upon confirmation, the specified quantity is strictly verified and deducted
    permanently from the selected location.
    """
    _name = 'es.damaged.item'
    _description = 'Damaged / Defective Electrical Item'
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
    product_id = fields.Many2one(
        comodel_name='es.product',
        string='المنتج التالف',
        required=True,
        ondelete='restrict',
        tracking=True,
        states={'deducted': [('readonly', True)]},
    )
    location_id = fields.Many2one(
        comodel_name='es.location',
        string='الموقع',
        required=True,
        ondelete='restrict',
        tracking=True,
        states={'deducted': [('readonly', True)]},
        help='الموقع الذي سيتم خصم الكمية التالفة منه.',
    )
    qty_damaged = fields.Float(
        string='الكمية التالفة',
        required=True,
        default=1.0,
        digits=(16, 2),
        tracking=True,
        states={'deducted': [('readonly', True)]},
    )
    reason = fields.Text(
        string='سبب الإتلاف / العيب',
        required=True,
        tracking=True,
        states={'deducted': [('readonly', True)]},
    )
    image = fields.Binary(
        string='صورة التلف / العيب',
        attachment=True,
        states={'deducted': [('readonly', True)]},
    )
    date = fields.Datetime(
        string='تاريخ التسجيل',
        default=fields.Datetime.now,
        readonly=True,
    )
    confirmed_date = fields.Datetime(
        string='تاريخ الخصم الفعلي',
        readonly=True,
    )
    user_id = fields.Many2one(
        comodel_name='res.users',
        string='المسؤول',
        default=lambda self: self.env.user,
        readonly=True,
    )
    confirmed_by_id = fields.Many2one(
        comodel_name='res.users',
        string='تم التأكيد بواسطة',
        readonly=True,
    )
    state = fields.Selection(
        selection=[
            ('draft', 'مسودة'),
            ('deducted', 'تم الخصم من المخزون'),
        ],
        default='draft',
        string='الحالة',
        tracking=True,
        copy=False,
    )

    available_qty = fields.Float(
        string='المتوفر حالياً بالموقع',
        compute='_compute_available_qty',
        digits=(16, 2),
    )

    # ─── Compute Methods ────────────────────────────────────────────────────
    @api.depends('product_id', 'location_id')
    def _compute_available_qty(self):
        for rec in self:
            if rec.product_id and rec.location_id:
                rec.available_qty = rec.product_id.get_qty_at_location(rec.location_id.id)
            else:
                rec.available_qty = 0.0

    # ─── CRUD Override: Sequence ────────────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                seq = self.env['ir.sequence'].next_by_code('es.damaged.item')
                vals['name'] = seq or 'DAM-00000'
        return super().create(vals_list)

    # ─── Validations ────────────────────────────────────────────────────────
    @api.constrains('qty_damaged')
    def _check_qty_positive(self):
        for rec in self:
            if rec.qty_damaged <= 0:
                raise ValidationError('الكمية التالفة يجب أن تكون أكبر من صفر.')

    # ─── Business Action ────────────────────────────────────────────────────
    def action_confirm(self):
        """
        Confirm damage record:
        Strict real-time verification of stock in location prior to deducting.
        """
        for rec in self:
            if rec.state != 'draft':
                raise UserError('تم خصم هذا السجل بالفعل.')

            if rec.qty_damaged <= 0:
                raise ValidationError('الكمية التالفة يجب أن تكون أكبر من صفر.')

            # Strict real-time check
            available = rec.product_id.get_qty_at_location(rec.location_id.id)
            if rec.qty_damaged > available:
                raise ValidationError(
                    f'لا يمكن إتمام الخصم!\n'
                    f'الكمية التالفة المطلوبة: {rec.qty_damaged}\n'
                    f'المتوفر الفعلي في [{rec.location_id.name}]: {available}'
                )

            # Deduct quantity
            rec.product_id._update_stock(rec.location_id.id, -rec.qty_damaged)

            rec.write({
                'state': 'deducted',
                'confirmed_date': fields.Datetime.now(),
                'confirmed_by_id': self.env.user.id,
            })

    def unlink(self):
        for rec in self:
            if rec.state == 'deducted':
                raise UserError(f'لا يمكن حذف سجل الإتلاف المؤكد [{rec.name}].')
        return super().unlink()
