from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestPosCreditRestriction(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.write({
            'pos_credit_restriction_block': True,
            'account_use_credit_limit': True,
            'credit_limit_block': True,
            'credit_limit_scope': 'global',
            'account_credit_limit': 1000.0,
        })
        cls.partner_a.with_company(cls.company).write({
            'use_partner_credit_limit': False,
            'credit_limit': 1000.0,
        })
        cls.credit_cashier = new_test_user(
            cls.env,
            login='pos_credit_limit_cashier',
            groups='base.group_user',
            company_id=cls.company.id,
        )
        cls.cash_journal = cls.company_data["default_journal_cash"]
        cls.other_cash_journal = cls.cash_journal.copy({
            "name": "Other POS Credit Restriction Cash",
            "code": "CRSH2",
        })
        receivable = cls.company_data["default_account_receivable"]
        cls.cash_method = cls.env["pos.payment.method"].sudo().create({
            "name": "POS Credit Restriction Cash",
            "type": "cash",
            "journal_id": cls.cash_journal.id,
            "receivable_account_id": receivable.id,
            "company_id": cls.company.id,
        })
        cls.other_cash_method = cls.env["pos.payment.method"].sudo().create({
            "name": "Other POS Credit Restriction Cash",
            "type": "cash",
            "journal_id": cls.other_cash_journal.id,
            "receivable_account_id": receivable.id,
            "company_id": cls.company.id,
        })
        cls.bank_method = cls.env["pos.payment.method"].sudo().create({
            "name": "POS Credit Restriction Bank",
            "type": "bank",
            "journal_id": cls.company_data["default_journal_bank"].id,
            "receivable_account_id": receivable.id,
            "company_id": cls.company.id,
        })
        cls.credit_method = cls.env["pos.payment.method"].sudo().create({
            "name": "POS Credit Restriction Account",
            "type": "pay_later",
            "receivable_account_id": receivable.id,
            "company_id": cls.company.id,
        })
        cls.allowed_pos = cls.env["pos.config"].sudo().create({
            "name": "Allowed Credit POS",
            "journal_id": cls.company_data["default_journal_sale"].id,
            "payment_method_ids": [Command.set([cls.cash_method.id, cls.credit_method.id])],
        })
        cls.other_pos = cls.env["pos.config"].sudo().create({
            "name": "Other Credit POS",
            "journal_id": cls.company_data["default_journal_sale"].id,
            "payment_method_ids": [Command.set([
                cls.other_cash_method.id, cls.bank_method.id, cls.credit_method.id,
            ])],
        })
        cls.partner_a.pos_credit_config_id = cls.allowed_pos

    def _session(self, config):
        return self.env["pos.session"].sudo().create({"config_id": config.id})

    def _order_data(self, session, payment_method):
        return {
            "state": "paid",
            "session_id": session.id,
            "partner_id": self.partner_a.id,
            "payment_ids": [[0, 0, {"payment_method_id": payment_method.id, "amount": 10.0}]],
        }

    def test_credit_restriction_data_is_refreshed_for_pos(self):
        self.assertTrue(self.env["res.company"].load_pos_data_force_loading())
        self.assertTrue(self.env["res.partner"].load_pos_data_force_loading())
        self.assertIn(
            "pos_credit_restriction_block",
            self.env["res.company"]._load_pos_data_fields(self.allowed_pos),
        )
        self.assertIn(
            "pos_credit_config_id",
            self.env["res.partner"]._load_pos_data_fields(self.allowed_pos),
        )

    def test_credit_is_allowed_at_assigned_pos(self):
        session = self._session(self.allowed_pos)
        self.env["pos.order"].sudo()._check_partner_credit_pos(
            self._order_data(session, self.credit_method), session
        )

    def test_credit_is_refused_at_other_pos(self):
        session = self._session(self.other_pos)
        with self.assertRaisesRegex(UserError, "not allowed"):
            self.env["pos.order"].sudo()._check_partner_credit_pos(self._order_data(session, self.credit_method), session)

    def test_unconfirmed_credit_draft_can_sync_at_other_pos(self):
        session = self._session(self.other_pos)
        order = self._order_data(session, self.credit_method)
        order["state"] = "draft"
        self.env["pos.order"].sudo()._check_partner_credit_pos(order, session)

    def test_existing_credit_payment_is_checked_when_order_is_confirmed(self):
        session = self._session(self.other_pos)
        order = self.env["pos.order"].sudo().create({
            "session_id": session.id,
            "partner_id": self.partner_a.id,
            "lines": [],
            "amount_paid": 10.0,
            "amount_total": 10.0,
            "amount_tax": 0.0,
            "amount_return": 0.0,
            "payment_ids": [[0, 0, {
                "payment_method_id": self.credit_method.id,
                "amount": 10.0,
            }]],
        })
        update_payload = {
            "id": order.id,
            "state": "paid",
            "session_id": session.id,
            "partner_id": self.partner_a.id,
            "payment_ids": [],
        }
        with self.assertRaisesRegex(UserError, "not allowed"):
            self.env["pos.order"]._check_partner_credit_pos(
                update_payload, session, existing_order=order
            )

    def test_replacing_stale_credit_line_with_bank_payment_allows_confirmation(self):
        session = self._session(self.other_pos)
        order = self.env["pos.order"].sudo().create({
            "session_id": session.id,
            "partner_id": self.partner_a.id,
            "lines": [],
            "amount_paid": 10.0,
            "amount_total": 10.0,
            "amount_tax": 0.0,
            "amount_return": 0.0,
            "payment_ids": [[0, 0, {
                "payment_method_id": self.credit_method.id,
                "amount": 10.0,
            }]],
        })
        update_payload = {
            "id": order.id,
            "state": "paid",
            "session_id": session.id,
            "partner_id": self.partner_a.id,
            "payment_ids": [[1, order.payment_ids.id, {
                "payment_method_id": self.bank_method.id,
                "amount": 10.0,
            }]],
        }
        self.env["pos.order"]._check_partner_credit_pos(
            update_payload, session, existing_order=order
        )

    def test_removing_stale_credit_line_and_adding_bank_payment_allows_confirmation(self):
        session = self._session(self.other_pos)
        order = self.env["pos.order"].sudo().create({
            "session_id": session.id,
            "partner_id": self.partner_a.id,
            "lines": [],
            "amount_paid": 10.0,
            "amount_total": 10.0,
            "amount_tax": 0.0,
            "amount_return": 0.0,
            "payment_ids": [[0, 0, {
                "payment_method_id": self.credit_method.id,
                "amount": 10.0,
            }]],
        })
        update_payload = {
            "id": order.id,
            "state": "paid",
            "session_id": session.id,
            "partner_id": self.partner_a.id,
            "payment_ids": [
                [2, order.payment_ids.id, False],
                [0, 0, {
                    "payment_method_id": self.bank_method.id,
                    "amount": 10.0,
                }],
            ],
        }
        self.env["pos.order"]._check_partner_credit_pos(
            update_payload, session, existing_order=order
        )

    def test_open_pos_credit_is_reserved_until_the_session_closes(self):
        session = self._session(self.allowed_pos)
        order = self.env['pos.order'].sudo().create({
            'session_id': session.id,
            'partner_id': self.partner_a.id,
            'state': 'paid',
            'lines': [],
            'amount_paid': 100.0,
            'amount_total': 100.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'payment_ids': [[0, 0, {
                'payment_method_id': self.credit_method.id,
                'amount': 100.0,
            }]],
        })
        account_move = self.env['account.move']
        exposure, _limit = account_move._get_customer_credit_position(self.partner_a, self.company)
        without_order, _limit = account_move._get_customer_credit_position(
            self.partner_a, self.company, exclude_pos_order_ids=order.ids
        )
        self.assertAlmostEqual(exposure - without_order, 100.0, places=2)

    def test_customer_account_payment_over_credit_limit_is_refused(self):
        session = self._session(self.allowed_pos)
        order = self._order_data(session, self.credit_method)
        order['payment_ids'][0][2]['amount'] = 1500.0
        with self.assertRaisesRegex(UserError, '(?i)credit limit'):
            self.env['pos.order'].with_user(self.credit_cashier)._check_partner_credit_pos(order, session)

    def test_cash_and_card_remain_allowed_over_credit_limit(self):
        session = self._session(self.other_pos)
        cash_order = self._order_data(session, self.other_cash_method)
        cash_order['payment_ids'][0][2]['amount'] = 1500.0
        self.env['pos.order']._check_partner_credit_pos(cash_order, session)
        bank_order = self._order_data(session, self.bank_method)
        bank_order['payment_ids'][0][2]['amount'] = 1500.0
        self.env['pos.order']._check_partner_credit_pos(bank_order, session)

    def test_cash_remains_allowed_at_other_pos(self):
        session = self._session(self.other_pos)
        self.env["pos.order"].sudo()._check_partner_credit_pos(self._order_data(session, self.other_cash_method), session)

    def test_zero_credit_line_does_not_block_immediate_payment(self):
        session = self._session(self.other_pos)
        order = self._order_data(session, self.other_cash_method)
        order["amount_total"] = 10.0
        order["payment_ids"].append(
            [0, 0, {"payment_method_id": self.credit_method.id, "amount": 0.0}]
        )
        self.env["pos.order"].sudo()._check_partner_credit_pos(order, session)

    def test_credit_remains_blocked_when_mixed_with_immediate_payment(self):
        session = self._session(self.other_pos)
        order = self._order_data(session, self.other_cash_method)
        order["amount_total"] = 20.0
        order["payment_ids"].append(
            [0, 0, {"payment_method_id": self.credit_method.id, "amount": 10.0}]
        )
        with self.assertRaisesRegex(UserError, "not allowed"):
            self.env["pos.order"].sudo()._check_partner_credit_pos(order, session)

    def test_switching_existing_credit_line_to_cash_allows_order(self):
        session = self._session(self.other_pos)
        order = self.env["pos.order"].sudo().create({
            "session_id": session.id,
            "partner_id": self.partner_a.id,
            "lines": [],
            "amount_paid": 10.0,
            "amount_total": 10.0,
            "amount_tax": 0.0,
            "amount_return": 0.0,
            "payment_ids": [[0, 0, {
                "payment_method_id": self.credit_method.id,
                "amount": 10.0,
            }]],
        })
        update_payload = {
            "id": order.id,
            "state": "paid",
            "session_id": session.id,
            "partner_id": self.partner_a.id,
            "payment_ids": [[1, order.payment_ids.id, {
                "payment_method_id": self.other_cash_method.id,
                "amount": 10.0,
            }]],
        }
        self.env["pos.order"]._check_partner_credit_pos(
            update_payload, session, existing_order=order
        )

    def test_deleting_existing_credit_line_allows_order(self):
        session = self._session(self.other_pos)
        order = self.env["pos.order"].sudo().create({
            "session_id": session.id,
            "partner_id": self.partner_a.id,
            "lines": [],
            "amount_paid": 10.0,
            "amount_total": 10.0,
            "amount_tax": 0.0,
            "amount_return": 0.0,
            "payment_ids": [[0, 0, {
                "payment_method_id": self.credit_method.id,
                "amount": 10.0,
            }]],
        })
        update_payload = {
            "id": order.id,
            "state": "paid",
            "session_id": session.id,
            "partner_id": self.partner_a.id,
            "payment_ids": [[2, order.payment_ids.id, False]],
        }
        self.env["pos.order"]._check_partner_credit_pos(
            update_payload, session, existing_order=order
        )

    def _linked_invoice_order(self, session, method, invoice):
        order = self.env["pos.order"].sudo().create({
            "session_id": session.id,
            "partner_id": self.partner_a.id,
            "lines": [],
            "amount_paid": 1500.0,
            "amount_total": 1500.0,
            "amount_tax": 0.0,
            "amount_return": 0.0,
            "payment_ids": [Command.create({
                "payment_method_id": method.id,
                "amount": 1500.0,
            })],
        })
        order.write({"state": "paid", "account_move": invoice.id})
        return order

    def test_cash_pos_invoice_does_not_apply_customer_credit_limit(self):
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1500.0])
        self._linked_invoice_order(self._session(self.allowed_pos), self.cash_method, invoice)
        invoice.with_user(self.credit_cashier)._check_credit_limit()

    def test_credit_pos_invoice_still_checks_limit(self):
        invoice = self.init_invoice("out_invoice", partner=self.partner_a, amounts=[1500.0])
        self._linked_invoice_order(self._session(self.allowed_pos), self.credit_method, invoice)
        with self.assertRaisesRegex(UserError, "(?i)credit limit"):
            invoice.with_user(self.credit_cashier)._check_credit_limit()

    def test_preflight_checks_credit_before_creating_an_order(self):
        cashier = new_test_user(
            self.env, login="pos_credit_preflight_cashier",
            groups="point_of_sale.group_pos_user", company_id=self.company.id,
        )
        session = self._session(self.allowed_pos)
        orders = self.env["pos.order"].sudo().search_count([("session_id", "=", session.id)])
        result = self.env["pos.order"].with_user(cashier).check_customer_account_credit(
            session.id, self.partner_a.id, 1500.0, "new-unsaved-order"
        )
        self.assertFalse(result["allowed"])
        self.assertIn("credit limit", result["message"].lower())
        self.assertEqual(
            self.env["pos.order"].sudo().search_count([("session_id", "=", session.id)]), orders
        )

    def test_preflight_uses_credit_portion_for_split_payment(self):
        cashier = new_test_user(
            self.env, login="pos_credit_split_cashier",
            groups="point_of_sale.group_pos_user", company_id=self.company.id,
        )
        session = self._session(self.allowed_pos)
        check = self.env["pos.order"].with_user(cashier).check_customer_account_credit
        self.assertTrue(check(session.id, self.partner_a.id, 400.0)["allowed"])
        self.assertFalse(check(session.id, self.partner_a.id, 1500.0)["allowed"])

    def test_pos_limit_also_blocks_accounting_override_users(self):
        cashier = new_test_user(
            self.env, login="pos_credit_override_cashier",
            groups=("point_of_sale.group_pos_user,"
                    "flousflow_accounting.acc__group_credit_limit_override"),
            company_id=self.company.id,
        )
        session = self._session(self.allowed_pos)
        orders = self.env["pos.order"].with_user(cashier)
        self.assertTrue(cashier.has_group(
            "flousflow_accounting.acc__group_credit_limit_override"
        ))
        self.assertFalse(orders.check_customer_account_credit(
            session.id, self.partner_a.id, 1500.0
        )["allowed"])
        order = self._order_data(session, self.credit_method)
        order["payment_ids"][0][2]["amount"] = 1500.0
        with self.assertRaisesRegex(UserError, "(?i)credit limit"):
            orders._check_partner_credit_pos(order, session)
        orders._check_partner_credit_pos(
            self._order_data(session, self.cash_method), session
        )

    def test_dedicated_pos_override_permission(self):
        cashier = new_test_user(
            self.env, login="pos_credit_authorized_cashier",
            groups=("point_of_sale.group_pos_user,"
                    "flousflow_accounting.group_sales_customer_credit_limit_override"),
            company_id=self.company.id,
        )
        session = self._session(self.allowed_pos)
        orders = self.env["pos.order"].with_user(cashier)
        self.assertTrue(orders.check_customer_account_credit(
            session.id, self.partner_a.id, 1500.0
        )["allowed"])
        order = self._order_data(session, self.credit_method)
        order["payment_ids"][0][2]["amount"] = 1500.0
        self.assertIn("credit limit", orders._check_partner_credit_pos(order, session).lower())
        other_session = self._session(self.other_pos)
        with self.assertRaisesRegex(UserError, "not allowed"):
            orders._check_partner_credit_pos(
                self._order_data(other_session, self.credit_method), other_session
            )
