#!/usr/bin/env python3
"""ICARO's Webots (ROADMAP fase 26): the open source Webots R2027a, compiled from its sources
without what the project does not use. The workflow .github/workflows/webots.yml checks out
github.com/cyberbotics/webots at the tag below, runs

  python3 scripts/webots_fork.py strip WEBOTS_SOURCES

and then builds it with the Makefile of Webots (`make distrib`). The package
(scripts/package.py) takes Webots from that build instead of the official installer.

What goes (docs/SVILUPPO.md "Il Webots di ICARO"): every folder of projects/ but default/
(robots, samples, objects, vehicles, humans, devices and the language examples: about 7,900
files; the worlds and PROTO files of ICARO use none of them), with the lines that name them
in the lists of the Webots packaging. Python 3 standard library.
"""

import argparse
import os
import shutil
import sys

WEBOTS_REPOSITORY = "https://github.com/cyberbotics/webots"
WEBOTS_TAG = "R2027a"
# projects/ of Webots: the folders kept. default/ has what Webots itself needs (the default
# controllers and libraries, WbStandardPaths.cpp).
KEEP_PROJECTS = ("default",)
# Lists of scripts/packaging that name files of projects/.
PACKAGING_LISTS = ("exist_in_projects.txt", "exist_in_projects_linux_22.04.txt", "exist_in_projects_linux_24.04.txt",
                   "exist_in_projects_linux_26.04.txt", "exist_in_projects_mac.txt", "exist_in_projects_windows.txt",
                   "omit_in_projects.txt", "omit_in_projects_linux.txt", "omit_in_projects_mac.txt",
                   "omit_in_projects_snap.txt", "omit_in_projects_windows.txt", "recurse_in_projects.txt",
                   "controllers_with_urls.txt")
PROJECTS_MAKEFILE = """# Written by scripts/webots_fork.py (ICARO Sim): only the projects that ICARO keeps.
ifeq ($(WEBOTS_HOME),)
WEBOTS_HOME_ARG=WEBOTS_HOME=$(shell cd .. ; pwd)
endif

release profile debug clean:
%s
cleanse: clean
"""


class ForkError(Exception):
    pass


def removed_projects(src):
    folder = os.path.join(src, "projects")
    return sorted(n for n in os.listdir(folder)
                  if os.path.isdir(os.path.join(folder, n)) and n not in KEEP_PROJECTS)


def names_removed(line, removed):
    """True if a line of a packaging list names a file in a removed folder of projects/."""
    path = line.strip().lstrip("/")
    return any(path == "projects/" + r or path.startswith("projects/%s/" % r) for r in removed)


def projects_makefile(keep=KEEP_PROJECTS):
    rules = "".join('\t@echo "#"; echo "# !!! %s !!!"\n\t@+make -s -C %s $@ $(WEBOTS_HOME_ARG)\n' % (k, k)
                    for k in keep)
    return PROJECTS_MAKEFILE % rules.rstrip("\n")


def strip(src, log=print):
    """Removes from the Webots sources at `src` what ICARO does not use; returns the removed
    folders of projects/."""
    if not os.path.isfile(os.path.join(src, "src", "webots", "core", "WbStandardPaths.cpp")):
        raise ForkError("%s non sembra il sorgente di Webots" % src)
    for keep in KEEP_PROJECTS:
        if not os.path.isdir(os.path.join(src, "projects", keep)):
            raise ForkError("manca projects/%s nel sorgente di Webots" % keep)
    removed = removed_projects(src)
    for name in removed:
        shutil.rmtree(os.path.join(src, "projects", name))
        log("tolto projects/%s" % name)
    with open(os.path.join(src, "projects", "Makefile"), "w", encoding="utf-8") as f:
        f.write(projects_makefile())
    packaging = os.path.join(src, "scripts", "packaging")
    for name in PACKAGING_LISTS:
        path = os.path.join(packaging, name)
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
        kept = [line for line in lines if not names_removed(line, removed)]
        if len(kept) != len(lines):
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(kept)
            log("%s: tolte %d righe" % (name, len(lines) - len(kept)))
    return removed


def main(argv=None):
    p = argparse.ArgumentParser(description="Il Webots di ICARO: Webots %s senza quello che non serve" % WEBOTS_TAG)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("strip", help="toglie dal sorgente di Webots quello che ICARO non usa")
    s.add_argument("src", help="la cartella del sorgente di Webots (git clone al tag %s)" % WEBOTS_TAG)
    args = p.parse_args(argv)
    try:
        strip(args.src)
    except ForkError as e:
        print("webots_fork: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
