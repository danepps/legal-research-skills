#!/usr/bin/env python3
"""Integration test for the schema-v6 draft claim-map gate."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from utf8_stdio import use_utf8

HERE = Path(__file__).resolve().parent
INITIALIZER = HERE / "init_research_run.py"
VALIDATOR = HERE / "validate_research_run.py"


def write_json(path: Path, value: object) -> None:
    path.write_bytes((json.dumps(value, indent=2) + "\n").encode("utf-8"))


def check_original_manifest(path):
    # Byte baseline from the pre-settings initializer. Preserve key order, spacing,
    # final newline and the host platform's original text-mode line endings.
    raw = path.read_bytes()
    data = json.loads(raw)
    assert data["provenance"]["skill_sha256"] == hashlib.sha256((HERE.parent / "SKILL.md").read_bytes()).hexdigest()
    for key in ("run_id", "created_at", "skill_sha256"):
        value = data.get(key) or data["provenance"][key]
        raw = raw.replace(value.encode("ascii"), f"<{key}>".encode("ascii"))
    assert raw.count(b"\n") == raw.count(os.linesep.encode("ascii"))
    fingerprint = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
    assert fingerprint == "24553155d59a7d2b013ae51c5a98af92ac5b65b284c7730ec5b429e3575ad473", fingerprint


def check_settings(root):
    run = root / "settings run"
    settings = root / "standing settings.json"

    def invoke(script, *args):
        return subprocess.run([sys.executable, "-I", "-S", str(script), str(run), *args],
                              capture_output=True, text=True, encoding="utf-8")

    def initialize(raw):
        settings.write_bytes(raw)
        return invoke(INITIALIZER, "--question", "What rule governs?", "--mode", "doctrinal",
                      "--effort", "standard", "--settings", str(settings))

    for name in ("unexpected", "excludedSources"):
        p = initialize(json.dumps({name: ["private.example"]}).encode("utf-8"))
        assert p.returncode and "1 name given is not a setting (the settings are audience, length, houseNotes)" in p.stderr, p
        assert name not in p.stderr + p.stdout and "private" not in p.stderr + p.stdout, p
        assert not run.exists()
    for name, value in (
        ("audience", "private"),
        ("length", "private"),
        ("houseNotes", "private/path"),
        ("houseNotes", "See private.legal"),
        ("houseNotes", "Use Web Fetch on private"),
    ):
        p = initialize(json.dumps({name: value}).encode("utf-8"))
        assert p.returncode and "settings." + name in p.stderr and "private" not in p.stderr + p.stdout, p
        assert not run.exists()
    for raw in (b'{"houseNotes":"private', b'\xffprivate'):
        p = initialize(raw)
        assert p.returncode and "settings" in p.stderr and "private" not in p.stderr + p.stdout, p
        assert not run.exists()

    given = {"audience": "lawStudent", "houseNotes": " Cite S.Ct.\r\nPrefer F.Supp. "}
    p = initialize(b"\xef\xbb\xbf" + json.dumps(given).encode("utf-8"))
    assert p.returncode == 0 and "F.Supp." not in p.stdout, p
    path = run / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 6 and manifest["settings_version"] == 1
    assert manifest["settings"] == dict(given, length="standard", houseNotes="Cite S.Ct.\nPrefer F.Supp.")
    assert manifest["settings_line"] == ("Settings (where they differ from the defaults): audience: law student; "
                                         "house notes were given (not quoted here).")
    assert invoke(VALIDATOR).returncode == 0
    for key, value in (("settings_line", "private"), ("settings_version", True), ("settings_version", 2),
                       ("settings", dict(manifest["settings"], length="private")),
                       ("settings", dict(manifest["settings"], houseNotes=given["houseNotes"])),
                       ("settings", dict(manifest["settings"], houseNotes="private/path")),
                       ("settings", None)):
        write_json(path, dict(manifest, **{key: value}))
        p = invoke(VALIDATOR)
        assert p.returncode and "settings" in p.stdout and "private" not in p.stdout + p.stderr, p
    for key in ("settings", "settings_version", "settings_line"):
        write_json(path, {k: v for k, v in manifest.items() if k != key})
        assert invoke(VALIDATOR).returncode != 0
    print("schema-v6 settings tests passed")


def prepare_audit(run, citation="Test Authority", location="local:test"):
    claim = {
        "id": "C1",
        "proposition": "The governing rule supports the answer.",
        "claim_type": "doctrinal_synthesis",
        "claim_strength": "existence",
        "coverage_cells": ["issue-rule"],
        "importance": "dispositive",
        "status": "supported",
        "supporting_source_ids": ["S1"],
        "adverse_source_ids": [],
        "included_in_memo": True,
        "memo_section": "Analysis",
        "analysis_roles": ["conclusion", "rule_or_synthesis"],
        "draft_anchor": "The governing rule supports the answer.",
    }
    source = {
        "id": "S1",
        "citation": citation,
        "location": location,
        "authority_level": "binding",
        "verification": "direct-full-text",
        "pinpoint": "1",
        "claim_ids": ["C1"],
        "coverage_cells": ["issue-rule"],
        "source_role": "direct_answer",
        "classification_status": "decided",
        "precedential_effect": "majority_holding",
        "distinct_contribution": "Supplies the governing rule.",
    }
    (run / "claim-ledger.jsonl").write_text(json.dumps(claim) + "\n", encoding="utf-8")
    # The archived Node receipt binds the exact ledger bytes, including the final LF.
    (run / "source-ledger.jsonl").write_bytes((json.dumps(source) + "\n").encode("utf-8"))
    manifest_path = run / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["coverage_cells"] = ["issue-rule"]
    manifest["phase"] = "audit"
    manifest["artifacts"]["memo"] = "memo.md"
    for name, gate in manifest["completion_gates"].items():
        if name == "direct_source_audit":
            gate.update({"status": "not_applicable", "evidence": [], "note": ""})
        elif name == "quantifier_audit":
            gate.update(
                {
                    "status": "pass",
                    "evidence": ["artifact:quantifier_audit"],
                    "note": "Reviewed the final memo for quantifier occurrences.",
                }
            )
        elif name == "draft_claim_map":
            gate.update(
                {
                    "status": "pass",
                    "evidence": ["artifact:memo", "claim:C1"],
                    "note": "Final claim anchors checked.",
                }
            )
        else:
            gate.update(
                {
                    "status": "pass",
                    "evidence": ["claim:C1", "source:S1"],
                    "note": "Test evidence.",
                }
            )
    write_json(manifest_path, manifest)
    return manifest, claim


def check_coverage_versions(run, manifest, claim):
    # Coverage can pass before a draft exists. Keep the claim-map gate pending.
    checkpoint = run / "coverage"
    checkpoint.mkdir()
    (checkpoint / "events.jsonl").write_bytes(b"")
    gates = {key: {"status": "pending", "evidence": [], "note": ""}
             for key in manifest["completion_gates"]}
    gates["planned_coverage"] = manifest["completion_gates"]["planned_coverage"]
    cells = ["issue-background", "issue-rule"]
    state = dict(manifest, phase="research", coverage_cells=cells, completion_gates=gates, artifacts={})
    source = json.loads((run / "source-ledger.jsonl").read_text(encoding="utf-8"))

    for schema in (3, 4, 5, 6):
        write_json(checkpoint / "manifest.json", dict(state, schema_version=schema))
        background = dict(source, coverage_cells=["issue-background"],
                          source_role="direct_rule" if schema == 3 else "direct_answer")
        rule = dict(background, id="S2", citation="Rule Authority", location="local:rule",
                    coverage_cells=["issue-rule"])
        # S2 names C1, C1 also names S2, or neither names the other.
        for linked, named, valid in ((False, True, schema < 6), (True, True, True), (False, False, False)):
            row = dict(claim, coverage_cells=cells, supporting_source_ids=["S1", "S2"] if linked else ["S1"])
            rule["claim_ids"] = ["C1"] if named else []
            (checkpoint / "claim-ledger.jsonl").write_bytes((json.dumps(row) + "\n").encode("utf-8"))
            (checkpoint / "source-ledger.jsonl").write_bytes(
                (json.dumps(background) + "\n" + json.dumps(rule) + "\n").encode("utf-8"))
            result = subprocess.run([sys.executable, str(VALIDATOR), str(checkpoint)],
                                    capture_output=True, text=True, encoding="utf-8")
            errors = [line for line in result.stdout.splitlines() if line.startswith("ERROR:")]
            expected = [] if valid else ["ERROR: coverage cell issue-rule lacks directly verified source support"]
            assert result.returncode == int(not valid) and errors == expected, (schema, linked, named, result)


def main() -> int:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        check_settings(root)
        run = root / ".codex-memo" / "runs" / "test"
        memo = run / "memo.md"
        process = subprocess.run(
            [
                sys.executable,
                str(INITIALIZER),
                str(run),
                "--project-dir",
                str(root),
                "--question",
                "What rule governs?",
                "--mode",
                "doctrinal",
                "--effort",
                "standard",
                "--memo-path",
                "memo.md",
                "--session-id", "session",
                "--cutoff", "2026-12-31",
            ],
            capture_output=True,
            text=True, encoding="utf-8",
            check=False,
        )
        assert process.returncode == 0, process.stderr
        check_original_manifest(run / "manifest.json")
        initial = subprocess.run(
            [sys.executable, str(VALIDATOR), str(run)],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        assert initial.returncode == 0, initial.stdout + initial.stderr
        premature = subprocess.run(
            [sys.executable, str(VALIDATOR), str(run), "--require-ready"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        assert premature.returncode == 1
        events = run / "events.jsonl"
        saved_events = events.read_text(encoding="utf-8")
        events.unlink()
        missing_events = subprocess.run(
            [sys.executable, str(VALIDATOR), str(run)],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        assert missing_events.returncode == 1
        assert "events.jsonl" in missing_events.stdout
        assert "Traceback" not in missing_events.stderr
        events.write_text(saved_events, encoding="utf-8")
        memo.write_text(
            "# Test Memo\n\n## Analysis\n\nThe governing rule supports the answer.\n",
            encoding="utf-8",
        )
        manifest, claim = prepare_audit(run)
        check_coverage_versions(run, manifest, claim)
        manifest_path = run / "manifest.json"
        manifest["run_id"] = "6bc9a3bd-cdf4-4afb-9f18-81121fb4e8c3"
        write_json(manifest_path, manifest)
        # Also verify that a receipt from the earlier Node writer remains valid.
        issued = json.loads((HERE / "fixtures" / "schema-v6-link-receipt.json").read_text(encoding="utf-8"))
        memo.write_text(issued["memo"], encoding="utf-8")
        ref = issued["memo"].split("Link check reference: ")[-1].strip().rstrip(".")
        (run / "link-checks").mkdir(exist_ok=True)
        write_json(run / "link-checks" / (ref + ".json"), issued["receipt"])
        valid = subprocess.run(
            [sys.executable, str(VALIDATOR), str(run), "--require-ready"],
            env={**os.environ, "PATH": str(root / "empty-path")},
            capture_output=True,
            text=True, encoding="utf-8",
            check=False,
        )
        assert valid.returncode == 0, valid.stdout + valid.stderr

        def check_state(state, *, strict, code, ready):
            write_json(manifest_path, state)
            cmd = [sys.executable, str(VALIDATOR), str(run)]
            if strict:
                cmd.append("--require-ready")
            result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
            assert result.returncode == code and f"ready={ready}" in result.stdout, result

        # Keep interrupted runs resumable even when all evidence gates passed.
        for status in ("failed", "needs_input", "source_unavailable", "budget_exhausted"):
            stopped = dict(manifest, status=status)
            check_state(stopped, strict=False, code=0, ready="no")
            check_state(stopped, strict=True, code=1, ready="no")
        for phase in ("frame", "research", "verify", "synthesize", "draft"):
            check_state(dict(manifest, phase=phase), strict=True, code=1, ready="no")
        check_state(manifest, strict=False, code=0, ready="no")
        check_state(dict(manifest, phase="deliver"), strict=True, code=0, ready="yes")
        final = dict(manifest, status="complete", phase="deliver", completed_phases=["audit"])
        check_state(final, strict=False, code=0, ready="yes")
        for invalid in (None, "pre-audit", [], ["audit", 1]):
            check_state(dict(final, completed_phases=invalid), strict=True, code=1, ready="no")

        destination = root / "AI Memos" / "New memo.md"

        def publish(state, output=destination, *, limited=False, succeeds=False):
            write_json(manifest_path, state)
            before = output.read_bytes() if output.exists() else None
            option = "--publish-limited" if limited else "--publish"
            if os.name == "posix" and succeeds:
                # Exercise executable sources, a restrictive source and a known mask.
                memo.chmod(0o711 if limited else 0o757)
                old_mask = os.umask(0o027)
            try:
                p = subprocess.run([sys.executable, str(VALIDATOR), str(run), option, str(output)],
                                   capture_output=True, text=True, encoding="utf-8")
            finally:
                if os.name == "posix" and succeeds:
                    os.umask(old_mask)
            if succeeds:
                label = "complete_with_limits" if limited else "complete"
                assert p.returncode == 0 and f"published={label}\n" in p.stdout, p
                assert output.read_bytes() == memo.read_bytes()
                if os.name == "posix":
                    assert output.stat().st_mode & 0o777 == (0o600 if limited else 0o640)
            else:
                assert p.returncode == 1 and "ready=no" in p.stdout and "published=" not in p.stdout, p
                after = output.read_bytes() if output.exists() else None
                assert after == before

        publish(dict(manifest, status="failed"))
        publish(dict(manifest, blockers=["Coverage missing."]))
        publish({k: v for k, v in manifest.items() if k != "link_check_version"})
        publish(manifest, limited=True)
        publish(manifest, output=root / "memo.docx")
        original_memo = memo.read_bytes()
        memo.write_bytes(original_memo + b"\nA late edit.\n")
        publish(manifest)
        # The fixture is written in text mode, so on Windows it already has CRLF endings.
        memo.write_bytes(original_memo.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        publish(manifest, succeeds=True)
        # Rechecking the delivery checkpoint should read the visible copy.
        checkpoint = subprocess.run(
            [sys.executable, str(HERE / "checkpoint_run.py"), str(run), "--phase", "deliver",
             "--complete-phase", "audit", "--status", "complete", "--event", "Published memo",
             "--artifact", f"memo={destination}"], capture_output=True, text=True, encoding="utf-8",
        )
        assert checkpoint.returncode == 0, checkpoint
        published = json.loads(manifest_path.read_text(encoding="utf-8"))
        check_state(published, strict=False, code=0, ready="yes")
        destination.write_bytes(b"User edit")
        check_state(published, strict=False, code=1, ready="no")
        publish(manifest)
        memo.write_bytes(original_memo)
        write_json(manifest_path, manifest)

        def check_rejection(message):
            result = subprocess.run([sys.executable, str(VALIDATOR), str(run)],
                                    capture_output=True, text=True, encoding="utf-8")
            assert result.returncode == 1 and message in result.stdout and "ready=no" in result.stdout, result

        from validate_research_run import markdown_sections
        for heading in ("## Analysis", "Analysis\n--------"):
            nested = heading + "\n\n### Application\n\nResult here.\n\n## Limits\n\nOther text."
            ranges, excluded = markdown_sections(nested)
            start, end = ranges["Analysis"][0]
            token = nested.index("Result here.")
            assert start <= token < end <= nested.index("## Limits")
            assert not any(lo <= token < hi for lo, hi in excluded)
        checked_memo = memo.read_bytes()
        for text in (
            "## Analysis\n\n## Different\n\n" + claim["draft_anchor"],
            "## Analysis\n\nSee here. <!-- " + claim["draft_anchor"] + " -->",
            "## Analysis\n\nOne note.[^1]\n\n[^1]: " + claim["draft_anchor"],
            "## Analysis\n\nExample `" + claim["draft_anchor"] + "`",
            "## Analysis\n\n```\n" + claim["draft_anchor"] + "\n```",
            "```\n## Analysis\n```\n" + claim["draft_anchor"],
        ):
            memo.write_text(text, encoding="utf-8")
            check_rejection("draft_anchor must be in the body")
        memo.write_bytes(checked_memo)
        sources = run / "source-ledger.jsonl"
        original = sources.read_bytes()
        source = json.loads(original)
        sources.write_bytes(json.dumps(dict(source, pinpoint=None)).encode("utf-8"))
        check_rejection("lacks a pinpoint")
        sources.write_bytes(json.dumps(dict(source, claim_ids=[])).encode("utf-8"))
        check_rejection("lacks directly verified support")
        sources.write_bytes(original)
        write_json(manifest_path, dict(manifest, status="complete", phase="draft"))
        check_rejection("complete status requires")
        write_json(manifest_path, manifest)
        memo.write_bytes(checked_memo + b"\nA later edit.\n")
        stale = subprocess.run([sys.executable, str(VALIDATOR), str(run), "--require-ready"],
                               env={**os.environ, "PATH": str(root / "empty-path")}, capture_output=True, text=True, encoding="utf-8")
        assert stale.returncode != 0 and "memo link check:" in stale.stdout, stale.stdout + stale.stderr
        memo.write_bytes(checked_memo)

        # Passing gates must not erase unresolved work or worker failures.
        for field in ('blockers', 'unresolved'):
            manifest[field] = ['Adverse-authority worker failed; coverage is missing.']
            write_json(manifest_path, manifest)
            blocked = subprocess.run(
                [sys.executable, str(VALIDATOR), str(run), '--require-ready'],
                capture_output=True, text=True, encoding="utf-8",
            )
            assert blocked.returncode == 1, blocked.stdout + blocked.stderr
            assert field in blocked.stdout
            # The supported checkpoint path also refuses false completion,
            # leaving the manifest and event log unchanged on rejection.
            before = (manifest_path.read_bytes(), events.read_bytes())
            checkpoint = HERE / 'checkpoint_run.py'
            completed = subprocess.run(
                [sys.executable, str(checkpoint), str(run), '--phase', 'deliver',
                 '--event', 'Attempted delivery', '--status', 'complete'],
                capture_output=True, text=True, encoding="utf-8",
            )
            assert completed.returncode != 0
            assert before == (manifest_path.read_bytes(), events.read_bytes())
            resolution = '--resolve-blocker' if field == 'blockers' else '--resolve-unresolved'
            recovered = subprocess.run(
                [sys.executable, str(checkpoint), str(run), '--phase', 'audit',
                 '--event', 'Worker coverage recovered', resolution, manifest[field][0]],
                capture_output=True, text=True, encoding="utf-8",
            )
            assert recovered.returncode == 0, recovered.stderr
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            assert manifest[field] == []
            recovered_check = subprocess.run(
                [sys.executable, str(VALIDATOR), str(run), '--require-ready'], capture_output=True, text=True, encoding="utf-8",
            )
            assert recovered_check.returncode == 0, recovered_check.stdout + recovered_check.stderr

        manifest.update(status='complete_with_limits', phase='deliver',
                        blockers=['Adverse-authority worker failed.'],
                        unresolved=['Adverse-authority worker failed.'])
        write_json(manifest_path, manifest)
        limited = subprocess.run([sys.executable, str(VALIDATOR), str(run)], capture_output=True, text=True, encoding="utf-8")
        assert limited.returncode == 0, limited.stdout + limited.stderr
        assert 'ready=no' in limited.stdout
        restricted = root / "AI Memos" / "Limited.md"
        publish(manifest, restricted)
        publish(dict(manifest, unresolved=[]), restricted, limited=True)
        publish(manifest, restricted, limited=True, succeeds=True)
        memo.write_bytes(checked_memo + b"\nLater edit.\n")
        publish(manifest, root / "AI Memos" / "Stale.md", limited=True)
        check_rejection("memo link check:")
        memo.write_bytes(checked_memo)
        manifest.update(status='active', phase='audit', blockers=[], unresolved=[])
        write_json(manifest_path, manifest)

        claim["status"] = "disputed"
        claim["supporting_source_ids"] = []
        (run / "claim-ledger.jsonl").write_text(json.dumps(claim) + "\n", encoding="utf-8")
        unsupported = subprocess.run(
            [sys.executable, str(VALIDATOR), str(run), "--require-ready"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        assert unsupported.returncode == 1
        assert "lacks directly verified support" in unsupported.stdout
        claim["adverse_source_ids"] = ["S1"]
        (run / "claim-ledger.jsonl").write_text(json.dumps(claim) + "\n", encoding="utf-8")
        grounded_dispute = subprocess.run(
            [sys.executable, str(VALIDATOR), str(run), "--require-ready"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        assert grounded_dispute.returncode == 0, grounded_dispute.stdout
        claim.update(status="supported", supporting_source_ids=["S1"], adverse_source_ids=[])

        claim["draft_anchor"] = "This text is absent."
        (run / "claim-ledger.jsonl").write_text(json.dumps(claim) + "\n", encoding="utf-8")
        invalid = subprocess.run(
            [sys.executable, str(VALIDATOR), str(run), "--require-ready"],
            capture_output=True,
            text=True, encoding="utf-8",
            check=False,
        )
        assert invalid.returncode == 1
        assert "draft_anchor must occur exactly once" in invalid.stdout

    print("schema-v6 claim-map tests passed")
    return 0


if __name__ == "__main__":
    use_utf8()
    raise SystemExit(main())
