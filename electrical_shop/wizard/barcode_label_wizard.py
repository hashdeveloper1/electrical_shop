# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError, UserError


class EsBarcodeLabelWizard(models.TransientModel):
    """
    Wizard to select products and specify exact quantities of barcode labels to print.
    Supports single product printing as well as multi-product batch printing.
    """
    _name = 'es.barcode.label.wizard'
    _description = 'Print Product Barcode Labels Wizard'

    product_id = fields.Many2one(
        comodel_name='es.product',
        string='المنتج',
        required=True,
        ondelete='restrict',
    )
    barcode = fields.Char(
        string='الباركود',
        related='product_id.barcode',
        readonly=True,
    )
    code = fields.Char(
        string='كود المنتج',
        related='product_id.code',
        readonly=True,
    )
    sale_price = fields.Float(
        string='سعر البيع',
        related='product_id.sale_price',
        readonly=True,
    )
    qty_to_print = fields.Integer(
        string='عدد الملصقات المطلوب طباعتها',
        required=True,
        default=1,
    )
    line_ids = fields.One2many(
        comodel_name='es.barcode.label.line',
        inverse_name='wizard_id',
        string='منتجات إضافية للطباعة المجمعة',
    )

    @api.constrains('qty_to_print')
    def _check_qty(self):
        for rec in self:
            if rec.qty_to_print <= 0:
                raise ValidationError('عدد الملصقات يجب أن يكون أكبر من صفر.')

    def get_label_items(self):
        """Return list of (product_record, qty_count) pairs to be rendered in QWeb."""
        self.ensure_one()
        items = []
        if self.product_id and self.qty_to_print > 0:
            items.append((self.product_id, self.qty_to_print))
        for line in self.line_ids:
            if line.product_id and line.qty > 0:
                items.append((line.product_id, line.qty))
        return items

    def action_print_labels(self):
        """Trigger QWeb Barcode Label Report with batch validation."""
        self.ensure_one()
        items = self.get_label_items()
        if not items:
            raise UserError('يرجى تحديد منتج واحد على الأقل للطباعة.')

        for prod, _qty in items:
            if not prod.barcode:
                raise UserError(f'المنتج [{prod.name}] لا يحتوي على باركود مسجل!')

        return self.env.ref('electrical_shop.action_report_product_barcode').report_action(self)


class EsBarcodeLabelLine(models.TransientModel):
    """Auxiliary line for batch barcode label printing."""
    _name = 'es.barcode.label.line'
    _description = 'Barcode Label Line'

    wizard_id = fields.Many2one(
        comodel_name='es.barcode.label.wizard',
        string='المعالج',
        required=True,
        ondelete='cascade',
    )
    product_id = fields.Many2one(
        comodel_name='es.product',
        string='المنتج',
        required=True,
        ondelete='restrict',
    )
    qty = fields.Integer(
        string='العدد',
        required=True,
        default=1,
    )
