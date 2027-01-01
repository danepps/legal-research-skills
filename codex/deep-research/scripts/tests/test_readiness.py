"""Regression coverage for evidence readiness and malformed-input boundaries."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from test_scripts import RUN_HELPER, lane_packet, run, source_record


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(value) + "\n").encode("utf-8"))


def claim_record() -> dict[str, object]:
    return {
        "claim_id": "C1", "subquestion": "Core", "coverage_cell": "core",
        "importance": "high", "evidence_needed": "Direct source text",
        "status": "directly_supported", "supporting_source_ids": ["S1"],
        "contrary_source_ids": [], "confidence": "high",
    }


class ReadinessTests(unittest.TestCase):
    def initialize(self, root: Path, depth: str = "focused") -> Path:
        request = root / "input.json"
        write_json(request, {"question": "What does the corpus support?", "depth": depth, "cutoff": "2026-10-19"})
        directory = root / ".codex-memo" / "runs" / "fixture"
        result = run(RUN_HELPER, "init", directory, "--request", request)
        self.assertEqual(result.returncode, 0, result.stderr)
        return directory

    def complete(self, directory: Path, status: str = "complete") -> None:
        source = source_record()
        source["supported_claim_ids"] = ["C1"]
        write_json(directory / "source-ledger.jsonl", source)
        write_json(directory / "claim-ledger.jsonl", claim_record())
        (directory / "report.md").write_text(
            "# Answer\n\nThe corpus supports the conclusion.\n\n"
            "Topic: Fixture\nDate: 2026-10-19\nBy: Codex-gpt-test\n"
            "Production details: tokens unavailable (runtime did not expose exact usage); "
            "elapsed 1 minute; subagents: none\n", encoding="utf-8",
        )
        result = run(RUN_HELPER, "checkpoint", directory, "--event", "audit_complete", "--status", status)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unverified_material_claim_fails_complete_but_allows_disclosed_limits(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = self.initialize(Path(temporary))
            self.complete(directory)
            self.assertEqual(run(RUN_HELPER, "validate", directory).returncode, 0)
            claim = claim_record()
            claim.update(status="unverified", supporting_source_ids=[])
            write_json(directory / "claim-ledger.jsonl", claim)
            source = source_record()
            source.update(verification_status="unverified", relevant_passage_or_data="")
            write_json(directory / "source-ledger.jsonl", source)
            result = run(RUN_HELPER, "validate", directory)
            self.assertEqual(result.returncode, 1)
            self.assertIn("remains unverified", result.stdout)
            self.assertIn("lacks directly verified source support", result.stdout)
            (directory / "unresolved.md").write_text("C1 could not be verified; the report discloses this limit.\n", encoding="utf-8")
            run(RUN_HELPER, "checkpoint", directory, "--event", "limits_disclosed", "--status", "complete_with_limits")
            limited = run(RUN_HELPER, "validate", directory)
            self.assertEqual(limited.returncode, 0, limited.stdout + limited.stderr)
            self.assertIn("remains unverified", limited.stdout)
            (directory / "unresolved.md").write_bytes(b" \n")
            blank = run(RUN_HELPER, "validate", directory)
            self.assertEqual(blank.returncode, 1)
            self.assertIn("nonempty unresolved.md", blank.stdout)

    def test_disputed_claim_can_be_grounded_in_direct_adverse_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = self.initialize(Path(temporary))
            self.complete(directory)
            claim = claim_record()
            claim.update(status="disputed", supporting_source_ids=[], contrary_source_ids=["S1"])
            write_json(directory / "claim-ledger.jsonl", claim)
            result = run(RUN_HELPER, "validate", directory)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_references_checked_when_either_ledger_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = self.initialize(Path(temporary))
            self.complete(directory)
            (directory / "source-ledger.jsonl").write_text("\n", encoding="utf-8")
            result = run(RUN_HELPER, "validate", directory)
            self.assertEqual(result.returncode, 1)
            self.assertIn("references unknown source S1", result.stdout)
            self.assertIn("no source records", result.stdout)
            source = source_record()
            source["supported_claim_ids"] = ["C1"]
            write_json(directory / "source-ledger.jsonl", source)
            (directory / "claim-ledger.jsonl").unlink()
            result = run(RUN_HELPER, "validate", directory)
            self.assertEqual(result.returncode, 1)
            self.assertIn("references unknown claim C1", result.stdout)

    def test_checkpoint_requires_state_and_nonblank_claim_importance(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = self.initialize(Path(temporary), "standard")
            # Work can start before there is a claim to record.
            result = run(RUN_HELPER, "validate", directory)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            write_json(directory / "source-ledger.jsonl", source_record())
            claim = claim_record()
            del claim["importance"]
            for row in (claim, dict(claim, importance="  "), dict(claim, importance=None)):
                with self.subTest(row=row):
                    write_json(directory / "claim-ledger.jsonl", row)
                    result = run(RUN_HELPER, "validate", directory)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("importance", result.stdout)
            write_json(directory / "claim-ledger.jsonl", claim_record())
            write_json(directory / "run-state.json", {})
            result = run(RUN_HELPER, "validate", directory)
            self.assertEqual(result.returncode, 1)
            self.assertIn("missing or empty run state", result.stdout)

    def test_unsupported_claim_cannot_hide_in_importance_or_borrow_a_source(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = self.initialize(Path(temporary))
            self.complete(directory)
            write_json(directory / "source-ledger.jsonl", source_record())
            for importance in (" Low ", "CONTEXTUAL"):
                write_json(directory / "claim-ledger.jsonl", dict(claim_record(), importance=importance))
                result = run(RUN_HELPER, "validate", directory)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for importance in ("high", "load-bearing (low confidence)"):
                write_json(directory / "claim-ledger.jsonl", dict(claim_record(), importance=importance))
                result = run(RUN_HELPER, "validate", directory)
                self.assertEqual(result.returncode, 1)
                self.assertIn("lacks directly verified source support", result.stdout)

    def test_compact_receipts_preserve_full_records_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = self.initialize(root)
            task = "Read the source and record contrary passages."
            lane = dict(lane_id="first", stage="read", task=task, role="research_balanced")
            write_json(root / "lanes.json", {"lanes": [lane]})
            result = run(RUN_HELPER, "lanes-init", directory, "--lanes", root / "lanes.json", "--compact")
            self.assertEqual(json.loads(result.stdout)["lane_ids"], ["first"])
            self.assertNotIn(task, result.stdout)
            self.assertIn(task, run(RUN_HELPER, "lanes-next", directory).stdout)
            started = run(RUN_HELPER, "lane-start", directory, "first", "--compact")
            self.assertEqual(json.loads(started.stdout)["status"], "running")
            full = json.loads(run(RUN_HELPER, "resume", directory).stdout)
            short = json.loads(run(RUN_HELPER, "resume", directory, "--compact").stdout)
            self.assertEqual(short["state"], full["state"])
            self.assertEqual(short["running_lane_ids"], ["first"])
            self.assertNotIn("artifacts", short)
            self.assertIn("artifacts", full)
            command = [RUN_HELPER, "lane-finish", directory, "first", "--compact"]
            self.assertNotEqual(run(*command, "--status", "completed").returncode, 0)
            result = run(*command, "--status", "blocked", "--reason", "inaccessible")
            self.assertEqual(json.loads(result.stdout)["exit_reason"], "inaccessible")

    def test_verification_lane_requires_actual_assigned_claim_verdict(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = self.initialize(root, "standard")
            lanes = [
                {"lane_id": "discover", "stage": "discovery", "role": "research_mechanical", "task": "Find sources"},
                {"lane_id": "read", "stage": "read", "role": "research_balanced", "task": "Read sources", "dependencies": ["discover"]},
                {"lane_id": "verify", "stage": "verification", "role": "research_balanced", "task": "Verify C1", "dependencies": ["read"], "claim_ids": ["C1"]},
                {"lane_id": "audit", "stage": "mechanical_audit", "role": "research_mechanical", "task": "Check records", "dependencies": ["read"]},
            ]
            lane_file = root / "lanes.json"
            write_json(lane_file, {"lanes": lanes})
            result = run(RUN_HELPER, "lanes-init", directory, "--lanes", lane_file)
            self.assertEqual(result.returncode, 0, result.stderr)
            for lane in lanes:
                lane_id, stage = lane["lane_id"], lane["stage"]
                self.assertEqual(run(RUN_HELPER, "lane-start", directory, lane_id).returncode, 0)
                path = directory / "packets" / stage / f"{lane_id}.json"
                packet = lane_packet(lane_id, stage)
                write_json(path, packet)
                if stage == "verification":
                    empty = run(RUN_HELPER, "lane-finish", directory, lane_id, "--status", "completed", "--output", path)
                    self.assertEqual(empty.returncode, 1)
                    self.assertIn("lacks one valid verdict", empty.stderr)
                    packet["claims"] = [{"claim_id": "C1", "verdict": []}]
                    write_json(path, packet)
                    malformed = run(RUN_HELPER, "lane-finish", directory, lane_id, "--status", "completed", "--output", path)
                    self.assertEqual(malformed.returncode, 1)
                    self.assertNotIn("Traceback", malformed.stderr)
                    packet["claims"] = [{"claim_id": "C1", "verdict": "supported"}]
                    write_json(path, packet)
                result = run(RUN_HELPER, "lane-finish", directory, lane_id, "--status", "completed", "--output", path)
                self.assertEqual(result.returncode, 0, result.stderr)
            self.complete(directory)
            for name in ("plan.md", "evidence-table.md"):
                (directory / name).write_text("Fixture evidence recorded.\n", encoding="utf-8")
            write_json(directory / "cost-report.json", {"tokens": "unavailable"})
            result = run(RUN_HELPER, "validate", directory)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            manifest_path = directory / "lane-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            verification = next(row for row in manifest["lanes"] if row["lane_id"] == "verify")
            # A missing registration must fail even if the packet itself is intact.
            discovery = next(row for row in manifest["lanes"] if row["lane_id"] == "discover")
            registered = discovery.pop("packet_sha256")
            write_json(manifest_path, manifest)
            result = run(RUN_HELPER, "validate", directory)
            self.assertEqual(result.returncode, 1)
            self.assertIn("missing registered packet_sha256", result.stdout)
            discovery["packet_sha256"] = registered
            write_json(manifest_path, manifest)

            path = directory / verification["output_path"]
            packet = json.loads(path.read_text(encoding="utf-8"))
            for verdict in ("adverse", "uncertain"):
                packet["claims"][0]["verdict"] = verdict
                write_json(path, packet)
                altered = run(RUN_HELPER, "validate", directory)
                self.assertIn("hash differs", altered.stdout)
                verification["packet_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                write_json(manifest_path, manifest)
                contested = run(RUN_HELPER, "validate", directory)
                self.assertEqual(contested.returncode, 1)
                self.assertIn("verification-resolution.json", contested.stdout)
            resolution = {"claim_id": "C1", "basis": "Reopened p. 1", "disposition": "confirmed_after_lead_review"}
            for ids in ([], ["missing"], ["S1"]):
                write_json(directory / "verification-resolution.json", {"resolutions": [dict(resolution, source_ids=ids)]})
                result = run(RUN_HELPER, "validate", directory)
                self.assertEqual(result.returncode, 0 if ids == ["S1"] else 1, result.stdout + result.stderr)

            resolution["source_ids"] = ["S1"]
            for entries in ([resolution, resolution], [dict(resolution, disposition=[])],
                            [dict(resolution, disposition="disputed")], [dict(resolution, basis=" ")]):
                write_json(directory / "verification-resolution.json", {"resolutions": entries})
                rejected = run(RUN_HELPER, "validate", directory)
                self.assertEqual(rejected.returncode, 1)
                self.assertIn("resolution", rejected.stdout)
                self.assertNotIn("Traceback", rejected.stderr)

            # A legitimately partial packet may omit a claim, but that assignment
            # must not count as completed review at the delivery gate.
            manifest_path = directory / "lane-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            verification = next(lane for lane in manifest["lanes"] if lane["lane_id"] == "verify")
            verification.update(status="partial", required=False)
            path = directory / verification["output_path"]
            write_json(path, lane_packet("verify", "verification", "partial"))
            verification["packet_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            write_json(manifest_path, manifest)
            result = run(RUN_HELPER, "validate", directory)
            self.assertEqual(result.returncode, 1)
            self.assertIn("material claims lack registered verification lanes", result.stdout)
            (directory / "unresolved.md").write_text("C1 independent verification remains incomplete.\n", encoding="utf-8")
            run(RUN_HELPER, "checkpoint", directory, "--event", "limits_disclosed", "--status", "complete_with_limits")
            limited = run(RUN_HELPER, "validate", directory)
            self.assertEqual(limited.returncode, 0, limited.stdout + limited.stderr)

            # Even a limited standard delivery needs actual claims.
            write_json(directory / "source-ledger.jsonl", source_record())
            (directory / "claim-ledger.jsonl").write_bytes(b" \n")
            result = run(RUN_HELPER, "validate", directory)
            self.assertEqual(result.returncode, 1)
            self.assertIn("completed standard/deep run has no claim records", result.stdout)

    def test_rejects_impossible_dates_nonfinite_budgets_and_missing_authorization_basis(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = {"question": "Bounded review", "depth": "focused", "cutoff": "2026-10-19"}
            for label, changes, message in (
                ("date", {"cutoff": "2026-99-99"}, "valid YYYY-MM-DD"),
                ("nan", {"budgets": {"tool_calls": float("nan")}}, "finite nonnegative"),
                ("infinity", {"budgets": {"tool_calls": float("inf")}}, "finite nonnegative"),
                ("basis", {"depth": "deep", "plan_accepted": True}, "plan_authorization_basis"),
            ):
                path = root / f"{label}.json"
                write_json(path, {**base, **changes})
                result = run(RUN_HELPER, "init", root / label, "--request", path)
                self.assertEqual(result.returncode, 1, label)
                self.assertIn(message, result.stderr)
            directory = self.initialize(root)
            prior_state = (directory / "run-state.json").read_bytes()
            result = run(RUN_HELPER, "checkpoint", directory, "--event", "invalid_usage", "--usage", '{"tool_calls": NaN}')
            self.assertEqual(result.returncode, 1)
            self.assertEqual((directory / "run-state.json").read_bytes(), prior_state)


if __name__ == "__main__":
    unittest.main()
