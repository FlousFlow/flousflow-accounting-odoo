from odoo import api, fields, models


class AccountPayment(models.Model):
    _inherit = "account.payment"

    sales_team_id = fields.Many2one(
        "crm.team",
        string="Sales Team",
        compute="_compute_sales_team_id",
        store=True,
        index=True,
        readonly=True,
        copy=False,
        help="Sales team of the customer in the payment's company.",
    )

    @api.depends(
        "partner_id",
        "partner_id.team_id",
        "partner_id.commercial_partner_id.team_id",
        "company_id",
        "partner_type",
        "is_internal_transfer",
    )
    def _compute_sales_team_id(self):
        for payment in self:
            team = self.env["crm.team"]
            if payment.partner_type == "customer" and not payment.is_internal_transfer and payment.partner_id:
                partner = payment.partner_id.with_company(payment.company_id)
                commercial = partner.commercial_partner_id
                team = partner.team_id or commercial.team_id
                if team.company_id and team.company_id != payment.company_id:
                    team = self.env["crm.team"]
            payment.sales_team_id = team
