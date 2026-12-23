from odoo.tests import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval


@tagged("post_install", "-at_install")
class TestBookTransferNavigation(TransactionCase):
    def test_transfer_actions(self):
        action = self.env.ref("flousflow_accounting.action_book_transfers")
        domain = safe_eval(action.domain)
        self.assertEqual(action.res_model, "account.payment")
        self.assertIn(("is_internal_transfer", "=", True), domain)
        self.env["account.payment"].search(domain, limit=1)

        for xmlid in ("account.action_account_payments", "account.action_account_payments_payable"):
            domain = safe_eval(self.env.ref(xmlid).domain)
            self.assertIn(("is_internal_transfer", "=", False), domain)
            self.assertIn(("paired_internal_transfer_payment_id", "=", False), domain)
            self.env["account.payment"].search(domain, limit=1)
