"""Exercise the optional server on ephemeral loopback ports without browser data."""
from http.client import HTTPConnection
import json
import secrets
import threading
import unittest
from urllib.parse import quote

from server import Portal, MAX_FAILURES, MARKER, PAGES, SESSION_CHECK


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.credentials = {"username": "tester", "password": secrets.token_urlsafe()}
        self.server = Portal(("127.0.0.1", 0), **self.credentials)
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.origin = "http://127.0.0.1:" + str(self.server.server_port)
        self.cookie = ""

    def request(self, path, data=None, *, origin=None, expected=200):
        conn = HTTPConnection(*self.server.server_address, timeout=3)
        try:
            headers = {"Cookie": self.cookie}
            body = None
            if data is not None:
                headers.update({"Content-Type": "application/json", "Origin": origin or self.origin})
                body = json.dumps(data)
            conn.request("GET" if data is None else "POST", path, body, headers)
            response = conn.getresponse()
            content = response.read()
            self.assertEqual(response.status, expected, path)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            return response.headers, content
        finally:
            conn.close()

    def login(self):
        headers, body = self.request("/api/login", self.credentials)
        self.assertTrue(json.loads(body)["authenticated"])
        cookie = headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.cookie = cookie.split(";")[0]

    def test_pages(self):
        self.assertIn(MARKER, self.request("/")[1])
        for path in PAGES:
            if path != "/index.html":
                headers, _ = self.request(quote(path), expected=303)
                self.assertTrue(headers["Location"].startswith("/index.html"))
        self.request("/server.py", expected=404)
        self.login()
        for path in PAGES:
            body = self.request(quote(path))[1]
            self.assertIn(MARKER, body)
            self.assertEqual(SESSION_CHECK in body, path != "/index.html")

    def test_logout_and_expiry(self):
        self.login()
        self.assertTrue(json.loads(self.request("/api/session")[1])["authenticated"])
        headers, _ = self.request("/api/logout", {})
        self.assertIn("Max-Age=0", headers["Set-Cookie"])
        self.request("/technical.html", expected=303)
        self.login()
        with self.server.lock:
            self.server.sessions[self.cookie.split("=")[1]] = 0
        self.assertFalse(json.loads(self.request("/api/session")[1])["authenticated"])
        self.request("/technical.html", expected=303)

    def test_origin_and_throttle(self):
        self.request("/api/login", self.credentials, origin="https://example.org", expected=403)
        self.request("/api/login", {}, expected=400)
        for _ in range(MAX_FAILURES):
            self.request("/api/login", dict(self.credentials, password=""), expected=401)
        self.request("/api/login", self.credentials, expected=429)

    def test_config(self):
        with self.assertRaises(ValueError):
            Portal(("127.0.0.1", 0), "", "")
        with self.assertRaises(ValueError):
            Portal(("0.0.0.0", 0), **self.credentials)
