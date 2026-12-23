from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestCreditLimitBlock(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.write({
            'account_use_credit_limit': True,
            'credit_limit_block': True,
            'credit_limit_scope': 'global',
            'account_credit_limit': 1000.0,
        })
        cls.partner_a.with_company(cls.company).credit_limit = 1000.0
        cls.accountant = new_test_user(
            cls.env, login='credit_accountant', groups='base.group_user,account.group_account_user',
            company_id=cls.company.id)
        cls.salesperson = new_test_user(
            cls.env,
            login='customer_credit_salesperson',
            groups='base.group_user,sales_team.group_sale_salesman',
            company_id=cls.company.id,
        )
        cls.sale_product = cls.env['product.product'].create({
            'name': 'Customer credit limit sale product',
            'type': 'service',
            'list_price': 100.0,
            'taxes_id': [Command.clear()],
        })

    def _sale_order(self, amount):
        return self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'user_id': self.salesperson.id,
            'company_id': self.company.id,
            'order_line': [Command.create({
                'product_id': self.sale_product.id,
                'product_uom_qty': amount / 100.0,
                'price_unit': 100.0,
                'tax_ids': [Command.clear()],
            })],
        })

    def _invoice(self, amount, partner=None):
        return self.init_invoice('out_invoice', partner=partner or self.partner_a,
                                 invoice_date='2026-03-01', amounts=[amount])

    def test_sales_order_over_customer_limit_is_refused_at_confirmation(self):
        order = self._sale_order(1200.0)
        with self.assertRaisesRegex(UserError, '(?i)credit limit'):
            order.with_user(self.salesperson).action_confirm()
        self.assertEqual(order.state, 'draft')

    def test_sales_order_counts_existing_receivable_exposure(self):
        self.company.credit_limit_block = False
        self._invoice(600.0).action_post()
        self.company.credit_limit_block = True
        order = self._sale_order(500.0)
        with self.assertRaisesRegex(UserError, '(?i)credit limit'):
            order.with_user(self.salesperson).action_confirm()
        self.assertEqual(order.state, 'draft')

    def test_sales_permission_allows_override_and_logs_it(self):
        self.env.ref('flousflow_accounting.group_sales_customer_credit_limit_override').write({
            'user_ids': [Command.link(self.env.user.id)],
        })
        order = self._sale_order(1200.0)
        order.action_confirm()
        self.assertEqual(order.state, 'sale')
        override_message = order.message_ids.filtered(
            lambda message: 'Credit limit override used by' in (message.body or '')
        )
        self.assertEqual(len(override_message), 1)

    def test_an_invoice_over_the_limit_is_refused(self):
        invoice = self._invoice(1500.0)
        self.assertTrue(invoice.partner_credit_warning)
        with self.assertRaisesRegex(UserError, 'credit limit'):
            invoice.with_user(self.accountant).action_post()
        self.assertEqual(invoice.state, 'draft')

    def test_an_invoice_under_the_limit_is_posted(self):
        invoice = self._invoice(400.0)
        invoice.with_user(self.accountant).action_post()
        self.assertEqual(invoice.state, 'posted')

        # what is already owed counts: the next invoice goes over the limit
        second = self._invoice(900.0)
        with self.assertRaisesRegex(UserError, 'credit limit'):
            second.with_user(self.accountant).action_post()

    def test_a_manager_posts_over_the_limit_and_it_is_logged(self):
        invoice = self._invoice(1500.0)
        self.assertTrue(self.env.user.has_group('flousflow_accounting.acc__group_credit_limit_override'))
        invoice.action_post()
        self.assertEqual(invoice.state, 'posted')
        message = invoice.message_ids.filtered(lambda message: 'credit limit' in (message.body or ''))
        self.assertEqual(len(message), 1)
        self.assertEqual(message.author_id, self.env.user.partner_id)

    def test_nothing_is_blocked_without_the_setting(self):
        self.company.credit_limit_block = False
        self._invoice(1500.0).with_user(self.accountant).action_post()

        # the limits of Odoo turned off: no warning and no block either
        self.company.write({'credit_limit_block': True, 'account_use_credit_limit': False})
        invoice = self._invoice(5000.0)
        self.assertFalse(invoice.partner_credit_warning)
        invoice.with_user(self.accountant).action_post()
        self.assertEqual(invoice.state, 'posted')

    def test_only_the_customer_invoices_are_checked(self):
        bill = self.init_invoice('in_invoice', partner=self.partner_a, invoice_date='2026-03-01',
                                 amounts=[9000.0])
        bill.with_user(self.accountant).action_post()
        self.assertEqual(bill.state, 'posted')

        refund = self.init_invoice('out_refund', partner=self.partner_a, invoice_date='2026-03-01',
                                   amounts=[9000.0])
        refund.with_user(self.accountant).action_post()
        self.assertEqual(refund.state, 'posted')

    def test_a_customer_without_a_limit_is_not_blocked(self):
        self.company.credit_limit_scope = 'partner'
        partner = self.env['res.partner'].create({'name': 'No Limit', 'credit_limit': 0.0})
        self._invoice(9000.0, partner=partner).with_user(self.accountant).action_post()

    def test_a_group_of_invoices_stops_on_the_one_over_the_limit(self):
        invoices = self._invoice(400.0) | self._invoice(900.0)
        with self.assertRaisesRegex(UserError, 'credit limit'):
            invoices.with_user(self.accountant).action_post()
        self.assertEqual(set(invoices.mapped('state')), {'draft'})

    def test_global_scope_allows_a_partner_specific_override(self):
        self.partner_a.with_company(self.company).credit_limit = 2500.0
        invoice = self._invoice(1500.0)
        invoice.with_user(self.accountant).action_post()
        self.assertEqual(invoice.state, 'posted')

    def test_global_scope_uses_the_company_default_without_an_override(self):
        invoice = self._invoice(1500.0)
        with self.assertRaisesRegex(UserError, 'credit limit'):
            invoice.with_user(self.accountant).action_post()

    def test_partner_scope_uses_the_contact_specific_value(self):
        self.company.credit_limit_scope = 'partner'
        self.partner_a.with_company(self.company).credit_limit = 2500.0
        invoice = self._invoice(1500.0)
        invoice.with_user(self.accountant).action_post()
        self.assertEqual(invoice.state, 'posted')
