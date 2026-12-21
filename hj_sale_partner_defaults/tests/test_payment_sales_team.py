from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPaymentSalesTeam(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.team = cls.env["crm.team"].create({
            "name": "Payment team", "company_id": cls.company.id,
        })
        cls.customer = cls.env["res.partner"].with_company(cls.company).create({
            "name": "Payment customer", "team_id": cls.team.id,
        })
        cls.contact = cls.env["res.partner"].create({
            "name": "Payment contact", "parent_id": cls.customer.id,
            "type": "invoice",
        })
        cls.journal = cls.env["account.journal"].create({
            "name": "Payment test bank", "code": "HPTB", "type": "bank",
            "company_id": cls.company.id,
        })

    def test_existing_and_new_customer_payments(self):
        payment = self.env["account.payment"].create({
            "partner_id": self.contact.id, "partner_type": "customer",
            "payment_type": "inbound", "amount": 10,
            "journal_id": self.journal.id,
        })
        self.assertEqual(payment.sales_team_id, self.team)
        self.assertIn(payment, self.env["account.payment"].search([
            ("sales_team_id", "=", self.team.id),
        ]))
        other_team = self.env["crm.team"].create({
            "name": "Other payment team", "company_id": self.company.id,
        })
        self.customer.with_company(self.company).team_id = other_team
        self.assertEqual(payment.sales_team_id, other_team)

    def test_supplier_has_no_customer_team(self):
        payment = self.env["account.payment"].create({
            "partner_id": self.customer.id, "partner_type": "supplier",
            "payment_type": "outbound", "amount": 10,
            "journal_id": self.journal.id,
        })
        self.assertFalse(payment.sales_team_id)
