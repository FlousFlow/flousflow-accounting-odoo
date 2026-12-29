from dateutil.relativedelta import relativedelta
from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestInteractiveCustomerStatement(AccountTestInvoicingCommon):

    def test_open_items_use_cutoff_and_keep_customer_vendor_separate(self):
        invoice = self.init_invoice('out_invoice', partner=self.partner_a, amounts=[100.0],
                                    taxes=[], invoice_date='2025-02-10', post=True)
        credit = self.init_invoice('out_refund', partner=self.partner_a, amounts=[40.0],
                                   taxes=[], invoice_date='2025-02-20', post=True)
        bill = self.init_invoice('in_invoice', partner=self.partner_a, amounts=[25.0],
                                 taxes=[], invoice_date='2025-02-12', post=True)
        (invoice.line_ids | credit.line_ids).filtered(
            lambda line: line.account_id.account_type == 'asset_receivable'
        ).reconcile()
        report = self.env['report.flousflow_accounting.apr__report_partnerledger']
        partner_id = self.partner_a.commercial_partner_id.id
        early = report.get_statement_open_items([partner_id], '2025-02-15', ['receivable', 'payable'])[partner_id]
        late = report.get_statement_open_items([partner_id], '2025-02-28', ['receivable', 'payable'])[partner_id]
        self.assertAlmostEqual(next(g['total'] for g in early if g['kind'] == 'receivable'), 100.0)
        self.assertAlmostEqual(next(g['total'] for g in late if g['kind'] == 'receivable'), 60.0)
        self.assertAlmostEqual(next(g['total'] for g in late if g['kind'] == 'payable'), 25.0)
        self.assertTrue(bill)

    def test_partner_ledger_statement_uses_customer_statement_pdf(self):
        self.init_invoice('out_invoice', partner=self.partner_a, amounts=[80.0], taxes=[],
                          invoice_date='2025-02-15', post=True)
        wizard = self.env['account.report.partner.ledger'].create({
            'document_type': 'statement',
            'result_selection': 'customer',
            'date_from': '2025-02-01',
            'date_to': '2025-02-28',
            'partner_ids': [(6, 0, self.partner_a.ids)],
        })
        action = wizard.check_report()
        self.assertEqual(action['report_name'], 'flousflow_accounting.ff_partner_ledger_statement')
        recipient = self.env['account.common.report'].browse(action['context']['active_ids'])
        filters = recipient.customer_statement_filters
        self.assertEqual(filters['account_scopes'], ['receivable'])
        self.assertEqual(filters['partner_ids'], self.partner_a.ids)
        self.assertEqual(filters['custom_date_to'], '2025-02-28')
        html, _ = self.env['ir.actions.report']._render_qweb_html(
            action['report_name'], recipient.ids,
        )
        self.assertIn(self.partner_a.commercial_partner_id.name.encode(), html)
        self.assertIn(b'Closing Balance', html)
        self.assertNotIn(b'/th&gt;', html)
        self.assertNotIn(b'/strong&gt;', html)

    def test_partner_ledger_confirmation_keeps_confirmation_report(self):
        wizard = self.env['account.report.partner.ledger'].create({
            'document_type': 'balance_confirmation',
            'date_from': '2025-02-01',
            'date_to': '2025-02-28',
            'partner_ids': [(6, 0, self.partner_a.ids)],
        })
        action = wizard.check_report()
        self.assertEqual(action['report_name'], 'flousflow_accounting.ff_partner_confirmation')

    def test_partner_print_without_dates_uses_statement_template(self):
        self.init_invoice('out_invoice', partner=self.partner_a, amounts=[80.0], taxes=[],
                          invoice_date='2025-02-15', post=True)
        wizard = self.env['account.report.partner.ledger'].create({
            'document_type': 'statement',
            'result_selection': 'customer',
            'partner_ids': [(6, 0, self.partner_a.ids)],
        })
        action = wizard.check_report()
        self.assertEqual(action['report_name'], 'flousflow_accounting.ff_partner_ledger_statement')
        recipient = self.env['account.common.report'].browse(action['context']['active_ids'])
        filters = recipient.customer_statement_filters
        self.assertTrue(filters['custom_date_from'])
        self.assertTrue(filters['custom_date_to'])

    def test_default_period_matches_the_enterprise_previous_month(self):
        today = fields.Date.context_today(self.env.company)
        expected_to = today.replace(day=1) - relativedelta(days=1)
        expected_from = expected_to.replace(day=1)

        result = self.env['report.flousflow_accounting.apr__customer_statement_data'].get_interactive_data()

        self.assertEqual(result['period_type'], 'month')
        self.assertEqual(result['date_from'], fields.Date.to_string(expected_from))
        self.assertEqual(result['date_to'], fields.Date.to_string(expected_to))

    def test_statement_debit_credit_include_net_opening(self):
        self.init_invoice('out_invoice', partner=self.partner_a, amounts=[100.0], taxes=[],
                          invoice_date='2025-01-15', post=True)
        self.init_invoice('out_invoice', partner=self.partner_a, amounts=[80.0], taxes=[],
                          invoice_date='2025-02-10', post=True)
        self.init_invoice('out_refund', partner=self.partner_a, amounts=[30.0], taxes=[],
                          invoice_date='2025-02-20', post=True)
        report = self.env['report.flousflow_accounting.apr__customer_statement_data']
        result = report.get_interactive_data(
            period_type='custom', custom_date_from='2025-02-01', custom_date_to='2025-02-28',
            account_scopes=['receivable'], partner_ids=self.partner_a.commercial_partner_id.ids,
            target_move='posted',
        )
        partner = result['partners'][0]
        self.assertAlmostEqual(partner['debit'], 180.0)
        self.assertAlmostEqual(partner['credit'], 30.0)
        self.assertAlmostEqual(partner['amount'], 150.0)
        self.assertEqual(
            [line['running_balance'] for line in partner['lines']],
            [100.0, 180.0, 150.0],
        )
        self.assertAlmostEqual(result['total_debit'], 180.0)
        self.assertAlmostEqual(result['total_credit'], 30.0)
        for line in partner['lines']:
            self.assertAlmostEqual(line['debit'] - line['credit'], line['amount'])

        from io import BytesIO
        from zipfile import ZipFile
        from odoo.addons.flousflow_accounting.legacy.accounting_pdf_reports.controllers.customer_statement import (
            build_customer_statement_xlsx,
        )
        workbook = build_customer_statement_xlsx(
            result, ['receivable'], 'unit', self.env.company.currency_id, {},
        )
        with ZipFile(BytesIO(workbook)) as archive:
            strings = archive.read('xl/sharedStrings.xml')
            self.assertIn(b'Debit', strings)
            self.assertIn(b'Credit', strings)

    def test_period_partner_state_and_tag_filters(self):
        self.init_invoice('out_invoice', partner=self.partner_a, amounts=[100.0], taxes=[],
                          invoice_date='2025-02-10', post=True)
        self.init_invoice('out_invoice', partner=self.partner_b, amounts=[200.0], taxes=[],
                          invoice_date='2025-02-11', post=True)
        tag = self.env['res.partner.category'].create({'name': 'Statement Test'})
        self.partner_a.category_id = [(4, tag.id)]
        report = self.env['report.flousflow_accounting.apr__customer_statement_data']

        result = report.get_interactive_data(
            period_type='custom', custom_date_from='2025-02-01', custom_date_to='2025-02-28',
            account_scopes=['receivable'], partner_ids=[self.partner_a.commercial_partner_id.id],
            partner_tag_ids=[tag.id], target_move='posted',
        )
        self.assertEqual(result['line_count'], 1)
        self.assertEqual(result['partners'][0]['id'], self.partner_a.commercial_partner_id.id)
        self.assertEqual(result['partners'][0]['lines'][0]['amount'], 100.0)
        self.assertEqual(result['date_from'], '2025-02-01')
        self.assertEqual(result['date_to'], '2025-02-28')

        without_tag_match = report.get_interactive_data(
            period_type='custom', custom_date_from='2025-02-01', custom_date_to='2025-02-28',
            account_scopes=['receivable'], partner_ids=[self.partner_b.commercial_partner_id.id],
            partner_tag_ids=[tag.id], target_move='posted',
        )
        self.assertEqual(without_tag_match['line_count'], 0)

    def test_posted_statement_reports_draft_entries_before_or_in_period(self):
        self.init_invoice('out_invoice', partner=self.partner_a, amounts=[100.0], taxes=[],
                          invoice_date='2025-01-15', post=False)
        self.init_invoice('out_invoice', partner=self.partner_b, amounts=[200.0], taxes=[],
                          invoice_date='2025-03-15', post=False)
        report = self.env['report.flousflow_accounting.apr__customer_statement_data']

        posted = report.get_interactive_data(
            period_type='custom', custom_date_from='2025-02-01', custom_date_to='2025-02-28',
            account_scopes=['receivable'], target_move='posted',
        )
        all_entries = report.get_interactive_data(
            period_type='custom', custom_date_from='2025-02-01', custom_date_to='2025-02-28',
            account_scopes=['receivable'], target_move='all',
        )

        self.assertEqual(posted['draft_count'], 1)
        self.assertEqual(all_entries['draft_count'], 0)

    def test_access_and_filter_validation(self):
        report = self.env['report.flousflow_accounting.apr__customer_statement_data']
        with self.assertRaises(ValidationError):
            report.get_interactive_data(account_scopes=['invalid'])
        user = new_test_user(
            self.env, login='statement_no_account', groups='base.group_user',
            company_id=self.env.company.id,
        )
        with self.assertRaises(AccessError):
            report.with_user(user).get_interactive_data()

    def test_vendor_statement_keeps_enterprise_payable_sign(self):
        vendor = self.env['res.partner'].create({'name': 'Statement Vendor', 'supplier_rank': 1})
        self.init_invoice('in_invoice', partner=vendor, amounts=[125.0], taxes=[],
                          invoice_date='2025-02-12', post=True)
        result = self.env['report.flousflow_accounting.apr__customer_statement_data'].get_interactive_data(
            period_type='custom', custom_date_from='2025-02-01', custom_date_to='2025-02-28',
            account_scopes=['payable'], partner_ids=[vendor.commercial_partner_id.id], target_move='posted',
        )
        self.assertEqual(result['line_count'], 1)
        self.assertEqual(result['partners'][0]['lines'][0]['amount'], -125.0)
        self.assertEqual(result['partners'][0]['lines'][0]['amount_currency'], -125.0)
        self.assertEqual(result['partners'][0]['amount'], -125.0)

    def test_vendor_statement_matches_enterprise_fiscal_year_balances(self):
        vendors = {
            'Gemini Furniture': 3095.50,
            'Ready Mat': 6936.00,
        }
        for name, amount in vendors.items():
            vendor = self.env['res.partner'].create({'name': name, 'supplier_rank': 1})
            self.init_invoice('in_invoice', partner=vendor, amounts=[amount], taxes=[],
                              invoice_date='2026-05-15', post=True)

        result = self.env['report.flousflow_accounting.apr__customer_statement_data'].get_interactive_data(
            period_type='fiscal_year', period_anchor='2026-10-29',
            account_scopes=['payable'], target_move='posted',
        )
        balances = {partner['name']: partner['amount'] for partner in result['partners']}
        self.assertEqual(balances, {'Gemini Furniture': -3095.50, 'Ready Mat': -6936.00})
        self.assertEqual(sum(balances.values()), -10031.50)

    def test_print_and_send_preserve_report_filters(self):
        invoice = self.init_invoice('out_invoice', partner=self.partner_a, amounts=[80.0], taxes=[],
                                    invoice_date='2025-02-15', post=True)
        filters = {
            'period_type': 'custom',
            'custom_date_from': '2025-02-01',
            'custom_date_to': '2025-02-28',
            'account_scopes': ['receivable'],
            'partner_ids': [self.partner_a.commercial_partner_id.id],
            'partner_tag_ids': [],
            'target_move': 'posted',
            'scale': 'unit',
        }
        report = self.env['report.flousflow_accounting.apr__customer_statement_data']

        print_action = report.get_print_action(filters)
        self.assertEqual(print_action['report_name'], 'flousflow_accounting.apr__report_customer_statement')
        html, _report_type = self.env['ir.actions.report']._render_qweb_html(
            print_action['report_name'], print_action['context']['active_ids'],
        )
        self.assertIn(invoice.name.encode(), html)
        self.assertIn(b'80.00', html)

        send_action = report.get_send_action(filters)
        context = send_action['context']
        self.assertEqual(send_action['res_model'], 'mail.compose.message')
        recipients = self.env[context['default_model']].browse(context['default_res_ids'])
        self.assertEqual(recipients.mapped('customer_statement_partner_id'), self.partner_a.commercial_partner_id)
        self.assertEqual(context['default_composition_mode'], 'comment')
        self.assertIn(
            self.env.ref('flousflow_accounting.apr__action_report_customer_statement'),
            self.env.ref('flousflow_accounting.apr__email_template_customer_statement').report_template_ids,
        )
        composer = self.env['mail.compose.message'].with_context(context).create({})
        self.assertTrue(composer.attachment_ids)
        self.assertIn(invoice.name.encode(), bytes(composer.attachment_ids[0].raw))

    def test_bulk_print_renders_all_selected_partners_in_one_report(self):
        first_invoice = self.init_invoice(
            'out_invoice', partner=self.partner_a, amounts=[80.0], taxes=[],
            invoice_date='2025-02-15', post=True,
        )
        second_invoice = self.init_invoice(
            'out_invoice', partner=self.partner_b, amounts=[120.0], taxes=[],
            invoice_date='2025-02-16', post=True,
        )
        filters = {
            'period_type': 'custom',
            'custom_date_from': '2025-02-01',
            'custom_date_to': '2025-02-28',
            'account_scopes': ['receivable'],
            'partner_ids': [
                self.partner_a.commercial_partner_id.id,
                self.partner_b.commercial_partner_id.id,
            ],
            'partner_tag_ids': [],
            'target_move': 'posted',
            'scale': 'unit',
        }
        report = self.env['report.flousflow_accounting.apr__customer_statement_data']
        action = report.get_print_action(filters)
        recipient_ids = action['context']['active_ids']
        self.assertEqual(len(recipient_ids), 1)
        recipient = self.env['account.common.report'].browse(recipient_ids)
        self.assertTrue(recipient.customer_statement_filters['print_all_partners'])

        html, _report_type = self.env['ir.actions.report']._render_qweb_html(
            action['report_name'], recipient_ids,
        )
        self.assertIn(first_invoice.name.encode(), html)
        self.assertIn(second_invoice.name.encode(), html)
        self.assertIn(b'Grand Total', html)

