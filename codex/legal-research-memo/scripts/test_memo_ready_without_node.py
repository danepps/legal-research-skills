"""Exercise the app's memo publication gate with a newly issued receipt and an empty PATH."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from test_validate_schema_v6 import HERE, prepare_audit
from utf8_stdio import use_utf8


def main():
    python = "/usr/bin/python3" if sys.platform == "darwin" else sys.executable
    env = dict(os.environ, PATH="")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        run = root / ".codex-memo" / "runs" / "memo"
        memo, before = run / "memo.md", run / "before.md"

        def command(script, *args, expected=0):
            proc = subprocess.run([python, "-E", "-s", "-B", HERE / script, *args], cwd=root, env=env, capture_output=True, text=True, encoding="utf-8")
            assert proc.returncode == expected, proc.stdout + proc.stderr
            return proc.stdout

        def audit_generated_prose():
            rows = [json.loads(line) for line in command("quantifier_audit.py", memo).splitlines()]
            assert len(rows) == 1 and rows[0]["term"] == "only" and "**Links to sources.**" in rows[0]["excerpt"]
            rows[0]["waiver"] = "Describes when the link checker awards credit."
            (run / "quantifier-audit.jsonl").write_text(json.dumps(rows[0])+"\n", encoding="utf-8")

        def validate(expected):
            out = command("validate_research_run.py", run, "--require-ready", expected=expected)
            assert ("ready=yes" if expected == 0 else "ready=no") in out, out
            return out

        command("init_research_run.py", run, "--project-dir", root, "--question", "What rule governs?",
                "--mode", "doctrinal", "--effort", "standard", "--memo-path", "memo.md")
        cite = "Alder v. Quay, 411 F.3d 40 (2005)"
        url = "https://archive.example/quay.pdf#page=5"
        manifest, claim = prepare_audit(run, cite, url)
        assert manifest["link_check_version"] == 1
        ledger = run / "source-ledger.jsonl"
        ledger.write_bytes(ledger.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        draft = f"# Test Memo\n\n## Analysis\n\n{claim['draft_anchor']} {cite}. See https://unheld.example/rule.\n"
        before.write_text(draft, encoding="utf-8")
        memo.write_text(draft, encoding="utf-8")
        assert "memo link check:" in validate(1)
        assert not list((run / "link-checks").glob("*.json"))
        finished = command("memo_links.py", "finish", run, before, memo)
        assert f"[{cite}]({url})" in finished and "[address removed:" in finished
        memo.write_text(finished, encoding="utf-8")
        receipt_path, = (run / "link-checks").glob("*.json")
        counts = json.loads(receipt_path.read_text(encoding="utf-8"))["counts"]
        assert counts["linksRemoved"] == counts["sourcesLinked"] == 1
        audit_generated_prose()
        print("finish", validate(0).strip())
        memo.write_text(finished + "\n## Addendum\n\nA later edit.\n", encoding="utf-8")
        assert "memo changed since its link check" in validate(1)
        recounted = command("memo_links.py", "recount", run, memo, "--edited")
        assert recounted.endswith("A later edit.\n") and "initial link check removed 1" in recounted
        memo.write_text(recounted, encoding="utf-8")
        audit_generated_prose()
        print("recount", validate(0).strip())
        assert command("memo_links.py", "recount", run, memo) == recounted
        ledger.write_bytes(ledger.read_bytes()+b"\n")
        assert "source ledger or issued link-check block differs" in validate(1)

        # A second run uses the same checks, with a disclosure and an excluded URL.
        run = root / ".codex-memo" / "runs" / "configured"
        memo = run / "memo.md"
        settings = root / "settings.json"
        settings.write_bytes(json.dumps({"length": "concise", "excludedSources": ["archive.example"],
                                         "houseNotes": "Use short sentences."}).encode("utf-8"))
        command("init_research_run.py", run, "--project-dir", root, "--question", "What rule governs?",
                "--mode", "doctrinal", "--effort", "standard", "--memo-path", "memo.md", "--settings", settings)
        manifest, claim = prepare_audit(run, cite, url)
        line = manifest["settings_line"]
        footer = "Topic: Test\nDate: 2026-12-31\nBy: Test\nProduction details: Sample.\n"
        draft = f"# Test Memo\n\n## Analysis\n\n{claim['draft_anchor']} {cite}.\n\n"
        draft += "## Limits\n\nThe settings excluded archive.example.\n\n" + footer
        memo.write_bytes(draft.encode("utf-8"))
        finished = command("memo_links.py", "finish", run, memo, memo)
        assert finished.endswith(footer + line + "\n") and url not in finished and cite in finished
        assert "Use short sentences." not in finished
        memo.write_bytes(finished.encode("utf-8"))
        audit_generated_prose()
        print("settings", validate(0).strip())
        memo.write_bytes(finished.replace(line, "Incorrect disclosure.").encode("utf-8"))
        assert "settings_line" in validate(1)
        memo.write_bytes((finished + f"\n[copy]({url})\n").encode("utf-8"))
        result = validate(1)
        assert "settings.excludedSources" in result and url not in result
        memo.write_bytes(finished.replace("## Analysis", "# Update\n\n## Analysis").encode("utf-8"))
        recounted = command("memo_links.py", "recount", run, memo, "--edited")
        assert recounted.endswith(footer + line + "\n") and url not in recounted
        memo.write_bytes(recounted.encode("utf-8"))
        audit_generated_prose()
        print("settings recount", validate(0).strip())


if __name__ == "__main__":
    use_utf8()
    main()
