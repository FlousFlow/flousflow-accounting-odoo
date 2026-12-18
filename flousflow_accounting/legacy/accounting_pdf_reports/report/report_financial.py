import time
import re
from dateutil.relativedelta import relativedelta
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.orm.domains import Domain
from odoo.tools.misc import get_lang


class ReportFinancial(models.AbstractModel):
    _name = 'report.flousflow_accounting.apr__report_financial'
    _description = 'Financial Reports'

    @api.model
    def get_executive_summary_data(self, date_from, date_to, target_move='posted', cash_basis=False,
                                   currency_id=False):
        """Return Executive Summary KPIs using the same journal-item accounting engine.

        Balances are scoped to the active company and the requested date context. This
        is intentionally read-only: it never creates or alters accounting entries.
        """
        from odoo.exceptions import AccessError
        if not self.env.user.has_group('account.group_account_readonly'):
            raise AccessError(_('You are not allowed to read accounting reports.'))
        company = self.env.company
        date_to = fields.Date.to_date(date_to) if date_to else fields.Date.context_today(self)
        date_from = fields.Date.to_date(date_from) if date_from else company.compute_fiscalyear_dates(date_to)['date_from']
        if date_from and date_from > date_to:
            raise UserError(_('The start date must be on or before the end date.'))
        currencies = self.env['res.currency'].search([('active', '=', True)], order='name')
        currency = self.env['res.currency'].browse(int(currency_id)).exists() if currency_id else company.currency_id
        if not currency or currency not in currencies:
            raise UserError(_('Select an active reporting currency.'))
        period_context = {
            'date_from': date_from.isoformat() if date_from else False,
            'date_to': date_to.isoformat(),
            'strict_range': bool(date_from),
            'state': 'all' if target_move == 'all' else 'posted',
            'company_id': company.id,
            'journal_ids': self.env['account.journal'].search([
                ('company_id', 'child_of', company.id),
            ]).ids,
            'tax_exigible': bool(cash_basis),
        }
        balance_context = dict(period_context, date_from=False, strict_range=False)

        def totals(account_types, report_context=period_context):
            accounts = self.env['account.account'].search([
                ('account_type', 'in', list(account_types)),
                ('company_ids', 'child_of', company.id),
            ])
            amounts = self.with_context(report_context)._compute_account_balance(accounts)
            return {
                field: sum(value.get(field, 0.0) for value in amounts.values())
                for field in ('debit', 'credit', 'balance')
            }

        cash_types = {'asset_cash', 'liability_credit_card'}
        income = totals({'income'})
        other_income = totals({'income_other'})
        cost = totals({'expense_direct_cost'})
        expenses = totals({'expense'})
        other_expenses = totals({'expense_depreciation', 'expense_other'})
        cash = totals(cash_types)
        cash_closing = totals(cash_types, balance_context)
        receivables = totals({'asset_receivable'}, balance_context)
        payables = totals({'liability_payable'}, balance_context)
        current_assets = totals({'asset_cash', 'asset_receivable', 'asset_current', 'asset_prepayments'}, balance_context)
        current_liabilities = totals({'liability_current', 'liability_credit_card', 'liability_payable'}, balance_context)
        all_assets = totals({
            'asset_cash', 'asset_receivable', 'asset_current', 'asset_prepayments',
            'asset_fixed', 'asset_non_current',
        }, balance_context)
        all_liabilities = totals({
            'liability_current', 'liability_credit_card', 'liability_payable', 'liability_non_current',
        }, balance_context)

        revenue = -income['balance']
        cost_of_revenue = cost['balance']
        operating_expenses = expenses['balance']
        non_operating_expenses = other_expenses['balance']
        other_revenue = -other_income['balance']
        gross_profit = revenue - cost_of_revenue
        net_profit = revenue + other_revenue - cost_of_revenue - operating_expenses - non_operating_expenses
        assets = all_assets['balance']
        liabilities = -all_liabilities['balance']
        current_asset_value = current_assets['balance']
        current_liability_value = -current_liabilities['balance']
        # Match Enterprise's NDays formula function, which returns a fixed 365.
        days = 365

        def ratio(numerator, denominator, multiplier=1.0):
            return numerator / denominator * multiplier if denominator else 0.0

        language_code = get_lang(self.env).code or ''

        def label(english, arabic):
            return arabic if language_code.startswith('ar') else _(english)

        groups = [
            {'key': 'cash', 'name': label('Cash', 'النقدية'), 'items': [
                {'key': 'cash_earnings', 'label': label('Cash Earnings', 'المتحصلات النقدية'), 'value': cash['debit'],
                 'formula': label('Debit entries on cash and credit-card accounts', 'القيود المدينة على حسابات النقدية والبطاقات الائتمانية')},
                {'key': 'amount_spent', 'label': label('Amount Spent', 'المصروفات النقدية'), 'value': cash['credit'],
                 'formula': label('Credit entries on cash and credit-card accounts', 'القيود الدائنة على حسابات النقدية والبطاقات الائتمانية')},
                {'key': 'cash_surplus', 'label': label('Cash Surplus', 'صافي التدفق النقدي'), 'value': cash['debit'] - cash['credit'],
                 'formula': label('Cash Earnings minus Amount Spent', 'المتحصلات النقدية ناقص المصروفات النقدية')},
                {'key': 'bank_closing', 'label': label('Bank Closing', 'الرصيد النقدي الختامي'), 'value': cash_closing['balance'],
                 'formula': label('Net balance of cash and credit-card accounts', 'صافي رصيد حسابات النقدية والبطاقات الائتمانية')},
            ]},
            {'key': 'profitability', 'name': label('Profitability', 'الربحية'), 'items': [
                {'key': 'revenue', 'label': label('Revenue', 'الإيرادات'), 'value': revenue, 'formula': label('Income account balance', 'رصيد حسابات الإيرادات')},
                {'key': 'cost_of_revenue', 'label': label('Cost of Revenue', 'تكلفة الإيرادات'), 'value': cost_of_revenue,
                 'formula': label('Direct cost account balance', 'رصيد حسابات التكلفة المباشرة')},
                {'key': 'gross_profit', 'label': label('Gross Profit', 'إجمالي الربح'), 'value': gross_profit,
                 'formula': label('Revenue minus Cost of Revenue', 'الإيرادات ناقص تكلفة الإيرادات')},
                {'key': 'expenses', 'label': label('Expenses', 'المصروفات'), 'value': operating_expenses,
                 'formula': label('Operating expense account balance', 'رصيد حسابات المصروفات التشغيلية')},
                {'key': 'net_profit', 'label': label('Net Profit', 'صافي الربح'), 'value': net_profit,
                 'formula': label('Revenue plus Other Income minus Cost of Revenue and Expenses', 'الإيرادات والإيرادات الأخرى ناقص تكلفة الإيرادات والمصروفات')},
            ]},
            {'key': 'balance_sheet', 'name': label('Balance Sheet', 'الميزانية العمومية'), 'items': [
                {'key': 'net_assets', 'label': label('Net Assets', 'صافي الأصول'), 'value': assets - liabilities,
                 'formula': label('Total Assets minus Total Liabilities', 'إجمالي الأصول ناقص إجمالي الالتزامات')},
                {'key': 'current_assets', 'label': label('Current Assets', 'الأصول المتداولة'), 'value': current_asset_value,
                 'formula': label('Cash, receivables, current assets, and prepayments', 'النقدية والذمم المدينة والأصول المتداولة والمدفوعات المقدمة')},
                {'key': 'current_liabilities', 'label': label('Current Liabilities', 'الالتزامات الجارية'), 'value': current_liability_value,
                 'formula': label('Current liabilities, credit cards, and payables', 'الالتزامات الجارية والبطاقات الائتمانية والذمم الدائنة')},
            ]},
            {'key': 'performance', 'name': label('Performance', 'الأداء'), 'items': [
                {'key': 'gross_margin', 'label': label('Gross Margin', 'الهامش الإجمالي'), 'value': ratio(gross_profit, revenue, 100),
                 'unit': 'percent', 'formula': label('Gross Profit divided by Revenue', 'إجمالي الربح مقسومًا على الإيرادات')},
                {'key': 'net_margin', 'label': label('Net Margin', 'هامش صافي الربح'), 'value': ratio(net_profit, revenue, 100),
                 'unit': 'percent', 'formula': label('Net Profit divided by Revenue', 'صافي الربح مقسومًا على الإيرادات')},
                {'key': 'roi', 'label': label('Return on Investment', 'العائد على الاستثمار'), 'value': ratio(net_profit, assets, 100),
                 'unit': 'percent', 'formula': label('Net Profit divided by Total Assets', 'صافي الربح مقسومًا على إجمالي الأصول')},
            ]},
            {'key': 'operational', 'name': label('Operational', 'التشغيل'), 'items': [
                {'key': 'debtor_days', 'label': label('Debtor Days', 'أيام التحصيل'),
                 'value': ratio(receivables['balance'], revenue, days), 'unit': 'days',
                 'formula': label('Receivables divided by Revenue times days in period', 'الذمم المدينة مقسومة على الإيرادات مضروبة في أيام الفترة')},
                {'key': 'creditor_days', 'label': label('Creditor Days', 'أيام السداد'),
                 'value': ratio(-payables['balance'], cost_of_revenue + operating_expenses, days),
                 'unit': 'days', 'formula': label('Payables divided by Cost of Revenue and Expenses times days in period', 'الذمم الدائنة مقسومة على تكلفة الإيرادات والمصروفات مضروبة في أيام الفترة')},
                {'key': 'short_term_cash_forecast', 'label': label('Short-term Cash Forecast', 'توقعات النقدية قصيرة الأجل'),
                 'value': receivables['balance'] + payables['balance'],
                 'formula': label('Receivables plus signed Payables balance', 'الذمم المدينة مضافًا إليها رصيد الذمم الدائنة بالإشارة')},
                {'key': 'current_ratio', 'label': label('Current Ratio', 'نسبة التداول'),
                 'value': ratio(current_asset_value, current_liability_value), 'unit': 'ratio',
                 'formula': label('Current Assets divided by Current Liabilities', 'الأصول المتداولة مقسومة على الالتزامات الجارية')},
            ]},
        ]
        if currency != company.currency_id:
            for group in groups:
                for item in group['items']:
                    if item.get('unit') not in {'percent', 'days', 'ratio'}:
                        item['value'] = company.currency_id._convert(
                            item['value'], currency, company, date_to,
                        )
        return {
            'company_name': company.display_name,
            'currency_id': currency.id,
            'currencies': [{'id': item.id, 'name': item.name, 'symbol': item.symbol}
                           for item in currencies],
            'date_from': date_from.isoformat() if date_from else False,
            'date_to': date_to.isoformat(),
            'target_move': target_move,
            'cash_basis': bool(cash_basis),
            'groups': groups,
        }

    def _compute_source_cash_balance(self, accounts):
        """Recognize journal items on reconciliation dates for the source template.

        Direct entries without receivable/payable lines retain their posting date.
        Reconciled entries are allocated per partial reconciliation and rounded
        per journal item in company currency.
        """
        result = {account.id: {'balance': 0.0, 'debit': 0.0, 'credit': 0.0} for account in accounts}
        if not accounts:
            return result
        context = dict(self.env.context)
        date_from = context.pop('date_from', False)
        date_to = context.get('date_to')
        context.pop('strict_range', None)
        context.pop('tax_exigible', None)
        move_lines = self.env['account.move.line'].with_context(context)
        move_lines.flush_model()
        tables, where, where_params = move_lines._query_get()
        tables = tables.replace('"', '') if tables else 'account_move_line'
        where = f' AND ({where})' if where.strip() else ''
        params = [tuple(accounts.ids), *where_params]
        direct_dates, partial_dates = [], []
        for operator, value in [('>=', date_from), ('<=', date_to)]:
            if value:
                direct_dates.append(f'l.date {operator} %s')
                params.append(value)
        direct_filter = ' AND '.join(direct_dates) or 'TRUE'
        for operator, value in [('>=', date_from), ('<=', date_to)]:
            if value:
                partial_dates.append(f'p.max_date {operator} %s')
                params.append(value)
        partial_filter = ' AND '.join(partial_dates) or 'TRUE'
        precision = int(self.env.company.currency_id.decimal_places)
        query = f"""
            WITH eligible AS (
                SELECT account_move_line.id, account_move_line.move_id,
                       account_move_line.account_id, account_move_line.date,
                       account_move_line.debit, account_move_line.credit, account_move_line.balance
                  FROM {tables}
                 WHERE account_move_line.account_id IN %s {where}
            ), terms AS (
                SELECT t.move_id, SUM(ABS(t.balance)) AS total
                  FROM account_move_line t
                  JOIN account_account a ON a.id = t.account_id
                 WHERE t.move_id IN (SELECT move_id FROM eligible)
                   AND a.account_type IN ('asset_receivable', 'liability_payable')
                 GROUP BY t.move_id
            ), recognized AS (
                SELECT l.account_id, l.debit, l.credit, l.balance
                  FROM eligible l LEFT JOIN terms d ON d.move_id = l.move_id
                 WHERE d.move_id IS NULL AND {direct_filter}
                UNION ALL
                SELECT l.account_id,
                       ROUND((l.debit * p.amount / NULLIF(d.total, 0))::numeric, {precision}),
                       ROUND((l.credit * p.amount / NULLIF(d.total, 0))::numeric, {precision}),
                       ROUND((l.balance * p.amount / NULLIF(d.total, 0))::numeric, {precision})
                  FROM eligible l
                  JOIN terms d ON d.move_id = l.move_id AND d.total != 0
                  JOIN account_move_line t ON t.move_id = l.move_id
                  JOIN account_account a ON a.id = t.account_id
                  JOIN account_partial_reconcile p ON p.debit_move_id = t.id OR p.credit_move_id = t.id
                 WHERE a.account_type IN ('asset_receivable', 'liability_payable')
                   AND {partial_filter}
            )
            SELECT account_id AS id, SUM(debit) AS debit, SUM(credit) AS credit,
                   SUM(balance) AS balance
              FROM recognized GROUP BY account_id
        """
        self.env.cr.execute(query, params)
        for row in self.env.cr.dictfetchall():
            result[row['id']] = {key: float(row[key]) for key in ('balance', 'debit', 'credit')}
        return result

    def _compute_source_cash_balance_sheet(self, accounts):
        """Calculate cash recognition using the source balance-sheet conventions.

        Bank and cash journals retain their posting dates. For moves with a
        single receivable/payable account, allocate by reconciled amounts.
        Multi-account receivable/payable moves retain each item's own matches.
        """
        result = {account.id: {'balance': 0.0, 'debit': 0.0, 'credit': 0.0} for account in accounts}
        if not accounts:
            return result
        context = dict(self.env.context)
        date_from = context.pop('date_from', False)
        date_to = context.get('date_to')
        context.pop('strict_range', None)
        context.pop('tax_exigible', None)
        move_lines = self.env['account.move.line'].with_context(context)
        move_lines.flush_model()
        tables, where, where_params = move_lines._query_get()
        tables = tables.replace('"', '') if tables else 'account_move_line'
        where = f' AND ({where})' if where.strip() else ''
        params = [tuple(accounts.ids), *where_params]
        direct_dates, partial_dates = [], []
        for operator, value in [('>=', date_from), ('<=', date_to)]:
            if value:
                direct_dates.append(f'l.date {operator} %s')
                params.append(value)
        for operator, value in [('>=', date_from), ('<=', date_to)]:
            if value:
                partial_dates.append(f'p.max_date {operator} %s')
                params.append(value)
        direct_filter = ' AND '.join(direct_dates) or 'TRUE'
        partial_filter = ' AND '.join(partial_dates) or 'TRUE'
        precision = int(self.env.company.currency_id.decimal_places)
        query = f"""
            WITH eligible AS (
                SELECT account_move_line.id, account_move_line.move_id,
                       account_move_line.account_id, account_move_line.date,
                       account_move_line.debit, account_move_line.credit,
                       account_move_line.balance, a.account_type, j.type AS journal_type
                  FROM {tables}
                  JOIN account_account a ON a.id = account_move_line.account_id
                  JOIN account_move m ON m.id = account_move_line.move_id
                  JOIN account_journal j ON j.id = m.journal_id
                 WHERE account_move_line.account_id IN %s {where}
            ), terms AS (
                SELECT t.move_id, SUM(ABS(t.balance)) AS total,
                       COUNT(DISTINCT t.account_id) AS account_count
                  FROM account_move_line t
                  JOIN account_account a ON a.id = t.account_id
                 WHERE t.move_id IN (SELECT move_id FROM eligible)
                   AND a.account_type IN ('asset_receivable', 'liability_payable')
                 GROUP BY t.move_id
            ), recognized AS (
                SELECT l.account_id, l.debit, l.credit, l.balance
                  FROM eligible l LEFT JOIN terms d ON d.move_id = l.move_id
                 WHERE (d.move_id IS NULL OR l.journal_type IN ('bank', 'cash'))
                   AND {direct_filter}
                UNION ALL
                SELECT l.account_id,
                       ROUND((l.debit * p.amount / NULLIF(d.total, 0))::numeric, {precision}),
                       ROUND((l.credit * p.amount / NULLIF(d.total, 0))::numeric, {precision}),
                       ROUND((l.balance * p.amount / NULLIF(d.total, 0))::numeric, {precision})
                  FROM eligible l
                  JOIN terms d ON d.move_id = l.move_id AND d.total != 0
                  JOIN account_move_line t ON t.move_id = l.move_id
                  JOIN account_account a ON a.id = t.account_id
                  JOIN account_partial_reconcile p ON p.debit_move_id = t.id OR p.credit_move_id = t.id
                 WHERE l.journal_type NOT IN ('bank', 'cash')
                   AND a.account_type IN ('asset_receivable', 'liability_payable')
                   AND (l.account_type NOT IN ('asset_receivable', 'liability_payable') OR d.account_count = 1)
                   AND {partial_filter}
                UNION ALL
                SELECT l.account_id,
                       CASE WHEN l.balance >= 0 THEN p.amount ELSE 0 END,
                       CASE WHEN l.balance < 0 THEN p.amount ELSE 0 END,
                       CASE WHEN l.balance >= 0 THEN p.amount ELSE -p.amount END
                  FROM eligible l
                  JOIN terms d ON d.move_id = l.move_id AND d.account_count <> 1
                  JOIN account_partial_reconcile p ON p.debit_move_id = l.id OR p.credit_move_id = l.id
                 WHERE l.journal_type NOT IN ('bank', 'cash')
                   AND l.account_type IN ('asset_receivable', 'liability_payable')
                   AND {partial_filter}
            )
            SELECT account_id AS id, SUM(debit) AS debit, SUM(credit) AS credit,
                   SUM(balance) AS balance
              FROM recognized GROUP BY account_id
        """
        self.env.cr.execute(query, [*params, *[value for value in (date_from, date_to) if value]])
        for row in self.env.cr.dictfetchall():
            result[row['id']] = {key: float(row[key]) for key in ('balance', 'debit', 'credit')}
        return result

    def _compute_account_balance(self, accounts):
        """ compute the balance, debit and credit for the provided accounts
        """
        if self.env.context.get('ff_report_cash_balance_sheet'):
            return self._compute_source_cash_balance_sheet(accounts)
        if (self.env.context.get('ff_report_cash_basis')
                and self.env.context.get('analytic_group_account_ids') is None):
            return self._compute_source_cash_balance(accounts)
        mapping = {
            'balance': "COALESCE(SUM(debit),0) - COALESCE(SUM(credit), 0) as balance",
            'debit': "COALESCE(SUM(debit), 0) as debit",
            'credit': "COALESCE(SUM(credit), 0) as credit",
        }

        res = {}
        for account in accounts:
            res[account.id] = dict.fromkeys(mapping, 0.0)
        if accounts:
            analytic_group_account_ids = self.env.context.get('analytic_group_account_ids')
            if analytic_group_account_ids is not None:
                analytic_group_accounts = self.env['account.analytic.account'].browse(
                    analytic_group_account_ids
                ).exists()
                if not analytic_group_accounts:
                    return res
                plan_columns = {
                    plan._column_name()
                    for plan in analytic_group_accounts.mapped('root_plan_id')
                }
                if len(plan_columns) != 1:
                    raise UserError(_('An analytic grouping column must contain accounts from one analytic plan.'))
                plan_column = plan_columns.pop()
                if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', plan_column):
                    raise UserError(_('The selected analytic plan has an unsupported database column.'))
                move_line_model = self.env['account.move.line']
                query_context = dict(self.env.context)
                query_context.pop('analytic_account_ids', None)
                tables, where_clause, where_params = move_line_model.with_context(
                    query_context
                )._query_get()
                tables = tables.replace('"', '') if tables else 'account_move_line'
                filters = where_clause.strip()
                filters = f' AND ({filters})' if filters else ''
                query = (
                    'SELECT account_move_line.account_id AS id, '
                    '0.0::numeric AS debit, 0.0::numeric AS credit, '
                    '-COALESCE(SUM(account_analytic_line.amount), 0.0) AS balance '
                    f'FROM {tables}, account_analytic_line '
                    'WHERE account_analytic_line.move_line_id = account_move_line.id '
                    'AND account_move_line.account_id IN %s '
                    f'AND account_analytic_line.{plan_column} IN %s'
                    f'{filters} GROUP BY account_move_line.account_id'
                )
                self.env.cr.execute(query, (
                    tuple(accounts._ids), tuple(analytic_group_accounts.ids), *where_params,
                ))
                for row in self.env.cr.dictfetchall():
                    res[row['id']] = row
                return res
            # the query below reads the journal items from the database
            self.env['account.move.line'].flush_model()
            tables, where_clause, where_params = self.env['account.move.line']._query_get()
            tables = tables.replace('"', '') if tables else "account_move_line"
            wheres = [""]
            if where_clause.strip():
                wheres.append(where_clause.strip())
            filters = " AND ".join(wheres)
            request = "SELECT account_id as id, " + ', '.join(mapping.values()) + \
                       " FROM " + tables + \
                       " WHERE account_id IN %s " \
                            + filters + \
                       " GROUP BY account_id"
            params = (tuple(accounts._ids),) + tuple(where_params)
            self.env.cr.execute(request, params)
            for row in self.env.cr.dictfetchall():
                res[row['id']] = row
        return res

    def _compute_report_balance(self, reports):
        '''returns a dictionary with key=the ID of a record and value=the credit, debit and balance amount
           computed for this record. If the record is of type :
               'accounts' : it's the sum of the linked accounts
               'account_type' : it's the sum of leaf accoutns with such an account_type
               'account_report' : it's the amount of the related report
               'sum' : it's the sum of the children of this record (aka a 'view' record)'''
        res = {}
        fields = ['credit', 'debit', 'balance']
        for report in reports:
            if report.id in res:
                continue
            res[report.id] = dict((fn, 0.0) for fn in fields)
            if report.type == 'accounts':
                # it's the sum of the linked accounts
                res[report.id]['account'] = self._compute_account_balance(report.account_ids)
                for value in res[report.id]['account'].values():
                    for field in fields:
                        res[report.id][field] += value.get(field)
            elif report.type == 'account_type':
                # it's the sum the leaf accounts with such an account type
                accounts = self.env['account.account'].with_context(active_test=False).search(
                    [('account_type', 'in', report.account_type_ids.mapped('type'))])

                res[report.id]['account'] = self._compute_account_balance(accounts)
                for value in res[report.id]['account'].values():
                    for field in fields:
                        res[report.id][field] += value.get(field)
            elif report.type == 'account_report' and report.account_report_id:
                # it's the amount of the linked report
                res2 = self._compute_report_balance(report.account_report_id)
                for key, value in res2.items():
                    for field in fields:
                        res[report.id][field] += value[field]
            elif report.type == 'sum':
                # it's the sum of the children of this account.report
                res2 = self._compute_report_balance(report.children_ids)
                for key, value in res2.items():
                    for field in fields:
                        res[report.id][field] += value[field]
        return res

    def get_account_lines(self, data):
        lines = []
        account_report = self.env['account.financial.report'].search(
            [('id', '=', data['account_report_id'][0])])
        child_reports = account_report._get_children_by_order()
        res = self.with_context(data.get('used_context'))._compute_report_balance(child_reports)
        if data['enable_filter']:
            comparison_contexts = data.get('comparison_contexts') or [data.get('comparison_context')]
            for comparison_index, comparison_context in enumerate(comparison_contexts):
                comparison_res = self.with_context(comparison_context)._compute_report_balance(child_reports)
                for report_id, value in comparison_res.items():
                    report_data = res[report_id]
                    report_data.setdefault('comp_bal_list', []).append(value['balance'])
                    if comparison_index == 0:
                        report_data['comp_bal'] = value['balance']
                    report_acc = report_data.get('account')
                    if report_acc:
                        for account_id, val in comparison_res[report_id].get('account', {}).items():
                            account_data = report_acc[account_id]
                            account_data.setdefault('comp_bal_list', []).append(val['balance'])
                            if comparison_index == 0:
                                account_data['comp_bal'] = val['balance']
        for report in child_reports:
            vals = {
                'report_id': report.id,
                'name': report.name,
                'balance': res[report.id]['balance'] * float(report.sign),
                'type': 'report',
                # the style is a selection of strings: '0' is the automatic formatting, i.e. the level in the tree
                'level': int(report.style_overwrite or 0) or report.level,
                'account_type': report.type or False, #used to underline the financial report balances
            }
            if data['debit_credit']:
                vals['debit'] = res[report.id]['debit']
                vals['credit'] = res[report.id]['credit']

            if data['enable_filter']:
                vals['balance_cmp'] = res[report.id]['comp_bal'] * float(report.sign)
                vals['balance_cmp_list'] = [value * float(report.sign)
                                            for value in res[report.id].get('comp_bal_list', [])]

            lines.append(vals)
            if report.display_detail == 'no_detail':
                #the rest of the loop is used to display the details of the financial report, so it's not needed here.
                continue
            if res[report.id].get('account'):
                sub_lines = []
                for account_id, value in res[report.id]['account'].items():
                    #if there are accounts to display, we add them to the lines with a level equals to their level in
                    #the COA + 1 (to avoid having them with a too low level that would conflicts with the level of data
                    #financial reports for Assets, liabilities...)
                    flag = False
                    account = self.env['account.account'].browse(account_id)
                    vals = {
                        'name': ' '.join(part for part in (account.code, account.name) if part),
                        'account_id': account.id,
                        'balance': value['balance'] * float(report.sign) or 0.0,
                        'type': 'account',
                        # must never be False: the template skips rows whose level is 0/False
                        'level': 4 if report.display_detail == 'detail_with_hierarchy' else report.level + 1,
                        'account_type': account.account_type,
                        'non_trade': account.non_trade,
                    }
                    if data['debit_credit']:
                        vals['debit'] = value['debit']
                        vals['credit'] = value['credit']
                        if (not self.env.company.currency_id.is_zero(vals['debit'])
                                or not self.env.company.currency_id.is_zero(vals['credit'])):
                            flag = True
                    if not self.env.company.currency_id.is_zero(vals['balance']):
                        flag = True
                    if data['enable_filter']:
                        vals['balance_cmp'] = value['comp_bal'] * float(report.sign)
                        vals['balance_cmp_list'] = [amount * float(report.sign)
                                                    for amount in value.get('comp_bal_list', [])]
                        if any(not self.env.company.currency_id.is_zero(amount)
                               for amount in vals['balance_cmp_list']):
                            flag = True
                    if flag:
                        sub_lines.append(vals)
                lines += sorted(sub_lines, key=lambda sub_line: sub_line['name'])
        return lines

    @api.model
    def get_interactive_period_dates(self, report_id, period_type, anchor_date):
        """Return dates for a supported Profit and Loss period preset."""
        if not self.env.user.has_group('account.group_account_readonly'):
            from odoo.exceptions import AccessError
            raise AccessError(_('You are not allowed to read accounting reports.'))
        report = self.env['account.financial.report'].browse(int(report_id)).exists()
        profit_loss = self.env.ref('flousflow_accounting.apr__account_financial_report_profitandloss0')
        if report != profit_loss:
            from odoo.exceptions import AccessError
            raise AccessError(_('This period selector is only available for Profit and Loss.'))

        anchor = fields.Date.to_date(anchor_date) if anchor_date else fields.Date.context_today(self)
        if period_type == 'month':
            date_from = anchor + relativedelta(day=1)
            date_to = anchor + relativedelta(day=31)
        elif period_type == 'quarter':
            quarter_month = ((anchor.month - 1) // 3) * 3 + 1
            date_from = anchor.replace(month=quarter_month, day=1)
            date_to = date_from + relativedelta(months=3, days=-1)
        elif period_type == 'fiscal_year':
            dates = self.env.company.compute_fiscalyear_dates(anchor)
            date_from, date_to = dates['date_from'], dates['date_to']
        else:
            raise UserError(_('Unsupported report period.'))
        return {'date_from': fields.Date.to_string(date_from), 'date_to': fields.Date.to_string(date_to)}

    @api.model
    def get_interactive_data(self, report_id, date_from, date_to, target_move='posted',
                             journal_ids=None, comparison=False, debit_credit=False,
                             comparison_context=None, period_type=None,
                             comparison_mode='previous_period', comparison_date_from=None,
                             comparison_date_to=None, comparison_periods=1,
                             comparison_period_ranges=None, financial_budget_id=None,
                             cash_basis=False, analytic_account_ids=None,
                             analytic_account_groupby_ids=None, analytic_plan_groupby_ids=None,
                             analytic_group_account_ids=None):
        """Return the native financial-report hierarchy for the Odoo web client."""
        if not self.env.user.has_group('account.group_account_readonly'):
            from odoo.exceptions import AccessError
            raise AccessError(_('You are not allowed to read accounting reports.'))
        report = self.env['account.financial.report'].browse(int(report_id)).exists()
        if not report or report.parent_id:
            from odoo.exceptions import AccessError
            raise AccessError(_('Select an available root financial report.'))
        company = self.env.company
        profit_loss = self.env.ref('flousflow_accounting.apr__account_financial_report_profitandloss0')
        financial_budget = self.env['account.financial.budget']
        if financial_budget_id:
            if report != profit_loss:
                raise UserError(_('Financial budgets are only available on the Profit and Loss report.'))
            financial_budget = financial_budget.browse(int(financial_budget_id)).exists()
            if not financial_budget or financial_budget.company_id != company:
                raise UserError(_('The selected financial budget is unavailable for this company.'))
        if report == profit_loss and not date_from and not date_to:
            fiscal_dates = company.compute_fiscalyear_dates(fields.Date.context_today(self))
            date_from, date_to = fiscal_dates['date_from'], fiscal_dates['date_to']
        journals = self.env['account.journal'].with_context(active_test=False).search([
            ('company_id', 'child_of', company.id),
        ])
        if journal_ids is not None and journal_ids is not False:
            requested = {int(journal_id) for journal_id in journal_ids}
            journals = journals.filtered(lambda journal: journal.id in requested)
        analytic_accounts = self.env['account.analytic.account'].browse([])
        if analytic_account_ids is not None and analytic_account_ids is not False:
            requested_analytic_ids = {int(analytic_id) for analytic_id in analytic_account_ids}
            analytic_accounts = self.env['account.analytic.account'].search([
                ('id', 'in', list(requested_analytic_ids)),
                '|', ('company_id', '=', False), ('company_id', 'child_of', company.id),
            ])
            if set(analytic_accounts.ids) != requested_analytic_ids:
                raise UserError(_('One or more selected analytic accounts are unavailable for this company.'))
        analytic_account_groups = self.env['account.analytic.account'].browse([])
        requested_group_account_ids = {int(value) for value in (analytic_account_groupby_ids or [])}
        if requested_group_account_ids:
            analytic_account_groups = self.env['account.analytic.account'].search([
                ('id', 'in', list(requested_group_account_ids)),
                '|', ('company_id', '=', False), ('company_id', 'child_of', company.id),
            ])
            if set(analytic_account_groups.ids) != requested_group_account_ids:
                raise UserError(_('One or more selected analytic grouping accounts are unavailable for this company.'))
        requested_allocation_ids = ({int(value) for value in analytic_group_account_ids}
                                    if analytic_group_account_ids is not None
                                    and analytic_group_account_ids is not False else set())
        analytic_group_accounts = self.env['account.analytic.account'].browse([])
        if requested_allocation_ids:
            analytic_group_accounts = self.env['account.analytic.account'].search([
                ('id', 'in', list(requested_allocation_ids)),
                '|', ('company_id', '=', False), ('company_id', 'child_of', company.id),
            ])
            if set(analytic_group_accounts.ids) != requested_allocation_ids:
                raise UserError(_('One or more allocated analytic accounts are unavailable for this company.'))
        requested_plan_ids = {int(value) for value in (analytic_plan_groupby_ids or [])}
        analytic_plans = self.env['account.analytic.plan'].browse([])
        available_analytic_plans = self.env['account.analytic.plan'].search([])
        if requested_plan_ids:
            analytic_plans = self.env['account.analytic.plan'].search([
                ('id', 'in', list(requested_plan_ids)),
            ])
            if set(analytic_plans.ids) != requested_plan_ids:
                raise UserError(_('One or more selected analytic grouping plans are unavailable for this company.'))
        context = {
            'date_from': date_from or False,
            'date_to': date_to or False,
            'state': 'all' if target_move == 'all' else 'posted',
            'strict_range': bool(date_from),
            'company_id': company.id,
            'journal_ids': journals.ids,
            'tax_exigible': bool(cash_basis),
            'ff_report_cash_balance_sheet': bool(
                cash_basis and report == self.env.ref('flousflow_accounting.apr__account_financial_report_balancesheet0')
                and company.ff_financial_report_profile == 'operating'
            ),
            'ff_report_cash_basis': bool(
                cash_basis and report == profit_loss and company.ff_financial_report_profile == 'operating'
            ),
            'analytic_account_ids': analytic_accounts,
        }
        if analytic_group_account_ids is not None and analytic_group_account_ids is not False:
            context['analytic_group_account_ids'] = analytic_group_accounts.ids
        data = {
            'account_report_id': (report.id, report.display_name),
            'used_context': context,
            'enable_filter': bool(comparison) and comparison_mode != 'percentage_of',
            'debit_credit': bool(debit_credit),
        }
        if data['enable_filter']:
            start = fields.Date.to_date(date_from) if date_from else False
            end = fields.Date.to_date(date_to) if date_to else fields.Date.context_today(self)
            periods = int(comparison_periods or 1)
            if periods < 1:
                raise UserError(_('The number of comparison periods must be positive.'))
            if comparison_period_ranges:
                comparison_contexts = []
                for period_range in comparison_period_ranges:
                    comparison_start = fields.Date.to_date(period_range.get('date_from')) if period_range.get('date_from') else False
                    comparison_end = fields.Date.to_date(period_range.get('date_to')) if period_range.get('date_to') else False
                    if not comparison_start and not comparison_end:
                        raise UserError(_('Select a valid comparison date range.'))
                    if comparison_start and comparison_end and comparison_start > comparison_end:
                        raise UserError(_('The comparison start date must be on or before its end date.'))
                    comparison_contexts.append(dict(
                        context,
                        date_from=comparison_start.isoformat() if comparison_start else False,
                        date_to=comparison_end.isoformat() if comparison_end else False,
                        strict_range=True,
                    ))
            elif comparison_mode == 'custom':
                comparison_start = fields.Date.to_date(comparison_date_from) if comparison_date_from else False
                comparison_end = fields.Date.to_date(comparison_date_to) if comparison_date_to else False
                if not comparison_start or not comparison_end or comparison_start > comparison_end:
                    raise UserError(_('Select a valid comparison date range.'))
                comparison_contexts = [dict(
                    context, date_from=comparison_start.isoformat(),
                    date_to=comparison_end.isoformat(), strict_range=True,
                )]
            elif comparison_context is not None:
                comparison_contexts = [dict(context, **comparison_context)]
            elif start:
                comparison_contexts = []
                period_count = 1 if comparison_mode == 'same_period_last_year' else periods
                for period_index in range(1, period_count + 1):
                    if comparison_mode == 'same_period_last_year':
                        comparison_start = start - relativedelta(years=1)
                        comparison_end = end - relativedelta(years=1)
                    elif period_type == 'fiscal_year' or (
                            start.month == 1 and start.day == 1 and end.month == 12 and end.day == 31
                            and period_type is None):
                        comparison_start = start - relativedelta(years=period_index)
                        comparison_end = comparison_start + relativedelta(years=1, days=-1)
                    elif period_type == 'quarter':
                        comparison_start = start - relativedelta(months=3 * period_index)
                        comparison_end = comparison_start + relativedelta(months=3, days=-1)
                    elif period_type == 'month':
                        comparison_start = start - relativedelta(months=period_index)
                        comparison_end = comparison_start + relativedelta(months=1, days=-1)
                    else:
                        days = (end - start).days + 1
                        comparison_end = start - relativedelta(days=days * (period_index - 1) + 1)
                        comparison_start = comparison_end - relativedelta(days=days - 1)
                    comparison_contexts.append(dict(
                        context, date_from=comparison_start.isoformat(),
                        date_to=comparison_end.isoformat(), strict_range=True,
                    ))
            else:
                comparison_contexts = [dict(
                    context, date_from=False, date_to=(end - relativedelta(years=1)).isoformat(),
                )]
            data['comparison_contexts'] = comparison_contexts
            data['comparison_context'] = comparison_contexts[0]
        hidden_wrapper = self.env.ref('flousflow_accounting.apr__account_financial_report_liabilitysum0')
        current_asset_types = {'asset_cash', 'asset_receivable', 'asset_current', 'asset_prepayments'}
        fixed_asset_types = {'asset_fixed', 'asset_non_current'}
        current_liability_types = {'liability_current', 'liability_credit_card', 'liability_payable'}

        def account_domain_for_types(types):
            domains = []
            ordinary_types = set(types)
            special_domains = {
                'asset_receivable': [('account_type', '=', 'asset_receivable'), ('non_trade', '=', False)],
                'asset_current': Domain.OR([
                    [('account_type', '=', 'asset_current')],
                    [('account_type', '=', 'asset_receivable'), ('non_trade', '=', True)],
                ]),
                'liability_current': Domain.OR([
                    [('account_type', '=', 'liability_current')],
                    [('account_type', '=', 'liability_payable'), ('non_trade', '=', True)],
                ]),
                'liability_payable': [('account_type', '=', 'liability_payable'), ('non_trade', '=', False)],
            }
            for account_type, domain in special_domains.items():
                if account_type in ordinary_types:
                    domains.append(domain)
                    ordinary_types.remove(account_type)
            if ordinary_types:
                domains.append([('account_type', 'in', list(ordinary_types))])
            return Domain.AND([
                Domain.OR(domains),
                [('company_ids', 'child_of', company.id)],
            ])

        def account_ids_for_types(types):
            return self.env['account.account'].with_context(active_test=False).search(account_domain_for_types(types)).ids

        def accounts_for_report_node(node, seen=None):
            seen = set(seen or ())
            if not node or node.id in seen:
                return set()
            seen.add(node.id)
            if node.type == 'accounts':
                return set(self.env['account.account'].with_context(active_test=False).search([
                    ('id', 'in', node.account_ids.ids),
                    ('company_ids', 'child_of', company.id),
                ]).ids)
            if node.type == 'account_type':
                return set(self.env['account.account'].with_context(active_test=False).search([
                    ('account_type', 'in', node.account_type_ids.mapped('type')),
                    ('company_ids', 'child_of', company.id),
                ]).ids)
            if node.type == 'account_report':
                return accounts_for_report_node(node.account_report_id, seen)
            return set().union(*(accounts_for_report_node(child, seen)
                                 for child in node.children_ids)) if node.children_ids else set()

        def amount_row(name, row_type, row_key, level, accounts, show_amount=True,
                       extra_account_ids=()):
            values = {
                field: sum(account.get(field, 0.0) for account in accounts)
                for field in ('debit', 'credit', 'balance', 'balance_cmp')
            }
            comparison_count = len(data.get('comparison_contexts', []))
            values['balance_cmp_list'] = [
                sum((account.get('balance_cmp_list') or [account.get('balance_cmp', 0.0)])[index]
                    for account in accounts
                    if index < len(account.get('balance_cmp_list') or [account.get('balance_cmp', 0.0)]))
                for index in range(comparison_count)
            ]
            if values['balance_cmp_list']:
                values['balance_cmp'] = values['balance_cmp_list'][0]
            account_ids = set()
            for account in accounts:
                if account.get('account_id'):
                    account_ids.add(account['account_id'])
                account_ids.update(account.get('account_ids', []))
            account_ids.update(extra_account_ids)
            return {
                'name': name, 'type': row_type, 'row_key': row_key, 'level': level,
                'show_amount': show_amount,
                'account_ids': sorted(account_ids),
                **values,
            }

        def add_formula_info(line):
            """Expose the calculation behind a report line for its info popover."""
            row_key = line.get('row_key', '')
            row_type = line.get('type')
            report_formula_by_id = {
                self.env.ref('flousflow_accounting.apr__account_financial_report_assets0').id:
                    'CA.balance + FA.balance + PNCA.balance',
                self.env.ref('flousflow_accounting.apr__account_financial_report_balancesheet0').id:
                    'L.balance + EQ.balance',
                self.env.ref('flousflow_accounting.apr__account_financial_report_income0').id:
                    'REV.balance + OIN.balance',
                self.env.ref('flousflow_accounting.apr__account_financial_report_expense0').id:
                    'EXP.balance + DEP.balance + COS.balance',
                self.env.ref('flousflow_accounting.apr__account_financial_report_liability0').id:
                    'CL.balance + NL.balance',
                self.env.ref('flousflow_accounting.apr__account_financial_report_equity0').id:
                    'EQU.balance + EAR.balance + OCI.balance',
            }
            aggregate_formulas = {
                'asset-current-': 'BA.balance + REC.balance + CAS.balance + PRE.balance',
                'asset-total-current-': 'BA.balance + REC.balance + CAS.balance + PRE.balance',
                'asset-total-': 'CA.balance + FA.balance + PNCA.balance',
                'liability-current-': 'CL1.balance + CL2.balance + CL3.balance',
                'liability-total-current-': 'CL1.balance + CL2.balance + CL3.balance',
                'liability-total-': 'CL.balance + NL.balance',
                'earnings-': 'PYE.balance + CYE.balance',
                'equity-accounts-': "[('account_id.account_type', '=', 'equity')]",
                'current-year-earnings-': "[('account_id.account_type', 'in', ['income', 'income_other', 'expense_direct_cost', 'expense', 'expense_depreciation', 'expense_other'])]",
                'previous-years-earnings-': "[('account_id.account_type', 'in', ['income', 'income_other', 'expense_direct_cost', 'expense', 'expense_depreciation', 'expense_other', 'equity_unaffected'])]",
                'earnings-total-': 'PYE.balance + CYE.balance',
                'equity-total-': 'EQU.balance + EAR.balance + OCI.balance',
                'liabilities-equity-total-': 'L.balance + EQ.balance',
                'pnl-income-total-': 'OPINC.balance',
                'pnl-gross-profit-': 'OPINC.balance - COS.balance',
                'pnl-operating-expenses-total-': 'EXP.balance',
                'pnl-operating-income-': 'OPINC.balance - COS.balance - EXP.balance',
                'pnl-other-income-': 'OIN.balance',
                'pnl-other-expenses-': "[('account_id.account_type', 'in', ['expense_depreciation', 'expense_other'])]",
                'pnl-net-income-': ('OPINC.balance - COS.balance - EXP.balance' if source_template else
                                    'OPINC.balance + OIN.balance - COS.balance - EXP.balance'),
            }
            domain_formulas = {}
            formula = next((value for prefix, value in aggregate_formulas.items()
                            if row_key.startswith(prefix)), None)
            if not formula and line.get('report_id') in report_formula_by_id:
                formula = report_formula_by_id[line['report_id']]
            if not formula:
                formula = next((value for prefix, value in domain_formulas.items()
                                if row_key.startswith(prefix)), None)
            if not formula and row_key.startswith('account-type-'):
                account_type = self.env['account.account.type'].browse(int(row_key.rsplit('-', 1)[-1]))
                if account_type.exists():
                    line['account_type'] = account_type.type
            account_type_domains = {
                'asset_receivable': "[('account_id.account_type', '=', 'asset_receivable'), ('account_id.non_trade', '=', False)]",
                'asset_current': "['|', ('account_id.account_type', '=', 'asset_current'), '&', ('account_id.account_type', '=', 'asset_receivable'), ('account_id.non_trade', '=', True)]",
                'liability_current': "['|', ('account_id.account_type', '=', 'liability_current'), '&', ('account_id.account_type', '=', 'liability_payable'), ('account_id.non_trade', '=', True)]",
                'liability_payable': "[('account_id.account_type', '=', 'liability_payable'), ('account_id.non_trade', '=', False)]",
            }
            if row_type != 'account' and line.get('account_type') in account_type_domains:
                formula = account_type_domains[line['account_type']]
            engine = 'Aggregate Other Formulas' if formula and row_type in {'report', 'group', 'total'} else 'Odoo Domain'
            subformula = None
            if not formula:
                account_type = line.get('account_type')
                if account_type:
                    formula = "[('account_id.account_type', '=', '%s')]" % account_type
                    if account_type in {'liability_current', 'liability_credit_card', 'liability_payable',
                                        'liability_non_current', 'equity', 'income', 'income_other'}:
                        subformula = '-sum'
                    else:
                        subformula = 'sum'
                elif line.get('account_id'):
                    formula = "[('account_id', '=', %s)]" % line['account_id']
                    subformula = 'sum'
                else:
                    formula = '0.0'
                    engine = 'Odoo Domain'
            line['formula_info'] = {
                'engine': engine,
                'label': 'balance',
                'formula': formula,
                'subformula': subformula,
                'value': line.get('balance', 0.0),
            }
            return line

        def account_lines_for_types(types, context):
            accounts = self.env['account.account'].with_context(active_test=False).search([
                ('account_type', 'in', list(types)),
                ('company_ids', 'child_of', company.id),
            ])
            balances = self.with_context(context)._compute_account_balance(accounts)
            if data.get('comparison_contexts'):
                for comparison_context in data['comparison_contexts']:
                    comparison_balances = self.with_context(comparison_context)._compute_account_balance(accounts)
                    for account_id, values in balances.items():
                        values.setdefault('balance_cmp_list', []).append(
                            comparison_balances[account_id]['balance']
                        )
                for values in balances.values():
                    values['balance_cmp'] = values['balance_cmp_list'][0]
            return balances

        source_template = company.ff_financial_report_profile == 'operating'

        def source_label(english, arabic):
            return arabic if (get_lang(self.env).code or '').startswith('ar') else _(english)

        def profit_and_loss_lines(context):
            if source_template:
                # The source Net Profit expression is OPINC - COS - EXP.
                types = {'income', 'expense_direct_cost', 'expense'}
                balances = account_lines_for_types(types, context)
                details = [{
                    'account_id': account_id,
                    'account_type': self.env['account.account'].browse(account_id).account_type,
                    'debit': value['debit'], 'credit': value['credit'],
                    'balance': -value['balance'],
                } for account_id, value in balances.items()]
                return sum(row['balance'] for row in details), details
            profit_report = self.env.ref('flousflow_accounting.apr__account_financial_report_profitandloss0')
            profit_data = {
                'account_report_id': (profit_report.id, profit_report.display_name),
                'used_context': context,
                'enable_filter': False,
                'debit_credit': False,
            }
            direct_report_ids = set(profit_report.children_ids.ids)
            report_lines = self.get_account_lines(profit_data)
            top_lines = [row for row in report_lines if row.get('report_id') in direct_report_ids]
            detail_lines = [row for row in report_lines if row.get('account_id')]
            return sum(row['balance'] for row in top_lines), detail_lines

        def profit_and_loss_summary_lines():
            """Mirror the Odoo Enterprise Profit and Loss line tree and formulas."""
            language_code = get_lang(self.env).code or ''

            def line_label(english, arabic):
                return arabic if language_code.startswith('ar') else _(english)

            report_key = report.id

            def category_line(name, key, account_types, sign, level, account_type=False,
                              show_amount=True):
                balances = account_lines_for_types(account_types, context)
                account_lines = []
                for account_id, values in balances.items():
                    activity_amounts = [
                        values.get(field, 0.0)
                        for field in ('debit', 'credit', 'balance', 'balance_cmp')
                    ]
                    activity_amounts.extend(values.get('balance_cmp_list', []))
                    if not any(not company.currency_id.is_zero(amount or 0.0)
                               for amount in activity_amounts):
                        continue
                    account = self.env['account.account'].browse(account_id)
                    account_lines.append({
                        'name': ' '.join(part for part in (account.code, account.name) if part),
                        'account_id': account_id,
                        'account_type': account.account_type,
                        'debit': values.get('debit', 0.0),
                        'credit': values.get('credit', 0.0),
                        'balance': sign * values.get('balance', 0.0),
                        'balance_cmp': sign * values.get('balance_cmp', 0.0),
                        'balance_cmp_list': [sign * amount for amount in values.get('balance_cmp_list', [])],
                    })
                row = amount_row(
                    name, 'group', f'pnl-{key}-{report_key}', level, account_lines,
                    show_amount=show_amount,
                    extra_account_ids=account_ids_for_types(account_types),
                )
                if account_type:
                    row['account_type'] = account_type
                details = [{
                    **account_line,
                    'row_key': f"account-pnl-{key}-{account_line['account_id']}",
                    'level': level + 1,
                } for account_line in account_lines]
                return row, details

            revenue, revenue_details = category_line(
                line_label('Revenue', 'الإيرادات'),
                'revenue', {'income'}, -1, 0, 'income',
            )
            cost, cost_details = category_line(
                line_label('Cost of Revenue', 'تكاليف الإيرادات'),
                'cost-of-revenue-accounts', {'expense_direct_cost'}, 1, 0, 'expense_direct_cost',
            )
            operating_expenses, expense_details = category_line(
                line_label('Operating Expenses', 'نفقات التشغيل'),
                'operating-expenses-accounts', {'expense'}, 1, 0, 'expense', show_amount=False,
            )
            other_income, other_income_details = category_line(
                line_label('Other Income', 'دخل آخر'),
                'other-income', {'income_other'}, -1, 0, 'income_other',
            )
            other_expenses, other_expense_details = category_line(
                line_label('Other Expenses', 'نفقات أخرى'),
                'other-expenses', {'expense_depreciation', 'expense_other'}, 1, 0,
            )
            distributions, distributions_details = category_line(
                line_label('Distributions and Withdrawals', 'التوزيعات والسحوبات'),
                'distributions-withdrawals', {'equity_unaffected'}, 1, 0, 'equity_unaffected',
            )

            def formula_row(name, key, level, inputs, calculate):
                row = amount_row(
                    name, 'report', f'pnl-{key}-{report_key}', level, list(inputs.values()),
                )
                row['balance'] = calculate({
                    input_key: input_line.get('balance', 0.0)
                    for input_key, input_line in inputs.items()
                })
                comparison_count = len(data.get('comparison_contexts', []))
                row['balance_cmp_list'] = []
                for comparison_index in range(comparison_count):
                    row['balance_cmp_list'].append(calculate({
                        input_key: (
                            input_line.get('balance_cmp_list', [])[comparison_index]
                            if comparison_index < len(input_line.get('balance_cmp_list', []))
                            else input_line.get('balance_cmp', 0.0)
                        )
                        for input_key, input_line in inputs.items()
                    }))
                if row['balance_cmp_list']:
                    row['balance_cmp'] = row['balance_cmp_list'][0]
                return row

            gross_profit = formula_row(
                line_label('Gross Profit', 'إجمالي الربح'),
                'gross-profit', 0, {'revenue': revenue, 'cost': cost},
                lambda values: values['revenue'] - values['cost'],
            )
            operating_expenses_total = formula_row(
                line_label('Total Operating Expenses', 'إجمالي نفقات التشغيل'),
                'operating-expenses-total', 0, {'expenses': operating_expenses},
                lambda values: values['expenses'],
            )
            operating_income = formula_row(
                line_label('Operating Income (or Loss)', 'الدخل التشغيلي (أو الخسارة التشغيلية)'),
                'operating-income', 0,
                {'gross': gross_profit, 'expenses': operating_expenses},
                lambda values: values['gross'] - values['expenses'],
            )
            net_income = formula_row(
                line_label('Net Income', 'صافي الدخل'),
                'net-income', 0,
                {'operating': operating_income, 'other_income': other_income,
                 'other_expenses': other_expenses},
                lambda values: values['operating'] + values['other_income'] - values['other_expenses'],
            )
            if source_template:
                # Keep the source's report hierarchy and its operating-result formula.
                net_income['name'] = line_label('Net Profit', 'صافي الربح')
                net_income['balance'] = operating_income['balance']
                net_income['balance_cmp'] = operating_income.get('balance_cmp', 0.0)
                net_income['balance_cmp_list'] = operating_income.get('balance_cmp_list', [])
                income_header = {**revenue, 'name': line_label('Income', 'الدخل')}
                gross_profit['level'] = 1
                operating = {**revenue, 'name': line_label('Operating Income', 'الدخل التشغيلي'),
                             'row_key': f'pnl-operating-revenue-{report_key}', 'level': 2}
                cost['level'] = 2
                for detail in revenue_details + cost_details:
                    detail['level'] = 3
                gross_total = {**gross_profit, 'type': 'total', 'level': 1,
                               'row_key': f'pnl-gross-total-{report_key}',
                               'name': line_label('Total Gross Profit', 'إجمالي إجمالي الربح')}
                income_total = {**revenue, 'type': 'total', 'level': 0,
                                'row_key': f'pnl-income-total-{report_key}',
                                'name': line_label('Total Income', 'إجمالي الدخل')}
                cost_total = {**cost, 'type': 'total',
                              'row_key': f'pnl-cost-total-{report_key}',
                              'name': line_label('Total Cost of Revenue', 'إجمالي تكاليف الإيرادات')}
                expense_group = {**operating_expenses, 'show_amount': True,
                                 'name': line_label('Expenses', 'النفقات')}
                expense_details_group = {**expense_group, 'level': 1,
                                        'row_key': f'pnl-expense-detail-{report_key}'}
                for detail in expense_details:
                    detail['level'] = 2
                expense_total = {**operating_expenses_total, 'name': line_label('Total Expenses', 'إجمالي النفقات')}
                return [
                    net_income, income_header, gross_profit, operating, *revenue_details,
                    cost, *cost_details, cost_total, gross_total, income_total,
                    expense_group, expense_details_group, *expense_details, expense_total,
                ]
            return [
                revenue,
                *revenue_details,
                cost,
                *cost_details,
                gross_profit,
                operating_expenses,
                *expense_details,
                operating_expenses_total,
                operating_income,
                other_income,
                *other_income_details,
                other_expenses,
                *other_expense_details,
                net_income,
                distributions,
                *distributions_details,
            ]

        all_lines = [] if report == profit_loss else self.get_account_lines(data)
        lines = profit_and_loss_summary_lines() if report == profit_loss else []
        expanded_group_keys = [
            line.get('row_key')
            for line in lines
            if line.get('type') == 'group' and line.get('row_key')
        ]
        index = len(all_lines) if report == profit_loss else 0
        while index < len(all_lines):
            line = all_lines[index]
            if line.get('report_id') in (report.id, hidden_wrapper.id):
                index += 1
                continue
            section = self.env['account.financial.report'].browse(line['report_id']) if line.get('report_id') else False
            if financial_budget and section:
                line['account_ids'] = sorted(accounts_for_report_node(section))
            equity_report = self.env.ref('flousflow_accounting.apr__account_financial_report_equity0')
            parent = section.parent_id if section else self.env['account.financial.report']
            while parent:
                if parent == hidden_wrapper:
                    line['level'] = max(line['level'] - 1, 1)
                    break
                parent = parent.parent_id
            if not section or (section.type != 'account_type' and section != equity_report):
                if line.get('account_id'):
                    line['row_key'] = f"account-{line['account_id']}"
                lines.append(line)
                index += 1
                continue

            account_lines = []
            next_index = index + 1
            while next_index < len(all_lines) and all_lines[next_index].get('type') == 'account':
                account_lines.append(all_lines[next_index])
                next_index += 1
            categories = []
            type_order = {
                'asset_cash': 10, 'asset_receivable': 20, 'asset_current': 30,
                'asset_prepayments': 40, 'asset_fixed': 50, 'asset_non_current': 60,
                'liability_current': 70, 'liability_credit_card': 80,
                'liability_payable': 90, 'liability_non_current': 100,
            }
            ordered_types = section.account_type_ids.sorted(
                key=lambda account_type: (type_order.get(account_type.type, 1000), account_type.id)
            )
            for account_type in ordered_types:
                category_accounts = [account for account in account_lines
                                     if account.get('account_type') == account_type.type
                                     and (account_type.type != 'asset_receivable' or not account.get('non_trade'))
                                     and (account_type.type != 'liability_payable' or not account.get('non_trade'))]
                if account_type.type == 'asset_current':
                    category_accounts.extend(
                        account for account in account_lines
                        if account.get('account_type') == 'asset_receivable' and account.get('non_trade')
                    )
                elif account_type.type == 'liability_current':
                    category_accounts.extend(
                        account for account in account_lines
                        if account.get('account_type') == 'liability_payable' and account.get('non_trade')
                    )
                category_name = {
                    'asset_prepayments': source_label('Prepayments', 'المدفوعات المسددة مقدمًا'),
                    'asset_fixed': source_label('Fixed Assets', 'الأصول الثابتة'),
                    'asset_non_current': source_label('Non-current Assets', 'الأصول غير المتداولة'),
                    'liability_credit_card': source_label('Credit Card', 'بطاقة الائتمان'),
                    'liability_non_current': source_label('Non-current Liabilities', 'الالتزامات غير المتداولة'),
                    'asset_cash': source_label('Bank and Cash Accounts', 'الحسابات البنكية والنقدية'),
                    'asset_receivable': source_label('Receivables', 'المدينون'),
                    'asset_current': source_label('Current Assets', 'الأصول المتداولة'),
                    'liability_payable': source_label('Payables', 'الدائنون'),
                    'liability_current': source_label('Current Liabilities', 'الالتزامات الجارية'),
                }.get(account_type.type, account_type.name)
                categories.append((account_type, category_accounts, category_name))

            if section.id == self.env.ref('flousflow_accounting.apr__account_financial_report_assets0').id:
                line['name'] = source_label('ASSETS', 'الأصول')
                line['show_amount'] = False
                lines.append(line)
                current = [(record, accounts, name) for record, accounts, name in categories
                           if record.type in current_asset_types]
                current_key = f"asset-current-{section.id}"
                lines.append(amount_row(source_label('Current Assets', 'الأصول المتداولة'), 'group', current_key,
                                        line['level'] + 1,
                                        [account for _, accounts, _ in current for account in accounts]
                                        if source_template else [], show_amount=source_template))
                expanded_group_keys.append(current_key)
                for record, accounts, name in current:
                    key = f"account-type-{section.id}-{record.id}"
                    lines.append(amount_row(name, 'category', key, line['level'] + 2,
                                            accounts,
                                            extra_account_ids=account_ids_for_types({record.type})))
                    for account in accounts:
                        lines.append({**account, 'row_key': f"account-{account['account_id']}",
                                      'level': line['level'] + 3})
                lines.append(amount_row(source_label('Total Current Assets', 'إجمالي الأصول المتداولة'), 'total', f"asset-total-current-{section.id}",
                                        line['level'] + 1,
                                        [account for _, accounts, _ in current for account in accounts],
                                        extra_account_ids=account_ids_for_types(
                                            {record.type for record, _, _ in current})))
                for record, accounts, name in categories:
                    if record.type not in fixed_asset_types:
                        continue
                    if source_template:
                        name = {
                            'asset_fixed': source_label('Plus Fixed Assets', 'بالإضافة إلى الأصول الثابتة'),
                            'asset_non_current': source_label('Plus Non-current Assets', 'بالإضافة إلى الأصول غير المتداولة'),
                        }.get(record.type, name)
                    lines.append(amount_row(name, 'category', f"account-type-{section.id}-{record.id}",
                                            line['level'] + 1, accounts,
                                            extra_account_ids=account_ids_for_types({record.type})))
                    for account in accounts:
                        lines.append({**account, 'row_key': f"account-{account['account_id']}",
                                      'level': line['level'] + 2})
                lines.append(amount_row(source_label('Total ASSETS', 'إجمالي الأصول'), 'total', f"asset-total-{section.id}",
                                        line['level'], account_lines,
                                        extra_account_ids=account_ids_for_types(
                                            {record.type for record, _, _ in categories})))
            elif section.id == self.env.ref('flousflow_accounting.apr__account_financial_report_liability0').id:
                line['name'] = source_label('LIABILITIES', 'الالتزامات')
                line['show_amount'] = False
                lines.append(line)
                current = [(record, accounts, name) for record, accounts, name in categories
                           if record.type in current_liability_types]
                current_key = f"liability-current-{section.id}"
                lines.append(amount_row(source_label('Current Liabilities', 'الالتزامات الجارية'), 'group', current_key,
                                        line['level'] + 1,
                                        [account for _, accounts, _ in current for account in accounts]
                                        if source_template else [], show_amount=source_template))
                expanded_group_keys.append(current_key)
                for record, accounts, name in current:
                    key = f"account-type-{section.id}-{record.id}"
                    lines.append(amount_row(name, 'category', key, line['level'] + 2,
                                            accounts,
                                            extra_account_ids=account_ids_for_types({record.type})))
                    for account in accounts:
                        lines.append({**account, 'row_key': f"account-{account['account_id']}",
                                      'level': line['level'] + 3})
                lines.append(amount_row(source_label('Total Current Liabilities', 'إجمالي الالتزامات الجارية'), 'total',
                                        f"liability-total-current-{section.id}", line['level'] + 1,
                                        [account for _, accounts, _ in current for account in accounts],
                                        extra_account_ids=account_ids_for_types(
                                            {record.type for record, _, _ in current})))
                for record, accounts, name in categories:
                    if record.type not in {'liability_non_current'}:
                        continue
                    if source_template:
                        name = source_label('Plus Non-current Liabilities', 'بالإضافة إلى الالتزامات غير المتداولة')
                    lines.append(amount_row(name, 'category', f"account-type-{section.id}-{record.id}",
                                            line['level'] + 1, accounts,
                                            extra_account_ids=account_ids_for_types({record.type})))
                    for account in accounts:
                        lines.append({**account, 'row_key': f"account-{account['account_id']}",
                                      'level': line['level'] + 2})
                lines.append(amount_row(source_label('Total LIABILITIES', 'إجمالي الالتزامات'), 'total', f"liability-total-{section.id}",
                                        line['level'], account_lines,
                                        extra_account_ids=account_ids_for_types(
                                            {record.type for record, _, _ in categories})))
            elif section.id == self.env.ref('flousflow_accounting.apr__account_financial_report_equity0').id:
                line['name'] = source_label('EQUITY', 'حقوق الملكية') if source_template else source_label('EQUITY (& EARNINGS)', 'حقوق الملكية والأرباح')
                line['show_amount'] = False
                lines.append(line)
                equity_details_start = len(lines)

                equity_accounts = account_lines_for_types({'equity'}, context)
                equity_lines = []
                for account_id, value in equity_accounts.items():
                    account = self.env['account.account'].browse(account_id)
                    equity_lines.append({
                        'name': ' '.join(part for part in (account.code, account.name) if part),
                        'account_id': account.id,
                        'account_type': account.account_type,
                        'debit': value['debit'],
                        'credit': value['credit'],
                        'balance': -value['balance'],
                    })
                lines.append(amount_row(source_label('Retained Earnings', 'الأرباح المحتجزة') if source_template else source_label('Capital', 'رأس المال'), 'category', f"equity-accounts-{section.id}",
                                        line['level'] + 1, equity_lines,
                                        extra_account_ids=account_ids_for_types({'equity'})))
                for account in equity_lines:
                    lines.append({**account, 'row_key': f"account-{account['account_id']}",
                                  'level': line['level'] + 2})

                earnings_key = f"earnings-{section.id}"
                earnings_start = len(lines)
                lines.append(amount_row(source_label('Unallocated Earnings', 'الأرباح غير المخصصة') if source_template else source_label('Earnings', 'الأرباح'), 'group', earnings_key,
                                        line['level'] + 1, [], show_amount=False))
                expanded_group_keys.append(earnings_key)
                year_dates = company.compute_fiscalyear_dates(fields.Date.to_date(date_to))
                fiscalyear_start = year_dates['date_from']
                current_context = dict(context, date_from=fiscalyear_start.isoformat(),
                                       date_to=date_to, strict_range=True)
                current_earnings, current_pnl_accounts = profit_and_loss_lines(current_context)
                profit_loss_types = {
                    'income', 'income_other', 'expense', 'expense_other',
                    'expense_depreciation', 'expense_direct_cost',
                }
                current_report_types = set()
                def collect_report_types(node, seen=None):
                    seen = set(seen or ())
                    if not node or node.id in seen:
                        return set()
                    seen.add(node.id)
                    if node.type == 'account_type':
                        return set(node.account_type_ids.mapped('type'))
                    if node.type == 'accounts':
                        return set(node.account_ids.mapped('account_type'))
                    if node.type == 'account_report':
                        return collect_report_types(node.account_report_id, seen)
                    return set().union(*(collect_report_types(child, seen)
                                         for child in node.children_ids)) if node.children_ids else set()
                current_report_types = collect_report_types(
                    self.env.ref('flousflow_accounting.apr__account_financial_report_profitandloss0')
                )
                if source_template:
                    current_report_types = {'income', 'expense_direct_cost', 'expense'}
                unreported_profit_loss_types = profit_loss_types - current_report_types
                current_earning_line = {
                    'name': source_label('Current Year Unallocated Earnings', 'أرباح السنة الحالية غير المخصصة'), 'type': 'category',
                    'row_key': f"current-year-earnings-{section.id}",
                    'level': line['level'] + 2, 'debit': sum(row.get('debit', 0.0) for row in current_pnl_accounts),
                    'credit': sum(row.get('credit', 0.0) for row in current_pnl_accounts),
                    'balance': current_earnings,
                    'account_ids': account_ids_for_types(profit_loss_types - unreported_profit_loss_types),
                    'detail_date_from': fiscalyear_start.isoformat(),
                    'detail_date_to': date_to,
                }
                lines.append(current_earning_line)

                prior_earnings = 0.0
                prior_accounts = []
                prior_account_ids = set()
                unreported_account_ids = set()
                unaffected_account_ids = set()
                prior_end = fields.Date.to_date(fiscalyear_start) - relativedelta(days=1)
                if prior_end:
                    prior_context = dict(context, date_from=False, date_to=prior_end.isoformat(),
                                         strict_range=False)
                    prior_result, prior_pnl_accounts = profit_and_loss_lines(prior_context)
                    prior_earnings += prior_result
                    prior_accounts.extend(prior_pnl_accounts)
                    prior_account_ids.update(row['account_id'] for row in prior_pnl_accounts
                                             if row.get('account_id'))
                if unreported_profit_loss_types:
                    unreported = account_lines_for_types(unreported_profit_loss_types, context)
                    for account_id, value in unreported.items():
                        account = self.env['account.account'].browse(account_id)
                        sign = -1 if account.account_type in {'income', 'income_other'} else 1
                        prior_earnings += sign * value['balance']
                        unreported_account_ids.add(account_id)
                        prior_accounts.append({
                            'account_id': account_id, 'account_type': account.account_type,
                            'debit': value['debit'], 'credit': value['credit'],
                            'balance': sign * value['balance'],
                        })
                unaffected = account_lines_for_types({'equity_unaffected'}, context)
                for account_id, value in unaffected.items():
                    account = self.env['account.account'].browse(account_id)
                    prior_accounts.append({
                        'account_id': account.id, 'debit': value['debit'],
                        'credit': value['credit'], 'balance': -value['balance'],
                    })
                    prior_earnings += -value['balance']
                    unaffected_account_ids.add(account_id)
                prior_row = {
                    'name': source_label('Previous Years Unallocated Earnings', 'الأرباح غير المخصصة للسنوات السابقة') if source_template else _('Previous Years Earnings'), 'type': 'category',
                    'row_key': f"previous-years-earnings-{section.id}",
                    'level': line['level'] + 2,
                    'debit': sum(row.get('debit', 0.0) for row in prior_accounts),
                    'credit': sum(row.get('credit', 0.0) for row in prior_accounts),
                    'balance': prior_earnings,
                    'account_ids': sorted({row['account_id'] for row in prior_accounts
                                           if row.get('account_id')}),
                    'detail_date_from': False,
                    'detail_date_to': prior_end.isoformat(),
                }
                detail_domains = []
                if prior_account_ids and prior_end:
                    detail_domains.append([('account_id', 'in', sorted(prior_account_ids)),
                                           ('date', '<=', prior_end.isoformat())])
                if unreported_account_ids:
                    detail_domains.append([('account_id', 'in', sorted(unreported_account_ids)),
                                           ('date', '<=', date_to)])
                if unaffected_account_ids:
                    detail_domains.append([('account_id', 'in', sorted(unaffected_account_ids)),
                                           ('date', '<=', date_to)])
                if detail_domains:
                    prior_row['detail_domain'] = list(Domain.OR(detail_domains))
                lines.append(prior_row)
                earnings_total = amount_row(source_label('Total Unallocated Earnings', 'إجمالي الأرباح غير المخصصة') if source_template else source_label('Total Earnings', 'إجمالي الأرباح'), 'total',
                                            f"earnings-total-{section.id}", line['level'] + 1,
                                            [current_earning_line, prior_row])
                lines.append(earnings_total)
                if source_template:
                    lines[earnings_start].update({
                        key: earnings_total[key]
                        for key in ('debit', 'credit', 'balance', 'balance_cmp', 'balance_cmp_list')
                    })
                    lines[earnings_start]['show_amount'] = True
                    lines[equity_details_start:] = lines[earnings_start:] + lines[equity_details_start:earnings_start]
                lines.append(amount_row(source_label('Total EQUITY', 'إجمالي حقوق الملكية') if source_template else source_label('Total EQUITY (& EARNINGS)', 'إجمالي حقوق الملكية والأرباح'), 'total',
                                        f"equity-total-{section.id}", line['level'],
                                        equity_lines + [current_earning_line, prior_row]))
                total_liabilities = next(
                    row for row in lines if row.get('row_key') ==
                    f"liability-total-{self.env.ref('flousflow_accounting.apr__account_financial_report_liability0').id}"
                )
                total_equity = lines[-1]
                lines.append(amount_row(source_label('LIABILITIES + EQUITY', 'الالتزامات وحقوق الملكية'), 'total',
                                        f"liabilities-equity-total-{section.id}", line['level'],
                                        [total_liabilities, total_equity]))

                next_index = index + 1
                while next_index < len(all_lines) and all_lines[next_index]['level'] > line['level']:
                    next_index += 1
                index = next_index
                continue
            else:
                lines.append(line)
                for record, accounts, name in categories:
                    key = f"account-type-{section.id}-{record.id}"
                    lines.append(amount_row(name, 'category', key, line['level'] + 1,
                                            accounts,
                                            extra_account_ids=account_ids_for_types({record.type})))
                    for account in accounts:
                        lines.append({**account, 'row_key': f"account-{account['account_id']}",
                                      'level': line['level'] + 2})
            index = next_index
        drafts_domain = [
            ('state', '=', 'draft'), ('company_id', 'child_of', company.id),
            ('journal_id', 'in', journals.ids),
        ]
        if date_from:
            drafts_domain.append(('date', '>=', date_from))
        if date_to:
            drafts_domain.append(('date', '<=', date_to))
        budget_lines = []
        if financial_budget:
            budget_lines = self.env['account.financial.budget.line'].search_read(
                [('budget_id', '=', financial_budget.id)], ['id', 'account_id', 'planned_amount'])
            budget_start = financial_budget.date_from
            budget_end = financial_budget.date_to
            report_start = fields.Date.to_date(date_from) if date_from else budget_start
            report_end = fields.Date.to_date(date_to) if date_to else budget_end
            overlap_start = max(report_start, budget_start)
            overlap_end = min(report_end, budget_end)
            overlap_days = max((overlap_end - overlap_start).days + 1, 0)
            budget_days = (budget_end - budget_start).days + 1
            period_ratio = overlap_days / budget_days if budget_days else 0.0
            amounts_by_account = {
                row['account_id'][0]: row['planned_amount'] * period_ratio for row in budget_lines
            }
            line_ids_by_account = {row['account_id'][0]: row['id'] for row in budget_lines}
            budget_amounts_by_type = {}
            for account in self.env['account.account'].browse(list(amounts_by_account)).exists():
                account_type = account.account_type
                budget_amounts_by_type[account_type] = (
                    budget_amounts_by_type.get(account_type, 0.0)
                    + amounts_by_account.get(account.id, 0.0)
                )
            revenue_budget = budget_amounts_by_type.get('income', 0.0)
            cost_budget = budget_amounts_by_type.get('expense_direct_cost', 0.0)
            operating_expense_budget = budget_amounts_by_type.get('expense', 0.0)
            other_income_budget = budget_amounts_by_type.get('income_other', 0.0)
            other_expense_budget = (
                budget_amounts_by_type.get('expense_depreciation', 0.0)
                + budget_amounts_by_type.get('expense_other', 0.0)
            )
            for line in lines:
                row_key = line.get('row_key', '')
                if row_key.startswith('pnl-gross-profit-'):
                    line['budget_amount'] = revenue_budget - cost_budget
                elif row_key.startswith('pnl-operating-income-'):
                    line['budget_amount'] = revenue_budget - cost_budget - operating_expense_budget
                elif row_key.startswith('pnl-net-income-'):
                    line['budget_amount'] = (
                        revenue_budget - cost_budget - operating_expense_budget
                        if source_template else
                        revenue_budget + other_income_budget - cost_budget
                        - operating_expense_budget - other_expense_budget
                    )
                else:
                    account_id = line.get('account_id')
                    account_ids = [account_id] if account_id else line.get('account_ids', [])
                    if account_ids:
                        line['budget_amount'] = sum(amounts_by_account.get(account, 0.0)
                                                    for account in account_ids)
                account_id = line.get('account_id')
                if account_id:
                    line['budget_line_id'] = line_ids_by_account.get(account_id)
        analytic_groups = []
        group_account_sets = []
        for account in analytic_account_groups:
            analytic_groups.append({'key': f'account:{account.id}', 'name': account.display_name})
            group_account_sets.append((f'account:{account.id}', [account.id]))
        for plan in analytic_plans:
            plan_accounts = self.env['account.analytic.account'].search([
                ('plan_id', 'child_of', plan.id),
                '|', ('company_id', '=', False), ('company_id', 'child_of', company.id),
            ])
            analytic_groups.append({'key': f'plan:{plan.id}', 'name': plan.display_name})
            group_account_sets.append((f'plan:{plan.id}', plan_accounts.ids))
        if group_account_sets:
            lines_by_key = {line.get('row_key'): line for line in lines if line.get('row_key')}
            for group_key, group_account_ids in group_account_sets:
                selected_group_accounts = (list(set(analytic_accounts.ids) & set(group_account_ids))
                                           if analytic_accounts else group_account_ids)
                if not selected_group_accounts:
                    grouped_by_key = {}
                else:
                    grouped = self.get_interactive_data(
                        report.id, date_from, date_to, target_move, journals.ids,
                        comparison, debit_credit, None, period_type, comparison_mode,
                        comparison_date_from, comparison_date_to, comparison_periods,
                        comparison_period_ranges, financial_budget.id or False, cash_basis,
                        False, analytic_group_account_ids=selected_group_accounts,
                    )
                    grouped_by_key = {line.get('row_key'): line for line in grouped['lines'] if line.get('row_key')}
                for row_key, line in lines_by_key.items():
                    grouped_line = grouped_by_key.get(row_key, {})
                    line.setdefault('analytic_group_values', {})[group_key] = {
                        field: grouped_line.get(field, [] if field == 'balance_cmp_list' else 0.0)
                        for field in ('balance', 'balance_cmp', 'balance_cmp_list')
                    }
        return {
            'name': report.display_name,
            'balance_label': source_label('Balance', 'الرصيد'),
            'lines': [add_formula_info(line) for line in lines],
            'expanded_report_ids': [
                line.get('row_key') or line.get('report_id')
                for line in lines
                if line.get('type') == 'report' and (line.get('row_key') or line.get('report_id'))
            ],
            'expanded_group_keys': expanded_group_keys,
            'date_from': date_from or False,
            'date_to': date_to,
            'currency_id': company.currency_id.id,
            'currency_symbol': company.currency_id.symbol,
            'company_id': company.id,
            'company_name': company.display_name,
            'draft_count': self.env['account.move'].search_count(drafts_domain),
            'journal_ids': journals.ids,
            'journals': [{'id': journal.id, 'name': journal.display_name} for journal in journals],
            'comparison_context': dict(
                data['comparison_context'], analytic_account_ids=analytic_accounts.ids,
                **({'analytic_group_account_ids': analytic_group_accounts.ids}
                   if analytic_group_accounts else {}),
            ) if data.get('comparison_context') else False,
            'comparison_contexts': [dict(
                item, analytic_account_ids=analytic_accounts.ids,
                **({'analytic_group_account_ids': analytic_group_accounts.ids}
                   if analytic_group_accounts else {}),
            ) for item in data.get('comparison_contexts', [])],
            'cash_basis': bool(cash_basis),
            'cash_basis_warning': (
                source_label(
                    'Cash-basis calculation has not been verified for this report.',
                    'لم يتم التحقق من حساب الأساس النقدي لهذا التقرير.',
                ) if source_template and cash_basis and report not in (
                    profit_loss, self.env.ref('flousflow_accounting.apr__account_financial_report_balancesheet0')
                ) else False
            ),
            'analytic_accounts': self.env['account.analytic.account'].search([
                '|', ('company_id', '=', False), ('company_id', 'child_of', company.id),
            ]).read(['name', 'plan_id']),
            'analytic_account_ids': analytic_accounts.ids,
            'analytic_groups': analytic_groups,
            'analytic_plans': available_analytic_plans.read(['name']),
            'analytic_account_groupby_ids': analytic_account_groups.ids,
            'analytic_plan_groupby_ids': analytic_plans.ids,
            'currency_scale_names': {
                'decimals': f'.{company.currency_id.symbol}',
                'units': company.currency_id.symbol,
                'thousands': f'K{company.currency_id.symbol}',
                'millions': f'M{company.currency_id.symbol}',
            },
            'cash_basis_domain': list(self.env['account.move.line']._get_tax_exigible_domain())
                                 if cash_basis else [],
            'financial_budget': {'id': financial_budget.id, 'name': financial_budget.name}
                                 if financial_budget else False,
            'can_edit_financial_budget': self.env.user.has_group('account.group_account_manager'),
        }

    @api.model
    def _get_report_values(self, docids, data=None):
        # Odoo's report download route may omit active_model/active_id from the
        # request context even though report_action carries the wizard record ID.
        data = data or {}
        context = self.env.context
        wizard_ids = [
            context.get('active_id'),
            (data.get('form') or {}).get('id'),
            *(data.get('ids') or []),
            *(docids or []),
        ]
        docs = self.env['accounting.report']
        for wizard_id in dict.fromkeys(wizard_ids):
            candidate = docs.browse(wizard_id).exists() if wizard_id else docs
            if candidate:
                docs = candidate
                break
        if not docs:
            raise UserError(_("The financial report wizard expired. Reopen the report and try again."))

        form = data.get('form')
        if not form:
            form = docs.read([
                'account_report_id', 'date_from', 'date_to', 'journal_ids', 'target_move',
                'company_id', 'date_from_cmp', 'date_to_cmp', 'filter_cmp', 'enable_filter',
                'debit_credit', 'comparison_period_ranges', 'comparison_sort',
                'comparison_display', 'comparison_mode', 'percentage_of_row_key',
                'financial_budget_id', 'cash_basis', 'analytic_account_ids',
                'analytic_account_groupby_ids', 'analytic_plan_groupby_ids',
            ])[0]
            report_form = {'form': form}
            form['comparison_context'] = docs._build_comparison_context(report_form)
            form['used_context'] = dict(
                docs._build_contexts(report_form), lang=get_lang(self.env).code,
            )

        report_data = docs._prepare_export_data(
            form, docs._get_interactive_report_data(form),
        )
        return {
            'doc_ids': docs.ids,
            'doc_model': docs._name,
            'data': form,
            'docs': docs,
            'time': time,
            'report_lines': report_data['lines'],
            'period_columns': report_data['period_columns'],
            'show_comparison_change': report_data['show_comparison_change'],
            'comparison_display': report_data['comparison_display'],
            'comparison_change_label': report_data['comparison_change_label'],
            'show_budget': report_data['show_budget'],
            'budget_label': report_data['budget_label'],
        }
