/** @odoo-module */

import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { ControlButtons } from "@point_of_sale/app/screens/product_screen/control_buttons/control_buttons";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";

patch(PosStore.prototype, {
    async validateOrderFast(method) {
        const order = this.getOrder();
        if (method?.type === "pay_later" && !await this.ffCheckCustomerAccountCredit(
            order, this.ffCustomerAccountAmount(order, true)
        )) {
            return false;
        }
        return super.validateOrderFast(...arguments);
    },

    async ffCheckCustomerAccountCredit(order, amount) {
        if (order.isRefund || amount <= 0 || this.currency.isZero(amount)) {
            return true;
        }
        const partner = order.getPartner();
        if (!partner) {
            this.dialog.add(AlertDialog, {
                title: _t("Customer required"),
                body: _t("Select a customer before using Customer Account."),
            });
            return false;
        }
        let result;
        try {
            result = await this.data.call("pos.order", "check_customer_account_credit", [
                this.session.id, partner.id, amount, order.uuid,
            ]);
        } catch {
            this.dialog.add(AlertDialog, {
                title: _t("Credit check unavailable"),
                body: _t("Connect to the server to verify Customer Account credit before continuing."),
            });
            return false;
        }
        if (!result.allowed) {
            this.dialog.add(AlertDialog, {
                title: _t("Customer credit limit"),
                body: result.message,
            });
            return false;
        }
        return true;
    },

    ffCustomerAccountAmount(order, includeRemaining = false) {
        const credit = order.payment_ids
            .filter((line) => line.payment_method_id.type === "pay_later")
            .reduce((sum, line) => sum + Math.max(0, line.amount), 0);
        return credit + (includeRemaining ? Math.max(0, order.remainingDue) : 0);
    },
});

patch(ControlButtons.prototype, {
    setup() {
        super.setup(...arguments);
        // The optional Fast Entry addon offers a payment picker on the product screen.
        // Wrap its handler at component setup so addon asset order does not matter.
        if (typeof this.ffSelectPaymentMethod === "function") {
            const selectMethod = this.ffSelectPaymentMethod.bind(this);
            this.ffSelectPaymentMethod = async (methodId) => {
                const attempt = (this.ffCreditSelectionAttempt || 0) + 1;
                this.ffCreditSelectionAttempt = attempt;
                const order = this.currentOrder;
                const method = this.pos.config.paymentMethods.find((item) => item.id === Number(methodId));
                if (method?.type === "pay_later" && order) {
                    const allowed = await this.pos.ffCheckCustomerAccountCredit(
                        order, this.pos.ffCustomerAccountAmount(order, true)
                    );
                    if (attempt !== this.ffCreditSelectionAttempt || this.currentOrder !== order) {
                        return;
                    }
                    if (!allowed) {
                        this.ffClosePaymentMenu?.(true);
                        return;
                    }
                }
                return selectMethod(methodId);
            };
        }
    },
});

patch(PaymentScreen.prototype, {
    async addNewPaymentLine(method, args = {}) {
        if (method.type === "pay_later" && !await this.pos.ffCheckCustomerAccountCredit(
            this.currentOrder, this.pos.ffCustomerAccountAmount(this.currentOrder, true)
        )) {
            return false;
        }
        return super.addNewPaymentLine(method, args);
    },
});

patch(OrderPaymentValidation.prototype, {
    async askBeforeValidation() {
        if (!await super.askBeforeValidation(...arguments)) {
            return false;
        }
        const amount = this.pos.ffCustomerAccountAmount(this.order);
        return this.pos.ffCheckCustomerAccountCredit(this.order, amount);
    },
});
