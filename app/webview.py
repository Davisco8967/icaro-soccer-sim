#!/usr/bin/env python3
"""The web client of Webots for the 3D view inside the app (ROADMAP fase 27a).

Webots started with --stream (scripts/match.py webots_command()) sends the scene and its
changes over a WebSocket; its web client (WebotsView, the <webots-view> element) draws them
in the page with WebGL. The Webots installation has only the page that loads it
(resources/web/streaming_viewer): the client itself is on cyberbotics.com/wwi/R2027a/, with
that address written inside its files. The app serves it at /wwi/ with the addresses
rewritten, from (in order):

1. the Webots installation, resources/web/wwi/, if a Webots of ours ships the client there;
2. a copy in build/wwi/R2027a/ of the project;
3. cyberbotics.com, the first time: what comes is kept in the copy. `fetch` takes everything
   at once (for a computer that will be offline):

     python3 app/webview.py fetch

Python 3 standard library.
"""

import argparse
import os
import posixpath
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP_DIR)
VERSION = "R2027a"
REMOTE = "https://cyberbotics.com/wwi/%s/" % VERSION
# How the client names itself inside its files: these become LOCAL.
REMOTE_NAMES = (REMOTE, "https://www.cyberbotics.com/wwi/%s/" % VERSION)
LOCAL = "/wwi/"
ENTRY = "WebotsView.js"
# Loaded by wrenjs.js (Emscripten) by name, not written as an address or an import, and the
# picture the app shows while the view connects.
EXTRA = ("wrenjs.wasm", "wrenjs.data", "images/loading/default_thumbnail.png")
CACHE = os.path.join(ROOT, "build", "wwi", VERSION)
TEXT_TYPES = (".js", ".css", ".html", ".json")
# Names of the client: letters, digits, "_-. " ("fonts/Arial Black.woff2"), no ".." or hidden files.
SAFE_PATH = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_. -]*(/[A-Za-z0-9_-][A-Za-z0-9_. -]*)*$")
# What a file names: absolute addresses of the client, imports and CSS url() (relative).
ABSOLUTE = re.compile(r"https://(?:www\.)?cyberbotics\.com/wwi/%s/([A-Za-z0-9_./-]+\.[A-Za-z0-9]+)" % VERSION)
IMPORT = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*)['"](\.{1,2}/[^'"]+)['"]""")
CSS_URL = re.compile(r"""(?:url\(\s*['"]?|@import\s+['"])(?!data:|https?:|/)([^'")]+)['"]?""")
TIMEOUT_S = 20
RETRIES = 3
OFFLINE_S = 60  # after a failed download, no new attempt for this long (the page waits for none)


class NotFound(Exception):
    pass


def safe_path(rel):
    """`rel` (a path under /wwi/, not %-encoded) if it stays inside the client folder, else None."""
    rel = rel.lstrip("/")
    return rel if SAFE_PATH.match(rel) and ".." not in rel.split("/") else None


def rewrite(data, rel):
    """The file `rel` as the app serves it: the addresses of the client point to LOCAL."""
    if os.path.splitext(rel)[1].lower() not in TEXT_TYPES:
        return data
    for name in REMOTE_NAMES:
        data = data.replace(name.encode("ascii"), LOCAL.encode("ascii"))
    return data


def references(rel, data):
    """The files of the client that the file `rel` names (paths under /wwi/)."""
    ext = os.path.splitext(rel)[1].lower()
    if ext not in TEXT_TYPES:
        return set()
    text = data.decode("utf-8", "replace")
    folder = posixpath.dirname(rel)
    found = set(ABSOLUTE.findall(text))
    relative = IMPORT.findall(text) if ext == ".js" else CSS_URL.findall(text) if ext == ".css" else []
    for name in relative:
        name = name.split("?")[0].split("#")[0]
        found.add(posixpath.normpath(posixpath.join(folder, name)))
    return {r for r in (safe_path(f) for f in found) if r}


def installed_folder(webots_home):
    """resources/web/wwi of the Webots installation if the client is there, else None."""
    if not webots_home:
        return None
    folder = os.path.join(webots_home, "resources", "web", "wwi")
    return folder if os.path.isfile(os.path.join(folder, ENTRY)) else None


def download(rel, opener=urllib.request.urlopen):
    last = None
    for attempt in range(RETRIES):
        try:
            with opener(REMOTE + urllib.parse.quote(rel), timeout=TIMEOUT_S) as res:
                return res.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise NotFound(rel)
            last = e
        except (OSError, ValueError) as e:
            last = e
        time.sleep(0.5 * (attempt + 1))
    raise OSError("non riesco a scaricare %s%s: %s" % (REMOTE, rel, last))


class Client:
    """The files of the web client: get(rel) -> bytes to serve."""

    def __init__(self, webots_home=None, cache=CACHE, opener=urllib.request.urlopen):
        self.installed = installed_folder(webots_home)
        self.cache, self.opener = cache, opener
        self.absent = set()        # not on the server
        self.offline_until = 0.0   # time.monotonic() before which no download is tried

    def raw(self, rel):
        """The file as it is (NotFound, or OSError without internet and without a copy)."""
        for folder in (self.installed, self.cache):
            if folder:
                path = os.path.join(folder, *rel.split("/"))
                if os.path.isfile(path):
                    with open(path, "rb") as f:
                        return f.read()
        if rel in self.absent:
            raise NotFound(rel)
        if time.monotonic() < self.offline_until:
            raise OSError("niente internet per %s (riprovo tra poco)" % rel)
        try:
            data = download(rel, self.opener)
        except NotFound:
            self.absent.add(rel)
            raise
        except OSError:
            self.offline_until = time.monotonic() + OFFLINE_S
            raise
        path = os.path.join(self.cache, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        part = "%s.%d.%d" % (path, os.getpid(), threading.get_ident())
        with open(part, "wb") as f:
            f.write(data)
        os.replace(part, path)
        return data

    def get(self, rel):
        rel = safe_path(rel)
        if rel is None:
            raise NotFound(rel)
        return rewrite(self.raw(rel), rel)

    def available(self):
        """True if the client is here without internet."""
        return any(f and os.path.isfile(os.path.join(f, ENTRY)) for f in (self.installed, self.cache))

    def fetch_all(self, log=print):
        """Every file the client names, from WebotsView.js on. Returns (files, absent, failed):
        absent are named but not on the server (the client does without them), failed could
        not be downloaded (run it again)."""
        todo, seen, absent, failed = [ENTRY] + list(EXTRA), set(), [], []
        while todo:
            rel = todo.pop()
            if rel in seen:
                continue
            seen.add(rel)
            try:
                data = self.raw(rel)
            except NotFound:
                absent.append(rel)
                continue
            except OSError:
                failed.append(rel)
                continue
            todo.extend(references(rel, data) - seen)
        files = len(seen) - len(absent) - len(failed)
        log("visore 3D di Webots: %d file in %s" % (files, self.cache))
        if failed:
            log("non scaricati (riprova): %s" % ", ".join(sorted(failed)))
        return files, absent, failed


def main(argv=None):
    p = argparse.ArgumentParser(description="The web client of Webots for the 3D view of the app.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch", help="download every file of the client into %s" % CACHE)
    p.parse_args(argv)
    _, _, failed = Client().fetch_all()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
