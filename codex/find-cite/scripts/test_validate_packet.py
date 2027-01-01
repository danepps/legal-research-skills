#!/usr/bin/env python3
"""Offline evidence-gate tests, including scoped historical authorities."""

from copy import deepcopy
from datetime import date
import os
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from validate_packet import validate


def main() -> int:
    packet = {
        "proposition": "The court adopted a historical rule.", "jurisdiction": "United States",
        "requested_count": 1, "status": "ready", "limitations": [],
        "authorities": [{
            "id": "A1", "rank": 1, "type": "case", "citation": "Historical Authority, 1 U.S. 1 (1900)",
            "pinpoint": "2", "url": "https://example.test/opinion",
            "support": {"mode": "paraphrase", "text": "The court adopted the rule."},
            "fit": "primary historical evidence", "limitations": [],
            "verification": {"opened": True, "identity_checked": True, "support_checked": True,
                             "quote_checked": False, "checked_on": date.today().isoformat(),
                             "basis": "offline opinion fixture"},
            "case_context": {"opinion_part": "majority", "current_validity_checked": True,
                             "validity_basis": "Offline validity-check fixture."},
        }],
    }
    assert "breadth" not in packet
    assert not validate(packet, True)
    for breadth in ("leading", "across"):
        assert not validate(dict(packet, breadth=breadth), True)
    for breadth in ("wide", None, []):
        errors = validate(dict(packet, breadth=breadth), False)
        assert any(error.startswith("breadth:") for error in errors)

    pair = deepcopy(packet)
    pair["requested_count"] = 2
    other = deepcopy(pair["authorities"][0])
    pair["authorities"].append(other)
    other.update(id="A2", rank=2, citation="*Short Name*, 1 U. S. 1, 4 (1900) (dissenting)")
    assert any("duplicate citation" in error for error in validate(pair, True))
    for citation in ("Historical Authority, 1 U.S. 5 (1900) (quoting 1 U.S. 1)",
                     "Unreported Order, No. 01 (quoting 1 U.S. 1)",
                     "Unreported Order, No. 01, aff’d, 1 U.S. 1 (1900)"):
        other["citation"] = citation
        assert not validate(pair, True)
    malformed = deepcopy(packet)
    malformed["status"] = []
    first = malformed["authorities"][0]
    first["support"]["mode"] = {}
    first["case_context"]["opinion_part"] = []
    assert len(validate(malformed, True)) >= 3
    first["type"] = {}
    assert any("unsupported authority type" in error for error in validate(malformed, True))

    historical = deepcopy(packet)
    authority = historical["authorities"][0]
    authority["case_context"].update(current_validity_required=False, current_validity_checked=False,
                                     validity_basis="Historical claim only; no current-law reliance.")
    authority["limitations"] = ["Current validity was not checked; offered only as historical evidence."]
    assert not validate(historical, True)

    current = deepcopy(historical)
    current["authorities"][0]["case_context"]["current_validity_required"] = True
    assert any("ready current-law authority" in error for error in validate(current, True))
    current.update(status="limited", limitations=["Current validity remains unchecked."])
    assert not validate(current, False)
    assert validate(current, True)

    undisclosed = deepcopy(historical)
    undisclosed["authorities"][0]["limitations"] = []
    assert any("disclose" in error for error in validate(undisclosed, True))

    quote = deepcopy(packet)
    quote["authorities"][0]["support"]["mode"] = "quote"
    assert any("quote_checked" in error for error in validate(quote, True))
    dissent = deepcopy(packet)
    dissent["authorities"][0]["case_context"]["opinion_part"] = "dissent"
    assert any("nonmajority" in error for error in validate(dissent, True))
    future = deepcopy(packet)
    future["authorities"][0]["verification"]["checked_on"] = "9999-01-01"
    assert any("non-future" in error for error in validate(future, True))

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        authority = packet["authorities"][0]
        (work/"packet.json").write_text(json.dumps(packet), encoding="utf-8")
        evidence = {"A1": {"verified": {"kind": "other", "citationText": authority["citation"],
                                        "textUrl": "https://archive.example/text", "recordUrl": "https://archive.example/record"}}}
        command = [sys.executable, str(Path(__file__).with_name("validate_packet.py")), str(work/"packet.json"),
                   "--require-ready", "--output", str(work/"final.json")]
        legacy = command[:-1] + [str(work/"legacy.json")]
        assert subprocess.run(legacy, capture_output=True).returncode == 0
        old = json.loads((work/"legacy.json").read_text(encoding="utf-8"))["authorities"][0]
        assert old["url"] == old["record_url"] == "" and old["link"]["reason"] == "none_returned"
        (work/"link-evidence.json").write_text(json.dumps(evidence), encoding="utf-8")
        assert subprocess.run(command, capture_output=True, env={**os.environ, "PATH": str(work/"no-node")}).returncode == 0
        delivered = json.loads((work/"final.json").read_text(encoding="utf-8"))["authorities"][0]
        assert (delivered["url"], delivered["record_url"]) == ("https://archive.example/text", "https://archive.example/record")
        evidence["A1"]["verified"]["citationText"] = "Another Tide (2005)"
        (work/"link-evidence.json").write_text(json.dumps(evidence), encoding="utf-8")
        refused = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                 env={**os.environ, "PATH": str(work / "no-node")})
        assert refused.returncode != 0 and "differs" in refused.stderr
    print("find-cite evidence-packet tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
