# Odoo 20 Engineering Log

## 2026-12-10 — Profit and Loss analytic grouping controls

- Module/version: `flousflow_accounting` 20.0.1.0.93.
- Requirement: align the Community Profit and Loss toolbar with Enterprise by adding working analytic account/plan grouping and the native company-currency display scale selector.
- Design: calculate each selected analytic group through the existing company/date/journal/state/cash-basis report engine; add its balances as separate period columns, and carry those columns into PDF/XLSX export.
- Scope: analytic group account/plan IDs are validated against the active company; plan selection includes descendant analytic accounts. The currency selector changes display scale only and does not convert currencies.
- Verification: static syntax/XML checks and live `health_jewel` UI/export checks pending; do not consider parity complete until compared with Enterprise on the same period and filters.
- Risk/boundary: exact parity of Enterprise analytic distribution allocation and current source data values remains to be proven against the live report.
- Hotfix `.94`: the live Odoo 20 registry confirmed that `account.analytic.plan` has no `company_id` field. Plan choices now use the shared plan model; analytic-account reads remain scoped to the active company. The first `.93` UI RPC exposed this error before any report data was shown.
- Hotfix `.95`: Enterprise plan grouping uses prorated analytic amounts. Group columns now sum the matching plan-specific `account_analytic_line.amount` values and retain the normal report date, journal, state, and cash-basis filters; company totals remain based on journal items. Live comparison and export checks remain pending.
- Hotfix `.96`: live Community testing verified S02171 net profit at `-12.17` (same as Enterprise) and Projects values from analytic allocations; XLSX downloaded successfully. PDF failed because the report request omitted active wizard context. The report now resolves its transient wizard from `docids`, rebuilds form context if missing, and declares the report model as `accounting.report`. PDF live retest pending.
- Hotfix `.97`: Odoo 20 report download can supply the wizard ID through context, `data.ids`, or `docids` depending on the route. Resolution now checks each supplied identifier against live `accounting.report` records and selects the first existing wizard before rendering.
- Hotfix `.98`: live PDF route testing confirmed the transient wizard ID is also carried in `data.form.id` when `docids` and `data.ids` are omitted. Added that identifier source; direct Odoo PDF rendering of the same wizard produced a valid PDF.
- Verification: the browser PDF action completed without an error; `/report/download` returned HTTP 200 with an 81,516-byte PDF response. The service and `health_jewel` module are active on 20.0.1.0.98. XLSX export also returned HTTP 200 with a 13,631-byte workbook. Remaining comparison boundary: values from the separately populated Enterprise and Community databases can differ until their source accounting data is reconciled.
- 2026-12-10: Reworked the interactive P&L line tree to match the user-provided Odoo Enterprise reference: Revenue, Cost of Revenue, Gross Profit, Operating Expenses and total, Operating Income, Other Income, Other Expenses, Net Income, and Distributions and Withdrawals. Category rows retain active account details; zero-balance details remain hidden. Updated the related expectations and module version to 20.0.1.0.101. Static checks pass; test suite and production upgrade have not yet been run.
- 2026-12-10: Matched the Enterprise Operating Expenses interaction: the heading remains expandable/collapsible, its own amount is hidden, account details appear beneath it, and the separate total row carries the amount. Module version 20.0.1.0.102.
- 2026-12-10: Corrected RTL presentation of the interactive financial-report table so Arabic account names and fold controls appear on the right while balances appear on the left; made the fold affordance a visible fixed-width control. Module version 20.0.1.0.103.
- 2026-12-10: Increased contrast for RTL fold controls and replaced the caret glyph with explicit Arabic-layout symbols so expanded/collapsed states remain visible in dark mode. Module version 20.0.1.0.104.
- 2026-12-10: Fixed Profit and Loss disclosure detection to stop at the next row on the same or a higher level. Only report/category rows with actual nested lines now show expand controls, matching the Enterprise tree and preventing summary rows from acting like parents of later sections. Module version 20.0.1.0.105.

## 2026-11-25 — Salesperson commission plans and runs

- Module/version: `flousflow_accounting` 20.0.1.0.79.
- Requirement: configurable sales-first or combined sales/collection commission methods; user-selected date range; net sales after credit notes; payout on collected amount excluding VAT.
- Evidence: Odoo 20 account move exposes stored `invoice_user_id`, `amount_untaxed_signed`, and `amount_total_signed`; payment reconciliation exposes `account.partial.reconcile` debit/credit lines, `amount`, `max_date`, and payment/bank-statement origin fields.
- Design: added plan targets per salesperson, configurable thresholds, a reviewable commission run with source documents, and a standard `account.move` journal entry using configured company accounts and journal.
- Guardrails: company-scoped access, portal salesperson rejection, accounting-manager posting, immutable posted runs, and an advisory lock plus overlapping-period check against double payment.
- Data scope: posted customer invoices and credit notes; inbound Odoo payments and posted bank-statement transactions reconciled against customer invoice receivables. VAT exclusion is proportional to the invoice untaxed-to-total ratio.
- Boundaries: POS orders without invoice salesperson attribution are excluded. No automated tests or live database upgrade were run in this implementation turn.
- Upgrade follow-up: the first staging upgrade exposed a CSV header mismatch (`model_id` instead of Odoo 20's `model_id/id`) before applying the module update. Corrected the access CSV and removed unsupported One2many ordering metadata; staging DB remained at 20.0.1.0.74 and the service recovered.
- Upgrade follow-up: the next staging pass loaded access and sequence data, then rejected legacy search-group attributes. Removed those attributes and assigned the informational alert an appropriate accessibility role; staging DB remained unchanged and service recovered.
- UI follow-up: Arabic screen labels were not applied because custom field references lacked Odoo's model/field separator, and action labels/help lacked action-field references. Corrected the Arabic catalogs and will verify the visible screen after staging refresh.
- UI follow-up: shortened and translated the remaining run-list columns (`Plan`, `Total Collected`, and `Status`) after checking the refreshed Arabic list view.
- `.99`: expanded the Profit and Loss account groups by default so revenue, cost of revenue, and operating expense accounts appear beneath their Enterprise-style summary rows. Values still require comparison against the same company and source data.
- `.100`: removed zero-movement Profit and Loss detail accounts (including archived legacy `OLD-*` entries) while preserving balances and comparison activity, and removed the redundant duplicate Expenses summary row.

## 2026-12-23 — Unified partner statement, 20.0.1.0.151

- Consolidated customer/vendor printing into the partner ledger statement and balance confirmation wizard.
- Added open items and ageing at the report cutoff, including partial reconciliation history, and retained follow-up report actions for reminders.
- Verified 12 focused tests and the test database upgrade. The refreshed customer form exposes one statement print entry.

## 2026-12-23 — Journal search discoverability, 20.0.1.0.152

- Renamed the default journal search field to explicitly show that it accepts entry names, descriptions and amounts.
- Verified the Arabic test UI with an amount and a description. The separate total search remains available for exact amounts.

## 2026-12-23 — Trial Balance presentation and Excel, 20.0.1.0.154

- Aligned the interactive table with the Enterprise reference: opening balance, debit and credit per selected period, and ending balance. Added period comparison modes and account search.
- Opening and closing balances carry balance-sheet accounts forward and limit income and expense accounts to the applicable fiscal year. Accounts with opening balances remain visible in the movement view.
- Added an authenticated XLSX export using the same report data, filters, display scale and search. Workbook amounts are numeric and the print layout repeats the headers.
- Verified focused Odoo tests on an isolated copy of the Health Jewel database. Browser checks exercised comparison, search and Excel download with cached assets and a simplified localization response.
- Enterprise and Community use separate databases. Full numeric parity requires matching company data and filters in both systems.
