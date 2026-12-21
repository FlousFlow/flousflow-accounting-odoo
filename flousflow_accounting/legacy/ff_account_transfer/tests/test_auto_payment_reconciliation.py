from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestAutomaticPaymentReconciliation(AccountTestInvoicingCommon):
    """Payments created outside an invoice must still clear open documents."""

    @classmethod
    def setup_independent_company(cls, **kwargs):
        # The shared training database enables a required-phone duplicate
        # detector; reuse its configured company instead of creating a test
        # company without contact data.
        return cls.env.company

    def _invoice(self, move_type, amount, invoice_date='2026-01-10'):
        account_type = 'expense' if move_type == 'in_invoice' else 'income'
        account = self.env['account.account'].search([
            ('account_type', '=', account_type),
            ('active', '=', True),
            ('company_ids', 'in', self.env.company.id),
        ], limit=1)
        self.assertTrue(account, 'An active income or expense account is required.')
        return self._create_invoice(
            move_type=move_type,
            partner_id=self.partner_a,
            invoice_line_ids=[self._prepare_invoice_line(
                name='Payment test', price_unit=amount, account_id=account, tax_ids=[],
            )],
            invoice_date=invoice_date,
            post=True,
        )

    def _payment(self, payment_type, partner_type, amount, date='2026-01-20'):
        payment = self.env['account.payment'].with_context(force_payment_move=True).create({
            'payment_type': payment_type,
            'partner_type': partner_type,
            'partner_id': self.partner_a.id,
            'amount': amount,
            'date': date,
            'journal_id': self.company_data['default_journal_cash'].id,
        })
        payment.action_post()
        return payment

    def test_customer_payment_allocates_oldest_invoices_and_leaves_credit(self):
        oldest = self._invoice('out_invoice', 100.0, invoice_date='2026-01-01')
        newest = self._invoice('out_invoice', 80.0, invoice_date='2026-01-15')
        payment = self._payment('inbound', 'customer', 150.0)

        self.assertAlmostEqual(oldest.amount_residual, 0.0)
        self.assertEqual(newest.payment_state, 'partial')
        self.assertAlmostEqual(newest.amount_residual, 30.0)
        self.assertTrue(payment.move_id.line_ids.filtered(
            lambda line: line.account_id.account_type == 'asset_receivable'
        ).mapped('reconciled'))

    def test_vendor_payment_allocates_open_bill(self):
        bill = self._invoice('in_invoice', 125.0, invoice_date='2026-01-01')
        payment = self._payment('outbound', 'supplier', 125.0)

        self.assertAlmostEqual(bill.amount_residual, 0.0)
        self.assertTrue(payment.move_id.line_ids.filtered(
            lambda line: line.account_id.account_type == 'liability_payable'
        ).mapped('reconciled'))

    def test_register_vendor_payments_only_reconcile_selected_bill(self):
        older = self._invoice('in_invoice', 200.0, invoice_date='2026-01-01')
        selected = self._invoice('in_invoice', 125.0, invoice_date='2026-01-15')
        for amount, remaining in ((50.0, 75.0), (75.0, 0.0)):
            wizard = self.env['account.payment.register'].with_context(
                active_model='account.move', active_ids=selected.ids,
                force_payment_move=True,
            ).create({
                'amount': amount,
                'journal_id': self.company_data['default_journal_cash'].id,
            })
            wizard.action_create_payments()
            self.assertAlmostEqual(selected.amount_residual, remaining)
            self.assertAlmostEqual(older.amount_residual, 200.0)

    def test_register_customer_payment_only_reconciles_selected_invoice(self):
        older = self._invoice('out_invoice', 200.0, invoice_date='2026-01-01')
        selected = self._invoice('out_invoice', 125.0, invoice_date='2026-01-15')
        wizard = self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=selected.ids,
            force_payment_move=True,
        ).create({
            'amount': 125.0,
            'journal_id': self.company_data['default_journal_cash'].id,
        })
        wizard.action_create_payments()
        self.assertAlmostEqual(selected.amount_residual, 0.0)
        self.assertAlmostEqual(older.amount_residual, 200.0)

    def test_pos_payment_leaves_reconciliation_to_session(self):
        invoice = self._invoice('out_invoice', 125.0, invoice_date='2026-01-01')
        config = self.env['pos.config'].sudo().create({'name': 'Payment reconciliation test'})
        session = self.env['pos.session'].sudo().create({'config_id': config.id})
        payment = self.env['account.payment'].with_context(force_payment_move=True).create({
            'payment_type': 'inbound',
            'partner_type': 'customer',
            'partner_id': self.partner_a.id,
            'amount': 125.0,
            'journal_id': self.company_data['default_journal_cash'].id,
            'pos_session_id': session.id,
        })
        payment.action_post()
        self.assertAlmostEqual(invoice.amount_residual, 125.0)
        receivable = payment.move_id.line_ids.filtered(
            lambda line: line.account_id.account_type == 'asset_receivable'
        )
        self.assertTrue(receivable)
        self.assertFalse(any(receivable.mapped('reconciled')))
