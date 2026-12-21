import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class AccountJournal(models.Model):
    _inherit = "account.journal"

    customer_invoice_prefix = fields.Char(
        string="بادئة فواتير العملاء",
        copy=False,
        help="Prefix for newly numbered customer invoices. Leave empty to use the standard sequence.",
    )

    @api.constrains("customer_invoice_prefix")
    def _check_customer_invoice_prefix(self):
        for journal in self:
            if journal.customer_invoice_prefix and re.search(r"[\d/]", journal.customer_invoice_prefix):
                raise ValidationError(self.env._("The invoice prefix cannot contain digits or slashes."))
