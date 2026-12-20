# Health Jewel Sales Contact Defaults

For draft and sent quotations, selecting a contact defaults the analytic account,
sales team, salesperson and warehouse from that contact, with commercial-contact
fallback. Values are resolved in the order company. Explicit values supplied on
creation remain available to integrations.

The header analytic account is applied to commercial lines. Existing distinct
line distributions are preserved by the server-side write path. Standard
Odoo invoice preparation carries line distributions to invoice lines.

Confirmed orders and posted invoices are not migrated. The module does not
submit documents to ZATCA. Users can edit defaults on the quotation.
