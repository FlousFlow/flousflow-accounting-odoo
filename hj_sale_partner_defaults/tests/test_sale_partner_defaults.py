from odoo.tests import Form, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestSalePartnerDefaults(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.plan = cls.env["account.analytic.plan"].create({"name": "Sales branch test"})
        cls.analytic = cls.env["account.analytic.account"].create({
            "name": "Branch test", "plan_id": cls.plan.id, "company_id": cls.company.id,
        })
        cls.team = cls.env["crm.team"].create({"name": "Branch team", "company_id": cls.company.id})
        cls.warehouse = cls.env["stock.warehouse"].create({
            "name": "Branch warehouse", "code": "HJDF", "company_id": cls.company.id,
        })
        cls.salesperson = cls.env.ref("base.user_admin")
        cls.partner = cls.env["res.partner"].with_company(cls.company).create({
            "name": "Branch customer", "analytic_account_id": cls.analytic.id,
            "team_id": cls.team.id, "user_id": cls.salesperson.id,
            "warehouse_id": cls.warehouse.id,
        })
        cls.product = cls.env["product.product"].create({"name": "Branch product", "type": "service"})

    def test_create_and_invoice_line(self):
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 1})],
        })
        self.assertEqual(order.analytic_account_id, self.analytic)
        self.assertEqual(order.team_id, self.team)
        self.assertEqual(order.user_id, self.salesperson)
        self.assertEqual(order.warehouse_id, self.warehouse)
        distribution = {str(self.analytic.id): 100.0}
        self.assertEqual(order.order_line.analytic_distribution, distribution)
        self.company.sab_auto_invoice_on_sale_confirmation = False
        order.action_confirm()
        invoice = order._create_invoices()
        self.assertEqual(invoice.invoice_line_ids.analytic_distribution, distribution)

    def test_form_customer_selection(self):
        form = Form(self.env["sale.order"])
        form.partner_id = self.partner
        self.assertEqual(form.analytic_account_id, self.analytic)
        self.assertEqual(form.team_id, self.team)
        self.assertEqual(form.user_id, self.salesperson)
        self.assertEqual(form.warehouse_id, self.warehouse)

    def test_explicit_values_and_draft_change(self):
        other = self.env["account.analytic.account"].create({
            "name": "Manual branch", "plan_id": self.plan.id, "company_id": self.company.id,
        })
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id, "analytic_account_id": other.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 1})],
        })
        self.assertEqual(order.analytic_account_id, other)
        order.write({"analytic_account_id": self.analytic.id})
        self.assertEqual(order.order_line.analytic_distribution, {str(self.analytic.id): 100.0})
        order.write({"team_id": False, "warehouse_id": self.warehouse.id})
        self.assertFalse(order.team_id)

    def test_partner_change(self):
        order = self.env["sale.order"].create({
            "partner_id": self.env["res.partner"].create({"name": "Initial customer"}).id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 1})],
        })
        order.write({"partner_id": self.partner.id})
        self.assertEqual(order.analytic_account_id, self.analytic)
        self.assertEqual(order.team_id, self.team)
        self.assertEqual(order.warehouse_id, self.warehouse)
        self.assertEqual(order.order_line.analytic_distribution, {str(self.analytic.id): 100.0})

    def test_preserve_manual_line_distribution(self):
        other = self.env["account.analytic.account"].create({
            "name": "Split branch", "plan_id": self.plan.id, "company_id": self.company.id,
        })
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 1})],
        })
        split = {str(self.analytic.id): 60.0, str(other.id): 40.0}
        order.order_line.analytic_distribution = split
        order.write({"analytic_account_id": other.id})
        self.assertEqual(order.order_line.analytic_distribution, split)
