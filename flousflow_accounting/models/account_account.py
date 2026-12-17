from odoo import fields, models


class AccountAccount(models.Model):
    _inherit = "account.account"

    ff_allow_manual_cash_entry = fields.Boolean(
        string="Allow in manual journal entries",
        copy=False,
        help="Show this cash account in the journal items of manual entries. "
        "Enable only when direct entries to this account are intended.",
    )
