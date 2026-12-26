from odoo import api, fields, models
from odoo.exceptions import ValidationError


class UserExpenseAnalytic(models.Model):
    _name = 'ff.user.expense.analytic'
    _description = 'User Expense Analytic Account'
    _check_company_auto = True

    user_id = fields.Many2one('res.users', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company, index=True,
    )
    analytic_account_id = fields.Many2one(
        'account.analytic.account', required=True, check_company=True,
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
    )

    _user_company_unique = models.Constraint(
        'UNIQUE(user_id, company_id)',
        'A user can have only one expense analytic account per company.',
    )

    @api.constrains('company_id', 'analytic_account_id', 'user_id')
    def _check_user_company(self):
        for record in self:
            if record.company_id not in record.user_id.company_ids:
                raise ValidationError(self.env._('The user must have access to the selected company.'))


class ResUsers(models.Model):
    _inherit = 'res.users'

    ff_expense_analytic_ids = fields.One2many(
        'ff.user.expense.analytic', 'user_id', string='Expense Analytic Accounts',
        groups='account.group_account_manager',
    )


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _ff_expense_analytic_user(self, line):
        self.ensure_one()
        # Expense reports can be posted by an approver on behalf of an employee.
        if 'expense_id' in line._fields and line.expense_id:
            expense = line.expense_id
            return expense.employee_id.user_id or expense.create_uid
        return self.create_uid or self.env.user

    def _ff_apply_user_expense_analytics(self):
        mappings = self.env['ff.user.expense.analytic'].sudo()
        expense_types = ('expense', 'expense_direct_cost', 'expense_depreciation')
        for move in self.filtered(lambda m: m.state == 'draft' and m.move_type in (
            'entry', 'in_invoice', 'in_refund', 'in_receipt',
        )):
            if 'stock_move_ids' in move._fields and move.stock_move_ids:
                continue
            for line in move.line_ids.filtered(
                lambda l: l.account_id.account_type in expense_types
                and l.display_type not in ('tax', 'payment_term', 'line_section', 'line_note')
                and not ('stock_move_id' in l._fields and l.stock_move_id)
            ):
                user = move._ff_expense_analytic_user(line)
                mapping = mappings.search([
                    ('user_id', '=', user.id),
                    ('company_id', '=', move.company_id.id),
                    ('analytic_account_id.active', '=', True),
                ], limit=1)
                account = mapping.analytic_account_id
                if not account:
                    continue
                distribution = line.analytic_distribution or {}
                ids = {int(part) for key in distribution for part in key.split(',') if part.isdigit()}
                existing = self.env['account.analytic.account'].sudo().browse(list(ids)).exists()
                if account.root_plan_id in existing.root_plan_id:
                    continue
                if distribution:
                    updated = {f'{key},{account.id}': value for key, value in distribution.items()}
                else:
                    updated = {str(account.id): 100.0}
                line.analytic_distribution = updated

    def _post(self, soft=True):
        self._ff_apply_user_expense_analytics()
        return super()._post(soft=soft)
