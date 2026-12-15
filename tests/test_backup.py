"""Exercise actual backup downloads and restores in disposable Chromium contexts."""
import json
import shutil
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright


class BackupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = partial(SimpleHTTPRequestHandler, directory=str(Path(__file__).resolve().parents[1]))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.origin = f"http://127.0.0.1:{server.server_port}"
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        p = self.page = self.browser.new_page()
        self.addCleanup(p.context.close)
        p.set_default_timeout(15000)
        p.goto(self.origin)
        p.fill("#username", "admin")
        p.fill("#password", "12345")
        p.click("#open-admin")
        p.wait_for_function("typeof templatePut === 'function' && workspaceSignedIn")
        p.on("dialog", lambda dialog: dialog.accept())
        p.evaluate("""async () => {
            await templatePut({id:'form', name:'doc.txt', blob:new Blob(['hello'])});
            await templatePut({id:'signed-travel-a',name:'signed.pdf',
              file:new File([new Uint8Array([0,255,8])],'signed.pdf',{type:'application/pdf'})});
        }""")
        with p.expect_download() as event:
            p.evaluate("exportBackup()")
        self.backup = json.loads(event.value.path().read_text(encoding="utf-8-sig"))
        self.assertEqual(len(self.backup["documents"]), 2)
        p.evaluate("""async () => {
            await templateDelete('signed-travel-a');
            await templatePut({id:'form',name:'new.txt',blob:new Blob(['changed'])});
        }""")
        self.backup["data"]["settings"]["testFlag"] = True

    def restore(self):
        self.page.evaluate("v => importBackup(new Blob([JSON.stringify(v)]))", self.backup)
        return self.page.locator("#toastRoot").inner_text()

    def test_round_trip(self):
        self.assertIn("Backup restored", self.restore())
        self.assertTrue(self.page.evaluate("JSON.parse(localStorage.getItem(KEY)).settings.testFlag"))
        self.assertEqual(self.page.evaluate("templateGet('form').then(r=>r.blob.text())"), "hello")
        self.assertEqual(self.page.evaluate("""async () => {
            const f=(await templateGet('signed-travel-a')).file;
            return [f.name, f.type, ...new Uint8Array(await f.arrayBuffer())];
        }"""), ["signed.pdf", "application/pdf", 0, 255, 8])

    def test_legacy_keeps_files(self):
        self.backup.pop("documents")
        self.backup["schema"] = "abh-local-demo-v1"
        self.assertIn("Backup restored", self.restore())
        self.assertEqual(self.page.evaluate("templateGet('form').then(r=>r.blob.text())"), "changed")

    def test_invalid_document_and_failed_save_preserve_data(self):
        before = self.page.evaluate("localStorage.getItem(KEY)")
        self.backup["documents"][0]["size"] += 1
        self.assertIn("Incomplete document", self.restore())
        self.backup["documents"][0]["size"] -= 1
        self.page.evaluate("() => { Storage.prototype.setItem = () => { throw Error('quota'); }; }")
        self.assertIn("Storage", self.restore())
        self.assertEqual(self.page.evaluate("localStorage.getItem(KEY)"), before)
        self.assertFalse(self.page.evaluate("!!db.settings.testFlag"))
        self.assertEqual(self.page.evaluate("templateGet('form').then(r=>r.blob.text())"), "changed")
        self.assertEqual(self.page.evaluate("templatesAll().then(rows=>rows.length)"), 1)

    def test_locked_workspace_cannot_export_demo_data(self):
        self.page.evaluate("() => {workspaceLocked = true;}")
        self.page.evaluate("exportBackup()")
        self.assertIn("unreadable", self.page.locator("#toastRoot").inner_text())
