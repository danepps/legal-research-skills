#!/usr/bin/env python3
"""One-time setup helper for the legal-research plugin. Stdlib only.

The model runs this so the user never edits a configuration file by hand.

    python3 setup.py status
        Print a JSON report: Python version, the command that starts Python
        (python_command: python3, python or py -3), whether the CourtListener token is
        present and actually works, whether WebFetch/WebSearch are pre-allowed,
        whether a Zotero MCP server is configured and uvx is installed, and
        whether git and pdftotext are on the PATH. Read-only.

    python3 setup.py courtlistener <token>
        Save a CourtListener API token to ~/.config/courtlistener/token (mode
        600), which every runtime's scripts read, then confirm it works with a
        live lookup. Prints JSON. Exit 0 only if the lookup succeeded. If a
        COURTLISTENER_API_TOKEN or COURTLISTENER_TOKEN environment variable
        holds a different token, the scripts will keep using that one; the JSON
        then carries "effective": false and a "warning" naming the variable.

    python3 setup.py source-folder <directory>
        Save one absolute path in ~/.config/legal-research/source-folder, shared
        by both public plugins. Checks the directory exists; never reads its
        contents. No Claude configuration, network, or installation is involved.

    python3 setup.py allow-web
        Add "WebFetch" and "WebSearch" to permissions.allow in
        ~/.claude/settings.json, merging with whatever is there. Prints JSON.

    python3 setup.py enable-workflows
        Set "enableWorkflows": true in ~/.claude/settings.json, the same key the
        Dynamic workflows row in /config writes. Needed on a Claude Pro plan for
        cite-check, proofread, and legal-research; harmless elsewhere. Prints JSON.

    python3 setup.py auto-update on|off|status
        Turn background updates of this plugin on or off, or report their state.
        Claude Code updates a plugin automatically when the marketplace it came
        from has auto-update on; for a third-party marketplace such as danepps
        that is off unless set. The switch is the documented "autoUpdate" field
        on the marketplace's entry under extraKnownMarketplaces in
        ~/.claude/settings.json (the same field the Enable auto-update choice
        under /plugin > Marketplaces writes), which takes precedence over the
        copy in ~/.claude/plugins/known_marketplaces.json. "on" and "off" write
        that field, creating the entry from the registry's source if settings
        lack one, and refuse (exit 1) when the marketplace is registered
        nowhere. "status" is read-only. Every form prints the resulting state,
        including DISABLE_UPDATES-style variables that switch the whole update
        pass off. Takes effect in the next session.

    python3 setup.py zotero --key <api-key> --library-id <id> [--type user|group] [--name zotero]
        Register a Zotero MCP server (uvx zotero-mcp) under mcpServers in
        ~/.claude.json, merging with the existing file. Refuses to overwrite an
        entry of the same name unless --replace is given. Takes effect in the
        next session. Prints JSON.

Every writer makes a timestamped backup (<file>.bak-YYYYmmdd-HHMMSS) before it
rewrites a JSON file, and never removes keys it did not add. Files are replaced
atomically through a 0600 temp file; a rewritten file keeps its mode, and the
two that hold credentials (the token file, and ~/.claude.json once it carries a
Zotero key) are kept at 0600.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HOME = os.path.expanduser("~")
TOKEN_FILE = os.path.join(HOME, ".config", "courtlistener", "token")
SOURCE_FOLDER_FILE = os.path.join(HOME, ".config", "legal-research", "source-folder")
SETTINGS = os.path.join(HOME, ".claude", "settings.json")
CLAUDE_JSON = os.path.join(HOME, ".claude.json")
KNOWN_MARKETPLACES = os.path.join(HOME, ".claude", "plugins", "known_marketplaces.json")
INSTALLED_PLUGINS = os.path.join(HOME, ".claude", "plugins", "installed_plugins.json")
MARKETPLACE = "danepps"
PLUGIN = "legal-research"
# Documented at https://code.claude.com/docs/en/plugins/loading#when-auto-update-runs:
# any of these set to 1 turns the whole plugin auto-update pass off unless the last is set.
AUTOUPDATE_OFF_VARS = ("DISABLE_UPDATES", "DISABLE_AUTOUPDATER", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC")
AUTOUPDATE_FORCE_VAR = "FORCE_AUTOUPDATE_PLUGINS"
CL_API = "https://www.courtlistener.com/api/rest/v4/citation-lookup/"
PROBE_CITE = "347 U.S. 483"
PROBE_NAME = "Brown v. Board of Education"


# ----------------------------------------------------------------- helpers
def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), None
    except FileNotFoundError:
        return {}, None
    except (OSError, ValueError) as e:
        return None, f"{path}: {e}"


def atomic_write(path, text, private=False):
    """Write text through a same-directory temp file, then rename it over path.

    The temp file is created 0600 (never world-readable, even for an instant), and
    the result keeps the destination's existing mode. A new file gets 0600 when
    private, else the umask default. A private file (a credential file) never keeps
    group or other bits, so a 0600 file stays 0600 and a looser one is tightened.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        mode = stat.S_IMODE(os.stat(path).st_mode)
    except FileNotFoundError:
        mode = None
    tmp = f"{path}.tmp-{os.getpid()}"
    create_mode = 0o666 if (mode is None and not private) else 0o600   # umask applies
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, create_mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        if mode is not None:
            os.chmod(tmp, mode & ~0o077 if private else mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_json(path, data, private=False):
    backup = None
    if os.path.exists(path):
        backup = f"{path}.bak-{time.strftime('%Y%m%d-%H%M%S')}"
        shutil.copy2(path, backup)                     # copy2 keeps the file's mode
        if private:
            os.chmod(backup, stat.S_IMODE(os.stat(backup).st_mode) & ~0o077)
    atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", private=private)
    return backup


def on_path(cmd):
    return shutil.which(cmd) is not None


def python_version():
    v = sys.version_info
    return {"version": f"{v.major}.{v.minor}.{v.micro}", "ok": (v.major, v.minor) >= (3, 11)}


# The names a Python may answer to (WIN3). A python.org install on Windows gives `python` and
# `py`, and the `python3` found there is usually the Microsoft Store alias, a file that exists
# but does not start Python; so each is started and asked for its version, not looked up on
# PATH. Same order and rule as hooks/scripts/run_hook.sh.
PYTHON_COMMANDS = ("python3", "python", "py -3")


def probe_python(command):
    """The version a command reports, as (major, minor, micro), or None if it does not start.
    command: a name from PYTHON_COMMANDS, or an argument list."""
    try:
        p = subprocess.run((command if isinstance(command, list) else command.split()) + ["-I", "-S", "-c",
                                              "import sys; sys.stdout.write('%d.%d.%d' % sys.version_info[:3])"],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    parts = p.stdout.strip().split(b".")
    if p.returncode != 0 or len(parts) != 3 or not all(x.isdigit() for x in parts):
        return None
    return tuple(int(x) for x in parts)


def python_command():
    """The command the skills should run Python with: the first of PYTHON_COMMANDS that starts
    and reports 3.11 or later; failing that, the first that reports any Python 3 (ok false);
    failing that, None."""
    found = {c: probe_python(c) for c in PYTHON_COMMANDS}
    fmt = lambda v: "%d.%d.%d" % v if v else None
    for c, v in found.items():
        if v and v[:2] >= (3, 11):
            return {"command": c, "version": fmt(v), "ok": True,
                    "tried": {k: fmt(x) for k, x in found.items()}}
    for c, v in found.items():
        if v and v[0] == 3:
            return {"command": c, "version": fmt(v), "ok": False,
                    "tried": {k: fmt(x) for k, x in found.items()}}
    return {"command": None, "version": None, "ok": False,
            "tried": {k: fmt(x) for k, x in found.items()}}


TOKEN_ENV_VARS = ("COURTLISTENER_API_TOKEN", "COURTLISTENER_TOKEN")


def token_env_var():
    """The environment variable that currently supplies a token, or None. Same order
    as check_cite.py, which also prefers the environment over the token file."""
    for var in TOKEN_ENV_VARS:
        if os.environ.get(var, "").strip():
            return var
    return None


def courtlistener_token():
    var = token_env_var()
    if var:
        return os.environ[var].strip(), f"environment variable {var}"
    try:
        with open(TOKEN_FILE, encoding="utf-8") as f:
            tok = f.read().strip()
            if tok:
                return tok, TOKEN_FILE
    except OSError:
        pass
    return None, None


def env_override_warning(var, saved_token):
    """Explain that an environment variable, not the file just written, supplies the
    token the scripts will use, and where that variable most likely comes from.
    Nothing is rewritten; the user decides."""
    settings, _ = read_json(SETTINGS)
    env_block = (settings or {}).get("env") if isinstance(settings, dict) else None
    if isinstance(env_block, dict) and var in env_block:
        where = f"the \"env\" block of {SETTINGS}"
    else:
        where = (f"your shell profile (~/.zshrc, ~/.zprofile, ~/.bash_profile or ~/.bashrc, "
                 f"wherever {var} is exported) or the \"env\" block of {SETTINGS}")
    same = os.environ.get(var, "").strip() == saved_token
    if same:
        return None
    return (f"the environment variable {var} is set and takes precedence over "
            f"{TOKEN_FILE}, so the scripts will keep using the older token it holds, not "
            f"the one just saved. It most likely comes from {where}. Remove it or set it "
            f"to the new token there; this script does not change that configuration.")


def probe_courtlistener(token):
    """Look up Brown v. Board. Returns (ok, detail)."""
    data = urllib.parse.urlencode({"text": PROBE_CITE}).encode()
    req = urllib.request.Request(
        CL_API, data=data,
        headers={"User-Agent": "legal-research-skill/setup", "Authorization": f"Token {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            results = json.load(resp)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False, f"CourtListener rejected the token (HTTP {e.code}); check it was copied whole"
        return False, f"CourtListener returned HTTP {e.code}"
    except (urllib.error.URLError, OSError) as e:
        return False, f"could not reach CourtListener: {e}"
    for r in results if isinstance(results, list) else []:
        for c in r.get("clusters") or []:
            if PROBE_NAME.lower() in (c.get("case_name") or "").lower():
                return True, f"token works: {PROBE_CITE} resolved to {c.get('case_name')}"
    return False, "token accepted but the probe citation did not resolve; try again later"


def web_allowed(settings):
    allow = ((settings or {}).get("permissions") or {}).get("allow") or []
    return {"WebFetch": "WebFetch" in allow, "WebSearch": "WebSearch" in allow}


def workflows_enabled(settings):
    """None = unset (on for Max/Team/Enterprise, off for Pro); else the explicit value."""
    return (settings or {}).get("enableWorkflows")


def zotero_servers(cfg):
    out = {}
    for name, s in ((cfg or {}).get("mcpServers") or {}).items():
        if not isinstance(s, dict):
            continue
        env = s.get("env") or {}
        if "ZOTERO_API_KEY" in env or "zotero" in (s.get("command") or "") or any("zotero" in str(a) for a in s.get("args") or []):
            out[name] = {
                "command": " ".join([s.get("command") or ""] + [str(a) for a in s.get("args") or []]).strip(),
                "library_type": env.get("ZOTERO_LIBRARY_TYPE", "user"),
                "library_id_set": bool(env.get("ZOTERO_LIBRARY_ID")),
            }
    return out


def _var_set(name, settings):
    """True if an environment variable is set (process environment first, then the
    "env" block of settings.json, which Claude Code exports to every session)."""
    val = os.environ.get(name)
    if val is None:
        val = ((settings or {}).get("env") or {}).get(name)
    if val is None:
        return False
    return str(val).strip().lower() not in ("", "0", "false", "no")


def plugin_install(installed):
    """The user-scope install record of this plugin from this marketplace, if any."""
    records = ((installed or {}).get("plugins") or {}).get(f"{PLUGIN}@{MARKETPLACE}") or []
    if isinstance(records, dict):            # older single-record layout
        records = [records]
    for r in records:
        if isinstance(r, dict):
            return {"installed": True, "version": r.get("version"), "scope": r.get("scope")}
    return {"installed": False, "version": None, "scope": None}


def auto_update_state(settings, known, installed):
    """Resolve whether the danepps marketplace auto-updates, following the documented
    precedence: the settings entry's autoUpdate, then the registry entry's, then the
    default (off for a third-party marketplace). Reads only the user settings file and
    the per-user registry; a managed or project settings file that also declares the
    marketplace would take precedence and is not consulted, which the "scope" says."""
    s_entry = ((settings or {}).get("extraKnownMarketplaces") or {}).get(MARKETPLACE)
    k_entry = (known or {}).get(MARKETPLACE)
    s_val = s_entry.get("autoUpdate") if isinstance(s_entry, dict) else None
    k_val = k_entry.get("autoUpdate") if isinstance(k_entry, dict) else None
    registered = isinstance(s_entry, dict) or isinstance(k_entry, dict)
    if not registered:
        effective, source = "not registered", None
    elif isinstance(s_val, bool):
        effective, source = ("on" if s_val else "off"), f"extraKnownMarketplaces in {SETTINGS}"
    elif isinstance(k_val, bool):
        effective, source = ("on" if k_val else "off"), KNOWN_MARKETPLACES
    else:
        effective, source = "off", "default for a third-party marketplace"
    blocked_by = [] if _var_set(AUTOUPDATE_FORCE_VAR, settings) else [v for v in AUTOUPDATE_OFF_VARS if _var_set(v, settings)]
    if blocked_by and effective == "on":
        effective = "off"
    return {
        "marketplace": MARKETPLACE,
        "registered": registered,
        "settings_entry_present": isinstance(s_entry, dict),
        "settings_value": s_val if isinstance(s_val, bool) else None,
        "registry_value": k_val if isinstance(k_val, bool) else None,
        "effective": effective,
        "effective_source": source,
        "blocked_by": blocked_by,
        "plugin": plugin_install(installed),
        "scope": "user settings and the per-user registry; a managed or project settings file "
                 "that also declares this marketplace takes precedence and was not read",
    }


# ---------------------------------------------------------------- commands
def cmd_status(_args):
    settings, s_err = read_json(SETTINGS)
    cfg, c_err = read_json(CLAUDE_JSON)
    known, k_err = read_json(KNOWN_MARKETPLACES)
    installed, i_err = read_json(INSTALLED_PLUGINS)
    token, source = courtlistener_token()
    cl = {"configured": token is not None, "source": source, "works": None, "detail": None,
          "token_file_present": os.path.isfile(TOKEN_FILE)}
    if token:
        cl["works"], cl["detail"] = probe_courtlistener(token)
    var = token_env_var()
    if var and cl["token_file_present"]:
        try:
            with open(TOKEN_FILE, encoding="utf-8") as f:
                cl["env_overrides_file"] = f.read().strip() != token
        except OSError:
            pass
    report = {
        "python": python_version(),
        "python_command": python_command(),
        "courtlistener": cl,
        "web_permissions": web_allowed(settings),
        "enableWorkflows": workflows_enabled(settings),
        "zotero": {"uvx_installed": on_path("uvx"), "servers": zotero_servers(cfg)},
        "source_folder": source_folder_status(),
        "auto_update": auto_update_state(settings, known, installed),
        "git_installed": on_path("git"),
        "pdftotext_installed": on_path("pdftotext"),
        "files": {"settings": SETTINGS, "claude_json": CLAUDE_JSON, "token_file": TOKEN_FILE,
                  "source_folder_file": SOURCE_FOLDER_FILE,
                  "known_marketplaces": KNOWN_MARKETPLACES, "installed_plugins": INSTALLED_PLUGINS},
        "errors": [e for e in (s_err, c_err, k_err, i_err) if e],
    }
    print(json.dumps(report, indent=2))
    return 0


def source_folder_status():
    result = {"configured": False, "setting_file": SOURCE_FOLDER_FILE, "path": None, "exists": False}
    try:
        with open(SOURCE_FOLDER_FILE, encoding="utf-8") as stream:
            value = stream.read().strip()
        if not value or len(value.splitlines()) != 1 or not os.path.isabs(os.path.expanduser(value)):
            raise ValueError("setting must hold one absolute folder path")
        result.update(configured=True, path=value, exists=os.path.isdir(os.path.expanduser(value)))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as exc:
        result["error"] = str(exc)
    return result


def cmd_source_folder(args):
    if len(args) != 1 or not args[0].strip() or "\n" in args[0] or "\r" in args[0]:
        print("usage: setup.py source-folder <directory>", file=sys.stderr)
        return 2
    path = os.path.abspath(os.path.expanduser(args[0]))
    if not os.path.isdir(path):
        print("source folder is not an existing directory", file=sys.stderr)
        return 2
    if os.path.islink(SOURCE_FOLDER_FILE):
        print("refusing a symlink source-folder setting", file=sys.stderr)
        return 2
    try:
        backup = None
        if os.path.exists(SOURCE_FOLDER_FILE):
            backup = f"{SOURCE_FOLDER_FILE}.bak-{time.time_ns()}"
            shutil.copy2(SOURCE_FOLDER_FILE, backup)
        atomic_write(SOURCE_FOLDER_FILE, path + "\n", private=True)
    except OSError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "source_folder": source_folder_status(), "backup": backup}))
    return 0


def cmd_courtlistener(args):
    if len(args) != 1 or not args[0].strip():
        print("usage: setup.py courtlistener <token>", file=sys.stderr)
        return 2
    token = args[0].strip().strip('"').strip("'")
    ok, detail = probe_courtlistener(token)
    if not ok:
        print(json.dumps({"saved": False, "works": False, "detail": detail}))
        return 1
    atomic_write(TOKEN_FILE, token + "\n", private=True)
    # Re-resolve the way check_cite.py will: an environment variable beats the file.
    effective, source = courtlistener_token()
    report = {"saved": True, "works": True, "path": TOKEN_FILE, "detail": detail,
              "effective": effective == token, "effective_source": source}
    var = token_env_var()
    warning = env_override_warning(var, token) if var else None
    if warning:
        report["warning"] = warning
        print(f"warning: {warning}", file=sys.stderr)
    print(json.dumps(report))
    return 0


def cmd_allow_web(_args):
    settings, err = read_json(SETTINGS)
    if settings is None:
        print(json.dumps({"ok": False, "detail": err}))
        return 1
    perms = settings.setdefault("permissions", {})
    allow = perms.setdefault("allow", [])
    added = [t for t in ("WebFetch", "WebSearch") if t not in allow]
    backup = None
    if added:
        allow.extend(added)
        backup = write_json(SETTINGS, settings)
    print(json.dumps({"ok": True, "added": added, "backup": backup, "path": SETTINGS}))
    return 0


def cmd_enable_workflows(_args):
    settings, err = read_json(SETTINGS)
    if settings is None:
        print(json.dumps({"ok": False, "detail": err}))
        return 1
    changed = settings.get("enableWorkflows") is not True
    backup = None
    if changed:
        settings["enableWorkflows"] = True
        backup = write_json(SETTINGS, settings)
    print(json.dumps({"ok": True, "changed": changed, "backup": backup, "path": SETTINGS,
                      "note": "takes effect in the next Claude Code session"}))
    return 0


def cmd_auto_update(args):
    if len(args) != 1 or args[0] not in ("on", "off", "status"):
        print("usage: setup.py auto-update on|off|status", file=sys.stderr)
        return 2
    want = args[0]
    settings, s_err = read_json(SETTINGS)
    known, k_err = read_json(KNOWN_MARKETPLACES)
    installed, i_err = read_json(INSTALLED_PLUGINS)
    errors = [e for e in (s_err, k_err, i_err) if e]
    before = auto_update_state(settings, known, installed)
    out = {"ok": True, "requested": want, "changed": False, "file": SETTINGS, "errors": errors}
    if want == "status":
        out["auto_update"] = before
        print(json.dumps(out, indent=2))
        return 0
    if s_err:
        out.update(ok=False, auto_update=before,
                   next_step=f"{SETTINGS} could not be read ({s_err}); fix or move that file, then run setup again")
        print(json.dumps(out, indent=2))
        return 1
    target = want == "on"
    if not before["registered"]:
        out.update(ok=False, auto_update=before,
                   next_step=f"the {MARKETPLACE} marketplace is not registered on this computer, so there is "
                             f"nothing for Claude Code to update automatically; install the plugin with "
                             f"/plugin install {PLUGIN} --marketplace {MARKETPLACE}/legal-research-skills, "
                             f"then run setup again")
        print(json.dumps(out, indent=2))
        return 1
    settings = settings or {}
    markets = settings.setdefault("extraKnownMarketplaces", {})
    entry = markets.get(MARKETPLACE)
    if not isinstance(entry, dict):
        # settings lack the entry: build it from the registry's source so nothing moves
        src = (known.get(MARKETPLACE) or {}).get("source") if isinstance(known, dict) else None
        if not isinstance(src, dict):
            src = {"source": "github", "repo": f"{MARKETPLACE}/legal-research-skills"}
        entry = {"source": src}
        markets[MARKETPLACE] = entry
        out["entry_created_from"] = KNOWN_MARKETPLACES
    if entry.get("autoUpdate") is not target:
        entry["autoUpdate"] = target
        out["backup"] = write_json(SETTINGS, settings)
        out["changed"] = True
    after = auto_update_state(settings, known, installed)
    out["auto_update"] = after
    if target and after["blocked_by"]:
        out["warning"] = ("automatic updates are switched on for this marketplace but the whole update pass "
                          "is off while " + ", ".join(after["blocked_by"]) + " is set; unset it, or set "
                          f"{AUTOUPDATE_FORCE_VAR}=1, for updates to run")
    if target and not after["plugin"]["installed"]:
        out["warning_plugin"] = (f"{PLUGIN} is not recorded as installed from {MARKETPLACE} in {INSTALLED_PLUGINS}; "
                                 "auto-update only refreshes plugins installed from the marketplace")
    out["note"] = "takes effect in the next session"
    print(json.dumps(out, indent=2))
    return 0


def cmd_zotero(args):
    opts = {"--type": "user", "--name": "zotero"}
    flags = set()
    it = iter(args)
    for a in it:
        if a == "--replace":
            flags.add("replace")
        elif a in ("--key", "--library-id", "--type", "--name"):
            try:
                opts[a] = next(it)
            except StopIteration:
                print(f"{a} needs a value", file=sys.stderr)
                return 2
        else:
            print(f"unknown argument {a}", file=sys.stderr)
            return 2
    if not opts.get("--key") or not opts.get("--library-id"):
        print("usage: setup.py zotero --key <api-key> --library-id <id> [--type user|group] [--name zotero] [--replace]", file=sys.stderr)
        return 2
    if opts["--type"] not in ("user", "group"):
        print("--type must be user or group", file=sys.stderr)
        return 2
    if not str(opts["--library-id"]).isdigit():
        print("--library-id should be the numeric id shown on zotero.org/settings/keys (or the group's number)", file=sys.stderr)
        return 2
    cfg, err = read_json(CLAUDE_JSON)
    if cfg is None:
        print(json.dumps({"ok": False, "detail": err}))
        return 1
    servers = cfg.setdefault("mcpServers", {})
    name = opts["--name"]
    if name in servers and "replace" not in flags:
        print(json.dumps({"ok": False, "detail": f"an MCP server named {name!r} already exists; pass --replace to overwrite it or --name for a different name"}))
        return 1
    servers[name] = {
        "command": "uvx",
        "args": ["zotero-mcp"],
        "env": {
            "ZOTERO_API_KEY": opts["--key"],
            "ZOTERO_LIBRARY_ID": str(opts["--library-id"]),
            "ZOTERO_LIBRARY_TYPE": opts["--type"],
        },
    }
    backup = write_json(CLAUDE_JSON, cfg, private=True)   # it now carries the API key
    print(json.dumps({
        "ok": True, "server": name, "path": CLAUDE_JSON, "backup": backup,
        "uvx_installed": on_path("uvx"),
        "note": "takes effect in the next Claude Code session",
    }))
    return 0


COMMANDS = {
    "status": cmd_status,
    "courtlistener": cmd_courtlistener,
    "source-folder": cmd_source_folder,
    "allow-web": cmd_allow_web,
    "enable-workflows": cmd_enable_workflows,
    "auto-update": cmd_auto_update,
    "zotero": cmd_zotero,
}


def main(argv):
    if not argv or argv[0] not in COMMANDS:
        print(__doc__, file=sys.stderr)
        return 2
    return COMMANDS[argv[0]](argv[1:])


if __name__ == "__main__":
    try:
        from utf8_stdio import use_utf8  # Windows: UTF-8 pipes, not the ANSI code page
    except ImportError:
        # This file also runs alone: INSTALL.md has Codex download setup.py by itself, with no
        # utf8_stdio.py beside it. The same thing, written out here, so that copy still starts.
        def use_utf8():
            for stream, errors in ((sys.stdin, "strict"), (sys.stdout, "strict"), (sys.stderr, "backslashreplace")):
                encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "").replace("_", "")
                if encoding != "utf8" and hasattr(stream, "reconfigure"):
                    stream.reconfigure(encoding="utf-8", errors=errors)
    use_utf8()
    sys.exit(main(sys.argv[1:]))
