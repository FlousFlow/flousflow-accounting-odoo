from odoo import api, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _hj_contact_sales_defaults(self, partner, company):
        """Resolve contact values in the order's company, with parent fallback."""
        if not partner or not company:
            return {}
        partner = partner.with_company(company)
        commercial = partner.commercial_partner_id.with_company(company)
        values = {}
        for field in ("analytic_account_id", "team_id", "user_id", "warehouse_id"):
            value = partner[field] or commercial[field]
            if not value:
                continue
            if field == "user_id":
                if company not in value.company_ids:
                    continue
            elif value.company_id and value.company_id != company:
                continue
            values[field] = value.id
        return values

    @api.depends("partner_id", "partner_id.user_id", "company_id")
    def _compute_user_id(self):
        super()._compute_user_id()
        for order in self:
            if order.state in ("draft", "sent"):
                defaults = order._hj_contact_sales_defaults(order.partner_id, order.company_id)
                if defaults.get("user_id"):
                    order.user_id = defaults["user_id"]

    @api.depends("user_id", "partner_id", "partner_id.team_id", "company_id")
    def _compute_team_id(self):
        super()._compute_team_id()
        for order in self:
            if order.state in ("draft", "sent"):
                defaults = order._hj_contact_sales_defaults(order.partner_id, order.company_id)
                if defaults.get("team_id"):
                    order.team_id = defaults["team_id"]

    @api.depends("user_id", "company_id", "partner_id", "partner_id.warehouse_id")
    def _compute_warehouse_id(self):
        super()._compute_warehouse_id()
        for order in self:
            if order.state in ("draft", "sent"):
                defaults = order._hj_contact_sales_defaults(order.partner_id, order.company_id)
                if defaults.get("warehouse_id"):
                    order.warehouse_id = defaults["warehouse_id"]

    @api.onchange("partner_id", "company_id")
    def _onchange_hj_contact_sales_defaults(self):
        for order in self:
            if order.state not in ("draft", "sent"):
                continue
            defaults = order._hj_contact_sales_defaults(order.partner_id, order.company_id)
            order.analytic_account_id = defaults.get("analytic_account_id") or False
            for field in ("user_id", "team_id", "warehouse_id"):
                if defaults.get(field):
                    order[field] = defaults[field]
            if order.analytic_account_id:
                order._apply_branch_analytic_distribution()

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for original in vals_list:
            vals = dict(original)
            if vals.get("partner_id") and vals.get("state", "draft") in ("draft", "sent"):
                company = self.env["res.company"].browse(vals.get("company_id") or self.env.company.id)
                partner = self.env["res.partner"].browse(vals["partner_id"])
                defaults = self._hj_contact_sales_defaults(partner, company)
                for field, value in defaults.items():
                    vals.setdefault(field, value)
            prepared.append(vals)
        return super().create(prepared)

    def write(self, vals):
        if not {"partner_id", "analytic_account_id", "company_id"}.intersection(vals):
            return super().write(vals)
        result = True
        for order in self:
            changes = dict(vals)
            draft = order.state in ("draft", "sent")
            old_analytic = order.analytic_account_id
            if draft and ("partner_id" in changes or "company_id" in changes):
                partner = self.env["res.partner"].browse(changes.get("partner_id", order.partner_id.id))
                company = self.env["res.company"].browse(changes.get("company_id") or order.company_id.id)
                defaults = order._hj_contact_sales_defaults(partner, company)
                changes.setdefault("analytic_account_id", defaults.get("analytic_account_id") or False)
            result = super(SaleOrder, order).write(changes) and result
            if draft and "analytic_account_id" in changes and order.analytic_account_id:
                old_distribution = {str(old_analytic.id): 100.0} if old_analytic else {}
                new_distribution = {str(order.analytic_account_id.id): 100.0}
                for line in order.order_line.filtered(lambda line: not line.display_type):
                    if not line.analytic_distribution or line.analytic_distribution == old_distribution:
                        line.analytic_distribution = new_distribution
        return result


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    @api.depends("order_id.partner_id", "product_id")
    def _compute_analytic_distribution(self):
        super()._compute_analytic_distribution()
        for line in self:
            if not line.display_type and line.order_id.state in ("draft", "sent") and line.order_id.analytic_account_id:
                line.analytic_distribution = {str(line.order_id.analytic_account_id.id): 100.0}
