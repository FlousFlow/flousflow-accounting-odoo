from collections import defaultdict
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


ACCOUNT_SCOPES = {
    'receivable': ('asset_receivable', False),
    'non_trade_receivable': ('asset_current', True),
    'payable': ('liability_payable', False),
    'non_trade_payable': ('liability_current', True),
}
REPORT_GROUPS = (
    'account.group_account_readonly',
    'account.group_account_invoice',
    'account.group_account_user',
    'account.group_account_manager',
)
REPORT_FILTER_KEYS = (
    'period_type', 'period_anchor', 'custom_date_from', 'custom_date_to',
    'account_scopes', 'partner_ids', 'partner_tag_ids', 'target_move', 'journal_ids',
)
STATEMENT_ARABIC_LABELS = {
    'Company': 'الشركة',
    'Period': 'الفترة',
    'Grand Total': 'الإجمالي العام',
    'Opening Balance': 'الرصيد الافتتاحي',
}


class ReportCustomerStatement(models.AbstractModel):
    _name = 'report.flousflow_accounting.apr__customer_statement_data'
    _description = 'Interactive Customer and Vendor Statement Data'

    @api.model
    def _statement_label(self, source):
        if (self.env.lang or '').startswith('ar'):
            return STATEMENT_ARABIC_LABELS.get(source, source)
        return _(source)

    @api.model
    def get_interactive_data(self, period_type='month', period_anchor=None,
                             custom_date_from=None, custom_date_to=None,
                             account_scopes=None, partner_ids=None, partner_tag_ids=None,
                             target_move='posted', journal_ids=None):
        self._check_report_access()
        if target_move not in ('posted', 'draft', 'all'):
            raise ValidationError(_('Choose a valid journal entry state.'))
        account_scopes = account_scopes or ['receivable', 'payable']
        if not isinstance(account_scopes, list) or not account_scopes or any(
                scope not in ACCOUNT_SCOPES for scope in account_scopes):
            raise ValidationError(_('Choose at least one valid account scope.'))
        # Match the Enterprise Customer Statement's initial period: the previous
        # calendar month, rather than the financial reports' fiscal-year default.
        if period_type == 'month' and not period_anchor:
            today = fields.Date.context_today(self)
            period_anchor = fields.Date.to_string(today.replace(day=1) - relativedelta(days=1))
        try:
            date_from, date_to = self.env['report.flousflow_accounting.apr__report_general_ledger']._get_interactive_period_dates(
                period_type, period_anchor, custom_date_from, custom_date_to
            )
        except (TypeError, ValueError):
            raise ValidationError(_('Choose a valid statement period.'))

        company = self.env.company
        companies = self.env['res.company'].search([('id', 'child_of', company.id)])
        Account = self.env['account.account']
        account_ids = set()
        for scope in account_scopes:
            account_type, requires_reconcile = ACCOUNT_SCOPES[scope]
            domain = [
                ('company_ids', 'in', companies.ids),
                ('account_type', '=', account_type),
                ('active', '=', True),
            ]
            if requires_reconcile:
                domain.append(('reconcile', '=', True))
            account_ids.update(Account.search(domain).ids)

        partner_ids = self._validated_ids('res.partner', partner_ids, _('partner'))
        if partner_ids:
            partner_ids = self.env['res.partner'].browse(partner_ids).mapped('commercial_partner_id').ids
        partner_tag_ids = self._validated_ids('res.partner.category', partner_tag_ids, _('partner tag'))
        base_domain = [
            ('company_id', 'in', companies.ids),
            ('account_id', 'in', list(account_ids)),
            ('partner_id', '!=', False),
            ('display_type', 'not in', ('line_section', 'line_note')),
        ]
        if journal_ids:
            journal_ids = self._validated_ids('account.journal', journal_ids, _('journal'))
            base_domain.append(('journal_id', 'in', journal_ids))
        if target_move in ('posted', 'draft'):
            base_domain.append(('parent_state', '=', target_move))
        else:
            base_domain.append(('parent_state', 'in', ('posted', 'draft')))
        if partner_ids:
            base_domain.append(('partner_id.commercial_partner_id', 'in', partner_ids))
        if partner_tag_ids:
            base_domain.append(('partner_id.commercial_partner_id.category_id', 'in', partner_tag_ids))

        # Aggregate everything before the selected period into one opening
        # balance per commercial partner. This keeps the detail list scoped to
        # the requested dates and avoids loading years of historical AMLs.
        opening_groups = self.env['account.move.line'].read_group(
            base_domain + [('date', '<', date_from)],
            ['partner_id'],
            ['debit:sum', 'credit:sum'],
        )
        opening_balances = defaultdict(float)
        for partner_id, debit, credit in opening_groups:
            if not partner_id:
                continue
            partner = self.env['res.partner'].browse(partner_id).commercial_partner_id
            opening_balances[partner.id] += debit - credit
        opening_balances = defaultdict(float, {
            partner_id: amount for partner_id, amount in opening_balances.items()
            if not company.currency_id.is_zero(amount)
        })

        domain = base_domain + [('date', '>=', date_from), ('date', '<=', date_to)]

        move_lines = self.env['account.move.line'].search(domain, order='date, move_id, id')
        if len(move_lines) > 10000:
            raise ValidationError(_(
                'This statement contains more than 10,000 journal items. Narrow the period or select specific partners.'
            ))

        grouped = defaultdict(list)
        partner_totals = defaultdict(float, opening_balances)
        for line in move_lines:
            partner = line.partner_id.commercial_partner_id
            # Keep the accounting sign (debit minus credit), matching Enterprise:
            # payable balances remain negative in the combined statement.
            amount = line.debit - line.credit
            partner_totals[partner.id] += amount
            grouped[partner.id].append({
                'id': line.id,
                'move_id': line.move_id.id,
                # Enterprise's first date column is the document invoice date;
                # fall back to the accounting date for non-invoice journal items.
                'date': fields.Date.to_string(line.move_id.invoice_date or line.date),
                'date_maturity': fields.Date.to_string(line.date_maturity) if line.date_maturity else False,
                # The expandable statement tree identifies the document by its
                # move number, rather than repeating the receivable line label.
                'label': line.move_id.name or line.move_id.ref or line.name,
                'reference': line.move_id.ref or line.move_id.name,
                'amount': amount,
                'debit': line.debit,
                'credit': line.credit,
                'amount_currency': line.amount_currency,
                'currency_id': line.currency_id.id,
                'currency_name': line.currency_id.name,
                'currency_symbol': line.currency_id.symbol,
            })

        currency = company.currency_id
        for partner_id, opening_amount in opening_balances.items():
            grouped[partner_id].insert(0, {
                'id': f'opening-{partner_id}',
                'type': 'opening_balance',
                'move_id': False,
                'date': False,
                'date_maturity': False,
                'label': self._statement_label('Opening Balance'),
                'reference': False,
                'amount': opening_amount,
                'debit': max(opening_amount, 0.0),
                'credit': max(-opening_amount, 0.0),
                'amount_currency': False,
                'currency_id': currency.id,
                'currency_name': currency.name,
                'currency_symbol': currency.symbol,
            })

        # Each partner starts with its own opening balance. Keep the signed
        # movement amount unchanged for other consumers of this report.
        for lines in grouped.values():
            running_balance = 0.0
            for line in lines:
                running_balance += line['amount']
                line['running_balance'] = running_balance

        partners = self.env['res.partner'].browse(set(grouped) | set(opening_balances))
        partners = partners.sorted(lambda partner: (partner.name or '').casefold())
        draft_count = 0
        if target_move == 'posted':
            draft_count = self.env['account.move'].search_count([
                ('state', '=', 'draft'),
                ('company_id', 'in', companies.ids),
                ('date', '<=', date_to),
            ])
        return {
            'date_from': date_from,
            'date_to': date_to,
            'period_type': period_type,
            'target_move': target_move,
            'company_id': company.id,
            'company_name': company.name,
            'currency_id': company.currency_id.id,
            'currency_name': company.currency_id.name,
            'currency_symbol': company.currency_id.symbol,
            'draft_count': draft_count,
            'partners': [{
                'id': partner.id,
                'name': partner.display_name,
                'amount': partner_totals[partner.id],
                'debit': sum(line['debit'] for line in grouped[partner.id]),
                'credit': sum(line['credit'] for line in grouped[partner.id]),
                'lines': grouped[partner.id],
            } for partner in partners],
            'total_debit': sum(line['debit'] for lines in grouped.values() for line in lines),
            'total_credit': sum(line['credit'] for lines in grouped.values() for line in lines),
            'line_count': len(move_lines) + len(opening_balances),
        }

    @api.model
    def _validated_ids(self, model_name, values, label):
        if not values:
            return []
        if not isinstance(values, list):
            raise ValidationError(_('Invalid %(label)s selection.', label=label))
        try:
            ids = list({int(value) for value in values})
        except (TypeError, ValueError):
            raise ValidationError(_('Invalid %(label)s selection.', label=label))
        records = self.env[model_name].search([('id', 'in', ids)])
        if len(records) != len(ids):
            raise ValidationError(_('One or more selected %(label)s are unavailable.', label=label))
        return records.ids

    @api.model
    def _check_report_access(self):
        if not any(self.env.user.has_group(group) for group in REPORT_GROUPS):
            raise AccessError(_('You are not allowed to view Customer Statements.'))

    @api.model
    def search_partners(self, search_term=''):
        self._check_report_access()
        companies = self.env['res.company'].search([('id', 'child_of', self.env.company.id)])
        domain = [('parent_id', '=', False), ('company_id', 'in', [False] + companies.ids)]
        if search_term:
            domain.append(('name', 'ilike', search_term.strip()))
        partners = self.env['res.partner'].search(domain, order='name', limit=40)
        return [{'id': partner.id, 'name': partner.display_name} for partner in partners]

    @api.model
    def get_partner_tags(self):
        self._check_report_access()
        tags = self.env['res.partner.category'].search([], order='name', limit=200)
        return [{'id': tag.id, 'name': tag.name} for tag in tags]

    @api.model
    def get_print_action(self, filters):
        self._check_report_access()
        filters = dict(filters or {})
        report_data = self._get_data_for_filters(filters)
        if not report_data['partners']:
            raise UserError(_('There are no statement lines to print for the selected filters.'))
        # A bulk print is one consolidated document. Creating one report record
        # per partner forces wkhtmltopdf to compose hundreds of separate pages
        # and can exhaust the PDF worker on large ledgers.
        print_filters = {**filters, 'print_all_partners': True}
        recipient = self.env['account.common.report'].create({
            'customer_statement_partner_id': report_data['partners'][0]['id'],
            'customer_statement_filters': print_filters,
        })
        action = self.env.ref('flousflow_accounting.apr__action_report_customer_statement')
        return action.report_action(recipient, config=False)

    @api.model
    def get_send_action(self, filters):
        self._check_report_access()
        filters = dict(filters or {})
        report_data = self._get_data_for_filters(filters)
        recipients = self._create_report_recipients(report_data, filters)
        if not recipients:
            raise UserError(_('There are no statement recipients for the selected filters.'))
        template = self.env.ref('flousflow_accounting.apr__email_template_customer_statement')
        scopes = filters.get('account_scopes') or []
        title = _('Send Vendor Statements') if scopes and all(
            scope in ('payable', 'non_trade_payable') for scope in scopes
        ) else _('Send Customer Statements')
        return {
            'type': 'ir.actions.act_window',
            'name': title,
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
            'context': {
                'default_model': recipients._name,
                'default_res_ids': recipients.ids,
                'default_template_id': template.id,
                'default_composition_mode': 'comment' if len(recipients) == 1 else 'mass_mail',
            },
        }

    @api.model
    def _create_report_recipients(self, report_data, filters):
        return self.env['account.common.report'].create([
            {
                'customer_statement_partner_id': partner['id'],
                'customer_statement_filters': filters,
            }
            for partner in report_data['partners']
        ])

    @api.model
    def _get_data_for_filters(self, filters):
        return self.get_interactive_data(**{
            key: filters[key] for key in REPORT_FILTER_KEYS if key in filters
        })


class ReportInteractiveCustomerStatement(models.AbstractModel):
    _name = 'report.flousflow_accounting.apr__report_customer_statement'
    _description = 'Interactive Customer and Vendor Statement PDF'

    @api.model
    def _get_report_values(self, docids, data=None):
        self.env['report.flousflow_accounting.apr__customer_statement_data']._check_report_access()
        recipients = self.env['account.common.report'].browse(docids or [])
        statement_report = self.env['report.flousflow_accounting.apr__customer_statement_data']
        statements = []

        first_filters = (
            dict(recipients[0].customer_statement_filters or {}) if recipients else {}
        )
        if first_filters.get('print_all_partners'):
            filters = first_filters
            filters.pop('print_all_partners', None)
            report_data = statement_report._get_data_for_filters(filters)
            scopes = filters.get('account_scopes') or []
            title = _('Vendor Statement') if scopes and all(
                scope in ('payable', 'non_trade_payable') for scope in scopes
            ) else (
                _('Customer Statement') if any(
                    scope in ('receivable', 'non_trade_receivable') for scope in scopes
                ) else _('Customer / Vendor Statement')
            )
            divisor, suffix = {
                'unit': (1, ''),
                'rounded': (1, ''),
                'thousand': (1000, 'k'),
                'million': (1000000, 'M'),
            }.get(filters.get('scale', 'unit'), (1, ''))
            for statement_partner in report_data['partners']:
                statement_partner['scaled_amount'] = statement_partner['amount'] / divisor
                for line in statement_partner['lines']:
                    line['scaled_amount'] = line['amount'] / divisor
            statements.append({
                'report_data': report_data,
                'report_title': title,
                'is_vendor': bool(scopes and all(scope in ('payable', 'non_trade_payable') for scope in scopes)),
                'period': (report_data['date_from'], report_data['date_to']),
                'scale_suffix': suffix,
                'divisor': divisor,
                'grand_total': sum(partner['amount'] for partner in report_data['partners']) / divisor,
            })
        else:
            for recipient in recipients:
                filters = dict(recipient.customer_statement_filters or {})
                filters['partner_ids'] = [recipient.customer_statement_partner_id.id]
                report_data = statement_report._get_data_for_filters(filters)
                scopes = filters.get('account_scopes') or []
                if scopes and all(scope in ('payable', 'non_trade_payable') for scope in scopes):
                    title = _('Vendor Statement')
                elif any(scope in ('receivable', 'non_trade_receivable') for scope in scopes):
                    title = _('Customer Statement')
                else:
                    title = _('Customer / Vendor Statement')
                divisor, suffix = {
                    'unit': (1, ''),
                    'rounded': (1, ''),
                    'thousand': (1000, 'k'),
                    'million': (1000000, 'M'),
                }.get(filters.get('scale', 'unit'), (1, ''))
                for statement_partner in report_data['partners']:
                    statement_partner['scaled_amount'] = statement_partner['amount'] / divisor
                    for line in statement_partner['lines']:
                        line['scaled_amount'] = line['amount'] / divisor
                statements.append({
                    'report_data': report_data,
                    'report_title': title,
                    'is_vendor': bool(scopes and all(scope in ('payable', 'non_trade_payable') for scope in scopes)),
                    'period': (report_data['date_from'], report_data['date_to']),
                    'scale_suffix': suffix,
                'divisor': divisor,
                    'grand_total': sum(
                        partner['amount'] for partner in report_data['partners']
                    ) / divisor,
                })

        return {
            'doc_ids': docids,
            'doc_model': recipients._name,
            'docs': recipients,
            'statements': statements,
            'currency': self.env.company.currency_id,
            'report_labels': {
                'company': statement_report._statement_label('Company'),
                'period': statement_report._statement_label('Period'),
                'grand_total': statement_report._statement_label('Grand Total'),
            },
        }


class ReportPartnerLedgerStatement(models.AbstractModel):
    _name = 'report.flousflow_accounting.ff_partner_ledger_statement'
    _inherit = 'report.flousflow_accounting.apr__report_customer_statement'
    _description = 'Partner Ledger Statement'

    @api.model
    def _get_report_values(self, docids, data=None):
        values = super()._get_report_values(docids, data=data)
        recipients = self.env['account.common.report'].browse(docids or [])
        if not recipients:
            return values
        filters = recipients[0].customer_statement_filters or {}
        scopes = filters.get('account_scopes') or ['receivable', 'payable']
        for statement in values['statements']:
            report_data = statement['report_data']
            groups = self.env['report.flousflow_accounting.apr__report_partnerledger'].with_company(
                self.env['res.company'].browse(report_data['company_id'])
            ).get_statement_open_items(
                [partner['id'] for partner in report_data['partners']],
                report_data['date_to'], scopes, filters.get('journal_ids'),
            )
            for partner in report_data['partners']:
                partner['open_items'] = groups.get(partner['id'], [])
        return values
