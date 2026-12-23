import re
import unicodedata

from odoo import fields, models
from odoo.fields import Domain


def _search_amount(value):
    """Parse a displayed amount, including Arabic digits and separators."""
    text = str(value).strip().replace("٬", ",").replace("٫", ".")
    text = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
    if not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", text):
        return None
    amount = float(text.replace(",", ""))
    return amount if abs(amount) < 1e15 else None


class AccountMove(models.Model):
    _inherit = "account.move"

    ff_accounting_global_search = fields.Char(
        compute="_compute_ff_accounting_global_search",
        search="_search_ff_accounting_global_search",
    )

    def _compute_ff_accounting_global_search(self):
        for record in self:
            record.ff_accounting_global_search = False

    def _search_ff_accounting_global_search(self, operator, value):
        if operator != "ilike" or not isinstance(value, str):
            return NotImplemented
        domains = [
            Domain(field, "ilike", value)
            for field in ("name", "ref", "partner_id", "invoice_origin",
                          "payment_reference", "line_ids.name", "narration")
        ]
        amount = _search_amount(value)
        if amount is not None:
            domains.append(Domain("amount_total", "=", amount))
        return Domain.OR(domains)


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    ff_accounting_global_search = fields.Char(
        compute="_compute_ff_accounting_global_search",
        search="_search_ff_accounting_global_search",
    )

    def _compute_ff_accounting_global_search(self):
        for record in self:
            record.ff_accounting_global_search = False

    def _search_ff_accounting_global_search(self, operator, value):
        if operator != "ilike" or not isinstance(value, str):
            return NotImplemented
        domains = [
            Domain(field, "ilike", value)
            for field in ("name", "ref", "account_id", "partner_id",
                          "move_id.name", "move_id.ref")
        ]
        amount = _search_amount(value)
        if amount is not None:
            domains.extend(Domain(field, "=", amount) for field in ("debit", "credit", "balance", "move_id.amount_total"))
        return Domain.OR(domains)
