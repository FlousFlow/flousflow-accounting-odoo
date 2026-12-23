/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formatFloat } from "@web/views/fields/formatters";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { Component, onWillStart, onMounted, onWillUnmount, proxy, useProps } from "@odoo/owl";

const { DateTime } = luxon;
const DIVISORS = { unit: 1, rounded: 1, thousand: 1000, million: 1000000 };

export class TrialBalance extends Component {
    static template = "flousflow_accounting.apr__TrialBalance";
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.requestSequence = 0;
        this.state = proxy({
            periodType: "month", periodAnchor: DateTime.now().toISODate(),
            dateFrom: "", dateTo: "", customDateFrom: "", customDateTo: "", customDateError: "",
            search: "", targetMove: "posted", cashBasis: false, displayAccount: "movement",
            comparisonMode: "none", comparisonCount: 1, comparisonFrom: "", comparisonTo: "",
            draftComparisonMode: "none", draftComparisonCount: 1, draftComparisonFrom: "", draftComparisonTo: "",
            editingCustomPeriod: false,
            scale: "unit", journals: [], journalIds: false, menu: "", loading: true,
            lines: [], periods: [], draftCount: 0, dismissedDraftWarning: false,
            companyId: false, companyName: "", currencyId: false, rtl: false, accountMenu: null,
            openingFiscalStart: "", closingFiscalStart: "",
        });
        this.closeAccountMenu = () => { this.state.accountMenu = null; };
        this.onOutsideClick = (event) => {
            if (!event.target.closest(".ff_tb_dropdown")) this.state.menu = "";
            if (!event.target.closest(".ff_tb_account_menu, .ff_tb_account_toggle")) this.state.accountMenu = null;
        };
        this.onKeyDown = (event) => {
            if (event.key === "Escape") {
                this.state.menu = "";
                this.state.accountMenu = null;
            }
        };
        onMounted(() => {
            window.addEventListener("click", this.onOutsideClick);
            window.addEventListener("keydown", this.onKeyDown);
            window.addEventListener("scroll", this.closeAccountMenu, true);
            window.addEventListener("resize", this.closeAccountMenu);
        });
        onWillUnmount(() => {
            window.removeEventListener("click", this.onOutsideClick);
            window.removeEventListener("keydown", this.onKeyDown);
            window.removeEventListener("scroll", this.closeAccountMenu, true);
            window.removeEventListener("resize", this.closeAccountMenu);
        });
        onWillStart(() => this.loadReport());
    }

    get options() {
        return {
            period_type: this.state.periodType, period_anchor: this.state.periodAnchor,
            custom_date_from: this.state.dateFrom || this.state.customDateFrom,
            custom_date_to: this.state.dateTo || this.state.customDateTo,
            target_move: this.state.targetMove, journal_ids: this.state.journalIds,
            display_account: this.state.displayAccount, cash_basis: this.state.cashBasis,
            comparison: this.state.comparisonMode !== "none",
            comparison_mode: this.state.comparisonMode, comparison_count: this.state.comparisonCount,
            comparison_from: this.state.comparisonFrom, comparison_to: this.state.comparisonTo,
        };
    }

    get periodLabel() {
        if (this.state.periodType === "custom") return `${this.state.dateFrom} – ${this.state.dateTo}`;
        return this.getPeriodOptionLabel(this.state.periodType);
    }

    getPeriodOptionLabel(type) {
        const anchor = DateTime.fromISO(this.state.periodAnchor);
        if (type === "month") return anchor.toFormat("LLLL yyyy");
        if (type === "quarter") return `Q${anchor.quarter} ${anchor.year}`;
        return String(anchor.year);
    }

    get comparisonLabel() {
        return { none: _t("Comparison"), previous: _t("Previous Period"),
            year: _t("Same Period Last Year"), custom: _t("Custom Dates") }[this.state.comparisonMode];
    }

    get visibleLines() {
        const query = this.state.search.trim().toLocaleLowerCase();
        return query ? this.state.lines.filter((line) =>
            `${line.code} ${line.name}`.toLocaleLowerCase().includes(query)
        ) : this.state.lines;
    }

    get visibleTotals() {
        const totals = { opening: 0, closing: 0,
            periods: this.state.periods.map(() => ({ debit: 0, credit: 0 })) };
        for (const line of this.visibleLines) {
            totals.opening += line.report_opening_balance;
            totals.closing += line.balance;
            line.period_values.forEach((period, index) => {
                totals.periods[index].debit += period.debit;
                totals.periods[index].credit += period.credit;
            });
        }
        return totals;
    }

    async loadReport() {
        const sequence = ++this.requestSequence;
        try {
            const data = await this.orm.call(
                "report.flousflow_accounting.apr__report_trialbalance", "get_interactive_data",
                [this.options.period_type, this.options.period_anchor, this.options.custom_date_from,
                    this.options.custom_date_to, this.options.target_move, this.options.journal_ids,
                    this.options.display_account, this.options.comparison, this.options.cash_basis,
                    this.options.comparison_mode, this.options.comparison_count,
                    this.options.comparison_from, this.options.comparison_to]
            );
            if (sequence !== this.requestSequence) return;
            Object.assign(this.state, {
                lines: data.lines, periods: data.periods, dateFrom: data.date_from, dateTo: data.date_to,
                journals: data.journals, draftCount: data.draft_count, companyId: data.company_id,
                currencyId: data.currency_id, rtl: data.rtl, companyName: data.company_name, dismissedDraftWarning: false,
                openingFiscalStart: data.opening_fiscal_start, closingFiscalStart: data.closing_fiscal_start,
            });
            if (this.state.journalIds === false) this.state.journalIds = data.journal_ids;
            if (this.state.periodType !== "custom") {
                this.state.customDateFrom = data.date_from;
                this.state.customDateTo = data.date_to;
            }
        } catch (error) {
            if (sequence !== this.requestSequence) return;
            this.notification.add(error.message || _t("The Trial Balance could not be loaded."), {
                type: "danger", sticky: true,
            });
            this.state.lines = [];
            this.state.periods = [];
        } finally {
            if (sequence === this.requestSequence) this.state.loading = false;
        }
    }

    toggleMenu(menu) {
        this.state.menu = this.state.menu === menu ? "" : menu;
        if (this.state.menu === "comparison") {
            this.state.draftComparisonMode = this.state.comparisonMode;
            this.state.draftComparisonCount = this.state.comparisonCount;
            this.state.draftComparisonFrom = this.state.comparisonFrom;
            this.state.draftComparisonTo = this.state.comparisonTo;
        }
        if (this.state.menu === "period") {
            this.state.editingCustomPeriod = this.state.periodType === "custom";
            this.state.customDateFrom = this.state.dateFrom;
            this.state.customDateTo = this.state.dateTo;
        }
    }

    async setPeriodType(type) {
        this.state.editingCustomPeriod = type === "custom";
        if (type === "custom") return;
        this.state.periodType = type;
        this.state.menu = "";
        await this.loadReport();
    }

    async navigatePeriod(type, offset) {
        const unit = { month: "months", quarter: "quarters", fiscal_year: "years" }[type];
        this.state.periodType = type;
        this.state.periodAnchor = DateTime.fromISO(this.state.periodAnchor).plus({ [unit]: offset }).toISODate();
        await this.loadReport();
    }

    async applyCustomDates() {
        const from = DateTime.fromISO(this.state.customDateFrom);
        const to = DateTime.fromISO(this.state.customDateTo);
        if (!from.isValid || !to.isValid || from > to) {
            this.state.customDateError = _t("Enter a valid date range.");
            return;
        }
        this.state.customDateError = "";
        this.state.periodType = "custom";
        this.state.periodAnchor = from.toISODate();
        this.state.dateFrom = from.toISODate();
        this.state.dateTo = to.toISODate();
        this.state.menu = "";
        await this.loadReport();
    }

    async setComparison(mode) {
        this.state.draftComparisonMode = mode;
        if (mode === "custom") {
            const start = DateTime.fromISO(this.state.dateFrom);
            this.state.draftComparisonFrom ||= start.minus({ months: 1 }).startOf("month").toISODate();
            this.state.draftComparisonTo ||= start.minus({ days: 1 }).toISODate();
            return;
        }
        if (mode === "none") {
            this.state.comparisonMode = "none";
            this.state.menu = "";
            await this.loadReport();
        }
    }

    async applyComparison() {
        const from = DateTime.fromISO(this.state.draftComparisonFrom);
        const to = DateTime.fromISO(this.state.draftComparisonTo);
        const count = Number(this.state.draftComparisonCount);
        if ((this.state.draftComparisonMode === "custom" && (!from.isValid || !to.isValid || from > to)) ||
            !Number.isInteger(count) || count < 1 || count > 12) {
            this.notification.add(_t("Enter a valid comparison range or period count."), { type: "warning" });
            return;
        }
        this.state.comparisonMode = this.state.draftComparisonMode;
        this.state.comparisonCount = count;
        this.state.comparisonFrom = this.state.draftComparisonFrom;
        this.state.comparisonTo = this.state.draftComparisonTo;
        this.state.menu = "";
        await this.loadReport();
    }

    async onJournalChange(event) {
        this.state.journalIds = Array.from(event.target.selectedOptions, (option) => Number(option.value));
        await this.loadReport();
    }

    amountClass(value) {
        return "text-end ff_tb_amount " + (value < 0 ? "text-danger" : !value ? "text-muted" : "");
    }

    formatAmount(value) {
        return formatFloat((value || 0) / DIVISORS[this.state.scale], {
            digits: [16, this.state.scale === "rounded" ? 0 : 2],
        });
    }

    toggleAccountMenu(event, id) {
        if (this.state.accountMenu?.id === id) {
            this.state.accountMenu = null;
            return;
        }
        const rect = event.currentTarget.getBoundingClientRect();
        const width = 200;
        const height = 80;
        const x = Math.max(8, Math.min(rect.left, window.innerWidth - width - 8));
        const y = rect.bottom + height + 8 <= window.innerHeight ? rect.bottom : Math.max(8, rect.top - height);
        this.state.menu = "";
        this.state.accountMenu = { id, x, y };
    }

    get accountMenuStyle() {
        const menu = this.state.accountMenu;
        return menu ? `left:${menu.x}px; top:${menu.y}px;` : "";
    }

    async openAccountItems() {
        const id = this.state.accountMenu?.id;
        this.state.accountMenu = null;
        if (id) return this.openLineDetails(id, this.state.dateFrom, this.state.dateTo);
    }

    async openGeneralLedger() {
        const id = this.state.accountMenu?.id;
        this.state.accountMenu = null;
        if (!id) return;
        const action = await this.action.loadAction("flousflow_accounting.apr__action_interactive_general_ledger");
        action.context = { ...action.context, tb_account_ids: [id], tb_date_from: this.state.dateFrom,
            tb_date_to: this.state.dateTo, tb_target_move: this.state.targetMove, tb_cash_basis: this.state.cashBasis };
        return this.action.doAction(action);
    }

    async openLineDetails(accountId, dateFrom, dateTo) {
        const action = await this.action.loadAction("account.action_account_moves_all");
        action.domain = [...(action.domain || []), ["account_id", "=", accountId],
            ["company_id", "child_of", this.state.companyId], ["date", "<=", dateTo]];
        if (dateFrom) action.domain.push(["date", ">=", dateFrom]);
        if (Array.isArray(this.state.journalIds)) action.domain.push(["journal_id", "in", this.state.journalIds]);
        action.domain.push(["parent_state", this.state.targetMove === "posted" ? "=" : "in",
            this.state.targetMove === "posted" ? "posted" : ["draft", "posted"]]);
        return this.action.doAction(action);
    }

    openOpeningBalance(accountId) {
        const cutoff = this.state.periods.reduce((min, period) => period.date_from < min ? period.date_from : min,
            this.state.dateFrom);
        const line = this.state.lines.find((item) => item.account_id === accountId);
        const start = line?.include_initial_balance ? false : this.state.openingFiscalStart;
        return this.openLineDetails(accountId, start, DateTime.fromISO(cutoff).minus({ days: 1 }).toISODate());
    }

    openAccountBalance(accountId) {
        const line = this.state.lines.find((item) => item.account_id === accountId);
        return this.openLineDetails(accountId, line?.include_initial_balance ? false : this.state.closingFiscalStart,
            this.state.dateTo);
    }

    exportXlsx() {
        const params = new URLSearchParams({
            options: JSON.stringify(this.options), search: this.state.search, scale: this.state.scale,
        });
        const link = document.createElement("a");
        link.href = `/accounting_pdf_reports/trial_balance/export?${params.toString()}`;
        link.download = `trial-balance-${this.state.dateFrom}-to-${this.state.dateTo}.xlsx`;
        document.body.appendChild(link);
        link.click();
        link.remove();
    }

    async printReport() {
        const action = await this.action.loadAction("flousflow_accounting.apr__action_account_balance_menu");
        action.context = { ...action.context, default_date_from: this.state.dateFrom,
            default_date_to: this.state.dateTo, default_target_move: this.state.targetMove,
            default_journal_ids: this.state.journalIds, default_display_account: this.state.displayAccount,
            default_cash_basis: this.state.cashBasis };
        return this.action.doAction(action);
    }
}

registry.category("actions").add("flousflow_accounting.apr__trial_balance", TrialBalance);
