#!/usr/bin/env python3
"""OpenMV scripts of the omni camera (docs/SPEC.md §4.5): openmv/<name>/main.py, the same
file that goes on the real camera. Used by scripts/match.py (--yellow-camera) and by the app
(Camera tab: list, new from a model).

  python3 scripts/openmv_scripts.py                         # the scripts and what they do
  python3 scripts/openmv_scripts.py --new mio --from icaro_base

Python 3 standard library only.
"""

import argparse
import os
import shutil
import sys

from sketches import NAME, UserError, check_name

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = "icaro_base"  # what the camera runs when omniScript is empty


def script_path(name, root=ROOT):
    return os.path.join(root, "openmv", name, "main.py")


def summary(path, limit=240):
    """The first comment paragraph of a script, without '#' and on one line, or ''.

    The paragraph ends at an empty comment line or at code; a long one is cut after the last
    whole sentence that fits in `limit` characters (a sentence cut in half reads as a bug)."""
    words = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line and not words:
                    continue
                if not line.startswith("#"):
                    break
                text = line.lstrip("#").strip()
                if not text:
                    break
                words.append(text)
    except OSError:
        return ""
    text = " ".join(words)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:end + 1] if end > 0 else cut.rsplit(" ", 1)[0] + "…"


def list_scripts(root=ROOT):
    """[{name, path, summary}] of the folders of openmv/ with a main.py, sorted by name."""
    folder = os.path.join(root, "openmv")
    if not os.path.isdir(folder):
        return []
    names = sorted(n for n in os.listdir(folder) if NAME.match(n) and os.path.isfile(script_path(n, root)))
    return [{"name": n, "path": script_path(n, root), "summary": summary(script_path(n, root))} for n in names]


def check_script(name, root=ROOT):
    """`name` if openmv/<name>/main.py exists; UserError otherwise."""
    if not isinstance(name, str) or not NAME.match(name) or not os.path.isfile(script_path(name, root)):
        raise UserError("script della camera sconosciuto: %r (cartelle di openmv/ con un main.py)" % (name,))
    return name


def create_script(name, template=DEFAULT, root=ROOT):
    """New script `name`: a copy of the folder openmv/<template>/ (main.py and any other
    file), with the name at the start of its first comment line. Returns the path of main.py."""
    check_name(name)
    check_script(template, root)
    target = os.path.join(root, "openmv", name)
    if os.path.exists(target):
        raise UserError("esiste già uno script '%s'" % name)
    shutil.copytree(os.path.join(root, "openmv", template), target,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    path = script_path(name, root)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    old = "# %s:" % template
    if text.startswith(old):
        text = "# %s (da %s):%s" % (name, template, text[len(old):])
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return path


def main(argv=None):
    p = argparse.ArgumentParser(description="OpenMV scripts of the omni camera (openmv/).")
    p.add_argument("--new", metavar="NAME", help="new script")
    p.add_argument("--from", dest="template", default=DEFAULT, help="script to copy (default %s)" % DEFAULT)
    args = p.parse_args(argv)
    if args.new:
        try:
            path = create_script(args.new, args.template)
        except UserError as e:
            sys.exit(str(e))
        print("new script: %s" % os.path.relpath(path, ROOT))
        return 0
    for s in list_scripts():
        print("%-20s %s" % (s["name"], s["summary"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
