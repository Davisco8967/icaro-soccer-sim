"""The project must also build and run on Windows (Webots ships MinGW g++ there, see README).
Two mistakes that pass on macOS and Linux and break only on Windows:
- C++: M_PI. MinGW defines it only without -std=c++17; write the constant instead.
- Python: open() of a text file without encoding= reads and writes cp1252 on Windows."""

import ast
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CPP = (".ino", ".h", ".hpp", ".c", ".cpp")
M_PI = re.compile(r"\bM_PI\w*")


def files(folders, extensions):
    found = []
    for top in folders:
        for folder, dirs, names in os.walk(os.path.join(ROOT, top)):
            dirs[:] = [d for d in dirs if d not in ("build", "__pycache__")]
            found += [os.path.join(folder, n) for n in names if n.endswith(extensions)]
    return found


def without_comments(code):
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", code, flags=re.S)


def m_pi_uses(code):
    return M_PI.findall(without_comments(code))


def text_opens_without_encoding(source):
    """Line numbers of open() calls in text mode with no encoding= argument."""
    lines = []
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open"):
            continue
        mode = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "mode"), None)
        binary = isinstance(mode, ast.Constant) and "b" in str(mode.value)
        if not binary and not any(k.arg == "encoding" for k in node.keywords):
            lines.append(node.lineno)
    return lines


class WindowsPortabilityTest(unittest.TestCase):
    def test_no_m_pi(self):
        sources = files(("controllers", "libraries", "sketches", "tests"), CPP)
        self.assertTrue(sources)
        for path in sources:
            with open(path, encoding="utf-8") as f:
                self.assertEqual(m_pi_uses(f.read()), [], "%s uses M_PI" % os.path.relpath(path, ROOT))

    def test_text_files_opened_as_utf8(self):
        sources = files(("app", "scripts", "controllers", "tests"), (".py",))
        self.assertTrue(sources)
        for path in sources:
            with open(path, encoding="utf-8") as f:
                lines = text_opens_without_encoding(f.read())
            self.assertEqual(lines, [], "%s: open() without encoding= at lines %s"
                             % (os.path.relpath(path, ROOT), lines))

    def test_detectors(self):
        self.assertEqual(m_pi_uses("double a = x * 180 / M_PI;"), ["M_PI"])
        self.assertEqual(m_pi_uses("// M_PI is missing\nconstexpr double kPi = 3.14;"), [])
        self.assertEqual(text_opens_without_encoding("open(p)\nopen(p, 'w')\n"), [1, 2])
        self.assertEqual(text_opens_without_encoding(
            "open(p, encoding='utf-8')\nopen(p, 'rb')\nopen(p, mode='wb')\nos.open(p, 0)\n"), [])


if __name__ == "__main__":
    unittest.main()
