"""Exercise server sign-in and technical persistence in isolated browser contexts."""
import secrets
import shutil
import unittest
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from server import Portal


class PortalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = secrets.token_urlsafe()
        server = Portal(("127.0.0.1", 0), "reviewer", cls.password)
        Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.origin = f"http://127.0.0.1:{server.server_port}"
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.context = self.browser.new_context()
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.page.set_default_timeout(5000)
        self.page.goto(self.origin + "/technical.html")

    def login(self, role):
        self.page.fill("#username", "reviewer")
        self.page.fill("#password", self.password)
        self.page.click("#open-" + role)

    def test_admin_logout(self):
        self.login("admin")
        expect(self.page.locator("#topTitle")).to_have_text("Dashboard")
        self.page.get_by_role("button", name="Log out", exact=True).click()
        expect(self.page.locator("#username")).to_be_visible()
        self.assertFalse(self.context.request.get(self.origin + "/api/session").json()["authenticated"])

    def test_technical_session_and_stale_edits(self):
        p = self.page
        p.fill("#username", "admin")
        p.fill("#password", "12345")
        p.press("#password", "Enter")
        expect(p.locator("#login-error")).to_contain_text("Incorrect")
        self.login("technical")
        expect(p.locator("#main")).to_contain_text("Deliverables tracker")
        other = self.context.new_page()
        other.goto(self.origin + "/technical.html")
        script = """name=>{
          const next=structuredClone(db);
          next.settings.project=name;
          commit(next);
        }"""
        p.evaluate(script, "First")
        p.evaluate(script, "Second")
        with self.assertRaisesRegex(Exception, "another tab"):
            other.evaluate(script, "Stale")
        other.reload()
        self.assertEqual(other.evaluate("db.settings.project"), "Second")
        other.get_by_role("link", name="Sign out").click()
        expect(other.locator("#username")).to_be_visible()
        self.assertFalse(self.context.request.get(self.origin + "/api/session").json()["authenticated"])
