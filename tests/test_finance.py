"""Run the portal's finance functions in Chromium with an isolated in-memory ledger."""
import shutil
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright


class FinanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(executable_path=shutil.which("chromium"))
        cls.addClassCleanup(cls.browser.close)
        source = (Path(__file__).resolve().parents[1] / "index (4).html").read_text()
        cls.script = "\n".join(
            source[source.index(start):source.index(end, source.index(start))]
            for start, end in [
                ("const finCols=", "function finBadge"),
                ("function finTotals(", "function renderEnhancedFinance"),
                ("function finReviewOption(", "function updateFinStatus"),
                ("function importFinRows(", "async function importFinFile"),
            ]
        )

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.page.add_script_tag(content="""
            const db={financeLedger:[]}, messages=[];
            let saves=0;
            const save=()=>saves++, navigate=()=>{}, toast=m=>messages.push(m);
            const esc=String, day=String, fmt=String;
            window.confirm=()=>true;
        """ + self.script)

    def test_normalize_and_preserve_reporting_rule(self):
        self.page.evaluate("""importFinRows([
          ['Particulars','Paid?','Waived?','Obligated?','Amount (Gross)'],
          ['A',' YES ','yEs','NO','100'],['B','yes',' no ','Yes','₱1,200.50'],
          ['C','nO','No','Yes','5']], 'csv')""")
        self.assertEqual(self.page.evaluate("finTotals(db.financeLedger)"),
                         dict(amount=1305.5, fr=1200.5, unpaid=5))
        self.assertEqual(self.page.evaluate("db.financeLedger[0].obligated"), "No")

    def test_invalid_batch_is_atomic(self):
        for waiver in ["", "unknown", "0"]:
            self.page.evaluate("""v=>importFinRows([['Particulars','Paid?','Waived?'],
                ['A','Yes','No'],['B','Yes',v]],'csv')""", waiver)
            self.assertIn("Row 3", self.page.evaluate("messages.at(-1)"))
        self.page.evaluate("importFinRows([['Particulars','Paid?'],['A','Yes']],'csv')")
        self.page.evaluate("""importFinRows([['Particulars','Paid?','Waived?','Waived?'],
                           ['A','Yes','No','Yes']],'csv')""")
        self.assertEqual(self.page.evaluate("[saves,db.financeLedger.length]"), [0, 0])

    def test_existing_ambiguous_waiver_is_flagged_without_mutation(self):
        row = dict(id="demo", paid="Yes", waived="", obligated="No", gross=100)
        self.page.evaluate("""r=>{db.financeLedger.push(r);
            document.body.innerHTML=finTable(db.financeLedger)}""", row)
        self.assertEqual(self.page.locator("option:checked:disabled").inner_text(), "Review required")
        self.assertEqual(self.page.evaluate("db.financeLedger"), [row])
        self.assertEqual(self.page.evaluate("finTotals(db.financeLedger).fr"), 100)

    def test_rci_defaults_unchanged(self):
        self.page.evaluate("""importFinRows([['2025-01-01','','','','','Payee','','','100']], 'rci')""")
        self.assertEqual(self.page.evaluate("finTotals(db.financeLedger)"),
                         dict(amount=100, fr=0, unpaid=100))


if __name__ == "__main__":
    unittest.main()
