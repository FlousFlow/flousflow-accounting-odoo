# Odoo 20 Engineering Log

## 2026-12-02 — Credit note classification

- **Module:** `ff_credit_note_type` 20.0.1.0.0; integration with `stock_auto_billing` 20.0.6.0.4.
- **Decision:** Add a customer/vendor credit-note selection for price discount versus product return, expose it in forms/lists/search, and default new manual moves to price discount. Mark credit notes created from validated stock returns as product returns.
- **Stock behavior:** Direct customer credit notes trigger the existing automatic stock-return flow only when classified as product returns. Credit notes created without this extension retain the existing behavior.
- **Deployment:** Installed on `health_jewel` at `/opt/tabark/clients/health_jewel/addons/ff_credit_note_type`; updated `stock_auto_billing` in place. Database and filestore backups were created at `/var/backups/health_jewel/health_jewel_db_20261202_173517.dump` and `/var/backups/health_jewel/health_jewel_filestore_20261202_173517.tar.gz`. Pre-deploy module source files were saved under `/var/backups/health_jewel/credit_note_type_code_20261202_173637/`.
- **Verification:** Odoo module upgrade completed; both modules report installed; HTTP `/web/login` returned 200. Browser inspection confirmed the Arabic field, default value, list column, and two Arabic search filters. No automated tests were run.
- **Boundary:** Classification is not itself a stock operation. The automatic return behavior applies to linked customer credit notes only when the existing per-company setting is enabled. Existing credit notes were not mass-reclassified.

## 2026-12-03 — Infer credit note type from line edits

- **Module:** `ff_credit_note_type`, upgraded from `20.0.1.0.0` to `20.0.1.0.1`.
- **Rule:** For credit notes linked to an original invoice, changed quantities on non-service products classify as Product Return. If quantities match but untaxed product-line amounts differ, classify as Price Discount. Product Return wins if both change. Standalone credit notes remain manual.
- **Implementation:** Refresh on move/line create and edits, in the form onchange, and immediately before posting, so the stock automation sees the final classification.
- **Boundary:** Existing posted credit notes are not bulk-reclassified; any specifically identified document needs its business intent confirmed before stock is moved.
