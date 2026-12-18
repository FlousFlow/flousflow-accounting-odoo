from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from ..menu_localization import localize_accounting_menus


@tagged("post_install", "-at_install")
class TestAccountingMenuLocalization(TransactionCase):

    def test_arabic_labels_preserve_english_and_are_idempotent(self):
        labels = {
            "account.menu_finance": ("Accounting", "المحاسبة"),
            "account.menu_finance_reports": ("Reporting", "التقارير"),
            "account.menu_finance_configuration": ("Configuration", "الإعدادات"),
        }
        for _ in range(2):
            localize_accounting_menus(self.env)
            for xmlid, (english, arabic) in labels.items():
                menu = self.env.ref(xmlid)
                self.assertEqual(menu.with_context(lang="en_US").name, english)
                self.assertEqual(menu.with_context(lang="ar_001").name, arabic)
