from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    mobile = fields.Char(string="الجوال")
    function = fields.Char(string="المنصب الوظيفي")
    title = fields.Many2one("res.partner.title", string="اللقب")
    team_id = fields.Many2one(
        "crm.team",
        string="فريق المبيعات",
        company_dependent=True,
    )
    x_sale_team_custom = fields.Many2one(
        "crm.team",
        string="فريق المبيعات الإضافي",
        check_company=True,
    )
    warehouse_id = fields.Many2one(
        "stock.warehouse",
        string="المستودع",
        company_dependent=True,
    )
    company_registry = fields.Char(string="رقم السجل التجاري")
    l10n_sa_edi_building_number = fields.Char(string="رقم المبنى")
    l10n_sa_edi_plot_identification = fields.Char(string="رقم القطعة")
    l10n_sa_additional_identification_scheme = fields.Char(
        string="نوع المعرّف الإضافي"
    )
    l10n_sa_additional_identification_number = fields.Char(
        string="رقم المعرّف الإضافي"
    )
    is_customer = fields.Boolean(string="عميل في المصدر")
    is_vendor = fields.Boolean(string="مورد في المصدر")
    source_is_company = fields.Boolean(string="شركة حسب المصدر")
    x_id = fields.Char(string="معرّف المصدر")


class ResPartnerTitle(models.Model):
    _name = "res.partner.title"
    _description = "Partner Title"
    _order = "name"

    name = fields.Char(string="اللقب", required=True, translate=True)
    shortcut = fields.Char(string="الاختصار")
