import time
from collections import defaultdict
from datetime import timedelta
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


# the amounts the report sums, as the template asks for them
SUMMED_FIELDS = ('debit', 'credit', 'debit - credit')
# the template asks for the lines partner by partner: they are read for this many partners at once
LINES_BATCH = 500


class ReportPartnerLedger(models.AbstractModel):
    _name = 'report.flousflow_accounting.apr__report_partnerledger'
    _description = 'Partner Ledger Report'

    @api.model
    def get_statement_open_items(self, partner_ids, date_to, account_scopes, journal_ids=None):
        """Open balances at the cutoff, including matches made after that date."""
        self.env['report.flousflow_accounting.apr__customer_statement_data']._check_report_access()
        scope_types = {
            'receivable': 'asset_receivable', 'payable': 'liability_payable',
        }
        if not isinstance(account_scopes, list) or not account_scopes or any(
                scope not in scope_types for scope in account_scopes):
            raise ValidationError(_('Choose a valid partner account type.'))
        cutoff = fields.Date.to_date(date_to)
        if not cutoff:
            raise ValidationError(_('Choose an end date for open items.'))
        validator = self.env['report.flousflow_accounting.apr__customer_statement_data']
        ids = validator._validated_ids('res.partner', partner_ids, _('partner'))
        if not ids:
            return {}
        partners = self.env['res.partner'].browse(ids).mapped('commercial_partner_id')
        companies = self.env['res.company'].search([('id', 'child_of', self.env.company.id)])
        domain = [
            ('company_id', 'in', companies.ids),
            ('partner_id.commercial_partner_id', 'in', partners.ids),
            ('account_id.account_type', 'in', [scope_types[s] for s in account_scopes]),
            ('parent_state', '=', 'posted'), ('date', '<=', cutoff),
            ('display_type', 'not in', ('line_section', 'line_note')),
            '|', '|', ('reconciled', '=', False),
            ('matched_debit_ids.max_date', '>', cutoff),
            ('matched_credit_ids.max_date', '>', cutoff),
        ]
        if journal_ids:
            domain.append(('journal_id', 'in', validator._validated_ids('account.journal', journal_ids, _('journal'))))
        lines = self.env['account.move.line'].search(domain, order='date_maturity, date, id', limit=20001)
        if len(lines) > 20000:
            raise ValidationError(_('Too many open items. Narrow the partner or journal selection.'))
        groups = defaultdict(dict)
        for line in lines:
            # Match Odoo's residual computation, excluding partials after the cutoff.
            debits = line.matched_credit_ids.filtered(lambda partial: partial.max_date <= cutoff)
            credits = line.matched_debit_ids.filtered(lambda partial: partial.max_date <= cutoff)
            company_currency = line.company_currency_id
            currency = line.currency_id or company_currency
            balance = company_currency.round(line.balance - sum(debits.mapped('amount')) + sum(credits.mapped('amount')))
            foreign_balance = currency.round(
                line.amount_currency - sum(debits.mapped('debit_amount_currency'))
                + sum(credits.mapped('credit_amount_currency'))
            )
            if company_currency.is_zero(balance) and currency.is_zero(foreign_balance):
                continue
            amount = foreign_balance if currency != company_currency else balance
            kind = 'payable' if line.account_id.account_type == 'liability_payable' else 'receivable'
            if kind == 'payable':
                amount = -amount
            partner_id = line.partner_id.commercial_partner_id.id
            key = (currency.id, kind)
            group = groups[partner_id].setdefault(key, {
                'currency_id': currency.id, 'kind': kind, 'lines': [], 'total': 0.0,
                'overdue': 0.0, 'ageing': [0.0] * 5,
            })
            due = line.date_maturity or line.date
            age = max((cutoff - due).days, 0)
            disputed = bool(line.move_id.followup_disputed)
            group['lines'].append({
                'id': line.id, 'move_id': line.move_id.id, 'name': line.move_id.name,
                'reference': line.move_id.ref or '', 'date': fields.Date.to_string(line.date),
                'due_date': fields.Date.to_string(due), 'days_overdue': age,
                'amount': amount, 'disputed': disputed,
            })
            group['total'] += amount
            if not disputed:
                if due <= cutoff:
                    group['overdue'] += amount
                bucket = 0 if age == 0 else 1 if age <= 30 else 2 if age <= 60 else 3 if age <= 90 else 4
                group['ageing'][bucket] += amount
        return {partner_id: list(values.values()) for partner_id, values in groups.items()}

    def _opening_balance_label(self):
        return 'الرصيد الافتتاحي' if (self.env.lang or '').startswith('ar') else 'Opening Balance'

    @api.model
    def get_interactive_data(self, period_type='fiscal_year', period_anchor=None,
                             custom_date_from=None, custom_date_to=None,
                             target_move='posted', partner_ids=None,
                             account_scope='trade', partner_tag_ids=None, sales_team_id=0):
        """Return the interactive Partner Ledger using the same posted move lines as the PDF."""
        if not any(self.env.user.has_group(group) for group in (
            'account.group_account_readonly', 'account.group_account_invoice',
            'account.group_account_user', 'account.group_account_manager',
        )):
            raise AccessError(_('You are not allowed to view the Partner Ledger.'))
        if target_move not in ('posted', 'all'):
            raise ValidationError(_('Choose a valid journal entry state.'))
        if account_scope not in ('trade', 'receivable', 'payable'):
            raise ValidationError(_('Choose a valid partner account type.'))
        date_from, date_to = self.env[
            'report.flousflow_accounting.apr__report_general_ledger'
        ]._get_interactive_period_dates(
            period_type, period_anchor, custom_date_from, custom_date_to
        )
        company = self.env.company
        companies = self.env['res.company'].search([('id', 'child_of', company.id)])
        account_types = {
            'trade': ('asset_receivable', 'liability_payable'),
            'receivable': ('asset_receivable',),
            'payable': ('liability_payable',),
        }[account_scope]
        accounts = self.env['account.account'].search([
            ('company_ids', 'in', companies.ids), ('active', '=', True),
            ('account_type', 'in', account_types),
        ])
        domain = [
            ('company_id', 'in', companies.ids), ('account_id', 'in', accounts.ids),
            ('partner_id', '!=', False), ('date', '>=', date_from), ('date', '<=', date_to),
            ('parent_state', 'in', ('posted', 'draft') if target_move == 'all' else ('posted',)),
            ('display_type', 'not in', ('line_section', 'line_note')),
        ]
        domain += self._partner_sales_team_domain(sales_team_id, companies.ids)
        if partner_ids:
            try:
                ids = list({int(value) for value in partner_ids})
            except (TypeError, ValueError):
                raise ValidationError(_('Invalid partner selection.'))
            found = self.env['res.partner'].search([('id', 'in', ids)])
            if len(found) != len(ids):
                raise ValidationError(_('One or more selected partners are unavailable.'))
            domain.append(('partner_id.commercial_partner_id', 'in', found.mapped('commercial_partner_id').ids))
        if partner_tag_ids:
            try:
                tag_ids = list({int(value) for value in partner_tag_ids})
            except (TypeError, ValueError):
                raise ValidationError(_('Invalid partner tag selection.'))
            tags = self.env['res.partner.category'].search([('id', 'in', tag_ids)])
            if len(tags) != len(tag_ids):
                raise ValidationError(_('One or more selected partner tags are unavailable.'))
            domain.append(('partner_id.commercial_partner_id.category_id', 'in', tags.ids))

        MoveLine = self.env['account.move.line']
        grouped = MoveLine._read_group(
            domain, groupby=['partner_id'], aggregates=['debit:sum', 'credit:sum']
        )
        partner_totals = {}
        for partner_record, debit, credit in grouped:
            partner = partner_record.commercial_partner_id
            totals = partner_totals.setdefault(partner.id, {'debit': 0.0, 'credit': 0.0})
            totals['debit'] += debit or 0.0
            totals['credit'] += credit or 0.0
        opening_totals = {}
        if date_from:
            opening_domain = [term for term in domain if term[0] != 'date']
            opening_domain.append(('date', '<', date_from))
            opening_grouped = MoveLine._read_group(
                opening_domain, groupby=['partner_id'], aggregates=['debit:sum', 'credit:sum']
            )
            for partner_record, debit, credit in opening_grouped:
                partner = partner_record.commercial_partner_id
                opening_totals[partner.id] = opening_totals.get(partner.id, 0.0) + (debit or 0.0) - (credit or 0.0)
        # Historical reconciled partners with no opening balance or period
        # movement do not contribute to this period's ledger.
        currency = company.currency_id
        partner_ids_to_show = {
            partner_id for partner_id in set(partner_totals) | set(opening_totals)
            if not currency.is_zero(opening_totals.get(partner_id, 0.0))
            or not currency.is_zero(partner_totals.get(partner_id, {}).get('debit', 0.0))
            or not currency.is_zero(partner_totals.get(partner_id, {}).get('credit', 0.0))
        }
        if partner_ids:
            partner_ids_to_show.update(found.mapped('commercial_partner_id').ids)
        partners = self.env['res.partner'].browse(list(partner_ids_to_show)).sorted(
            lambda partner: (partner.name or '').casefold()
        )
        draft_count = 0
        if target_move == 'posted':
            journals = self.env['account.journal'].search([('company_id', 'in', companies.ids)])
            draft_count = self.env['account.move'].search_count([
                ('state', '=', 'draft'),
                ('company_id', 'in', companies.ids),
                ('journal_id', 'in', journals.ids),
                ('date', '<=', date_to),
            ])
        return {
            'partners': [{
                'id': partner.id,
                'name': partner.display_name,
                'debit': partner_totals.get(partner.id, {}).get('debit', 0.0),
                'credit': partner_totals.get(partner.id, {}).get('credit', 0.0),
                'opening_balance': opening_totals.get(partner.id, 0.0),
                'balance': opening_totals.get(partner.id, 0.0)
                    + partner_totals.get(partner.id, {}).get('debit', 0.0)
                    - partner_totals.get(partner.id, {}).get('credit', 0.0),
                'lines': [],
            } for partner in partners],
            'date_from': date_from, 'date_to': date_to,
            'company_ids': companies.ids, 'currency_id': company.currency_id.id,
            'company_name': company.name, 'target_move': target_move,
            'draft_count': draft_count,
        }

    def _partner_sales_team_domain(self, sales_team_id, company_ids):
        """Filter the commercial partner so payments and opening balances remain included."""
        try:
            team_id = int(sales_team_id or 0)
        except (TypeError, ValueError):
            raise ValidationError(_('Invalid sales team selection.'))
        if team_id == 0:
            return []
        if team_id == -1:
            return [('partner_id.commercial_partner_id.team_id', '=', False)]
        team = self.env['crm.team'].search([
            ('id', '=', team_id), ('company_id', 'in', [False] + list(company_ids)),
        ], limit=1)
        if not team:
            raise ValidationError(_('The selected sales team is unavailable.'))
        return [('partner_id.commercial_partner_id.team_id', '=', team.id)]

    @api.model
    def get_partner_filter_options(self, partner_ids=None):
        if not any(self.env.user.has_group(group) for group in (
            'account.group_account_readonly', 'account.group_account_invoice',
            'account.group_account_user', 'account.group_account_manager',
        )):
            raise AccessError(_('You are not allowed to view the Partner Ledger.'))
        try:
            ids = list({int(value) for value in (partner_ids or [])})
        except (TypeError, ValueError):
            raise ValidationError(_('Invalid partner selection.'))
        companies = self.env['res.company'].search([('id', 'child_of', self.env.company.id)])
        domain = [('parent_id', '=', False), ('company_id', 'in', [False] + companies.ids)]
        if ids:
            partners = self.env['res.partner'].search(domain + [('id', 'in', ids)])
            if len(partners) != len(ids):
                raise ValidationError(_('One or more selected partners are unavailable.'))
        else:
            partners = self.env['res.partner']
        tags = self.env['res.partner.category'].search([], order='name', limit=200)
        teams = self.env['crm.team'].search([
            ('company_id', 'in', [False] + companies.ids),
        ], order='name')
        return {
            'partners': [{'id': partner.id, 'name': partner.display_name} for partner in partners],
            'tags': [{'id': tag.id, 'name': tag.name} for tag in tags],
            'sales_teams': [{'id': team.id, 'name': team.display_name} for team in teams],
        }

    @api.model
    def search_interactive_partners(self, query, limit=40):
        if not any(self.env.user.has_group(group) for group in (
            'account.group_account_readonly', 'account.group_account_invoice',
            'account.group_account_user', 'account.group_account_manager',
        )):
            raise AccessError(_('You are not allowed to view the Partner Ledger.'))
        try:
            limit = min(max(int(limit or 40), 1), 100)
        except (TypeError, ValueError):
            limit = 40
        if not isinstance(query, str) or len(query.strip()) < 2:
            return []
        companies = self.env['res.company'].search([('id', 'child_of', self.env.company.id)])
        partners = self.env['res.partner'].search([
            ('parent_id', '=', False), ('company_id', 'in', [False] + companies.ids),
            ('name', 'ilike', query.strip()),
        ], order='name', limit=limit)
        return [{'id': partner.id, 'name': partner.display_name} for partner in partners]

    @api.model
    def get_interactive_partner_lines(self, partner_id, date_from, date_to,
                                      target_move='posted', account_scope='trade', sales_team_id=0):
        """Load details only after a partner row is expanded."""
        data = self.get_interactive_data(
            period_type='custom', custom_date_from=date_from, custom_date_to=date_to,
            target_move=target_move, partner_ids=[partner_id], account_scope=account_scope,
            sales_team_id=sales_team_id,
        )
        partner = self.env['res.partner'].browse(int(partner_id)).commercial_partner_id
        company_ids = data['company_ids']
        account_types = {
            'trade': ('asset_receivable', 'liability_payable'),
            'receivable': ('asset_receivable',), 'payable': ('liability_payable',),
        }[account_scope]
        domain = [
            ('company_id', 'in', company_ids), ('account_id.account_type', 'in', account_types),
            ('account_id.active', '=', True), ('partner_id.commercial_partner_id', '=', partner.id),
            ('date', '>=', date_from), ('date', '<=', date_to),
            ('parent_state', 'in', ('posted', 'draft') if target_move == 'all' else ('posted',)),
            ('display_type', 'not in', ('line_section', 'line_note')),
        ]
        domain += self._partner_sales_team_domain(sales_team_id, company_ids)
        lines = self.env['account.move.line'].search(domain, order='date, move_id, id')
        partner_row = next((item for item in data['partners'] if item['id'] == partner.id), {})
        opening_balance = partner_row.get('opening_balance', 0.0)
        running = opening_balance
        result = []
        if not self.env.company.currency_id.is_zero(opening_balance):
            result.append({
                'id': f'opening-{partner.id}', 'move_id': False, 'is_opening_balance': True,
                'date': False, 'due_date': False, 'journal': '', 'account': '', 'matching': '',
                'label': self._opening_balance_label(), 'debit': False, 'credit': False,
                'balance': opening_balance, 'amount_currency': 0.0, 'currency_id': False,
            })
        for line in lines:
            running += line.debit - line.credit
            result.append({
                'id': line.id, 'move_id': line.move_id.id, 'date': line.date,
                'due_date': line.date_maturity, 'journal': line.journal_id.name,
                'account': line.account_id.code,
                'matching': line.matching_number or '',
                'label': line.move_id.name or line.move_id.ref or line.name or '',
                'debit': line.debit, 'credit': line.credit, 'balance': running,
                'amount_currency': line.amount_currency,
                'currency_id': line.currency_id.id if line.currency_id else False,
            })
        return result

    def _lines(self, data, partner):
        return self._lines_by_partner(data, partner.ids)[partner.id]

    def _lines_by_partner(self, data, partner_ids):
        """ The journal items of the partners, by partner, in one query """
        full_account = {partner_id: [] for partner_id in partner_ids}
        if not partner_ids:
            return full_account
        currency = self.env['res.currency']
        query_get_data = self.env['account.move.line'].with_context(data['form'].get('used_context', {}))._query_get()
        reconcile_clause = "" if data['form']['reconciled'] else ' AND "account_move_line".full_reconcile_id IS NULL '
        lang_code = self.env.context.get('lang') or 'en_US'
        params = ([lang_code, tuple(partner_ids), tuple(data['computed']['move_state']),
                   tuple(data['computed']['account_ids'])] + query_get_data[2])
        query = ("""
            SELECT "account_move_line".id, "account_move_line".partner_id, "account_move_line".date, j.code, COALESCE(acc.name->>%s, acc.name->>'en_US') as a_name, """
                 '''"account_move_line".ref, m.name as move_name, "account_move_line".name, '''
                 '''"account_move_line".debit, "account_move_line".credit, "account_move_line".amount_currency,'''
                 '''"account_move_line".currency_id, c.symbol AS currency_code
            FROM ''' + query_get_data[0] + """
            LEFT JOIN account_journal j ON ("account_move_line".journal_id = j.id)
            LEFT JOIN account_account acc ON ("account_move_line".account_id = acc.id)
            LEFT JOIN res_currency c ON ("account_move_line".currency_id=c.id)
            LEFT JOIN account_move m ON (m.id="account_move_line".move_id)
            WHERE "account_move_line".partner_id IN %s
                AND m.state IN %s
                AND "account_move_line".account_id IN %s AND """ + query_get_data[1] + reconcile_clause + """
                ORDER BY "account_move_line".date, "account_move_line".move_id, "account_move_line".id""")
        self.env.cr.execute(query, tuple(params))
        progress = dict.fromkeys(partner_ids, 0.0)
        opening_balances = data.get('computed', {}).get('opening_balances', {})
        for partner_id in partner_ids:
            opening_balance = opening_balances.get(partner_id, 0.0)
            progress[partner_id] = opening_balance
            if not self.env.company.currency_id.is_zero(opening_balance):
                full_account[partner_id].append({
                    'date': False, 'code': '', 'a_name': '', 'ref': '', 'move_name': '',
                    'name': '', 'debit': False, 'credit': False, 'amount_currency': 0.0,
                    'currency_id': False, 'currency_code': False,
                    'displayed_name': self._opening_balance_label(), 'progress': opening_balance,
                    'is_opening_balance': True,
                })
        for r in self.env.cr.dictfetchall():
            partner_id = r.pop('partner_id')
            # move name, reference and label often repeat each other - the label
            # frequently ends with the move name - so anything a part already says is
            # dropped rather than printed twice
            parts = []
            for field_name in ('move_name', 'ref', 'name'):
                value = (r[field_name] or '').strip()
                if value in ('', '/') or any(value in kept for kept in parts):
                    continue
                parts = [kept for kept in parts if kept not in value]
                parts.append(value)
            r['displayed_name'] = ' - '.join(parts)
            progress[partner_id] += r['debit'] - r['credit']
            r['progress'] = progress[partner_id]
            r['currency_id'] = currency.browse(r.get('currency_id'))
            full_account[partner_id].append(r)
        return full_account

    def _opening_balances(self, query_context, partner_ids, move_state, account_ids,
                          date_from, reconciled=True):
        """Return partner balances before the selected report period."""
        if not date_from or not partner_ids or not account_ids:
            return {}
        opening_context = dict(query_context or {})
        for key in ('date_from', 'date_to', 'strict_range', 'initial_bal'):
            opening_context.pop(key, None)
        opening_context['date_to'] = fields.Date.to_string(
            fields.Date.to_date(date_from) - timedelta(days=1)
        )
        query_get_data = self.env['account.move.line'].with_context(opening_context)._query_get()
        reconcile_clause = '' if reconciled else ' AND "account_move_line".full_reconcile_id IS NULL '
        params = [tuple(partner_ids), tuple(move_state), tuple(account_ids)] + query_get_data[2]
        query = """
            SELECT "account_move_line".partner_id,
                   COALESCE(sum("account_move_line".debit - "account_move_line".credit), 0)
            FROM """ + query_get_data[0] + """, account_move AS m
            WHERE "account_move_line".partner_id IN %s
                AND m.id = "account_move_line".move_id
                AND m.state IN %s
                AND "account_move_line".account_id IN %s
                AND """ + query_get_data[1] + reconcile_clause + """
            GROUP BY "account_move_line".partner_id
        """
        self.env.cr.execute(query, tuple(params))
        return {partner_id: balance for partner_id, balance in self.env.cr.fetchall()}

    def _prior_partner_ids(self, query_context, move_state, account_ids, date_from,
                           reconciled=True):
        """Find partners with eligible activity before the selected period."""
        if not date_from or not account_ids:
            return []
        opening_context = dict(query_context or {})
        for key in ('date_from', 'date_to', 'strict_range', 'initial_bal'):
            opening_context.pop(key, None)
        opening_context['date_to'] = fields.Date.to_string(
            fields.Date.to_date(date_from) - timedelta(days=1)
        )
        query_get_data = self.env['account.move.line'].with_context(opening_context)._query_get()
        reconcile_clause = '' if reconciled else ' AND "account_move_line".full_reconcile_id IS NULL '
        params = [tuple(move_state), tuple(account_ids)] + query_get_data[2]
        query = """
            SELECT DISTINCT "account_move_line".partner_id
            FROM """ + query_get_data[0] + """, account_move AS m
            WHERE "account_move_line".partner_id IS NOT NULL
                AND m.id = "account_move_line".move_id
                AND m.state IN %s
                AND "account_move_line".account_id IN %s
                AND """ + query_get_data[1] + reconcile_clause
        self.env.cr.execute(query, tuple(params))
        return [partner_id for (partner_id,) in self.env.cr.fetchall()]

    def _sum_partner(self, data, partner, field):
        if field not in SUMMED_FIELDS:
            return
        amount = self._sum_by_partner(data, partner.ids)[partner.id][field]
        if field == 'debit - credit':
            amount += data.get('computed', {}).get('opening_balances', {}).get(partner.id, 0.0)
        return amount

    def _confirmation_closing_balance(self, data, partner):
        """Return the partner's cumulative selected-account balance through date_to."""
        form = data['form']
        context = dict(form.get('used_context', {}))
        context.pop('date_from', None)
        context.pop('strict_range', None)
        context.pop('initial_bal', None)
        context['date_to'] = form['date_to']
        move_line_model = self.env['account.move.line'].with_context(context)
        query_data = move_line_model._query_get([
            ('partner_id.commercial_partner_id', '=', partner.commercial_partner_id.id),
            ('account_id', 'in', data['computed']['account_ids']),
        ])
        self.env.cr.execute(
            'SELECT COALESCE(sum("account_move_line".debit - "account_move_line".credit), 0) '
            'FROM %s WHERE %s' % (query_data[0], query_data[1]),
            tuple(query_data[2]),
        )
        return self.env.cr.fetchone()[0]

    def _sum_by_partner(self, data, partner_ids):
        """ The debit, the credit and the balance of the partners, in one query """
        result = {partner_id: dict.fromkeys(SUMMED_FIELDS, 0.0) for partner_id in partner_ids}
        if not partner_ids:
            return result
        query_get_data = self.env['account.move.line'].with_context(data['form'].get('used_context', {}))._query_get()
        reconcile_clause = "" if data['form']['reconciled'] else ' AND "account_move_line".full_reconcile_id IS NULL '

        params = ([tuple(partner_ids), tuple(data['computed']['move_state']), tuple(data['computed']['account_ids'])]
                  + query_get_data[2])
        # the columns are qualified: the domain may join a table holding the same ones,
        # which PostgreSQL then refuses as an ambiguous reference
        query = """SELECT "account_move_line".partner_id,
                    COALESCE(sum("account_move_line".debit), 0),
                    COALESCE(sum("account_move_line".credit), 0),
                    COALESCE(sum("account_move_line".debit - "account_move_line".credit), 0)
                FROM """ + query_get_data[0] + """, account_move AS m
                WHERE "account_move_line".partner_id IN %s
                    AND m.id = "account_move_line".move_id
                    AND m.state IN %s
                    AND "account_move_line".account_id IN %s
                    AND """ + query_get_data[1] + reconcile_clause + """
                GROUP BY "account_move_line".partner_id"""
        self.env.cr.execute(query, tuple(params))
        for partner_id, debit, credit, balance in self.env.cr.fetchall():
            result[partner_id] = {'debit': debit, 'credit': credit, 'debit - credit': balance}
        return result

    @api.model
    def _get_report_values(self, docids, data=None):
        if not data.get('form'):
            raise UserError(_("Form content is missing, this report cannot be printed."))
        # the entries are read with SQL: write the pending changes first
        self.env.flush_all()
        data['computed'] = {}

        obj_partner = self.env['res.partner']
        query_get_data = self.env['account.move.line'].with_context(data['form'].get('used_context', {}))._query_get()
        data['computed']['move_state'] = ['draft', 'posted']
        if data['form'].get('target_move', 'all') == 'posted':
            data['computed']['move_state'] = ['posted']
        # Balance confirmations always use the complete trade-partner ledger.
        # A partner can have both debit and credit activity regardless of its
        # customer/vendor role, so never narrow this document to one account type.
        result_selection = (
            'customer_supplier'
            if data['form'].get('document_type') == 'balance_confirmation'
            else data['form'].get('result_selection', 'customer')
        )
        if result_selection == 'supplier':
            data['computed']['ACCOUNT_TYPE'] = ['liability_payable']
        elif result_selection == 'customer':
            data['computed']['ACCOUNT_TYPE'] = ['asset_receivable']
        else:
            data['computed']['ACCOUNT_TYPE'] = ['asset_receivable', 'liability_payable']

        self.env.cr.execute("""
            SELECT a.id
            FROM account_account a
            WHERE a.account_type IN %s
            AND a.active""", (tuple(data['computed']['ACCOUNT_TYPE']),))
        data['computed']['account_ids'] = [a for (a,) in self.env.cr.fetchall()]
        params = [tuple(data['computed']['move_state']), tuple(data['computed']['account_ids'])] + query_get_data[2]
        reconcile_clause = "" if data['form']['reconciled'] else ' AND "account_move_line".full_reconcile_id IS NULL '
        query = """
            SELECT DISTINCT "account_move_line".partner_id
            FROM """ + query_get_data[0] + """, account_account AS account, account_move AS am
            WHERE "account_move_line".partner_id IS NOT NULL
                AND "account_move_line".account_id = account.id
                AND am.id = "account_move_line".move_id
                AND am.state IN %s
                AND "account_move_line".account_id IN %s
                AND account.active
                AND """ + query_get_data[1] + reconcile_clause
        self.env.cr.execute(query, tuple(params))
        if data['form']['partner_ids']:
            partner_ids = data['form']['partner_ids']
        else:
            partner_ids = [res['partner_id'] for res in
                           self.env.cr.dictfetchall()]
            partner_ids = list(dict.fromkeys(partner_ids + self._prior_partner_ids(
                data['form'].get('used_context', {}), data['computed']['move_state'],
                data['computed']['account_ids'], data['form'].get('date_from'),
                data['form'].get('reconciled', True),
            )))
        data['computed']['opening_balances'] = self._opening_balances(
            data['form'].get('used_context', {}), partner_ids,
            data['computed']['move_state'], data['computed']['account_ids'],
            data['form'].get('date_from'), data['form'].get('reconciled', True),
        )
        partners = obj_partner.browse(partner_ids)
        partners = sorted(partners, key=lambda x: (x.ref or '', x.name or ''))

        # the template asks for the amounts and the lines of each partner: they are read
        # beforehand, in a few queries instead of a few for each partner
        sums = self._sum_by_partner(data, [partner.id for partner in partners])
        position = {partner.id: index for index, partner in enumerate(partners)}
        batch = {}

        def lines(data, partner):
            if partner.id not in batch:
                start = position.get(partner.id)
                if start is None:
                    return self._lines(data, partner)
                batch.clear()
                batch.update(self._lines_by_partner(
                    data, [p.id for p in partners[start:start + LINES_BATCH]]))
            return batch.pop(partner.id)

        def sum_partner(data, partner, field):
            if field not in SUMMED_FIELDS:
                return
            if partner.id not in sums:
                return self._sum_partner(data, partner, field)
            amount = sums[partner.id][field]
            if field == 'debit - credit':
                amount += data['computed']['opening_balances'].get(partner.id, 0.0)
            return amount

        res_company = self.env.company
        def confirmation_amount_words(partner):
            amount = abs(self._confirmation_closing_balance(data, partner))
            return res_company.currency_id.with_context(lang=self.env.lang).amount_to_text(amount)

        result_selection = (
            'customer_supplier'
            if data['form'].get('document_type') == 'balance_confirmation'
            else data['form'].get('result_selection', 'customer')
        )

        return {
            'doc_ids': partner_ids,
            'doc_model': self.env['res.partner'],
            'data': data,
            'docs': partners,
            'time': time,
            'lines': lines,
            'sum_partner': sum_partner,
            # The confirmation displays the amount owed, not the signed
            # receivable/payable balance used internally by the ledger.
            'confirmation_closing_balance': lambda partner: abs(
                self._confirmation_closing_balance(data, partner)
            ),
            'confirmation_amount_words': confirmation_amount_words,
            'confirmation_labels': self._get_confirmation_labels(result_selection),
        }


    @api.model
    def _get_confirmation_labels(self, result_selection='customer_supplier'):
        """Return neutral balance-confirmation labels in the report language."""
        if (self.env.lang or '').startswith('ar'):
            return {
                'title': 'كشف حساب - مصادقة الرصيد',
                'period': 'من تاريخ',
                'to_date': 'إلى تاريخ',
                'target_moves': 'نوع القيود',
                'all_entries': 'كافة القيود',
                'all_posted_entries': 'كافة القيود المرحّلة',
                'partners': 'الرصيد',
                'receivable_accounts': 'الرصيد',
                'payable_accounts': 'الرصيد',
                'receivable_and_payable_accounts': 'الرصيد المدين والدائن',
                'dear': 'السادة',
                'honored': 'المحترمون',
                'greeting': 'تحية طيبة وبعد',
                'request_title': 'طلب مصادقة رصيد:',
                'request_review': (
                    'نرجو منكم مراجعة الرصيد الموضح أدناه ومطابقته مع سجلاتكم، '
                    'وإفادتنا بأي اختلاف كما في التاريخ الموضح أدناه.'
                ),
                'closing_balance': 'الرصيد النهائي',
                'currency': 'العملة',
                'balance_sign_note': (
                    'ملاحظة: يعتبر رصيدكم مصادقاً عليه كما هو في سجلاتنا ما لم نستلم ردكم '
                    'خلال أسبوع من تاريخ استلامكم.'
                ),
                'recipient': 'المستلم',
                'received_date': 'تاريخ الاستلام',
                'signature': 'التوقيع',
                'accounting_manager': 'مدير الحسابات',
                'response_title': 'المصادقة على الحساب:',
                'response_text': 'نصادق على أن الرصيد الموضح أعلاه مطابق لسجلاتنا بمبلغ',
                'only': 'فقط',
                'as_of': 'كما هو في تاريخ',
                'name': 'الاسم',
                'job_title': 'صفة',
                'stamp_signature': 'التوقيع والختم',
                'disclaimer': 'وتقبلوا خالص التحايا،،،،،،،،',
            }
        return {
            'title': 'Account Statement - Balance Confirmation',
            'period': 'From date',
            'to_date': 'To date',
            'target_moves': 'Entry type',
            'all_entries': 'All Entries',
            'all_posted_entries': 'All Posted Entries',
            'partners': 'Balance',
            'receivable_accounts': 'Balance',
            'payable_accounts': 'Balance',
            'receivable_and_payable_accounts': 'Debit and Credit Balance',
            'dear': 'Dear',
            'honored': 'Dear Sir/Madam',
            'greeting': 'Greetings,',
            'request_title': 'Balance Confirmation Request:',
            'request_review': (
                'Please review the balance below and confirm it against your records.'
            ),
            'closing_balance': 'Final balance',
            'currency': 'Currency',
            'balance_sign_note': (
                'Unless we receive a response within one week, the balance will be considered confirmed.'
            ),
            'recipient': 'Received by',
            'received_date': 'Received date',
            'signature': 'Signature',
            'accounting_manager': 'Accounting Manager',
            'response_title': 'Account Confirmation:',
            'response_text': 'We confirm that the balance above agrees with our records for',
            'only': 'only',
            'as_of': 'as of',
            'name': 'Name',
            'job_title': 'Title',
            'stamp_signature': 'Signature and stamp',
            'disclaimer': 'With best regards,',
        }


class ReportPartnerLedgerConfirmation(ReportPartnerLedger):
    """Dedicated balance-confirmation report without the generic ledger chrome."""

    _name = 'report.flousflow_accounting.ff_partner_confirmation'
    _description = 'Balance Confirmation Report'
    _auto = False
