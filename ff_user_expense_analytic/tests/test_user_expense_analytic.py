from odoo import fields
from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestUserExpenseAnalytic(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.plan = cls.env['account.analytic.plan'].create({'name': 'Expense department'})
        cls.analytic = cls.env['account.analytic.account'].create({
            'name': 'Operations', 'plan_id': cls.plan.id,
            'company_id': cls.env.company.id,
        })
        cls.mapping = cls.env['ff.user.expense.analytic'].create({
            'user_id': cls.env.user.id,
            'company_id': cls.env.company.id,
            'analytic_account_id': cls.analytic.id,
        })

    def _make_bill(self):
        return self.env['account.move'].create({
            'move_type': 'in_invoice',
            'invoice_date': fields.Date.today(),
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'Expense',
                'account_id': self.company_data['default_account_expense'].id,
                'quantity': 1,
                'price_unit': 100,
                'tax_ids': [(5, 0, 0)],
            })],
        })

    def test_bill_posting(self):
        bill = self._make_bill()
        bill.action_post()
        self.assertEqual(bill.invoice_line_ids.analytic_distribution, {str(self.analytic.id): 100.0})
        payable = bill.line_ids.filtered(lambda line: line.account_id.account_type == 'liability_payable')
        self.assertFalse(payable.analytic_distribution)

    def test_unmapped_user(self):
        self.mapping.unlink()
        bill = self._make_bill()
        bill.action_post()
        self.assertFalse(bill.invoice_line_ids.analytic_distribution)

    def test_existing_plan_preserved(self):
        other = self.env['account.analytic.account'].create({
            'name': 'Manual allocation', 'plan_id': self.plan.id,
            'company_id': self.env.company.id,
        })
        bill = self._make_bill()
        bill.invoice_line_ids.analytic_distribution = {str(other.id): 100.0}
        bill.action_post()
        self.assertEqual(bill.invoice_line_ids.analytic_distribution, {str(other.id): 100.0})

    def test_journal_expense_line(self):
        expense = self.company_data['default_account_expense']
        payable = self.company_data['default_account_payable']
        move = self.env['account.move'].create({
            'move_type': 'entry',
            'line_ids': [
                (0, 0, {'name': 'Expense', 'account_id': expense.id, 'debit': 100}),
                (0, 0, {'name': 'Payable', 'account_id': payable.id,
                        'partner_id': self.partner_a.id, 'credit': 100}),
            ],
        })
        move.action_post()
        expense_line = move.line_ids.filtered(lambda line: line.account_id == expense)
        self.assertEqual(expense_line.analytic_distribution, {str(self.analytic.id): 100.0})
        self.assertFalse((move.line_ids - expense_line).analytic_distribution)

    def test_other_plan_preserved(self):
        other_plan = self.env['account.analytic.plan'].create({'name': 'Projects'})
        project = self.env['account.analytic.account'].create({
            'name': 'Project A', 'plan_id': other_plan.id,
            'company_id': self.env.company.id,
        })
        bill = self._make_bill()
        bill.invoice_line_ids.analytic_distribution = {str(project.id): 100.0}
        bill.action_post()
        self.assertEqual(
            bill.invoice_line_ids.analytic_distribution,
            {f'{project.id},{self.analytic.id}': 100.0},
        )
