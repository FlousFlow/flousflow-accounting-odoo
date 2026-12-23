/** @odoo-module **/
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formatMonetary } from "@web/views/fields/formatters";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { deserializeDate, formatDate } from "@web/core/l10n/dates";
import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
const { DateTime } = luxon;

export class OpenItemsReport extends Component {
    static template = "flousflow_accounting.apr__OpenItemsReport";
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.labels = {
            title: _t("Open Items"), print: _t("Print"), send: _t("Send"),
            reminder: _t("No Reminder"), invoiceDate: _t("Invoice Date"), dueDate: _t("Due Date"),
            amount: _t("Original Amount"), settled: _t("Settled"), amountCurrency: _t("Amount Currency"),
            residual: _t("Residual"), residualCurrency: _t("Residual Currency"),
            partner: _t("Partner"), journalItems: _t("Journal Items"), sendReminder: _t("Send Reminder"),
            trade: _t("Trade Partners"), receivable: _t("Receivable"), payable: _t("Payable"),
            posted: _t("Posted Entries"), all: _t("All Entries"), search: _t("Search partners"),
            empty: _t("No data found"), loading: _t("Loading…"),
            unit: _t("In .$"), rounded: _t("In $"), thousand: _t("In k$"), million: _t("In M$"),
        };
        const context = this.props.action.context || {};
        this.state = proxy({
            dateFrom: DateTime.local().toISODate(),
            resultSelection: context.default_result_selection || "trade",
            targetMove: "posted",
            scale: "unit",
            partnerQuery: "",
            partnerOptions: [],
            partnerIds: context.default_partner_ids || [],
            selectedPartners: [],
            rows: [],
            totals: { amount: 0, residual: 0 },
            currencyId: false,
            canEditReminder: false,
            canSendReminder: false,
            settingsOpen: false,
            unpostedCount: 0,
            expandedIds: [],
            loading: true,
        });
        this.initialLoad = true;
        onWillStart(() => this.loadReport());
    }

    async loadReport() {
        this.state.loading = true;
        try {
            const data = await this.orm.call(
                "report.flousflow_accounting.apr__report_agedpartnerbalance",
                "get_open_items_data", [], {
                    date_from: this.state.dateFrom,
                    result_selection: this.state.resultSelection,
                    target_move: this.state.targetMove,
                    partner_ids: this.state.partnerIds,
                }
            );
            this.state.rows = data.rows;
            this.state.totals = data.totals;
            this.state.currencyId = data.currency_id;
            this.state.canEditReminder = data.can_edit_reminder;
            this.state.canSendReminder = data.can_send_reminder;
            this.state.unpostedCount = data.unposted_count;
            this.state.selectedPartners = data.selected_partners;
            const visibleIds = data.rows.map((row) => row.partner_id);
            this.state.expandedIds = this.initialLoad
                ? this.state.partnerIds.filter((id) => visibleIds.includes(id))
                : this.state.expandedIds.filter((id) => visibleIds.includes(id));
            this.initialLoad = false;
        } catch (error) {
            this.notification.add(error.message || _t("Open Items could not be loaded."), { type: "danger" });
        } finally {
            this.state.loading = false;
        }
    }

    async onFilterChange(field, event) {
        this.state[field] = event.target.value;
        await this.loadReport();
    }

    async searchPartners(event) {
        this.state.partnerQuery = event.target.value;
        if (this.state.partnerQuery.trim().length < 2) {
            this.state.partnerOptions = [];
            return;
        }
        this.state.partnerOptions = await this.orm.call(
            "report.flousflow_accounting.apr__report_agedpartnerbalance",
            "search_open_items_partners", [], {
                query: this.state.partnerQuery,
                result_selection: this.state.resultSelection,
            }
        );
    }

    async addPartner(partner) {
        if (!this.state.partnerIds.includes(partner.id)) {
            this.state.partnerIds = [...this.state.partnerIds, partner.id];
            this.state.partnerQuery = "";
            this.state.partnerOptions = [];
            this.state.expandedIds = [...this.state.expandedIds, partner.id];
            await this.loadReport();
        }
    }

    async removePartner(id) {
        this.state.partnerIds = this.state.partnerIds.filter((partnerId) => partnerId !== id);
        await this.loadReport();
    }

    togglePartner(row) {
        this.state.expandedIds = this.state.expandedIds.includes(row.partner_id)
            ? this.state.expandedIds.filter((id) => id !== row.partner_id)
            : [...this.state.expandedIds, row.partner_id];
    }

    async openPartner(partnerId) {
        const action = await this.orm.call(
            "report.flousflow_accounting.apr__report_agedpartnerbalance",
            "get_open_items_partner_action", [partnerId]
        );
        return this.action.doAction(action);
    }

    async openJournalItems(row) {
        const action = await this.orm.call(
            "report.flousflow_accounting.apr__report_agedpartnerbalance",
            "get_open_items_journal_action", [row.lines.flatMap((line) => line.line_ids)]
        );
        return this.action.doAction(action);
    }

    async sendReminder(row) {
        try {
            const action = await this.orm.call(
                "report.flousflow_accounting.apr__report_agedpartnerbalance",
                "get_open_items_reminder_action", [row.partner_id]
            );
            return this.action.doAction(action);
        } catch (error) {
            this.notification.add(error.message || _t("The reminder could not be opened."), { type: "danger" });
        }
    }

    async toggleNoReminder(line, event) {
        const value = event.target.checked;
        try {
            await this.orm.call(
                "report.flousflow_accounting.apr__report_agedpartnerbalance",
                "set_open_items_no_reminder", [line.line_ids, value]
            );
            line.no_reminder = value;
        } catch (error) {
            event.target.checked = !value;
            this.notification.add(error.message || _t("The reminder setting could not be updated."), { type: "danger" });
        }
    }

    async openMove(line) {
        return this.action.doAction({
            type: "ir.actions.act_window", res_model: "account.move",
            res_id: line.move_id, views: [[false, "form"]], target: "current",
        });
    }

    formatAmount(value, currencyId = this.state.currencyId) {
        const scales = {
            unit: { divisor: 1, digits: [69, 2], suffix: "" },
            rounded: { divisor: 1, digits: [69, 0], suffix: "" },
            thousand: { divisor: 1000, digits: [69, 2], suffix: "k" },
            million: { divisor: 1000000, digits: [69, 2], suffix: "M" },
        };
        const scale = scales[this.state.scale];
        return `${formatMonetary((value || 0) / scale.divisor, {
            currencyId, digits: scale.digits,
        })}${scale.suffix}`;
    }

    formatForeign(record, field) {
        return record.currency_id && record.currency_id !== this.state.currencyId
            ? this.formatAmount(record[field], record.currency_id) : "";
    }

    formatDate(value) {
        return value ? formatDate(deserializeDate(value)) : "";
    }

    unpostedMessage() {
        return _t("There are %s unposted Journal Entries prior to or included in this period.", this.state.unpostedCount);
    }

    async printReport() {
        try {
            const action = await this.orm.call(
                "report.flousflow_accounting.apr__report_agedpartnerbalance",
                "print_open_items", [], {
                    date_from: this.state.dateFrom,
                    result_selection: this.state.resultSelection,
                    target_move: this.state.targetMove,
                    partner_ids: this.state.partnerIds,
                }
            );
            return this.action.doAction(action);
        } catch (error) {
            this.notification.add(error.message || _t("Open Items could not be printed."), { type: "danger" });
        }
    }

    exportXlsx() {
        const params = new URLSearchParams({
            date_from: this.state.dateFrom,
            result_selection: this.state.resultSelection,
            target_move: this.state.targetMove,
            partner_ids: this.state.partnerIds.join(","),
            scale: this.state.scale,
        });
        this.state.settingsOpen = false;
        return this.action.doAction({
            type: "ir.actions.act_url",
            url: `/accounting_pdf_reports/open_items/export?${params.toString()}`,
            target: "download",
        });
    }
}

registry.category("actions").add("flousflow_accounting.apr__open_items", OpenItemsReport);
