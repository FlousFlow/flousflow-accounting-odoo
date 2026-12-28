from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    action = env.ref("flousflow_accounting.apr__action_interactive_partner_ledger")
    languages = env["res.lang"].search([("code", "=like", "ar%")])
    for language in languages:
        action.with_context(lang=language.code).write({
            "name": "دفتر الأستاذ العام للشركاء",
        })
