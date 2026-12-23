from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged

from ..models.accounting_global_search import _search_amount


@tagged("post_install", "-at_install")
class TestAccountingGlobalSearch(AccountTestInvoicingCommon):
    def test_amount_formats(self):
        for text in ("1,234.50", "١٬٢٣٤٫٥٠", "1234.50"):
            self.assertEqual(_search_amount(text), 1234.5)
        self.assertIsNone(_search_amount("invoice 123"))
        self.assertIsNone(_search_amount("12,34"))

    def test_entry_and_line_search(self):
        data = self.company_data
        move = self.env["account.move"].create({
            "move_type": "entry",
            "journal_id": data["default_journal_misc"].id,
            "line_ids": [
                Command.create({"name": "Unique transfer description",
                                "account_id": data["default_account_expense"].id, "debit": 153.5}),
                Command.create({"name": "Offset",
                                "account_id": data["default_account_revenue"].id, "credit": 153.5}),
            ],
        })
        Move = self.env["account.move"]
        Line = self.env["account.move.line"]
        for term in ("Unique transfer description", "153.50", "١٥٣٫٥٠"):
            self.assertIn(move, Move.search([("id", "=", move.id),
                                             ("ff_accounting_global_search", "ilike", term)]))
        self.assertTrue(Line.search([("move_id", "=", move.id),
                                     ("ff_accounting_global_search", "ilike", "153.50")]))
