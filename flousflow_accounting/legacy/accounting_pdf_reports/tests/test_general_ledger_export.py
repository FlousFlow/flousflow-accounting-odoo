from io import BytesIO
from zipfile import ZipFile

from odoo.tests import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestGeneralLedgerExport(HttpCase):

    def test_csv_and_xlsx_exports(self):
        self.authenticate("admin", "admin")
        base_url = "/accounting_pdf_reports/general_ledger/export"
        common_params = "date_from=2025-02-01&date_to=2025-02-28&target_move=posted&cash_basis=0&scale=unit"

        csv_response = self.url_open(f"{base_url}?export_format=csv&{common_params}")
        self.assertEqual(csv_response.status_code, 200)
        self.assertIn("text/csv", csv_response.headers["Content-Type"])
        self.assertIn(b"Account Code", csv_response.content)
        self.assertIn(b"Journal", csv_response.content)

        xlsx_response = self.url_open(f"{base_url}?export_format=xlsx&{common_params}")
        self.assertEqual(xlsx_response.status_code, 200)
        self.assertIn("spreadsheetml.sheet", xlsx_response.headers["Content-Type"])
        with ZipFile(BytesIO(xlsx_response.content)) as workbook:
            workbook_xml = workbook.read("xl/workbook.xml")
        self.assertIn(b"General Ledger", workbook_xml)
        self.assertIn(b"Journal Items", workbook_xml)

    def test_export_menu_is_available_from_interactive_report(self):
        action = self.env.ref("flousflow_accounting.apr__action_interactive_general_ledger")
        self.start_tour(
            f"/odoo/action-{action.id}",
            "ff_general_ledger_exports",
            login="admin",
        )

    def test_export_only_expanded_accounts(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from xml.etree import ElementTree
        from ..controllers import general_ledger as controller

        accounts = [
            {"account_id": 1, "code": "101", "name": "Bank", "debit": 10, "credit": 0, "balance": 10},
            {"account_id": 2, "code": "102", "name": "Cash", "debit": 20, "credit": 0, "balance": 20},
        ]
        def get_data(date_from, date_to, target_move, cash_basis, account_ids=None):
            if account_ids is None:
                return {"lines": accounts, "company_name": "Test", "date_from": date_from, "date_to": date_to}
            return {"lines": [
                dict(account, move_lines=[{
                    "date": "2025-02-05", "journal_code": "BNK", "move_name": "MOVE-" + account["code"],
                    "partner_name": "Partner", "currency_code": "SAR", "label": "Movement",
                    "debit": account["debit"], "credit": 0, "balance": account["balance"],
                }]) for account in accounts if account["account_id"] in account_ids
            ]}
        report = Mock()
        report.get_interactive_data.side_effect = get_data
        env = Mock()
        env.user.has_group.return_value = True
        env.__getitem__ = Mock(return_value=report)
        fake_request = SimpleNamespace(env=env, make_response=lambda body, headers: __import__("odoo.http", fromlist=["Response"]).Response(body, headers=headers))
        export = controller.GeneralLedgerExportController().export_general_ledger
        with patch.object(controller, "request", fake_request):
            summary = export(date_from="2025-02-01", date_to="2025-02-28")
            self.assertEqual(report.get_interactive_data.call_count, 1)
            report.reset_mock()
            expanded = export(date_from="2025-02-01", date_to="2025-02-28", expanded_ids="2,999")
            self.assertEqual(report.get_interactive_data.call_args.args[-1], [2])
            with ZipFile(BytesIO(expanded.get_data())) as book:
                sheet = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
                self.assertTrue(any(row.get("outlineLevel") == "1" for row in sheet.iter() if row.tag.endswith("}row")))
                strings = book.read("xl/sharedStrings.xml")
                self.assertIn(b"MOVE-102", strings)
                self.assertNotIn(b"MOVE-101", strings)
            with ZipFile(BytesIO(summary.get_data())) as book:
                self.assertNotIn(b"MOVE-102", book.read("xl/sharedStrings.xml"))
            csv_body = export(export_format="csv", date_from="2025-02-01", date_to="2025-02-28", expand_all="1")
            self.assertIn(b"MOVE-101", csv_body.get_data())
            self.assertIn(b"MOVE-102", csv_body.get_data())
