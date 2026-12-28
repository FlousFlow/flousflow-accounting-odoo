/** @odoo-module **/
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { ControlPanel } from "@web/search/control_panel/control_panel";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { getCurrency } from "@web/core/currency";
import { formatMonetary } from "@web/views/fields/formatters";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { deserializeDate } from "@web/core/l10n/dates";
import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
const { DateTime } = luxon;
export class PartnerLedger extends Component {
    static template = "flousflow_accounting.apr__PartnerLedger";
    static components = { ControlPanel, Dropdown, DropdownItem };
    props = useProps(standardActionServiceProps);
    setup() {
        this.env.config.setDisplayName(this.reportTitle);
        this.orm = useService("orm"); this.action = useService("action"); this.notification = useService("notification");
        const today = DateTime.now();
        const context = this.props.action.context || {};
        const initialPartnerIds = context.partner_ids || [];
        const initialPartnerTagIds = context.partner_tag_ids || [];
        this.state = proxy({ anchor: today.toISODate(), periodType: "fiscal_year", dateFrom: "", dateTo: "", customFrom: "", customTo: "", targetMove: "posted", accountScope: "trade", scale: "unit", search: "", partners: [], expandedIds: [], partnerIds: Array.isArray(initialPartnerIds) ? initialPartnerIds : [initialPartnerIds], partnerQuery: "", partnerOptions: [], selectedPartners: [], tags: [], partnerTagIds: Array.isArray(initialPartnerTagIds) ? initialPartnerTagIds : [initialPartnerTagIds], salesTeamId: 0, salesTeams: [], partnerFilterOpen: false, filtersOpen: false, settingsOpen: false, moveActionOpenFor: false, openItemsFor: false, openItemsData: {}, loading: true, companyName: "", currencyId: false, draftCount: 0, dismissedDraftWarning: false });
        onWillStart(async () => {
            try {
                const options = await this.orm.call(
                    "report.flousflow_accounting.apr__report_partnerledger", "get_partner_filter_options",
                    [this.state.partnerIds]
                );
                this.state.tags = options.tags;
                this.state.salesTeams = options.sales_teams || [];
                this.state.selectedPartners = options.partners;
            } catch (error) {
                this.notification.add(error.message || _t("Partner filters could not be loaded."), { type: "danger" });
            }
            await this.loadReport();
        });
    }
    get matchingHeading() { return _t("Matching Number"); }
    get draftWarning() {
        return _t("There are %s unposted Journal Entries prior to or included in this period.", this.state.draftCount);
    }
    formatMovement(value) { return value ? this.formatAmount(value) : ""; }
    get reportTitle() { return _t("Partner General Ledger"); }
    get journalHeading() { return _t("Journal"); }
    get currencyHeading() { return _t("Currency Amount"); }
    get totalHeading() { return _t("Total Partner Ledger"); }
    get reportDirection() {
        return document.body.classList.contains("o_rtl") || document.documentElement.dir === "rtl" ? "rtl" : "ltr";
    }
    get periodLabel() {
        const anchor = DateTime.fromISO(this.state.anchor);
        if (this.state.periodType === "custom") {
            return `${this.state.dateFrom || this.state.customFrom} – ${this.state.dateTo || this.state.customTo}`;
        }
        if (this.state.periodType === "month") {
            return anchor.toFormat("LLLL yyyy");
        }
        if (this.state.periodType === "quarter") {
            return `Q${anchor.quarter} ${anchor.year}`;
        }
        return this.state.dateTo ? DateTime.fromISO(this.state.dateTo).year : anchor.year;
    }
    get salesTeamLabel() {
        if (this.state.salesTeamId === -1) return _t("No Sales Team");
        return this.state.salesTeams.find(t => t.id === this.state.salesTeamId)?.name || _t("Sales Team");
    }
    get scopeLabel() {
        const scope = {trade: _t("Trade Partners"), receivable: _t("Receivable"), payable: _t("Payable")}[this.state.accountScope];
        return _t("Account: %s", scope);
    }
    get moveLabel() {
        return this.state.targetMove === "posted" ? _t("Posted Entries") : _t("All Entries");
    }
    get scaleLabel() {
        if (this.state.scale === "unit") {
            return _t("In %s", getCurrency(this.state.currencyId)?.symbol || "");
        }
        return {rounded: _t("Rounded"), thousand: _t("In thousands"), million: _t("In millions")}[this.state.scale];
    }
    async setPeriod(type) {
        if (type === "custom") {
            this.state.customFrom = this.state.dateFrom;
            this.state.customTo = this.state.dateTo;
        }
        this.state.periodType = type;
        await this.loadReport();
    }
    async changePeriod(direction) {
        if (this.state.periodType === "custom") {
            const from = DateTime.fromISO(this.state.customFrom);
            const to = DateTime.fromISO(this.state.customTo);
            const days = Math.round(to.diff(from, "days").days) + 1;
            this.state.customFrom = from.plus({days: direction * days}).toISODate();
            this.state.customTo = to.plus({days: direction * days}).toISODate();
        } else {
            const months = {month: 1, quarter: 3, fiscal_year: 12}[this.state.periodType];
            this.state.anchor = DateTime.fromISO(this.state.anchor).plus({months: direction * months}).toISODate();
        }
        await this.loadReport();
    }
    async setFilter(field, value) {
        this.state[field] = value;
        await this.loadReport();
    }
    setSearch(event) { this.state.search = event.target.value; }
    get visiblePartners() { const q = this.state.search.trim().toLocaleLowerCase(); return q ? this.state.partners.filter(p => p.name.toLocaleLowerCase().includes(q)) : this.state.partners; }
    get totals() { return this.visiblePartners.reduce((s,p)=>({debit:s.debit+p.debit,credit:s.credit+p.credit,balance:s.balance+p.balance}),{debit:0,credit:0,balance:0}); }
    async loadReport() {
        this.state.loading = true;
        try {
            const d = await this.orm.call("report.flousflow_accounting.apr__report_partnerledger","get_interactive_data",[],{period_type:this.state.periodType,period_anchor:this.state.anchor,custom_date_from:this.state.customFrom,custom_date_to:this.state.customTo,target_move:this.state.targetMove,account_scope:this.state.accountScope,partner_ids:this.state.partnerIds,partner_tag_ids:this.state.partnerTagIds,sales_team_id:this.state.salesTeamId});
            this.state.partners=d.partners; this.state.dateFrom=d.date_from; this.state.dateTo=d.date_to; this.state.companyName=d.company_name; this.state.currencyId=d.currency_id; this.state.companyIds=d.company_ids; this.state.expandedIds=[]; this.state.openItemsFor=false; this.state.openItemsData={}; this.state.draftCount=d.draft_count; this.state.dismissedDraftWarning=false;
        } catch(e) { this.notification.add(e.message||_t("The Partner Ledger could not be loaded."),{type:"danger"}); }
        finally { this.state.loading=false; }
    }
    async changeYear(n) { this.state.anchor=DateTime.fromISO(this.state.anchor).plus({years:n}).toISODate(); await this.loadReport(); }
    async toggleCustom() { if(this.state.periodType==="custom"){this.state.periodType="fiscal_year";await this.loadReport();}else{this.state.periodType="custom";this.state.customFrom=this.state.dateFrom;this.state.customTo=this.state.dateTo;} }
    async setDate(field,ev) { this.state[field]=ev.target.value; if(this.state.customFrom&&this.state.customTo&&this.state.customFrom<=this.state.customTo){this.state.periodType="custom";await this.loadReport();} }
    async searchInteractivePartners(event) {
        this.state.partnerQuery = event.target.value;
        if (this.state.partnerQuery.trim().length < 2) {
            this.state.partnerOptions = [];
            return;
        }
        this.state.partnerOptions = await this.orm.call(
            "report.flousflow_accounting.apr__report_partnerledger", "search_interactive_partners",
            [this.state.partnerQuery]
        );
    }
    async addPartner(partner) {
        if (!this.state.partnerIds.includes(partner.id)) {
            this.state.partnerIds = [...this.state.partnerIds, partner.id];
            this.state.selectedPartners = [...this.state.selectedPartners, partner];
            await this.loadReport();
        }
        this.state.partnerQuery = "";
        this.state.partnerOptions = [];
    }
    async removePartner(partnerId) {
        this.state.partnerIds = this.state.partnerIds.filter((id) => id !== partnerId);
        this.state.selectedPartners = this.state.selectedPartners.filter((partner) => partner.id !== partnerId);
        await this.loadReport();
    }
    async togglePartnerTag(tagId) {
        const selected = new Set(this.state.partnerTagIds);
        selected.has(tagId) ? selected.delete(tagId) : selected.add(tagId);
        this.state.partnerTagIds = [...selected];
        await this.loadReport();
    }
    async togglePartner(p) {
        if(this.state.expandedIds.includes(p.id)){this.state.expandedIds=this.state.expandedIds.filter(id=>id!==p.id);return;}
        this.state.expandedIds=[...this.state.expandedIds,p.id];
        if(!p.lines.length){try{p.lines=await this.orm.call("report.flousflow_accounting.apr__report_partnerledger","get_interactive_partner_lines",[p.id,this.state.dateFrom,this.state.dateTo,this.state.targetMove,this.state.accountScope,this.state.salesTeamId]);}catch(e){this.notification.add(e.message||_t("Partner entries could not be loaded."),{type:"danger"});}}
    }
    async toggleOpenItems(partner) {
        if (this.state.openItemsFor === partner.id) {
            this.state.openItemsFor = false;
            return;
        }
        this.state.openItemsFor = partner.id;
        delete this.state.openItemsData[partner.id];
        const scopes = this.state.accountScope === "trade" ? ["receivable", "payable"] : [this.state.accountScope];
        try {
            const result = await this.orm.call(
                "report.flousflow_accounting.apr__report_partnerledger", "get_statement_open_items",
                [[partner.id], this.state.dateTo, scopes]
            );
            this.state.openItemsData[partner.id] = result[partner.id] || [];
        } catch (error) {
            this.notification.add(error.message || _t("Open items could not be loaded."), {type: "danger"});
            if (this.state.openItemsFor === partner.id) this.state.openItemsFor = false;
        }
    }
    formatOpenAmount(value, currencyId) {
        return formatMonetary(value, {currencyId});
    }
    get ageingLabels() {
        return [_t("Not Due"), _t("1-30 Days"), _t("31-60 Days"), _t("61-90 Days"), _t("Over 90 Days")];
    }
    formatAmount(v){const s={unit:[1,[69,2],""],rounded:[1,[69,0],""],thousand:[1000,[69,2],"k"],million:[1000000,[69,2],"M"]}[this.state.scale];return `${formatMonetary(v/s[0],{currencyId:this.state.currencyId,digits:s[1]})}${s[2]}`;}
    formatForeignAmount(line){if(!line.currency_id||line.currency_id===this.state.currencyId)return "";const s={unit:[1,[69,2],""],rounded:[1,[69,0],""],thousand:[1000,[69,2],"k"],million:[1000000,[69,2],"M"]}[this.state.scale];return formatMonetary(line.amount_currency/s[0],{currencyId:line.currency_id,digits:s[1]});}
    formatDate(v){return v?deserializeDate(v).toLocaleString(DateTime.DATE_SHORT):"";}
    async openPartner(id){return this.action.doAction({type:"ir.actions.act_window",res_model:"res.partner",res_id:id,views:[[false,"form"]],target:"current"});}
    async openMove(moveId){this.state.moveActionOpenFor=false;return this.action.doAction({type:"ir.actions.act_window",res_model:"account.move",res_id:moveId,views:[[false,"form"]],target:"current"});}
    toggleMoveAction(lineId){this.state.moveActionOpenFor=this.state.moveActionOpenFor===lineId?false:lineId;}
    async openPartnerItems(id) {
        const action = await this.action.loadAction("account.action_account_moves_all");
        const accountTypes = this.state.accountScope === "payable"
            ? ["liability_payable"]
            : this.state.accountScope === "receivable"
                ? ["asset_receivable"]
                : ["asset_receivable", "liability_payable"];
        action.domain = [
            ...(action.domain || []),
            ["company_id", "in", this.state.companyIds],
            ["account_id.account_type", "in", accountTypes],
            ["partner_id.commercial_partner_id", "=", id],
            ["date", ">=", this.state.dateFrom],
            ["date", "<=", this.state.dateTo],
        ];
        const context = { ...(action.context || {}) };
        if (this.state.targetMove === "all") {
            delete context.search_default_posted;
        } else {
            context.search_default_posted = 1;
        }
        action.context = context;
        return this.action.doAction(action);
    }
    async openDraftMoves(){const a=await this.action.loadAction("account.action_account_moves_all");a.domain=[...(a.domain||[]),["company_id","in",this.state.companyIds],["date","<=",this.state.dateTo],["state","=","draft"]];a.context={...a.context,search_default_posted:false};return this.action.doAction(a);}
    async printReport(){if(!this.visiblePartners.length){this.notification.add(_t("There are no partners to print for the selected filters."),{type:"warning"});return;}const a=await this.action.loadAction("flousflow_accounting.apr__action_account_partner_ledger_menu");a.context={...a.context,ff_statement_scale:this.state.scale,default_date_from:this.state.dateFrom,default_date_to:this.state.dateTo,default_target_move:this.state.targetMove,default_result_selection:this.state.accountScope==="payable"?"supplier":this.state.accountScope==="receivable"?"customer":"customer_supplier",default_partner_ids:this.visiblePartners.map(p=>p.id),default_reconciled:true,default_amount_currency:true};return this.action.doAction(a);}
    exportXlsx(){if(!this.visiblePartners.length){this.notification.add(_t("There are no partners to export for the selected filters."),{type:"warning"});return;}const params=new URLSearchParams({period_type:"custom",period_anchor:this.state.anchor,custom_date_from:this.state.dateFrom,custom_date_to:this.state.dateTo,target_move:this.state.targetMove,account_scope:this.state.accountScope,partner_ids:this.state.partnerIds.join(","),partner_tag_ids:this.state.partnerTagIds.join(","),sales_team_id:this.state.salesTeamId,search:this.state.search,expanded_ids:this.state.expandedIds.filter(id=>this.visiblePartners.some(p=>p.id===id)).join(","),scale:this.state.scale});this.state.settingsOpen=false;return this.action.doAction({type:"ir.actions.act_url",url:`/accounting_pdf_reports/partner_ledger/export?${params.toString()}`,target:"download"});}
}
registry.category("actions").add("flousflow_accounting.apr__partner_ledger",PartnerLedger);
