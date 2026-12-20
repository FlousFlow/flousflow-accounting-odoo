"""Health Jewel payment navigation."""


def post_init_hook(env):
    menu = env.ref('flousflow_accounting.fat__menu_action_account_payments_transfer')
    menu.with_context(lang='ar_001').write({'name': 'التحويلات الدفترية'})
