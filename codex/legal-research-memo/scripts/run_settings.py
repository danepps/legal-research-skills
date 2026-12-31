"""Freeze the shared research settings and check them again on resume and delivery."""
import json
import re

import skill_settings


SKILL = "legal-research"
FIELDS = ("settings", "settings_version", "settings_line")


def freeze_settings(given):
    definition = skill_settings.load_definition()
    settings, problems = skill_settings.check(SKILL, given, definition)
    if problems:
        # Omit the example object in case it repeats the refused value.
        raise ValueError("\n".join(p.partition(", as in ")[0] for p in problems))
    return {
        "settings": settings,
        "settings_version": definition["version"],
        "settings_line": skill_settings.settings_line(SKILL, settings, definition),
    }


def read_settings(path):
    try:
        given = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        raise ValueError("settings must be a readable UTF-8 JSON file") from None
    return freeze_settings(given)


def validated_settings(manifest):
    """No settings fields is the original schema v6. Otherwise require all three."""
    if not any(key in manifest for key in FIELDS):
        return {}
    expected = freeze_settings(manifest.get("settings"))
    for key, value in expected.items():
        if type(manifest.get(key)) is not type(value) or manifest[key] != value:
            raise ValueError(f"manifest {key} does not match the normalized settings and definition")
    return expected["settings"]


def with_settings_line(text, line, *, require_footer=False):
    """Insert the disclosure at finish. At delivery it must already be in the footer."""
    if not line:
        return text
    footer = re.search(r"^Production details:.*$", text, re.M)
    if not footer:
        if require_footer:
            raise ValueError("missing Production details for the settings disclosure")
        return text
    following = text[footer.end():]
    prefix = line.partition(":")[0] + ":"
    count = text.count(prefix)
    current = following[1:].partition("\n")[0]
    if count == 1 and current == line:
        return text
    if require_footer or count:
        raise ValueError("the memo must give the exact settings_line just after Production details")
    return text[:footer.end()] + "\n" + line + following
