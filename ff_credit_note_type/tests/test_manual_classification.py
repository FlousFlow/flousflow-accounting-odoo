from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestManualCreditNoteClassification(AccountTestInvoicingCommon):
    def test_line_changes_preserve_manual_selection(self):
        journal = self.company_data["default_journal_sale"]
        revenue = self.company_data["default_account_revenue"]
        partner = self.env["res.partner"].create({"name": "Credit classification test"})
        product = self.env["product.product"].create({"name": "Test product"})
        line = {
            "product_id": product.id,
            "account_id": revenue.id,
            "quantity": 5,
            "price_unit": 100,
            "tax_ids": [(6, 0, [])],
        }
        original = self.env["account.move"].create({
            "move_type": "out_invoice", "journal_id": journal.id,
            "partner_id": partner.id, "invoice_line_ids": [(0, 0, line)],
        })
        credit = self.env["account.move"].create({
            "move_type": "out_refund", "journal_id": journal.id,
            "partner_id": partner.id, "reversed_entry_id": original.id,
            "invoice_line_ids": [(0, 0, dict(line, quantity=2))],
        })
        self.assertFalse(credit.ff_credit_note_type)
        self.assertFalse(credit._sab_is_product_credit_note())
        credit.ff_credit_note_type = "price_discount"
        credit.invoice_line_ids.write({"quantity": 3, "price_unit": 80})
        self.assertEqual(credit.ff_credit_note_type, "price_discount")
        self.assertFalse(credit._sab_is_product_credit_note())
        credit.ff_credit_note_type = "product_return"
        credit.invoice_line_ids.write({"quantity": 1, "price_unit": 60})
        self.assertEqual(credit.ff_credit_note_type, "product_return")
        self.assertTrue(credit._sab_is_product_credit_note())
