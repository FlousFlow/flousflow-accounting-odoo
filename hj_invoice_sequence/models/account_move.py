from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _get_next_sequence_format(self):
        self.ensure_one()
        format_string, values = super()._get_next_sequence_format()
        prefix = self.journal_id.customer_invoice_prefix
        # Preserve Odoo's year, counter, padding and locking for annual sequences.
        if (
            self.move_type == "out_invoice"
            and prefix
            and values.get("year_length") == 4
            and values.get("prefix1", "").endswith("/")
        ):
            values["prefix1"] = prefix + "/"
        return format_string, values
