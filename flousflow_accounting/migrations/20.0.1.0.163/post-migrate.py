from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    menu = env.ref("flousflow_accounting.apr__menu_partner_ledger")
    for language in env["res.lang"].search([("code", "=like", "ar%")]):
        menu.with_context(lang=language.code).write({
            "name": "دفتر الأستاذ العام للشركاء",
        })
