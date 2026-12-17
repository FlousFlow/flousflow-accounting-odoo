def migrate(cr, version):
    """Preserve cash account selections made with the former Tabark addon."""
    cr.execute("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.columns
             WHERE table_name = 'account_account' AND column_name = 'allow_manual_cash_entry'
        ) AND EXISTS (
            SELECT 1 FROM information_schema.columns
             WHERE table_name = 'account_account' AND column_name = 'ff_allow_manual_cash_entry'
        ) AND EXISTS (
            SELECT 1 FROM ir_module_module
             WHERE name = 'tabark_manual_cash_entry' AND state = 'installed'
        )
    """)
    if cr.fetchone()[0]:
        cr.execute("""
            UPDATE account_account SET ff_allow_manual_cash_entry = TRUE
             WHERE allow_manual_cash_entry IS TRUE AND account_type = 'asset_cash'
        """)
