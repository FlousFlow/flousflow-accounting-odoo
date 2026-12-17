# Odoo 20 Engineering Log

## 2026-12-17 — Cash selection for all manual entries

- Version 20.0.1.0.135 shows all Bank and Cash accounts in manual journal entries within the existing company domain.
- Removed the account setting and its form view. Invoice selection and standard posting checks remain in place.
- The upgrade deactivates the obsolete settings view before removing it.

## 2026-12-17 — Manual cash account selection

- Module: `flousflow_accounting` 20.0.1.0.134.
- Odoo 20 excludes Bank and Cash accounts from journal item selection. Added an accounting manager option for individual cash accounts in manual entries.
- The view retains company filtering and the invoice domain. A migration copies opt-ins from the former Tabark addon when installed.
- Verified an upgrade from 20.0.1.0.48 on an isolated database copy. The opt-in migrated, the former addon could be uninstalled, and a disposable manual entry posted successfully.
- Verified the selected cash account is available in the manual entry domain while other cash accounts and invoice lines remain excluded.

## 2026-11-08 — Client-action registry repair

- Module: `flousflow_accounting`, deployed version `20.0.1.0.48`.
- Problem: report actions such as `flousflow_accounting.apr__open_items` and `flousflow_accounting.apr__partner_ledger` were missing from the browser actions registry.
- Evidence: a fresh debug bundle contained the report modules, but the module loader stopped on a duplicate `om_bank_reconciliation` registry key from the merged addon and the upstream reconciliation addon.
- Fix: register the merged reconciliation component under `flousflow_accounting.om_bank_reconciliation`; keep the report action loading imports in place.
- Verification: both `tabark` and `tabark_training` are installed and healthy; the fresh browser runtime reports the partner-ledger and open-items action keys present, and the Partner Ledger UI opens successfully.
- Commit: `548f3a2` on branch `20.0`.

## 2026-11-08 — Partner Ledger native theme alignment

- Problem: the interactive Partner Ledger toolbar and table used hard-coded light colors, which conflicted with the active Odoo dark/RTL theme and made controls low-contrast.
- Fix: replaced hard-coded backgrounds, borders, and partner-row colors with Odoo theme variables and retained the existing responsive breakpoints.
- Verification: after upgrading both databases, the live training page rendered the Partner Ledger controls and table; computed styles showed transparent/theme-backed surfaces, readable `rgb(235, 235, 235)` text, and a 1176px responsive viewport without overflow in the container.
## 2026-11-08 - Accounting report views aligned with native Odoo theme

- Normalized report toolbar, content, table, alert, and popover surfaces across customer statement, financial report, cash flow, open items, general ledger, trial balance, aged partner, tax report, and executive summary.
- Replaced hard-coded light backgrounds/text colors with Odoo theme variables and changed Open Items report actions to the native icon-link treatment.
- Preserved existing report behavior and responsive breakpoints; the change is visual/semantic only.

## 2026-11-11 - Partner analytic defaults and customer COGS propagation

- Module: `flousflow_accounting`, branch `20.0`.
- Added a company-dependent analytic account on `res.partner`; customer invoices default the header analytic account and retain draft-time manual override.
- Reused the native analytic distribution and stock-accounting path; outgoing stock moves use the sale order/header analytic on the non-stock-valuation COGS line while the stock valuation line remains untagged.
- Verification: XML/Python checks, Odoo 20 upgrade, partner/invoice ORM smoke test, existing branch-analytic test tag, service health, and HTTP checks on `al_yamen_test` and `al_yamen`.
- Commit: `e8cc03e` on branch `20.0`.

## 2026-11-11 - Partner analytic field visibility

- Problem: the partner analytic field was present in the form architecture but was inserted into a hidden accounting subsection and had no visible label.
- Fix: place the field in the visible Accounting > General group and add a translatable label while keeping the field company-dependent and optional.
- Verification: fresh test-browser reload exposed `analytic_account_id` on the contact Accounting tab; the test database was upgraded successfully.
- Commit: `08568c5` plus the follow-up label/log change on branch `20.0`.

## 2026-11-11 - Analytic profitability report

- Added a native accounting report wizard beside Odoo's analytic-items report.
- Filters: period, posted-only scope, analytic plan, and multiple analytic accounts.
- Summary: revenue, COGS, operating expenses, other income/expenses, net profit, margin, movement count, PDF print, and drill-down to analytic movements.
- Accounting rule: balance-sheet analytic lines remain auditable but are excluded from P&L totals; only income and expense account types affect profitability.
- Verification: Odoo 20 test upgrade, ORM summary (200 revenue - 120 COGS = 80 net / 40%), Arabic UI flow, movement drill-down, and QWeb PDF (`%PDF`) render.
- Test backup: `/var/backups/odoo/al_yamen_test_pre_analytic_translation_20261111.dump`.
- Latest branch commit: `925c836` on `20.0`; production deployment remains pending until final approval after test review.

## 2026-11-11 - Report navigation cleanup and Arabic labels

- Hid the obsolete `Financial Report` shortcut and the standard legacy `Analytic Report` shortcut from the user-facing report menus without removing their internal engines, because the Executive Summary and existing tests still use the financial report service.
- Kept `Analytic Profitability` and added explicit Arabic menu/action translation references (`الربحية التحليلية`).
- Added missing Arabic labels for the Executive Summary KPI groups, filters, and profitability cards.
- Verification: test and production upgrades completed; both obsolete menus are inactive, the new analytic profitability menu remains active, and a fresh Arabic browser session shows the Executive Summary labels and formulas in Arabic.
- Production backup: `/var/backups/odoo/al_yamen_pre_report_menu_cleanup_20261111.dump`.
- Final branch commit for this change: `ac39fbf` on `20.0`.

## 2026-11-11 - Neutral net-balance confirmations

- Problem: balance confirmations were inferring customer/vendor wording and could reject a dual-role partner even when the partner had valid debit and credit activity.
- Fix: confirmation defaults to the combined receivable/payable scope, sums the partner's net debit-credit balance through the end date, and uses neutral bilingual wording (`Balance Confirmation` / `مصادقة الرصيد`). Customer/vendor terminology is retained only for ordinary ledger scope selection, not in the confirmation document.
- Verification: focused Odoo 20 partner-ledger tests cover mixed customer/vendor moves, neutral Arabic/English output, and combined-scope defaults. Deployment is gated on the test database run and backup-first rollout.
# 2026-11-12 — Sales by salesperson and team report

- Added a native `sale.order` reporting action under Accounting > Reports > Management.
- The report covers confirmed quotations/orders (`sale` and `done`) and supports list, pivot, and graph views with salesperson, sales team, customer, and month grouping.
- Added Arabic translations for the report title, filters, and measures.
- Validation: XML parse, Python compile, `git diff --check`, Odoo 20 test-database module upgrade, and browser verification on `al_yamen_test`.
- Test backup: `/var/backups/odoo/al_yamen_test_pre_salesperson_team_report_20261112.dump`.

## 2026-11-16 — Customer salesperson defaults to payment collector

- Customer payments now inherit `res.partner.user_id` into the accounting payment `salesperson_id` collector when the field is blank.
- The rule runs through the ORM for normal creation, Register Payment, imports, and partner changes; a manually selected collector is preserved and supplier payments remain unchanged.
- Added focused Odoo 20 tests for customer defaulting, manual override, supplier exclusion, and server-side partner changes.
- Extended the standard Register Payment wizard so the collector is visible in invoice payments and is propagated to the created customer payment.

## 2026-11-16 — Internal transfer fees

- Added a configurable company-level expense account for internal bank/cash transfer fees.
- Internal transfers now accept a separate fee amount; the destination receives only the transfer amount, while a separate posted entry debits the configured expense account and credits the source journal liquidity account.
- Added lifecycle handling, validations, and a focused posting test.

## 2026-11-16 — Hide collector on internal transfers

- Internal bank/cash transfers no longer display the customer payment collector field; it remains available on ordinary customer payments only.

## 2026-11-16 — Arabic accounting settings translations

- Added Arabic translations for salesperson credit-limit settings, analytic-account requirements, GCC invoice format, and invoice-total-in-words settings, including their explanatory help text.
- Kept the English source strings unchanged so the settings remain bilingual by user language and upgrade-safe.
- Validation: targeted source inspection and `git diff --check`; the existing `ar_001.po` contains pre-existing duplicate catalog entries, so `msgfmt` still reports those unrelated baseline errors.

## 2026-11-16 — Partner Ledger native control panel

- Replaced the report's bespoke top toolbar with Odoo 20's standard `ControlPanel` component while keeping the existing ledger filters, XLSX export, print action, partner drill-down, and report data service unchanged.
- Updated responsive styling so the standard control-panel actions remain visible on small screens.
- Validation: JavaScript syntax check, XML parse, and `git diff --check`; deployment and browser smoke test pending.
- Follow-up: replaced the report-options menu with Odoo's `Dropdown`/`DropdownItem` components and changed the fiscal-year navigation to a native button group with Odoo icons.
- Follow-up verification found the first icon names were not rendered in the deployed theme; switched the period controls to the supported `arrow_left`/`arrow_right` icons and removed the caret class that collapsed the options button.
## 2026-11-17 - POS credit field visibility

- Problem: `pos_credit_config_id` existed on contacts but was appended to the outer accounting group, so Odoo rendered an unlabeled full-width combobox.
- Evidence: Odoo 20 standard `account.view_partner_property_form` places credit controls in `group[name='credit_limits']`; browser AX tree exposed the field ID without a visible label.
- Change: moved the field into the standard credit-limits group with an explicit label, safe no-create/no-open options, and an Arabic placeholder.
- Validation: XML well-formedness and diff checks passed. Existing translation catalogs contain unrelated historical duplicate msgids, so full `msgfmt --check` remains noisy; the new entries are unique.
- Follow-up: upgrade the addon and verify the Arabic contact form after assets/cache refresh.

# 2026-11-19 — Internal transfer fee posting

- Changed `ff_account_transfer` so outbound transfers with a fee use one direct three-line move: debit the destination journal liquidity account and fee expense, credit the source journal liquidity account for transfer amount plus fee.
- Transfers without a fee retain Odoo's paired payment and Funds in Transit flow. Existing posted transfers are not rewritten.
- Added a focused regression test and bumped the module to `20.0.1.0.55`.

# 2026-11-19 — Transfer form field order

- Moved the internal transfer fee field directly below the amount field to reduce data-entry confusion; the change is limited to the payment form view.
- Bumped the module to `20.0.1.0.56`.

# 2026-11-19 — Transfer fee label visibility

- Corrected the inherited payment view anchor so `transfer_fee` is inserted after the complete amount row, not inside the amount widget. This restores the standard Odoo label/value layout and makes the Arabic fee label visible.
- Bumped the module to `20.0.1.0.57`.

# 2026-11-19 — Explicit transfer fee label

- Added an explicit Arabic label for `transfer_fee` because the inherited field was visible without a label in the resolved Odoo form architecture.
- Bumped the module to `20.0.1.0.58`.

# 2026-11-19 — Remove duplicate transfer fee label

- Removed the explicit label because Odoo's standard group renderer already generates the field label once. This leaves one `مصروف التحويل` label beside the fee value.
- Bumped the module to `20.0.1.0.59`.

# 2026-11-19 — POS credit contact selector

- Fixed the contact POS-credit selector domain. It was using the contact's `company_id`, which is empty for many individual contacts and hid all company POS configurations. Replaced it with Odoo's standard `check_company=True` behavior.
- Bumped the module to `20.0.1.0.60`.

# 2026-11-19 — POS selector company domain

- Added the view domain `company_id in allowed_company_ids` to the contact POS-credit selector. This uses the active Odoo company context and works for contacts whose own `company_id` is empty.
- Bumped the module to `20.0.1.0.61`.

# 2026-11-19 — POS credit company validation

- Removed `check_company=True` from the contact POS-credit field because a contact can legitimately have no own company while selecting a POS belonging to the active company.
- Added an explicit constraint to reject POS configurations outside the user's active companies, while retaining the view domain for selection.
- Bumped the module to `20.0.1.0.62`.

# 2026-11-20 — POS credit restriction architecture

- Added POS data loading for the company restriction flag and the contact's assigned credit POS.
- Added a standard PaymentScreen patch that hides the Customer Account method when the selected contact is assigned to another POS; immediate payment methods remain available.
- Kept the server-side order-sync validation as the security boundary. Odoo split payments with any real credit portion remain subject to the restriction; immediate payments do not mask a credit line.

# 2026-11-20 — Refresh POS credit restriction data

- Root-cause investigation found that Odoo 20 POS can reuse locally cached partner and company records. Timestamp-based cache refresh can miss same-second updates, leaving an assigned POS or restriction setting stale in the cashier UI.
- Marked `res.partner` and `res.company` POS data for server refresh whenever POS data loads. This refreshes only those records and preserves the IndexedDB store containing unsynchronized orders.
- Added a regression test for force-loaded restriction data and required POS fields; retained server-side validation and existing cash/credit split-payment tests.
- Bumped the module to `20.0.1.0.69`.

### 2026-11-20 — Arabic POS credit restriction error

- Added the Arabic translation for the server-side POS credit restriction error in `ar.po` and `ar_001.po`, preserving the customer and POS placeholders.
- Marked the entry as an Odoo Python code translation so Odoo loads it in server-side errors, and preserved its named formatting placeholders.
- Bumped the consolidated accounting module to `20.0.1.0.71` for the translation update.

### 2026-11-20 — POS immediate-payment false rejection

- Restrict server-side enforcement to the paid/final confirmation payload; draft POS synchronization must not reject a ticket while the cashier is still changing its payment method.
- Reconstruct effective payment lines from the existing draft order plus ORM commands. This ensures a removed/changed `pay_later` line is not counted as credit, while a remaining positive `pay_later` portion in a split payment stays blocked at a non-assigned POS.
- In the POS PaymentScreen, when an immediate method is selected for a customer assigned to another POS, remove any stale Customer Account lines before adding cash/bank payment; show a translated warning. The server remains authoritative.
- Added regression coverage for cash, bank, assigned/unassigned POS, draft sync, split pay-later, stale-line replacement and stale-line deletion plus new immediate payment.
- Local Odoo 20 run on isolated database `ff_accounting_product_install_20261120_pos_credit_fix`: 12 tests passed, 0 failures/errors. `node --check` and `git diff --check` passed.
- Deployed to production database `aghsan` after a verified PostgreSQL dump at `/var/backups/odoo/aghsan_pre_pos_credit_fix_v72_20261120.dump`. Upgrade completed at `20.0.1.0.72`; Odoo is active and `/web/login` returns HTTP 200.
- Read-only production validator checks against POS 8 / Turkey / assigned POS 5: cash allowed, bank allowed, pay-later blocked, draft sync allowed. No POS orders or accounting entries were created by this probe.

### 2026-11-21 — Direct internal journal transfers

- Replaced new internal-transfer posting through paired payments and the Funds in Transit account with one balanced journal entry between the selected and destination journals' configured bank/cash accounts.
- Outbound transfers debit the destination account and credit the selected source account; inbound transfers reverse those two lines. Outbound transfer fees add an expense debit and increase the source credit. The configured internal-transfer clearing account is no longer required for this flow.
- Reject mismatched currencies and prevent reposting legacy paired transfers; historical posted entries are not rewritten. A canceled legacy transfer must be recreated to use direct posting.
- Updated transfer tests to assert two direct liquidity lines (or three lines when a fee is present), no paired payment/clearing line, correct inbound/outbound signs, cancellation/repost on the same move, and the POS cash opening-balance effect.
- Verified on an isolated clone of local Odoo 20 database `ff_dev_local20_20261119`, database `ff_transfer_direct_20261121_01`: 4 focused tests passed, 0 failures/errors (inbound, outbound/cancel/repost, fee, POS opening balance). Python compilation and `git diff --check` passed.
- A wider selection including the existing automatic-reconciliation and collector suites could not initialize: Odoo's `AccountTestInvoicingCommon.setup_armageddon_tax` attempted to create an `account.tax` without the required `tax_group_id`; those suites did not run. Production and Al-Yamen databases were not used or changed.
- Bumped the consolidated module to `20.0.1.0.73`.

### 2026-11-25 — Aged partner report Excel export

- Added an authenticated XLSX download for the aged receivable/payable report, with a summary sheet and invoice/journal-item detail sheet.
- The export reuses the report's server-side calculation and carries through the current report type, as-of date, posted/all selection, aging period, partner filter, date basis, and display scale. Workbook amounts remain numeric and the sheets are right-to-left.
- Added Arabic translations and bumped the module to `20.0.1.0.74`.
- Python, JavaScript, and XML syntax checks passed. The translation catalogs contain pre-existing duplicate message definitions, so `msgfmt --check` cannot pass cleanly; no Odoo runtime, database upgrade, or end-to-end browser download was performed.

### 2026-11-25 — Commission labels and translation import

- Added explicit Arabic translations for the commission run plan, collected total, and status labels.
- Fixed missing `module:` comments for new PO entries in both `ar.po` and `ar_001.po`. Odoo 20's PO importer requires this metadata and crashed while parsing the second catalog; the test database remains at `20.0.1.0.78` until a clean upgrade succeeds.
- Bumped the module to `20.0.1.0.81` for the corrected translation catalogs.

### 2026-11-25 — Commission plan configuration menu

- Moved the manager-only Commission Plans menu to Odoo's standard Accounting Configuration menu (`account.menu_finance_configuration`). Commission Runs remain under the accounting reports/operations menu.
- Bumped the module to `20.0.1.0.82`.

### 2026-11-25 — Salesperson commission statement

- Aligned commission run summary fields with standard Odoo form groups and added an accounting-user-only Print action on each salesperson result.
- Added an A4 landscape PDF statement with plan, chosen period, targets, achievements, eligibility, commission basis/rate/amount, each invoice or credit note, and each reconciled payment/bank transaction.
- Verified report action fields against the installed Odoo 20 source (`group_ids`; no `report_file`) and enforced accounting-group access in both the view and model method.
- Upgraded only training database `al_yamen_test` to `20.0.1.0.83` after a verified backup at `/var/backups/odoo/flousflow_commission_statement_20261125/al_yamen_test_before_statement.dump`. Confirmed the Turki statement generated as PDF through the live UI (`/report/download` HTTP 200, 152651 bytes); the browser returned to the commission run. Training service returned HTTP 200. Production was not upgraded.
- Python compilation, manifest/XML parsing, new PO entries, and `git diff --check` passed. The legacy PO catalogs contain pre-existing duplicate message IDs, so `polib` duplicate validation was disabled for parsing while the new entries were checked for exact uniqueness and translation.


### 2026-11-25 — Saudi invoice language and compact layout

- Invoice PDF language follows the active Odoo user's language. Arabic users get Arabic labels; English users get English with Arabic retained for Saudi tax-invoice compliance.
- Shortened bilingual table headings and grand-total text, and reduced header/total row padding.
- Upgraded training database `al_yamen_test` to `20.0.1.0.84`; rendered the same posted invoice in Arabic and English and restored the test user's original language. The account move and totals were not changed.
- Static manifest/XML checks and `git diff --check` passed. Training database backup: `/var/backups/odoo-invoice-preview-20261125-141410/al_yamen_test.dump`.
- Published commit `192a07e` to GitHub branch `20.0`, then upgraded production database `al_yamen` to `20.0.1.0.84`. Production backup: `/var/backups/odoo/flousflow-accounting-invoice-20261125/al_yamen-before-invoice-192a07e.dump`; `pg_restore --list` confirmed its archive. Odoo service is active, `/web/login` returned HTTP 303, the upgrade log reached `Registry loaded` with no errors, and the production checkout matched the branch commit.

### 2026-11-25 — Editable aged report periods

- Replaced the interactive report's single day-length control with clickable aging bucket headers. Each header opens an editor for that bucket's ending day; later ranges recalculate from the previous boundary, and the final Older bucket remains automatic.
- Added server-side validation for four ascending boundaries and reused them for report totals, invoice detail classification, PDF printing, and Excel export. Existing wizard reports still accept the legacy period-length setting.
- Added Arabic labels for the new period editor and regression coverage for custom ranges, balance conservation, and invalid boundaries. Bumped the module to `20.0.1.0.85`.
- Python compilation, JavaScript syntax, XML parsing, PO entry parsing, and `git diff --check` passed. Full Odoo tests and database upgrade are pending because this checkout has no Odoo runtime; the Arabic PO catalogs already contain duplicate message definitions, so GNU `msgfmt` reports the pre-existing duplicates.

### 2026-11-25 — Inline editing for aging period headers

- Replaced the period pop-up with in-place editing of the selected bucket's end day, matching the direct number-edit interaction in Odoo's pager.
- Enter applies and reloads the report; Escape restores the prior value. The start of the next bucket remains derived and contiguous. Focus and selection move to the input when a header is clicked.
- Bumped the module to `20.0.1.0.87`; use the installed OWL effect hook to focus the inline editor because this server's OWL bundle does not export `useRef`.

### 2026-11-25 — Aged partner inline editor lifecycle fix

- Training UI confirmed OWL invokes `useEffect` during component setup; register it only after initializing the reactive report state, otherwise the first render reads `editingBucket` from an undefined state.
- Bumped module to `20.0.1.0.88`. Verified the training aged payable UI loads, Enter changes `1-30` to `1-10` and recalculates ranges/totals, and Escape cancels an unsubmitted edit; restored default ranges afterward.
- Upgraded `al_yamen_test` and production `al_yamen` to `20.0.1.0.88`; both Odoo services are active and local `/web/login` returned HTTP 200 (training) and 303 (production). Backups: `/var/backups/odoo/flousflow-aging-inline-20261125/al_yamen_test-before-fe05a52.dump` and `/var/backups/odoo/flousflow-aging-inline-20261125/al_yamen-before-fe05a52.dump`; `pg_restore --list` validated both archives.
- Release commit: `fe05a52` on branch `20.0`; static JavaScript syntax and `git diff --check` passed. The full automated Odoo test suite was not run.

### 2026-12-02 — Credit note classification addon

- Added optional sibling addon `ff_credit_note_type` to distinguish price discounts from product returns on customer and vendor credit notes. It adds an Arabic field on the draft credit note, list columns, search filters, and group-by. Credit notes generated from validated stock returns are classified automatically.
- Paired `stock_auto_billing` 20.0.6.0.4 so direct customer credit notes classified as discounts do not invoke automatic stock returns; the original behavior remains when the classification addon is absent.
- Deployed on Health Jewel: both modules installed; credit note form and search filters verified in the browser; `/web/login` returned HTTP 200. Automated tests were not run. Database/filestore backup and rollback source paths are recorded in the local addon engineering log.
# 2026-12-10 — Partner ledger opening balance

- When a date range has a start date, the interactive, PDF, and XLSX partner ledgers now show the net balance before that date as an `Opening Balance` row ahead of current-period activity.
- Current-period debit and credit totals remain limited to the selected range; the running and closing balances include the opening amount. Partners with only pre-period activity remain visible in the PDF and interactive report.
- Bumped `flousflow_accounting` to `20.0.1.0.108`.
- Validation: Python compilation, XML parsing, and `git diff --check`; Odoo tests were not run. Deployed to `health_jewel` after verified database and module-file backups. Read-only Odoo shell confirmed the opening row comes first, the interactive and PDF labels render in Arabic, and the opening and closing amounts reconcile with the ledger summary. Service is active and `/web/login` returns HTTP 200.
- Final production backup: `/var/backups/health_jewel/partner-ledger-ar-label-20261210-170804/health_jewel.dump` (`pg_restore --list` succeeded).
