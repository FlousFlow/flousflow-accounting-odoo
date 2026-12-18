from odoo import SUPERUSER_ID, api
from odoo.addons.flousflow_accounting.menu_localization import localize_accounting_menus


def migrate(cr, version):
    localize_accounting_menus(api.Environment(cr, SUPERUSER_ID, {}))
