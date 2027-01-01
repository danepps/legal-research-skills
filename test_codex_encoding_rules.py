"""Enforce UTF-8 I/O in the standalone Codex packages and their tests."""
import ast
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "codex/cite-check/scripts"))
from utf8_stdio import use_utf8

# These entry points reconfigure streams inline. The scheduler copies the
# updater alone, and source_options is shared with the Claude plugin.
INLINE = {"codex/setup/scripts/auto_update.py", "codex/cite-check/scripts/source_options.py"}


def problems(path, source):
    tree = ast.parse(source, filename=path)
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and ast.unparse(node.test) in {
            "__name__ == '__main__'", "'__main__' == __name__"
        }:
            if path in INLINE or Path(path).name.startswith("test_"):
                continue
            body = [stmt for stmt in node.body if not isinstance(stmt, (ast.Import, ast.ImportFrom))]
            if not body or ast.unparse(body[0]) != "use_utf8()":
                yield f"{path}:{node.lineno} call use_utf8() first"
        if not isinstance(node, ast.Call):
            continue
        name = ast.unparse(node.func)
        method = name.split(".")[-1]
        kwargs = {kw.arg: kw.value for kw in node.keywords}
        # os.open returns a raw file descriptor. Any surrounding text stream
        # (including open with a custom opener) still needs its own encoding.
        if name == "os.open":
            continue
        if method == "open":
            index = 1 if name in ("open", "io.open", "builtins.open") else 0
            mode = kwargs.get("mode", node.args[index] if len(node.args) > index else None)
            if isinstance(mode, ast.Constant) and "b" in str(mode.value):
                continue
        elif name in {"subprocess." + fn for fn in ("run", "check_output", "Popen", "call", "check_call")}:
            if not any(getattr(kwargs.get(key), "value", False) for key in ("text", "universal_newlines")):
                continue
        elif method not in {"read_text", "write_text"}:
            continue
        if "encoding" not in kwargs or ast.unparse(kwargs["encoding"]) == "None":
            yield f"{path}:{node.lineno} {method} needs an explicit encoding"


class EncodingRules(unittest.TestCase):
    def test_examples(self):
        for line in ('open("file")', 'p.open("a")', 'p.read_text()', 'p.write_text("x")',
                     'open("file", "x", opener=lambda p, flags: os.open(p, flags, 0o600))',
                     'subprocess.run(cmd, text=True)', 'subprocess.Popen(cmd, universal_newlines=True)',
                     'if __name__ == "__main__": main()'):
            self.assertTrue(list(problems("script.py", line)), line)
        for line in ('open("file", "rb")', 'p.open(mode="wb")', 'p.read_text(encoding="utf-8")',
                     'open("file", "xb", opener=lambda p, flags: os.open(p, flags, 0o600))',
                     'subprocess.run(cmd, text=True, encoding="utf-8")', 'subprocess.run(cmd)',
                     'if __name__ == "__main__": use_utf8()'):
            self.assertFalse(list(problems("script.py", line)), line)

    def test_packages(self):
        paths = [*(ROOT / "codex").rglob("*.py"), *ROOT.glob("test_codex_*.py")]
        failures = [issue for p in sorted(paths)
                    for issue in problems(p.relative_to(ROOT).as_posix(), p.read_text(encoding="utf-8"))]
        self.assertFalse(failures, "\n".join(failures))


if __name__ == "__main__":
    use_utf8()
    unittest.main()
