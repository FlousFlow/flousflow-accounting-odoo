import json
from io import BytesIO

import xlsxwriter
from odoo.http import Controller, request, route
from odoo.http.stream import content_disposition
from werkzeug.exceptions import BadRequest


def build_trial_balance_xlsx(data, search="", scale="unit"):
    scales = {"unit": (1, "#,##0.00;[Red](#,##0.00)"),
              "rounded": (1, "#,##0;[Red](#,##0)"),
              "thousand": (1000, "#,##0.00;[Red](#,##0.00)"),
              "million": (1000000, "#,##0.00;[Red](#,##0.00)")}
    divisor, number_format = scales[scale]
    query = search.strip().casefold()
    lines = [line for line in data["lines"]
             if not query or query in (line["code"] + " " + line["name"]).casefold()]
    output = BytesIO()
    book = xlsxwriter.Workbook(output, {"in_memory": True})
    sheet = book.add_worksheet("Trial Balance")
    if data.get("rtl"):
        sheet.right_to_left()
    labels = data.get("labels", {})
    def label(key, fallback):
        return labels.get(key, fallback)
    title = book.add_format({"bold": True, "font_size": 14})
    header = book.add_format({"bold": True, "bg_color": "#DCE3EB", "border": 1, "text_wrap": True})
    amount = book.add_format({"num_format": number_format})
    total = book.add_format({"num_format": number_format, "bold": True, "top": 2})
    total_label = book.add_format({"bold": True, "top": 2})
    sheet.write_string(0, 0, label("title", "Trial Balance"), title)
    sheet.write_string(1, 0, data["company_name"])
    sheet.write_string(2, 0, f'{data["date_from"]} – {data["date_to"]} | {data["currency_name"]} | {scale}')
    periods = data["periods"]
    last = 2 + len(periods) * 2
    sheet.write_string(4, 0, label("account", "Account"), header)
    sheet.write_string(4, 1, label("opening", "Opening Balance"), header)
    for index, period in enumerate(periods):
        column = 2 + index * 2
        sheet.merge_range(4, column, 4, column + 1, period["label"], header)
        sheet.write_string(5, column, label("debit", "Debit"), header)
        sheet.write_string(5, column + 1, label("credit", "Credit"), header)
    sheet.write_string(4, last, label("ending", "Ending Balance"), header)
    sheet.write_string(5, 1, label("balance", "Balance"), header)
    sheet.write_string(5, last, label("balance", "Balance"), header)
    sheet.set_column(0, 0, 48)
    sheet.set_column(1, last, 18)
    sheet.freeze_panes(6, 1)
    sheet.set_landscape()
    sheet.fit_to_pages(1, 0)
    sheet.repeat_rows(4, 5)
    sheet.print_area(0, 0, 6 + len(lines), last)
    sums = [0.0] * (last + 1)
    for row, line in enumerate(lines, 6):
        sheet.write_string(row, 0, f'{line["code"]} {line["name"]}')
        values = [line["report_opening_balance"]]
        for period in line["period_values"]:
            values.extend((period["debit"], period["credit"]))
        values.append(line["balance"])
        for col, value in enumerate(values, 1):
            sheet.write_number(row, col, value / divisor, amount)
            sums[col] += value
    row = 6 + len(lines)
    sheet.write_string(row, 0, label("total", "Total"), total_label)
    for col in range(1, last + 1):
        sheet.write_number(row, col, sums[col] / divisor, total)
    book.close()
    return output.getvalue()


class TrialBalanceExportController(Controller):
    @route("/accounting_pdf_reports/trial_balance/export", type="http", auth="user")
    def export_trial_balance(self, options="{}", search="", scale="unit", **kwargs):
        if scale not in ("unit", "rounded", "thousand", "million") or len(options) > 10000:
            raise BadRequest()
        try:
            values = json.loads(options)
        except (ValueError, TypeError):
            raise BadRequest() from None
        allowed = {"period_type", "period_anchor", "custom_date_from", "custom_date_to",
                   "target_move", "journal_ids", "display_account", "comparison", "cash_basis",
                   "comparison_mode", "comparison_count", "comparison_from", "comparison_to"}
        if not isinstance(values, dict) or set(values) - allowed:
            raise BadRequest()
        data = request.env["report.flousflow_accounting.apr__report_trialbalance"].get_interactive_data(**values)
        body = build_trial_balance_xlsx(data, search=search, scale=scale)
        filename = f'trial-balance-{data["date_from"]}-to-{data["date_to"]}.xlsx'
        return request.make_response(body, [
            ("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            ("Content-Disposition", content_disposition(filename)),
        ])
