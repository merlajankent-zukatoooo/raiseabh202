"""Exercise live portal layouts with disposable browser records."""
import secrets
import shutil
import unittest
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from server import Portal


class LayoutTests(unittest.TestCase):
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

    def assert_fits(self, page):
        width, visible = page.evaluate("[document.documentElement.scrollWidth,document.documentElement.clientWidth]")
        self.assertLessEqual(width, visible, page.url)

    def login(self, width, role):
        page = self.browser.new_page(viewport={"width": width, "height": 844})
        self.addCleanup(page.close)
        page.set_default_timeout(3500)
        page.goto(self.origin)
        self.assert_fits(page)
        page.fill("#username", "reviewer")
        page.fill("#password", self.password)
        page.click("#open-" + role)
        return page

    def test_finance_layout(self):
        for width in (390, 1440):
            with self.subTest(width=width):
                page = self.login(width, "admin")
                expect(page.locator("#topTitle")).to_have_text("Dashboard")
                self.assert_fits(page)
                if width == 390:
                    page.click(".mobile-toggle")
                page.get_by_role("button", name="Financial Reports", exact=True).click()
                page.get_by_text("Add transaction", exact=False).first.click()
                self.assert_fits(page)
                page.fill("#recordForm [name=particulars]", "Layout test")
                page.fill("#recordForm [name=gross]", "123.45")
                page.select_option("#recordForm [name=paid]", "Yes")
                page.click("button[form=recordForm]")
                row = page.locator(".fin-table tbody tr").filter(has_text="Layout test")
                expect(row).to_be_visible()
                expect(row.locator("td").nth(16)).to_contain_text("123.45")
                self.assert_fits(page)

    def test_technical_layout(self):
        for width in (390, 1440):
            with self.subTest(width=width):
                page = self.login(width, "technical")
                expect(page.locator("#main")).to_contain_text("Deliverables tracker")
                self.assert_fits(page)
                page.click("#reportShortcut")
                expect(page.locator("#main")).to_contain_text("Phase 2 accomplishment report")
                self.assert_fits(page)

    def test_dashboard_alignment_and_progress(self):
        admin = self.login(1440, "admin")
        tech = self.login(1440, "technical")
        for width in (1440, 1024, 768, 390):
            with self.subTest(width=width):
                for page in (admin, tech):
                    page.set_viewport_size({"width": width, "height": 844})
                    expect(page.locator(".dashboard-hero h1")).to_have_text("Project overview")
                    expect(page.locator(".hero-actions button")).to_have_count(3)
                    self.assert_fits(page)
                for selector in (".dashboard-hero", ".metrics .metric"):
                    reference = admin.locator(selector).first.bounding_box()
                    actual = tech.locator(selector).first.bounding_box()
                    for key in ("x", "width", "y"):
                        self.assertAlmostEqual(reference[key], actual[key], delta=5, msg=selector)
        chart = tech.locator("#dashboardProgress [data-category]").first
        category = chart.get_attribute("data-category")
        chart.click()
        expect(tech.locator("#phaseCategory")).to_have_value(category)
