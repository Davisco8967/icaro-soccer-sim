"""Unit tests for app/webview.py (fase 27a, no Webots, no internet): which files of Webots'
web client the app serves at /wwi/, with which addresses, from where; and the page's 3D box."""

import io
import os
import re
import shutil
import sys
import tempfile
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "app"))

import webview  # noqa: E402


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


class Server:
    """cyberbotics.com/wwi/ for the tests: {path: bytes}; counts the requests."""

    def __init__(self, files, down=False):
        self.files, self.down, self.asked = files, down, []

    def __call__(self, url, timeout):
        self.asked.append(url)
        if self.down:
            raise urllib.error.URLError("offline")
        rel = url[len(webview.REMOTE):].replace("%20", " ")
        if rel not in self.files:
            raise urllib.error.HTTPError(url, 404, "not found", {}, None)
        return io.BytesIO(self.files[rel])


class HelpersTest(unittest.TestCase):
    def test_safe_path(self):
        self.assertEqual(webview.safe_path("/nodes/WbWorld.js"), "nodes/WbWorld.js")
        self.assertEqual(webview.safe_path("fonts/Arial Black.woff2"), "fonts/Arial Black.woff2")
        for bad in ("../app.py", "a/../../x", ".hidden", "a//b", "a\\b", "", "a/.git/x", "C:/x"):
            self.assertIsNone(webview.safe_path(bad), bad)

    def test_rewrite(self):
        js = b"a='https://cyberbotics.com/wwi/R2027a/x.js'; b='https://www.cyberbotics.com/wwi/R2027a/c.css'"
        self.assertEqual(webview.rewrite(js, "a.js"), b"a='/wwi/x.js'; b='/wwi/c.css'")
        self.assertEqual(webview.rewrite(js, "a.wasm"), js)  # binary files stay as they are

    def test_references(self):
        js = (b"import A from './A.js';\nimport {b} from '../nodes/b.js';\nimport('./lazy.js');\n"
              b"s.src = 'https://cyberbotics.com/wwi/R2027a/dependencies/glm-js.min.js';\n"
              b"d = 'https://cyberbotics.com/wwi/R2027a/';\n")
        self.assertEqual(webview.references("nodes/x.js", js),
                         {"nodes/A.js", "nodes/b.js", "nodes/lazy.js", "dependencies/glm-js.min.js"})
        css = b'@import "fonts.css";\n.a { background: url("../images/i.svg"); src: url(data:x) }\n' \
              b'@font-face { src: url("../fonts/Arial Black.woff2"); }'
        self.assertEqual(webview.references("css/toolbar.css", css),
                         {"css/fonts.css", "images/i.svg", "fonts/Arial Black.woff2"})
        self.assertEqual(webview.references("a.png", b"from './x.js'"), set())


class ClientTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.cache = os.path.join(self.folder, "cache")

    def test_installed_then_cache_then_internet(self):
        home = os.path.join(self.folder, "webots")
        write(os.path.join(home, "resources", "web", "wwi", "WebotsView.js"), b"installed")
        server = Server({"Other.js": b"x = 'https://cyberbotics.com/wwi/R2027a/y.js'"})
        client = webview.Client(home, cache=self.cache, opener=server)
        self.assertTrue(client.available())
        self.assertEqual(client.get("WebotsView.js"), b"installed")
        self.assertEqual(client.get("Other.js"), b"x = '/wwi/y.js'")
        self.assertEqual(client.get("Other.js"), b"x = '/wwi/y.js'")
        self.assertEqual(len(server.asked), 1)  # kept in the copy
        with open(os.path.join(self.cache, "Other.js"), "rb") as f:
            self.assertIn(b"https://cyberbotics.com", f.read())  # the copy as downloaded

    def test_missing_and_offline(self):
        server = Server({})
        client = webview.Client(None, cache=self.cache, opener=server)
        self.assertFalse(client.available())
        with self.assertRaises(webview.NotFound):
            client.get("nodes/None.js")
        with self.assertRaises(webview.NotFound):
            client.get("nodes/None.js")
        self.assertEqual(len(server.asked), 1)  # not asked again
        with self.assertRaises(webview.NotFound):
            client.get("../secret")
        server.down = True
        old, webview.RETRIES = webview.RETRIES, 1
        try:
            with self.assertRaises(OSError):
                client.get("a.js")
            asked = len(server.asked)
            with self.assertRaises(OSError):
                client.get("b.js")
            self.assertEqual(len(server.asked), asked)  # offline: no new wait for the page
        finally:
            webview.RETRIES = old

    def test_fetch_all_follows_the_files(self):
        files = {
            "WebotsView.js": b"import T from './Toolbar.js';\nl.href = 'https://cyberbotics.com/wwi/R2027a/css/t.css';",
            "Toolbar.js": b"import W from './nodes/W.js';",
            "nodes/W.js": b"// nothing",
            "css/t.css": b'@import "fonts.css";',
            "css/fonts.css": b'src: url("../fonts/Code 2000.woff2");',
            "wrenjs.wasm": b"\0asm", "wrenjs.data": b"data", "images/loading/default_thumbnail.png": b"png",
        }
        client = webview.Client(None, cache=self.cache, opener=Server(files))
        count, absent, failed = client.fetch_all(log=lambda *a: None)
        self.assertEqual((count, absent, failed), (len(files), ["fonts/Code 2000.woff2"], []))
        self.assertTrue(client.available())
        for rel in files:
            self.assertTrue(os.path.isfile(os.path.join(self.cache, *rel.split("/"))), rel)


class PageTest(unittest.TestCase):
    """The page holds the 3D view (app/ui): Webots' client finds its parts by global ids, so
    the page must not use them (a seg called "view3d" got the 3D canvas once)."""

    def test_no_id_of_the_client(self):
        with open(os.path.join(ROOT, "app", "ui", "index.html"), encoding="utf-8") as f:
            page = f.read()
        with open(os.path.join(ROOT, "app", "ui", "app.js"), encoding="utf-8") as f:
            script = f.read()
        ids = set(re.findall(r'\bid="([^"]+)"', page))
        for taken in ("view3d", "canvas", "progress", "webots-clock", "robot-window-button", "play-button-id"):
            self.assertNotIn(taken, ids)
        self.assertTrue({"match-3d", "field-3d"} <= ids)
        # Broadcast (the app drives the simulation) and real time again after the scene loads.
        self.assertIn('"w3d", true', script)
        self.assertIn('sendMessage("real-time:-1")', script)
        self.assertIn('import("/wwi/WebotsView.js")', script)


if __name__ == "__main__":
    unittest.main()
