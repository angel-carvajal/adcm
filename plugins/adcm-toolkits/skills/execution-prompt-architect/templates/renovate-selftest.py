#!/usr/bin/env python3
"""renovate-selftest - behavioural tests for renovate_check.py (stdlib only).

Usage:
  python3 renovate-selftest.py [--checker PATH] [--only NAME] [--keep]

Builds one throwaway `tempfile` tree per case (brains holding execute.md, task.md,
artifacts.json, scripts/ and a fake skill dir `skilltpl/templates/` whose eighteen template files
have known content), runs the checker as a subprocess (`--brain <dir> --skill-dir <tmp>/skilltpl
[flags]`, PYTHONDONTWRITEBYTECODE=1, HOME=<tmp>) and prints `PASS|FAIL|SKIP <case> [- why]`.
Exit code 1 when any case FAILs.

Every run is asserted twice (plain + --json with the same flags): exit code, <= 40 plain lines,
last line `RENOVATE: up-to-date | needed(a,b) | unparsed (...)` consistent with the exit code
and with json.needed, json.text == plain stdout lines, and the brain tree untouched unless the
case passes --copy-scripts. The informational HOOKS block (merge-guard.py / artifact-guard.py under
$CLAUDE_CONFIG_DIR/hooks, else ~/.claude/hooks) never enters needed; every case runs with both hooks
installed and current unless it says otherwise (case_hooks_review). The MAP block is n/a unless execute.md
loads a code-project-context skill; such fixtures get map_files(), rendered from the real map templates
(case_map_block). Fixtures are generic (Acme, modules/billing, example.com); their
artifacts.json declares `active_account` unless a case drops it on purpose (the ARTIFACTS block
adds a `review: no active_account declared` line and `no_active_account: true` when it is missing).
The checker under test defaults to the renovate_check.py next to this file.
"""
import argparse
import glob
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
RELEASE = "0.34.0"  # what plugin.json, the template Protocol line and __version__ must all say
VERSION = RELEASE  # the checker's own __version__ (read in main) drives the fixtures
FILES = ("status_digest.py", "status-brief.md", "plans-regen.py", "plans-html.tmpl",
         "prompts-regen.py", "prompts-html.tmpl", "courier_preflight.py", "plan_audit.py", "docsync_apply.py",
         "handoff.md.tmpl", "docsync-brief.md", "plan-audit-brief.md", "spend_report.py",
         "session_plan.py", "brain_lock.py", "env_census.py", "hotfix_log.py", "hotfix-prompt.tmpl")
TYPES = ("executor", "auditor", "researcher", "courier", "digester")
MAP_FILES = ("utilities.md", "patterns.md", "where-to-look.md")
BLOCKS = ("scripts", "artifacts", "execute", "task", "rules", "map", "context", "modules")
KEYS = ("version", "target", "brain", "module", "protocol", "blocks", "needed", "invariants", "text")
DONE = "✅🔀"
DOCS = {"en": ("master-plan.md", "detailed-plan.md"),
        "es": ("propuesta-ejecutiva.md", "plan-maestro.md", "plan-detallado.md")}
HDR = {"✅": "✅ DONE (2026-01-05)", "☐": "☐", "🔄": "🔄 IN PROGRESS", "⛔": "⛔ BLOCKED",
       "⏸": "⏸ PAUSED", "🔀": "🔀 MERGED"}
W3 = [("W1", "✅"), ("W2", "☐"), ("W3", "🔄")]
RULE_EN = ("   One counter per session, `model` explicit on every call or an `adcm-toolkits:*` type "
           "(a per-call `model` overrides the type's default: `researcher` + `model: opus` for Opus "
           "investigations; types fix the TOOL SET).")
RULE_ES = ("   Los tipos `adcm-toolkits:*` fijan el conjunto de herramientas; el `model` explícito por llamada "
           "manda sobre el del tipo.")
RULE_BAD_ES = "   Los tipos `adcm-toolkits:*` fijan las herramientas; el `model` se elige en la sesión."
RULE_BAD_EN = "   One counter per session, `model` explicit on every call or an `adcm-toolkits:*` type."
REVIEWER_OK = "@dev (gitlab)"  # a real `@handle (gitlab|github)` value of the header's Reviewer line
REVIEWER_PENDING = "_pending — owner sets it_"  # the template placeholder
MERGE_RULE = ("Every wave ends in an MR/PR for the Reviewer named in the header; Claude never merges: the Reviewer "
              "merges, and the next wave starts only after that merge.")
MERGE_OLD = "| NO-gate | commit without push for review |"  # the pre-0.16 §3 row
AUTO_MERGE = "NO-gate waves: auto-merge the MR when the pipeline is green."  # the retired policy text
AUTO_MERGE_S7 = "Wave policy: auto-merge the MR if pipeline green."  # the retired text as a §7 prompt carries it
NOTIFY_LINE = "Phone ping: PushNotification once per long turn, only when the hook asks."
PHASE_LINES = {"phases": "One clean session per phase: a phase never continues into the next one.",
               "handoff": "Last line of a phase session: HANDOFF: <path>, then /clear and paste the next prompt.",
               "docsync": "Doc-sync phase A leaves `docsync-apply --check` clean before phase B writes.",
               "planaudit": "Phase a step 0: `plan-audit --check` must exit 0 before any code.",
               "mainthread": "- **Main thread:** 12 Bash · 3 Read · 0 compactions (stamped by the hook).",
               "spend": "Phase close: run `spend-report --phase a` and copy its line 1 into the handoff.",
               "launch": "LAUNCH: /model opus · /effort high",
               "evidence": "Phase a step 3a: mr-evidence capture decides the VISUAL CHECK evidence.",
               "session_rule": "A wave starts when the previous wave of its own session is merged.",
               "brain_lock": "Doc-sync ends with `brain-lock commit` (explicit pathspec).",
               "brain_sync": "BRAIN SYNC first: `brain-lock --brain docs sync`.",
               "claim_step": "CLAIM before any work: `session-plan --brain docs --claim W1 --plan <fp>`.",
               "handoff_commit": "Close: `brain-lock --brain docs commit -m \"docs(w1): handoff a\" --push -- handoffs/W1-01-a.md`.",
               "stamp_step": "Doc-sync B: `session-plan --brain docs --stamp`.",
               "lowercase": "Session names are lowercase, and so are their folders.",
               "prompts_line": "The prompts line closes every session end: the LAST line links the prompts page."}
LINKS_ONCE = "The courier's links block is pasted exactly once per delivery close, as the last lines of the final message."
GUARD_TPL = "# fake template artifact-guard.py (selftest v1)\n"
MERGE_GUARD = "# merge-guard hook (selftest)\n"
ES_EX = {"es": True, "nxt": "Siguiente", "blk": "bloqueadas"}
ES_TK = {"es": True, "nxt": "Siguiente"}


class Skip(Exception):
    pass


# ------------------------------------------------------------------ harness
class R:
    def __init__(self, p):
        self.rc, self.out, self.err = p.returncode, p.stdout, p.stderr
        self.lines = p.stdout.splitlines()
        try:
            data = json.loads(p.stdout)
        except ValueError:
            data = None
        self.data = data if isinstance(data, dict) else None


def tpl(name):
    return f"# fake template {name} (selftest v1)\n"


def custom(name):
    return f"# customised {name} (project copy)\n"


def snap(root):
    out = {}
    for dp, dn, fn in os.walk(root):
        for d in dn:
            out[os.path.relpath(os.path.join(dp, d), root) + "/"] = "dir"
        for f in fn:
            p = os.path.join(dp, f)
            try:
                with open(p, "rb") as fh:
                    out[os.path.relpath(p, root)] = hashlib.sha256(fh.read()).hexdigest()
            except OSError:
                out[os.path.relpath(p, root)] = "?"
    return out


def read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


class Ctx:
    def __init__(self, checker, root):
        self.checker, self.root = checker, root
        self.skill = os.path.join(root, "skilltpl")
        for n in FILES:
            self.write("skilltpl/templates/" + n, tpl(n))
        self.write("skilltpl/templates/script-releases.json", "{}\n")  # a readable, empty table: every differing copy reads as custom
        self.write("skilltpl/templates/artifact-guard.py", GUARD_TPL)  # the hook template (not a scripts/ file)
        self.write("cfg/hooks/artifact-guard.py", GUARD_TPL)  # default: both hooks installed, the guard current
        self.write("cfg/hooks/merge-guard.py", MERGE_GUARD)
        self.env = dict(os.environ)
        self.env.update({"PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
                         "PYTHONUTF8": "1", "HOME": root,
                         "CLAUDE_CONFIG_DIR": os.path.join(root, "cfg")})

    def path(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def write(self, rel, content):
        p = self.path(rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(content)
        return p

    def brain(self, name, execute=None, task=None, art=None, scripts="all", docs="en", extra=None, under=""):
        """Create <root>[/under]/<name>/. scripts: 'all' | 'none' | {file: content}; docs: 'en'|'es'|None."""
        rel = (under + "/" if under else "") + name
        os.makedirs(self.path(rel), exist_ok=True)
        if execute is not None:
            self.write(rel + "/execute.md", execute)
        if task is not None:
            self.write(rel + "/task.md", task)
        if art is not None:
            self.write(rel + "/artifacts.json", art_json(art))
        if scripts == "all":
            for n in FILES:
                self.write(rel + "/scripts/" + n, tpl(n))
        elif isinstance(scripts, dict):
            for n, body in scripts.items():
                self.write(rel + "/scripts/" + n, body)
        for n in DOCS.get(docs, ()):
            self.write(rel + "/" + n, f"# {n}\n")
        for r, body in (extra or {}).items():
            self.write(rel + "/" + r, body)
        return self.path(rel)

    def run(self, brain, *flags, skill=True, checker=None):
        cmd = ([sys.executable, checker or self.checker] + (["--brain", brain] if brain else [])
               + (["--skill-dir", self.skill] if skill else []) + list(flags))
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=self.env, cwd=self.root, timeout=60)
        return R(p)


class Check:
    def __init__(self):
        self.problems = []
        self.tag = ""

    def ok(self, cond, what):
        if not cond:
            self.problems.append(self.tag + what)

    def eq(self, got, want, what):
        if got != want:
            self.problems.append(f"{self.tag}{what}: got {got!r}, want {want!r}")

    def has(self, hay, needle, what):
        if needle not in (hay or ""):
            self.problems.append(f"{self.tag}{what}: {needle!r} not in {(hay or '')[:80]!r}")


def dig(d, *path):
    for k in path:
        if isinstance(d, dict):
            d = d.get(k)
        else:
            return None
    return d


def blk(d, name, *rest):
    return dig(d, "blocks", name, *rest)


def anyline(lines, needle):
    return any(needle in x for x in (lines or []))


def both(ctx, t, brain, *flags, rc=0, twin=None, ro=True):
    """Plain + --json with the same flags (the --json run goes on `twin` when given: same fixture,
    separate tree, for flows that write). Checks the shared contract; returns the JSON dict."""
    jb = twin or brain
    before = snap(brain) if ro and not twin else None
    plain = ctx.run(brain, *flags)
    js = ctx.run(jb, "--json", *flags)
    t.eq(plain.rc, rc, "plain exit code")
    t.eq(js.rc, rc, "--json exit code")
    t.ok(len(plain.lines) <= 40, f"plain run prints {len(plain.lines)} lines, cap 40")
    last = plain.lines[-1] if plain.lines else "(empty)"
    if rc == 0:
        t.eq(last, "RENOVATE: up-to-date", "last plain line")
    elif rc == 1:
        t.ok(re.fullmatch(r"RENOVATE: needed\([a-z,]+\)", last) is not None,
             f"last plain line must be 'RENOVATE: needed(a,b)', got {last[:60]!r}")
    else:
        t.ok(last.startswith("RENOVATE: unparsed"), f"last plain line must start 'RENOVATE: unparsed', got {last[:60]!r}")
    d = js.data
    if d is None:
        t.ok(False, f"--json stdout is not a JSON object: {js.out[:50]!r}")
        return None
    t.eq(d.get("text"), [x.replace(brain, jb) for x in plain.lines], "json text == plain stdout lines")
    t.eq(d.get("version"), VERSION, "json version")
    if rc in (0, 1):
        gone = [k for k in KEYS if k not in d]
        t.ok(not gone, f"json lacks keys {gone}")
        t.eq(d.get("target"), VERSION, "json target")
        got = set((d.get("blocks") or {}).keys())
        t.ok(set(BLOCKS) - {"rules"} <= got <= set(BLOCKS) | {"hooks"}, f"json blocks keys, got {sorted(got)}")
        m = re.fullmatch(r"RENOVATE: needed\((.*)\)", last)
        t.eq(d.get("needed"), m.group(1).split(",") if m else [], "json needed == last plain line")
        need = d.get("needed") or []
        t.ok("context" not in need and need == sorted(need, key=lambda n: BLOCKS.index(n) if n in BLOCKS else 99),
             f"needed never holds context and follows the block order, got {need}")
        t.ok("hooks" not in need, f"needed never holds hooks (informational block), got {need}")
        if "--module" not in flags:
            t.eq(os.path.realpath(d.get("brain") or ""), os.path.realpath(jb), "json brain")
    if before is not None:
        t.eq(snap(brain), before, "brain tree untouched by a read-only run")
    return d


# ------------------------------------------------------------------ fixtures
def art(file_, regen=None):
    r = {"file": file_, "title": file_}
    if regen is not None:
        r["regen"] = regen
    return r


def art_json(rows, account=("active_account", "acme")):
    """The registry text. `account` = (key, value) declares the active account, None leaves it undeclared."""
    top = {"close_markers": ["task.md", "execute.md"]}
    if account:
        top[account[0]] = account[1]
    top["artifacts"] = rows
    return json.dumps(top, indent=1) + "\n"


def plans_cmd(lang):
    return f"python3 scripts/plans-regen.py --brain . --lang {lang} plans.html"


def prompts_cmd(lang, ids):
    return f"python3 scripts/prompts-regen.py --brain . --lang {lang} --init {','.join(ids)} prompts.html"


def ok_rows(lang="en", ids=("W1", "W2", "W3")):
    return [art("plans.html", plans_cmd(lang)), art("prompts.html", prompts_cmd(lang, ids))]


def opening(p, where="s2"):
    es = p["es"]
    verb, rd = ('Carga el skill', 'lee') if es else ('Load the skill', 'read')
    out = ([verb, f"`{p['ctx']}`, {rd}"] if p["wrap"] else [f"{verb} `{p['ctx']}`, {rd}"])
    out.append("`docs/execute.md` (this protocol).")
    if p["digest"] is True or (p["digest"] == "s7" and where == "s7"):
        s = ("Then run `python3 docs/scripts/status_digest.py --brain docs`: this wave's deps ✅, "
             "no foreign `[PARTIAL]` open; never read task.md whole.")
        if "digester" in p["types"]:
            s += " Exit 2 → one `adcm-toolkits:digester` with `docs/scripts/status-brief.md`."
        out.append(s)
    else:
        out.append("Then read `docs/task.md`: this wave's deps ✅, no foreign `[PARTIAL]` open.")
    if p["last_log"] == "s2":
        out.append("The digest's LAST LOG line names the open `[PARTIAL]` entry.")
    return out


EXEC_DEFAULTS = dict(protocol=VERSION, types=TYPES, digest=True, last_log="s4", nxt="Next", blk="blocked",
                     rule=True, skills=(), ctx="business-init-acme", prose=(), es=False, trap=False, sim=False,
                     wrap=False, hdrs={}, outside=(), appendix=(),
                     reviewer=True, merge_rule=True, links_once=True, automerge=False, s7text={}, map_step=True, notify=True,
                     phases=True, handoff=True, docsync=True, planaudit=True, mainthread=True, spend=True, launch=True, evidence=True,
                     session_rule=True, brain_lock=True,
                     brain_sync=True, claim_step=True, handoff_commit=True, stamp_step=True,
                     lowercase=True, prompts_line=True)


def exec_doc(waves, **o):
    """execute.md carrying the REAL marker lines of the 0.16.0 template (map_step: a stand-in line), each one switchable. reviewer: True (a real
    handle) | False (no Reviewer line) | a raw value string (e.g. REVIEWER_PENDING); merge_rule / links_once: the 0.16.0
    sentences of §3 / §2b (off: the pre-0.16 §3 row / no sentence); automerge: the retired policy text inside §3;
    map_step: a short §2b step 6 stand-in that names map-refresh (not the template's text);
    s7text: {wave id: line} added inside that wave's §7 prompt block."""
    p = {**EXEC_DEFAULTS, **o}
    ty, es = set(p["types"]), p["es"]
    L = []
    if p["trap"]:
        L += ["<!--", "Draft notes, not part of the protocol.", "## Ghost section", "### Wave W0 ghost", "-->"]
    L += ["# Acme — Execution protocol (Billing revamp)", ""]
    if p["protocol"]:
        L += [f"> **Protocol:** adcm-toolkits {p['protocol']}"]
    if p["reviewer"]:
        val = REVIEWER_OK if p["reviewer"] is True else p["reviewer"]
        L += [f"> **Reviewer:** {val} · **Merge policy:** wait"]  # the line right after the Protocol line
    if p["protocol"] or p["reviewer"]:
        L += [""]
    L += ["> **What this is.** The operating manual of the build. It defines HOW the catalog in",
          "> `detailed-plan.md` gets executed: wave sessions, self-verified loops with the DoD-auto",
          "> as the exit criterion. The copy-paste prompts per wave are at the end (§7).", ""]
    if p["prose"]:
        L += [*p["prose"], ""]
    L += ["## 1. Principles", "",
          "1. **Session = one wave: 1–4 coupled tasks, one branch/MR per wave.**",
          "2. **The loop ends by DoD, not by fatigue.** Max 5 rounds; the same failure 3 times → stop.",
          "7. **Agent budget 20 with fixed roles.** The main session ORCHESTRATES and integrates."]
    if "researcher" in ty:
        L.append("   `opus` agents investigate (`adcm-toolkits:researcher`, called with `model: opus`),")
    if "auditor" in ty:
        L.append("   review regression and verify (`adcm-toolkits:auditor`) (quota 10 per session);")
    if "executor" in ty:
        L.append("   `sonnet` agents (`adcm-toolkits:executor`) implement NO-gate tasks from briefs.")
    if "courier" in ty:
        L.append("   One delivery `adcm-toolkits:courier` per batch, `sonnet` always.")
    if p["rule"] is True:
        L.append(RULE_ES if es else RULE_EN)
    elif p["rule"]:
        L.append(p["rule"])
    if p["sim"]:
        L += ["11. **SIMPLIFY — one pass per wave** with the packaged `code-simplifier:code-simplifier`."]
    L += ["", "## 2. Canonical wave-prompt template", "", "```text", *opening(p), "",
          "# GOAL — Wave <Wx>: <titles>", "- [ ] <command> → <expected result>", "",
          "# WORKFLOW (fan-out)", "## Executor brief — <ID>", "<TASK · FILES · SKILLS · DELIVERABLE>",
          "## Simplifier brief", "<one per wave, ≤20 lines>", "```", ""]
    nxt = f"**{p['nxt']}:**" if p["nxt"] else "next command"
    blk_ = f"**{p['blk']}**" if p["blk"] else "blocked"
    L += ["## 2b. Doc-sync at close (mandatory)", "", "Closing a wave updates ALL plan docs in ONE pass:", "",
          f"1. **`task.md`** — logbook entry (date of execution · branch/MR · tasks closed · {blk_} ·",
          f"   files touched · notes · wall clock · agents used n/20 · escalations · {nxt} exact next",
          "   command/prompt, or \"wave closed\") AND the wave-map status flip.",
          "2. **`execute.md` §7** — this wave's prompt header flip."]
    if p["map_step"]:
        L += ["6. **map** — a wave that touched code runs `map-refresh --project <root> --brain <dir>`."]
    L += [""]
    if p["notify"]:
        L += [NOTIFY_LINE, ""]
    if p["links_once"]:
        L += [LINKS_ONCE, ""]
    L += [PHASE_LINES[k] for k in PHASE_LINES if p[k]] + [""]
    L += ["## 3. Delivery / merge policy", ""]
    L += [MERGE_RULE, ""] if p["merge_rule"] else ["| Wave type | Delivery |", "|---|---|", MERGE_OLD, ""]
    if p["automerge"]:
        L += [AUTO_MERGE, ""]
    s4 = "The resuming session runs `python3 docs/scripts/status_digest.py --brain docs`" if p["digest"] is True \
        else "The resuming session reads the logbook"
    if p["last_log"] == "s4":
        s4 += " (LAST LOG gives the `[PARTIAL]` entry's next/blocked/agents)"
    L += ["## 4. Checkpoint / resume", "",
          "If a session dies mid-wave: partial state lives in the wave branch and a `[PARTIAL]` entry.",
          s4 + ".", "",
          "## 5. Wave map (identity; fine ORDER is set by task.md)", "",
          "| Wave | Tasks | Gate | Skills to load | Base branch | Depends on |", "|---|---|---|---|---|---|"]
    for i, (w, _) in enumerate(waves):
        L.append(f"| **{w}** | T-{w}-1 | — | business-init-acme | main | {waves[i - 1][0] if i else '—'} |")
    L += ["", "## 6. Attack checklists (adversarial verification per gate)", "",
          "- **W1**: tenant escapes, rounding drift.", *p["outside"], "",
          "## 7. Wave prompts (instantiated, copy-paste)", "",
          "> Each wave header carries a status marker; the canonical status is the task.md wave map.", ""]
    for i, (w, g) in enumerate(waves):
        L += [p["hdrs"].get(w) or f"### {'Ola' if es else 'Wave'} {w} — {HDR[g]}", "", "```text", *opening(p, "s7"), "",
              f"# GOAL — Wave {w}: Invoices", "- [ ] pytest -q → exit 0", "",
              "# WORKFLOW (fan-out)", f"## Executor brief — T-{w}-1", f"- TASK: T-{w}-1 — Round invoices",
              "- FILES: src/invoice.py — rounding"]
        if w in p["skills"]:
            L.append(f"- SKILLS: {p['ctx']}")
        L += ["- DOD-SLICE: pytest -q → exit 0", "", "## Simplifier brief", "- FILES: src/invoice.py"]
        if p["trap"] and i == 1:
            L.append("### Wave W9 (quoted inside a fence)")
        if w in p["s7text"]:
            L.append(p["s7text"][w])
        L += ["```", ""]
    if p["appendix"]:
        L += list(p["appendix"])
    return "\n".join(L)


def task_doc(waves, pending="canonical", nxt="Next", n_log=2, es=False):
    L = ["# Acme — Task tracker: Billing revamp", "", "> Execution state of the billing revamp.", "",
         "## Mapa de olas" if es else "## Wave map", "",
         "| Estado | Ola | Tareas | Gate | Skills | Rama | Depende de |" if es else
         "| Status | Wave | Tasks | Gate | Skills to load | Base branch | Depends on |",
         "|---|---|---|---|---|---|---|"]
    for i, (w, g) in enumerate(waves):
        L.append(f"| {g} | **{w}** | T-{w}-1 | — | business-init-acme | main | {waves[i - 1][0] if i else '—'} |")
    L += ["", "Status legend: ☐ pending · 🔄 in progress · ⛔ blocked (DoD-human pending) · ✅ done.", ""]
    if pending == "canonical":
        L += ["## DoD-human pending", "", "| # | Item | Owner | Blocks | Due |", "|---|---|---|---|---|",
              "| 1 | Approve the invoice template | A | W2 | — |", ""]
    elif pending:
        L += [f"## {pending}", "", "| # | Qué | Bloquea | Límite |", "|---|---|---|---|",
              "| 1 | Aprobar la plantilla de factura | W2 | — |", ""]
    L += ["## Weekly burn", "", "| Week | Planned | Closed | Burn | Action |", "|---|---|---|---|---|", "",
          "## Bitácora" if es else "## Logbook", "", "Append one entry per wave session.", ""]
    for i in range(1, n_log + 1):
        L += [f"### 2026-01-0{i} — {'Ola' if es else 'Wave'} W{i}", "",
              f"- **Branch/MR:** feat/acme-w{i} (https://example.com/acme/mr/{i})",
              f"- **Tasks closed:** T-W{i}-1 · **Blocked:** none",
              f"- **{nxt}:** run the next prompt" if nxt else "- **Notes/decisions:** none", ""]
    return "\n".join(L)


def fresh(ctx, name, waves=W3, ex=None, tk=None, rows=None, under="", **kw):
    """A fully up-to-date current-protocol brain: SKILLS on every pending wave unless `skills` says otherwise."""
    ex = dict(ex or {})
    ex.setdefault("skills", {w for w, g in waves if g not in DONE})
    return ctx.brain(name, execute=exec_doc(waves, **ex), task=task_doc(waves, **(tk or {})),
                     art=ok_rows(ids=[w for w, _ in waves]) if rows is None else rows, under=under, **kw)


LEGACY_FLAGS = dict(protocol=None, types=(), digest=False, last_log=None, nxt=None, blk=None, rule=False,
                    reviewer=False, merge_rule=False, links_once=False, map_step=False, notify=False,
                    phases=False, handoff=False, docsync=False, planaudit=False, mainthread=False, spend=False, launch=False, evidence=False,
                    session_rule=False, brain_lock=False,
                    brain_sync=False, claim_step=False, handoff_commit=False, stamp_step=False, lowercase=False, prompts_line=False)


def legacy_08(ctx, name, under="", scripts="none"):
    waves = [("W1", "☐"), ("W2", "☐")]
    ex = exec_doc(waves, prose=["Built with adcm-toolkits 0.8.0 (see the plugin changelog)."], **LEGACY_FLAGS)
    return ctx.brain(name, execute=ex, task=task_doc(waves, pending=None, nxt=None, n_log=1),
                     art=[art("plans.html"), art("prompts.html", "")], scripts=scripts, docs="en", under=under)


def module_files(prefix):
    waves = [("W1", "☐")]
    return {prefix + "/execute.md": exec_doc(waves, **LEGACY_FLAGS),
            prefix + "/task.md": task_doc(waves, pending=None, nxt=None, n_log=1),
            prefix + "/artifacts.json": art_json([art("plans.html")])}


def count_h2(text):
    """`## ` headings outside fences and HTML comments, plus the naive count for comparison."""
    real = naive = 0
    fence = comment = False
    for ln in text.split("\n"):
        s = ln.strip()
        if ln.startswith("## "):
            naive += 1
            real += not (fence or comment)
        if s.startswith("```"):
            fence = not fence
        if not fence:
            if s.startswith("<!--") and "-->" not in s:
                comment = True
            elif "-->" in s:
                comment = False
    return real, naive


MARKERS_ON = {"digest_line": True, "last_log_s4": True, "next_label": True, "blocked_label": True,
              "model_rule": True, "protocol_line": True, "reviewer_line": True, "merge_rule": True, "links_once": True,
              "map_step": True, "notify_rule": True, "phase_sessions": True, "handoff_token": True,
              "docsync_check": True, "plan_audit_check": True, "main_thread": True,
              "spend_report": True, "launch_line": True, "evidence_ask": True,
              "session_rule": True, "brain_lock": True,
              "brain_sync": True, "claim_step": True, "handoff_commit": True, "stamp_step": True,
              "lowercase_lanes": True, "prompts_line": True}


def markers_check(t, d, **want):
    m = blk(d, "execute", "markers") or {}
    types = m.get("types") or {}
    t.eq({k: bool(types.get(k)) for k in TYPES}, {k: want.get("types", {}).get(k, True) for k in TYPES}, "markers.types")
    for k, v in MARKERS_ON.items():
        t.eq(m.get(k), want.get(k, v), f"markers.{k}")


# ------------------------------------------------------------------ cases
def case_fresh_0141_up_to_date(ctx, t):
    b = fresh(ctx, "brain")
    d = both(ctx, t, b, "--invariants")
    if d:
        t.eq(d.get("needed"), [], "needed")
        t.eq(d.get("module"), None, "module")
        t.eq(dig(d, "protocol", "found"), VERSION, "protocol.found")
        t.eq(dig(d, "protocol", "inferred"), ".".join(RELEASE.split(".")[:2]), "protocol.inferred")
        t.eq([blk(d, "scripts", k) for k in ("state", "missing", "outdated", "copied")], ["ok", [], [], []], "scripts block")
        t.eq([blk(d, "artifacts", k) for k in ("state", "total", "rows_without_regen")], ["ok", 2, []], "artifacts block")
        t.eq(blk(d, "execute", "state"), "ok", "execute.state")
        markers_check(t, d)
        t.eq(blk(d, "execute", "markers", "skills_lines"), {"have": 2, "pending_waves": 2}, "skills_lines (the done wave needs none)")
        t.eq([blk(d, "task", k) for k in ("state", "shape", "last_entry_has_next")], ["ok", "canonical", True], "task block")
        t.has(blk(d, "task", "heading") or "", "DoD-human pending", "task.heading")
        t.eq(blk(d, "modules"), [], "modules")
        inv = d.get("invariants")
        four = ("s7_wave_headers", "h2_sections", "logbook_entries", "wave_rows")
        t.ok(isinstance(inv, dict) and sorted(inv) == sorted(four) and all(isinstance(v, int) for v in inv.values()),
             f"--invariants fills exactly the four identity counters, got {inv!r}")
        t.ok(isinstance(dig(d, "stats", "execute_lines"), int), f"stats.execute_lines is an int, got {d.get('stats')!r}")
    d = ctx.run(b, "--json").data
    t.eq((d or {}).get("invariants", "absent"), None, "invariants is null without --invariants")
    flat = os.path.join(ctx.root, "flat")
    os.makedirs(flat)
    shutil.copy(ctx.checker, os.path.join(flat, "renovate_check.py"))
    for n in FILES:
        ctx.write("flat/" + n, tpl(n))
    r = ctx.run(b, skill=False, checker=os.path.join(flat, "renovate_check.py"))
    t.eq(r.rc, 0, "without --skill-dir the templates are the checker's own directory (flat layout)")


def case_legacy_08(ctx, t):
    b = legacy_08(ctx, "legacy")
    d = both(ctx, t, b, rc=1)
    if not d:
        return
    t.eq(d.get("needed"), ["scripts", "artifacts", "execute", "task"], "needed")
    t.eq(dig(d, "protocol", "found"), None, "protocol.found (prose 'adcm-toolkits 0.8.0' is not a Protocol line)")
    t.eq(dig(d, "protocol", "inferred"), "0.8", "protocol.inferred")
    t.eq(blk(d, "scripts", "state"), "missing", "scripts.state")
    t.eq(sorted(blk(d, "scripts", "missing") or []), sorted(FILES), "scripts.missing lists the eighteen files")
    t.eq([blk(d, "scripts", "outdated"), blk(d, "scripts", "copied")], [[], []], "scripts outdated/copied")
    t.eq([blk(d, "artifacts", "state"), blk(d, "artifacts", "total")], ["missing", 2], "artifacts state/total")
    rows = [{"file": "plans.html", "suggest": plans_cmd("en")},
            {"file": "prompts.html", "suggest": prompts_cmd("en", ("W1", "W2"))}]
    t.eq(blk(d, "artifacts", "rows_without_regen"), rows, "rows_without_regen (absent and empty regen; --init in wave-map order)")
    for r in rows:
        t.ok(anyline(d.get("text"), r["suggest"]), f"plain output prints the suggestion for {r['file']}")
    t.eq(blk(d, "execute", "state"), "missing", "execute.state")
    markers_check(t, d, types={k: False for k in TYPES}, **{k: False for k in MARKERS_ON})
    t.eq(blk(d, "execute", "markers", "skills_lines"), {"have": 0, "pending_waves": 2}, "skills_lines")
    t.eq([blk(d, "task", k) for k in ("state", "shape", "heading", "last_entry_has_next")],
         ["missing", "missing", None, False], "task block")


def case_legacy_011(ctx, t):
    waves = [("W1", "✅"), ("W2", "☐"), ("W3", "☐")]
    ex = exec_doc(waves, sim=True, prose=["Prompts page: `python3 docs/scripts/prompts-regen.py --init W1,W2,W3 prompts.html`."],
                  **LEGACY_FLAGS)
    rows = [art("plans.html"), art("prompts.html", "python3 .build/render-prompts.py --titles prompts-titles.json --out prompts.html")]
    scripts = {"prompts-regen.py": custom("prompts-regen.py"), "prompts-html.tmpl": tpl("prompts-html.tmpl")}
    b = ctx.brain("legacy", execute=ex, task=task_doc(waves, pending="Pendientes humanos (DoD-human)", nxt=None, n_log=1),
                  art=rows, scripts=scripts, docs="es")
    d = both(ctx, t, b, rc=1)
    if d:
        t.eq(d.get("needed"), ["scripts", "artifacts", "execute"], "needed (task is ok in its legacy shape)")
        t.eq(dig(d, "protocol", "found"), None, "protocol.found")
        t.eq(dig(d, "protocol", "inferred"), "0.11", "protocol.inferred (code-simplifier / prompts-regen mentioned)")
        t.eq([blk(d, "scripts", "custom"), blk(d, "scripts", "outdated")], [["prompts-regen.py"], []],
             "scripts.custom (same file name, different sha256, not in the table)")
        t.eq(sorted(blk(d, "scripts", "missing") or []),
             sorted(["status_digest.py", "status-brief.md", "plans-regen.py", "plans-html.tmpl", "courier_preflight.py",
                     "plan_audit.py", "docsync_apply.py", "handoff.md.tmpl", "docsync-brief.md", "plan-audit-brief.md",
                     "spend_report.py", "session_plan.py", "brain_lock.py", "env_census.py", "hotfix_log.py", "hotfix-prompt.tmpl"]),
             "scripts.missing")
        t.eq(blk(d, "scripts", "state"), "missing", "scripts.state (missing wins; custom is informational)")
        t.eq([blk(d, "artifacts", "state"), blk(d, "artifacts", "total")], ["missing", 2], "artifacts state/total")
        t.eq(blk(d, "artifacts", "rows_without_regen"), [{"file": "plans.html", "suggest": plans_cmd("es")}],
             "rows_without_regen (a regen of another shape counts ok; Spanish docs set -> --lang es)")
        t.eq(blk(d, "execute", "state"), "missing", "execute.state")
        t.eq([blk(d, "task", "state"), blk(d, "task", "shape")], ["ok", "legacy"], "task state/shape")
        t.has(blk(d, "task", "heading") or "", "Pendientes humanos", "task.heading")
    # Only a differing copy: informational, never needed; --force-custom still overwrites it.
    t.tag = "(only outdated) "
    only = {n: tpl(n) for n in FILES}
    only["prompts-regen.py"] = custom("prompts-regen.py")
    a = fresh(ctx, "only-outdated", under="a", scripts=only)
    b = fresh(ctx, "only-outdated", under="b", scripts=only)
    d = both(ctx, t, a)
    if d:
        t.eq(d.get("needed"), [], "needed (a customised copy never puts scripts in needed)")
        t.eq([blk(d, "scripts", k) for k in ("state", "missing", "outdated", "custom")], ["ok", [], [], ["prompts-regen.py"]], "scripts block")
        t.ok("SCRIPTS ok · custom: prompts-regen.py" in (d.get("text") or []), "plain line 'SCRIPTS ok · custom: prompts-regen.py'")
    d = both(ctx, t, a, "--copy-scripts", "--force-custom", twin=b, ro=False)
    if d:
        t.eq(blk(d, "scripts", "copied"), ["prompts-regen.py"], "scripts.copied (--force-custom overwrites)")
        t.eq(read(os.path.join(b, "scripts", "prompts-regen.py")), tpl("prompts-regen.py"), "the copy now equals the template")
        t.eq([blk(d, "scripts", "state"), blk(d, "scripts", "custom")], ["ok", []], "scripts block after the force")
    # 0.13 shape: digest line + LAST LOG, no role types, no Protocol line.
    t.tag = "(0.13) "
    ex = exec_doc(waves, sim=True, **{**LEGACY_FLAGS, "digest": True, "last_log": "s4"})
    b = ctx.brain("legacy-013", execute=ex, task=task_doc(waves), art=ok_rows(ids=["W1", "W2", "W3"]))
    d = both(ctx, t, b, rc=1)
    if d:
        t.eq(dig(d, "protocol", "inferred"), "0.13", "protocol.inferred")
        t.eq(blk(d, "execute", "state"), "partial", "execute.state")
        markers_check(t, d, types={k: False for k in TYPES}, next_label=False, blocked_label=False,
                      model_rule=False, protocol_line=False, reviewer_line=False, merge_rule=False, links_once=False,
                      map_step=False, notify_rule=False, phase_sessions=False, handoff_token=False,
                      docsync_check=False, plan_audit_check=False, main_thread=False,
                      spend_report=False, launch_line=False, evidence_ask=False,
                      session_rule=False, brain_lock=False,
                      brain_sync=False, claim_step=False, handoff_commit=False, stamp_step=False, lowercase_lanes=False, prompts_line=False)
        t.eq(d.get("needed"), ["execute"], "needed")


def case_skills_partial(ctx, t):
    def go(tag, waves, ex):
        """One current brain with exactly one thing wrong in execute.md: needed == [execute], partial."""
        t.tag = f"({tag}) "
        d = both(ctx, t, fresh(ctx, "b-" + re.sub(r"\W+", "-", tag), waves, ex=ex), rc=1)
        if d:
            t.eq(d.get("needed"), ["execute"], "needed")
            t.eq(blk(d, "execute", "state"), "partial", "execute.state")
        return d

    d = go("1 of 2 pending", W3, {"skills": {"W2"}})
    if d:
        t.eq(blk(d, "execute", "markers", "skills_lines"), {"have": 1, "pending_waves": 2}, "skills_lines")
        markers_check(t, d)
    d = go("done wave only", W3, {"skills": {"W1"}})
    if d:
        t.eq(blk(d, "execute", "markers", "skills_lines"), {"have": 0, "pending_waves": 2},
             "skills_lines (a SKILLS line on a done wave does not count)")
    five = [("W1", "✅"), ("W2", "🔀"), ("W3", "⛔"), ("W4", "⏸"), ("W5", "🔄")]
    d = go("glyphs", five, {"skills": {"W3", "W4"}})
    if d:
        t.eq(blk(d, "execute", "markers", "skills_lines"), {"have": 2, "pending_waves": 3},
             "skills_lines (⛔ ⏸ 🔄 are pending; ✅ 🔀 are not)")
    d = go("no protocol line", W3, {"protocol": None, "reviewer": False})  # the Reviewer line belongs right after the Protocol line
    if d:
        t.eq(dig(d, "protocol", "found"), None, "protocol.found")
        t.eq(dig(d, "protocol", "inferred"), "0.14", "protocol.inferred (role types present)")  # heuristic ladder: types → 0.14
        markers_check(t, d, protocol_line=False, reviewer_line=False)
    d = go("types missing", W3, {"types": ("executor", "auditor", "researcher")})
    if d:
        markers_check(t, d, types={"courier": False, "digester": False})
    d = go("LAST LOG outside s4", W3, {"last_log": "s2"})
    if d:
        markers_check(t, d, last_log_s4=False)


def exec_line(d):
    return next((x for x in (d.get("text") or []) if x.startswith("EXECUTE")), "")


def case_merge_markers(ctx, t):
    """The Reviewer header line, the §3 `Claude never merges` rule, the §2b `exactly once per delivery close` rule
    (0.16.0) and the §2b `map-refresh` call (map-step)."""
    names = {"reviewer_line": "reviewer-line", "merge_rule": "merge-rule", "links_once": "links-once",
             "map_step": "map-step", "notify_rule": "notify-rule"}  # json key -> FLAGS text
    option = {"reviewer_line": "reviewer", "merge_rule": "merge_rule", "links_once": "links_once",
              "map_step": "map_step", "notify_rule": "notify"}  # json key -> exec_doc switch

    def go(tag, ex, rc=1):
        """One current brain with exactly one thing different in execute.md (rc 1: needed == [execute], partial)."""
        t.tag = f"({tag}) "
        d = both(ctx, t, fresh(ctx, "m-" + re.sub(r"\W+", "-", tag), W3, ex=ex), rc=rc)
        if d and rc:
            t.eq(d.get("needed"), ["execute"], "needed")
            t.eq(blk(d, "execute", "state"), "partial", "execute.state")
        return d

    pending_line = lambda d: next((x for x in (d.get("text") or []) if "reviewer pending" in x), None)
    # (a) each marker off alone: needed == [execute], that marker False, `lacks` names it and only it
    for key, name in names.items():
        d = go(f"{key} off", {option[key]: False})
        if d:
            markers_check(t, d, **{key: False})
            line = exec_line(d)
            t.ok(name in line, f"EXECUTE line names {name}, got {line!r}")
            t.ok(not [n for k, n in names.items() if k != key and n in line], f"EXECUTE line names only {name}, got {line!r}")
            t.ok(pending_line(d) is None, "no 'reviewer pending' line when there is no Reviewer line at all")
    # (b) the retired policy text inside §3 is named, even next to the fixed sentence
    d = go("auto-merge text in §3", {"automerge": True})
    if d:
        t.ok("auto-merge" in exec_line(d), f"EXECUTE line names auto-merge, got {exec_line(d)!r}")
        t.eq([blk(d, "execute", "markers", k) for k in ("reviewer_line", "links_once")], [True, True],
             "the other 0.16.0 markers stay True")
    # (c) ...but only inside §3: the same words in the intro prose are history, not policy
    t.tag = "(auto-merge outside §3) "
    d = both(ctx, t, fresh(ctx, "m-outside", W3, ex={"prose": ["Auto-merge of the MR was retired: Claude never opens a merge on its own."]}))
    if d:
        t.eq(d.get("needed"), [], "needed (an 'auto-merge' outside §3 is not flagged)")
        markers_check(t, d)
    # (c2) a pending wave's §7 prompt is what a session actually runs: the retired text there is named too (✅ waves are history)
    for g in "☐🔄⛔⏸":
        t.tag = f"(auto-merge text in the §7 prompt of a {g} wave) "
        d = both(ctx, t, fresh(ctx, f"m-s7-{ord(g)}", [("W1", "✅"), ("W2", g), ("W3", "☐")],
                               ex={"s7text": {"W2": AUTO_MERGE_S7}}), rc=1)
        if d:
            t.eq(d.get("needed"), ["execute"], "needed")
            t.eq(blk(d, "execute", "state"), "partial", "execute.state")
            t.eq(blk(d, "execute", "markers", "auto_merge"), True, "markers.auto_merge")
            t.ok("auto-merge" in exec_line(d), f"EXECUTE line names auto-merge, got {exec_line(d)!r}")
            markers_check(t, d)
    t.tag = "(auto-merge text only in a ✅ / 🔀 wave §7) "
    for g in "✅🔀":
        d = both(ctx, t, fresh(ctx, "m-s7-done-" + str(ord(g)), [("W1", g), ("W2", "☐"), ("W3", "🔄")],
                               ex={"s7text": {"W1": AUTO_MERGE_S7}}))
        if d:
            t.eq(d.get("needed"), [], f"needed (a {g} wave's retired text is history)")
            t.eq(blk(d, "execute", "markers", "auto_merge"), False, "markers.auto_merge")
            markers_check(t, d)
    # (d) a pending Reviewer is advice: a review line, never needed
    d = go("reviewer pending", {"reviewer": REVIEWER_PENDING}, rc=0)
    if d:
        markers_check(t, d)
        t.eq(d.get("needed"), [], "needed (a placeholder Reviewer never makes a brain needed)")
        ln = pending_line(d)
        t.ok(ln is not None and "review:" in ln and "reviewer pending → owner sets @handle" in ln,
             f"plain output has a 'review: reviewer pending → owner sets @handle' line, got {ln!r}")
    d = go("reviewer pending + merge-rule off", {"reviewer": REVIEWER_PENDING, "merge_rule": False})
    if d:
        markers_check(t, d, merge_rule=False)
        t.ok(pending_line(d) is not None, "the review line is printed next to a real execute finding")
        t.ok("reviewer-line" not in exec_line(d), f"a placeholder value still counts as the Reviewer line, got {exec_line(d)!r}")
    # (e) a real handle (either forge): nothing to say
    for forge in ("gitlab", "github"):
        d = go(f"reviewer @dev ({forge})", {"reviewer": f"@dev ({forge})"}, rc=0)
        if d:
            markers_check(t, d)
            t.ok(pending_line(d) is None, "a real @handle prints no 'reviewer pending' line")
            t.eq(d.get("needed"), [], "needed")


def case_phase_markers(ctx, t):
    """0.22.0: the phase-protocol literals of execute.md (five from 0.22.0, spend-report and LAUNCH from 0.23.0, mr-evidence capture from 0.24.0, session-rule and brain-lock from 0.25.0), each detected alone; a 0.21 protocol lacks all."""
    names = {"phase_sessions": "phase-sessions", "handoff_token": "handoff-token", "docsync_check": "docsync-check",
             "plan_audit_check": "plan-audit-check", "main_thread": "main-thread",
             "spend_report": "spend-report", "launch_line": "launch-line", "evidence_ask": "evidence-ask",
             "session_rule": "session-rule", "brain_lock": "brain-lock",
             "brain_sync": "brain-sync", "claim_step": "claim-step", "handoff_commit": "handoff-commit",
             "stamp_step": "stamp-step", "lowercase_lanes": "lowercase-lanes", "prompts_line": "prompts-line"}
    option = {"phase_sessions": "phases", "handoff_token": "handoff", "docsync_check": "docsync",
              "plan_audit_check": "planaudit", "main_thread": "mainthread",
              "spend_report": "spend", "launch_line": "launch", "evidence_ask": "evidence",
              "session_rule": "session_rule", "brain_lock": "brain_lock",
              "brain_sync": "brain_sync", "claim_step": "claim_step", "handoff_commit": "handoff_commit",
              "stamp_step": "stamp_step", "lowercase_lanes": "lowercase", "prompts_line": "prompts_line"}
    for key, name in names.items():
        t.tag = f"({key} off) "
        d = both(ctx, t, fresh(ctx, "p-" + key, W3, ex={option[key]: False}), rc=1)
        if d:
            t.eq(d.get("needed"), ["execute"], "needed")
            t.eq(blk(d, "execute", "state"), "partial", "execute.state")
            markers_check(t, d, **{key: False})
            line = exec_line(d)
            t.ok(name in line, f"EXECUTE line names {name}, got {line!r}")
            t.ok(not [n for k, n in names.items() if k != key and n in line], f"EXECUTE line names only {name}, got {line!r}")
    t.tag = "(all off: a 0.21 protocol) "
    d = both(ctx, t, fresh(ctx, "p-all", W3, ex={o: False for o in option.values()}), rc=1)
    if d:
        t.eq(d.get("needed"), ["execute"], "needed")
        markers_check(t, d, **{k: False for k in names})
        t.ok(all(n in exec_line(d) for n in names.values()), f"EXECUTE line names all, got {exec_line(d)!r}")
    t.tag = "(literals in a comment only) "
    comment = "<!-- One clean session per phase · HANDOFF: <path> · docsync-apply --check · plan-audit --check · **Main thread:** -->"
    d = both(ctx, t, fresh(ctx, "p-comment", W3, ex={**{o: False for o in option.values()}, "prose": [comment]}), rc=1)
    if d:
        markers_check(t, d, **{k: False for k in names})


def case_markers_028(ctx, t):
    """0.28.0: a 0.27 execute.md (no BRAIN SYNC, CLAIM, handoff commits or --stamp) is flagged and named; a 0.28 one passes."""
    four = ("brain_sync", "claim_step", "handoff_commit", "stamp_step")
    t.tag = "(0.27 execute.md) "
    d = both(ctx, t, fresh(ctx, "m27", W3, ex={k: False for k in four}), rc=1)
    if d:
        t.eq(d.get("needed"), ["execute"], "needed")
        markers_check(t, d, **{k: False for k in four})
        line = exec_line(d)
        t.ok("brain-sync, claim-step, handoff-commit, stamp-step" in line, f"EXECUTE line names the four, got {line!r}")
    t.tag = "(0.28 execute.md) "
    d = both(ctx, t, fresh(ctx, "m28", W3), rc=0)
    if d:
        t.eq(d.get("needed"), [], "needed")


def case_markers_0311(ctx, t):
    """0.31.1: a 0.31.0 execute.md (no lowercase naming rule) is flagged and named; one with it passes."""
    t.tag = "(0.31.0 execute.md) "
    d = both(ctx, t, fresh(ctx, "m310", W3, ex={"lowercase": False, "protocol": "0.31.0"}), rc=1)
    if d:
        t.eq(d.get("needed"), ["execute"], "needed")
        markers_check(t, d, lowercase_lanes=False, protocol_line=blk(d, "execute", "markers", "protocol_line"))
        t.ok("lowercase-lanes" in exec_line(d), f"EXECUTE line names lowercase-lanes, got {exec_line(d)!r}")
    t.tag = "(0.31.1 execute.md) "
    d = both(ctx, t, fresh(ctx, "m311", W3), rc=0)
    if d:
        t.eq(d.get("needed"), [], "needed")


def case_real_execute_template(ctx, t):
    """A brain built from the REAL execute.md.tmpl on disk satisfies every EXECUTE flag (the fake templates hide dropped literals)."""
    path = os.path.join(HERE, "execute.md.tmpl")
    if not os.path.isfile(path):
        raise Skip("execute.md.tmpl not found")
    text = read(path).replace("{{project_name}}", "Acme").replace("{{reviewer_handle}}", "dev").replace("{{forge}}", "gitlab")
    b = ctx.brain("real-tpl", execute=text, task=task_doc(W3), art=ok_rows(ids=[w for w, _ in W3]))
    d = ctx.run(b, "--json").data
    t.ok(d is not None, "--json stdout is a JSON object")
    if d:
        m = blk(d, "execute", "markers") or {}
        types = m.get("types") or {}
        t.eq([k for k in TYPES if not types.get(k)], [], "role types missing from the real template")
        t.eq([k for k in MARKERS_ON if not m.get(k)], [], "EXECUTE flags the real template does not satisfy")


def case_modules(ctx, t):
    b = fresh(ctx, "mods", extra=module_files("modules/billing"))
    d = both(ctx, t, b)
    if d:
        t.eq([d.get("needed"), blk(d, "modules")], [[], []], "root only without --all-modules (needed, modules)")
    d = both(ctx, t, b, "--all-modules", rc=1)
    if d:
        t.eq(d.get("needed"), ["modules"], "needed (root is up to date)")
        t.eq(blk(d, "modules"), [{"module": "modules/billing", "needed": ["artifacts", "execute", "task"]}], "modules")
        t.eq(blk(d, "execute", "state"), "ok", "root execute.state")
        t.ok(anyline((d.get("text") or [])[:-1], "billing"), "plain output names the module")
    d = both(ctx, t, b, "--module", "modules/billing", rc=1)
    if d:
        t.eq(d.get("module"), "modules/billing", "module")
        t.eq(d.get("needed"), ["artifacts", "execute", "task"], "needed (module run)")
        t.eq(blk(d, "scripts", "state"), "n/a", "scripts.state (scripts live in the root only)")


def case_regen_none_ok(ctx, t):
    b = fresh(ctx, "none-ok", rows=[art("plans.html", "none"), art("prompts.html", "python3 .build/x.py")])
    d = both(ctx, t, b)
    if d:
        t.eq([blk(d, "artifacts", k) for k in ("state", "total", "rows_without_regen")], ["ok", 2, []], "artifacts block")
        t.eq(d.get("needed"), [], "needed")
    b = fresh(ctx, "other-html", rows=[art("plans.html", plans_cmd("en")), art("ui-mockup.html")])
    d = both(ctx, t, b, rc=1)
    if d:
        t.eq(blk(d, "artifacts", "rows_without_regen"), [{"file": "ui-mockup.html", "suggest": "none"}],
             "an html without a known source suggests 'none'")
        t.eq(d.get("needed"), ["artifacts"], "needed")


def case_copy_scripts(ctx, t):
    def files_ok(root, names=FILES):
        return all(read(os.path.join(root, "scripts", n)) == tpl(n) for n in names)

    a, b = legacy_08(ctx, "brain", under="a"), legacy_08(ctx, "brain", under="b")
    d = both(ctx, t, a, "--copy-scripts", rc=1, twin=b, ro=False)
    if d:
        t.eq(sorted(blk(d, "scripts", "copied") or []), sorted(FILES), "scripts.copied lists the eighteen files")
        t.ok(files_ok(b) and files_ok(a), "the eighteen files appear with the template content")
        t.eq(d.get("needed"), ["artifacts", "execute", "task"], "needed after the copy")
    d = both(ctx, t, b, rc=1)
    if d:
        t.eq([blk(d, "scripts", "state"), blk(d, "scripts", "copied")], ["ok", []], "second run: scripts ok, nothing copied")
        t.ok("scripts" not in (d.get("needed") or []), "second run: scripts not needed")
    mine = custom("prompts-regen.py")
    keep = {"prompts-regen.py": mine, "custom-builder.py": "print('mine')\n"}
    c1 = legacy_08(ctx, "brain", under="c1", scripts=keep)
    c2 = legacy_08(ctx, "brain", under="c2", scripts=keep)
    t.tag = "(custom) "
    d = both(ctx, t, c1, "--copy-scripts", rc=1, twin=c2, ro=False)
    if d:
        rest = [n for n in FILES if n != "prompts-regen.py"]
        t.eq(sorted(blk(d, "scripts", "copied") or []), sorted(rest), "scripts.copied (every missing file except the differing copy)")
        t.eq(blk(d, "scripts", "custom"), ["prompts-regen.py"], "scripts.custom")
        t.eq(blk(d, "scripts", "state"), "ok", "scripts.state (nothing missing; the custom copy is informational)")
        t.eq(d.get("needed"), ["artifacts", "execute", "task"], "needed (a custom copy never puts scripts in needed)")
        t.eq(read(os.path.join(c2, "scripts", "prompts-regen.py")), mine, "the custom copy is NOT overwritten")
        t.eq(read(os.path.join(c2, "scripts", "custom-builder.py")), keep["custom-builder.py"], "other scripts/ files untouched")
        t.ok(files_ok(c2, rest), "the other missing files carry the template content")
    t.tag = "(force) "
    d = both(ctx, t, c1, "--copy-scripts", "--force-custom", rc=1, twin=c2, ro=False)
    if d:
        t.eq(blk(d, "scripts", "copied"), ["prompts-regen.py"], "scripts.copied (the overwritten one)")
        t.eq(read(os.path.join(c2, "scripts", "prompts-regen.py")), tpl("prompts-regen.py"), "--force-custom overwrites")
        t.eq(read(os.path.join(c2, "scripts", "custom-builder.py")), keep["custom-builder.py"], "other scripts/ files untouched")
        t.eq([blk(d, "scripts", "state"), blk(d, "scripts", "custom")], ["ok", []], "scripts ok after the force")

    # the real tree: courier_preflight.py lives in the sibling skill artifact-courier, not next to the templates
    def mirror(sub):
        base = os.path.join(ctx.root, sub, "skills")
        tdir = os.path.join(base, "execution-prompt-architect", "templates")
        for n in FILES:
            if n != "courier_preflight.py":
                put(os.path.join(tdir, n), tpl(n))
        shutil.copy(ctx.checker, os.path.join(tdir, "renovate_check.py"))
        put(os.path.join(base, "artifact-courier", "scripts", "courier_preflight.py"), tpl("courier_preflight.py"))
        return os.path.join(base, "execution-prompt-architect")

    for tag, sub, deeper in (("mirror, --skill-dir = templates/", "m1", "templates"), ("mirror, --skill-dir = skill root", "m2", "")):
        t.tag = f"({tag}) "
        epa = mirror(sub)
        sd = os.path.join(epa, deeper) if deeper else epa
        a, b = legacy_08(ctx, "brain", under=sub + "/a"), legacy_08(ctx, "brain", under=sub + "/b")
        d = both(ctx, t, a, "--skill-dir", sd, "--copy-scripts", rc=1, twin=b, ro=False)
        if d:
            t.eq(sorted(blk(d, "scripts", "copied") or []), sorted(FILES),
                 "scripts.copied lists all eighteen files (courier_preflight.py from ../artifact-courier or ../../artifact-courier)")
            t.ok(files_ok(a) and files_ok(b), "the eighteen files appear with the template content")
        d = both(ctx, t, b, "--skill-dir", sd, rc=1)
        if d:
            t.eq([blk(d, "scripts", "state"), blk(d, "scripts", "missing")], ["ok", []], "second run: scripts ok")


def case_context_names(ctx, t):
    cases = [("plugin-prefixed", "acme-plataforma:code-project-context-acme-web", {}, {}, "acme-plataforma"),
             ("bare", "code-project-context-acme-web", {}, {}, None),
             ("spanish line", "acme-plataforma:code-project-context-acme-web", ES_EX, ES_TK, "acme-plataforma")]
    for tag, name, ex, tk, plugin in cases:
        t.tag = f"({tag}) "
        d = both(ctx, t, fresh(ctx, "c-" + tag.replace(" ", "-"), ex=dict(ex, ctx=name), tk=tk, extra=map_files()))
        if d:
            t.eq([blk(d, "context", "state"), blk(d, "context", "skill"), blk(d, "context", "plugin")],
                 ["ok", "code-project-context-acme-web", plugin], "context state/skill/plugin")
            t.eq(blk(d, "context", "last_scanned"), None, "context.last_scanned (no plugin cache in the temp HOME)")
            t.ok(anyline(d.get("text"), "ok (code-project-context-acme-web)"), "plain context line 'ok (<skill>)'")
            t.eq(d.get("needed"), [], "context never enters needed")
    t.tag = "(business only) "
    d = both(ctx, t, fresh(ctx, "c-business", ex={"ctx": "business-init-acme"}))
    if d:
        t.eq([blk(d, "context", k) for k in ("state", "skill", "plugin", "last_scanned")], ["n/a", None, None, None],
             "context block")
        t.ok(anyline(d.get("text"), "n/a (business-context only)"), "plain context line 'n/a (business-context only)'")


def case_invariants_stable(ctx, t):
    ex = exec_doc(W3, skills={"W2", "W3"}, trap=True)
    b = ctx.brain("inv", execute=ex, task=task_doc(W3), art=ok_rows())
    real, naive = count_h2(ex)
    t.ok(naive > real, "the fixture exercises the fence/comment traps")
    d = both(ctx, t, b, "--invariants")
    runs = [ctx.run(b, "--json", "--invariants") for _ in range(2)] + [ctx.run(b, "--invariants") for _ in range(2)]
    t.eq(runs[0].out, runs[1].out, "two --json runs are byte-identical")
    t.eq(runs[2].out, runs[3].out, "two plain runs are byte-identical")
    want = {"s7_wave_headers": 3, "h2_sections": real, "logbook_entries": 2, "wave_rows": 3}
    lines = len(ex.splitlines())
    t.eq((d or {}).get("invariants"), want, "invariants (fenced '###'/'##' lines and HTML comments are not counted)")
    t.eq(runs[0].data and runs[0].data.get("invariants"), want, "invariants (second --json run)")
    t.eq(dig(runs[0].data, "stats"), {"execute_lines": lines}, "stats (the line count is informational, not an identity counter)")
    line = f"INVARIANTS s7_wave_headers=3 h2_sections={real} logbook_entries=2 wave_rows=3 · lines={lines}"
    t.ok(line in runs[2].lines, f"plain line {line!r}")


def case_artifacts_no_active_account(ctx, t):
    def line(d):
        return next((x for x in d.get("text") or [] if "review: no active_account declared" in x), None)

    # (a) rows but no active_account/cuenta_activa: a review line, JSON flag, `needed` untouched
    t.tag = "(undeclared) "
    b = fresh(ctx, "na-undeclared", extra={"artifacts.json": art_json(ok_rows(), account=None)})
    d = both(ctx, t, b)
    if d:
        ln = line(d)
        t.ok(ln is not None, "plain output has a 'review: no active_account declared' line")
        t.ok(ln is not None and "courier-preflight" in ln and "--set-active-account" in ln,
             f"the review line names the fix (courier-preflight ... --set-active-account), got {ln!r}")
        t.ok(blk(d, "artifacts", "no_active_account") is True, f"blocks.artifacts.no_active_account is true, got {blk(d, 'artifacts', 'no_active_account')!r}")
        t.eq([blk(d, "artifacts", k) for k in ("state", "total", "rows_without_regen")], ["ok", 2, []], "artifacts block otherwise unchanged")
        t.eq(d.get("needed"), [], "needed (the review line never makes a brain needed)")
    # (b) the same registry needing a real artifacts fix: `needed` is what it is without the review line
    rows = [art("plans.html", plans_cmd("en")), art("ui-mockup.html")]
    t.tag = "(undeclared + rows without regen) "
    d = both(ctx, t, fresh(ctx, "na-need", rows=rows, extra={"artifacts.json": art_json(rows, account=None)}), rc=1)
    if d:
        t.ok(line(d) is not None, "the review line is printed next to a real artifacts finding")
        t.ok(blk(d, "artifacts", "no_active_account") is True, "no_active_account is true")
        t.eq(d.get("needed"), ["artifacts"], "needed holds artifacts for its own reason only")
    t.tag = "(declared + rows without regen) "
    d = both(ctx, t, fresh(ctx, "na-need-ok", rows=rows), rc=1)
    if d:
        t.ok(line(d) is None, "declared: no review line")
        t.ok(blk(d, "artifacts", "no_active_account") is False, "declared: no_active_account is false")
        t.eq(d.get("needed"), ["artifacts"], "needed (identical to the undeclared run)")
    # (c) a registry that declares the account (either spelling): no line, flag false
    for key in ("active_account", "cuenta_activa"):
        t.tag = f"({key}) "
        b = fresh(ctx, "na-" + key, extra={"artifacts.json": art_json(ok_rows(), account=(key, "acme"))})
        d = both(ctx, t, b)
        if d:
            t.ok(line(d) is None, "no 'no active_account declared' line")
            t.ok(not anyline(d.get("text"), "--set-active-account"), "no --set-active-account hint")
            t.ok(blk(d, "artifacts", "no_active_account") is False, f"no_active_account is false, got {blk(d, 'artifacts', 'no_active_account')!r}")
            t.eq(d.get("needed"), [], "needed")
    # (d) no registry at all: nothing to review
    t.tag = "(no registry) "
    d = both(ctx, t, ctx.brain("na-none", execute=exec_doc(W3, skills={"W2", "W3"}), task=task_doc(W3)))
    if d:
        t.eq(blk(d, "artifacts", "state"), "n/a", "artifacts.state")
        t.ok(line(d) is None, "no registry: no review line")


def case_version_consistency(ctx, t):
    plugin, d = None, HERE
    for _ in range(6):
        cand = os.path.join(d, ".claude-plugin", "plugin.json")
        if os.path.isfile(cand):
            plugin = cand
            break
        d = os.path.dirname(d)
    if not plugin:
        raise Skip("no .claude-plugin/plugin.json above the selftest")
    try:
        v_plugin = json.loads(read(plugin) or "{}").get("version")
    except ValueError:
        v_plugin = None
    m = re.search(r"^>\s*\*\*Protocol:\*\*\s*adcm-toolkits\s+(\S+)\s*$", read(os.path.join(HERE, "execute.md.tmpl")) or "", re.M)
    v_tmpl = m.group(1) if m else None
    m = re.search(r"""^__version__\s*=\s*["']([^"']+)["']""", read(ctx.checker) or "", re.M)
    v_check = m.group(1) if m else None
    t.ok(v_tmpl is not None, "execute.md.tmpl has no '> **Protocol:** adcm-toolkits X.Y.Z' line")
    t.ok(v_check is not None, "renovate_check.py has no __version__")
    t.eq([v_plugin, v_tmpl, v_check], [RELEASE] * 3, f"plugin.json == execute.md.tmpl Protocol line == __version__ == {RELEASE}")


def case_table_deep_nesting(ctx, t):
    """A table nested 200000 deep overflows the JSON parser's recursion: it reads as "no table" (custom + one warning), never unparsed."""
    sc = {n: tpl(n) for n in FILES}
    sc.update({"prompts-regen.py": "# an older release (selftest)\n"})
    ctx.write("skilltpl/templates/script-releases.json", "[" * 200000 + "]" * 200000)
    d = both(ctx, t, fresh(ctx, "deep", scripts=sc))
    if d:
        t.eq([blk(d, "scripts", "outdated"), blk(d, "scripts", "custom")], [[], ["prompts-regen.py"]], "the differing copy is custom")
        t.eq(len([x for x in d.get("text") or [] if "script-releases.json" in x]), 1, "exactly one warning line")


def case_copy_hardlink(ctx, t):
    """An outdated copy hard-linked to a file outside scripts/ is unlinked before the copy: the outside file is never written through."""
    old_body = "# an older release of prompts-regen.py (selftest)\n"
    h = hashlib.sha256(old_body.encode("utf-8")).hexdigest()
    ctx.write("skilltpl/templates/script-releases.json", json.dumps({"prompts-regen.py": {h: "0.24.1"}}))
    sc = {n: tpl(n) for n in FILES}
    sc.update({"prompts-regen.py": old_body})
    b = fresh(ctx, "hl", scripts=sc)
    outside = ctx.path("outside-hl.py")
    ctx.write("outside-hl.py", old_body)
    dst = os.path.join(b, "scripts", "prompts-regen.py")
    os.remove(dst)
    try:
        os.link(outside, dst)
    except (OSError, NotImplementedError, AttributeError):
        raise Skip("hard links not supported here")
    d = ctx.run(b, "--json", "--copy-scripts").data
    if d:
        t.eq(blk(d, "scripts", "copied"), ["prompts-regen.py"], "scripts.copied")
        t.eq(read(dst), tpl("prompts-regen.py"), "the brain copy equals the current template")
        t.eq(read(outside), old_body, "the outside file is byte-identical to before")


def case_usage_error(ctx, t):
    b = fresh(ctx, "ok")
    for flags, what in ((["--bogus"], "unknown flag"),
                        (["--module", "modules/billing", "--all-modules"], "--module with --all-modules"),
                        (["--module"], "--module without a value")):
        t.eq(ctx.run(b, *flags).rc, 64, f"{what} -> exit 64")
    t.eq(ctx.run(None).rc, 64, "no --brain -> exit 64")
    r = ctx.run(b, "--force-custom")
    t.ok(r.rc == 64 and "--force-custom/--force-outdated needs --copy-scripts" in r.out + r.err, "force flag without --copy-scripts names both flags")


def case_no_execute(ctx, t):
    both(ctx, t, ctx.brain("no-exec", task=task_doc(W3), scripts="none"), rc=2)
    t.tag = "(brain dir missing) "
    both(ctx, t, os.path.join(ctx.root, "nowhere"), rc=2)
    t.tag = "(execute.md unreadable) "
    both(ctx, t, ctx.brain("exec-dir", task=task_doc(W3), scripts="none", extra={"execute.md/readme.txt": "x\n"}), rc=2)


def case_spanish_markers(ctx, t):
    heading = "⛔ Bloqueantes abiertos — DoD-human de A"
    d = both(ctx, t, fresh(ctx, "es", ex=ES_EX, tk=dict(ES_TK, pending=heading), docs="es", rows=ok_rows("es")))
    if d:
        markers_check(t, d)
        t.eq(blk(d, "execute", "markers", "skills_lines"), {"have": 2, "pending_waves": 2}, "skills_lines ('### Ola' headers)")
        t.eq([blk(d, "task", k) for k in ("state", "shape", "last_entry_has_next")], ["ok", "legacy", True], "task block")
        t.has(blk(d, "task", "heading") or "", "Bloqueantes abiertos", "task.heading")
        t.eq(d.get("needed"), [], "needed (legacy pending section is not migrated)")
    for tag, pend, state, shape in (("open questions", "Open questions", "ok", "legacy"),
                                    ("pendientes", "Pendientes humanos", "ok", "legacy"),
                                    ("blockers", "Blockers", "ok", "legacy"),
                                    ("preguntas", "Preguntas abiertas", "ok", "legacy"),
                                    ("not an alias", "Notes", "missing", "missing")):
        t.tag = f"({tag}) "
        r = ctx.run(fresh(ctx, "al-" + tag.replace(" ", "-"), tk={"pending": pend}), "--json")
        t.eq([blk(r.data, "task", "state"), blk(r.data, "task", "shape")], [state, shape], "task state/shape")


def case_s7_header_prefixes(ctx, t):
    waves = [("W8", "✅"), ("W13", "⛔"), ("W18", "☐"), ("W2", "🔄")]
    hdrs = {"W8": "### ✅ DONE (28 ago) Ola W8 — Cimientos", "W13": "### ⛔ Ola W13 — x",
            "W18": "### ☐ Wave W18 — title", "W2": "### 🔄 Wave W2 (parcial)"}
    ex = {"hdrs": hdrs, "skills": {"W13", "W2"}, "outside": ["", "### Notes about the Wave W1 metrics"]}
    d = both(ctx, t, fresh(ctx, "prefixes", waves, ex=ex), "--invariants", rc=1)
    if d:
        t.eq(dig(d, "invariants", "s7_wave_headers"), 4,
             "s7_wave_headers (glyph/DONE prefixes count; '### Notes about the Wave W1 metrics' outside §7 does not)")
        t.eq(blk(d, "execute", "markers", "skills_lines"), {"have": 2, "pending_waves": 3}, "skills_lines (W8 is done)")
        t.eq(blk(d, "execute", "state"), "partial", "execute.state")
        t.eq(d.get("needed"), ["execute"], "needed")
        t.ok(anyline(d.get("text"), "skills 2/3"), "plain output shows 'skills 2/3'")
    t.tag = "(wrapped load line) "
    name = "acme-plataforma:code-project-context-acme-web"
    d = both(ctx, t, fresh(ctx, "wrapped", ex=dict(ES_EX, ctx=name, wrap=True), tk=ES_TK, extra=map_files()))
    if d:
        t.eq([blk(d, "context", "state"), blk(d, "context", "skill"), blk(d, "context", "plugin")],
             ["ok", "code-project-context-acme-web", "acme-plataforma"],
             "context across a line break after 'Carga el skill'")


def case_audit_round2(ctx, t):
    def one(tag, name, ex=None, flags=(), rc=1, waves=W3, **kw):
        t.tag = f"({tag}) "
        return both(ctx, t, fresh(ctx, name, waves, ex=ex, **kw), *flags, rc=rc)

    # (a) a Protocol line of another version is not the current one
    d = one("a protocol 0.13.0", "a", {"protocol": "0.13.0"})
    if d:
        t.eq(dig(d, "protocol", "found"), "0.13.0", "protocol.found")
        markers_check(t, d, protocol_line=False)
        t.eq([blk(d, "execute", "state"), d.get("needed")], ["partial", ["execute"]], "execute.state / needed")
        line = next((x for x in d.get("text") or [] if x.startswith("EXECUTE")), "")
        t.ok("protocol-line" in line and "0.13.0" in line, f"EXECUTE line names protocol-line and the found version, got {line!r}")
    # (b) the colon may sit inside the bold
    for i, label in enumerate(("Blocked:", "bloqueado:")):
        d = one(f"b {label}", f"b{i}", {"blk": label}, rc=0)
        if d:
            markers_check(t, d)
            t.eq(d.get("needed"), [], "needed")
    # (c) the digest call counts in section 2 only, not in a wave prompt
    d = one("c digest only in s7", "c", {"digest": "s7"})
    if d:
        markers_check(t, d, digest_line=False)
        t.eq(d.get("needed"), ["execute"], "needed")
    # (d) a heading after section 7 closes it
    ex = exec_doc(W3, skills={"W2", "W3"}, appendix=["## Appendix", "", "### Wave W9 — ☐", "", "Spare notes.", ""])
    t.tag = "(d appendix) "
    d = both(ctx, t, ctx.brain("d", execute=ex, task=task_doc(W3), art=ok_rows()), "--invariants")
    if d:
        t.eq(dig(d, "invariants", "s7_wave_headers"), 3, "s7_wave_headers (the Appendix '### Wave W9' is outside section 7)")
        t.eq(dig(d, "invariants", "h2_sections"), count_h2(ex)[0], "h2_sections (the Appendix is a section)")
        t.eq(blk(d, "execute", "markers", "skills_lines"), {"have": 2, "pending_waves": 2}, "skills_lines")
    # (e) a bold header; the wave-map glyph (pending) wins over the header's own marker
    d = one("e bold header", "e", {"hdrs": {"W2": "### **Wave W2** — ✅ DONE (2026-01-05)"}}, ("--invariants",), rc=0)
    if d:
        t.eq(dig(d, "invariants", "s7_wave_headers"), 3, "s7_wave_headers")
        t.eq(blk(d, "execute", "markers", "skills_lines"), {"have": 2, "pending_waves": 2}, "skills_lines (id W2, not 'W2**')")
    # (f) the model rule fallback needs the per-call wording
    for k, (tag, ex, want) in enumerate((("f es without por llamada", dict(ES_EX, rule=RULE_BAD_ES), False),
                                         ("f en without per-call", {"rule": RULE_BAD_EN}, False),
                                         ("f es with por llamada", dict(ES_EX), True))):
        d = one(tag, f"f{k}", ex, rc=0 if want else 1, tk=ES_TK if ex.get("es") else None)
        if d:
            markers_check(t, d, model_rule=want)
            t.eq(d.get("needed"), [] if want else ["execute"], "needed")
    # (g) no task.md: no wave ids, so no prompts-regen command
    t.tag = "(g no task.md) "
    b = ctx.brain("g", execute=exec_doc(W3, skills={"W2", "W3"}),
                  art=[art("plans.html", plans_cmd("en")), art("prompts.html")])
    d = both(ctx, t, b, rc=1)
    if d:
        t.eq(blk(d, "artifacts", "rows_without_regen"), [{"file": "prompts.html", "suggest": "blocked: needs wave ids"}],
             "suggest (never a command without ids)")
        t.ok("artifacts" in (d.get("needed") or []), "artifacts needed")
    # (h) a registry that is not a list of rows is a problem, not 'n/a'
    for k, (tag, raw) in enumerate((("h malformed", "{not json"),
                                    ("h object without rows", json.dumps({"plans.html": {"regen": "none"}})))):
        d = one(tag, f"h{k}", rc=1, extra={"artifacts.json": raw})
        if d:
            t.eq(blk(d, "artifacts", "state"), "unparsed", "artifacts.state")
            t.ok("artifacts" in (d.get("needed") or []), "artifacts needed")
    # (i) --copy-scripts never writes through a symlink
    t.tag = "(i symlink) "
    if hasattr(os, "symlink") and os.name != "nt":
        made = []
        for sub in ("s1", "s2"):
            b = legacy_08(ctx, "brain", under=sub, scripts="none")
            target = os.path.join(ctx.root, sub + "-outside", "target.txt")
            os.makedirs(os.path.join(b, "scripts"), exist_ok=True)
            os.makedirs(os.path.dirname(target), exist_ok=True)  # a write through the link would succeed
            try:
                os.symlink(target, os.path.join(b, "scripts", "prompts-regen.py"))
            except (OSError, NotImplementedError):
                break
            made.append((b, target))
        if len(made) == 2:
            d = both(ctx, t, made[0][0], "--copy-scripts", rc=1, twin=made[1][0], ro=False)
            b, target = made[1]
            link = os.path.join(b, "scripts", "prompts-regen.py")
            t.ok(os.path.islink(link) and not os.path.lexists(target), "the target behind the symlink was not written")
            if d:
                t.ok("prompts-regen.py" not in (blk(d, "scripts", "copied") or []), "scripts.copied does not list the symlink")
                t.ok(any("prompts-regen.py" in str(x) for x in blk(d, "scripts", "failed") or [])
                     or anyline(d.get("text"), "symlink"), "the symlink is reported (scripts.failed or a 'symlink' mention)")
                t.eq(sorted(blk(d, "scripts", "copied") or []), sorted(n for n in FILES if n != "prompts-regen.py"),
                     "the other regular missing files are still copied")
    # (j) the 40-line cap trims artifact rows and module lines before the INVARIANTS lines
    t.tag = "(j 12 modules) "
    mods = {}
    for i in range(1, 13):
        mods.update(module_files(f"modules/m{i:02d}"))
    d = both(ctx, t, fresh(ctx, "many", rows=[art(f"page{i}.html") for i in range(1, 11)], extra=mods),
             "--all-modules", "--invariants", rc=1)
    if d:
        txt = d.get("text") or []
        for i in range(1, 13):
            t.ok(any(x.startswith(f"INVARIANTS modules/m{i:02d}") for x in txt), f"INVARIANTS line of modules/m{i:02d} kept")
        t.ok(any(x.startswith("INVARIANTS s7_wave_headers=") for x in txt), "root INVARIANTS line kept")
        t.ok(any(x.startswith("ARTIFACTS") for x in txt) and any(x.startswith("MODULES") for x in txt),
             "ARTIFACTS and MODULES summaries kept")
        t.eq(len(blk(d, "modules") or []), 12, "json modules")
        t.ok(all(isinstance((m or {}).get("invariants"), dict) for m in blk(d, "modules") or []), "json modules[].invariants")
    # (k) a huge execute.md is refused with a reason
    t.tag = "(k 21 MB) "
    b = ctx.brain("k", task=task_doc(W3), scripts="none")
    with open(os.path.join(b, "execute.md"), "wb") as fh:
        fh.truncate(21 * 1024 * 1024)
    d = both(ctx, t, b, rc=2)
    if d:
        last = (d.get("text") or [""])[-1]
        t.ok("too large" in last, f"last line says 'too large', got {last[:80]!r}")


def sanitize(path):
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def note(line):
    """A memory file whose only interesting line is line 3."""
    return f"# Note\n\n{line}\n"


def memdir(ctx, container):
    return os.path.join(ctx.root, "cfg", "projects", sanitize(container), "memory")


def put_mem(ctx, container, files):
    d = memdir(ctx, container)
    for n, body in files.items():
        put(os.path.join(d, n), body)
    return d


def container_brain(ctx, name, layout="ai/ai-brain", **kw):
    """An up-to-date brain at <root>/<name>/<layout>; returns (brain, container)."""
    under, leaf = os.path.split(layout)
    return fresh(ctx, leaf, under=(name + "/" + under).rstrip("/"), **kw), os.path.join(ctx.root, name)


def rules_of(d):
    return blk(d, "rules") or {}


def found(d):
    return sorted((f.get("file"), f.get("id"), f.get("severity")) for f in rules_of(d).get("findings") or [])


def rules_lines(d):
    """(the RULES summary line, the indented finding lines right after it, the '… +k more' line or None)."""
    txt = d.get("text") or []
    i = next((k for k, x in enumerate(txt) if x.startswith("RULES ")), None)
    if i is None:
        return None, [], None
    det = []
    for x in txt[i + 1:]:
        if re.match(r"  \S+:\d+ [a-z][a-z-]+ — ", x):
            det.append(x)
        else:
            break
    more = txt[i + 1 + len(det)] if i + 1 + len(det) < len(txt) and txt[i + 1 + len(det)].startswith("  … +") else None
    return txt[i], det, more


STALE16 = {  # file -> (stale line, id, severity); every stale line sits on line 3 of its file
    "version-plain.md": ("The brain follows adcm-toolkits 0.8.0 for every execution.", "old-version", "fix"),
    "version-bold.md": ("Skill execution-prompt-architect **0.8.0** is the standard here.", "old-version", "fix"),
    "version-protocolo.md": ("Seguimos el protocolo 0.11.0 para las olas.", "old-version", "fix"),
    "roles-old.md": ("`opus` ejecuta ⚠gates · `sonnet` implementa", "roles-old", "fix"),
    "prompts-only.md": ("Regenerate the prompts page with prompts-regen.py after each wave.", "prompts-only-regen", "review"),
    "plans-by-hand.md": ("plans.html se actualiza a mano cada cierre.", "plans-by-hand", "review"),
    "guard-main.md": ("El guard solo cuenta el texto principal del mensaje final.", "guard-main-only", "review"),
    "courier-gp.md": ("Launch general-purpose for the courier close of every wave.", "courier-general-purpose", "fix"),
    "reads-task.md": ("Al arrancar la sesión, lee task.md completo para retomar el trabajo.", "reads-task-md", "fix"),
    "courier-missing.md": ("El subagente `artifact-courier` no existe en este proyecto.", "courier-missing", "fix"),
    "media.md": ("El courier envía las capturas con SendUserFile al terminar.", "subagent-sends-media", "fix"),
}


def case_rules_memory(ctx, t):
    b, c = container_brain(ctx, "mem")
    files = {n: note(v[0]) for n, v in STALE16.items()}
    files["no-existe-bare.md"] = note("El archivo de configuración no existe todavía; hay que crearlo.")
    files["MEMORY.md"] = ("# Memory index\n\n"
                          "- [Plain notes](version-plain.md) — follows adcm-toolkits 0.11.0 for every brain\n"
                          "- [adcm-toolkits 0.8.0 notes](roles-old.md) — neutral hook text\n")
    md = put_mem(ctx, c, files)
    before = snap(os.path.join(ctx.root, "cfg"))
    d = both(ctx, t, b, rc=1)
    if d:
        want = sorted([(n, v[1], v[2]) for n, v in STALE16.items()] + [("MEMORY.md", "old-version", "fix")])
        t.eq(found(d), want, "findings (file, id, severity): 9 fix + 3 review; 'no existe' alone and the MEMORY.md title are not findings")
        t.eq(d.get("needed"), ["rules"], "needed")
        r = rules_of(d)
        t.eq(r.get("state"), "needed", "rules.state")
        t.eq(os.path.realpath(r.get("memory_dir") or ""), os.path.realpath(md), "rules.memory_dir")
        t.eq(r.get("files_scanned"), len(files), "rules.files_scanned (every .md of the memory dir, MEMORY.md included)")
        for f in r.get("findings") or []:
            want_line = 3 if f.get("file") != "prompts-only.md" else f.get("line")
            t.ok(f.get("line") == want_line and isinstance(f.get("line"), int) and f["line"] >= 1,
                 f"{f.get('file')}: line {f.get('line')!r}, want {want_line}")
            t.ok(isinstance(f.get("snippet"), str) and f["snippet"] and isinstance(f.get("correction"), str) and f["correction"],
                 f"{f.get('file')}: snippet and correction are non-empty strings")
        head, det, more = rules_lines(d)
        t.ok(head is not None and head.startswith("RULES needed · memory ") and sanitize(c) in head
             and head.endswith(" · claude.md 0 · findings 12 (fix 9 · review 3)"), f"RULES line, got {head!r}")
        t.eq(len(det), 6, "six detail lines '  <file>:<line> <id> — <snippet>'")
        t.eq(more, "  … +6 more (use --json)", "overflow line")
        t.ok(all(len(x.split(" — ", 1)[1]) <= 60 for x in det), "detail snippets are at most 60 characters")
    t.eq(snap(os.path.join(ctx.root, "cfg")), before, "the memory dir is never written")
    # only `review` findings: listed, but rules stays out of needed and the exit is 0
    t.tag = "(review only) "
    b2, c2 = container_brain(ctx, "mem-review")
    put_mem(ctx, c2, {n: note(v[0]) for n, v in STALE16.items() if v[2] == "review"})
    d = both(ctx, t, b2)
    if d:
        t.eq([rules_of(d).get("state"), d.get("needed")], ["ok", []], "rules.state ok and needed empty with review findings only")
        t.eq(sorted(s for _, _, s in found(d)), ["review"] * 3, "three review findings")
        head, _, _ = rules_lines(d)
        t.ok((head or "").startswith("RULES ok · memory ") and (head or "").endswith("findings 3 (fix 0 · review 3)"),
             f"RULES line, got {head!r}")


def case_rules_whitelist_idempotent(ctx, t):
    b, c = container_brain(ctx, "white")
    superseded = ("# Old note\n\nFollow adcm-toolkits 0.8.0 for planning sessions.\n\n"
                  "**Superseded (protocol 0.14.2, 2026-10-03):** the current protocol applies "
                  "(line 3: \"Follow adcm-toolkits 0.8.0 for planning sessions.\")\n")
    files = {
        "current.md": note("Migrated the brain a 0.8.0 → 0.14.1 last week; protocolo 0.11.0 ya no es el vigente."),
        "regen-none.md": note("plans.html se mantiene a mano; `regen: none` por un bug del generador."),
        "renovate-notes.md": "# Renovate\n\nadcm-toolkits 0.8.0 stays in this log.\n\n`opus` ejecuta ⚠gates · `sonnet` implementa\n",
        "superseded.md": superseded,
        "html-note.md": note("<!-- renovate: adcm-toolkits 0.8.0 kept for history -->"),
        "MEMORY.md": ("# Memory index\n\n- [Old](superseded.md) — adcm-toolkits 0.8.0 rules · ⚠ superseded (protocol 0.14.2)\n"
                      "- [Current](current.md) — follows adcm-toolkits 0.14.1\n"),
    }
    put_mem(ctx, c, files)
    d = both(ctx, t, b)
    if d:
        t.eq(found(d), [], "no findings: 0.14.x / vigente lines, regen: none, renovate-*.md, quoted Superseded notes are ignored")
        t.eq([rules_of(d).get("state"), d.get("needed")], ["ok", []], "rules.state / needed")
        head, det, more = rules_lines(d)
        t.ok((head or "").startswith("RULES ok · memory ") and (head or "").endswith("findings 0 (fix 0 · review 0)")
             and not det and more is None, f"RULES line without detail lines, got {head!r}")
    runs = [ctx.run(b, "--json") for _ in range(2)] + [ctx.run(b) for _ in range(2)]
    t.eq(runs[0].out, runs[1].out, "two --json runs are byte-identical")
    t.eq(runs[2].out, runs[3].out, "two plain runs are byte-identical")


def case_rules_targets(ctx, t):
    stale = note("Plan every brain with adcm-toolkits 0.8.0 from now on.")
    cfg = os.path.join(ctx.root, "cfg")
    # (a) nothing to read: n/a; the config dir's own CLAUDE.md / ORCHESTRATOR.md are never targets
    t.tag = "(a nothing) "
    b, c = container_brain(ctx, "none")
    for p in (os.path.join(cfg, "CLAUDE.md"), os.path.join(cfg, "ORCHESTRATOR.md"), os.path.join(ctx.root, ".claude", "CLAUDE.md")):
        put(p, stale)
    d = both(ctx, t, b)
    if d:
        r = rules_of(d)
        t.eq([r.get("state"), r.get("memory_dir"), r.get("files_scanned"), r.get("findings")], ["n/a", None, 0, []], "rules block")
        head, _, _ = rules_lines(d)
        t.ok((head or "").startswith("RULES n/a"), f"RULES line starts 'RULES n/a', got {head!r}")
        t.eq(d.get("needed"), [], "needed")
    # (b) --memory-dir overrides the derived location
    t.tag = "(b --memory-dir) "
    b, c = container_brain(ctx, "over")
    custom_dir = os.path.join(ctx.root, "custom-mem")
    put(os.path.join(custom_dir, "stale.md"), stale)
    d = both(ctx, t, b, "--memory-dir", custom_dir, rc=1)
    if d:
        t.eq(os.path.realpath(rules_of(d).get("memory_dir") or ""), os.path.realpath(custom_dir), "rules.memory_dir")
        t.eq(found(d), [("stale.md", "old-version", "fix")], "findings")
        t.eq(d.get("needed"), ["rules"], "needed")
    # (c) --no-rules skips the block even with stale memory
    t.tag = "(c --no-rules) "
    b, c = container_brain(ctx, "skip")
    put_mem(ctx, c, {"stale.md": stale})
    d = both(ctx, t, b, rc=1)
    if d:
        t.eq(d.get("needed"), ["rules"], "sanity: the same brain needs rules without the flag")
    d = both(ctx, t, b, "--no-rules")
    if d:
        t.eq([rules_of(d).get("state"), rules_of(d).get("findings"), d.get("needed")], ["n/a", [], []], "rules block / needed")
        head, _, _ = rules_lines(d)
        t.ok((head or "").startswith("RULES n/a") and "skipped" in (head or ""), f"RULES line says skipped, got {head!r}")
    # (d) instruction files of the container: absolute paths, no memory dir needed
    t.tag = "(d claude.md) "
    b, c = container_brain(ctx, "instr")
    cm = put(os.path.join(c, "CLAUDE.md"), note("Use protocolo execution-prompt-architect **0.8.0** for planning."))
    ag = put(os.path.join(c, "ai", "AGENTS.md"), note("Always use adcm-toolkits 0.11.0 for plans."))
    d = both(ctx, t, b, rc=1)
    if d:
        fs = rules_of(d).get("findings") or []
        t.eq(sorted(os.path.realpath(f.get("file") or "") for f in fs), sorted([os.path.realpath(cm), os.path.realpath(ag)]),
             "findings point at the CLAUDE.md and the AGENTS.md")
        t.ok(all(os.path.isabs(f.get("file") or "") for f in fs), "files are absolute paths for instruction files")
        t.eq(sorted((f.get("id"), f.get("severity"), f.get("line")) for f in fs), [("old-version", "fix", 3)] * 2, "ids / severities / lines")
        head, _, _ = rules_lines(d)
        t.eq(head, "RULES needed · memory none · claude.md 2 · findings 2 (fix 2 · review 0)", "RULES line")
        t.eq(d.get("needed"), ["rules"], "needed")
    # (e) sanitisation turns '_' and '.' into '-'
    t.tag = "(e sanitisation) "
    b, c = container_brain(ctx, "client_projects/acme.web")
    md = put_mem(ctx, c, {"stale.md": stale})
    d = both(ctx, t, b, rc=1)
    if d:
        t.eq(os.path.realpath(rules_of(d).get("memory_dir") or ""), os.path.realpath(md), "rules.memory_dir")
        t.eq(found(d), [("stale.md", "old-version", "fix")], "findings")
    # (f) the three brain layouts resolve to the same container
    for k, layout in enumerate(("ai/ai-brain", "ai-brain", "docs/ai-brain")):
        t.tag = f"(f layout {layout}) "
        b, c = container_brain(ctx, f"lay{k}", layout)
        md = put_mem(ctx, c, {"stale.md": stale})
        d = both(ctx, t, b, rc=1)
        if d:
            t.eq(os.path.realpath(rules_of(d).get("memory_dir") or ""), os.path.realpath(md), "rules.memory_dir")
            t.eq(found(d), [("stale.md", "old-version", "fix")], "findings")
    # (g) a memory dir named after the brain's own cwd is read too
    t.tag = "(g brain-cwd memory) "
    b, c = container_brain(ctx, "cwd")
    put_mem(ctx, c, {"clean.md": note("Nothing stale in here.")})
    put_mem(ctx, b, {"brain-only.md": stale})
    d = both(ctx, t, b, rc=1)
    if d:
        t.eq(sorted(os.path.basename(f.get("file") or "") for f in rules_of(d).get("findings") or []), ["brain-only.md"], "findings")


def case_rules_cap(ctx, t):
    mods = {}
    for i in range(1, 6):
        mods.update(module_files(f"modules/m{i:02d}"))
    b, c = container_brain(ctx, "cap", extra=mods)
    put_mem(ctx, c, {f"n{i:02d}.md": note(f"Follow adcm-toolkits 0.8.0 rule {i}.") for i in range(30)})
    d = both(ctx, t, b, "--all-modules", "--invariants", rc=1)
    if d:
        t.eq(d.get("needed"), ["rules", "modules"], "needed")
        t.eq(len(rules_of(d).get("findings") or []), 30, "json carries all 30 findings")
        head, det, more = rules_lines(d)
        t.ok((head or "").startswith("RULES needed · memory ") and (head or "").endswith("findings 30 (fix 30 · review 0)"),
             f"RULES line, got {head!r}")
        t.eq(len(det), 6, "exactly six detail lines")
        t.eq(more, "  … +24 more (use --json)", "overflow line")
        txt = d.get("text") or []
        t.ok(any(x.startswith("INVARIANTS s7_wave_headers=") for x in txt), "root INVARIANTS line kept")
        for i in range(1, 6):
            t.ok(any(x.startswith(f"INVARIANTS modules/m{i:02d}") for x in txt), f"INVARIANTS line of modules/m{i:02d} kept")
        t.ok(txt and txt[-1].startswith("RENOVATE: needed("), "last line intact")
    # pressure: 14 registry rows push the output past 40 lines; INVARIANTS and the RULES summary survive
    t.tag = "(pressure) "
    b, c = container_brain(ctx, "cap2", extra=mods, rows=[art(f"page{i}.html") for i in range(14)])
    put_mem(ctx, c, {f"n{i:02d}.md": note(f"Follow adcm-toolkits 0.8.0 rule {i}.") for i in range(30)})
    d = both(ctx, t, b, "--all-modules", "--invariants", rc=1)
    if d:
        txt = d.get("text") or []
        t.ok(len(txt) <= 40, f"{len(txt)} lines")
        t.ok(any(x.startswith("RULES needed") for x in txt), "RULES summary kept")
        t.ok(any(x.startswith("INVARIANTS s7_wave_headers=") for x in txt), "root INVARIANTS line kept")
        for i in range(1, 6):
            t.ok(any(x.startswith(f"INVARIANTS modules/m{i:02d}") for x in txt), f"INVARIANTS line of modules/m{i:02d} kept")


def case_rules_round2(ctx, t):
    cfg = os.path.join(ctx.root, "cfg")
    stale = note("Plan every brain with adcm-toolkits 0.8.0 from now on.")

    def lines_of(d, wild=()):
        return sorted((f.get("file"), f.get("line"), f.get("id"), "*" if (f.get("file"), f.get("line")) in wild else f.get("severity"))
                      for f in rules_of(d).get("findings") or [])

    def mem_run(tag, name, files, expect, wild=()):
        """One container with `files` in its memory dir: findings must be exactly `expect` (file, line, id, severity)."""
        t.tag = f"({tag}) "
        b, c = container_brain(ctx, name)
        put_mem(ctx, c, files)
        fix = any(s == "fix" for *_, s in expect)
        rc = 1 if fix else ctx.run(b, "--json").rc if wild else 0
        d = both(ctx, t, b, rc=rc)
        if d:
            t.eq(lines_of(d, wild), sorted(expect), "findings (file, line, id, severity)")
            t.eq(d.get("needed"), ["rules"] if rc == 1 else [], "needed")
        return d

    # (a) negated and current wordings are not stale; (b) the stale wordings still are
    mem_run("a negated", "r2a", {"a.md": "# Note\n\n" + "\n".join([
        "nunca lee task.md al arrancar",
        "status_digest.py reads task.md at session start",
        "the courier reads task.md wave map to restart pages",
        "sub-agents have no SendUserFile",
        "courier cannot call SendUserFile; the main session sends",
        "general-purpose fallback when the agent types are not loaded",
        "Opus executes only ⚠gate waves"]) + "\n"}, [])
    mem_run("b still stale", "r2b", {"b.md": "# Note\n\nlee task.md al arrancar para saber el estado\n"
                                    "the courier sends the screenshots with SendUserFile\n"},
            [("b.md", 3, "reads-task-md", "fix"), ("b.md", 4, "subagent-sends-media", "fix")])
    # (c) old-version: a 'current' word only excuses the line when it comes AFTER the version
    mem_run("c positional skip", "r2c", {"c.md": "# Note\n\n" + "\n".join([
        "Protocolo VIGENTE (adcm-toolkits 0.8.0)",
        "adcm-toolkits 0.8.0 ya no es el vigente",
        "currently uses adcm-toolkits 0.8.0",
        "concurrent sessions on adcm-toolkits 0.8.0"]) + "\n"},
            [("c.md", 3, "old-version", "fix"), ("c.md", 5, "old-version", "fix"), ("c.md", 6, "old-version", "fix")])
    # (d) keywords: another plugin or MCP is not ours; 'toolkit' / 'actualizado a' are; a bare 'protocolo' is only `review`
    mem_run("d keywords", "r2d", {"d.md": "# Note\n\n" + "\n".join([
        "acme-admin plugin 0.7.1",
        "MCP protocol 0.8",
        "el toolkit en 0.11.0",
        "adcm-toolkits actualizado a 0.11.0",
        "ola ejecutada con protocolo 0.8.0"]) + "\n"},
            [("d.md", 5, "old-version", "*"), ("d.md", 6, "old-version", "*"), ("d.md", 7, "old-version", "review")],
            wild={("d.md", 5), ("d.md", 6)})
    # (e) two memory dirs (container + brain cwd) with the same file name: `file` is relative to <config>/projects/
    t.tag = "(e two memory dirs) "
    b, c = container_brain(ctx, "r2e")
    dirs = [put_mem(ctx, c, {"stale.md": stale}), put_mem(ctx, b, {"stale.md": stale})]
    d = both(ctx, t, b, rc=1)
    if d:
        fs = rules_of(d).get("findings") or []
        t.eq(len(fs), 2, "one finding per memory dir")
        t.eq(len({f.get("file") for f in fs}), 2, "the two `file` values differ")
        t.ok(all(not os.path.isabs(f.get("file") or "/") and os.path.isfile(os.path.join(cfg, "projects", f.get("file") or ""))
                 for f in fs),
             f"`file` is relative to <config>/projects/, got {[f.get('file') for f in fs]}")
        t.eq(sorted(os.path.realpath(x) for x in rules_of(d).get("memory_dirs") or []), sorted(os.path.realpath(x) for x in dirs),
             "rules.memory_dirs lists both directories")
    # (f) a stale line right under a Superseded note (no blank line) is still a finding; only the note line and its
    #     indented / '(line' continuation lines are skipped
    mem_run("f line under a note", "r2f", {"f.md": "# Note\n\n"
            "**Superseded (protocol 0.14.2, 2026-10-03):** the roles changed\n"
            "  (line 9: \"Follow adcm-toolkits 0.6.6 for old things\")\n"
            "(line 11: \"Use adcm-toolkits 0.7.0 for older things\")\n"
            "Follow adcm-toolkits 0.8.0 for planning sessions.\n"}, [("f.md", 6, "old-version", "fix")])
    # (g) MEMORY.md hooks separated by ' - ' or ': ' are scanned; a version in the link title is not
    mem_run("g hook separators", "r2g", {"MEMORY.md": "# Memory index\n\n"
            "- [Plain](a.md) - follows adcm-toolkits 0.11.0 for every brain\n"
            "- [Other](b.md): follows adcm-toolkits 0.8.0 for planning\n"
            "- [adcm-toolkits 0.6.6 notes](c.md) - neutral hook text\n"},
            [("MEMORY.md", 3, "old-version", "fix"), ("MEMORY.md", 4, "old-version", "fix")])
    # (h) a brain reached through a symlink with another name still resolves its container
    t.tag = "(h symlinked brain) "
    if hasattr(os, "symlink") and os.name != "nt":
        b, c = container_brain(ctx, "r2h")
        put_mem(ctx, c, {"stale.md": stale})
        link = os.path.join(ctx.root, "links", "shortcut")
        os.makedirs(os.path.dirname(link))
        try:
            os.symlink(b, link)
        except (OSError, NotImplementedError):
            link = None
        if link:
            d = both(ctx, t, link, rc=1)
            if d:
                t.eq(lines_of(d), [("stale.md", 3, "old-version", "fix")], "findings (container resolved through the symlink)")
    # (j) `plans.html = none (a mano)` is a hand-kept page by design; a file that cites 0.14.0 is current
    mem_run("j hand-kept page / 0.14.0", "r2j", {
        "j1.md": note("plans.html = `none` (a mano)"),
        "j2.md": "# Note\n\nplans.html se actualiza a mano cada cierre.\nPrompts page via prompts-regen.py.\n"
                 "Brain migrated under protocol 0.14.0 last month.\n"}, [])
    # (i) the config dir's own CLAUDE.md / ORCHESTRATOR.md are never scanned, even when the brain lives inside it
    #     or --memory-dir points at it
    t.tag = "(i config dir) "
    home_cfg = os.path.join(ctx.root, ".claude")
    old_env = ctx.env
    ctx.env = dict(old_env, CLAUDE_CONFIG_DIR=home_cfg)
    try:
        for n in ("CLAUDE.md", "ORCHESTRATOR.md"):
            put(os.path.join(home_cfg, n), note("Plan every brain with adcm-toolkits 0.8.0 and `opus` ejecuta ⚠gates."))
        b = fresh(ctx, "ai-brain", under=".claude")
        d = both(ctx, t, b)
        if d:
            t.eq([lines_of(d), rules_of(d).get("claude_files")], [[], 0], "findings / claude_files with the brain inside ~/.claude")
        put(os.path.join(home_cfg, "stale.md"), stale)
        rc = ctx.run(b, "--json", "--memory-dir", home_cfg).rc  # whether the other files of that dir are scanned is open
        d = both(ctx, t, b, "--memory-dir", home_cfg, rc=rc)
        if d:
            t.ok(rc in (0, 1) and {f[0] for f in lines_of(d)} <= {"stale.md"} and rules_of(d).get("claude_files") == 0,
                 f"with --memory-dir ~/.claude neither CLAUDE.md nor ORCHESTRATOR.md is scanned, got {lines_of(d)} claude_files={rules_of(d).get('claude_files')}")
    finally:
        ctx.env = old_env


def case_scripts_cache_dep(ctx, t):
    base = {n: tpl(n) for n in FILES}
    bp = ("#!/usr/bin/env python3\nSRC = 'plugins/cache/x/adcm-toolkits/0.11.0/skills/execution-prompt-architect/templates/plans-html.tmpl'\n")
    vf = ("#!/bin/sh\npython3 ~/.claude/plugins/cache/x/adcm-toolkits/0.11.0/skills/execution-prompt-architect/templates/"
          "plans-regen.py --check\n")

    def go(tag, name, scripts, extra=None, rc=1):
        t.tag = f"({tag}) "
        d = both(ctx, t, fresh(ctx, name, scripts=scripts, extra=extra), rc=rc)
        return d

    # (a) *.py in scripts/ and *.sh in .build/ that read the plugin cache: sorted brain-relative paths, scripts needed
    d = go("a py + sh", "cd-a", dict(base, **{"build-plans.py": bp}), {".build/verify.sh": vf})
    if d:
        t.eq(blk(d, "scripts", "cache_dep"), [".build/verify.sh", "scripts/build-plans.py"],
             "scripts.cache_dep (sorted brain-relative paths, not bare basenames)")
        t.eq(d.get("needed"), ["scripts"], "needed")
        line = next((x for x in d.get("text") or [] if x.startswith("SCRIPTS")), "")
        t.ok("cache-dep:" in line and "scripts/build-plans.py" in line and ".build/verify.sh" in line,
             f"SCRIPTS line names the cache-dep files by path, got {line!r}")
    # (b) any occurrence counts, even in a comment line
    d = go("b comment only", "cd-b", dict(base, **{"comment-only.py": "# see plugins/cache/x for the old path\nprint('ok')\n"}))
    if d:
        t.eq([blk(d, "scripts", "cache_dep"), d.get("needed")], [["scripts/comment-only.py"], ["scripts"]], "cache_dep / needed")
    # (c) nothing to report: the field is an empty list, not absent
    d = go("c clean", "cd-c", base, rc=0)
    if d:
        t.eq([blk(d, "scripts", "cache_dep"), d.get("needed")], [[], []], "cache_dep / needed")
        t.ok(not anyline(d.get("text"), "cache-dep"), "no cache-dep mention in the plain output")
    # (d) only *.py and *.sh count
    d = go("d other extensions", "cd-d", dict(base, **{"notes.md": "mentions plugins/cache/x\n"}),
           {".build/data.json": "{\"p\": \"plugins/cache/x\"}\n"}, rc=0)
    if d:
        t.eq(blk(d, "scripts", "cache_dep"), [], "cache_dep (a .md and a .json are not scripts)")
    # (e) --copy-scripts (with or without --force-custom) never touches those files
    t.tag = "(e copy-scripts) "
    scripts = {n: tpl(n) for n in FILES if n != "plans-html.tmpl"}
    scripts["build-plans.py"] = bp
    a = fresh(ctx, "cd-e", under="a", scripts=scripts, extra={".build/verify.sh": vf})
    b = fresh(ctx, "cd-e", under="b", scripts=scripts, extra={".build/verify.sh": vf})
    for flags in (("--copy-scripts",), ("--copy-scripts", "--force-custom"), ("--copy-scripts", "--force-outdated")):
        d = both(ctx, t, a, *flags, rc=1, twin=b, ro=False)
        if d:
            t.eq(blk(d, "scripts", "cache_dep"), [".build/verify.sh", "scripts/build-plans.py"], f"cache_dep after {' '.join(flags)}")
            t.eq([read(os.path.join(b, "scripts", "build-plans.py")), read(os.path.join(b, ".build", "verify.sh"))], [bp, vf],
                 f"the cache-dep scripts are byte-identical after {' '.join(flags)}")
            t.eq(read(os.path.join(b, "scripts", "plans-html.tmpl")), tpl("plans-html.tmpl"), "the missing template is still copied")
    # (f) a cache-dep file with the same BASENAME in another directory must not block copying the missing template script
    t.tag = "(f .build/plans-regen.py vs scripts/plans-regen.py) "
    pr = ("#!/usr/bin/env python3\nSRC = 'plugins/cache/x/adcm-toolkits/0.11.0/skills/execution-prompt-architect/templates/plans-regen.py'\n")
    scripts = {n: tpl(n) for n in FILES if n != "plans-regen.py"}
    a = fresh(ctx, "cd-f", under="a", scripts=scripts, extra={".build/plans-regen.py": pr})
    b = fresh(ctx, "cd-f", under="b", scripts=scripts, extra={".build/plans-regen.py": pr})
    d = both(ctx, t, a, rc=1)
    if d:
        t.eq([blk(d, "scripts", "missing"), blk(d, "scripts", "cache_dep")], [["plans-regen.py"], [".build/plans-regen.py"]],
             "read-only run: scripts/plans-regen.py missing, only .build/plans-regen.py is cache-dep")
    d = both(ctx, t, a, "--copy-scripts", rc=1, twin=b, ro=False)
    if d:
        t.eq(blk(d, "scripts", "copied"), ["plans-regen.py"], "scripts.copied: the missing scripts/plans-regen.py is copied")
        t.eq(blk(d, "scripts", "cache_dep"), [".build/plans-regen.py"], "cache_dep after the copy")
        t.eq(read(os.path.join(b, "scripts", "plans-regen.py")), tpl("plans-regen.py"), "scripts/plans-regen.py has the template content")
        t.eq(read(os.path.join(b, ".build", "plans-regen.py")), pr, "the cache-dep .build/plans-regen.py is untouched")


def hooks_lines(d):
    """The plain `review:` lines about the two hooks."""
    return [x for x in (d.get("text") or []) if "review:" in x and ("merge-guard" in x or "artifact-guard" in x)]


def hooks_state(d):
    return [blk(d, "hooks", "merge_guard"), blk(d, "hooks", "artifact_guard")]


def case_hooks_review(ctx, t):
    """The informational HOOKS block: <hooks_dir>/merge-guard.py present, artifact-guard.py equal to the template."""
    template = os.path.join(ctx.skill, "templates", "artifact-guard.py")
    old_env = ctx.env

    def install(name, merge=True, guard=None):
        """A config dir <root>/<name> (CLAUDE_CONFIG_DIR for the next runs); guard: 'copy' | 'edited' | None."""
        cfg = os.path.join(ctx.root, name)
        os.makedirs(cfg, exist_ok=True)
        if merge:
            put(os.path.join(cfg, "hooks", "merge-guard.py"), MERGE_GUARD)
        if guard == "copy":
            os.makedirs(os.path.join(cfg, "hooks"), exist_ok=True)
            shutil.copy(template, os.path.join(cfg, "hooks", "artifact-guard.py"))
        elif guard == "edited":
            put(os.path.join(cfg, "hooks", "artifact-guard.py"), (read(template) or "") + "# local edit\n")
        ctx.env = dict(old_env, CLAUDE_CONFIG_DIR=cfg)

    try:
        # (a) both hooks absent: two review lines, JSON says so, the brain is still up to date
        t.tag = "(a both absent) "
        install("hk-a", merge=False)
        d = both(ctx, t, fresh(ctx, "hk-a"))
        if d:
            ln = hooks_lines(d)
            t.eq(len(ln), 2, f"two review lines about the hooks, got {ln!r}")
            t.ok(sum("merge-guard" in x for x in ln) == 1 and sum("artifact-guard" in x for x in ln) == 1,
                 f"one review line per hook, got {ln!r}")
            t.eq(hooks_state(d), [False, "missing"], "blocks.hooks (merge_guard, artifact_guard)")
            t.eq(d.get("needed"), [], "needed (HOOKS is informational: RENOVATE: up-to-date stays)")
        # (b) the guard copied from the template is ok; only merge-guard.py is missing
        t.tag = "(b guard ok, no merge-guard) "
        install("hk-b", merge=False, guard="copy")
        d = both(ctx, t, fresh(ctx, "hk-b"))
        if d:
            ln = hooks_lines(d)
            t.ok(len(ln) == 1 and "merge-guard" in ln[0], f"one review line, about merge-guard, got {ln!r}")
            t.eq(hooks_state(d), [False, "ok"], "blocks.hooks")
            t.eq(d.get("needed"), [], "needed")
        # (c) both installed, the guard equals the template: nothing to review
        t.tag = "(c both ok) "
        install("hk-c", guard="copy")
        d = both(ctx, t, fresh(ctx, "hk-c"))
        if d:
            t.eq(hooks_lines(d), [], "no review line about the hooks")
            t.eq(hooks_state(d), [True, "ok"], "blocks.hooks")
            t.eq(d.get("needed"), [], "needed")
        # (d) a modified copy of the guard is outdated (informational: a project may customise it)
        t.tag = "(d guard edited) "
        install("hk-d", guard="edited")
        d = both(ctx, t, fresh(ctx, "hk-d"))
        if d:
            ln = hooks_lines(d)
            t.ok(len(ln) == 1 and "artifact-guard" in ln[0], f"one review line, about artifact-guard, got {ln!r}")
            t.eq(hooks_state(d), [True, "outdated"], "blocks.hooks")
            t.eq(d.get("needed"), [], "needed")
        # (e) without CLAUDE_CONFIG_DIR the hooks dir is ~/.claude/hooks (HOME is the temp root)
        t.tag = "(e ~/.claude/hooks) "
        ctx.env = {k: v for k, v in old_env.items() if k != "CLAUDE_CONFIG_DIR"}
        put(os.path.join(ctx.root, ".claude", "hooks", "merge-guard.py"), MERGE_GUARD)
        shutil.copy(template, os.path.join(ctx.root, ".claude", "hooks", "artifact-guard.py"))
        d = both(ctx, t, fresh(ctx, "hk-e"))
        if d:
            t.eq(hooks_lines(d), [], "no review line (both hooks found under ~/.claude/hooks)")
            t.eq(hooks_state(d), [True, "ok"], "blocks.hooks")
        os.remove(os.path.join(ctx.root, ".claude", "hooks", "merge-guard.py"))
        d = both(ctx, t, fresh(ctx, "hk-e2"))
        if d:
            t.eq(hooks_state(d), [False, "ok"], "blocks.hooks after removing merge-guard.py from ~/.claude/hooks")
            t.eq(len(hooks_lines(d)), 1, "one review line (merge-guard)")
        # (f) HOOKS never enters needed, even next to a real finding; a pending reviewer stays advice too
        t.tag = "(f hooks off + execute finding) "
        install("hk-f", merge=False)
        d = both(ctx, t, fresh(ctx, "hk-f", ex={"merge_rule": False, "reviewer": REVIEWER_PENDING}), rc=1)
        if d:
            t.eq(d.get("needed"), ["execute"], "needed holds execute for its own reason only")
            t.eq(len(hooks_lines(d)), 2, "both hook review lines are still printed")
            t.ok(anyline(d.get("text"), "reviewer pending"), "and the pending reviewer line")
        # (g) the 40-line cap holds with both hook lines in play, and the JSON keeps the block
        t.tag = "(g 40-line cap) "
        mods = {}
        for i in range(1, 13):
            mods.update(module_files(f"modules/m{i:02d}"))
        d = both(ctx, t, fresh(ctx, "hk-g", rows=[art(f"page{i}.html") for i in range(1, 11)], extra=mods),
                 "--all-modules", "--invariants", rc=1)
        if d:
            t.eq(hooks_state(d), [False, "missing"], "blocks.hooks stays in the JSON under the cap")
            t.ok(any(x.startswith("INVARIANTS s7_wave_headers=") for x in d.get("text") or []), "root INVARIANTS line kept")
    finally:
        ctx.env = old_env


def map_files(prefix="", block=True, drop=()):
    """{<prefix>map/<file>: text} rendered from the real map templates of code-project-context-generator, each file
    wrapping one project block opened by the marker map_refresh.py writes (block=False: the shells, no project
    block); `drop` leaves those files out. SKIPs the case when the templates are absent."""
    src = os.path.join(os.path.dirname(os.path.dirname(HERE)), "code-project-context-generator", "templates", "map")
    if not all(os.path.isfile(os.path.join(src, n + ".tmpl")) for n in MAP_FILES):
        raise Skip("code-project-context-generator map templates not found")
    one = ("<!-- map-refresh: scan 2026-01-05 · project acme-web · format 1 — rows regenerate; ✍ columns are human "
           "and preserved -->\n<!-- end map-refresh -->\n\n")
    return {f"{prefix}map/{n}": read(os.path.join(src, n + ".tmpl")).replace("{{PROJECT_NAME}}", "Acme")
            .replace("{{BLOCKS}}\n\n", one if block else "") for n in MAP_FILES if n not in drop}


def case_map_block(ctx, t):
    """MAP: the three map files of a brain whose execute.md loads a code-project-context skill (n/a otherwise)."""
    tool = os.path.join(os.path.dirname(os.path.dirname(HERE)), "code-project-context-generator", "scripts", "map_refresh.py")
    if not os.path.isfile(tool):
        raise Skip("code-project-context-generator/scripts/map_refresh.py not found")
    code = {"ctx": "acme-plataforma:code-project-context-acme-web"}
    full = map_files()
    map_line = lambda d: next((x for x in (d.get("text") or []) if x.startswith("MAP ")), "")
    advice = lambda d: [x for x in (d.get("text") or []) if "map has no project block" in x]
    # (a) a business-only brain never needs a map
    t.tag = "(a business only) "
    d = both(ctx, t, fresh(ctx, "map-a"))
    if d:
        t.eq(blk(d, "map"), {"state": "n/a", "missing": [], "blocks": 0}, "blocks.map")
        t.eq(d.get("needed"), [], "needed unchanged")
        t.eq(map_line(d), "MAP n/a (no code-project-context skill: the map is born with it)", "plain MAP line")
    # (b) a code context without map/
    t.tag = "(b no map/) "
    d = both(ctx, t, fresh(ctx, "map-b", ex=code), rc=1)
    if d:
        t.eq(d.get("needed"), ["map"], "needed")
        t.eq(blk(d, "map"), {"state": "missing", "missing": list(MAP_FILES), "blocks": 0}, "blocks.map")
        t.eq(map_line(d), "MAP missing · map/ lacks utilities.md, patterns.md, where-to-look.md", "plain MAP line")
    # (c) one file absent
    t.tag = "(c partial) "
    d = both(ctx, t, fresh(ctx, "map-c", ex=code, extra=map_files(drop=("patterns.md",))), rc=1)
    if d:
        t.eq(d.get("needed"), ["map"], "needed")
        t.eq(blk(d, "map"), {"state": "partial", "missing": ["patterns.md"], "blocks": 2}, "blocks.map")
        t.eq(map_line(d), "MAP partial · map/ lacks patterns.md", "plain MAP line")
    # (c2) a present file without the marker counts as lacking; three of them make the map missing
    t.tag = "(c2 no marker) "
    hand = "# Patterns\n\n| Pattern | Where |\n|---|---|\n| invoice rounding | src/invoice.ts |\n"
    d = both(ctx, t, fresh(ctx, "map-c2", ex=code, extra=dict(full, **{"map/patterns.md": hand})), rc=1)
    if d:
        t.eq(d.get("needed"), ["map"], "needed")
        t.eq(blk(d, "map"), {"state": "partial", "missing": ["patterns.md"], "blocks": 2}, "blocks.map")
        t.eq(map_line(d), "MAP partial · map/ lacks patterns.md (no marker)", "plain MAP line")
    d = both(ctx, t, fresh(ctx, "map-c3", ex=code, extra={f"map/{n}": hand for n in MAP_FILES}), rc=1)
    if d:
        t.eq(blk(d, "map"), {"state": "missing", "missing": list(MAP_FILES), "blocks": 0}, "three markerless files")
    # (d) the three files, one project block each
    t.tag = "(d full) "
    d = both(ctx, t, fresh(ctx, "map-d", ex=code, extra=full))
    if d:
        t.eq(blk(d, "map"), {"state": "ok", "missing": [], "blocks": 3}, "blocks.map")
        t.eq(map_line(d), "MAP ok · 3 project blocks", "plain MAP line")
        t.eq(advice(d), [], "no review line when the map holds a project block")
        markers_check(t, d)
    # (e) the shells alone: ok, with advice that never enters needed
    t.tag = "(e shells) "
    d = both(ctx, t, fresh(ctx, "map-e", ex=code, extra=map_files(block=False)))
    if d:
        t.eq(blk(d, "map"), {"state": "ok", "missing": [], "blocks": 0}, "blocks.map")
        t.eq(advice(d), ["  · review: map has no project block → map-refresh --project <root> --brain <dir>"],
             "one review line naming the refresh")
        t.eq(d.get("needed"), [], "needed")
    # (f) a module brain keeps its own map/
    t.tag = "(f module) "
    one = [("W1", "☐")]
    mod = module_files("modules/billing")
    mod.update({"modules/billing/execute.md": exec_doc(one, skills={"W1"}, **code),
                "modules/billing/task.md": task_doc(one),
                "modules/billing/artifacts.json": art_json(ok_rows(ids=["W1"]))})
    b = fresh(ctx, "map-f", ex=code, extra={**full, **mod})
    d = both(ctx, t, b, "--all-modules", rc=1)
    if d:
        t.eq(d.get("needed"), ["modules"], "root needed (the root map is complete)")
        t.eq(blk(d, "modules"), [{"module": "modules/billing", "needed": ["map"]}], "modules")
    d = both(ctx, t, b, "--module", "modules/billing", rc=1)
    if d:
        t.eq(d.get("needed"), ["map"], "needed (module run)")
        t.eq(blk(d, "map", "state"), "missing", "module map state")
    b = fresh(ctx, "map-f2", ex=code, extra={**full, **mod, **map_files("modules/billing/")})
    d = both(ctx, t, b, "--module", "modules/billing")
    if d:
        t.eq(blk(d, "map"), {"state": "ok", "missing": [], "blocks": 3}, "module blocks.map with its own files")
    d = both(ctx, t, b, "--all-modules")
    if d:
        t.eq(blk(d, "modules"), [{"module": "modules/billing", "needed": []}], "modules up to date")
    # (g) the marker map_refresh.py actually writes is the one the checker counts
    t.tag = "(g marker parity) "
    ctx.write("acme/web/src/invoice.ts", "export function roundInvoice(total: number): number {\n  return total\n}\n")
    brain = os.path.join(ctx.root, "acme", "ai-brain")
    os.makedirs(brain)
    p = subprocess.run([sys.executable, tool, "--project", ctx.path("acme/web"), "--brain", brain], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", env=ctx.env, cwd=ctx.root, timeout=60)
    t.eq(p.returncode, 0, f"map_refresh.py exit code ({p.stdout[-120:]!r})")
    wrote = {n: read(os.path.join(brain, "map", n)) or "" for n in MAP_FILES}
    checker = load_checker(ctx)
    for n in MAP_FILES:
        opener = [x for x in wrote[n].splitlines() if x.startswith("<!-- map-refresh: scan ")]
        t.eq(len(opener), 1, f"{n}: one block opener written")
        t.ok(all(checker.MAP_MARK.match(x) for x in opener), f"{n}: MAP_MARK matches the written opener {opener[:1]!r}")
    d = both(ctx, t, fresh(ctx, "map-g", ex=code, extra={f"map/{n}": wrote[n] for n in MAP_FILES}))
    if d:
        t.eq(blk(d, "map"), {"state": "ok", "missing": [], "blocks": 3}, "the written files count one block each")


def load_checker(ctx):
    """The checker under test imported as a module (no .pyc written), for the cases that call its functions directly."""
    spec = importlib.util.spec_from_file_location("renovate_check_under_test", ctx.checker)
    checker = importlib.util.module_from_spec(spec)
    no_pyc, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(checker)
    finally:
        sys.dont_write_bytecode = no_pyc
    return checker


def real_template(n):
    """Path of the REAL template n: next to this file, except courier_preflight.py in the sibling skill artifact-courier."""
    if n == "courier_preflight.py":
        return os.path.join(HERE, "..", "..", "artifact-courier", "scripts", n)
    return os.path.join(HERE, n)


def real_skill(ctx):
    """A skill dir built from the REAL templates (FILES via real_template, laid out like the plugin tree); returns its root."""
    base = os.path.join(ctx.root, "real", "skills")
    tdir = os.path.join(base, "execution-prompt-architect", "templates")
    for n in FILES:
        src = real_template(n)
        if not os.path.isfile(src):
            raise Skip(f"real template {n} not found")
        dst = os.path.join(base, "artifact-courier", "scripts") if n == "courier_preflight.py" else tdir
        put(os.path.join(dst, n), read(src))
    table = os.path.join(HERE, "script-releases.json")
    if os.path.isfile(table):
        put(os.path.join(tdir, "script-releases.json"), read(table))
    put(os.path.join(tdir, "artifact-guard.py"), GUARD_TPL)
    return os.path.join(base, "execution-prompt-architect")


def case_session_protocol(ctx, t):
    """0.25.0: a 0.24.x brain lacks the two session scripts and `session-rule, brain-lock`; the copy step brings only those two
    (never session_workspace.py); the renovated brain is up to date and stays IMPLICIT (session_plan.py --json -> implicit true)."""
    sd = real_skill(ctx)
    try:
        old = old_release_scripts()  # the 0.24.1 copies, as a real 0.24.x brain holds them
        t.eq(sorted(set(FILES) - set(old)), ["brain_lock.py", "env_census.py", "hotfix-prompt.tmpl", "hotfix_log.py", "session_plan.py"], "0.24.1 lacks exactly the three session scripts and the two hotfix files")
    except Skip:  # no git (the plugin cache): the current templates stand in for the 0.24.1 copies, minus the two session scripts
        old = {n: read(real_template(n)) for n in FILES if n not in ("brain_lock.py", "env_census.py", "session_plan.py", "hotfix_log.py", "hotfix-prompt.tmpl")}
    fx = {"skills": {"W2", "W3"}}
    ex = dict(fx, session_rule=False, brain_lock=False)
    a = ctx.brain("old", under="a", execute=exec_doc(W3, **ex), task=task_doc(W3), art=ok_rows(), scripts=old)
    b = ctx.brain("old", under="b", execute=exec_doc(W3, **ex), task=task_doc(W3), art=ok_rows(), scripts=old)
    t.tag = "(0.24.x brain) "
    d = both(ctx, t, a, "--skill-dir", sd, "--invariants", rc=1)
    inv_before = (d or {}).get("invariants")
    known = sorted(blk(d, "scripts", "outdated") or []) if d else []  # the untouched 0.24.1 copies the plain copy replaces
    if d:
        t.eq(d.get("needed"), ["scripts", "execute"], "needed")
        t.eq(sorted(blk(d, "scripts", "missing") or []), ["brain_lock.py", "env_census.py", "hotfix-prompt.tmpl", "hotfix_log.py", "session_plan.py"], "scripts.missing")
        t.eq(blk(d, "scripts", "custom"), [], "scripts.custom (an untouched 0.24.1 copy is a known release)")
        markers_check(t, d, session_rule=False, brain_lock=False)
        line = exec_line(d)
        t.ok("lacks session-rule, brain-lock" in line, f"EXECUTE line says 'lacks session-rule, brain-lock', got {line!r}")
        t.ok(any(x.startswith("SCRIPTS missing") and "session_plan.py" in x and "brain_lock.py" in x for x in d.get("text") or []),
             "plain SCRIPTS line names both files")
    d = both(ctx, t, a, "--skill-dir", sd, "--copy-scripts", "--invariants", rc=1, twin=b, ro=False)
    if d:
        t.eq(sorted(blk(d, "scripts", "copied") or []), sorted(known + ["brain_lock.py", "env_census.py", "session_plan.py", "hotfix_log.py", "hotfix-prompt.tmpl"]),
             "scripts.copied: the two session scripts plus the known-release copies")
        t.eq(blk(d, "scripts", "custom"), [], "no custom copy in an untouched 0.24.1 brain")
        t.ok(not os.path.exists(os.path.join(b, "scripts", "session_workspace.py")), "session_workspace.py is never copied to a brain")
        t.eq([blk(d, "scripts", "state"), d.get("needed")], ["ok", ["execute"]], "after the copy only execute is left")
    # the executor adds the two literals: the brain is up to date and renovation changed no identity counter
    t.tag = "(renovated) "
    done = ctx.brain("done", execute=exec_doc(W3, **fx), task=task_doc(W3), art=ok_rows(), scripts={n: read(real_template(n)) for n in FILES})
    d = both(ctx, t, done, "--skill-dir", sd, "--invariants")
    if d:
        t.eq(d.get("needed"), [], "needed")
        markers_check(t, d)
        t.eq(d.get("invariants"), inv_before, "--invariants identical before and after (renovation changes no counter)")
    # the real session_plan.py reads the renovated brain as one implicit session
    r = subprocess.run([sys.executable, os.path.join(done, "scripts", "session_plan.py"), "--brain", done, "--json"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=ctx.env, cwd=ctx.root, timeout=60)
    try:
        plan = json.loads(r.stdout)
    except ValueError:
        plan = {}
    t.eq(r.returncode, 0, f"session_plan.py --json exit code (stderr {r.stderr[:80]!r})")
    t.eq(plan.get("implicit"), True, "session_plan.py --json on the renovated brain prints implicit: true")
    t.eq(len(plan.get("sessions") or []), 1, "one session")
    t.tag = "(real template literals) "
    path = os.path.join(HERE, "execute.md.tmpl")
    if os.path.isfile(path):
        text = read(path)
        t.ok("previous wave of its own session" in text and "brain-lock commit" in text,
             "the shipped execute.md.tmpl carries both literals the check looks for")


OLD_029 = "194bc7a"  # adcm-toolkits 0.29.0: the last release before the hotfix lane
OLD_REL = "57a5b02"  # adcm-toolkits 0.24.1: the last release before the session scripts


def git_out(*args):
    """stdout of `git -C <this dir> args`, or None when git, the checkout or the object is not there."""
    try:
        p = subprocess.run(["git", "-C", HERE, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def old_release_scripts():
    """{file: content} of the scripts/ files as 0.24.1 shipped them (`git show`); Skip without a .git or without that commit.
    session_plan.py and brain_lock.py did not exist then, so they are absent from the result."""
    top = (git_out("rev-parse", "--show-toplevel") or "").strip()
    if not top or git_out("cat-file", "-t", OLD_REL) is None:
        raise Skip(f"no .git or no commit {OLD_REL} in this tree")
    out = {}
    for n in FILES:
        rel = os.path.relpath(os.path.realpath(real_template(n)), os.path.realpath(top))
        body = git_out("show", f"{OLD_REL}:{rel}")
        if body is not None:
            out[n] = body
    return out


def case_table_current(ctx, t):
    """(a) no git: script-releases.json lists the sha256 of every current template (courier_preflight.py included)."""
    path = os.path.join(HERE, "script-releases.json")
    try:
        table = json.loads(read(path) or "")
    except ValueError:
        table = None
    t.ok(isinstance(table, dict), f"{path} is a JSON object")
    if not isinstance(table, dict):
        return
    t.eq(sorted(table), sorted(FILES), "the table has exactly the eighteen SCRIPTS files")
    for n in FILES:
        src = real_template(n)
        if not os.path.isfile(src):
            raise Skip(f"real template {n} not found")
        with open(src, "rb") as fh:
            h = hashlib.sha256(fh.read()).hexdigest()
        t.ok(h in (table.get(n) or {}), f"{n}: the current sha256 is in the table")
    t.ok(all(re.fullmatch(r"\d+\.\d+\.\d+", v) for n in table for v in table[n].values()), "every value is a version")


def case_table_generator_check(ctx, t):
    """(b) with .git: scripts/script_releases.py --check agrees with the committed table."""
    gen = os.path.join(HERE, "..", "..", "..", "scripts", "script_releases.py")
    if not os.path.isfile(gen):
        raise Skip("script_releases.py not found")
    if git_out("rev-parse", "--show-toplevel") is None:
        raise Skip("no .git")
    r = subprocess.run([sys.executable, "-B", gen, "--check"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=ctx.env, cwd=ctx.root, timeout=120)
    t.eq(r.returncode, 0, f"script_releases.py --check exit code ({(r.stdout + r.stderr)[-120:]!r})")


def case_release_aware(ctx, t):
    """(c) fake table: a copy whose hash is in it is `outdated` (plain --copy-scripts replaces it); any other differing copy is
    `custom` (listed, survives, only --force-custom or its alias replaces it); no readable table -> custom + one warning line."""
    old_body = "# an older release of prompts-regen.py (selftest)\n"
    h = hashlib.sha256(old_body.encode("utf-8")).hexdigest()
    ctx.write("skilltpl/templates/script-releases.json", json.dumps({"prompts-regen.py": {h: "0.24.1"}}))
    mine = custom("plans-regen.py")
    sc = {n: tpl(n) for n in FILES}
    sc.update({"prompts-regen.py": old_body, "plans-regen.py": mine})
    t.tag = "(read-only) "
    d = both(ctx, t, fresh(ctx, "ra", scripts=sc), rc=1)
    if d:
        t.eq([blk(d, "scripts", k) for k in ("state", "outdated", "custom")], ["needed", ["prompts-regen.py"], ["plans-regen.py"]], "scripts block")
        t.eq(d.get("needed"), ["scripts"], "needed (a known-release copy makes the block needed)")
        t.ok("SCRIPTS needed · outdated prompts-regen.py · custom: plans-regen.py" in (d.get("text") or []), "plain SCRIPTS line has the split")
    t.tag = "(plain copy) "
    a, b = fresh(ctx, "ra", under="a", scripts=sc), fresh(ctx, "ra", under="b", scripts=sc)
    d = both(ctx, t, a, "--copy-scripts", twin=b, ro=False)
    if d:
        t.eq(blk(d, "scripts", "copied"), ["prompts-regen.py"], "scripts.copied: only the known-release copy")
        t.eq(read(os.path.join(b, "scripts", "prompts-regen.py")), tpl("prompts-regen.py"), "the outdated copy now equals the template")
        t.eq(read(os.path.join(b, "scripts", "plans-regen.py")), mine, "the unknown copy survives")
        t.eq([blk(d, "scripts", "state"), blk(d, "scripts", "outdated"), blk(d, "scripts", "custom")], ["ok", [], ["plans-regen.py"]], "after: ok, custom listed")
    for flag in ("--force-custom", "--force-outdated"):
        t.tag = f"({flag}) "
        a, b = fresh(ctx, "rf", under=flag[2:] + "/a", scripts=sc), fresh(ctx, "rf", under=flag[2:] + "/b", scripts=sc)
        d = both(ctx, t, a, "--copy-scripts", flag, twin=b, ro=False)
        if d:
            t.eq(sorted(blk(d, "scripts", "copied") or []), ["plans-regen.py", "prompts-regen.py"], "scripts.copied: both replaced")
            t.eq(read(os.path.join(b, "scripts", "plans-regen.py")), tpl("plans-regen.py"), "the custom copy was replaced")
    t.tag = "(no table) "
    for how in ("missing", "unreadable"):
        t.tag = f"({how} table) "
        tp = ctx.path("skilltpl/templates/script-releases.json")
        if how == "missing":
            os.remove(tp)
        else:
            ctx.write("skilltpl/templates/script-releases.json", "{not json")
        d = both(ctx, t, fresh(ctx, "nt-" + how, scripts=sc))
        if d:
            t.eq([blk(d, "scripts", "outdated"), blk(d, "scripts", "custom")], [[], ["plans-regen.py", "prompts-regen.py"]], "every differing copy is custom")
            warn = [x for x in d.get("text") or [] if "script-releases.json" in x]
            t.eq(len(warn), 1, "exactly one warning line")
        r = ctx.run(fresh(ctx, "nt2-" + how, scripts=sc), "--copy-scripts")
        t.ok("Traceback" not in r.out + r.err, "no traceback")


def case_real_old_brain(ctx, t):
    """(d) a brain seeded with the 0.24.1 scripts (git show) is read against the REAL table: the untouched copies are
    outdated, not custom; plain --copy-scripts brings all eighteen to the current templates; a hand-edited copy reads custom."""
    old = old_release_scripts()
    sd = real_skill(ctx)
    if not os.path.isfile(os.path.join(sd, "templates", "script-releases.json")):
        raise Skip("script-releases.json not found")
    unchanged = ["handoff.md.tmpl", "spend_report.py", "status-brief.md"]
    a = fresh(ctx, "old", under="a", scripts=old)
    b = fresh(ctx, "old", under="b", scripts=old)
    t.tag = "(0.24.1 brain) "
    d = both(ctx, t, a, "--skill-dir", sd, rc=1)
    if d:
        t.eq(sorted(blk(d, "scripts", "missing") or []), ["brain_lock.py", "env_census.py", "hotfix-prompt.tmpl", "hotfix_log.py", "session_plan.py"], "scripts.missing")
        t.eq(sorted(blk(d, "scripts", "outdated") or []), sorted(n for n in FILES if n not in unchanged and n in old), "scripts.outdated: the other ten")
        t.eq(blk(d, "scripts", "custom"), [], "scripts.custom")
        t.ok(all(n in old and old[n] == read(real_template(n)) for n in unchanged), "the three unchanged files equal the current templates (ok)")
    d = both(ctx, t, a, "--skill-dir", sd, "--copy-scripts", rc=0, twin=b, ro=False)
    if d:
        t.eq([blk(d, "scripts", k) for k in ("state", "missing", "outdated", "custom")], ["ok", [], [], []], "SCRIPTS ok after the plain copy")
        t.ok(all(read(os.path.join(b, "scripts", n)) == read(real_template(n)) for n in FILES), "all eighteen equal the current templates")
    t.tag = "(hand-edited) "
    with open(os.path.join(b, "scripts", "plans-regen.py"), "a", encoding="utf-8") as fh:
        fh.write("# my own tweak\n")
    d = both(ctx, t, b, "--skill-dir", sd)
    if d:
        t.eq([blk(d, "scripts", "state"), blk(d, "scripts", "custom"), blk(d, "scripts", "outdated")], ["ok", ["plans-regen.py"], []], "one custom copy, up-to-date")


def release_scripts(rev):
    """{file: content} of the scripts/ files as the commit `rev` shipped them; Skip without a .git or without that commit.
    A file the release did not have is absent from the result."""
    top = (git_out("rev-parse", "--show-toplevel") or "").strip()
    if not top or git_out("cat-file", "-t", rev) is None:
        raise Skip(f"no .git or no commit {rev} in this tree")
    out = {}
    for n in FILES:
        rel = os.path.relpath(os.path.realpath(real_template(n)), os.path.realpath(top))
        body = git_out("show", f"{rev}:{rel}")
        if body is not None:
            out[n] = body
    return out


def case_hotfix_files_0290(ctx, t):
    """0.30.0: a brain on the 0.29.0 scripts lacks exactly hotfix_log.py and hotfix-prompt.tmpl; the untouched 0.29.0 copies are
    known releases (outdated, never custom) and the plain copy refreshes them and brings both files."""
    old = release_scripts(OLD_029)
    sd = real_skill(ctx)
    new = ["hotfix-prompt.tmpl", "hotfix_log.py"]
    t.eq(sorted(set(FILES) - set(old)), new, "0.29.0 lacks exactly the two hotfix files")
    a = fresh(ctx, "old", under="a", scripts=old)
    b = fresh(ctx, "old", under="b", scripts=old)
    t.tag = "(0.29.0 brain) "
    d = both(ctx, t, a, "--skill-dir", sd, rc=1)
    if d:
        t.eq(sorted(blk(d, "scripts", "missing") or []), new, "scripts.missing is exactly the two hotfix files")
        t.eq(blk(d, "scripts", "custom"), [], "scripts.custom: an untouched 0.29.0 copy is a known release")
        outd = sorted(blk(d, "scripts", "outdated") or [])
        t.ok(outd and all(n in old and old[n] != read(real_template(n)) for n in outd), f"scripts.outdated holds only changed 0.29.0 copies, got {outd}")
        t.ok("status_digest.py" in outd and "session_plan.py" in outd, "the 0.29.0 status_digest.py and session_plan.py read as outdated")
    d = both(ctx, t, a, "--skill-dir", sd, "--copy-scripts", rc=0, twin=b, ro=False)
    if d:
        t.eq(sorted(set(blk(d, "scripts", "copied") or []) & set(new)), new, "scripts.copied brings both hotfix files")
        t.eq([blk(d, "scripts", k) for k in ("state", "missing", "outdated", "custom")], ["ok", [], [], []], "SCRIPTS ok after the plain copy")
        t.ok(all(read(os.path.join(b, "scripts", n)) == read(real_template(n)) for n in FILES), "all eighteen equal the current templates")


STALE_LINEAR = {  # place -> (relative path from the container / brain, stale line)
    "CLAUDE.md": ("CLAUDE.md", "Merge policy: wave N+1 waits for MR N, one wave at a time."),
    "README.md": ("ai/ai-brain/README.md", "La ola N+1 espera el MR N antes de arrancar."),
    "memory": (None, "The next wave starts only after the previous MR is merged."),
}
REWORDED = {
    "CLAUDE.md": "Merge policy: wave N+1 waits for the previous wave of its own session, one open MR per session.",
    "README.md": "La ola N+1 espera el MR N de su propia sesion antes de arrancar.",
    "memory": "The next wave starts only after the previous wave of its own session is merged.",
}


def case_stale_linear_merge_rule(ctx, t):
    """0.25.0 STALE_RULES: the old linear merge rule is a `fix` in memory notes, CLAUDE.md and README.md; text with the session clause is silent."""
    for tag, texts, want in (("old rule", {k: v[1] for k, v in STALE_LINEAR.items()}, True), ("reworded", REWORDED, False)):
        t.tag = f"({tag}) "
        b, c = container_brain(ctx, "lin-" + tag.split()[0])
        put(os.path.join(c, "CLAUDE.md"), note(texts["CLAUDE.md"]))
        put(os.path.join(b, "README.md"), note(texts["README.md"]))
        put_mem(ctx, c, {"merge.md": note(texts["memory"])})
        d = both(ctx, t, b, rc=1 if want else 0)
        if not d:
            continue
        hits = [(os.path.basename(f.get("file") or ""), f.get("severity")) for f in rules_of(d).get("findings") or []
                if f.get("id") == "linear-merge-rule"]
        if want:
            t.eq(sorted(hits), [("CLAUDE.md", "fix"), ("README.md", "fix"), ("merge.md", "fix")], "linear-merge-rule fires in all three places")
            t.eq(d.get("needed"), ["rules"], "needed")
        else:
            t.eq(hits, [], "the reworded sentence (session clause) is not flagged")
            t.eq(rules_of(d).get("findings"), [], "no findings at all")


OLD_024_SENTENCE = ("the merge is a DoD-human item and wave N+1 starts only after MR N is merged (merge policy: wait). "
                    "(sentence of references/orchestrator-rule.md at 0.24.x)")
BRIEF_REPLACEMENT = "a wave waits until its Depends on and the previous wave of its own session are merged"  # templates/renovate-brief.md proposes it
SHIPPED_024 = (  # the 8 sentences 0.24.1 shipped (git show 57a5b02), each of which must FIRE
    "(**Claude never merges**; the owner merges, wave N+1 starts after MR N is merged). A missing answer",
    "  the merge is a DoD-human item and wave N+1 starts only after MR N is merged. The docs repo (ai-brain) and the marketplaces commit and push to main",
    "  the logged shortcut, MR assigned to the Reviewer with wave N+1 waiting for the merge, no URLs from any agent but the courier.",
    "- A wave ends with its MR open, pipeline green, simplify pass done and assigned to the Reviewer (`> **Reviewer:**` in execute.md); the merge is a DoD-human item and wave N+1 starts only after MR N is merged (merge policy: wait).",
    "    DoD-human item and wave N+1 starts only after MR N is merged (§3).",
    "**Claude never merges.** A wave ends with its MR open, pipeline green, simplify pass done and assigned to the Reviewer (`> **Reviewer:**` above); the merge is a DoD-human item and wave N+1 starts only after MR N is merged (merge policy: wait).",
    "   {{reviewer_handle}}`); evidence is already decided (handoff `Evidence:`), never re-ask; NEVER merge it — the merge stays a DoD-human item and wave N+1 waits for it.",
    "Claude never merges: the owner merges, and the next wave starts only after that merge.",
)
OWNER_WRAPPED = {  # the session clause on the previous line / on the next line, EN and ES: all SILENT
    "en prev": "- Merge policy: a wave waits for the previous wave of its own\n  session; wave N+1 waits for MR N.",
    "en next": "- Merge policy: wave N+1 waits for MR N of the previous wave\n  of its own session; other sessions never block.",
    "es prev": "- Política: cada ola espera la ola previa de su propia\n  sesión; la ola N+1 espera el MR N.",
    "es next": "- Política: la ola N+1 espera el MR N de la ola previa\n  de su propia sesión; los MRs de otras sesiones nunca bloquean.",
}


def case_linear_merge_rule_seam(ctx, t):
    """Seam: `linear-merge-rule` fires on all 8 sentences 0.24.1 shipped, stays silent on every shipped 0.25.0 text read from disk (every .md and
    .tmpl under the skill, the plugin README and agents; CHANGELOG is history), on the brief replacement and on wrapped owner sentences."""
    checker = load_checker(ctx)
    epa = os.path.join(HERE, "..")
    root = os.path.join(epa, "..", "..")
    shipped = sorted(os.path.join(dp, f) for dp, _, fs in os.walk(epa) for f in fs if f.endswith((".md", ".tmpl")))
    shipped += [os.path.join(root, "README.md")] + sorted(glob.glob(os.path.join(root, "agents", "*.md")))
    hits = lambda text, readme_only=False: [h for h in checker.scan_file(text, False, readme_only) if h[1] == "linear-merge-rule"]
    t.tag = "(seam) "
    t.ok(len(shipped) > 20, f"silent-list covers every .md/.tmpl under the skill + README + agents ({len(shipped)} files)")
    for f in shipped:
        text = read(f)
        t.ok(bool(text), f"{os.path.relpath(f, root)} readable")
        t.eq(hits(text or ""), [], f"linear-merge-rule silent on {os.path.relpath(f, root)}")
    t.eq(hits(BRIEF_REPLACEMENT), [], "silent on the replacement sentence of renovate-brief.md")
    t.ok(BRIEF_REPLACEMENT in (read(os.path.join(HERE, "renovate-brief.md")) or ""), "renovate-brief.md proposes the F8 sentence")
    t.eq(len(SHIPPED_024), 8, "eight 0.24.1 sentences")
    for i, sent in enumerate(SHIPPED_024, 1):
        t.eq(len(hits(sent)), 1, f"fires on the 0.24.1 sentence {i}: {sent.strip()[:50]}")
    for k, text in OWNER_WRAPPED.items():
        t.eq(hits(text), [], f"silent on the wrapped owner sentence ({k})")
    t.eq(len(hits(OLD_024_SENTENCE)), 1, "fires on the 0.24.x sentence of orchestrator-rule.md")
    t.eq(len(hits(OLD_024_SENTENCE, True)), 1, "fires on it in the README-only scan too")


def case_corrected_brief_renovation(ctx, t):
    """A 0.24.x brain sealed by plan-audit, renovated by following the corrected renovate-brief.md SESSIONS line (the two markers land in
    §1 / §3 / §4 / §2b only; §7 untouched), is up to date and `plan_audit.py --check` still exits 0."""
    brief, ren = read(os.path.join(HERE, "renovate-brief.md")) or "", read(os.path.join(HERE, "..", "references", "renovate.md")) or ""
    line = next((l for l in brief.splitlines() if l.lstrip().startswith("SESSIONS")), "")
    t.tag = "(brief text) "
    for what, txt in (("renovate-brief.md SESSIONS line", line), ("renovate.md", ren)):
        t.ok("step-9 sentence" in txt and "brain-lock --brain" in txt and "phase d/e" not in txt and "edit §7" not in txt,
             f"{what} names the step-9 sentence as a copy place and still has no instruction to edit §7 or phase d/e prompts")
    t.ok("phase-B bullet" in line and "principle 12" in line and "§7 prompts and the plan-audit seal stay untouched" in line,
         "the SESSIONS line names §1.12, the §3/§4 places, the §2b phase-B bullet and keeps §7 and the seal untouched")
    sd = real_skill(ctx)
    fx = {"skills": {"W2", "W3"}}
    scripts = {n: read(real_template(n)) for n in FILES}
    audit = "PLAN-AUDIT: PASS · contradictions 0 · open 0\n\nok\n"
    b = ctx.brain("sealed", execute=exec_doc(W3, **dict(fx, session_rule=False, brain_lock=False)), task=task_doc(W3),
                  art=ok_rows(), scripts=scripts, extra={"qa/plan-audit.md": audit})
    pa = os.path.join(b, "scripts", "plan_audit.py")
    run = lambda *a: subprocess.run([sys.executable, pa, "--brain", b, *a], capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", env=ctx.env, cwd=ctx.root, timeout=60)
    t.tag = "(0.24.x brain) "
    d = both(ctx, t, b, "--skill-dir", sd, rc=1)
    if d:
        t.ok("execute" in (d.get("needed") or []), f"execute needed before the renovation, got {d.get('needed')}")
    r = run("--seal")
    t.eq(r.returncode, 0, f"plan_audit --seal exit code ({r.stdout[-80:]!r})")
    t.eq(run("--check").returncode, 0, "plan_audit --check exit code before the renovation")
    step9 = "   `brain-lock --brain docs/ai-brain commit -F <msg> --push -- <explicit paths>` (the doc-sync commit; never `add -A`).\n"
    doc = exec_doc(W3, **fx)
    mk = PHASE_LINES["brain_lock"]
    assert mk in doc
    put(os.path.join(b, "execute.md"), doc.replace(mk, mk + "\n" + step9, 1))  # the literals + the step-9 sentence, §1/§3/§4/§2b only
    t.tag = "(renovated by the brief) "
    r = run("--check")
    t.eq(r.returncode, 0, f"plan_audit --check exit code after the renovation ({r.stdout[-80:]!r})")
    d = both(ctx, t, b, "--skill-dir", sd)
    if d:
        t.eq(d.get("needed"), [], "needed: up to date")


def case_sessions_notice(ctx, t):
    """Implicit sessions + >= 6 open waves: one notice line before the last line; never touches needed or the exit code."""
    notice = 'planifica sesiones'

    def waves(n_open):
        return [("W0", "✅")] + [(f"W{i}", "☐") for i in range(1, n_open + 1)]

    def go(tag, name, n_open, explicit=False):
        w = waves(n_open)
        tk = task_doc(w)
        if explicit:  # a Session column in the wave map
            tk = tk.replace("| Depends on |", "| Depends on | Session |", 1).replace("|---|---|---|---|---|---|---|", "|---|---|---|---|---|---|---|---|", 1)
            tk = re.sub(r"^(\| [^|]+ \| \*\*W\d+\*\* \|.*\|)$", r"\1 S1 |", tk, flags=re.M)
        t.tag = tag + ": "
        b = fresh(ctx, name, waves=w, tk=None)
        ctx.write(os.path.relpath(os.path.join(b, "task.md"), ctx.root), tk)
        d = both(ctx, t, b)
        plain = ctx.run(b)
        t.tag = ""
        return d, plain

    d, p = go("6 open", "sess6", 6)
    t.ok(len(p.lines) >= 2 and notice in p.lines[-2] and "6 open waves" in p.lines[-2], f"6 open: notice just before the last line, got {p.lines[-2:]!r}")
    t.eq(p.lines[-1], "RENOVATE: up-to-date", "6 open: still up-to-date (the notice never changes the last line)")
    t.eq([blk(d, "task", "sessions_implicit"), blk(d, "task", "open_waves")], [True, 6], "6 open: json fact") if d else None
    t.eq(d.get("needed"), [], "6 open: needed stays empty") if d else None
    d, p = go("5 open", "sess5", 5)
    t.ok(not anyline(p.lines, notice), "5 open: no notice")
    d, p = go("explicit", "sessx", 8, explicit=True)
    t.ok(not anyline(p.lines, notice), "explicit Session column: no notice")
    t.eq([blk(d, "task", "sessions_implicit"), blk(d, "task", "open_waves")], [False, 8], "explicit: sessions parsed, 8 open waves") if d else None
    d, p = go("many open", "sess40", 40)
    t.ok(anyline(p.lines, "40 open waves"), "40 open waves: notice shown on an up-to-date brain")
    t.eq(p.lines[-1], "RENOVATE: up-to-date", "40 open: last line")
    w = waves(5) + [("W6", "⛔"), ("W7", "⛔"), ("W8", "⛔")]  # a superseded wave is closed like a done one; a plain blocked wave stays open
    tk = task_doc(w)
    tk = re.sub(r"^(\| )⛔[^|]*(\| \*\*W7\*\*)", r"\1⛔ superseded by W1 \2", tk, flags=re.M)
    tk = re.sub(r"^(\| )⛔[^|]*(\| \*\*W8\*\*)", r"\1⛔ superada \2", tk, flags=re.M)  # the Spanish tag of a real brain
    t.ok("superseded by W1" in tk and "⛔ superada" in tk, "fixture: W7 and W8 carry the superseded tags")
    b = fresh(ctx, "sesssup", waves=w, tk=None)
    ctx.write(os.path.relpath(os.path.join(b, "task.md"), ctx.root), tk)
    d = both(ctx, t, b)
    t.eq(blk(d, "task", "open_waves"), 6, "5 pending + 1 blocked = 6 open, the superseded W7 and the superada W8 are closed") if d else None


CASES = [
    ("fresh_0141_up_to_date", case_fresh_0141_up_to_date),
    ("legacy_08", case_legacy_08),
    ("legacy_011", case_legacy_011),
    ("skills_partial", case_skills_partial),
    ("merge_markers", case_merge_markers),
    ("phase_markers", case_phase_markers),
    ("markers_028", case_markers_028),
    ("markers_0311", case_markers_0311),
    ("hotfix_files_0290", case_hotfix_files_0290),
    ("real_execute_template", case_real_execute_template),
    ("modules", case_modules),
    ("regen_none_ok", case_regen_none_ok),
    ("copy_scripts", case_copy_scripts),
    ("context_names", case_context_names),
    ("invariants_stable", case_invariants_stable),
    ("artifacts_no_active_account", case_artifacts_no_active_account),
    ("sessions_notice", case_sessions_notice),
    ("version_consistency", case_version_consistency),
    ("usage_error", case_usage_error),
    ("no_execute", case_no_execute),
    ("spanish_markers", case_spanish_markers),
    ("s7_header_prefixes", case_s7_header_prefixes),
    ("audit_round2", case_audit_round2),
    ("rules_memory", case_rules_memory),
    ("rules_whitelist_idempotent", case_rules_whitelist_idempotent),
    ("rules_targets", case_rules_targets),
    ("rules_cap", case_rules_cap),
    ("rules_round2", case_rules_round2),
    ("table_current", case_table_current),
    ("table_generator_check", case_table_generator_check),
    ("release_aware", case_release_aware),
    ("table_deep_nesting", case_table_deep_nesting),
    ("copy_hardlink", case_copy_hardlink),
    ("real_old_brain", case_real_old_brain),
    ("scripts_cache_dep", case_scripts_cache_dep),
    ("hooks_review", case_hooks_review),
    ("map_block", case_map_block),
    ("session_protocol", case_session_protocol),
    ("stale_linear_merge_rule", case_stale_linear_merge_rule),
    ("linear_merge_rule_seam", case_linear_merge_rule_seam),
    ("corrected_brief_renovation", case_corrected_brief_renovation),
]


def run_case(fn, checker, keep):
    root = os.path.realpath(tempfile.mkdtemp(prefix="renovate-selftest-"))
    t = Check()
    try:
        fn(Ctx(checker, root), t)
        verdict, why = ("FAIL", "; ".join(p[:140] for p in t.problems[:8])) if t.problems else ("PASS", "")
    except Skip as s:
        verdict, why = "SKIP", str(s)
    except Exception as exc:  # a broken harness or a crashing checker is a failure, not a crash
        verdict, why = "FAIL", f"harness error: {exc!r}"
    finally:
        if keep:
            print(f"  kept {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)
    return verdict, why


def main():
    ap = argparse.ArgumentParser(description="Behavioural tests for renovate_check.py")
    ap.add_argument("--checker", default=os.path.join(HERE, "renovate_check.py"))
    ap.add_argument("--only", help="run a single case by name")
    ap.add_argument("--keep", action="store_true", help="leave the temp trees on disk")
    args = ap.parse_args()
    checker = os.path.abspath(os.path.expanduser(args.checker))
    if not os.path.isfile(checker):
        print(f"checker not found: {checker}")
        return 2
    global VERSION
    m = re.search(r"""^__version__\s*=\s*["']([^"']+)["']""", read(checker) or "", re.M)
    if m:
        VERSION = m.group(1)
        EXEC_DEFAULTS["protocol"] = VERSION
    cases = [c for c in CASES if not args.only or c[0] == args.only]
    if not cases:
        print(f"unknown case {args.only!r}; known: {', '.join(n for n, _ in CASES)}")
        return 2
    tally = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    for name, fn in cases:
        verdict, why = run_case(fn, checker, args.keep)
        tally[verdict] += 1
        print(f"{verdict} {name}" + (f" — {why}" if why else ""))
    print(f"{tally['PASS']} PASS · {tally['FAIL']} FAIL · {tally['SKIP']} SKIP (of {len(cases)})")
    return 1 if tally["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
