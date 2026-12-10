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
