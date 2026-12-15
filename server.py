"""Optional authenticated HTML server. Run python3 server.py --help for options."""
import argparse
import hashlib
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import threading
import time
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent
PAGES = {"/" + p.name: p for p in ROOT.glob("*.html") if not p.is_symlink()}
SESSION_SECONDS = 8 * 3600
MAX_FAILURES = 5
WINDOW = 60
MARKER = b'<meta name="raise-auth" content="server">'


def digest(value):
    return hashlib.sha256(value.encode()).digest()

SESSION_CHECK = b"""<script>
(() => {
  let pending = false;
  async function checkSession() {
    if (pending) return;
    pending = true;
    try {
      const response = await fetch('/api/session', {cache: 'no-store'});
      if (response.ok && (await response.json()).authenticated === false) {
        location.replace(location.pathname === '/technical.html'
          ? '/index.html?portal=technical' : '/index.html');
      }
    } catch { /* Retry on focus or the next interval if offline. */ }
    finally { pending = false; }
  }
  window.addEventListener('pageshow', checkSession);
  window.addEventListener('focus', checkSession);
  setInterval(checkSession, 60000);
})();
</script>"""


class Portal(ThreadingHTTPServer):
    def __init__(self, address, username, password, *, tls=None, public_host=None):
        if not username or not password:
            raise ValueError("Set RAISE_USERNAME and RAISE_PASSWORD")
        local = address[0] in ("127.0.0.1", "localhost")
        if not local and not (tls and public_host):
            raise ValueError("External serving requires TLS and --public-host")
        if public_host and not re.fullmatch(r"[A-Za-z0-9.-]+", public_host):
            raise ValueError("--public-host must be a hostname without a port")
        self.tls = tls
        self.cookie = "__Host-raise" if tls else "raise_session"
        self.credentials = digest(username), digest(password)
        self.sessions = {}
        self.failures = {}
        self.lock = threading.Lock()
        super().__init__(address, Handler)
        names = {public_host.lower()} if public_host else {"localhost", "127.0.0.1"}
        self.hosts = {f"{name}:{self.server_port}" for name in names}
        if self.server_port == (443 if tls else 80):
            self.hosts.update(names)

    def finish_request(self, request, client_address):
        request.settimeout(10)
        if self.tls:
            # Handshake in the worker thread so slow clients cannot stall accept().
            with self.tls.wrap_socket(request, server_side=True) as stream:
                super().finish_request(stream, client_address)
        else:
            super().finish_request(request, client_address)

    def login(self, ip, username, password, old_token):
        with self.lock:
            now = time.monotonic()
            self.failures = {k: v for k, v in self.failures.items() if v[1] > now}
            count, deadline = self.failures.get(ip, (0, now + WINDOW))
            if count >= MAX_FAILURES:
                return 429, None
            user_hash, password_hash = self.credentials
            valid = secrets.compare_digest(digest(username), user_hash)
            valid &= secrets.compare_digest(digest(password), password_hash)
            if not valid:
                self.failures[ip] = (count + 1, deadline)
                return 401, None
            self.failures.pop(ip, None)
            self.sessions = {k: v for k, v in self.sessions.items() if v > now}
            self.sessions.pop(old_token, None)
            token = secrets.token_urlsafe(32)
            self.sessions[token] = now + SESSION_SECONDS
            return 200, token


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        self.log_message("%s %s", self.command, code)

    def reply(self, status, data=b"", *, location=None, token=None, javascript=False):
        html = isinstance(data, bytes)
        if not html:
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", ("text/javascript" if javascript else "text/html" if html else "application/json") + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        if location:
            self.send_header("Location", location)
        if token is not None:
            age = SESSION_SECONDS if token else 0
            cookie = f"{self.server.cookie}={token}; Path=/; Max-Age={age}; HttpOnly; SameSite=Strict"
            self.send_header("Set-Cookie", cookie + ("; Secure" if self.server.tls else ""))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get(self.server.cookie)
            return cookie.value if cookie else ""
        except CookieError:
            return ""

    def allowed(self):
        host = self.headers.get("Host", "").lower()
        if host not in self.server.hosts:
            return False
        scheme = "https" if self.server.tls else "http"
        return self.command != "POST" or self.headers.get("Origin") == f"{scheme}://{host}"

    def do_GET(self):
        if not self.allowed():
            return self.reply(403)
        path = unquote(self.path.partition("?")[0])
        with self.server.lock:
            active = self.server.sessions.get(self.token(), 0) > time.monotonic()
        if path == "/api/session":
            return self.reply(200, {"authenticated": active})
        if path == "/":
            path = "/index.html"
        if active and path in ("/supabase-config.js", "/team-calendar.js"):
            asset = ROOT / path[1:]
            if asset.is_file() and not asset.is_symlink():
                return self.reply(200, asset.read_bytes(), javascript=True)
        page = PAGES.get(path)
        if not page or not page.is_file() or page.is_symlink():
            return self.reply(404)
        if path != "/index.html" and not active:
            suffix = "?portal=technical" if path == "/technical.html" else ""
            return self.reply(303, location="/index.html" + suffix)
        injection = MARKER if path == "/index.html" else MARKER + SESSION_CHECK
        content, count = re.subn(b"<head>", b"<head>" + injection, page.read_bytes(), count=1, flags=re.I)
        if not count:
            return self.reply(500)
        self.reply(200, content)

    do_HEAD = do_GET

    def do_POST(self):
        if not self.allowed():
            return self.reply(403)
        if self.path not in ("/api/login", "/api/logout"):
            return self.reply(404)
        if self.headers.get_content_type() != "application/json":
            return self.reply(415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192:
                return self.reply(400)
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                return self.reply(400)
            if self.path == "/api/logout":
                with self.server.lock:
                    self.server.sessions.pop(self.token(), None)
                return self.reply(200, {"authenticated": False}, token="")
            if not all(isinstance(data.get(k), str) for k in ("username", "password")):
                return self.reply(400)
            status, token = self.server.login(self.client_address[0], data["username"],
                                              data["password"], self.token())
        except (ValueError, RecursionError):
            return self.reply(400)
        self.reply(status, {"authenticated": bool(token)}, token=token)


def main():
    parser = argparse.ArgumentParser(description="Set RAISE_USERNAME and RAISE_PASSWORD. "
        "For HTTPS set RAISE_TLS_CERT and RAISE_TLS_KEY to certificate chain and key paths.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8000, type=int)
    parser.add_argument("--public-host", help="Allowed hostname without port (required for external binds)")
    args = parser.parse_args()
    cert, key = os.getenv("RAISE_TLS_CERT"), os.getenv("RAISE_TLS_KEY")
    tls = None
    if cert or key:
        if not cert or not key:
            parser.error("Set both RAISE_TLS_CERT and RAISE_TLS_KEY")
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
    try:
        server = Portal((args.host, args.port), os.getenv("RAISE_USERNAME"),
                        os.getenv("RAISE_PASSWORD"), tls=tls, public_host=args.public_host)
    except ValueError as error:
        parser.error(str(error))
    with server:
        server.serve_forever()


if __name__ == "__main__":
    main()
