from odoo import fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    ff_credit_note_type = fields.Selection(
        selection=[
            ("price_discount", "Price Discount"),
            ("product_return", "Product Return"),
        ],
        string="Credit Note Type",
        default=False,
        index=True,
        copy=False,
        help="Select the credit note type manually.",
    )
