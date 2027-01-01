"""Read and verify the memo link receipt. Hash the ledger with its original line endings."""
import hashlib
import json
import re


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compact_json(value):
    # JSON.stringify escapes an unpaired surrogate, including one at a UTF-16 truncation boundary.
    return re.sub(r"[\ud800-\udfff]", lambda m: "\\u%04x" % ord(m[0]),
                  json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def digest_json(value):
    return digest(compact_json(value))


def ledger_identity(run, manifest):
    ledger = run / ((manifest.get("artifacts") or {}).get("source_ledger") or "source-ledger.jsonl")
    text = ledger.read_bytes().decode("utf-8")
    identity = [manifest["run_id"], text]
    if manifest.get("settings_line"):
        # Bind all the choices, even a change from one set of house notes to
        # another with the same disclosure. Keep their text out of the receipt.
        identity.extend([manifest["settings_version"], sorted(manifest["settings"].items())])
    return text, digest_json(identity)


def block_span(saved):
    heads = list(re.finditer(r"^\*\*Links to sources\.\*\*", saved, re.M))
    refs = list(re.finditer(r"^Link check reference: ([a-f0-9]{64})\.$", saved, re.M))
    if len(heads) != 1 or len(refs) != 1 or refs[0].start() < heads[0].start():
        raise ValueError("missing or ambiguous link-check block")
    return heads[0].start(), refs[0].end(), refs[0][1]


def issued_block(run, key, saved):
    start, end, ref = block_span(saved)
    path = run / "link-checks" / (ref + ".json")
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(receipt, dict) or receipt.get("runKey") != key or receipt.get("block") != saved[start:end]:
        raise ValueError("source ledger or issued link-check block differs")
    return receipt, start, end


def verify_hash(receipt, saved):
    if receipt.get("memoHash") != digest(saved):
        raise ValueError("memo changed since its link check; recount with --edited")


def check_receipt(run, manifest, memo):
    # The receipt uses universal newlines. Retain the exact checked bytes for
    # publication so an edit after validation cannot change the delivered copy.
    original = memo.read_bytes()
    saved = original.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    if manifest.get("settings_line"):
        from run_settings import validated_settings, with_settings_line
        validated_settings(manifest)
        with_settings_line(saved, manifest["settings_line"], require_footer=True)
    _, key = ledger_identity(run, manifest)
    receipt, _, _ = issued_block(run, key, saved)
    verify_hash(receipt, saved)
    return original
