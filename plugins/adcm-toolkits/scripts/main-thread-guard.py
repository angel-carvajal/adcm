#!/usr/bin/env python3
"""main-thread-guard - keeps the main thread of a session orchestrating (stdlib only, Python 3.8+).

One entry point for SessionStart, UserPromptSubmit, PreCompact, PreToolUse and PostToolUse (hooks/hooks.json).
Always exits 0; any internal error fails open and appends one line to <state>/errors.log.

Main thread <=> the event has no `agent_id`. Sub-agent events only meet T0 (tamper) and M1 (memory index lines), plus
the handoff stamp on PostToolUse. Unattended sessions (CLAUDE_CODE_SESSION_ATTENDED=0, or unset with an `sdk*`
entrypoint) count and get notes but are denied only by T0. ADCM_GUARD_FORCE=1 forces attended.

PreToolUse rules, first match wins: T0 tamper (state dir, the running plugin, escape phrases laundered through
scheduling / messaging tools) · R1 lock at the 3rd compaction · R1b handoff gate at the 2nd · M1 memory index line
<= 150 · R6 status turn (3 calls) · R3 heavy reads · X1 no browser / Artifact · X2 edit cap · R2 budget
(Bash+Grep+Glob+LS 25, Read 8). Direct mode (`modo directo`, `sin tanto lío`; off with `modo orquestador`) switches off
R2, R3, R6, X1 and X2 only.

O1 (after T0, before the sub-agent return, so it binds every thread and neither direct mode nor the counters lift it): an
original code clone (`<root>/<repo>`, a git clone directly under a `projects/` folder whose `ai-brain` link points at a brain)
takes no Write/Edit/MultiEdit/NotebookEdit and no Bash that writes to it (git that writes, redirects, tee, rm, mv, cp into it,
sed -i, ...). Active only when that brain's plan is explicit, no dev is Workspace `main` and no 🔄 wave is stamped at the
project root (read with session_plan.py, found next to the plugin's skills or in $ADCM_GUARD_PLAN_DIR; verdict cached per brain
in <state>/originals-*.json by file stats). The shared brain behind each `ai-brain` link stays writable. Fails open and silent.

State: one JSON per session under $ADCM_GUARD_STATE_DIR, else $CLAUDE_PLUGIN_DATA/orchestrator-guard-state, else
<config>/adcm-toolkits/orchestrator-guard-state; flock (when available) + atomic replace. projects/<hash>.json
remembers the last handoff. Env ADCM_GUARD_BASH_CAP / ADCM_GUARD_READ_CAP can only lower the caps.
"""
import json
import os
import re
import sys
import time
import traceback
from contextlib import contextmanager

LOCK_AT, GATE_AT, STATUS_CAP = 3, 2, 3
EDIT_CAP, EXEMPT_CAP, BASH_LINES, MEMORY_LINE, HANDOFF_MIN = 20, 300, 25, 150, 300
BASH_CAP, READ_CAP = 25, 8
HEAVY_BYTES, PEEK_BYTES, TRANSCRIPT_BYTES = 40 * 1024, 8 * 1024, 5 * 1024 * 1024
WHOLE_PROMPT, EDGE_LINE, STATUS_PROMPT = 280, 200, 160
PRUNE_SECONDS, PENDING_SECONDS, CHUNK = 14 * 86400, 72 * 3600, 1 << 20
MAX_WORD, MAX_PARSE, EVAL_SECONDS, WALK_LEVELS, LOG_LINES = 4096, 16 * 1024, 0.6, 64, 200
RECOVERY_SECONDS = 5.0
HOOK_DENY_RE = re.compile(r"PreToolUse:\S* hook error: \W{0,3}main-thread-guard \[")
DENY_MARK = b"main-thread-guard ["
DEADLINE, WALL, PROBE = [0.0], [0.0], {"word": ""}
WALL_SECONDS = 3.0
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".bmp", ".tif", ".tiff", ".heic", ".avif"}
PROTECTED = {"task.md", "execute.md", "plan-detallado.md", "detailed-plan.md", "plans.html", "prompts.html"}
DUMPERS = {"cat", "bat", "less", "more", "nl", "tac"}
READERS = {"cat", "jq", "tail", "head", "less", "more", "bat", "grep", "egrep", "awk", "sed", "cut", "strings"}
SHELLS = {"bash", "sh", "zsh"}
READ_ONLY = {"cd", "ls", "cat", "head", "tail", "wc", "nl", "stat", "file", "grep", "egrep", "fgrep", "diff", "md5", "md5sum",
             "shasum", "sha1sum", "sha256sum", "test", "[", "realpath", "readlink", "du", "pwd"}
ASSIGNERS = {"export", "declare", "typeset", "readonly", "local"}
CHDIRS = {"cd", "pushd", "chdir"}
BRACE_LEXICAL = 4096
PATH_VERBS = {"rm", "mv", "cp", "ln", "chmod", "chown", "truncate", "shred", "install", "rsync", "rmdir", "unlink", "touch",
              "mkdir", "tee", "dd"}
GLOB_CHARS = "*?["
WIPERS = {"rm", "mv", "find", "rsync", "git", "chmod", "chown", "rmdir"}
INTERPRETERS = {"python", "node", "ruby", "perl", "php", "deno", "bun", "osascript"}
BUDGET = {"Bash": "bash", "Grep": "bash", "Glob": "bash", "LS": "bash", "Read": "read"}
EDITORS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
LAUNDERERS = {"ScheduleWakeup", "CronCreate", "RemoteTrigger"}
ESCAPES = ("modo directo", "modo orquestador", "sin tanto lio", "direct mode", "orchestrator mode")
ARTIFACT_OK = {"open", "list", "pin", "unpin"}
SEGMENT = "orchestrator-guard-state"
XARGS = "\x00xargs-stdin"
ENV_PREFIX = "\x00env-prefix"
ASSIGN = "\x00assign"
MARKERS = {XARGS, ENV_PREFIX, ASSIGN}
NEEDLE = b'"subtype":"compact_boundary"'
PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD_FILES = (os.path.join(".claude-plugin", "plugin.json"), os.path.join("hooks", "hooks.json"),
               os.path.join("scripts", "main-thread-guard.py"))
HANDOFF_RE = re.compile(r"(?i)^handoff[\w.-]*\.md$")
CONFIG_PROJECTS_RE = re.compile(r"/\.claude[^/]*/projects/")
MEMORY_RE = re.compile(r"/\.claude[^/]*/projects/[^/]+/memory/")
STAMP_RE = re.compile(r"^\s*- \*\*Main thread:\*\*")
SUBST_RE = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
BRACE_RE = re.compile(r"\{([^{},]*(?:,[^{},]*)+)\}")
SURROGATE_RE = re.compile("[\ud800-\udfff]")
QUOTED_RE = re.compile(r"<pasted_content\b.*?(?:</pasted_content>|\Z)|```.*?(?:```|\Z)|`[^`\n]*`|\"[^\"\n]*\"|"
                       r"“[^”\n]*”|«[^»\n]*»", re.S)
NEGATION_RE = re.compile(r"\b(no|nunca|sin|desactiva\w*|apaga\w*|quita\w*|sal(?:ir)? del?)\b")
NEGATION_AFTER_RE = re.compile(r"^\s*(no|off|nunca|fuera)\b")
NOT_OWNER_RE = re.compile(r"^\s*(?:<[A-Za-z!/?_]|\[(?:SYSTEM|Subagent|Artifact|Cross-session))", re.I)
_ITEM = r"(?:mrs?|prs?|links?)"
STATUS_RE = re.compile(
    r"(?:(?:oye|ok|okay|hey|bueno|entonces|y|a ver) )*"
    rf"(?:en que (?:nos )?quedamos|donde (?:nos )?quedamos|donde estan los {_ITEM}(?: (?:y|e) (?:los )?{_ITEM})*|status|"
    r"que sigue|como vamos|estado del proyecto|where did we leave off|whats next|project status)"
    r"(?: (?:del proyecto|de la ola(?: [a-z]{0,3}\d\w*)?|de [a-z]{0,3}\d\w*|hoy|ahora|vamos|por favor))*")
HEAD = "⛔ main-thread-guard [{}]: "
HANDOFF_NEEDS = ("el handoff (≥ 300 caracteres) debe tener estado, pendientes, agentes vivos, siguiente paso y prompt "
                 "de reanudación")
DELEGATE = "delega en adcm-toolkits:executor o adcm-toolkits:researcher con un brief ≤ 40 líneas"
STATUS_NOTE = ("Pregunta de estado: `status-digest --brain <docs_dir> --mrs` y después `status-digest --brain <docs_dir> --prompt`, copiado "
               "tal cual (LAUNCH en su propio bloque de código, el prompt en otro); la última línea es el link de su línea PROMPTS; "
               "si imprime STALE dilo y ofrece profundizar; nunca investigues en silencio.")
MODE_TEXT = {
    "sticky": "[adcm-guard] modo directo ACTIVO hasta `modo orquestador`: R2, R3, R6, X1 y X2 apagadas; T0, R1, R1b y M1 siguen.",
    "turn": "[adcm-guard] modo directo solo este turno (`sin tanto lío`): R2, R3, R6, X1 y X2 apagadas; T0, R1, R1b y M1 siguen.",
    "off": "[adcm-guard] modo orquestador: todas las reglas activas (T0, R1, R1b, M1, R6, R3, X1, X2, R2).",
}


# ---------------------------------------------------------------- environment and paths

def is_sub(d):
    return bool(d.get("agent_id"))  # MUTATION-KEY: discriminator


def attended():
    if os.environ.get("ADCM_GUARD_FORCE") == "1":  # MUTATION-KEY: force
        return True
    flag = os.environ.get("CLAUDE_CODE_SESSION_ATTENDED") or ""
    if flag == "0":  # MUTATION-KEY: attended
        return False
    return bool(flag) or not os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")


def env_cap(name, default):
    """An env cap may only lower the default."""
    try:
        value = int(os.environ.get(name, ""))
    except ValueError:
        return default
    return min(value, default) if value >= 0 else default


def caps():
    return {"bash": env_cap("ADCM_GUARD_BASH_CAP", BASH_CAP), "read": env_cap("ADCM_GUARD_READ_CAP", READ_CAP)}


def state_dir():
    forced = os.environ.get("ADCM_GUARD_STATE_DIR")
    if forced:
        return os.path.abspath(os.path.expanduser(forced))
    data = os.environ.get("CLAUDE_PLUGIN_DATA")
    if data:
        return os.path.join(os.path.abspath(data), SEGMENT)
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.join(os.path.abspath(os.path.expanduser(config)), "adcm-toolkits", SEGMENT)


def absolute(path, cwd):
    path = str(path or "")
    if path.startswith("~"):
        path = fs(os.path.expanduser, path, default=path)
    if not os.path.isabs(path):
        path = os.path.join(cwd or os.getcwd(), path)
    return os.path.normpath(path)


class GuardTimeout(Exception):
    """Rule evaluation ran over its time budget (CPU or wall safety net)."""


class GuardStall(GuardTimeout):
    """The wall-clock safety net tripped with the CPU budget intact: the machine stalled, not the command."""


class GuardOversize(GuardTimeout):
    """The command is over the parse cap; it goes to the parse-free decision without tokenizing."""


def probeable(s):
    """A model-derived string the filesystem may be asked about: no NUL, no lone surrogate, not over-long."""
    return isinstance(s, str) and "\x00" not in s and len(s) <= MAX_WORD and not SURROGATE_RE.search(s)


def tick(word=""):
    PROBE["word"] = word
    if DEADLINE[0] and time.process_time() > DEADLINE[0]:  # MUTATION-KEY: cpu_budget
        raise GuardTimeout("evaluation over its CPU budget")
    if WALL[0] and time.monotonic() > WALL[0]:  # MUTATION-KEY: wall_net
        raise GuardStall("evaluation over its wall-clock safety net")


def fs(fn, *args, default=False):
    """Run a filesystem probe that never raises: an unprobeable argument or any error yields `default`."""
    guarded = True  # MUTATION-KEY: safe_probe
    if not guarded:
        return fn(*args)
    if not all(probeable(a) for a in args):
        return default
    try:
        return fn(*args)
    except (OSError, ValueError, UnicodeError, RecursionError):
        return default


def fault(stage):
    """Test hook: ADCM_GUARD_TEST_FAULT=<stage> raises inside that stage to exercise the fallbacks."""
    if os.environ.get("ADCM_GUARD_TEST_FAULT") == stage:
        raise RuntimeError(f"forced fault in {stage}")


def forms(path):
    tick(path)
    return {path, fs(os.path.realpath, path, default=path)}


def inside(path, roots):
    """True when `path` is one of `roots` or below one: case-folded, then by samefile on existing ancestors."""
    folded = [r.casefold() for r in roots]
    for p in forms(path):
        pc = p.casefold()
        if any(pc == r or pc.startswith(r.rstrip(os.sep) + os.sep) for r in folded):
            return True
    real = [r for r in roots if fs(os.path.exists, r)]
    probe, levels = path, 0
    while real and probe and levels < WALK_LEVELS:
        tick(path)
        if fs(os.path.exists, probe):
            if any(fs(os.path.samefile, probe, r) for r in real):
                return True
        parent = os.path.dirname(probe)
        probe, levels = (None if parent == probe else parent), levels + 1
    return False


def is_ancestor(path, roots):
    pcs = {p.casefold().rstrip(os.sep) for p in forms(path)}
    return any(r.casefold() == p or r.casefold().startswith(p + os.sep) for r in roots for p in pcs)


def is_handoff(path):
    if not path:
        return False
    base, parent = os.path.basename(path), os.path.basename(os.path.dirname(path))
    return bool(HANDOFF_RE.match(base)) or (base.lower().endswith(".md") and parent == "handoffs")  # MUTATION-KEY: handoff


def real_handoff(path, d):
    """Only a real handoff is stamped, indexed and releases R1b: template header labels, or the fallback dir."""
    fallback = os.path.join(os.path.dirname(str(d.get("transcript_path") or "")), "handoffs")
    if os.path.dirname(path).casefold() == os.path.normpath(fallback).casefold():
        return True
    if not probeable(path):
        return False
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read(65536)
    except (OSError, ValueError):
        return False
    return "- **Wave:**" in text and ("- **Phase closed:**" in text or "- **Result:**" in text)  # MUTATION-KEY: real_handoff


def is_memory(path):
    if not path:
        return False
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    roots = forms(os.path.join(absolute(config, "/"), "projects")) if config else set()
    for p in forms(path):
        if MEMORY_RE.search(p):
            return True
        for root in roots:
            rest = p[len(root) + 1:].split(os.sep) if p.startswith(root + os.sep) else []
            if len(rest) >= 3 and rest[1] == "memory":
                return True
    return False


def under_config_projects(path):
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    roots = forms(os.path.join(absolute(config, "/"), "projects")) if config else set()
    return any(CONFIG_PROJECTS_RE.search(p) or any(p.startswith(r + os.sep) for r in roots) for p in forms(path))


def tool_input(d):
    ti = d.get("tool_input")
    if isinstance(ti, str):
        try:
            ti = json.loads(ti)
        except ValueError:
            ti = {}
    return ti if isinstance(ti, dict) else {}


def target_of(ti, cwd):
    raw = ti.get("file_path") or ti.get("notebook_path") or ""
    return absolute(raw, cwd) if raw else ""


def fold(text):
    import unicodedata
    text = unicodedata.normalize("NFKD", str(text)).replace("’", "'")
    return "".join(ch for ch in text if not unicodedata.combining(ch)).lower()


# ---------------------------------------------------------------- state

def safe(name):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(name or "unknown"))[:96] or "unknown"


def write_text(path, text):
    import tempfile
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def write_json(path, data):
    write_text(path, json.dumps(data))  # ASCII escapes: a lone surrogate can never break the write


def read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


DEFAULTS = {"compactions": 0, "compact_log": [], "bash": 0, "read": 0, "direct": "off", "status": False,
            "status_calls": 0, "handoff_written": False, "handoff_path": "", "errors": 0, "coarse": 0,
            "recovered": False, "recovered_told": False, "recoveries": 0}


def no_lock_once(folder, exc):
    marker = os.path.join(folder, ".nolock-logged")
    if not os.path.exists(marker):
        open(marker, "w").close()
        log_error(RuntimeError(f"sin bloqueo de archivo ({exc}); reglas activas solo con reemplazo atómico"))


def recovery_seconds():
    try:
        return min(float(os.environ.get("ADCM_GUARD_RECOVERY_SECONDS", RECOVERY_SECONDS)), RECOVERY_SECONDS)
    except ValueError:
        return RECOVERY_SECONDS


def recover(transcript):
    """Rebuild a lost state from the session's main transcript (streamed; only tool_use lines are parsed)."""
    found = {"compactions": 0, "bash": 0, "read": 0, "handoff_written": False, "handoff_path": ""}
    if not transcript or not fs(os.path.isfile, transcript):
        return found
    limit, start, uses, denied = recovery_seconds(), time.monotonic(), {}, set()
    with open(transcript, "rb") as fh:
        for raw in fh:
            if time.monotonic() - start > limit:
                raise GuardTimeout(f"state recovery over {limit:g} s; starting at zero")
            if NEEDLE in raw:
                found["compactions"] += 1
                continue
            mine = DENY_MARK in raw and b'"tool_result"' in raw
            if not mine and b'"tool_use"' not in raw:
                continue
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            msg = e.get("message") if isinstance(e, dict) else None
            if e.get("isSidechain") or not isinstance(msg, dict) or not isinstance(msg.get("content"), list):
                continue
            for b in msg["content"]:
                if not isinstance(b, dict):
                    continue
                if mine and b.get("type") == "tool_result" and b.get("is_error") and HOOK_DENY_RE.search(result_text(b)):
                    denied.add(b.get("tool_use_id"))
                elif b.get("type") == "tool_use" and e.get("type") == "assistant":
                    name, ti = str(b.get("name") or ""), b.get("input") if isinstance(b.get("input"), dict) else {}
                    path = target_of(ti, str(e.get("cwd") or ""))
                    if name in ("Write", "Edit", "MultiEdit") and is_handoff(path):
                        found["handoff_written"], found["handoff_path"] = True, path
                    key = budget_key(name, path)
                    if key:
                        uses[b.get("id")] = key
    for tid, key in uses.items():
        found[key] += 0 if tid in denied else 1
    if found["handoff_written"]:  # the gate opens only if the handoff on disk now holds >= 300 characters
        try:
            with open(found["handoff_path"], encoding="utf-8", errors="replace") as fh:
                found["handoff_written"] = len(fh.read(HANDOFF_MIN)) >= HANDOFF_MIN  # MUTATION-KEY: recovered_handoff
        except (OSError, ValueError):
            found["handoff_written"] = False
    return found


def result_text(block):
    content = block.get("content")
    if isinstance(content, list):
        return " ".join(str(c.get("text") or "") for c in content if isinstance(c, dict))
    return str(content or "")


@contextmanager
def session_state(sid, transcript=None):
    folder = state_dir()
    os.makedirs(folder, exist_ok=True)
    key = safe(sid)
    path = os.path.join(folder, key + ".json")
    try:
        import fcntl
    except ImportError as exc:
        fcntl = None
        no_lock_once(folder, exc)
    with open(os.path.join(folder, key + ".lock"), "a+") as lock:
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_EX)
        data = read_json(path)
        rebuilt = not data and transcript is not None
        if rebuilt:  # MUTATION-KEY: recovery
            began, began_cpu = time.monotonic(), time.process_time()
            try:
                data = recover(transcript)
            except Exception as exc:
                log_error(exc, {"hook_event_name": "recovery"})
                data = {}
            if DEADLINE[0]:
                DEADLINE[0] += time.process_time() - began_cpu
                WALL[0] += time.monotonic() - began
            data["recoveries"] = 1
            data["recovered"] = any(data.get(k) for k in ("compactions", "bash", "read", "handoff_written"))
        st = dict(DEFAULTS, **data)
        before = "" if rebuilt else json.dumps(st, sort_keys=True)
        yield st
        if json.dumps(st, sort_keys=True) != before:
            write_json(path, st)


def index_path(d):
    import hashlib
    key = hashlib.sha256(os.path.dirname(str(d.get("transcript_path") or "")).encode("utf-8")).hexdigest()[:20]
    return os.path.join(state_dir(), "projects", key + ".json")


def prune(current):
    now = time.time()
    folder = state_dir()
    for sub in (folder, os.path.join(folder, "projects")):
        try:
            names = os.listdir(sub)
        except OSError:
            continue
        for name in names:
            path = os.path.join(sub, name)
            if name.startswith(current) or not name.endswith((".json", ".lock")):
                continue
            try:
                if now - os.path.getmtime(path) > PRUNE_SECONDS:
                    os.remove(path)
            except OSError:
                pass


def log_error(exc, d=None):
    """One line per failure: time · event · tool · thread · exception · two innermost frames · offending word."""
    try:
        d = d if isinstance(d, dict) else {}
        frames = traceback.extract_tb(exc.__traceback__)[-2:]
        where = " < ".join(f"{f.name}:{f.lineno}" for f in reversed(frames)) or "-"
        message = " ".join(str(exc).split())[:160]
        line = (f"{time.strftime('%Y-%m-%dT%H:%M:%S')} \u00b7 {d.get('hook_event_name') or '-'} \u00b7 "
                f"{d.get('tool_name') or '-'} \u00b7 {'sub' if d.get('agent_id') else 'main'} \u00b7 "
                f"{type(exc).__name__}: {message} \u00b7 {where} \u00b7 word={repr(PROBE['word'])[:80]}")
        folder = state_dir()
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "errors.log")
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                old = fh.read().splitlines()
        except OSError:
            old = []
        keep = old[-(LOG_LINES - 1):] + [line.encode("utf-8", "backslashreplace").decode("utf-8")]
        write_text(path, "\n".join(keep) + "\n")
    except Exception:
        pass


def bump_errors(d):
    try:
        with session_state(d.get("session_id"), d.get("transcript_path")) as st:
            st["errors"] += 1
    except Exception:
        pass


# ---------------------------------------------------------------- output

def deny(rule, text):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": HEAD.format(rule) + text}}


def inject(event, notes, system=None):
    notes = [n for n in notes if n]
    if not notes and not system:
        return None
    out = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": "\n".join(notes)}}
    if system:
        out["systemMessage"] = system
    return out


def counter_line(st):
    c = caps()
    line = (f"[adcm-guard] principal: {st['bash']}/{c['bash']} Bash · {st['read']}/{c['read']} Read · "
            f"{st['compactions']}/{LOCK_AT} compactaciones")
    line += f" · modo directo: {st['direct']}" if st["direct"] != "off" else ""
    if st.get("recovered") and not st.get("recovered_told"):
        st["recovered_told"] = True
        line += " · estado reconstruido del transcript"
    return line + (f" · \u26a0 guard errors: {st['errors']}" if st.get("errors") else "")


def handoff_target(d, st):
    known = st.get("handoff_path") or read_json(index_path(d)).get("path") or ""
    if known and os.path.basename(os.path.dirname(known)) == "handoffs":
        return os.path.join(os.path.dirname(known), "<Wave>-<nn>-<phase>.md")
    sid8 = str(d.get("session_id") or "unknown")[:8]
    base = os.path.dirname(str(d.get("transcript_path") or "")) or os.getcwd()
    return os.path.join(base, "handoffs", f"handoff-{time.strftime('%Y%m%d')}-{sid8}.md")


# ---------------------------------------------------------------- Bash parsing (shared by T0 and R3)

def strip_prefixes(argv):
    while argv:
        word, base = argv[0], os.path.basename(argv[0])
        if re.match(r"^[A-Za-z_]\w*=", word):
            argv = argv[1:]
        elif base == "xargs":
            argv = argv[1:]
            while argv and argv[0].startswith("-"):
                argv = argv[2:] if argv[0] in ("-I", "-n", "-P", "-d", "-L", "-s", "-E", "-a") else argv[1:]
        elif base in ("env", "sudo", "command", "builtin", "time", "nohup", "exec"):
            argv = argv[1:]
            while argv and (argv[0].startswith("-") or (base == "env" and re.match(r"^[A-Za-z_]\w*=", argv[0]))):
                takes = base == "sudo" and argv[0] in ("-u", "-g", "-C", "-h", "-p", "-U")
                argv = argv[2:] if takes else argv[1:]
        elif base == "timeout":
            argv = argv[1:]
            while argv and argv[0].startswith("-"):
                argv = argv[2:] if argv[0] in ("-s", "-k", "--signal", "--kill-after") else argv[1:]
            argv = argv[1:]
        elif base == "rtk":
            argv = argv[2:] if argv[1:2] == ["proxy"] else argv[1:]
            if argv[:1] == ["read"]:
                argv = ["cat"] + argv[1:]
        else:
            break
    return argv


def shell_script(argv):
    for i, arg in enumerate(argv[1:], 1):
        if not arg.startswith("-"):
            return None
        if not arg.startswith("--") and "c" in arg[1:]:
            return argv[i + 1] if i + 1 < len(argv) else None
    return None


def commands(cmd, cwd, depth=0):
    """(argv, cwd) per simple command, tracking `cd`; one level into $(...), backticks and `sh -c`."""
    import shlex
    if len(cmd) > MAX_PARSE:
        raise GuardOversize(f"command of {len(cmd)} chars is over the parse budget")
    cmd = cmd.replace("\\\n", "")  # the shell drops backslash-newline before anything else
    inner = [m.group(1) if m.group(1) is not None else m.group(2) for m in SUBST_RE.finditer(cmd)] if depth == 0 else []
    text = SUBST_RE.sub(" _subst_ ", cmd)
    lex = shlex.shlex(text.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    try:
        tokens = list(lex)
    except ValueError:  # unbalanced quote: still judge each physical line, split by whitespace, quotes stripped
        tokens = [t.strip("'\"") for line in text.splitlines() for part in re.split(r"[;&|()]+", line)
                  for t in part.split() + [";"]]
    groups, cur = [], []
    for tok in tokens + [";"]:
        if tok and set(tok) <= set("();&|"):
            if cur:
                groups.append(cur)
            cur = []
        else:
            cur.append(tok)
    out, previous = [], []
    for group in groups:
        argv = strip_prefixes(group)
        if not argv:
            if any(re.match(r"^[A-Za-z_]\w*=", t) for t in group):
                out.append(([ASSIGN], cwd))
            continue
        stripped = group[:len(group) - len(argv)]
        if "xargs" in [os.path.basename(t) for t in stripped]:
            argv = argv + [XARGS]
        assigned = [t for t in stripped if re.match(r"^[A-Za-z_]\w*=", t)]
        if assigned:
            argv = argv + [ENV_PREFIX] + assigned
        prog = os.path.basename(argv[0])
        out.append((argv, cwd))
        if prog in CHDIRS:
            ops = operands(argv)[:1]
            if ops == ["-"]:
                target = previous[-1] if previous else cwd
            else:
                target = (expand(ops[0], cwd) or [cwd])[0] if ops else os.path.expanduser("~")
            previous.append(cwd)
            cwd = target
        elif prog in SHELLS and depth == 0:
            script = shell_script(argv)
            if script is not None:
                out.extend(commands(script, cwd, depth + 1))
        elif prog == "eval" and depth == 0 and len(argv) > 1:
            out.extend(commands(" ".join(argv[1:]), cwd, depth + 1))
    for body in inner:
        out.extend(commands(body, cwd, 1))
    return out


def braces(word, budget=64):
    m = BRACE_RE.search(word)
    if not m:
        return [word]
    out = []
    for alt in m.group(1).split(","):
        out.extend(braces(word[:m.start()] + alt + word[m.end():], budget))
        if len(out) >= budget:
            break
    return out[:budget]


def expand(tok, cwd):
    """Paths a shell word may name: ~, $HOME, $PWD, brace lists and globs, against cwd. Unprobeable -> none."""
    tick(tok)
    if not isinstance(tok, str) or tok in MARKERS:
        return []
    tok = SURROGATE_RE.sub("\ufffd", tok.split("\x00", 1)[0])  # a shell word ends at NUL
    if not tok:
        return []
    home = os.path.expanduser("~")
    word = re.sub(r"\$(?:HOME\b|\{HOME\})", lambda _: home, tok)
    word = re.sub(r"\$(?:PWD\b|\{PWD\})", lambda _: cwd or os.getcwd(), word)
    word = re.sub(r"\$(?:CLAUDE_PLUGIN_ROOT\b|\{CLAUDE_PLUGIN_ROOT\})", lambda _: os.environ.get("CLAUDE_PLUGIN_ROOT") or PLUGIN_ROOT, word)
    out = []
    for w in braces(word):
        w = os.path.normpath(absolute(w, cwd))
        wild = [part for part in w.split(os.sep) if any(ch in part for ch in "*?[")]
        if wild and len(wild) <= 2 and len(w) <= 1024:
            out.extend(fs(bounded_glob, w, default=[]) or [w])
        else:
            out.append(w)
    return out


def bounded_glob(pattern):
    """At most 64 hits, with the evaluation deadline checked after every one."""
    import glob
    hits = []
    for hit in glob.iglob(pattern):
        hits.append(hit)
        tick(pattern)
        if len(hits) >= 64:
            break
    return hits


def is_redirect(tok):
    return set(tok) <= set("<>&|0123456789") and ("<" in tok or ">" in tok)


def words(argv):
    """Non-option words of a command; the target of an output redirection is skipped, an input one kept."""
    out, skip = [], False
    for tok in argv[1:]:
        if skip:
            skip = False
            continue
        if is_redirect(tok):
            skip = "<" not in tok or tok.startswith("<<")
            continue
        if tok and not tok.startswith("-"):
            out.append(tok)
    return out


# ---------------------------------------------------------------- PreToolUse rules

def split_redirects(argv):
    """(words, writes): non-option words (input redirections included) and output-redirection targets."""
    out, writes, mode = [], [], None
    for tok in argv[1:]:
        if tok in MARKERS:
            continue
        if mode:
            if mode == "w":
                writes.append(tok)
            elif mode == "r":
                out.append(tok)
            mode = None
            continue
        if is_redirect(tok):
            mode = "s" if tok.startswith("<<") else ("r" if "<" in tok else "w")
            continue
        if tok and not tok.startswith("-"):
            out.append(tok)
    return out, writes


def read_only(prog, argv):
    """Verbs allowed to touch the protected set: they only read."""
    if prog == "find":
        return not any(a == "-delete" or a.startswith(("-exec", "-ok", "-fprint", "-fls")) for a in argv[1:])
    flags = [a for a in argv[1:] if a.startswith("-")]
    if prog == "file" and any(a == "--compile" or (not a.startswith("--") and "C" in a[1:]) for a in flags):
        return False
    return prog in READ_ONLY  # MUTATION-KEY: read_only


def operands(argv):
    """Every word a command names: positional words plus the values of `key=value` and `--opt=value` tokens."""
    out, skip = [], False
    for tok in argv[1:]:
        if tok in MARKERS:
            continue
        if skip:
            skip = False
            continue
        if is_redirect(tok):
            skip = True
            continue
        if "=" in tok:
            value = tok.split("=", 1)[1]
            out.extend([value] + [w for w in value.split() if w != value and not w.startswith("-")])
        elif tok and not tok.startswith("-"):
            out.append(tok)
    return out


def sources_of_mv(argv, args):
    if "-t" in argv[:-1]:
        dest = argv[argv.index("-t") + 1]
        return [a for a in args if a != dest]
    return args[:-1]


def lexical_hit(word, here, roots, guard_paths, wiper):
    """A brace alternative judged without system calls: the state dir, a guard file or folder, or (for a wiper) above them."""
    home = os.path.expanduser("~")
    word = re.sub(r"\$(?:HOME\b|\{HOME\})", lambda _: home, word.split("\x00", 1)[0])
    word = home + word[1:] if word == "~" or word.startswith("~/") else word
    pc = os.path.normpath(word if os.path.isabs(word) else os.path.join(here or os.sep, word)).casefold()
    state = [r.casefold() for r in roots]
    exact = {g.casefold() for g in guard_paths} | {os.path.dirname(g).casefold() for g in guard_paths} | {
        os.path.dirname(os.path.dirname(g)).casefold() for g in guard_paths}
    if any(pc == r or pc.startswith(r + os.sep) for r in state) or pc in exact:
        return True
    return wiper and any(p.startswith(pc.rstrip(os.sep) + os.sep) for p in state + [g.casefold() for g in guard_paths])


def find_roots(argv):
    roots = []
    for a in argv[1:]:
        if a.startswith(("-", "(", "!")):
            break
        roots.append(a)
    return roots


def wipes_ancestor(prog, argv, args, here, hit):
    """A destructive command aimed AT a folder above the protected set."""
    short = [a for a in argv[1:] if a.startswith("-") and not a.startswith("--")]
    recursive = "--recursive" in argv or any(set(a[1:]) & {"r", "R"} for a in short)
    if prog == "rm":
        return recursive and hit(args)
    if prog in ("chmod", "chown"):
        return ("-R" in short or any("R" in a[1:] for a in short) or "--recursive" in argv) and hit(args)
    if prog == "find" and not read_only(prog, argv):
        starts = []
        for a in argv[1:]:
            if a.startswith(("-", "(", "!")):
                break
            starts.append(a)
        return hit(starts or [here])
    if prog == "rsync" and any(a.startswith("--delete") for a in argv):
        return hit(args[-1:])
    if prog == "git" and "clean" in argv[1:]:
        after = argv[argv.index("clean") + 1:]
        dry = any(a in ("-n", "--dry-run") or (a.startswith("-") and not a.startswith("--") and "n" in a[1:]) for a in after)
        where = argv[argv.index("-C") + 1] if "-C" in argv[:argv.index("clean")] else here
        return not dry and hit([where])
    if prog == "mv":
        return hit(sources_of_mv(argv, args))
    return False


def tamper(tool, ti, cwd):
    roots, plugin = forms(state_dir()), forms(PLUGIN_ROOT)
    guard_paths = [os.path.join(r, f) for r in plugin for f in GUARD_FILES]
    guard_files = {g.casefold() for g in guard_paths}
    guard_dirs = {os.path.dirname(g).casefold() for g in guard_paths} | {r.casefold() for r in plugin}

    def protected(path):
        return any(p.casefold() in guard_files for p in forms(path))

    def guard_set(path):
        return protected(path) or any(p.casefold().rstrip(os.sep) in guard_dirs for p in forms(path))
    if tool in LAUNDERERS:
        text = fold(json.dumps(ti, ensure_ascii=False))
        if any(p in text for p in ESCAPES):
            return "las frases de escape son solo de A, escritas por A; no se programan ni se reenvían."
    if tool in EDITORS:
        path = target_of(ti, cwd)
        if path and inside(path, roots):
            return "el estado del guard no se edita con herramientas; si hay que reiniciarlo, A lo borra a mano."
        if path and protected(path):
            return "el plugin que corre este guard no se edita desde la sesión; el cambio va al repo fuente por un executor."
    if tool != "Bash":
        return None
    cmd = str(ti.get("command") or "")
    try:
        parsed = commands(cmd, cwd)
    except ValueError:
        parsed = []
    state_msg = ("el estado del guard solo se lee desde Bash (ls, cat, grep, find…); cualquier otro comando sobre él "
                 "se niega; si hay que reiniciarlo, A lo borra a mano.")
    guard_msg = ("el guard, sus carpetas y su hooks.json / plugin.json solo se leen desde la sesión; el cambio va al repo "
                 "fuente por un executor.")
    names = [root.casefold() for root in plugin] + ["$claude_plugin_root", "${claude_plugin_root}"]
    feeders = [t for argv, _ in parsed for t in operands(argv) if t not in (XARGS, ENV_PREFIX)]
    assigns = any(ENV_PREFIX in argv or argv[0] == ASSIGN or os.path.basename(argv[0]) in ASSIGNERS or (
        os.path.basename(argv[0]) == "set" and any(a.startswith("-") and "a" in a[1:] for a in argv[1:])) for argv, _ in parsed)
    structured = False
    for argv, here in parsed:
        prog = os.path.basename(argv[0])
        args, writes = split_redirects(argv)
        paths = find_roots(argv) if prog == "find" else (args if prog in PATH_VERBS else [])
        alt_lists = [braces(w, BRACE_LEXICAL + 1) for w in paths + writes]
        if any(len(alts) > BRACE_LEXICAL for alts in alt_lists):
            return "una lista entre llaves de m\u00e1s de 4096 alternativas no se puede comprobar: divide el comando de rutas."
        if any(len(alt) > MAX_WORD for alts in alt_lists for alt in alts):  # MUTATION-KEY: long_word
            return "una ruta de m\u00e1s de 4096 caracteres no se puede comprobar: ese comando de rutas se niega; acorta la ruta."
        late = [alt for alts in alt_lists for alt in alts[64:]]  # the first 64 are probed by the structured rules below
        if any(lexical_hit(alt, here, roots, guard_paths, prog in WIPERS) for alt in late):  # MUTATION-KEY: brace_lexical
            return state_msg
        named = [t for t in operands(argv) if t not in (XARGS, ENV_PREFIX)] + (feeders if XARGS in argv else [])
        if prog == "git":  # MUTATION-KEY: git_cwd
            named.append(here)

        def resolve(toks):
            return [p for t in toks for p in expand(t, here)]
        written, touched = resolve(writes), resolve(named)
        if any(inside(p, roots) for p in written) or any(guard_set(p) for p in written):  # MUTATION-KEY: redirect
            return state_msg if any(inside(p, roots) for p in written) else guard_msg
        in_state = any(inside(p, roots) for p in touched)
        in_guard = any(guard_set(p) for p in touched)
        structured = structured or in_state or in_guard
        if (in_state or in_guard) and not read_only(prog, argv):  # MUTATION-KEY: tamper
            return state_msg if in_state else guard_msg
        moved = os.path.normpath(here) != os.path.normpath(cwd or os.getcwd())
        if moved and (inside(here, roots) or guard_set(here)) and not read_only(prog, argv):  # MUTATION-KEY: cwd_rule
            return state_msg if inside(here, roots) else guard_msg
        if (in_state or in_guard) and assigns:  # MUTATION-KEY: env_prefix
            return state_msg if in_state else guard_msg
        if prog.rstrip("0123456789.") in INTERPRETERS:
            text = " ".join(argv).casefold()
            bare = any(SEGMENT in t.casefold() for t in argv[1:] if not re.search(r"\s", t))
            if bare or any(r.casefold() in text for r in roots):  # MUTATION-KEY: interpreter
                return state_msg
            if any(n in text for n in names) and any(f in text for f in ("main-thread-guard.py", "hooks.json", "plugin.json")):
                return guard_msg

        def hits_tree(toks):
            return any(is_ancestor(p, roots) for p in resolve(toks))

        def hits_guard_tree(toks):
            return any(is_ancestor(p, guard_paths) for p in resolve(toks))
        if wipes_ancestor(prog, argv, args, here, hits_tree):  # MUTATION-KEY: ancestor
            return state_msg
        if wipes_ancestor(prog, argv, args, here, hits_guard_tree):  # MUTATION-KEY: guard_tree
            return guard_msg
    progs = {os.path.basename(a[0]) for a, _ in parsed}
    hit = any_dir_hit(cmd, cwd, parsed, roots, guard_paths)
    if hit in ("state", "guard") and progs - READ_ONLY:  # MUTATION-KEY: c1
        return state_msg if hit == "state" else guard_msg
    if hit == "tree":
        return guard_msg
    named_raw = structured or hit or raw_names(cmd, roots, plugin, guard_paths)
    if named_raw and not plain(cmd):  # MUTATION-KEY: c2
        return "para leer el estado del guard (o el plugin) usa un comando simple de una l\u00ednea, sin heredoc, $(), backticks ni #."
    return None


def any_dir_hit(cmd, cwd, parsed, roots, guard_paths):
    """C1: a relative word names the protected set under the hook cwd, any cd / pushd target or any directory word."""
    protected = [p for g in guard_paths for p in forms(g)] + list(roots)
    folders = {os.path.dirname(p) for p in protected if p not in roots} | {os.path.dirname(os.path.dirname(p))
                                                                          for p in protected if p not in roots}
    keys = {c.casefold() for p in protected for c in p.split(os.sep) if c} | {"..", "."}
    words = {w for argv, _ in parsed for w in operands(argv) + split_redirects(argv)[1]}
    words |= {w.strip("'\"();&|<>`") for w in cmd.split()}
    wipers = {w for argv, _ in parsed if os.path.basename(argv[0]) in WIPERS for w in operands(argv)}
    import fnmatch

    def leaf_ok(w):
        leaf = os.path.basename(w.rstrip("/") or w).casefold()
        globbed = any(ch in w for ch in GLOB_CHARS)
        return leaf in keys or (globbed and any(fnmatch.fnmatchcase(k, leaf) for k in keys))
    rel = [w for w in words if w and probeable(w) and not w.startswith(("~", "$"))
           and (not w.startswith("/") or any(ch in w for ch in GLOB_CHARS)) and leaf_ok(w)]
    if not rel:
        return None
    bases = {os.path.normpath(cwd or os.getcwd())}
    for argv, here in parsed:
        if os.path.basename(argv[0]) in CHDIRS:
            bases |= {p for t in operands(argv) for p in expand(t, here) + expand(t, cwd)}
    absolute_words = [w for w in words if w.startswith("/") and probeable(w)][:64]
    bases |= {os.path.normpath(w) for w in absolute_words if fs(os.path.isdir, w)}
    bases |= {fs(os.path.realpath, b, default=b) for b in sorted(bases)[:16]}
    state = [r.casefold() for r in roots]
    exact = {p.casefold() for p in protected if p not in roots} | {f.casefold() for f in folders}
    lowered = [p.casefold() for p in protected]
    chain = set()
    for p in lowered:
        while p and p != os.sep and len(chain) < 4096:
            chain.add(p)
            p = os.path.dirname(p)

    def classify(c):
        if any(c == r or c.startswith(r + os.sep) for r in state):
            return "state"
        return "guard" if c in exact else "tree"
    for b in sorted(bases)[:96]:
        tick(b)
        for w in rel[:512]:
            pc = os.path.normpath(os.path.join(b, w)).casefold()
            if any(ch in w for ch in GLOB_CHARS):  # MUTATION-KEY: c1_glob
                hits = sorted({classify(c) for c in chain if fnmatch.fnmatchcase(c, pc)})
                if hits and (hits[0] != "tree" or w in wipers):
                    return hits[0]
                continue
            if any(pc == r or pc.startswith(r + os.sep) for r in state):
                return "state"
            if pc in exact:
                return "guard"
            if w in wipers and any(p.casefold().startswith(pc.rstrip(os.sep) + os.sep) for p in protected):
                return "tree"
    return None


def raw_names(cmd, roots, plugin, guard_paths):
    """C2 trigger: the raw text names the state dir, a guard file, or the running root / one of its folders itself."""
    low = cmd.casefold()
    if SEGMENT in low or any(r.casefold() in low for r in roots) or any(g.casefold() in low for g in guard_paths):
        return True
    folders = {os.path.dirname(g) for g in guard_paths} | set(plugin)
    return any(re.search(re.escape(f.casefold()) + r"/?(?=$|[\s'\";|&)<>])", low) for f in folders)


def plain(cmd):
    """One physical line, balanced quotes, and none of heredoc, $(, backtick, $' or #."""
    import shlex
    if "\n" in cmd.strip() or any(t in cmd for t in ("<<", "$(", "`", "$'", "#")):
        return False
    try:
        shlex.split(cmd)
    except ValueError:
        return False
    return True


# ---------------------------------------------------------------- O1: original clones stay on main

PLAN_DIR_ENV = "ADCM_GUARD_PLAN_DIR"  # where session_plan.py lives when the hook runs from a copy (tests); default: the plugin's own
PLAN_SUBDIR = os.path.join("skills", "execution-prompt-architect", "templates")
GIT_WRITES = {"add", "commit", "switch", "checkout", "restore", "reset", "merge", "rebase", "cherry-pick", "revert", "am",
              "apply", "stash", "clean", "rm", "mv", "push", "pull", "fetch", "branch", "tag", "worktree", "update-ref", "gc",
              "filter-branch"}
DRY_SHORT = {"add", "rm", "clean", "push", "mv"}  # `-n` is --dry-run only here (commit -n is --no-verify)
GIT_VALUE_OPTS = {"-c", "--namespace", "--super-prefix", "--config-env", "--exec-path"}
BRANCH_WRITE = {"-d", "-D", "--delete", "-m", "-M", "--move", "-c", "-C", "--copy", "-f", "--force", "-u", "--set-upstream-to",
                "--unset-upstream", "--edit-description", "--track", "--no-track"}
TAG_WRITE = {"-d", "--delete", "-a", "--annotate", "-s", "--sign", "-f", "--force", "-m", "--message", "-F", "--file", "-u",
             "--local-user"}
LISTING = {"-l", "--list", "--show-current", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at", "--verify",
           "-v"}
GIT_READS = {"status", "log", "diff", "show", "blame", "annotate", "grep", "ls-files", "ls-tree", "ls-remote", "cat-file", "rev-parse",
             "rev-list", "describe", "shortlog", "merge-base", "name-rev", "for-each-ref", "show-ref", "count-objects", "check-ignore",
             "check-attr", "diff-tree", "diff-index", "diff-files", "var", "version", "help", "whatchanged", "cherry", "range-diff",
             "show-branch", "verify-commit", "verify-tag", "merge-tree", "check-ref-format", "check-mailmap"}
SUB_READS = {"stash": (("list", "show"), False), "worktree": (("list",), False), "remote": (("show", "get-url", "update"), True),
             "submodule": (("status", "summary"), True), "notes": (("list", "show"), True), "bisect": (("log",), False),
             "sparse-checkout": (("list",), False), "bundle": (("verify", "list-heads"), False),
             "lfs": (("ls-files", "status", "env", "version", "logs", "locks"), False)}  # subcommand -> (reading words, bare form reads)
CONFIG_WRITE = {"--add", "--unset", "--unset-all", "--replace-all", "--rename-section", "--remove-section", "-e", "--edit"}
INPLACE_ARG = {"sed": set("efl"), "perl": set("eEMmIFxCdDV")}  # short switches that take the rest of the cluster as their value
TAR_SAFE = "zjJavpkmhswWPSUBlyZtcrudo"
RM_LIKE = {"shred", "truncate", "touch", "mkdir", "chmod", "chown", "tee"}
ENTRY_VERBS = {"rm", "rmdir", "unlink", "mv"}
DEST_LIKE = {"cp", "install", "rsync", "ln"}
HEREDOC_RE = re.compile(r"(?<!<)<<(?!<)(-?)\s*(?:'([^']+)'|\"([^\"]+)\"|\\?([A-Za-z_][\w.-]*))")
WORD_RE = re.compile(r"[~/][^\s'\";|&()<>`$]*")


def real(path):
    return fs(os.path.realpath, path, default=path)


def under(path, root):
    p, r = path.casefold(), root.casefold().rstrip(os.sep)
    return p == r or p.startswith(r + os.sep)


def sig(path):
    st = fs(os.stat, path, default=None)
    return [st.st_mtime_ns, st.st_size] if st else None


FEED_HEAD_RE = re.compile(r"^\s*(?:(?:sudo|env|exec|command|time|nohup)\s+(?:-\S+\s+)*)*(?:\S*/)?(?:bash|sh|zsh|dash|ksh)\b")
FEED_SUB_RE = re.compile(r"\b(?:bash|sh|zsh|dash|ksh)\s+(?:-\w+\s+)*-c\s+[\"']?\$\(\s*cat\s*$")
FEED_PIPE_RE = re.compile(r"\|\s*(?:sudo\s+)?(?:\S*/)?(?:bash|sh|zsh|dash|ksh)\b")


def heredocs_in(line, stack):
    """([(delimiter, dash, feeds a shell)] of the real `<<` operators of one line, the quote stack left open at its end). A `<<` inside
    quotes is text; one inside `$(` is real, even when that sits in double quotes."""
    spots, i, n = set(), 0, len(line)
    while i < n:
        c, top = line[i], stack[-1] if stack else ""
        if top == "'":
            if c == "'":
                stack.pop()
        elif c == "\\":
            i += 1
        elif top == '"':
            if c == '"':
                stack.pop()
            elif line.startswith("$(", i):
                stack.append("$(")
                i += 1
        elif c in "'\"":
            stack.append(c)
        elif line.startswith("$(", i):
            stack.append("$(")
            i += 1
        elif c == ")" and top == "$(":
            stack.pop()
        elif c == "#" and (i == 0 or line[i - 1] in " \t;&|("):
            break
        elif line.startswith("<<", i):  # MUTATION-KEY: o_quoted_heredoc
            spots.add(i)
            i += 1
        i += 1
    out = []
    for m in HEREDOC_RE.finditer(line):
        if m.start() in spots:
            head = re.split(r"[;&|(]", line[:m.start()])[-1]
            feeds = bool(FEED_HEAD_RE.match(head) or FEED_SUB_RE.search(line[:m.start()]) or FEED_PIPE_RE.search(line[m.end():]))
            out.append((m.group(2) or m.group(3) or m.group(4), bool(m.group(1)), feeds))
    return out, stack


def strip_heredocs(cmd):
    """The command without heredoc bodies: their text is data, never commands, unless a shell reads it (`bash <<EOF`, `| bash`):
    then the body is the script and stays to be judged."""
    out, waiting, stack = [], [], []
    for line in cmd.split("\n"):
        if waiting:
            if (line.strip() if waiting[0][1] else line) == waiting[0][0]:
                waiting.pop(0)
            elif waiting[0][2]:  # MUTATION-KEY: o_shell_heredoc
                out.append(line)
            continue
        out.append(line)
        found, stack = heredocs_in(line, stack)
        waiting += found
    return "\n".join(out)


def clones_of(root):
    """{name: (real dir, real docs dir its `ai-brain` symlink points at, or None)} of the git clones directly under the
    root; a symlink into a session folder is not an original."""
    out, top = {}, real(root).casefold()
    for name in sorted(fs(os.listdir, root, default=[])):
        path = os.path.join(root, name)
        if not (fs(os.path.isdir, path) and fs(os.path.exists, os.path.join(path, ".git"))):
            continue
        here = real(path)
        if os.path.dirname(here).casefold() != top:
            continue
        link = os.path.join(path, "ai-brain")
        out[name] = (here, real(link) if fs(os.path.islink, link) else None)
    return out


def compute_active(folder, docs):
    """The plan's verdict, read with session_plan's own parsers: {"active", "root", "repos"}. Active = explicit, no dev on Workspace
    `main`, and no 🔄 wave whose SESSION line is stamped at the project root. The root is the plan's (Root line, else the
    nearest ancestor with `projects/`); repos = the names its Sessions rows list (`*` when a dev has every clone)."""
    import contextlib
    import io
    off = {"active": False}
    if not os.path.isfile(os.path.join(folder, "session_plan.py")):
        raise ImportError("session_plan.py not found")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    with contextlib.redirect_stderr(io.StringIO()):
        import session_plan as sp
    task, execute = sp.read(os.path.join(docs, "task.md")), sp.read(os.path.join(docs, "execute.md"))
    rows, order, by_task, _ = sp.parse_wave_map(task)
    erows, eorder, by_exec, _ = sp.parse_wave_map(execute, "execute.md")
    rows, order = (rows, order) if order else (erows, eorder)
    explicit = bool(by_task or by_exec)
    if not explicit:  # MUTATION-KEY: o_implicit
        return off
    # code sessions = every row but the planner's: a `hotfix` row counts (planner + hotfix alone keeps O1 on) and is never `main` (0.30.0)
    devs = [x for x in sp.parse_sessions(sp.section5(execute)) if x["workspace"] != "planner"]
    if not devs or sp.is_legacy(x["workspace"] for x in devs):  # MUTATION-KEY: o_legacy
        return off
    root, exists = sp.find_root(docs, None, sp.parse_meta(execute)["root"])
    if not exists:
        return off
    tops = {real(os.path.expanduser(sp.project_root(docs, root))), real(os.path.dirname(root)), real(root)}
    blocks = sp.s7_blocks(execute)
    for wave in order:
        if rows[wave]["glyph"] != "🔄":
            continue
        for line in blocks.get(wave, []):
            m = sp.SESSION_LINE.match(line)
            if m:
                if real(os.path.abspath(os.path.expanduser(m.group(2)))) in tops:  # MUTATION-KEY: o_started_at_root
                    return off
                break
    repos = ["*"] if any(x["all"] for x in devs) else sorted({r for x in devs for r in x["repos"]})
    return {"active": True, "root": root, "repos": repos}


def plan_active(docs):
    """compute_active, cached per docs dir by the stat of task.md, execute.md and session_plan.py."""
    import hashlib
    folder = os.environ.get(PLAN_DIR_ENV) or os.path.join(PLUGIN_ROOT, PLAN_SUBDIR)
    key = [sig(os.path.join(docs, "task.md")), sig(os.path.join(docs, "execute.md")), sig(os.path.join(folder, "session_plan.py"))]
    cache = os.path.join(state_dir(), "originals-" + hashlib.sha1(docs.encode("utf-8", "replace")).hexdigest()[:16] + ".json")
    saved = read_json(cache)
    if saved.get("key") == key and isinstance(saved.get("verdict"), dict):
        return saved["verdict"]
    verdict = compute_active(folder, docs)
    try:
        write_json(cache, {"key": key, "verdict": verdict})
    except (OSError, ValueError):
        pass
    return verdict


def brain_docs(starts):
    """Real docs dirs of the brains in reach: an `ai-brain` link on any ancestor of a start (a clone, original or dev), on a clone
    directly under a `projects/` folder above it, or, when none shows, on the grandchildren of the cwd (a small folder only:
    a project root whose workspace root has another name)."""
    out, seen = [], set()

    def add(link):
        if fs(os.path.islink, link):
            target = real(link)
            if target not in out and fs(os.path.isdir, target):
                out.append(target)
    for start in starts[:40]:
        for d in {start, real(start)}:
            while d and d not in seen:
                seen.add(d)
                add(os.path.join(d, "ai-brain"))
                cand = d if os.path.basename(d) == "projects" else os.path.join(d, "projects")
                if fs(os.path.isdir, cand):
                    for name in fs(os.listdir, cand, default=[])[:200]:
                        add(os.path.join(cand, name, "ai-brain"))
                parent = os.path.dirname(d)
                d = None if parent == d else parent
    if not out and starts:
        kids = fs(os.listdir, starts[0], default=[])
        for name in kids[:12] if len(kids) <= 12 else []:  # MUTATION-KEY: o_scan
            sub = fs(os.listdir, os.path.join(starts[0], name), default=[])
            for inner in sub[:30] if len(sub) <= 30 else []:
                add(os.path.join(starts[0], name, inner, "ai-brain"))
    return out


def protected_clones(starts):
    """([(name, real dir, workspace root)] of the originals under an active plan, [real docs dirs of every brain]).
    An original is protected when its link reaches that plan's brain or the plan's Sessions name it (`*`: every clone, with no
    link or this one); a clone the plan does not name and that has no link stays free."""
    prot, brains = [], []
    for docs in brain_docs(starts):
        verdict = plan_active(docs)
        brains.append(docs)
        if not verdict.get("active"):
            continue
        root, repos = verdict["root"], verdict["repos"]
        for name, (here, brain) in clones_of(root).items():
            brains += [brain] if brain else []
            if brain == docs or (brain is None and "*" in repos) or name in repos:  # MUTATION-KEY: o_named_repos
                prot.append((name, here, root))
    return prot, brains


def original_hit(toks, here, prot, brains, entry=False):
    """(name, root) of the first word that resolves into a protected original; the shared brain is exempt. `entry`: the verb acts
    on the directory entry itself (rm, mv, the link ln makes), so the word is judged by its parent folder, not by a link's target."""
    for tok in toks:
        for p in expand(tok, here):
            rp = os.path.join(real(os.path.dirname(p)), os.path.basename(p)) if entry else real(p)  # MUTATION-KEY: o_entry
            if any(under(rp, b) for b in brains):  # MUTATION-KEY: o_brain_exempt
                continue
            for name, folder, root in prot:
                if under(rp, folder):
                    return name, root
    return None


def scope_subshells(cmd):
    """`(a; b)` -> `bash -c 'a; b'`: a cd inside parentheses must not leak out of them. Top level only, quote- and `$(`-aware;
    anything unbalanced is left as it is."""
    import shlex
    out, i, n, quote = [], 0, len(cmd), None
    while i < n:
        ch = cmd[i]
        if quote:
            out.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < n:
                out.append(cmd[i + 1])
                i += 1
            elif ch == quote:
                quote = None
        elif ch == "\\" and i + 1 < n:
            out.append(cmd[i:i + 2])
            i += 1
        elif ch in "'\"":
            quote = ch
            out.append(ch)
        elif ch == "(" and (not out or out[-1][-1:] not in "$<>(") and cmd[i + 1:i + 2] != "(":
            depth, j, q = 1, i + 1, None
            while j < n and depth:
                c = cmd[j]
                if q:
                    q = None if c == q else q
                elif c == "\\":
                    j += 1
                elif c in "'\"":
                    q = c
                elif c == "(":
                    depth += 1
                elif c == ")":
                    depth -= 1
                j += 1
            inner = cmd[i + 1:j - 1]
            if depth or not inner.strip():
                out.append(ch)
            else:
                out.append("bash -c " + shlex.quote(inner))
                i = j - 1
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def git_parts(argv, here):
    """(subcommand, its args, [dirs the command acts on]) of a git command: cwd, every -C, --work-tree, --git-dir, GIT_DIR."""
    stop = next((i for i, a in enumerate(argv) if a in MARKERS), len(argv))
    core, env = argv[:stop], [a for a in argv[stop:] if a.startswith("GIT_")]
    eff, dirs, i = here, [], 1
    while i < len(core):
        a = core[i]
        val = core[i + 1] if i + 1 < len(core) else ""
        if a == "-C":
            eff = (expand(val, eff) or [eff])[0]
            i += 2
        elif a in ("--git-dir", "--work-tree"):
            dirs.append(val)
            i += 2
        elif a.startswith(("--git-dir=", "--work-tree=")):
            dirs.append(a.split("=", 1)[1])
            i += 1
        elif a in GIT_VALUE_OPTS:
            i += 2
        elif a.startswith("-"):
            i += 1
        else:
            break
    dirs += [a.split("=", 1)[1] for a in env if a.startswith(("GIT_DIR=", "GIT_WORK_TREE="))]
    dirs = [(expand(d, eff) or [d])[0] for d in dirs]
    return (core[i] if i < len(core) else None), core[i + 1:], [eff] + dirs


def positional(rest):
    return [a for a in rest if not a.startswith("-")]


def branch_tag_writes(sub, rest):
    shorts = [a for a in rest if a.startswith("-") and not a.startswith("--")]
    wr = BRANCH_WRITE if sub == "branch" else TAG_WRITE
    letters = set("dDmMcCfu") if sub == "branch" else set("dasfmFu")
    if wr & set(rest) or any(a.split("=", 1)[0] in wr for a in rest) or any(set(a[1:]) & letters for a in shorts):
        return True
    if LISTING & set(rest) or any(a.split("=", 1)[0] in LISTING for a in rest) or any(a[1:2] == "n" for a in shorts):
        return False
    return bool(positional(rest))


def config_writes(opts, pos):
    if CONFIG_WRITE & set(opts) or pos[:1] in (["set"], ["unset"], ["edit"], ["rename-section"], ["remove-section"]):
        return True
    if any(a.startswith(("--get", "--list")) for a in opts) or "-l" in opts or pos[:1] in (["get"], ["list"]):
        return False
    return len(pos) > 1


def default_branches(path):
    """Names the clone's default branch goes by: what origin/HEAD points at (read from the file), else main and master."""
    d = path
    while d and not fs(os.path.exists, os.path.join(d, ".git")):
        parent = os.path.dirname(d)
        d = None if parent == d else parent
    try:
        with open(os.path.join(d, ".git", "refs", "remotes", "origin", "HEAD"), encoding="utf-8") as fh:
            head = fh.read().strip()
        if head.startswith("ref: refs/remotes/origin/"):
            return {head[len("ref: refs/remotes/origin/"):], "HEAD"}
    except (OSError, TypeError, ValueError):
        pass
    return {"main", "master", "HEAD"}


def pull_writes(opts, pos, eff):
    """pull moves the original's default branch only when it fast-forwards (`--ff-only`) and names no branch but that one."""
    if "--ff-only" not in opts or len(pos) > 2:
        return True
    return len(pos) == 2 and pos[1].replace("refs/heads/", "", 1) not in default_branches(eff)  # MUTATION-KEY: o_pull_refspec


def fetch_writes(opts, pos):
    """fetch only fills refs/remotes/*; a refspec with a local destination (`a:b`) or --update-head-ok moves a local branch."""
    if "--update-head-ok" in opts:
        return True
    for spec in pos[1:]:
        _, colon, dest = spec.lstrip("+").partition(":")
        if colon and dest and not dest.startswith("refs/remotes/"):
            return True
    return False


def output_files(sub, opts, eff):
    """Files (or, for format-patch, the folder) a read-only git command is told to write: --output, -o of archive and format-patch."""
    names = ["--output"] + (["--output-directory"] if sub == "format-patch" else [])
    short = sub in ("archive", "format-patch")
    out = []
    for i, a in enumerate(opts):
        nxt = opts[i + 1] if i + 1 < len(opts) else ""
        if a in names or (short and a == "-o"):
            out.append(nxt)
        elif a.split("=", 1)[0] in names and "=" in a:
            out.append(a.split("=", 1)[1])
        elif short and a.startswith("-o") and not a.startswith("--"):
            out.append(a[2:])
    return [os.path.join(eff, expand_home(v)) for v in out if v]


def git_effects(sub, rest, dirs):
    """The folders and files `git <sub> <rest>` changes, to be judged as write targets: [] for a read. Reads are an allowlist: a
    subcommand that is not listed changes the repository. `--help` / `-h` always pass."""
    opts = rest[:rest.index("--")] if "--" in rest else rest
    eff, pos = dirs[0], positional(opts)
    if sub is None or "--help" in opts or "-h" in opts:
        return []
    shorts = [a for a in opts if a.startswith("-") and not a.startswith("--")]
    if sub in GIT_WRITES and ("--dry-run" in opts or (sub in DRY_SHORT and any("n" in a[1:] for a in shorts))):
        return []
    outs = output_files(sub, opts, eff)
    if sub in GIT_READS or sub == "archive":
        return outs
    if sub == "format-patch":
        return outs if "--stdout" in opts else (outs or dirs)
    if sub == "bundle" and pos[:1] == ["create"]:  # the bundle file is the only thing written
        return [os.path.join(eff, expand_home(pos[1]))] if len(pos) > 1 else dirs
    if sub in SUB_READS:
        words, bare = SUB_READS[sub]
        return [] if (pos[0] in words if pos else bare) else dirs
    if sub == "fetch":
        write = fetch_writes(opts, pos)
    elif sub == "pull":
        write = pull_writes(opts, pos, eff)
    elif sub == "reflog":
        write = pos[:1] in (["expire"], ["delete"])
    elif sub == "fsck":
        write = "--lost-found" in opts
    elif sub == "hash-object":
        write = "-w" in opts
    elif sub == "symbolic-ref":
        write = len(pos) != 1 or bool({"-d", "--delete", "-m"} & set(opts))
    elif sub == "config":
        write = config_writes(opts, pos)
    elif sub == "apply":
        write = not {"--check", "--stat", "--numstat", "--summary"} & set(rest)
    elif sub in ("branch", "tag"):
        write = branch_tag_writes(sub, rest)
    elif sub == "push":  # a path as the remote is the repository that receives the refs
        remote = pos[0] if pos and ("/" in pos[0] or pos[0][:1] in ".~") else ""
        return dirs + ([os.path.join(eff, expand_home(remote))] if remote else [])
    else:
        write = True
    return dirs if write else outs


def plain_args(argv):
    """Non-option words of a command, without the operands of redirections (an input file is read, not written)."""
    out, skip = [], False
    for tok in argv[1:]:
        if tok in MARKERS:
            continue
        if skip:
            skip = False
        elif is_redirect(tok):
            skip = True
        elif tok and not tok.startswith("-"):
            out.append(tok)
    return out


def edits_in_place(prog, argv):
    """sed / perl run with -i, -i<suffix>, --in-place or a cluster such as -pi; -M..., -I..., -l... and the text of -e are not."""
    if "--in-place" in argv or any(a.startswith("--in-place=") for a in argv):
        return True
    for a in argv[1:]:
        if a == "--":
            break
        if a.startswith("-") and not a.startswith("--"):
            for ch in a[1:]:
                if ch == "i":
                    return True
                if ch in INPLACE_ARG[prog]:
                    break
    return False


def flag_value(core, short, long_):
    """Values of a command's `-x v`, `-xv`, `--long v` and `--long=v` options; `short` is a one-letter string, '' for none."""
    out = []
    for i, a in enumerate(core[1:], 1):
        nxt = core[i + 1] if i + 1 < len(core) else ""
        if a == "-" + short and short or long_ and a == "--" + long_:
            out.append(nxt)
        elif long_ and a.startswith("--" + long_ + "="):
            out.append(a.split("=", 1)[1])
        elif short and a.startswith("-" + short) and not a.startswith("--") and len(a) > 2:
            out.append(a[2:])
    return out


def cluster_has(core, letters, value_letters="", safe=""):
    """(letters present, {value letter: value}) among the short clusters of a command, reading a cluster left to right while it holds
    only `safe` switches; a value letter takes the rest of the cluster, or the next word."""
    seen, values = set(), {}
    for i, a in enumerate(core[1:], 1):
        if not a.startswith("-") or a.startswith("--") or len(a) < 2:
            continue
        for k, ch in enumerate(a[1:], 1):
            if ch in value_letters:
                seen.add(ch)
                values.setdefault(ch, []).append(a[k + 1:] or (core[i + 1] if i + 1 < len(core) else ""))
                break
            if ch in letters:
                seen.add(ch)
            if ch not in letters and ch not in safe:
                break
    return seen, values


def download_targets(prog, core):
    if prog == "curl":
        seen, vals = cluster_has(core, "O", "o", "sSLvkfgIiJjRN#")
        outs = vals.get("o", []) + flag_value(core, "", "output")
        base = (flag_value(core, "", "output-dir") or [""])[0]
        remote = "O" in seen or "--remote-name" in core or "--remote-name-all" in core
        return [os.path.join(base, o) for o in outs if o and o != "-"] + ([base or "."] if remote else [])
    seen, vals = cluster_has(core, "", "OP", "qvdncrNxkEpKb")  # wget
    out, prefix = (vals.get("O", []) + flag_value(core, "", "output-document")), (vals.get("P", []) + flag_value(core, "", "directory-prefix"))
    if "--spider" in core:
        return []
    if out:
        return [os.path.join(prefix[0] if prefix else "", out[0])] if out[0] != "-" else []
    return prefix[:1] or ["."]


def unpack_targets(prog, core):
    if prog in ("tar", "gtar", "bsdtar"):
        first = core[1] if len(core) > 1 else ""
        seen, vals = cluster_has(core, "xO", "CfTXIbVNLHK", TAR_SAFE)
        if first and not first.startswith("-"):  # old style: tar xzf a.tgz
            seen2, vals2 = cluster_has(["tar", "-" + first] + core[2:], "xO", "CfTXIbVNLHK", TAR_SAFE)
            seen, vals = seen | seen2, {k: vals.get(k, []) + vals2.get(k, []) for k in set(vals) | set(vals2)}
        if not ("x" in seen or "--extract" in core or "--get" in core) or "O" in seen or "--to-stdout" in core:
            return []
        return [d for d in vals.get("C", []) + flag_value(core, "", "directory") if d] or ["."]
    if prog == "unzip":
        seen, _ = cluster_has(core, "ltpZzvc", "", "oqnjaLUCsSb")
        return [] if seen else (flag_value(core, "d", "") or ["."])
    if "--dry-run" in core or "--check" in core or "-C" in core:  # patch
        return []
    return flag_value(core, "d", "directory") or ["."]


def find_exec(argv):
    """The commands of a find's -exec / -execdir / -ok / -okdir actions, each up to its `;` or `+`."""
    out, cur = [], None
    for a in argv[1:]:
        if cur is not None:
            if a in (";", "+"):
                out.append(cur)
                cur = None
            else:
                cur.append(a)
        elif a in ("-exec", "-execdir", "-ok", "-okdir"):
            cur = []
    return out + ([cur] if cur else [])


def shell_targets(prog, argv, args, writes, prev=None):
    """(through, entry): the words a shell command writes to. `through` follows links (redirects, cp into, sed -i...); `entry`
    are the operands of the verbs that act on the entry itself (rm, mv, the name ln makes). `prev`: the argv piped into an xargs."""
    through, entry = list(writes), []
    core = argv[:next((i for i, a in enumerate(argv) if a in MARKERS), len(argv))]
    if prog in ENTRY_VERBS:
        entry += args
    elif prog in RM_LIKE:
        through += args
    elif prog in DEST_LIKE:
        dest = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a in ("-t", "--target-directory")]
        dest += [a.split("=", 1)[1] for a in argv if a.startswith("--target-directory=")]
        (entry if prog == "ln" else through).extend(dest or args[-1:] if len(args) > 1 or dest else [])
    elif prog == "dd":
        through += [a[3:] for a in args if a.startswith("of=")]
    elif prog in INPLACE_ARG and edits_in_place(prog, core):
        through += args
    elif prog == "find":
        if "-delete" in argv:
            entry += find_roots(argv) or ["."]
        for sub in find_exec(core):  # the found files are `{}`: the roots of the search stand for them
            if not sub:
                continue
            t, e = shell_targets(os.path.basename(sub[0]), sub, plain_args(sub), [])
            roots = find_roots(core) or ["."]
            through += [x for r in t for x in (roots if r == "{}" else [r])]
            entry += [x for r in e for x in (roots if r == "{}" else [r])]
    elif prog in ("curl", "wget"):
        through += download_targets(prog, core)
    elif prog in ("tar", "gtar", "bsdtar", "unzip", "patch"):
        through += unpack_targets(prog, core)
    if XARGS in argv and prev and os.path.basename(prev[0]) == "find":  # find ... | xargs <writer>: the roots are its operands
        roots = find_roots(prev) or ["."]
        if prog in ENTRY_VERBS:
            entry += roots
        elif prog in RM_LIKE or (prog in INPLACE_ARG and edits_in_place(prog, core)):
            through += roots
    return through, entry


def originals(tool, ti, cwd):
    """O1: the message when the call would change an original code clone under an active session plan, else None.
    Fails open: any error, a missing or unreadable plan, a project without a brain."""
    try:
        fault("originals")
        if tool not in EDITORS and tool != "Bash":
            return None
        raw = strip_heredocs(str(ti.get("command") or "")) if tool == "Bash" else ""
        cmd = scope_subshells(raw)
        file_path = ti.get("file_path") or ti.get("notebook_path") or ""
        named = next((v for v in (ti.get("file_path"), ti.get("notebook_path")) if isinstance(v, str) and v), "")  # a non-string is no path
        path = target_of({"file_path": named}, cwd) if tool in EDITORS and named else ""
        steps = []
        for argv, here in (commands(cmd, cwd) if tool == "Bash" else []):
            if argv[0] not in MARKERS:
                prog = os.path.basename(argv[0])
                steps.append((prog, argv, here, git_parts(argv, here) if prog == "git" else None))
        # where the brain is looked for: the cwd, the file, the absolute words, and where each command really runs (cd, -C)
        reach = [here for _, _, here, _ in steps] + [d for _, _, _, g in steps if g for d in g[2]]
        starts = list(dict.fromkeys([cwd or os.getcwd()] + ([path] if path else []) + [
            expand_home(w) for w in WORD_RE.findall(raw)][:32] + reach[:16]))
        prot, brains = protected_clones(starts)
        if not prot:
            return None
        found = original_hit([path], cwd, prot, brains) if path else None
        prev = None
        for prog, argv, here, g in steps:
            if g:
                through, entry = git_effects(g[0], g[1], g[2]), []
            else:
                through, entry = shell_targets(prog, argv, plain_args(argv), split_redirects(argv)[1], prev)
            prev = argv
            found = found or original_hit(through, here, prot, brains) or original_hit(entry, here, prot, brains, True)
            if found:
                break
        if found:
            name, root = found
            return (f"`{name}` es un repo original (main) y no se toca desde ninguna sesión: solo leer, fetch y pull --ff-only; "
                    f"trabaja en {root}/<devN>/{name} o en el borrador del planner.")
    except (Exception, SystemExit):
        return None
    return None


def expand_home(word):
    return os.path.expanduser(word) if word.startswith("~") else word


def edits_of(tool, ti):
    if tool == "MultiEdit":
        return [e for e in ti.get("edits") or [] if isinstance(e, dict)]
    return [ti]


def memory_line(tool, ti, cwd):
    if tool not in ("Write", "Edit", "MultiEdit"):
        return None
    path = target_of(ti, cwd)
    if os.path.basename(path) != "MEMORY.md" or os.path.basename(os.path.dirname(path)) != "memory":
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            old = fh.read() if probeable(path) else ""
    except (OSError, ValueError):
        old = ""
    if tool == "Write":
        new = str(ti.get("content") or "")
    else:
        new, added = old, []
        for e in edits_of(tool, ti):
            was, now = str(e.get("old_string") or ""), str(e.get("new_string") or "")
            if was and was in new:
                new = new.replace(was, now) if e.get("replace_all") else new.replace(was, now, 1)
            else:
                added.append(now)
        new = "\n".join([new] + added)
    seen = set(old.splitlines())
    long = [l for l in new.splitlines() if l not in seen and len(l) > MEMORY_LINE]  # MUTATION-KEY: memory_line
    if long:
        return (f"una línea nueva del índice mide {len(long[0])} caracteres: el detalle va en el archivo de "
                f"memoria; la línea del índice ≤ {MEMORY_LINE}. Escribe el detalle en su archivo y deja aquí una línea corta.")
    return None


def whole_refusal(path):
    """Why a whole-file read of `path` is refused on the main thread, or None."""
    names = {os.path.basename(path).lower(), os.path.basename(fs(os.path.realpath, path, default=path)).lower()}
    if any(os.path.splitext(n)[1] in IMAGE_EXT for n in names):  # MUTATION-KEY: image
        return "image"
    if not fs(os.path.isfile, path):
        return None
    if names & PROTECTED:
        return "protected"
    if fs(os.path.getsize, path, default=0) > HEAVY_BYTES:  # MUTATION-KEY: size
        return "big"
    return None


def peek_bytes(path, offset, limit):
    total = 0
    try:
        start = max(read_limit(offset or 1), 1)
    except (TypeError, ValueError, OverflowError):
        start = 1
    with open(path, "rb") as fh:
        for n, line in enumerate(fh, 1):
            if n < start:
                continue
            if n >= start + limit:
                break
            total += len(line)
            if total > PEEK_BYTES:
                break
    return total


def read_limit(value):
    """A Read limit / offset counts only as a finite integer; anything else is 0 (a whole-file read)."""
    if isinstance(value, bool):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def heavy_read(ti, cwd):
    path = target_of(ti, cwd)
    why = whole_refusal(path) if path else None
    if why == "image":
        return (f"{os.path.basename(path)} es imagen o PDF: envíala con SendUserFile sin leerla; la revisión "
                "visual es de un sub-agente.")
    if not why:
        return None
    name, kb = os.path.basename(path), fs(os.path.getsize, path, default=0) // 1024
    limit = read_limit(ti.get("limit"))
    if limit < 1:
        return (f"{name} ({kb} KB{', doc protegido' if why == 'protected' else ''}) no se lee entero en el hilo "
                "principal: lee un tramo con offset/limit (≤ 8 KB) o delega en adcm-toolkits:researcher.")
    try:
        size = peek_bytes(path, ti.get("offset"), limit)
    except (OSError, ValueError):
        return None
    if size > PEEK_BYTES:  # MUTATION-KEY: peek
        return (f"el tramo pedido de {name} pasa de 8 KB: pide menos líneas con offset/limit o delega en "
                "adcm-toolkits:researcher.")
    return None


def heavy_bash(cmd, cwd):
    try:
        parsed = commands(cmd, cwd)
    except ValueError:
        return None
    for argv, here in parsed:
        prog = os.path.basename(argv[0])
        if prog not in READERS and prog not in DUMPERS:
            continue
        for tok in words(argv):
            for path in expand(tok, here):
                if not fs(os.path.isfile, path) and os.path.splitext(path)[1].lower() not in IMAGE_EXT:
                    continue
                if prog in DUMPERS and whole_refusal(path):
                    return (f"`{prog}` volcaría {os.path.basename(path)} entero en el hilo principal: usa Read con "
                            "offset/limit (≤ 8 KB) o delega en adcm-toolkits:researcher.")
                big = path.endswith(".jsonl") and fs(os.path.getsize, path, default=0) > TRANSCRIPT_BYTES  # MUTATION-KEY: jsonl
                if big and under_config_projects(path):
                    return "los transcripts son trabajo de un researcher: delega en adcm-toolkits:researcher con un brief."
    return None


def browser(tool, ti):
    low = tool.lower()
    if low.startswith("mcp__") and any(k in low for k in ("chrome", "playwright", "puppeteer", "browser")):  # MUTATION-KEY: browser
        return ("el navegador es de un sub-agente: delega en adcm-toolkits:researcher (o adcm-toolkits:executor-frontend "
                "para la revisión visual).")
    if tool == "Artifact" and str(ti.get("action") or "publish") not in ARTIFACT_OK:
        return "publicar y leer Artifacts es del courier: delega en adcm-toolkits:courier."
    return None


def lines_of(text):
    return len(str(text or "").splitlines())


def edit_cap(tool, ti, path):
    if tool in EDITORS:
        if tool == "Write":
            n = lines_of(ti.get("content"))
        elif tool == "NotebookEdit":
            n = lines_of(ti.get("new_source"))
        else:
            n = max([max(lines_of(e.get("old_string")), lines_of(e.get("new_string"))) for e in edits_of(tool, ti)] or [0])
        exempt = is_handoff(path) or is_memory(path) or (
            path.lower().endswith(".md") and os.path.basename(os.path.dirname(path)) == "qa")
        cap = EXEMPT_CAP if exempt else EDIT_CAP
        if n > cap:  # MUTATION-KEY: edit_cap
            return (f"edición de {n} líneas (> {cap}) en el hilo principal: delega en adcm-toolkits:executor "
                    "con un brief ≤ 40 líneas.")
    if tool == "Bash":
        n = lines_of(ti.get("command"))
        if n > BASH_LINES:
            return (f"comando Bash de {n} líneas (> {BASH_LINES}): eso es un script; delega en adcm-toolkits:executor "
                    "con un brief ≤ 40 líneas.")
    return None


def lock_allows(tool, ti, path):
    if tool == "ToolSearch" and str(ti.get("query") or "").strip() == "select:PushNotification":
        return True
    return tool == "PushNotification" or (
        tool in ("Write", "Edit", "MultiEdit", "Read") and (is_handoff(path) or is_memory(path)))


def budget_key(tool, path):
    key = BUDGET.get(tool)
    return None if key == "read" and (is_handoff(path) or is_memory(path)) else key


def count(st, tool, path):
    key = budget_key(tool, path)
    if key:
        st[key] += 1


def memory_deny(tool, ti, cwd):
    why = memory_line(tool, ti, cwd)
    return deny("M1", why) if why else None


def decide(d, st, tool, ti, cwd):
    path = target_of(ti, cwd)
    if not attended():
        return count(st, tool, path)  # MUTATION-KEY: unattended_count
    comp = st["compactions"]
    if comp >= LOCK_AT:  # MUTATION-KEY: lock
        if not lock_allows(tool, ti, path):
            return deny("R1", "3.ª compactación: guarda estado en el handoff y la memoria y pide /clear a A.")
        return memory_deny(tool, ti, cwd)
    if comp == GATE_AT and not st["handoff_written"]:  # MUTATION-KEY: gate
        if not lock_allows(tool, ti, path):
            return deny("R1b", f"2.ª compactación: escribe el handoff YA en {handoff_target(d, st)}; "
                               f"{HANDOFF_NEEDS} (solo Write/Edit/Read del handoff y la memoria hasta entonces).")
        return memory_deny(tool, ti, cwd)
    found = memory_deny(tool, ti, cwd)
    if found:
        return found
    relaxed = st["direct"] != "off"  # MUTATION-KEY: direct
    if relaxed:
        count(st, tool, path)
        return None
    if st["status"] and tool not in ("ToolSearch", "Skill"):
        st["status_calls"] += 1
        if st["status_calls"] > STATUS_CAP:  # MUTATION-KEY: status
            return deny("R6", "turno de estado: responde ya con digest + git + MRs y ofrece profundizar.")
    why = None
    if tool == "Read":
        why = heavy_read(ti, cwd)
    elif tool == "Bash":
        why = heavy_bash(str(ti.get("command") or ""), cwd)
    if why:
        return deny("R3", why)
    why = browser(tool, ti)
    if why:
        return deny("X1", why)
    why = edit_cap(tool, ti, path)
    if why:
        return deny("X2", why)
    key = budget_key(tool, path)
    if key:
        cap = caps()[key]
        if st[key] >= cap:  # MUTATION-KEY: cap
            return deny("R2", f"presupuesto del hilo principal agotado ({st[key]}/{cap}): {DELEGATE}; solo A lo "
                              "levanta con `modo directo`.")
        st[key] += 1
    return None


def evaluate(d):
    tool, ti, cwd = str(d.get("tool_name") or ""), tool_input(d), str(d.get("cwd") or "")
    fault("pre")
    why = tamper(tool, ti, cwd)
    if why:
        return deny("T0", why)
    why = originals(tool, ti, cwd)  # before the sub-agent return: it binds every thread, direct mode and the counters included
    if why:
        return deny("O1", why)
    if is_sub(d):
        return memory_deny(tool, ti, cwd) if attended() else None
    with session_state(d.get("session_id"), d.get("transcript_path")) as st:
        return decide(d, st, tool, ti, cwd)


def fallback(d, coarse=False):
    """Parse-free decision when evaluation raised or ran over budget: textual T0 always; on the attended main R1 / R1b,
    and outside direct mode the X2 Bash line cap (64 KB included) and R2."""
    tool, ti, cwd = str(d.get("tool_name") or ""), tool_input(d), str(d.get("cwd") or "")
    home = os.path.expanduser("~").casefold()
    raw = json.dumps(ti, ensure_ascii=False).casefold()
    raw = raw.replace("${home}", home).replace("$home", home).replace("~/", home + "/").replace('"~"', '"' + home + '"')
    texts = {SEGMENT} | {p.casefold() for p in forms(state_dir()) | forms(PLUGIN_ROOT) | forms(os.path.dirname(PLUGIN_ROOT))}
    if not os.environ.get("ADCM_GUARD_STATE_DIR"):
        texts |= {p.casefold() for p in forms(os.path.dirname(state_dir()))}
    norm = re.sub(r"`[^`]*`|\$\([^()]*\)", "", raw)  # a substitution may print nothing: drop it
    norm = re.sub(r"[\"'`\\]", "", norm)
    norm = re.sub(r"~(?=/|\s|$|;|&|\))", lambda _: home, norm)
    norm = norm.replace("${home}", home).replace("$home", home)
    if any(t in raw for t in texts) or any(t in norm for t in texts):  # MUTATION-KEY: coarse_norm
        if tool == "Bash" and len(str(ti.get("command") or "")) > MAX_PARSE:  # MUTATION-KEY: size_reason
            return deny("T0", "comando de m\u00e1s de 16 KB que nombra el estado o la instalaci\u00f3n del guard: escribe ese "
                              "archivo con Write o Edit, o divide el comando.")
        return deny("T0", "la evaluaci\u00f3n de reglas fall\u00f3 y la entrada nombra el estado o el plugin del guard; "
                          "reformula el comando sin nombrarlos o delega en un sub-agente con un brief.")
    if is_sub(d) or not attended():
        return None
    try:
        path = target_of(ti, cwd)
    except Exception:
        path = ""
    with session_state(d.get("session_id"), d.get("transcript_path")) as st:
        st["coarse" if coarse else "errors"] += 1
        comp = st["compactions"]
        if comp >= LOCK_AT or (comp == GATE_AT and not st["handoff_written"]):
            if lock_allows(tool, ti, path):
                return None
            rule = "R1" if comp >= LOCK_AT else "R1b"
            return deny(rule, f"{comp}.\u00aa compactaci\u00f3n: solo Write/Edit/Read del handoff y la memoria; "
                              f"{'pide /clear a A' if rule == 'R1' else 'escribe el handoff YA'}.")
        if st["direct"] != "off":
            return None
        cmd = str(ti.get("command") or "") if tool == "Bash" else ""
        if len(cmd) > MAX_PARSE or lines_of(cmd) > BASH_LINES:
            return deny("X2", f"comando Bash de {lines_of(cmd)} l\u00edneas / {len(cmd) // 1024} KB: eso es un script; "
                              "delega en adcm-toolkits:executor con un brief \u2264 40 l\u00edneas.")
        key = budget_key(tool, path)
        if key:
            cap = caps()[key]
            if st[key] >= cap:
                return deny("R2", f"presupuesto del hilo principal agotado ({st[key]}/{cap}): {DELEGATE}.")
            st[key] += 1
    return None


def too_costly(d):
    """Past the CPU budget or the wall safety net: the attended main thread outside direct mode is denied."""
    if is_sub(d) or not attended():
        return None
    with session_state(d.get("session_id"), d.get("transcript_path")) as st:
        if st["direct"] != "off":  # MUTATION-KEY: costly_direct
            return None
        st["coarse"] += 1
    return deny("X3", "el comando es demasiado costoso de evaluar: simplif\u00edcalo o del\u00e9galo en adcm-toolkits:executor.")


def pre_tool(d):
    DEADLINE[0], WALL[0] = time.process_time() + EVAL_SECONDS, time.monotonic() + WALL_SECONDS
    try:
        out = evaluate(d)
        DEADLINE[0] = WALL[0] = 0.0
        return out
    except GuardOversize:
        DEADLINE[0] = WALL[0] = 0.0
        return fallback(d, coarse=True)
    except GuardTimeout as exc:
        DEADLINE[0] = WALL[0] = 0.0
        stalled = isinstance(exc, GuardStall)  # MUTATION-KEY: stall_coarse
        return (None if stalled else too_costly(d)) or fallback(d, coarse=True)
    except Exception as exc:
        log_error(exc, d)
        DEADLINE[0] = WALL[0] = 0.0
        if is_sub(d) or not attended():
            bump_errors(d)
        return fallback(d)  # MUTATION-KEY: fallback


# ---------------------------------------------------------------- UserPromptSubmit

def phrase_region(prompt):
    clean = QUOTED_RE.sub(" ", prompt)
    if len(prompt) <= WHOLE_PROMPT:  # MUTATION-KEY: phrase_region
        return fold(clean)
    lines = [l for l in clean.splitlines() if l.strip()]
    return fold("\n".join(l for l in lines[:1] + lines[-1:] if len(l) <= EDGE_LINE))


def next_direct(current, prompt):
    region = phrase_region(prompt)
    if "modo orquestador" in region:
        return "off"
    verdict = None
    for sentence in re.split(r"[.!?;\n]+", region):
        at = sentence.find("modo directo")
        if at >= 0:
            after = sentence[at + len("modo directo"):]
            negated = NEGATION_RE.search(sentence[:at]) or NEGATION_AFTER_RE.match(after)
            verdict = "off" if negated else "sticky"
    if verdict:
        return verdict
    if "sin tanto lio" in region:
        return "sticky" if current == "sticky" else "turn"
    return "off" if current == "turn" else current


def is_status(prompt):
    if len(prompt) > STATUS_PROMPT:
        return False
    text = " ".join(re.sub(r"[^\w\s]", " ", fold(prompt).replace("'", "")).split())
    return bool(STATUS_RE.fullmatch(text))  # MUTATION-KEY: status_match


def prompt_submit(d):
    if is_sub(d):
        return None
    prompt = str(d.get("prompt") or "")
    owner = not NOT_OWNER_RE.match(prompt)  # MUTATION-KEY: handback
    notes, system = [], None
    with session_state(d.get("session_id"), d.get("transcript_path")) as st:
        st["status"], st["status_calls"] = False, 0
        mode, status = st["direct"], False
        if owner:
            try:
                fault("prompt")
                mode, status = next_direct(st["direct"], prompt), is_status(prompt)
            except Exception as exc:
                log_error(exc, d)
                st["errors"] += 1
                mode, status = st["direct"], False
        if mode != st["direct"]:
            st["direct"] = mode
            system = MODE_TEXT[mode]
            notes.append(system)
        if status:
            st["status"] = True
            notes.append(STATUS_NOTE)
        c = caps()
        near = st["compactions"] >= 1 or st["errors"] > 0 or (st["recovered"] and not st["recovered_told"]) or any(c[k] and st[k] >= 0.8 * c[k] for k in ("bash", "read"))
        if owner or near:
            notes.append(counter_line(st))
    return inject("UserPromptSubmit", notes, system)


# ---------------------------------------------------------------- compaction and session start

def count_boundaries(path):
    total, tail = 0, b""
    try:
        with open(path, "rb") as fh:
            while True:
                chunk = fh.read(CHUNK)
                if not chunk:
                    break
                buf = tail + chunk
                total += buf.count(NEEDLE)
                tail = buf[-(len(NEEDLE) - 1):]
    except (OSError, ValueError):
        return 0
    return total


def pre_compact(d):
    if is_sub(d):
        return None
    with session_state(d.get("session_id"), d.get("transcript_path")) as st:
        st["compactions"] += 1
        st["compact_log"] = (st["compact_log"] + [{"trigger": str(d.get("trigger") or "")[:40], "time": int(time.time())}])[-20:]
        n, known = st["compactions"], dict(st)
    fault("compact")
    target = handoff_target(d, known)
    if n >= 2:
        return (f"[adcm-guard] compactación {n}/{LOCK_AT}: conserva en el resumen la ruta del handoff ({target}), la "
                "ola y la fase en curso y los ids de los agentes vivos.")
    return None


def memory_check(d):
    import subprocess
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check-memory-index.py")
    memory = os.path.join(os.path.dirname(str(d.get("transcript_path") or "")), "memory", "MEMORY.md")
    if not os.path.isfile(script) or not os.path.isfile(memory):
        return None
    try:
        p = subprocess.run([sys.executable, script, "--brief", "--file", memory], capture_output=True, text=True,
                           timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() or None


def session_start(d):
    if is_sub(d):
        return None
    sid = str(d.get("session_id") or "")
    source = d.get("source")
    notes = []
    if source in ("compact", "resume"):
        seen = count_boundaries(str(d.get("transcript_path") or ""))  # MUTATION-KEY: transcript
        with session_state(sid, d.get("transcript_path")) as st:
            st["compactions"] = max(st["compactions"], seen)
            n, known = st["compactions"], dict(st)
        fault("start")
        target = handoff_target(d, known)
        if n == 1:
            notes.append("[adcm-guard] compactación 1/3: a la 2.ª se exige el handoff y a la 3.ª el hilo "
                         "principal se bloquea; delega desde ya.")
        elif n == 2:
            notes.append(f"[adcm-guard] COMPACTACIÓN 2/3: escribe el handoff YA en {target}; {HANDOFF_NEEDS}; hasta entonces solo "
                         "Write/Edit/Read del handoff y la memoria.")
        elif n >= 3:
            notes.append("[adcm-guard] 3.ª compactación: hilo principal bloqueado; guarda estado en el handoff y "
                         "la memoria y pide /clear a A.")
    elif source in ("startup", "clear"):
        last = read_json(index_path(d))
        if last.get("path") and time.time() - float(last.get("time") or 0) < PENDING_SECONDS:
            notes.append(f"[adcm-guard] HANDOFF pendiente: {last['path']}")
        notes.append(memory_check(d))
    prune(safe(sid))
    return inject("SessionStart", notes)


# ---------------------------------------------------------------- PostToolUse: handoff record + stamp

def stamp(path, line):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    lines = text.split("\n")
    hits = [i for i, l in enumerate(lines) if STAMP_RE.match(l)]
    if hits:
        lines[hits[0]] = line
        for i in reversed(hits[1:]):
            del lines[i]
    else:
        start = next((i for i, l in enumerate(lines) if l.startswith("- **")), None)
        if start is None:
            lines = (lines[:-1] if lines and lines[-1] == "" else lines) + [line, ""]
        else:
            end = start
            while end + 1 < len(lines) and lines[end + 1].startswith("- **"):
                end += 1
            lines.insert(end + 1, line)
    new = "\n".join(lines)
    if new != text:
        write_text(path, new)


def post_tool(d):
    if d.get("tool_name") not in ("Write", "Edit", "MultiEdit"):
        return None
    path = target_of(tool_input(d), str(d.get("cwd") or ""))
    if not is_handoff(path) or not fs(os.path.isfile, path):
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            size = len(fh.read())
    except (OSError, ValueError):
        return None
    opens = size >= HANDOFF_MIN  # MUTATION-KEY: handoff_size
    real = real_handoff(path, d)
    if not opens and not real:
        return None
    sid = str(d.get("session_id") or "")
    with session_state(sid, d.get("transcript_path")) as st:
        if opens:
            st["handoff_written"] = True
        st["handoff_path"] = path
        line = (f"- **Main thread:** {st['bash']} Bash · {st['read']} Read · {st['compactions']} compactions "
                f"(session {sid[:8]})")
    fault("post")
    if real:
        write_json(index_path(d), {"path": path, "time": time.time(), "session": sid})
        stamp(path, line)
    return None


HANDLERS = {"PreToolUse": pre_tool, "UserPromptSubmit": prompt_submit, "PreCompact": pre_compact,
            "SessionStart": session_start, "PostToolUse": post_tool}


INPUT = {}


def emit(out):
    if out:
        text = json.dumps(out, ensure_ascii=False) if isinstance(out, dict) else str(out)
        sys.stdout.buffer.write((text + "\n").encode("utf-8", "replace"))
        sys.stdout.flush()


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    if not isinstance(data, dict):
        raise ValueError("hook input is not an object")
    INPUT.update(data)
    handler = HANDLERS.get(data.get("hook_event_name"))
    emit(handler(data) if handler else None)


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:  # fail open: never break a tool call
        log_error(exc, INPUT)
        if INPUT.get("session_id") and not INPUT.get("agent_id"):
            bump_errors(INPUT)
    sys.exit(0)
