from datetime import date
from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestInvoiceSequence(TransactionCase):
    def test_prefix_preserves_counter_and_refunds(self):
        journal = self.env["account.journal"].create({
            "name": "Invoice sequence test", "code": "HJIS", "type": "sale",
            "customer_invoice_prefix": "الفاتوره",
        })
        move = self.env["account.move"].new({
            "journal_id": journal.id, "company_id": journal.company_id.id,
            "move_type": "out_invoice", "date": date(2026, 12, 21),
        })
        with patch.object(type(move), "_get_last_sequence", return_value="الفات/2026/00754"):
            fmt, values = move._get_next_sequence_format()
            self.assertEqual(fmt.format(**dict(values, seq=values["seq"] + 1)), "الفاتوره/2026/00755")
            move.move_type = "out_refund"
            fmt, values = move._get_next_sequence_format()
            self.assertEqual(fmt.format(**dict(values, seq=values["seq"] + 1)), "الفات/2026/00755")

    def test_invalid_prefix(self):
        with self.assertRaises(ValidationError):
            self.env["account.journal"].create({
                "name": "Invalid prefix", "code": "HJIP", "type": "sale",
                "customer_invoice_prefix": "INV/2026",
            })
