from odoo.tests import HttpCase, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestInteractiveTrialBalance(AccountTestInvoicingCommon):

    def test_interactive_trial_balance_reconciles_period_and_opening(self):
        self.init_invoice('out_invoice', partner=self.partner_a, amounts=[100.0], taxes=[],
                          invoice_date='2025-01-10', post=True)
        self.init_invoice('out_invoice', partner=self.partner_a, amounts=[200.0], taxes=[],
                          invoice_date='2025-02-05', post=True)
        report = self.env['report.flousflow_accounting.apr__report_trialbalance']
        result = report.get_interactive_data(
            'custom', '2025-02-01', '2025-02-01', '2025-02-28', 'posted', False, 'all', True, False
        )
        receivable = self.partner_a.property_account_receivable_id
        line = next(item for item in result['lines'] if item['account_id'] == receivable.id)
        self.assertEqual(line['opening_balance'], 100.0)
        self.assertEqual(line['debit'], 200.0)
        self.assertEqual(line['credit'], 0.0)
        self.assertEqual(line['balance'], 300.0)
        self.assertEqual(line['debit_cmp'], 100.0)
        self.assertEqual(line['balance_cmp'], 100.0)
        self.assertAlmostEqual(result['totals']['debit'], result['totals']['credit'])
        self.assertAlmostEqual(result['totals']['balance'], 0.0)
        cash_basis_result = report.get_interactive_data(
            'custom', '2025-02-01', '2025-02-01', '2025-02-28', 'posted', False, 'all', False, True
        )
        self.assertTrue(cash_basis_result['cash_basis'])

        wizard = self.env['account.balance.report'].create({'cash_basis': True})
        used_context = wizard._build_contexts({'form': {
            'journal_ids': wizard.journal_ids.ids,
            'target_move': 'posted',
            'date_from': False,
            'date_to': False,
            'company_id': [self.env.company.id],
        }})
        self.assertTrue(used_context['tax_exigible'])


@tagged('post_install', '-at_install')
class TestInteractiveTrialBalanceTour(HttpCase):

    def test_trial_balance_period_comparison_and_filters(self):
        action = self.env.ref('flousflow_accounting.apr__action_interactive_trial_balance')
        self.start_tour(
            f'/odoo/action-{action.id}',
            'ff_trial_balance_controls',
            login='admin',
        )


@tagged('post_install', '-at_install')
class TestTrialBalancePeriods(AccountTestInvoicingCommon):

    def test_periods_opening_only_and_fiscal_boundary(self):
        report = self.env['report.flousflow_accounting.apr__report_trialbalance']
        self.init_invoice('out_invoice', partner=self.partner_a, amounts=[100], taxes=[],
                          invoice_date='2024-12-10', post=True)
        self.init_invoice('out_invoice', partner=self.partner_a, amounts=[200], taxes=[],
                          invoice_date='2025-01-10', post=True)
        self.init_invoice('out_invoice', partner=self.partner_a, amounts=[300], taxes=[],
                          invoice_date='2025-03-10', post=True)
        result = report.get_interactive_data(
            'month', '2025-03-01', comparison=True, comparison_mode='previous', comparison_count=2
        )
        self.assertEqual([p['date_from'] for p in result['periods']],
                         ['2025-01-01', '2025-02-01', '2025-03-01'])
        receivable = self.partner_a.property_account_receivable_id
        line = next(l for l in result['lines'] if l['account_id'] == receivable.id)
        self.assertEqual(line['report_opening_balance'], 100)
        self.assertEqual([v['debit'] for v in line['period_values']], [200, 0, 300])
        self.assertEqual(line['balance'], 600)
        february = report.get_interactive_data('month', '2025-02-01')
        self.assertIn(receivable.id, [l['account_id'] for l in february['lines']])
        income = self.product_a.property_account_income_id or self.product_a.categ_id.property_account_income_categ_id
        income_line = next(l for l in result['lines'] if l['account_id'] == income.id)
        if not income.include_initial_balance:
            self.assertEqual(income_line['report_opening_balance'], 0)
            self.assertEqual(income_line['balance'], -500)
        self.assertAlmostEqual(result['totals']['debit'], result['totals']['credit'])

    def test_comparison_validation_and_custom_dates(self):
        from odoo.exceptions import ValidationError
        report = self.env['report.flousflow_accounting.apr__report_trialbalance']
        with self.assertRaises(ValidationError):
            report.get_interactive_data('month', '2025-03-01', comparison=True,
                                        comparison_mode='previous', comparison_count=13)
        with self.assertRaises(ValidationError):
            report.get_interactive_data('month', '2025-03-01', comparison=True,
                                        comparison_mode='custom', comparison_from='2025-02-01',
                                        comparison_to='2025-01-01')
        data = report.get_interactive_data('month', '2025-03-01', comparison=True,
                                           comparison_mode='custom', comparison_from='2024-07-01',
                                           comparison_to='2024-07-15')
        self.assertEqual(data['periods'][0]['date_to'], '2024-07-15')

    def test_xlsx_matches_filtered_report_values(self):
        from io import BytesIO
        from xml.etree import ElementTree
        from zipfile import ZipFile
        from ..controllers.trial_balance import build_trial_balance_xlsx
        self.init_invoice('out_invoice', partner=self.partner_a, amounts=[123], taxes=[],
                          invoice_date='2025-02-05', post=True)
        data = self.env['report.flousflow_accounting.apr__report_trialbalance'].get_interactive_data(
            'month', '2025-02-01', comparison=True, comparison_mode='previous'
        )
        receivable = self.partner_a.property_account_receivable_id
        workbook = build_trial_balance_xlsx(data, search=receivable.code)
        with ZipFile(BytesIO(workbook)) as archive:
            sheet = ElementTree.fromstring(archive.read('xl/worksheets/sheet1.xml'))
            ns = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
            values = {cell.attrib['r']: cell.findtext('s:v', namespaces=ns)
                      for cell in sheet.findall('.//s:c', ns)}
            self.assertEqual(float(values['E7']), 123)
            self.assertEqual(float(values['F7']), 0)
            self.assertEqual(float(values['G7']), 123)
            self.assertIsNone(values.get('A9'))
