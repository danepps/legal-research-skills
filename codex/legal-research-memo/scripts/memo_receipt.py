"""Verify the finishing command's receipt with the bundled Python runtime."""
import hashlib
import json
from pathlib import Path
import re


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_receipt(run, manifest, memo):
    saved = memo.read_text(encoding="utf-8")
    heads = list(re.finditer(r"^\*\*Links to sources\.\*\*", saved, re.M))
    refs = list(re.finditer(r"^Link check reference: ([a-f0-9]{64})\.$", saved, re.M))
    if len(heads) != 1 or len(refs) != 1 or refs[0].start() < heads[0].start():
        raise ValueError("missing or ambiguous link-check block")
    receipt_file = run / "link-checks" / (refs[0][1] + ".json")
    receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    # The issuing CLI hashes the UTF-8 ledger as read, including its original newlines.
    ledger = run / ((manifest.get("artifacts") or {}).get("source_ledger") or "source-ledger.jsonl")
    pair = [manifest["run_id"], ledger.read_bytes().decode("utf-8")]
    key = digest(json.dumps(pair, ensure_ascii=False, separators=(",", ":")))
    block = saved[heads[0].start():refs[0].end()]
    if not isinstance(receipt, dict) or receipt.get("runKey") != key or receipt.get("block") != block:
        raise ValueError("source ledger or issued link-check block differs")
    if receipt.get("memoHash") != digest(saved):
        raise ValueError("memo changed since its link check; recount with --edited")
