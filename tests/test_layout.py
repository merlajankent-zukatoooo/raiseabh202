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
        context = self.browser.new_context(viewport={"width": width, "height": 844})
        self.addCleanup(context.close)
        page = context.new_page()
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

    def test_linked_project_calendars(self):
        admin = self.login(1440, "admin")
        expect(admin.locator("#abhPlanner")).to_be_visible()
        tech = admin.context.new_page()
        tech.goto(self.origin + "/technical.html")
        expect(tech.locator(".schedule-metrics")).to_be_visible()
        admin.evaluate("""() => {
          db.activity.push({id:'same', title:'Planning session', date:plannerToday(),
            lead:'Operations', time:'09:30', status:'Planned', notes:'Bring plans'});
          db.travels.push({id:'multi',person:'Coordinator',purpose:'Farm visit',
            destination:'Campus',depart:plannerShift(plannerToday(),-1),
            return:plannerShift(plannerToday(),1),status:'Approved'});
          if(!save())throw Error('save failed');
          navigate('dashboard');
        }""")
        expect(tech.locator(".week")).to_contain_text("Planning session")
        tech.locator(".hero-actions [data-nav=calendar]").click()
        expect(tech.locator("#main")).to_contain_text("Farm visit")
        expect(tech.locator("#main")).to_contain_text("Bring plans")
        tech.evaluate("""() => {
          const next=structuredClone(db);
          next.events.push({id:'same',title:'Training <cmu>',date:today(),
            time:'10:15',type:'Training',location:'Farm',owner:'Team',
            phaseIndicator:'Unmapped',status:'Confirmed',notes:'Field notes'});
          commit(next);
        }""")
        agenda = admin.locator(".planner-agenda")
        expect(agenda).to_contain_text("Training <cmu>")
        expect(agenda).to_contain_text("Field notes")
        self.assertEqual(admin.evaluate("db.activity.length"), 1)
        self.assertEqual(tech.evaluate("db.events.length"), 1)
        tech.evaluate("""() => {
          const next=structuredClone(db);
          next.events[0].status='Cancelled';
          commit(next);
        }""")
        expect(agenda).not_to_contain_text("Training <cmu>")
        tech.evaluate("""() => {
          const next=structuredClone(db);
          next.events[0].status='Confirmed';
          next.events[0].title='Revised training';
          commit(next);
        }""")
        expect(agenda).to_contain_text("Revised training")
        admin.bring_to_front()
        admin.evaluate("navigate('projects')")
        expect(admin.locator("#projectRows")).to_contain_text("Revised training")
        admin.evaluate("navigate('dashboard')")
        agenda.get_by_role("link", name="Open Technical").click(timeout=10000)
        expect(admin.locator("#editor [name=title]")).to_have_value("Revised training")
        tech.bring_to_front()
        tech.locator(".schedule-row").filter(has_text="Planning session").first.locator("a").click()
        expect(tech.locator("#recordForm [name=title]")).to_have_value("Planning session")
