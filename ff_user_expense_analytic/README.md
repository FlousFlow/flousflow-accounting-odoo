# User Expense Analytic Accounts

Assign one default analytic account per user and company. An accounting manager
can configure it under Settings → Users → select a user → Expense Analytic
Accounts. The user must have access to the selected company.

On posting vendor bills, vendor refunds and journal entries, expense-account
lines receive the creator's configured account. For employee expense lines,
the employee's linked user is used when available, otherwise the expense
creator is used. Tax, payable and other non-expense lines are excluded.
Stock valuation entries are excluded.

Existing allocations in the same root analytic plan are preserved. Allocations
in other plans are retained and the configured account is added to each
distribution combination. Unconfigured users and companies are unchanged.
Posted entries are never rewritten. The default is applied at posting time.

## Verification

Install the addon in an Odoo 20 test database. Configure a user and company,
create and post a vendor bill or expense journal entry, and inspect the
analytic distribution on the expense line. Check a second company and an
unconfigured user as well.
