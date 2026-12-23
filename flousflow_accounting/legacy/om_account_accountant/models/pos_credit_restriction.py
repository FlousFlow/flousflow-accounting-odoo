from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ResCompany(models.Model):
    _inherit = "res.company"

    pos_credit_restriction_block = fields.Boolean(
        string="Restrict POS credit by point of sale",
        help=(
            "When enabled, a customer's Customer Account payment is allowed only "
            "from the point of sale assigned on the customer's contact. "
            "Cash and other immediate payment methods remain available everywhere."
        ),
    )

    def _load_pos_data_fields(self, config):
        fields_to_load = super()._load_pos_data_fields(config)
        return fields_to_load + ["pos_credit_restriction_block"]

    @api.model
    def load_pos_data_force_loading(self):
        # The restriction flag controls which payment methods are available.
        # Always refresh it from the server when a POS starts, without clearing
        # the IndexedDB store that may contain unsynchronized orders.
        return True


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pos_credit_restriction_block = fields.Boolean(
        related="company_id.pos_credit_restriction_block", readonly=False
    )


class ResPartner(models.Model):
    _inherit = "res.partner"

    pos_credit_config_id = fields.Many2one(
        "pos.config",
        string="Credit Point of Sale",
        help=(
            "This customer may use Customer Account credit only at this point of sale. "
            "Leave empty when the restriction is not applicable to this contact."
        ),
    )

    @api.model
    def _load_pos_data_fields(self, config):
        fields_to_load = super()._load_pos_data_fields(config)
        return fields_to_load + ["pos_credit_config_id"]

    @api.model
    def load_pos_data_force_loading(self):
        # POS caches contacts locally. Refresh the assigned credit POS on each
        # POS data load so a contact reassignment cannot leave stale credit
        # permissions in the browser.
        return True

    @api.constrains("pos_credit_config_id")
    def _check_pos_credit_company(self):
        allowed_companies = self.env.companies
        for partner in self:
            pos_config = partner.pos_credit_config_id
            if pos_config.company_id and pos_config.company_id not in allowed_companies:
                raise UserError(_(
                    "The allowed credit point of sale must belong to one of your active companies."
                ))


class PosOrder(models.Model):
    _inherit = "pos.order"

    def _check_partner_credit_pos(self, order, pos_session, existing_order=None):
        """Apply POS assignment and customer credit limits to credit payments only."""
        if order.get("state") != "paid" or not pos_session:
            return False
        company = pos_session.company_id
        partner_id = order.get("partner_id")
        if not partner_id:
            return False
        partner = self.env["res.partner"].sudo().browse(partner_id).exists()
        if not partner:
            return False

        payment_commands = order.get("payment_ids") or []
        effective_lines = {}
        if existing_order is None:
            order_id = order.get("id")
            existing_order = self.browse(order_id).exists() if isinstance(order_id, int) else self.browse()
        if existing_order:
            for payment in existing_order.payment_ids:
                effective_lines[payment.id] = {
                    "payment_method_id": payment.payment_method_id.id,
                    "amount": payment.amount,
                }

        new_lines = []
        for command in payment_commands:
            if not isinstance(command, (list, tuple)) or not command:
                continue
            operation = command[0]
            if operation == 0 and len(command) >= 3:
                new_lines.append(dict(command[2] or {}))
            elif operation == 1 and len(command) >= 3:
                line = effective_lines.get(command[1])
                if line is not None:
                    line.update(command[2] or {})
            elif operation in (2, 3) and len(command) >= 2:
                effective_lines.pop(command[1], None)
            elif operation == 5:
                effective_lines.clear()
                new_lines.clear()

        payment_lines = [*effective_lines.values(), *new_lines]
        payment_lines = [
            (line.get("payment_method_id"), line.get("amount", 0.0))
            for line in payment_lines
            if line.get("payment_method_id")
            and not company.currency_id.is_zero(line.get("amount", 0.0))
        ]
        payment_methods = self.env["pos.payment.method"].sudo().browse(
            [method_id for method_id, amount in payment_lines if method_id]
        )
        methods_by_id = {method.id: method for method in payment_methods}
        credit_amount = sum(
            amount for method_id, amount in payment_lines
            if methods_by_id.get(method_id) and methods_by_id[method_id].type == "pay_later"
        )
        if credit_amount <= 0:
            return False

        return self._check_customer_account_amount(
            partner, pos_session, credit_amount, existing_order=existing_order
        )

    def _check_customer_account_amount(
        self, partner, pos_session, credit_amount, existing_order=None
    ):
        """Check only the amount actually charged to Customer Account."""
        company = pos_session.company_id
        currency = pos_session.config_id.currency_id
        if currency != company.currency_id:
            credit_amount = currency._convert(
                credit_amount, company.currency_id, company, fields.Date.context_today(self)
            )
        current_pos = pos_session.config_id
        if (company.pos_credit_restriction_block
                and partner.pos_credit_config_id
                and partner.pos_credit_config_id != current_pos):
            raise UserError(_(
                "Customer %(customer)s is assigned to %(assigned_pos)s for credit sales. "
                "Customer Account credit is not allowed at %(current_pos)s. "
                "Use an immediate payment method or process the credit sale from the assigned point of sale.",
                customer=partner.display_name,
                assigned_pos=partner.pos_credit_config_id.display_name,
                current_pos=current_pos.display_name,
            ))

        if not company.account_use_credit_limit or not company.credit_limit_block:
            return False

        AccountMove = self.env["account.move"]
        AccountMove._lock_credit_limit_partners(partner)
        exposure, limit = AccountMove._get_customer_credit_position(
            partner, company, exclude_pos_order_ids=existing_order.ids if existing_order else []
        )
        if not limit or company.currency_id.compare_amounts(exposure + credit_amount, limit) <= 0:
            return False

        message = AccountMove._get_customer_credit_limit_message(partner, company, limit)
        if not self.env.user.has_group(
            "flousflow_accounting.group_sales_customer_credit_limit_override"
        ):
            raise UserError(message)
        if existing_order and existing_order.ff_credit_limit_override_logged:
            return False
        return message

    @api.model
    def check_customer_account_credit(self, session_id, partner_id, amount, order_uuid=False):
        """Advisory POS preflight. The sync path still enforces the limit under lock."""
        if not self.env.user.has_group("point_of_sale.group_pos_user"):
            raise UserError(_("Point of Sale access is required."))
        session = self.env["pos.session"].browse(session_id).exists()
        if not session:
            raise UserError(_("The point of sale session is unavailable."))
        session.check_access("read")
        if session.company_id not in self.env.companies:
            raise UserError(_("The point of sale belongs to another company."))
        if not partner_id or amount <= 0:
            return {"allowed": True}
        partner = self.env["res.partner"].browse(partner_id).exists()
        if not partner:
            return {"allowed": False, "message": _("Select a valid customer first.")}
        partner.check_access("read")
        existing = self.browse()
        if order_uuid:
            existing = self.sudo().search([
                ("uuid", "=", order_uuid), ("session_id", "=", session.id),
                ("partner_id", "=", partner.id),
            ], limit=1)
        try:
            self._check_customer_account_amount(partner, session, amount, existing)
        except UserError as error:
            return {"allowed": False, "message": str(error)}
        return {"allowed": True}

    ff_credit_limit_override_logged = fields.Boolean(copy=False, default=False)

    def _process_order(self, order, existing_order):
        pos_session = self.env["pos.session"].browse(order.get("session_id")).exists()
        check_order = dict(order)
        if not check_order.get("partner_id") and existing_order:
            check_order["partner_id"] = existing_order.partner_id.id
        if existing_order:
            check_order["id"] = existing_order.id
        override_message = self._check_partner_credit_pos(
            check_order, pos_session, existing_order=existing_order
        )
        order_id = super()._process_order(order, existing_order)
        if override_message:
            pos_order = self.browse(order_id).sudo()
            pos_order.message_post(body=_(
                "POS credit limit override used by %(user)s.\n%(message)s",
                user=self.env.user.display_name,
                message=override_message,
            ))
            pos_order.ff_credit_limit_override_logged = True
        return order_id
