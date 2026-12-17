from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    # the last choices of the tax closing wizard, proposed again on the next closing
    om_tax_closing_journal_id = fields.Many2one(
        'account.journal', string='Tax Closing Journal', check_company=True, domain=[('type', '=', 'general')])
    om_tax_payable_account_id = fields.Many2one(
        'account.account', string='Tax Payable Account', check_company=True,
        help="Receives the tax owed for a closed period.")
    om_tax_receivable_account_id = fields.Many2one(
        'account.account', string='Tax Receivable Account', check_company=True,
        help="Receives the tax to be refunded for a closed period.")


    ff_financial_report_profile = fields.Selection(
        [('standard', 'Standard'),
         ('operating', 'Operating result (Enterprise source template)')],
        default='standard', required=True,
        string='Financial Report Profile',
        help="The operating-result template follows the source report formula and excludes "
             "other income and other expenses from Net Profit. This changes report presentation "
             "and the allocation of unallocated earnings only. Journal entries remain unchanged.",
    )
