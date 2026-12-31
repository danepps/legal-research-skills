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
        # The shared checker lists all protected hosts in its explanation. A listed
        # example could itself be the refused value, so omit those examples here.
        reasons = [re.split(r" \(the protected hosts are | \(such as |, such as |, as in ", p, maxsplit=1)[0]
                   for p in problems]
        raise ValueError("\n".join(reasons))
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
    # Bare www names otherwise become links in GitHub-flavored Markdown.
    display = f"`{line}`" if "www." in line else line
    footer = re.search(r"^Production details:.*$", text, re.M)
    if not footer:
        if require_footer:
            raise ValueError("missing Production details for the settings disclosure")
        return text
    following = text[footer.end():]
    prefix = line.partition(":")[0] + ":"
    count = text.count(prefix)
    current = following[1:].partition("\n")[0]
    if count == 1 and current == display:
        return text
    if not require_footer and count == 1 and current == line:
        return text[:footer.end()] + "\n" + display + following[1 + len(line):]
    if require_footer or count:
        raise ValueError("the memo must give the exact settings_line just after Production details")
    return text[:footer.end()] + "\n" + display + following
