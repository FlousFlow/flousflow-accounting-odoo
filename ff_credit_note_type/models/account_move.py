from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    ff_credit_note_type = fields.Selection(
        selection=[
            ('price_discount', 'Price Discount'),
            ('product_return', 'Product Return'),
        ],
        string='Credit Note Type',
        default='price_discount',
        index=True,
        copy=False,
        help=(
            'Classifies why this credit note was issued. This field is for '
            'accounting classification and search; it does not itself create '
            'a stock movement.'
        ),
    )

    @api.model_create_multi
    def create(self, vals_list):
        """Classify documents generated from completed stock returns."""
        for vals in vals_list:
            if (
                vals.get('move_type') in ('out_refund', 'in_refund')
                and vals.get('sab_created_from_stock_return')
            ):
                vals.setdefault('ff_credit_note_type', 'product_return')
        return super().create(vals_list)
