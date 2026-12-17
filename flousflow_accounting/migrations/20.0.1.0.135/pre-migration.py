def migrate(cr, version):
    """Deactivate the obsolete account setting view during the upgrade."""
    cr.execute("""
        UPDATE ir_ui_view SET active = FALSE
         WHERE id IN (
            SELECT res_id FROM ir_model_data
             WHERE module = 'flousflow_accounting'
               AND name = 'account_account_form_manual_cash_entry'
               AND model = 'ir.ui.view'
         )
    """)
