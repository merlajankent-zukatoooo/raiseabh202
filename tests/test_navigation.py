"""Run with python -m unittest discover -s tests and Playwright Chromium."""
import shutil
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright


class NavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        handler = partial(SimpleHTTPRequestHandler, directory=str(root))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.origin = f"http://127.0.0.1:{server.server_port}"
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(executable_path=shutil.which("chromium"))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 390, "height": 844})
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(5000)

    def fill_login(self, path):
        self.page.goto(self.origin + path)
        self.page.fill("#username", "admin")
        self.page.fill("#password", "12345")

    def test_technical_redirect_enter(self):
        self.fill_login("/technical.html")
        self.page.press("#password", "Enter")
        expect(self.page).to_have_url(self.origin + "/technical.html")
        expect(self.page.locator("#main")).to_contain_text("Deliverables tracker")

    def test_explicit_admin_overrides_technical(self):
        self.fill_login("/technical.html")
        self.page.click("#open-admin")
        expect(self.page.locator("#topTitle")).to_have_text("Dashboard")

    def test_admin_mobile_menu_focus(self):
        self.fill_login("/")
        self.page.press("#password", "Enter")
        toggle = self.page.locator(".mobile-toggle")
        toggle.click()
        active = self.page.locator("#sidebarNav .nav-btn.active")
        expect(active).to_be_focused()
        self.page.keyboard.press("Escape")
        expect(toggle).to_be_focused()
        toggle.press("Enter")
        self.page.get_by_role("button", name="Project Activities", exact=True).click()
        expect(toggle).to_be_focused()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        toggle.press("Enter")
        expect(active).to_have_text("Project Activities")
        expect(active).to_be_focused()

    def test_direct_team_sign_in(self):
        for role, width in [('admin', 390), ('technical', 1440)]:
            with self.subTest(role=role):
                self.page.set_viewport_size({'width': width, 'height': 844})
                self.page.goto(self.origin + '/?logout=1')
                self.fill_login('/?team=1')
                expect(self.page.locator('#open-team')).to_be_checked()
                self.page.click('#open-' + role)
                expect(self.page.locator('#teamStatus')).to_have_text('Sign in to Supabase')
                expect(self.page.locator('#teamLogin input[type=email]')).to_be_in_viewport()
                expect(self.page.locator('#teamLogin button')).to_be_visible()

    def test_missing_team_script_has_visible_error(self):
        self.page.route("**/team-calendar.js*", lambda route: route.abort())
        self.fill_login("/")
        self.page.click("#open-admin")
        expect(self.page.locator("#teamCalendar")).to_contain_text("could not load")
        expect(self.page.locator("#topTitle")).to_have_text("Dashboard")

    def test_one_team_login_for_both_portals(self):
        page = self.page
        logins = []
        def api(route):
            request = route.request
            headers = {"Access-Control-Allow-Origin": self.origin,
                       "Access-Control-Allow-Methods": "GET,POST",
                       "Access-Control-Allow-Headers": "apikey,authorization,content-type"}
            if request.method == 'OPTIONS':
                route.fulfill(status=204,headers=headers)
                return
            if '/auth/v1/token' in request.url:
                logins.append(request.url)
                data = {"user":{"id":"member"}, "access_token":"test", "refresh_token":"never-save"}
            elif 'abh_members' in request.url:
                data = [{"user_id":"member"}]
            else:
                data = []
            route.fulfill(json=data,headers=headers)
        page.route("https://*.supabase.co/**", api)
        page.goto(self.origin)
        page.fill('#username', 'member@example.org')
        page.fill('#password', 'test-password')
        page.click('#open-admin')
        expect(page.locator('#teamStatus')).to_contain_text('Viewing')
        page.locator('#appShell a[href="technical.html"]').click()
        expect(page.locator('#teamStatus')).to_contain_text('Viewing')
        page.reload()
        expect(page.locator('#teamStatus')).to_contain_text('Viewing')
        self.assertEqual(len(logins), 1)
        self.assertNotIn('never-save',page.evaluate('JSON.stringify(sessionStorage)'))
        page.get_by_role('link',name='Sign out').click()
        expect(page.locator('#username')).to_be_visible()
        self.assertNotIn('abh-team:',page.evaluate('JSON.stringify(sessionStorage)'))
