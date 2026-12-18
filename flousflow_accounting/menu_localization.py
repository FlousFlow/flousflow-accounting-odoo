"""Arabic accounting menu labels shared by installation and upgrade."""

MENU_LABELS = {
    'account.menu_finance': ('Accounting', 'المحاسبة'),
    'account.menu_finance_reports': ('Reporting', 'التقارير'),
    'account.menu_finance_configuration': ('Configuration', 'الإعدادات'),
    'account.account_report_folder': ('Reporting', 'التقارير'),
    'account.account_audit_menu': ('Review', 'المراجعة'),
    'account.account_closing_menu': ('Closing', 'الإقفال'),
    'account.menu_action_move_in_invoice_type': ('Bills', 'فواتير الموردين'),
    'account.menu_action_move_in_refund_type': ('Refunds', 'إشعارات دائنة للموردين'),
    'account.menu_action_account_payments_receivable': ('Payments', 'المدفوعات'),
    'account.menu_action_account_payments_payable': ('Payments', 'المدفوعات'),
    'account.menu_action_account_invoice_report_all': ('Invoice Analysis', 'تحليل الفواتير'),
    'account.menu_action_account_cashflow_analysis': ('Cashflow Analysis', 'تحليل التدفقات النقدية'),
    'account.menu_action_analytic_reporting': ('Analytic Report', 'التقرير التحليلي'),
    'account.menu_action_rounding_form_view': ('Rounding Methods', 'طرق التقريب'),
    'account_payment.payment_provider_menu': ('Online Payments', 'المدفوعات الإلكترونية'),
    'flousflow_accounting.apr__menu_executive_summary': ('Executive Summary', 'الملخص التنفيذي'),
    'flousflow_accounting.apr__menu_account_report_financial': ('Financial Report', 'التقرير المالي'),
    'om_account_asset.menu_asset_depreciation_schedule': ('Depreciation Schedule', 'جدول الإهلاك'),
    'om_account_asset.menu_action_asset_asset_report': ('Asset Analysis', 'تحليل الأصول'),
    'om_account_asset.menu_action_account_asset_asset_list_normal_purchase': ('Asset Categories', 'فئات الأصول'),
    'flousflow_accounting.bgt__menu_account_budget': ('Budgets', 'الموازنات'),
    'flousflow_accounting.apr__menu_account_report_bs': ('Balance Sheet', 'الميزانية العمومية'),
}


def localize_accounting_menus(env):
    """Update Arabic translations for standard labels while preserving English names."""
    for xmlid, (english, arabic) in MENU_LABELS.items():
        menu = env.ref(xmlid, raise_if_not_found=False)
        if not menu or menu._name != "ir.ui.menu":
            continue
        if menu.with_context(lang="en_US").name != english:
            continue
        translated = menu.with_context(lang="ar_001")
        if translated.name != arabic:
            translated.write({"name": arabic})
