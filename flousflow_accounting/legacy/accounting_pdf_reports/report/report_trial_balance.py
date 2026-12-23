import time
from dateutil.relativedelta import relativedelta
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.misc import format_date


class ReportTrialBalance(models.AbstractModel):
    _name = 'report.flousflow_accounting.apr__report_trialbalance'
    _description = 'Trial Balance Report'

    def _get_comparison_periods(self, period_type, date_from, date_to, mode, count, custom_from, custom_to):
        if mode == 'none':
            return []
        if mode == 'custom':
            try:
                start = fields.Date.to_date(custom_from)
                end = fields.Date.to_date(custom_to)
            except (TypeError, ValueError):
                start = end = False
            if not start or not end or start > end:
                raise ValidationError(_('Choose a valid comparison date range.'))
            return [(start, end)]
        if mode not in ('previous', 'year'):
            raise ValidationError(_('Choose a valid comparison mode.'))
        try:
            count = int(count)
        except (TypeError, ValueError):
            raise ValidationError(_('Choose a valid number of comparison periods.'))
        if not 1 <= count <= 12:
            raise ValidationError(_('Choose between 1 and 12 comparison periods.'))
        periods = []
        start, end = date_from, date_to
        for index in range(count):
            if mode == 'year':
                start = date_from - relativedelta(years=index + 1)
                end = date_to - relativedelta(years=index + 1)
            elif period_type == 'month':
                start = date_from - relativedelta(months=index + 1)
                end = start + relativedelta(months=1, days=-1)
            elif period_type == 'quarter':
                start = date_from - relativedelta(months=3 * (index + 1))
                end = start + relativedelta(months=3, days=-1)
            elif period_type == 'fiscal_year':
                end = start - relativedelta(days=1)
                start = self.env.company.compute_fiscalyear_dates(end)['date_from']
            else:
                end = start - relativedelta(days=1)
                start = end - relativedelta(days=(date_to - date_from).days)
            periods.append((start, end))
        return list(reversed(periods))

    @api.model
    def get_interactive_data(self, period_type='month', period_anchor=None,
                             custom_date_from=None, custom_date_to=None,
                             target_move='posted', journal_ids=None,
                             display_account='movement', comparison=False,
                             cash_basis=False, comparison_mode='previous',
                             comparison_count=1, comparison_from=None, comparison_to=None):
        if not self.env.user.has_group('account.group_account_readonly'):
            raise AccessError(_('You are not allowed to view the Trial Balance.'))
        if target_move not in ('posted', 'all'):
            raise ValidationError(_('Choose a valid entry state.'))
        if display_account not in ('all', 'movement', 'not_zero'):
            raise ValidationError(_('Choose a valid account display option.'))

        report_period = self.env['report.flousflow_accounting.apr__report_general_ledger']
        date_from, date_to = report_period._get_interactive_period_dates(
            period_type, period_anchor, custom_date_from, custom_date_to
        )
        date_from, date_to = fields.Date.to_date(date_from), fields.Date.to_date(date_to)
        previous = self._get_comparison_periods(
            period_type, date_from, date_to, comparison_mode, comparison_count,
            comparison_from, comparison_to,
        ) if comparison else []
        ranges = previous + [(date_from, date_to)]
        company = self.env.company
        companies = self.env['res.company'].search([('id', 'child_of', company.id)])
        journals = self.env['account.journal'].search([('company_id', 'in', companies.ids)])
        if journal_ids is not False and journal_ids is not None:
            try:
                raw = [journal_ids] if isinstance(journal_ids, (str, int)) else journal_ids
                selected = {int(item) for item in raw}
            except (TypeError, ValueError):
                raise ValidationError(_('Invalid journal selection.'))
            journals = journals.filtered(lambda journal: journal.id in selected)
        accounts = self.env['account.account'].search([('company_ids', 'in', companies.ids)])
        if not journals:
            accounts = self.env['account.account']

        self.env.flush_all()

        def balances_for(start_date, end_date, cumulative=False):
            if not accounts or not journals:
                return {}
            context = {
                'company_id': company.id,
                'journal_ids': journals.ids,
                'date_from': fields.Date.to_string(start_date) if start_date else False,
                'date_to': fields.Date.to_string(end_date),
                'strict_range': bool(start_date) and not cumulative,
                'state': target_move,
                'tax_exigible': bool(cash_basis),
            }
            return {
                item['account_id']: item
                for item in self.with_context(context)._get_accounts(accounts, 'all')
            }

        def balance_at(cutoff, reference_date):
            # Balance-sheet accounts carry forward. Income and expense accounts
            # start at the fiscal-year boundary of the reference date.
            fiscal_start = company.compute_fiscalyear_dates(reference_date)['date_from']
            return balances_for(fiscal_start, cutoff, cumulative=True)

        period_data = [balances_for(start, end) for start, end in ranges]
        first_date = min(start for start, end in ranges)
        opening = balance_at(first_date - relativedelta(days=1), first_date)
        current_opening = opening if first_date == date_from else balance_at(
            date_from - relativedelta(days=1), date_from
        )
        closing = balance_at(date_to, date_to)
        prior = period_data[-2] if previous else {}
        prior_opening = balance_at(previous[-1][0] - relativedelta(days=1), previous[-1][0]) if previous else {}
        lines = []
        for account in accounts:
            values = [{
                'debit': period.get(account.id, {}).get('debit') or 0.0,
                'credit': period.get(account.id, {}).get('credit') or 0.0,
            } for period in period_data]
            opening_value = opening.get(account.id, {}).get('balance') or 0.0
            closing_value = closing.get(account.id, {}).get('balance') or 0.0
            currency = company.currency_id
            if display_account == 'movement' and currency.is_zero(opening_value) and not any(
                not currency.is_zero(value[key]) for value in values for key in ('debit', 'credit')
            ) and currency.is_zero(closing_value):
                continue
            if display_account == 'not_zero' and currency.is_zero(closing_value):
                continue
            current = values[-1]
            line = {
                'account_id': account.id, 'code': account.code or '', 'name': account.name,
                'include_initial_balance': account.include_initial_balance,
                'opening_balance': current_opening.get(account.id, {}).get('balance') or 0.0,
                'report_opening_balance': opening_value,
                'debit': current['debit'], 'credit': current['credit'], 'balance': closing_value,
                'period_values': values,
            }
            if previous:
                line.update({
                    'opening_balance_cmp': prior_opening.get(account.id, {}).get('balance') or 0.0,
                    'debit_cmp': values[-2]['debit'], 'credit_cmp': values[-2]['credit'],
                    'balance_cmp': (prior_opening.get(account.id, {}).get('balance') or 0.0)
                        + (prior.get(account.id, {}).get('balance') or 0.0),
                })
            lines.append(line)

        def period_label(start, end):
            if start.day == 1 and start + relativedelta(months=1, days=-1) == end:
                return format_date(self.env, start, date_format='MMMM yyyy')
            return '%s – %s' % (format_date(self.env, start), format_date(self.env, end))

        periods = [{
            'date_from': fields.Date.to_string(start), 'date_to': fields.Date.to_string(end),
            'label': period_label(start, end),
        } for start, end in ranges]
        draft_count = 0
        if target_move == 'posted' and journals:
            draft_count = self.env['account.move'].search_count([
                ('state', '=', 'draft'), ('company_id', 'in', companies.ids),
                ('journal_id', 'in', journals.ids), ('date', '<=', date_to),
            ])
        return {
            'lines': lines, 'periods': periods,
            'rtl': self.env['res.lang']._lang_get(self.env.lang or 'en_US').direction == 'rtl',
            'labels': {key: self.env._(label) for key, label in {
                'title': 'Trial Balance', 'account': 'Account', 'opening': 'Opening Balance',
                'ending': 'Ending Balance', 'balance': 'Balance', 'debit': 'Debit',
                'credit': 'Credit', 'total': 'Total',
            }.items()},
            'date_from': fields.Date.to_string(date_from), 'date_to': fields.Date.to_string(date_to),
            'opening_fiscal_start': fields.Date.to_string(company.compute_fiscalyear_dates(first_date)['date_from']),
            'closing_fiscal_start': fields.Date.to_string(company.compute_fiscalyear_dates(date_to)['date_from']),
            'previous_date_from': fields.Date.to_string(previous[-1][0]) if previous else False,
            'previous_date_to': fields.Date.to_string(previous[-1][1]) if previous else False,
            'comparison': bool(previous), 'cash_basis': bool(cash_basis),
            'draft_count': draft_count, 'company_id': company.id, 'company_name': company.name,
            'currency_id': company.currency_id.id, 'currency_name': company.currency_id.name,
            'journal_ids': journals.ids,
            'journals': [{'id': journal.id, 'name': journal.display_name} for journal in
                        self.env['account.journal'].search([('company_id', 'in', companies.ids)])],
            'totals': {key: sum(line[key] for line in lines) for key in
                       ('opening_balance', 'report_opening_balance', 'debit', 'credit', 'balance')},
            'period_totals': [{key: sum(line['period_values'][index][key] for line in lines)
                               for key in ('debit', 'credit')} for index in range(len(ranges))],
        }

    def _get_accounts(self, accounts, display_account):
        """ compute the balance, debit and credit for the provided accounts
            :Arguments:
                `accounts`: list of accounts record,
                `display_account`: it's used to display either all accounts or those accounts which balance is > 0
            :Returns a list of dictionary of Accounts with following key and value
                `name`: Account name,
                `code`: Account code,
                `credit`: total amount of credit,
                `debit`: total amount of debit,
                `balance`: total amount of balance,
        """

        account_result = {}
        # Prepare sql query base on selected parameters from wizard
        tables, where_clause, where_params = self.env['account.move.line']._query_get()
        tables = tables.replace('"','')
        if not tables:
            tables = 'account_move_line'
        wheres = [""]
        if where_clause.strip():
            wheres.append(where_clause.strip())
        filters = " AND ".join(wheres)
        # compute the balance, debit and credit for the provided accounts
        request = ("SELECT account_id AS id, SUM(debit) AS debit, SUM(credit) AS credit, "
                   "(SUM(debit) - SUM(credit)) AS balance" +\
                   " FROM " + tables + " WHERE account_id IN %s " + filters + " GROUP BY account_id")
        params = (tuple(accounts.ids),) + tuple(where_params)
        self.env.cr.execute(request, params)
        for row in self.env.cr.dictfetchall():
            account_result[row.pop('id')] = row

        account_res = []
        for account in accounts:
            res = dict((fn, 0.0) for fn in ['credit', 'debit', 'balance'])
            currency = account.currency_id and account.currency_id or self.env.company.currency_id
            res['account_id'] = account.id
            res['code'] = account.code
            res['name'] = account.name
            if account.id in account_result:
                res['debit'] = account_result[account.id].get('debit')
                res['credit'] = account_result[account.id].get('credit')
                res['balance'] = account_result[account.id].get('balance')
            if display_account == 'all':
                account_res.append(res)
            if display_account == 'not_zero' and not currency.is_zero(res['balance']):
                account_res.append(res)
            if display_account == 'movement' and (
                    not currency.is_zero(res['debit']) or not currency.is_zero(res['credit'])):
                account_res.append(res)
        return account_res

    @api.model
    def _get_report_values(self, docids, data=None):
        if not data.get('form') or not self.env.context.get('active_model'):
            raise UserError(_("Form content is missing, this report cannot be printed."))
        # the entries are read with SQL: write the pending changes first
        self.env.flush_all()

        model = self.env.context.get('active_model')
        docs = self.env[model].browse(self.env.context.get('active_ids', []))
        display_account = data['form'].get('display_account')
        accounts = docs if model == 'account.account' else self.env['account.account'].search([])
        context = data['form'].get('used_context')
        analytic_accounts = []
        if data['form'].get('analytic_account_ids'):
            analytic_account_ids = self.env['account.analytic.account'].browse(data['form'].get('analytic_account_ids'))
            context['analytic_account_ids'] = analytic_account_ids
            analytic_accounts = [account.name for account in analytic_account_ids]
        account_res = self.with_context(context)._get_accounts(accounts, display_account)
        codes = []
        if data['form'].get('journal_ids', False):
            codes = [journal.code for journal in
                     self.env['account.journal'].search(
                         [('id', 'in', data['form']['journal_ids'])])]
        return {
            'doc_ids': self.ids,
            'doc_model': model,
            'data': data['form'],
            'docs': docs,
            'print_journal': codes,
            'analytic_accounts': analytic_accounts,
            'time': time,
            'Accounts': account_res,
        }
