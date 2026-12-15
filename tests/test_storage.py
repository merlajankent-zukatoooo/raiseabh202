"""Exercise the actual admin script with throwaway browser storage."""
import shutil
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright


class AdminStorageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(executable_path=shutil.which("chromium"))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        context = self.browser.new_context()
        self.addCleanup(context.close)
        admin = Path(__file__).resolve().parents[1] / "index (4).html"
        context.route("https://workspace.test/**", lambda route: route.fulfill(
            path=admin, content_type="text/html"))
        self.page = context.new_page()
        self.page.goto("https://workspace.test/admin")

    def test_invalid_data_cannot_be_overwritten(self):
        for raw in ("{", "null", '{"settings":{},"employees":[null]}'):
            with self.subTest(raw=raw):
                self.page.evaluate("value => localStorage.setItem(KEY,value)", raw)
                self.page.reload()
                self.assertFalse(self.page.evaluate("save()"))
                self.assertEqual(self.page.evaluate("localStorage.getItem(KEY)"), raw)
                self.assertIn("locked", self.page.locator('[role=alert]').filter(has_text='Saving is locked').text_content())

    def test_raw_recovery(self):
        self.page.evaluate("localStorage.setItem(KEY,'{broken')")
        self.page.reload()
        self.page.evaluate("sessionStorage.setItem(sharedPortalSession,'admin')")
        self.page.reload()
        with self.page.expect_download() as download:
            self.page.click('#downloadUnreadWorkspace', timeout=4000)
        self.assertEqual(download.value.path().read_bytes(), b'{broken')

    def test_stale_tab_cannot_replace_newer_records(self):
        other = self.page.context.new_page()
        other.goto(self.page.url)
        self.assertTrue(self.page.evaluate("() => item(db.employees,{id:'first'})"))
        self.assertFalse(other.evaluate("() => item(db.employees,{id:'second'})"))
        other.reload()
        self.assertEqual(other.evaluate("db.employees"), [{"id": "first"}])

    def test_failed_write_rolls_back_and_reports_failure(self):
        self.page.evaluate("""() => {
            item(db.employees,{id:'old'});
            Storage.prototype.setItem = () => {throw new DOMException('QuotaExceededError')};
            const form = document.createElement('form');
            form.innerHTML='<input name="project" value="lost">';
            saveSettings({preventDefault(){},target:form});
        }""")
        self.assertIn("not saved", self.page.locator("#toastRoot").inner_text())
        self.assertTrue(self.page.evaluate("JSON.stringify(db)===localStorage.getItem(KEY)"))

    def test_legacy_records_and_chat_survive_save(self):
        self.page.evaluate("""() => {
            localStorage.setItem(KEY,JSON.stringify({settings:{},employees:[{id:'old'}],custom:7}));
            localStorage.setItem(chatMessagePrefix+'test','hello');
        }""")
        self.page.reload()
        self.assertTrue(self.page.evaluate("save()"))
        self.assertEqual(self.page.evaluate("localStorage.getItem(chatMessagePrefix+'test')"), "hello")
        data = self.page.evaluate("JSON.parse(localStorage.getItem(KEY))")
        self.assertEqual(data["employees"], [{"id": "old"}])
        self.assertEqual(data["custom"], 7)
