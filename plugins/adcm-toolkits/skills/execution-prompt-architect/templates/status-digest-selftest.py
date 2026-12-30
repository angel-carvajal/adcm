#!/usr/bin/env python3
"""status-digest-selftest - behavioural tests for status_digest.py (stdlib only).

Usage:
  python3 status-digest-selftest.py [--digest PATH] [--only NAME] [--keep]

Builds one throwaway `tempfile` tree per case (a brain dir holding task.md, plus git
repos / fake courier scripts where the case needs them), runs the digest as a subprocess
(`--brain <dir> [flags]`, PYTHONDONTWRITEBYTECODE=1) and prints `PASS|FAIL|SKIP <case>
[- why]`. Exit code 1 when any case FAILs.

Structure is asserted on `--json` (exit code, status, glyph counts, ids, last log entry,
order, pending shape/open, ready list, irregular rows, git kind); the plain run is
asserted for the output contract only: line count <= --lines, every line <= --width
chars, last line starts with `DIGEST:`, plus a few labelled lines.

Fixtures are generic (project "Acme", modules/billing, owner "A", example.com).
The digest under test defaults to the status_digest.py next to this file; pass
--digest to test an installed copy. --keep leaves the temp trees on disk.
"""
import argparse
import calendar
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ORDERS = ("newest-first", "oldest-first", "mixed", "ambiguous", "single", "none")
LAST_LINE = {"ok": "DIGEST: ok", "partial": "DIGEST: partial(", "unparsed": "DIGEST: unparsed ("}


class Skip(Exception):
    pass


# ------------------------------------------------------------------ harness
class R:
    """One digest run."""

    def __init__(self, p):
        self.rc, self.out, self.err = p.returncode, p.stdout, p.stderr
        self.lines = p.stdout.splitlines()
        try:
            data = json.loads(p.stdout)
        except ValueError:
            data = None
        self.data = data if isinstance(data, dict) else None


class Ctx:
    def __init__(self, digest, root):
        self.digest, self.root = digest, root
        self.env = dict(os.environ)
        self.env.update({
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
            "HOME": root, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CEILING_DIRECTORIES": os.path.dirname(root), "GIT_TERMINAL_PROMPT": "0"})

    def path(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def write(self, rel, content, mode=None):
        p = self.path(rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(content)
        if mode:
            os.chmod(p, mode)
        return p

    def brain(self, name, task=None, extra=None):
        """Create <root>/<name>/ with task.md (unless None) and extra {relpath: content}."""
        os.makedirs(self.path(name), exist_ok=True)
        if task is not None:
            self.write(name + "/task.md", task)
        for rel, body in (extra or {}).items():
            self.write(name + "/" + rel, body)
        return self.path(name)

    def run(self, brain, *flags, digest=None, cwd=None):
        cmd = [sys.executable, digest or self.digest] + (["--brain", brain] if brain else []) + list(flags)
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=self.env, cwd=cwd or self.root, timeout=60)
        return R(p)

    def digest_copy(self, name, stub=None):
        """Copy of the digest in its own dir, with an optional plan_audit.py stub next to it."""
        shutil.copy(self.digest, self.write(name + "/status_digest.py", ""))
        if stub is not None:
            self.write(name + "/plan_audit.py", stub)
        return self.path(name + "/status_digest.py")

    @contextlib.contextmanager
    def env_patch(self, **kv):
        """Temporarily change the digest's environment (None removes a variable)."""
        old = self.env
        self.env = dict(old)
        for k, v in kv.items():
            if v is None:
                self.env.pop(k, None)
            else:
                self.env[k] = v
        try:
            yield
        finally:
            self.env = old

    def git(self, cwd, *args):
        cmd = ["git", "-c", "user.name=Acme", "-c", "user.email=dev@example.com",
               "-c", "commit.gpgsign=false"] + list(args)
        return subprocess.run(cmd, cwd=cwd, env=self.env, capture_output=True, text=True,
                              check=True, timeout=60).stdout.strip()


class Check:
    def __init__(self):
        self.problems = []
        self.tag = ""  # sub-run label prefixed to every problem (set by multi-part cases)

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
        elif isinstance(d, list) and isinstance(k, int) and -len(d) <= k < len(d):
            d = d[k]
        else:
            return None
    return d


def ids(d):
    return [r.get("id") for r in (dig(d, "waves", "rows") or [])]


def row(d, wid):
    return next((r for r in (dig(d, "waves", "rows") or []) if r.get("id") == wid), None)


def find(lines, prefix):
    return next((x for x in (lines or []) if x.lstrip().startswith(prefix)), None)


def need(t, lines, prefix):
    x = find(lines, prefix)
    t.ok(x is not None, f"no plain line starts with {prefix!r}")
    return x or ""


def line_of(text, prefix):
    for i, x in enumerate(text.split("\n"), 1):
        if x.startswith(prefix):
            return i
    return -1


def both(ctx, t, brain, *flags, rc=0, status="ok", max_lines=40, width=160):
    """Run plain + --json with the same flags; check the shared contract; return the JSON dict."""
    plain = ctx.run(brain, *flags)
    js = ctx.run(brain, "--json", *flags)
    t.eq(plain.rc, rc, "plain exit code")
    t.eq(js.rc, rc, "--json exit code")
    t.ok(len(plain.lines) <= max_lines, f"plain run prints {len(plain.lines)} lines, cap {max_lines}")
    wide = [len(x) for x in plain.lines if len(x) > width]
    t.ok(not wide, f"{len(wide)} plain line(s) wider than {width} (max {max(wide or [0])})")
    t.ok(bool(plain.lines) and plain.lines[-1].startswith(LAST_LINE[status]),
         f"last plain line must start with {LAST_LINE[status]!r}, got {(plain.lines or ['(empty)'])[-1][:60]!r}")
    d = js.data
    if d is None:
        t.ok(False, f"--json stdout is not a JSON object: {js.out[:50]!r}")
        return None
    t.eq(d.get("status"), status, "json status")
    t.ok(isinstance(d.get("version"), str) and bool(d["version"]), "json version is a non-empty string")
    t.eq(d.get("text"), plain.lines, "json text == plain stdout lines")
    if status == "ok":
        t.eq(d.get("missing"), [], "json missing")
        t.eq(d.get("reason"), None, "json reason")
    elif status == "partial":
        t.ok(isinstance(d.get("missing"), list) and bool(d["missing"]), "partial lists what is missing")
    else:
        t.ok(isinstance(d.get("reason"), str) and bool(d["reason"]), "unparsed carries a reason")
    waves = d.get("waves")
    if status != "unparsed" and waves:
        rows = waves.get("rows") or []
        t.eq(waves.get("count"), len(rows), "waves.count == len(rows)")
        t.eq(sum((waves.get("by_glyph") or {}).values()), len(rows), "by_glyph sums to count")
        t.eq([r.get("id") for r in rows if r.get("ready")], d.get("ready"), "ready == rows flagged ready")
        t.ok(dig(d, "logbook", "order") in ORDERS, f"logbook.order is one of {ORDERS}")
    return d


# ------------------------------------------------------------------ fixtures
H1 = "# Acme — Task tracker: Billing revamp"
HDR7 = ("| Status | Wave | Tasks | Gate | Skills to load | Base branch | Depends on |\n"
        "|---|---|---|---|---|---|---|")
BURN = ("## Weekly burn\n\nEvery Monday: waves planned vs closed.\n\n"
        "| Week | Planned | Closed | Burn | Action |\n|---|---|---|---|---|")
LEGEND = "Status legend: ☐ pending · 🔄 in progress · ⛔ blocked (DoD-human pending) · ✅ done."
INTRO = "Append one entry per wave session."


def r7(glyph, wave, tasks="T-1", gate="—", dep="—"):
    return f"| {glyph} | {wave} | {tasks} | {gate} | acme-ctx | main | {dep} |"


def wave_map(*rows, title="## Wave map", hdr=HDR7):
    return "\n".join([title, "", hdr, *rows])


def entry(heading, *bullets):
    return "\n".join([f"### {heading}", "", *bullets])


def logbook(*entries, title="## Logbook", intro=INTRO):
    return "\n\n".join([title, intro, *entries])


def doc(*parts):
    return "\n\n".join(parts) + "\n"


def simple(pending=None, before=False, log=None):
    """Three-wave tracker; `pending` is an extra section placed before or after the logbook."""
    wm = wave_map(r7("✅", "**W1**"), r7("🔄", "**W2**", dep="W1"), r7("☐", "**W3**", dep="W2"))
    lb = logbook(*(log or [entry("2026-01-05 — Wave W2", "- **Next:** continue W2",
                                  "- **Blocked:** W3 awaits A")]))
    parts = [H1, wm, BURN] + ([pending] if pending and before else []) + [lb]
    return doc(*parts + ([pending] if pending and not before else []))


GOOD = doc(H1, wave_map(r7("☐", "**W1**")), BURN,
           logbook(entry("2026-01-05 — Wave W1", "- **Next:** go")))


# ------------------------------------------------------------------ cases
def case_en_template_exact(ctx, t):
    body = doc(
        "<!--\nTemplate: task.md — the STATE: wave map + burn + logbook.\n"
        "This is the only document that mutates during execution.\n-->",
        H1,
        "> Execution state of the billing revamp. Task specs live in `detailed-plan.md`;\n"
        "> the protocol and per-wave prompts in `execute.md`. Mark a wave ✅ only when its\n"
        "> DoD-auto passed AND its DoD-human (if any) was confirmed by A.",
        wave_map(r7("☐", "**W1**", "T-W1-1 + T-W1-2"), r7("☐", "**W2**", "T-W2-1", "⚠", "W1")),
        LEGEND, BURN,
        logbook(entry(
            "2026-01-15 — Wave W1 [PARTIAL]",
            "- **Branch/MR:** feat/acme-w1 (https://example.com/acme/mr/1)",
            "- **Tasks closed:** T-W1-1 · **Blocked:** T-W1-2 + pending DoD-human",
            "- **Files touched:** per manifest",
            "- **Manifest drift:** none",
            "- **Notes/decisions:** invoices are rounded half-up",
            "- **Wall clock:** 2h",
            "- **Reuse:** none",
            "- **Map:** n/a (no map)",
            "- **Simplifier:** packaged `code-simplifier:code-simplifier` ran over `abc1234..HEAD`",
            "- **Orchestrator fix:** none",
            "- **Agents used:** 7/20 (opus 3 · sonnet 4) — opus: audit x3; sonnet: execute",
            "  and verify x4 (continuation line)",
            "- **Escalations:** none",
            "- **Next:** run the W2 prompt after A approves the invoice template"),
            intro="Append one entry per wave session (including `[PARTIAL]` ones — see `execute.md` §4):"))
    d = both(ctx, t, ctx.brain("template", body))
    if not d:
        return
    txt = d.get("text") or []
    t.eq(dig(d, "project", "title"), "Acme", "project.title")
    t.eq(dig(d, "project", "subtitle"), "Task tracker: Billing revamp", "project.subtitle")
    t.eq(dig(d, "git", "kind"), "none", "git.kind outside any repo")
    t.eq(dig(d, "waves", "count"), 2, "waves.count")
    t.eq(dig(d, "waves", "by_glyph"), {"☐": 2}, "waves.by_glyph")
    t.eq(ids(d), ["W1", "W2"], "wave ids")
    t.eq(dig(row(d, "W2"), "depends"), ["W1"], "W2.depends")
    t.eq(dig(row(d, "W1"), "depends"), [], "W1.depends")
    t.eq(dig(d, "waves", "irregular"), 0, "waves.irregular")
    t.eq(d.get("ready"), ["W1"], "ready")
    t.eq(dig(d, "logbook", "order"), "single", "logbook.order")
    t.eq(dig(d, "logbook", "entries"), 1, "logbook.entries")
    t.eq(dig(d, "logbook", "last", "date"), "2026-01-15", "last.date")
    t.eq(dig(d, "logbook", "last", "suffix"), None, "last.suffix")
    t.eq(dig(d, "logbook", "last", "wave"), "W1", "last.wave")
    t.eq(dig(d, "logbook", "last", "partial"), True, "last.partial")
    t.eq(dig(d, "logbook", "last", "stop"), False, "last.stop")
    t.has(" ".join(dig(d, "logbook", "last", "next") or []), "run the W2 prompt", "last.next")
    t.has(" ".join(dig(d, "logbook", "last", "closed") or []), "T-W1-1", "last.closed")
    t.has(" ".join(dig(d, "logbook", "last", "blocked") or []), "T-W1-2", "last.blocked (inline split)")
    ag = dig(d, "logbook", "last", "agents") or {}
    t.eq([ag.get(k) for k in ("used", "budget", "opus", "sonnet")], [7, 20, 3, 4], "last.agents")
    a, z = dig(d, "logbook", "last", "lines") or [0, 0]
    t.eq(a, line_of(body, "### 2026-01-15"), "last.lines[0] = 1-based heading line")
    t.ok(z >= line_of(body, "- **Next:**"), "last.lines[1] covers the whole entry")
    t.eq(dig(d, "pending", "shape"), "logbook-fallback", "pending.shape")
    t.eq(dig(d, "pending", "open"), 1, "pending.open")
    t.eq(dig(d, "artifacts", "state"), "no-registry", "artifacts.state")
    t.ok(find(txt, "STATUS Acme — Task tracker: Billing revamp") is not None, "STATUS line")
    t.has(need(t, txt, "WAVES 2:"), "☐ 2", "WAVES line")
    t.has(need(t, txt, "NEXT"), "W1", "NEXT line")
    t.has(need(t, txt, f"LAST LOG 2026-01-15"), "PARTIAL", "LAST LOG line")
    t.has(need(t, txt, "LAST LOG"), f"@L{a}-{z}", "LAST LOG line range")
    t.ok("git: none" in txt, "git: none line")
    t.ok("ARTIFACTS no registry" in txt, "ARTIFACTS line")


def case_es_aliases(ctx, t):
    hdr = ("| Ola | Estado | Tareas | Gate | Skills | Rama | Depende de |\n"
           "|---|---|---|---|---|---|---|")
    wm = wave_map(
        "| **W1** | ✅ | T-W1-1 | — | acme-ctx | main | — |",
        "| **W2** | 🔄 | T-W2-1 + T-W2-2 | ⚠ | acme-ctx | main | W1 |",
        "| **W3** | ☐ | T-W3-1 | — | acme-ctx | main | W2 |",
        title="## Mapa de olas", hdr=hdr)
    body = doc(
        "# Acme — Task tracker: Facturación", wm,
        "## Weekly burn\n\n| Week | Planned | Closed | Burn | Action |\n|---|---|---|---|---|",
        "## Dueños y RACI\n\n| Rol | Persona | Nota |\n|---|---|---|\n| Dueño | A | — |",
        logbook(
            entry("2026-02-10 — Ola W2 [PARCIAL]",
                  "- **Siguiente:** correr el prompt W2 de nuevo",
                  "- **Bloqueadas**: T-W2-2 espera la aprobación de A",
                  "- **Tareas cerradas:** T-W2-1",
                  "- **Agentes usados:** 5/20 (opus 1 · sonnet 4)"),
            entry("2026-02-01 — Ola W1",
                  "- **Tareas cerradas:** T-W1-1",
                  "- **Agentes usados**: 3/20 (opus 0 · sonnet 3)"),
            title="## Bitácora"))
    d = both(ctx, t, ctx.brain("es", body))
    if not d:
        return
    txt = d.get("text") or []
    t.eq(dig(d, "project", "subtitle"), "Task tracker: Facturación", "project.subtitle")
    t.eq(ids(d), ["W1", "W2", "W3"], "wave ids (header-indexed columns)")
    t.eq(dig(d, "waves", "by_glyph"), {"✅": 1, "🔄": 1, "☐": 1}, "waves.by_glyph")
    t.eq(dig(row(d, "W3"), "depends"), ["W2"], "W3.depends")
    t.eq(d.get("ready"), [], "ready")
    t.eq(d.get("waiting_on"), ["W2"], "waiting_on")
    t.has(need(t, txt, "NEXT"), "none ready (waiting on W2", "NEXT line")
    t.ok(find(txt, "🔄 W2") is not None, "🔄 W2 line")
    t.eq(dig(d, "logbook", "order"), "newest-first", "logbook.order")
    t.eq(dig(d, "logbook", "entries"), 2, "logbook.entries")
    t.eq(dig(d, "logbook", "last", "date"), "2026-02-10", "last.date")
    t.eq(dig(d, "logbook", "last", "wave"), "W2", "last.wave")
    t.eq(dig(d, "logbook", "last", "partial"), True, "last.partial ([PARCIAL])")
    t.has(" ".join(dig(d, "logbook", "last", "next") or []), "correr el prompt W2", "last.next (Siguiente)")
    t.has(" ".join(dig(d, "logbook", "last", "blocked") or []), "T-W2-2", "last.blocked (colon outside bold)")
    t.has(" ".join(dig(d, "logbook", "last", "closed") or []), "T-W2-1", "last.closed (Tareas cerradas)")
    ag = dig(d, "logbook", "last", "agents") or {}
    t.eq([ag.get(k) for k in ("used", "budget", "opus", "sonnet")], [5, 20, 1, 4], "last.agents")
    t.eq(dig(d, "logbook", "prev", 0, "date"), "2026-02-01", "prev[0].date")
    t.eq(dig(d, "logbook", "prev", 0, "wave"), "W1", "prev[0].wave")
    t.eq(dig(d, "logbook", "prev", 0, "partial"), False, "prev[0].partial")


def case_suffix_mixed_order(ctx, t):
    wm = wave_map(r7("✅", "**W1**"), r7("✅", "**W2**", dep="W1"), r7("🔄", "**W3**", dep="W2"))
    body = doc(H1, wm, BURN, logbook(
        entry("2026-03-02 — Wave W1", "- **Next:** old a"),
        entry("2026-03-05 (b) — Wave W3 [PARTIAL]", "- **Next:** second b"),
        entry("2026-03-05 (3) — Wave W3 [PARTIAL]", "- **Next:** newest three"),
        entry("2026-03-04 — Wave W2", "- **Next:** old c"),
        entry("2026-03-01 — Wave W1", "- **Next:** old d")))
    b = ctx.brain("suffix", body)
    d = both(ctx, t, b)
    if not d:
        return
    txt = d.get("text") or []
    t.eq(dig(d, "logbook", "order"), "mixed", "logbook.order")
    t.eq(dig(d, "logbook", "entries"), 5, "logbook.entries")
    t.eq(dig(d, "logbook", "last", "date"), "2026-03-05", "last.date")
    t.eq(dig(d, "logbook", "last", "suffix"), "3", "last.suffix (digits beat a letter)")
    t.eq(dig(d, "logbook", "last", "wave"), "W3", "last.wave")
    t.eq(dig(d, "logbook", "last", "partial"), True, "last.partial")
    t.eq([dig(d, "logbook", "prev", 0, "date"), dig(d, "logbook", "prev", 0, "suffix")],
         ["2026-03-05", "b"], "prev[0] = (b)")
    t.eq(dig(d, "logbook", "prev", 1, "date"), "2026-03-04", "prev[1].date")
    ll = need(t, txt, "LAST LOG 2026-03-05 (3)")
    t.has(ll, "order mixed", "LAST LOG flags the order")
    r = ctx.run(b, "--entry")
    t.eq(r.rc, 0, "--entry exit code")
    t.ok("2026-03-05 (3)" in r.out and "newest three" in r.out and "second b" not in r.out,
         "--entry prints the newest entry in full")
    t.ok(len(r.lines) <= 40, "--entry prints <= 40 lines")
    r = ctx.run(b, "--entry", "2")
    t.ok("(b)" in r.out and "second b" in r.out and "newest three" not in r.out,
         "--entry 2 prints the second most recent entry")


def case_marker_in_bold_and_backticks(ctx, t):
    wm = wave_map(r7("✅", "**W1**"), r7("✅", "**W2**", dep="W1"), r7("🔄", "**W3**", dep="W2"))
    body = doc(H1, wm, BURN, logbook(
        entry("2026-04-03 — Wave W3 `[PARCIAL]` [STOP]", "- **Next:** resume W3"),
        entry("2026-04-02 — **W2 [PARTIAL] — cierre**", "- **Next:** n/a"),
        entry("2026-04-01 — Wave W1", "- **Next:** n/a")))
    d = both(ctx, t, ctx.brain("markers", body))
    if not d:
        return
    t.eq(dig(d, "logbook", "last", "partial"), True, "last.partial (marker in backticks)")
    t.eq(dig(d, "logbook", "last", "stop"), True, "last.stop")
    t.eq(dig(d, "logbook", "last", "wave"), "W3", "last.wave")
    h = dig(d, "logbook", "last", "heading") or ""
    t.ok(bool(h) and "`" not in h and "**" not in h, f"last.heading is plain text, got {h!r}")
    t.eq(dig(d, "logbook", "prev", 0, "partial"), True, "prev[0].partial (marker in bold)")
    t.eq(dig(d, "logbook", "prev", 0, "wave"), "W2", "prev[0].wave")
    t.eq(dig(d, "logbook", "prev", 1, "partial"), False, "prev[1].partial")
    t.has(need(t, d.get("text"), "LAST LOG"), "STOP", "LAST LOG line carries STOP")


def case_malformed_rows(ctx, t):
    huge = ("billing-reconcile " * 180)[:3000]
    body = doc(H1, wave_map(
        r7("✅", "**W1**"),
        r7("✅", "**W2**", dep="W1"),
        "| ✅ | **W3** — Core | T-W3-1 | — | W2 |",
        "| ☐ | **W4** | T-W4-1 | — | acme-ctx | main | notes | W3 |",
        "| ☐ | **W5** | T-W5-1 | ⚠ | acme-ctx | main | notes | extra | W4 |",
        r7("🔄", "**W6**", "T-W6-1 + " + huge, dep="W3")),
        BURN, logbook(entry("2026-05-01 — Wave W3", "- **Next:** W4")))
    d = both(ctx, t, ctx.brain("malformed", body))
    if not d:
        return
    t.eq(ids(d), ["W1", "W2", "W3", "W4", "W5", "W6"], "wave ids")
    t.eq(dig(d, "waves", "irregular"), 3, "waves.irregular (5-, 8- and 9-cell rows)")
    t.eq(dig(d, "waves", "by_glyph"), {"✅": 3, "☐": 2, "🔄": 1}, "waves.by_glyph")
    t.eq(dig(row(d, "W3"), "glyph"), "✅", "W3.glyph (5 cells)")
    t.eq(dig(row(d, "W3"), "depends"), ["W2"], "W3.depends = last cell (5 cells)")
    t.eq(dig(row(d, "W4"), "depends"), ["W3"], "W4.depends = last cell (8 cells)")
    t.eq(dig(row(d, "W5"), "depends"), ["W4"], "W5.depends = last cell (9 cells)")
    t.eq(d.get("ready"), ["W4"], "ready")
    t.has(need(t, d.get("text"), "WAVES"), "3 irregular", "WAVES line counts irregular rows")


def case_second_table_in_section(ctx, t):
    hdr5 = "| Status | Wave | Tasks | Gate | Depends on |\n|---|---|---|---|---|"
    wm = "\n\n".join([
        wave_map(r7("✅", "**W1**"), r7("🔄", "**W2**", dep="W1")),
        "Gate owners:",
        "| Gate | Owner | Due |\n|---|---|---|\n| G1 | A | 2026-06-01 |\n| ☐ | **W9** | 2026-06-02 |",
        "Second batch:",
        hdr5 + "\n| ☐ | **W3** | T-W3-1 | — | W2 |"])
    body = doc(H1, wm, BURN, logbook(
        entry("2026-06-01 — Wave W1", "- **Next:** W2"),
        entry("2026-06-02 — Wave W2", "- **Next:** W3")))
    d = both(ctx, t, ctx.brain("second-table", body))
    if d:
        t.eq(ids(d), ["W1", "W2", "W3"], "wave ids (3-column table ignored, 2nd wave table read)")
        t.eq(dig(d, "waves", "irregular"), 0, "waves.irregular")
        t.eq(dig(d, "logbook", "order"), "oldest-first", "logbook.order")
        t.eq(dig(d, "logbook", "last", "date"), "2026-06-02", "last.date (oldest-first file)")
        t.has(need(t, d.get("text"), "LAST LOG"), "order oldest-first", "LAST LOG flags the order")
    # No "Wave map"-style section at all: the Wave|Ola header test still finds the table.
    body = doc(H1, wave_map(r7("✅", "**W1**"), r7("☐", "**W2**", dep="W1"), title="## Plan por olas"),
               logbook(entry("2026-06-02 — Wave W1", "- **Next:** W2")))
    d = both(ctx, t, ctx.brain("second-table-b", body))
    if d:
        t.eq(ids(d), ["W1", "W2"], "wave ids found by header test without a Wave-map section")


def case_glyph_tags(ctx, t):
    rows = [
        r7("**✅**", "**W1**", "T-1"),
        r7("⛔\ufe0f superada", "**W2**", "T-2", dep="W1"),
        r7("⛔", "**W3**", "T-3", "⛔ DoD-human pending", "W1"),
        r7("☐\ufe0f deuda", "**W4**", "T-4", dep="W1"),
        r7("⏸ opcional", "**W5**", "T-5"),
        r7("🔀 fusionada", "**W6**", "T-6"),
        r7("🔬", "**W7**", "T-7"),
        r7("🔄", "**W8**", "T-8", dep="W1"),
        r7("❗", "**W9**", "T-9"),
    ]
    body = doc(H1, wave_map(*rows), BURN, logbook(entry("2026-07-01 — Wave W8", "- **Next:** W8")))
    d = both(ctx, t, ctx.brain("glyphs", body))
    if not d:
        return
    txt = d.get("text") or []
    t.eq(dig(d, "waves", "by_glyph"),
         {"✅": 1, "⛔": 2, "☐": 1, "⏸": 1, "🔀": 1, "🔬": 1, "🔄": 1, "other:❗": 1},
         "waves.by_glyph (FE0F and ** stripped, unknown glyph -> other:<ch>)")
    tags = dig(d, "waves", "tags") or {}
    t.eq(tags.get("⛔"), {"superada": 1}, "tags[⛔]")
    t.eq(tags.get("☐"), {"deuda": 1}, "tags[☐]")
    t.eq(tags.get("⏸"), {"opcional": 1}, "tags[⏸]")
    t.eq(tags.get("🔀"), {"fusionada": 1}, "tags[🔀]")
    t.eq(dig(row(d, "W2"), "tag"), "superada", "W2.tag")
    t.eq(dig(row(d, "W3"), "tag"), None, "W3.tag")
    t.ok(str(dig(row(d, "W3"), "gate") or "").startswith("⛔"), "W3.gate keeps the ⛔ cell")
    w = need(t, txt, "WAVES 9:")
    t.ok("(superada 1)" in w and "(deuda 1)" in w, f"WAVES line shows the tags, got {w[:100]!r}")
    t.ok(find(txt, "⛔ W3") is not None, "untagged ⛔ W3 is listed")
    t.ok(find(txt, "⛔ W2") is None, "⛔ superada W2 stays out of the ⛔ list")


def case_non_wid_ids(ctx, t):
    body = doc(H1, wave_map(
        r7("✅", "**Wave W1**"),
        r7("✅", "**W2a**", dep="W1"),
        r7("✅", "**W8 — Cimientos**", "T-8", dep="W2a"),
        r7("🔄", "**OPS/métricas**", "T-G", dep="W8"),
        r7("☐", "**WSKILL-DEMO**", "T-S", dep="W8"),
        r7("☐", "**WO-3 (docs)**", "T-O", dep="WSKILL-DEMO, OPS/métricas"),
        r7("☐", "**W10:** Cierre", "T-10", dep="WO-3")),
        BURN, logbook(
            entry("2026-05-03 — ABC-12 · T-W9-3 · WO-3 (docs)", "- **Next:** x"),
            entry("2026-05-02 — Wave OPS/métricas cierre", "- **Next:** y"),
            entry("2026-05-01 — W8 — Cimientos", "- **Next:** z")))
    d = both(ctx, t, ctx.brain("odd-ids", body))
    if not d:
        return
    t.eq(ids(d), ["W1", "W2a", "W8", "OPS/métricas", "WSKILL-DEMO", "WO-3", "W10"], "wave ids")
    t.eq(dig(row(d, "W8"), "title"), "Cimientos", "W8.title = text after the dash")
    t.eq(dig(row(d, "WO-3"), "depends"), ["WSKILL-DEMO", "OPS/métricas"], "WO-3.depends")
    t.eq(d.get("ready"), ["WSKILL-DEMO"], "ready")
    t.eq(dig(d, "logbook", "last", "wave"), "WO-3", "last.wave skips ABC-12 and T-W9-3")
    t.eq(dig(d, "logbook", "prev", 0, "wave"), "OPS/métricas", "prev[0].wave (Wave <id> fallback)")
    t.eq(dig(d, "logbook", "prev", 1, "wave"), "W8", "prev[1].wave")


def case_placeholder_headings(ctx, t):
    body = doc(H1, wave_map(r7("☐", "**W1**")), BURN, logbook(
        entry("{{fecha}} — Wave {{Wx}}", "- **Branch/MR:** {{branch}}"),
        entry("<fecha> — Wave <Wx> [PARTIAL]", "- **Next:** <next>"),
        entry("{date of execution} — Wave {Wx} {[PARTIAL] if unfinished}", "- **Next:** {next}")))
    d = both(ctx, t, ctx.brain("placeholders", body))
    if not d:
        return
    t.eq(dig(d, "logbook", "entries"), 0, "logbook.entries")
    t.eq(dig(d, "logbook", "last"), None, "logbook.last")
    t.eq(dig(d, "logbook", "order"), "none", "logbook.order")
    t.eq(dig(d, "logbook", "prev"), [], "logbook.prev")
    t.ok(find(d.get("text"), "LAST LOG none yet") is not None, "LAST LOG none yet line")
    t.eq(dig(d, "pending", "open"), 0, "pending.open")


def pending_checks(t, d, shape, open_, total):
    t.eq(dig(d, "pending", "shape"), shape, "pending.shape")
    t.eq(dig(d, "pending", "open"), open_, "pending.open")
    t.eq(dig(d, "pending", "total"), total, "pending.total")
    t.eq(len(dig(d, "pending", "items") or []), total, "len(pending.items)")


def case_pending_table_que_bloquea(ctx, t):
    sec = ("## Pendientes humanos (DoD-human)\n\n| # | Qué | Bloquea | Límite |\n|---|---|---|---|\n"
           "| 1 | Aprobar el contrato con el cliente | W4 | 2026-07-01 |\n"
           "| 2 | ~~Enviar credenciales de pruebas~~ ✅ | W2 | 2026-06-15 |\n"
           "| 3 | Confirmar el dominio https://example.com/billing | W5 | — |\n"
           "| 4 | Pagar la licencia del proveedor | W5 | — |")
    d = both(ctx, t, ctx.brain("pend-a", simple(sec)))
    if d:
        pending_checks(t, d, "table/Qué-Bloquea", 3, 4)
        items = dig(d, "pending", "items") or []
        t.eq([i.get("ref") for i in items], ["1", "2", "3", "4"], "items[].ref")
        t.eq([i.get("resolved") for i in items], [False, True, False, False], "items[].resolved (~~ / ✅)")
        t.eq([i.get("blocks") for i in items], ["W4", "W2", "W5", "W5"], "items[].blocks")
        t.has(str(dig(d, "pending", "section")), "Pendientes humanos", "pending.section")
        t.ok(not any("awaits" in (i.get("text") or "") for i in items), "last-log Blocked bullets are not mixed in")
        txt = d.get("text") or []
        t.ok(need(t, txt, "PENDING-HUMAN 3/4 open").find("table/Qué-Bloquea") > 0, "PENDING-HUMAN line shows the shape")
        t.ok(any("Aprobar el contrato" in x and "→ W4" in x for x in txt), "item line '<item> → <blocks>'")
    sec = ("## Pending human actions\n\n| # | What | Blocks | Due |\n|---|---|---|---|\n"
           "| 1 | Approve the contract | W4 | 2026-07-01 |\n| 2 | ~~Send test credentials~~ | W2 | — |")
    d = both(ctx, t, ctx.brain("pend-a-en", simple(sec)))
    if d:
        pending_checks(t, d, "table/Qué-Bloquea", 1, 2)


def case_pending_table_item_dueno(ctx, t):
    sec = ("## Bloqueantes humanos\n\n| # | Ítem | Dueño | Bloquea |\n|---|---|---|---|\n"
           "| 1 | Revisar el texto legal | A | W3 |\n"
           "| 2 | ✅ Abrir la cuenta de pagos | A | W2 |\n"
           "| 3 | ~~Definir precios~~ | A | W2 |\n"
           "| 4 | ⛔ Firmar el acuerdo de datos | A | W3 |")
    d = both(ctx, t, ctx.brain("pend-b", simple(sec, before=True)))
    if d:
        pending_checks(t, d, "table/Ítem-Dueño", 2, 4)
        items = dig(d, "pending", "items") or []
        hard = [i for i in items if i.get("hard")]
        t.eq(len(hard), 1, "exactly one hard (⛔) item")
        t.has((hard[0].get("text") if hard else ""), "Firmar el acuerdo", "hard item text")
        t.eq(sorted(i.get("ref") for i in items if i.get("resolved")), ["2", "3"], "resolved refs")
        txt = d.get("text") or []
        pos = {k: next((n for n, x in enumerate(txt) if k in x), -1) for k in ("Firmar el acuerdo", "Revisar el texto")}
        t.ok(0 <= pos["Firmar el acuerdo"] < pos["Revisar el texto"], f"⛔ item is listed first, positions {pos}")
    sec = ("## DoD-human pending\n\n| # | Item | Owner | Blocks | Due |\n|---|---|---|---|---|\n"
           "| 1 | Sign the data agreement | A | W3 | 2026-07-01 |\n"
           "| 2 | ~~Rotate the staging key~~ ✅ | A | W2 | — |")
    d = both(ctx, t, ctx.brain("pend-b-en", simple(sec)))
    if d:
        pending_checks(t, d, "table/Ítem-Dueño", 1, 2)


def case_pending_checklist(ctx, t):
    sec = ("## Open questions\n\n"
           "- [ ] Confirm the pricing page copy at https://example.com/pricing\n"
           "- [x] Approve the invoice template\n"
           "- [ ] ⛔ Rotate the staging key\n"
           "- [ ] Book the review call with A")
    d = both(ctx, t, ctx.brain("pend-c", simple(sec)))
    if not d:
        return
    pending_checks(t, d, "checklist", 3, 4)
    items = dig(d, "pending", "items") or []
    t.ok(all(i.get("ref") is None for i in items), "checklist items have ref null")
    t.eq(sorted(i.get("resolved") for i in items), [False, False, False, True], "items[].resolved")
    t.eq([bool(i.get("hard")) for i in items if "Rotate" in (i.get("text") or "")], [True], "⛔ item is hard")
    txt = d.get("text") or []
    pos = {k: next((n for n, x in enumerate(txt) if k in x), -1) for k in ("Rotate the staging", "Confirm the pricing")}
    t.ok(0 <= pos["Rotate the staging"] < pos["Confirm the pricing"], f"⛔ item is listed first, positions {pos}")
    t.ok(any(x.startswith("  •") and "Rotate the staging" in x for x in txt), "checklist line starts with '  •'")
    t.has(str(dig(d, "pending", "section")), "Open questions", "pending.section")


def case_pending_logbook_fallback(ctx, t):
    log = [entry("2026-11-02 — Wave W3",
                 "- **Notes/decisions:** x",
                 "- **Blocked:** W3 needs the approval",
                 "  of the pricing page (continuation)",
                 "- **DoD-human:** confirm https://example.com/staging works",
                 "- **Next:** retry"),
           entry("2026-11-01 — Wave W2", "- **Blocked:** old thing that was resolved")]
    d = both(ctx, t, ctx.brain("pend-d", simple(log=log)))
    if not d:
        return
    pending_checks(t, d, "logbook-fallback", 2, 2)
    items = dig(d, "pending", "items") or []
    t.ok("pricing page" in (items[0].get("text") if items else ""), "first item merges its continuation line")
    t.ok(any("staging" in (i.get("text") or "") for i in items), "DoD-human bullet becomes an item")
    t.ok(not any("old thing" in (i.get("text") or "") for i in items), "only the LAST entry feeds the fallback")
    t.eq(len(dig(d, "logbook", "last", "blocked") or []), 2, "last.blocked has both bullets")
    pl = need(t, d.get("text"), "PENDING-HUMAN")
    t.ok("from last log" in pl or "logbook-fallback" in pl, f"PENDING-HUMAN line names the source, got {pl[:80]!r}")


def case_no_logbook_section(ctx, t):
    wm = wave_map(r7("✅", "**W1**"), r7("☐", "**W2**", dep="W1"))
    log = logbook(entry("2026-01-05 — Wave W1", "- **Next:** W2"))
    d = both(ctx, t, ctx.brain("no-log", doc(H1, wm, BURN)), rc=1, status="partial")
    if d:
        t.eq(d.get("missing"), ["logbook"], "missing")
        t.eq(dig(d, "logbook", "last"), None, "logbook.last")
        t.eq(dig(d, "waves", "count"), 2, "waves still parsed")
        t.ok(dig(d, "pending", "open") == 0 and dig(d, "pending", "shape") in ("none", "logbook-fallback"),
             "no pending without a logbook")
        t.ok((d.get("text") or [""])[-1].startswith("DIGEST: partial(logbook)"), "DIGEST line names logbook")
    d = both(ctx, t, ctx.brain("no-h1-brain", doc(wm, BURN, log)), rc=1, status="partial")
    if d:
        t.eq(d.get("missing"), ["header"], "missing (no H1)")
        t.eq(dig(d, "project", "title"), None, "project.title (no H1)")
        t.ok("no-h1-brain" in ((d.get("text") or [""])[0]), "STATUS line falls back to the dir name")
        t.ok((d.get("text") or [""])[-1].startswith("DIGEST: partial(header)"), "DIGEST line names header")
    d = both(ctx, t, ctx.brain("no-waves", doc(H1, BURN, log)), rc=1, status="partial")
    if d:
        t.eq(d.get("missing"), ["waves"], "missing (no wave map)")
        t.ok(dig(d, "waves", "count") in (0, None), "no waves")
        t.eq(dig(d, "logbook", "last", "date"), "2026-01-05", "logbook still parsed")
    both(ctx, t, ctx.brain("no-sections", doc(H1, "Some prose, no tables and no log.")),
         rc=2, status="unparsed", max_lines=5)


def case_no_task_md(ctx, t):
    d = both(ctx, t, ctx.brain("empty-dir"), rc=2, status="unparsed", max_lines=5)
    if d:
        t.has(d.get("reason"), "task.md", "reason names task.md")
    d = both(ctx, t, ctx.brain("tasks-only", extra={"TASKS.md": "# Acme tasks\n\n- [ ] do the thing\n"}),
             rc=2, status="unparsed", max_lines=5)
    if d:
        t.has(d.get("reason"), "unsupported format", "reason (TASKS.md only)")
        t.has((d.get("text") or [""])[-1], "unsupported format", "DIGEST line (TASKS.md only)")
    both(ctx, t, ctx.brain("blank", "\n\n"), rc=2, status="unparsed", max_lines=5)


def case_html_comment_preamble(ctx, t):
    ghost = ("<!--\nDraft notes (not part of the tracker)\n# Ghost Title — Fake\n## Wave map\n\n"
             + HDR7 + "\n" + r7("✅", "**W99**") + "\n-->")
    body = doc(
        ghost, H1,
        wave_map(r7("✅", "**W1**"), r7("🔄", "**W2**", dep="W1")), BURN,
        logbook("<!-- ### 2026-12-31 — Wave W9 -->",
                entry("2026-08-02 — Wave W2 [PARTIAL]", "- **Next:** run the W2 prompt again"),
                entry("2026-08-01 — Wave W1", "- **Tasks closed:** T-W1-1")),
        "## Punto de retomada\n\n- Run the W2 prompt after A confirms https://example.com/ok.\n"
        "- Second bullet that must not appear.")
    d = both(ctx, t, ctx.brain("comment", body))
    if not d:
        return
    t.eq(dig(d, "project", "title"), "Acme", "project.title (H1 after the comment)")
    t.eq(ids(d), ["W1", "W2"], "wave ids (no W99 from inside the comment)")
    t.eq(dig(d, "logbook", "entries"), 2, "logbook.entries (commented heading ignored)")
    t.eq(dig(d, "logbook", "last", "date"), "2026-08-02", "last.date")
    t.eq(dig(d, "logbook", "last", "lines", 0), line_of(body, "### 2026-08-02"), "last.lines[0] counts comment lines")
    t.has(d.get("resume"), "Run the W2 prompt", "resume")
    t.ok("Second bullet" not in (d.get("resume") or ""), "resume is the first bullet only")
    t.has(need(t, d.get("text"), "RESUME"), "Run the W2 prompt", "RESUME line")


def case_worktree_git_file(ctx, t):
    if not shutil.which("git"):
        raise Skip("git not installed")
    repo = os.path.join(ctx.root, "repo")
    os.makedirs(repo)
    ctx.write("repo/task.md", GOOD)
    ctx.git(repo, "init", "-q")
    ctx.git(repo, "add", "task.md")
    ctx.git(repo, "commit", "-q", "-m", "init Acme tracker")
    full, branch = ctx.git(repo, "rev-parse", "HEAD"), ctx.git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    wt = os.path.join(ctx.root, "wt")
    try:
        ctx.git(repo, "worktree", "add", "-q", "-b", "acme-wt", wt)
    except (subprocess.CalledProcessError, OSError):
        raise Skip("git worktree unavailable")

    def kind_checks(d, kind, br, dirty):
        g = dig(d, "git") or {}
        t.eq(g.get("kind"), kind, f"git.kind ({kind})")
        t.eq(g.get("branch"), br, f"git.branch ({kind})")
        sha = g.get("sha") or ""
        t.ok(len(sha) >= 7 and full.startswith(sha), f"git.sha is a prefix of HEAD ({kind}), got {sha!r}")
        t.ok(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(g.get("date"))) is not None, f"git.date ({kind})")
        t.eq(g.get("subject"), "init Acme tracker", f"git.subject ({kind})")
        t.eq(g.get("dirty"), dirty, f"git.dirty ({kind})")
        t.eq(g.get("unpushed"), None, f"git.unpushed without upstream ({kind})")

    d = both(ctx, t, repo)
    if d:
        kind_checks(d, "repo", branch, 0)
    ctx.write("repo/notes.txt", "scratch\n")
    d = both(ctx, t, repo)
    if d:
        t.eq(dig(d, "git", "dirty"), 1, "git.dirty counts the untracked file")
        t.has(need(t, d.get("text"), "git "), "dirty 1", "git line")
    d = both(ctx, t, wt)
    if d:
        kind_checks(d, "worktree", "acme-wt", 0)
        gl = need(t, d.get("text"), "git ")
        t.ok('"init Acme tracker"' in gl and "worktree" in gl and "unpushed ?" in gl, f"git line, got {gl[:120]!r}")
    ctx.write("repo/docs/brain/task.md", GOOD)
    d = both(ctx, t, os.path.join(repo, "docs", "brain"))
    if d:
        t.eq(dig(d, "git", "kind"), "repo", "git.kind for a brain inside a repo subdir")
    d = both(ctx, t, ctx.brain("norepo", GOOD))
    if d:
        t.eq(dig(d, "git", "kind"), "none", "git.kind outside any repo")
        t.ok("git: none" in (d.get("text") or []), "git: none line")
    d = both(ctx, t, repo, "--no-git")
    if d:
        g = d.get("git")
        t.ok(g is None or g.get("kind") == "off", "--no-git -> git null or kind off")
        t.ok("git: off" in (d.get("text") or []), "git: off line")
    # Submodule: optional extra (skipped silently when this git refuses a local submodule).
    try:
        src, sup = os.path.join(ctx.root, "subsrc"), os.path.join(ctx.root, "super")
        os.makedirs(src)
        os.makedirs(sup)
        ctx.write("subsrc/task.md", GOOD)
        ctx.git(src, "init", "-q")
        ctx.git(src, "add", "task.md")
        ctx.git(src, "commit", "-q", "-m", "init sub")
        ctx.git(sup, "init", "-q")
        ctx.git(sup, "commit", "-q", "--allow-empty", "-m", "init super")
        ctx.git(sup, "-c", "protocol.file.allow=always", "submodule", "add", "-q", src, "vendor/brain")
    except (subprocess.CalledProcessError, OSError):
        return
    d = both(ctx, t, os.path.join(sup, "vendor", "brain"))
    if d:
        t.eq(dig(d, "git", "kind"), "submodule", "git.kind for a submodule")


def cap_doc():
    """30 long 🔄 waves, 20 open checklist items, 4 long entries, a RESUME section."""
    long = "lorem ipsum dolor sit amet " * 10
    waves = [r7("🔄", f"**W{i}** — {long}", f"T-W{i}-1 + {long}", "—", f"W{i - 1}" if i > 1 else "—")
             for i in range(1, 31)]
    pend = "## Open questions\n\n" + "\n".join(f"- [ ] Item {i} {long}" for i in range(1, 21))
    log = [entry(f"2026-10-0{k} — Wave W{k} {long}" + (" [PARTIAL]" if k == 4 else ""),
                 f"- **Next:** {long}", f"- **Blocked:** {long}", "- **Agents used:** 4/20 (opus 1 · sonnet 3)")
           for k in (4, 3, 2, 1)]
    body = doc(H1, wave_map(*waves), BURN, pend, logbook(*log),
               "## Punto de retomada\n\n- " + long + "\n- second")
    return body


def case_line_cap(ctx, t):
    b = ctx.brain("cap", cap_doc())
    d = both(ctx, t, b)
    if d:
        t.eq(dig(d, "waves", "count"), 30, "waves.count")
        t.eq(dig(d, "waves", "by_glyph"), {"🔄": 30}, "waves.by_glyph")
        t.eq([dig(d, "pending", "total"), dig(d, "pending", "open")], [20, 20], "pending total/open")
        txt = d.get("text") or []
        t.ok(any("+27 more" in x for x in txt), "🔄 list ends with '+27 more'")
        t.ok(any("+14 more" in x for x in txt), "pending list ends with '+14 more'")
    d = both(ctx, t, b, "--lines", "20", max_lines=20)
    if d:
        txt = d.get("text") or []
        for pre in ("STATUS", "git", "WAVES", "LAST LOG", "PENDING-HUMAN", "ARTIFACTS"):
            need(t, txt, pre)
        t.eq(dig(d, "waves", "count"), 30, "waves.count (--lines 20)")
    both(ctx, t, b, "--width", "100", width=100)


def case_module(ctx, t):
    def tracker(title, wave, glyph, date, extra=""):
        return doc(title, wave_map(r7(glyph, f"**{wave}**")), BURN,
                   logbook(entry(f"{date} — Wave {wave} [PARTIAL]", "- **Next:** continue" + extra)))
    b = ctx.brain("mods", tracker("# Acme — Task tracker: Platform", "W1", "✅", "2026-09-01"), extra={
        "modules/billing/task.md": tracker("# Acme Billing — Task tracker: Invoicing", "B1", "🔄", "2026-09-15"),
        "modules/payroll/task.md": tracker("# Acme Payroll — Task tracker: Books", "L1", "☐", "2026-09-10"),
        "modules/notes/readme.md": "not a module\n"})
    d = both(ctx, t, b)
    if d:
        t.eq(dig(d, "project", "module"), None, "project.module")
        t.eq(sorted(os.path.basename(x) for x in (dig(d, "project", "modules") or [])), ["billing", "payroll"],
             "project.modules lists modules/*/task.md only")
        t.eq(dig(d, "logbook", "last", "date"), "2026-09-01", "root last.date")
        bl = (d.get("text") or ["", ""])[1]
        t.ok(bl.startswith("brain ") and "billing, payroll" in bl and "--module" in bl, f"brain line lists modules, got {bl[:100]!r}")
    d = both(ctx, t, b, "--module", "modules/billing")
    if d:
        t.eq(dig(d, "project", "module"), "modules/billing", "project.module")
        t.eq(dig(d, "project", "title"), "Acme Billing", "project.title (module tracker)")
        t.eq(ids(d), ["B1"], "wave ids (module tracker)")
        t.eq(dig(d, "logbook", "last", "date"), "2026-09-15", "module last.date")
        t.ok("module modules/billing" in (d.get("text") or ["", ""])[1], "brain line shows the module")
    both(ctx, t, b, "--module", "modules/nope", rc=2, status="unparsed", max_lines=5)


def case_deps(ctx, t):
    body = doc(H1, wave_map(
        r7("✅", "**W1**"), r7("✅", "**W2**", dep="W1"),
        r7("☐", "**W3**", dep="W1"),
        r7("☐", "**W4**", dep="W1–W2"),
        r7("☐", "**W5**", dep="W2..W3"),
        r7("☐", "**W6**", dep="W1, T10"),
        r7("☐", "**W7**", dep="W3 + W4")),
        BURN, logbook(entry("2026-09-01 — Wave W2", "- **Next:** W3")))
    d = both(ctx, t, ctx.brain("deps", body))
    if d:
        t.eq(d.get("ready"), ["W3", "W4", "W6"], "ready")
        t.eq(dig(row(d, "W4"), "depends"), ["W1", "W2"], "W4.depends (en-dash range)")
        t.eq(dig(row(d, "W5"), "depends"), ["W2", "W3"], "W5.depends (.. range)")
        t.eq(dig(row(d, "W6"), "depends"), ["W1"], "W6.depends keeps known ids only")
        t.eq([r.get("id") for r in dig(d, "waves", "rows") if r.get("cond")], ["W6"], "rows flagged cond")
        nl = need(t, d.get("text"), "NEXT")
        t.ok("W3, W4, W6" in nl and "(+cond)" in nl, f"NEXT line, got {nl[:100]!r}")
    body = doc(H1, wave_map(r7("🔄", "**W1**"), r7("☐", "**W2**", dep="W1")), BURN,
               logbook(entry("2026-09-01 — Wave W1", "- **Next:** W2")))
    d = both(ctx, t, ctx.brain("deps-blocked", body))
    if d:
        t.eq(d.get("ready"), [], "ready (nothing ready)")
        t.eq(d.get("waiting_on"), ["W1"], "waiting_on")
        t.has(need(t, d.get("text"), "NEXT"), "none ready (waiting on W1", "NEXT line")


def case_usage_error(ctx, t):
    b = ctx.brain("usage", GOOD)
    r = ctx.run(b, "--bogus")
    t.eq(r.rc, 64, "--bogus exit code")
    t.ok(bool(r.err.strip()), "usage message goes to stderr")
    t.eq(ctx.run(b, "--lines", "many").rc, 64, "--lines many exit code")
    t.eq(ctx.run(None).rc, 64, "missing --brain exit code")
    r = ctx.run(None, "--version")
    t.eq(r.rc, 0, "--version exit code")
    t.ok(bool((r.out + r.err).strip()), "--version prints something")
    d = ctx.run(b, "--json").data or {}
    t.has(r.out + r.err, str(d.get("version") or "?"), "--version matches json version")


def case_artifacts(ctx, t):
    def fake(name, text, code, echo=False):
        src = ("#!/usr/bin/env python3\nimport sys\n" f"out = {text!r}\n"
               + ("out += ' '.join(sys.argv[1:])\n" if echo else "")
               + "sys.stdout.buffer.write((out + '\\n').encode('utf-8'))\n" f"sys.exit({code})\n")
        return ctx.write(name, src, 0o755)

    reg = {"artifacts.json": json.dumps({"close_markers": ["task.md"], "artifacts": []})}
    d = both(ctx, t, ctx.brain("art-none", GOOD))
    if d:
        t.eq([dig(d, "artifacts", k) for k in ("state", "exit", "line")], ["no-registry", None, "no registry"],
             "no registry")
        t.ok("ARTIFACTS no registry" in (d.get("text") or []), "ARTIFACTS no registry line")
    b = ctx.brain("art-ok", GOOD, reg)
    ok = fake("courier-ok.py", "courier-preflight: 2 rows · fresh 2 · nothing to publish", 0)
    d = both(ctx, t, b, "--courier", ok)
    if d:
        t.eq([dig(d, "artifacts", k) for k in ("state", "exit", "line")],
             ["ok", 0, "2 rows · fresh 2 · nothing to publish"], "courier ok (prefix stripped)")
        txt = d.get("text") or []
        t.ok("ARTIFACTS 2 rows · fresh 2 · nothing to publish" in txt, "ARTIFACTS line")
        t.ok(not any("courier-preflight:" in x for x in txt), "no courier-preflight: prefix in the output")
    bad = fake("courier-bad.py", "courier-preflight: boom", 3)
    d = both(ctx, t, b, "--courier", bad)
    if d:
        t.eq([dig(d, "artifacts", k) for k in ("state", "exit", "line")],
             ["error", 3, "preflight error (exit 3)"], "courier exit 3 (digest exit code stays 0)")
        t.ok("ARTIFACTS preflight error (exit 3)" in (d.get("text") or []), "ARTIFACTS error line")
    d = both(ctx, t, b, "--courier", os.path.join(ctx.root, "nowhere", "courier.py"))
    if d:
        t.eq([dig(d, "artifacts", k) for k in ("state", "exit", "line")],
             ["not-found", None, "preflight not found (pass --courier)"], "--courier pointing nowhere")
        t.ok("ARTIFACTS preflight not found (pass --courier)" in (d.get("text") or []), "ARTIFACTS not-found line")
    echo = fake("courier-echo.py", "courier-preflight: args ", 0, echo=True)
    b = ctx.brain("art-mod", GOOD, {"modules/billing/task.md": GOOD, "modules/billing/artifacts.json": reg["artifacts.json"],
                                    **reg})
    d = both(ctx, t, b, "--module", "modules/billing", "--courier", echo)
    if d:
        ln = dig(d, "artifacts", "line") or ""
        t.eq(dig(d, "artifacts", "state"), "ok", "courier ok (module run)")
        t.ok("--module" in ln and "modules/billing" in ln, f"--module REL is passed to the preflight, got {ln!r}")


def case_mixed_glyph_rows(ctx, t):
    body = doc(H1, wave_map(
        r7("✅", "**W1**"),
        r7("", "**W2**", "T-W2-1", dep="W1"),
        r7("Done", "**W3**", "T-W3-1", dep="W1"),
        r7("☐", "**W4**", "T-W4-1", dep="W2")),
        BURN, logbook(entry("2026-01-05 — Wave W1", "- **Next:** W2")))
    d = both(ctx, t, ctx.brain("mixed-glyphs", body), rc=1, status="partial")
    if not d:
        return
    t.ok("waves" in (d.get("missing") or []), f"missing names 'waves', got {d.get('missing')!r}")
    t.eq(dig(d, "waves", "count"), 2, "waves.count (glyph rows only)")
    t.eq(ids(d), ["W1", "W4"], "wave ids (empty and text status cells are not rows)")
    t.has(need(t, d.get("text"), "WAVES"), "2 unparsed rows", "WAVES line counts unparsed rows")
    t.ok("W4" not in (d.get("ready") or []), "W4 is not ready: its dependency W2 has no status")
    t.ok("W2" in (d.get("waiting_on") or []), f"waiting_on names W2, got {d.get('waiting_on')!r}")
    t.has((d.get("text") or [""])[-1], "waves", "DIGEST line names waves")


def case_heading_wave_longest_match(ctx, t):
    wm = wave_map(r7("✅", "**W1**"), r7("✅", "**W2**", dep="W1"), r7("🔄", "**W2a**", dep="W2"))
    body = doc(H1, wm, BURN, logbook(
        entry("2026-03-02 — Wave W2a — closing the slice", "- **Next:** W2a"),
        entry("2026-03-01 — Wave W2 — kickoff", "- **Next:** W2a")))
    d = both(ctx, t, ctx.brain("longest", body))
    if d:
        t.eq(dig(d, "logbook", "last", "wave"), "W2a", "last.wave is the longest known id, not its prefix W2")
        t.eq(dig(d, "logbook", "prev", 0, "wave"), "W2", "prev[0].wave")
    wm = wave_map(r7("✅", "**W1**"), r7("🔄", "**W2**", dep="W1"))
    body = doc(H1, wm, BURN, logbook(entry("2026-03-02 — Ola W2b-fix", "- **Next:** W2")))
    d = both(ctx, t, ctx.brain("longest-b", body))
    if d:
        w = dig(d, "logbook", "last", "wave")
        t.ok(w in (None, "—"), f"last.wave is null/'—' when only a prefix (W2) is known, got {w!r}")


def case_logbook_signals(ctx, t):
    wm = wave_map(r7("✅", "**W1**"), r7("🔄", "**W2**", dep="W1"))
    t.tag = "(a) "
    body = doc(H1, wm, BURN, logbook(entry("2026/01/05 — x", "- **Next:** a"),
                                     entry("Jan 5, 2026 — y", "- **Next:** b")))
    d = both(ctx, t, ctx.brain("signals-a", body), rc=1, status="partial")
    if d:
        t.ok("logbook" in (d.get("missing") or []), f"missing names 'logbook', got {d.get('missing')!r}")
        t.eq(dig(d, "logbook", "last"), None, "logbook.last")
        t.has(need(t, d.get("text"), "LAST LOG"), "2 undated headings", "LAST LOG line")
    t.tag = "(b) "
    body = doc(H1, wm, BURN, logbook(
        entry("2026-04-02 — Wave W2", "- **Next:** wrap the `<!--` handling in the parser",
              "- **Notes/decisions:** the string `<!--` shows up in prose here"),
        entry("2026-04-01 — Wave W1", "- **Next:** W2")),
        "## Punto de retomada\n\n- Resume at the W2 closing pass.")
    d = both(ctx, t, ctx.brain("signals-b", body))
    if d:
        t.eq(dig(d, "logbook", "entries"), 2, "logbook.entries")
        t.eq(dig(d, "logbook", "last", "date"), "2026-04-02", "last.date (an inline `<!--` is not a comment)")
        t.has(d.get("resume"), "Resume at the W2", "resume section after the entry still parsed")
    t.tag = "(c) "
    body = doc(H1, wm, BURN, logbook(
        "   <!-- ### 2026-12-31 — Wave W9 -->",
        "  <!--\n### 2026-12-30 — Wave W9\n-->",
        entry("2026-04-02 — Wave W2", "- **Next:** x"),
        entry("2026-04-01 — Wave W1", "- **Next:** y")))
    d = both(ctx, t, ctx.brain("signals-c", body))
    if d:
        t.eq(dig(d, "logbook", "entries"), 2, "logbook.entries (indented line-start comments stripped)")
        t.eq(dig(d, "logbook", "last", "date"), "2026-04-02", "last.date")


def case_pending_unrecognised(ctx, t):
    sec = ("## Pendientes humanos\n\n- Confirmar el contrato con el cliente\n"
           "- Revisar el dominio https://example.com/billing")
    d = both(ctx, t, ctx.brain("pend-unparsed", simple(sec)))
    if not d:
        return
    t.eq(dig(d, "pending", "shape"), "unparsed", "pending.shape")
    pl = need(t, d.get("text"), "PENDING-HUMAN")
    t.ok(pl.startswith("PENDING-HUMAN ? ·") and "unparsed" in pl, f"PENDING-HUMAN line, got {pl[:80]!r}")


def case_hardening(ctx, t):
    wm = wave_map(r7("✅", "**W1**"), r7("🔄", "**W2**", dep="W1"))

    t.tag = "(a) "
    b = ctx.brain("hard-a", cap_doc())
    d = both(ctx, t, b, "--lines", "8", max_lines=8)
    if d:
        for pre in ("STATUS", "git", "WAVES", "LAST LOG", "PENDING-HUMAN", "ARTIFACTS"):
            need(t, d.get("text"), pre)

    t.tag = "(b) "
    g = ctx.brain("hard-b", GOOD)
    t.eq(ctx.run(g, "--width", "20").rc, 64, "--width 20 exit code")
    t.eq(ctx.run(g, "--width", "59").rc, 64, "--width 59 exit code (minimum is 60)")
    d = both(ctx, t, g, "--width", "60", width=60)
    if d:
        t.eq((d.get("text") or [""])[-1], "DIGEST: ok", "DIGEST line is not clipped at --width 60")
    d = both(ctx, t, ctx.brain("hard-b2", doc(H1, wm, BURN)), "--width", "60", width=60, rc=1, status="partial")
    if d:
        last = (d.get("text") or [""])[-1]
        t.ok(last.endswith(")") and "…" not in last, f"partial(...) is not clipped at --width 60, got {last!r}")

    t.tag = "(c) "
    t.eq(ctx.run(g, "--entry", "99").rc, 64, "--entry 99 exit code (only 1 entry)")

    t.tag = "(d) "
    bullets = [f"- **Notes/decisions:** line {n} " + ("x" * (300 if n % 7 == 0 else 20)) for n in range(1, 61)]
    big = doc(H1, wm, BURN, logbook(entry("2026-05-01 — Wave W2", *bullets), entry("2026-04-01 — Wave W1", "- **Next:** W2")))
    b = ctx.brain("hard-d", big)
    for flags, width in (((), 160), (("--width", "80"), 80)):
        r = ctx.run(b, "--entry", "1", *flags)
        t.eq(r.rc, 0, f"--entry 1 exit code {flags}")
        t.ok(len(r.lines) <= 40, f"--entry 1 prints {len(r.lines)} lines, cap 40 including the footer {flags}")
        t.ok(all(len(x) <= width for x in r.lines), f"--entry 1 lines wider than {width}")
        t.ok(bool(r.lines) and r.lines[-1].startswith("ENTRY 1/"), f"last line starts with 'ENTRY 1/', got {(r.lines or [''])[-1][:40]!r}")

    t.tag = "(e) "
    ctx.brain("outside", GOOD)
    t.eq(ctx.run(ctx.brain("hard-e", GOOD), "--module", "../outside").rc, 64, "--module ../outside exit code")

    t.tag = "(f) "
    if os.name != "nt" and hasattr(os, "geteuid") and os.geteuid() != 0:
        b = ctx.brain("hard-f", GOOD)
        os.chmod(b, 0o311)
        try:
            r = ctx.run(b)
        finally:
            os.chmod(b, 0o755)
        t.eq(r.rc, 2, "unreadable brain dir exit code")
        t.ok(r.out.rstrip().endswith("DIGEST: unparsed (internal error: PermissionError)"),
             f"last line, got {(r.lines or [''])[-1][:80]!r}")

    t.tag = "(g) "
    if shutil.which("git"):
        repo = ctx.brain("hard-g", GOOD)
        ctx.git(repo, "init", "-q")
        ctx.write("fakebin/git", "#!/bin/sh\nexec sleep 8\n", 0o755)
        with ctx.env_patch(PATH=os.path.join(ctx.root, "fakebin") + os.pathsep + ctx.env.get("PATH", "")):
            r = ctx.run(repo)
        t.eq(r.rc, 0, "exit code when git hangs")
        gl = find(r.lines, "git")
        t.ok(gl is not None and (gl == "git ?" or gl.startswith("git ? ")), f"git line is 'git ?', got {gl!r}")

    t.tag = "(h) "
    if shutil.which("git"):
        other = ctx.brain("hard-h-other")
        ctx.git(other, "init", "-q")
        ctx.git(other, "commit", "-q", "--allow-empty", "-m", "elsewhere")
        with ctx.env_patch(GIT_DIR=os.path.join(other, ".git")):
            d = both(ctx, t, ctx.brain("hard-h", GOOD))
        if d:
            t.eq(dig(d, "git", "kind"), "none", "git.kind ignores an exported GIT_DIR")

    t.tag = "(i) "
    log = [entry("2026-01-05 — Wave W2", "- **Next:** continue", "- **Blocked:** none — all clear")]
    d = both(ctx, t, ctx.brain("hard-i", simple(log=log)))
    if d:
        t.eq(dig(d, "pending", "open"), 0, "pending.open ('none — all clear' is not an item)")
        t.ok(not dig(d, "pending", "items"), f"pending.items empty, got {dig(d, 'pending', 'items')!r}")

    t.tag = "(j) "
    for head, want in (("Wave W2 fixed the STOP button", False), ("Wave W2 [STOP]", True)):
        d = both(ctx, t, ctx.brain("hard-j", simple(log=[entry("2026-05-02 — " + head, "- **Next:** x")])))
        if d:
            t.eq(dig(d, "logbook", "last", "stop"), want, f"last.stop for {head!r}")

    t.tag = "(k) "
    body = doc(H1, wm, BURN,
               "## Log de decisiones\n\n" + entry("2026-09-09 — Decision about invoice rounding", "- chose half-up"),
               logbook(entry("2026-05-01 — Wave W2", "- **Next:** W2")))
    d = both(ctx, t, ctx.brain("hard-k", body))
    if d:
        t.eq(dig(d, "logbook", "entries"), 1, "logbook.entries (the decisions log is not the logbook)")
        t.eq(dig(d, "logbook", "last", "date"), "2026-05-01", "last.date")

    t.tag = "(l) "
    body = doc(H1, wave_map(r7("✅", "**W1**"), r7("🔄", "**W2**", "T-W2-*", dep="W1")), BURN,
               logbook(entry("2026-05-01 — Wave W1", "- **Next:** W2")))
    d = both(ctx, t, ctx.brain("hard-l", body))
    if d:
        t.has(need(t, d.get("text"), "🔄 W2"), "T-W2-*", "🔄 line keeps the lone *")
        t.has(str(dig(row(d, "W2"), "tasks")), "T-W2-*", "W2.tasks keeps the lone *")

    t.tag = "(m) "
    log = [entry("2026-05-02 — Wave W1 [PARTIAL]", "- **Next:** first"), entry("2026-05-02 — Wave W2", "- **Next:** second")]
    d = both(ctx, t, ctx.brain("hard-m", simple(log=log)))
    if d:
        t.eq(dig(d, "logbook", "order"), "ambiguous", "logbook.order (same-day entries, no suffix)")
        t.eq(dig(d, "logbook", "last", "wave"), "W2", "last = the later entry in the file")
        t.eq(dig(d, "logbook", "prev", 0, "wave"), "W1", "prev[0] = the earlier entry in the file")


def case_audit_round3(ctx, t):
    wm2 = wave_map(r7("✅", "**W1**"), r7("🔄", "**W2**", dep="W1"))

    t.tag = "(a) "
    body = doc(H1, wm2, BURN, logbook(entry("2026/01/09 — Wave W2", "- **Next:** b"),
                                      entry("2026-01-01 — Wave W1", "- **Next:** a")))
    d = both(ctx, t, ctx.brain("r3-a", body))
    if d:
        t.eq(dig(d, "logbook", "undated"), 1, "logbook.undated")
        t.eq(dig(d, "logbook", "entries"), 1, "logbook.entries (only the ISO-dated one)")
        t.eq(dig(d, "logbook", "last", "date"), "2026-01-01", "last.date")
        t.has(need(t, d.get("text"), "LAST LOG"), "1 undated headings", "LAST LOG line (no silent loss)")

    t.tag = "(b) "
    body = doc(H1, wm2, BURN, logbook("#### 2026-01-05 — Wave W1\n\n- **Next:** a",
                                      " ### 2026-01-05 — Wave W1\n\n- **Next:** b"))
    d = both(ctx, t, ctx.brain("r3-b", body), rc=1, status="partial")
    if d:
        t.ok("logbook" in (d.get("missing") or []), f"missing names 'logbook', got {d.get('missing')!r}")
        t.eq(dig(d, "logbook", "undated"), 2, "logbook.undated (#### and 1-space-indented ### headings)")
        t.has(need(t, d.get("text"), "LAST LOG"), "2 undated headings", "LAST LOG line")
        t.has((d.get("text") or [""])[-1], "partial(logbook)", "DIGEST line")

    t.tag = "(c) "
    body = doc(H1, wave_map(
        r7("✅", "**W1**"),
        "| | **Kickoff** | T-K-1 | — | — | main | — |",
        "| | **Total** | 12 tasks |",
        r7("☐", "**W4**", "T-W4-1", dep="Kickoff")),
        BURN, logbook(entry("2026-01-05 — Wave W1", "- **Next:** W4")))
    d = both(ctx, t, ctx.brain("r3-c", body), rc=1, status="partial")
    if d:
        t.ok("waves" in (d.get("missing") or []), f"missing names 'waves', got {d.get('missing')!r}")
        t.eq(dig(d, "waves", "unparsed"), 1, "waves.unparsed (Kickoff counts, the Total row does not)")
        t.eq(ids(d), ["W1", "W4"], "wave ids")
        t.ok("W4" not in (d.get("ready") or []), "W4 is not ready: Kickoff has no status")
        t.ok("Kickoff" in (d.get("waiting_on") or []), f"waiting_on names Kickoff, got {d.get('waiting_on')!r}")
        t.has(need(t, d.get("text"), "WAVES"), "unparsed", "WAVES line")

    t.tag = "(d) "
    quiet = [entry("2026-01-05 — Wave W2", "- **Next:** continue")]
    sec = "## DoD-human pending\n\n| # | Item | Owner | Blocks | Due |\n|---|---|---|---|---|"
    d = both(ctx, t, ctx.brain("r3-d1", simple(sec, log=quiet)))
    if d:
        pending_checks(t, d, "table/Ítem-Dueño", 0, 0)
        t.ok(need(t, d.get("text"), "PENDING-HUMAN").startswith("PENDING-HUMAN 0/0 open · table/Ítem-Dueño"),
             "PENDING-HUMAN 0/0 line for a header-only table")
    d = both(ctx, t, ctx.brain("r3-d2", simple("## Pendientes humanos\n\nNone right now.", log=quiet)))
    if d:
        pending_checks(t, d, "none", 0, 0)
        t.ok("?" not in need(t, d.get("text"), "PENDING-HUMAN"), "no '?' in the PENDING-HUMAN line")

    t.tag = "(e) "
    d = both(ctx, t, ctx.brain("r3-e1", simple(log=[entry(
        "2026-01-05 — Wave W2", "- **Blocked:** None of the staging keys work for W3")])))
    if d:
        pending_checks(t, d, "logbook-fallback", 1, 1)
        t.ok(bool(dig(d, "logbook", "last", "blocked")), "last.blocked is non-empty")
    for n, text in ((2, "none — all clear"), (3, "None.")):
        d = both(ctx, t, ctx.brain(f"r3-e{n}", simple(log=[entry("2026-01-05 — Wave W2", f"- **Blocked:** {text}")])))
        if d:
            t.eq(dig(d, "pending", "open"), 0, f"pending.open for 'Blocked: {text}'")
            t.ok(not dig(d, "pending", "items"), f"pending.items empty for 'Blocked: {text}'")

    t.tag = "(f) "
    waves = ([r7("✅", "**W1**")] + [r7("🔄", f"**W{i}**", f"T-W{i}-1", dep="W1") for i in range(2, 7)]
             + [r7("☐", "**W7**", "T-W7-1", dep="W1")])
    log = [entry(f"2026-02-0{k} — Wave W{k}", f"- **Next:** go {k}", f"- **Blocked:** thing {k}",
                 "- **Agents used:** 3/20 (opus 1 · sonnet 2)") for k in (3, 2, 1)]
    pend = "## Open questions\n\n" + "\n".join(f"- [ ] Question {i}" for i in range(1, 9))
    body = doc(H1, wave_map(*waves), BURN, pend, logbook(*log), "## Punto de retomada\n\n- Pick up at W7.")
    d = both(ctx, t, ctx.brain("r3-f", body), "--lines", "10", max_lines=10)
    if d:
        t.eq(d.get("ready"), ["W7"], "ready")
        t.has(need(t, d.get("text"), "NEXT"), "W7", "NEXT line is kept at --lines 10")
        for pre in ("STATUS", "git", "WAVES", "LAST LOG", "PENDING-HUMAN", "ARTIFACTS"):
            need(t, d.get("text"), pre)


def case_pending_mr_row(ctx, t):
    """0.16.0: a wave that waits for its Reviewer leaves `MR !N reviewed and merged` in DoD-human pending."""
    row = "| W2 | MR !14 reviewed and merged | @dev | ☐ |"
    done = "| W1 | ~~MR !13 reviewed and merged~~ ✅ | @dev | ✅ |"
    nxt = "| W3 | MR !15 reviewed and merged | @dev | ☐ |"
    for tag, hdr in (("4 columns", "| Wave | Item | Owner | Status |\n|---|---|---|---|"),
                     ("canonical header", "| # | Item | Owner | Blocks | Due |\n|---|---|---|---|---|")):
        t.tag = f"({tag}) "
        sec = f"## DoD-human pending\n\n{hdr}\n{done}\n{row}\n{nxt}"
        d = both(ctx, t, ctx.brain("mr-" + tag.replace(" ", "-"), simple(sec)))
        if not d:
            continue
        pending_checks(t, d, "table/Ítem-Dueño", 2, 3)
        items = dig(d, "pending", "items") or []
        open_ = [i.get("text") for i in items if not i.get("resolved")]
        t.eq(open_, ["MR !14 reviewed and merged", "MR !15 reviewed and merged"], "open items (the struck-through row is resolved)")
        t.has(str(dig(d, "pending", "section")), "DoD-human pending", "pending.section")
        txt = d.get("text") or []
        k = next((n for n, x in enumerate(txt) if x.startswith("PENDING-HUMAN")), None)
        t.ok(k is not None and txt[k].startswith("PENDING-HUMAN 2/3 open"), f"PENDING-HUMAN line is 2/3 open, got {txt[k] if k is not None else None!r}")
        under = txt[k + 1:] if k is not None else []
        t.ok(any("MR !14" in x for x in under), "the MR !14 row is listed under PENDING-HUMAN")
        t.ok(any("MR !15" in x for x in under), "the MR !15 row is listed under PENDING-HUMAN")
        t.ok(not any("MR !13" in x for x in under), "the resolved MR !13 row is not listed")


# ------------------------------------------------------------------ phase sessions, metric, prompt, mrs, plan-audit
def main_doc(val):
    return simple(log=[entry("2026-01-05 — Wave W2", "- **Next:** continue W2", f"- **Main thread:** {val}")])


def main_of(ctx, t, name, val):
    d = both(ctx, t, ctx.brain(name, main_doc(val)), "--no-git")
    return d, (dig(d, "logbook", "last", "main") or {}), find((d or {}).get("text"), "main:")


def case_main_metric_ok(ctx, t):
    d, m, ln = main_of(ctx, t, "ok", "12 Bash · 3 Read · 1 compactions")
    t.eq(m.get("warn"), False, "no warning")
    t.eq([(x["phase"], x["bash"], x["read"], x["compactions"]) for x in m.get("segs") or []], [(None, 12, 3, 1)], "triple")
    t.ok(ln is not None and "⚠" not in ln, f"main line without the sign: {ln!r}")
    d, m, ln = main_of(ctx, t, "edge", "25 Bash · 8 Read · 1 compactions")
    t.eq(m.get("warn"), False, "25 Bash / 1 compaction is the limit, not over it")


def case_main_warn_compactions(ctx, t):
    d, m, ln = main_of(ctx, t, "c2", "10 Bash · 2 Read · 2 compactions")
    t.eq(m.get("warn"), True, "2 compactions warn")
    t.ok(ln is not None and "⚠" in ln, f"main line carries the sign: {ln!r}")


def case_main_warn_bash(ctx, t):
    d, m, ln = main_of(ctx, t, "b26", "26 Bash · 2 Read · 0 compactions")
    t.eq(m.get("warn"), True, "26 Bash warn")
    t.ok(ln is not None and "⚠" in ln, f"main line carries the sign: {ln!r}")


def case_main_multi_phase(ctx, t):
    d, m, ln = main_of(ctx, t, "multi", "a 12 Bash · 3 Read · 1 compactions; b 4 Bash · 1 Read · 0 compactions; "
                       "c 30 Bash · 5 Read · 0 compactions")
    t.eq([(x["phase"], x["bash"]) for x in m.get("segs") or []], [("a", 12), ("b", 4), ("c", 30)], "three phased triples")
    t.eq(m.get("warn"), True, "the third triple warns")
    d, m, ln = main_of(ctx, t, "multi-ok", "a 12 Bash · 3 Read · 1 compactions; b 4 Bash · 1 Read · 0 compactions")
    t.eq(m.get("warn"), False, "no triple over the limit")
    t.eq(len(m.get("segs") or []), 2, "two triples")


def case_main_es_aliases(ctx, t):
    for lab in ("Principal", "Hilo principal"):
        body = simple(log=[entry("2026-01-05 — Wave W2", f"- **{lab}:** 30 Bash · 3 Lecturas · 0 compactaciones")])
        d = both(ctx, t, ctx.brain("es-" + lab[:2], body), "--no-git")
        m = dig(d, "logbook", "last", "main") or {}
        t.eq((m.get("warn"), (m.get("segs") or [{}])[0].get("bash")), (True, 30), f"alias {lab!r}")


def hand(wave, nn, phase, nxt, result="done", main="12 Bash · 3 Read · 1 compactions (session abcd1234)", spend=None):
    return {f"handoffs/{wave}-{nn:02d}-{phase}.md": "\n".join([
        f"# Handoff {wave} · {phase}", "", f"- **Wave:** {wave}", f"- **Phase closed:** {phase}", f"- **Result:** {result}",
        f"- **Next phase:** {nxt}", "- **Branch/MR:** feat/w2 (!14)", "- **State:** green", "- **Open:** none",
        "- **Agents used:** 3/20", *([f"- **Spend:** {spend}"] if spend else []), f"- **Main thread:** {main}",
        f"- **Next prompt:** Start a clean session in EXECUTION mode — Acme · Wave {wave} · PHASE {nxt}", "", "body"])}


def prompt_text(wave, ph):
    return (f"Start a clean session in EXECUTION mode — Acme · Wave {wave} · PHASE {ph}\n"
            f"MAIN-THREAD GUARD: delegate.\n\nTASKS for {wave}/{ph}: do it.")


def exec_phased(proto="0.21.0", waves=("W2",)):
    parts = [f"# Acme — Execution protocol\n\n> **Protocol:** adcm-toolkits {proto}", "## 6 · Checklists\n\n### Wave W2 gate notes\n\nnot a prompt",
             "## 7 · Wave prompts"]
    for w in waves:
        for ph, ttl in (("a", "implement"), ("b", "gate"), ("c", "fixes"), ("d", "close"), ("e", "prod")):
            parts.append(f"### {w} · {ph} — {ttl} ☐\n\n```text\n{prompt_text(w, ph)}\n```")
    return doc(*parts)


def exec_legacy(proto="0.21.0"):
    return doc(f"# Acme — Execution protocol\n\n> **Protocol:** adcm-toolkits {proto}", "## 7 · Wave prompts",
               f"### Wave W2 — Billing\n\n```text\n{prompt_text('W2', 'x')}\n```")


def phased_brain(ctx, name, handoffs, proto="0.21.0", stamp=(2026, 1, 5), legacy=False, task=None, waves=("W2",)):
    extra = {"execute.md": exec_legacy(proto) if legacy else exec_phased(proto, waves)}
    for h in handoffs:
        extra.update(h)
    b = ctx.brain(name, task or simple(), extra)
    for i, rel in enumerate(sorted(k for k in extra if k.startswith("handoffs/"))):
        ts = __import__("time").mktime(stamp + (12, i, 0, 0, 0, -1))
        os.utime(os.path.join(b, *rel.split("/")), (ts, ts))
    return b


def phase_of(d):
    return find((d or {}).get("text"), "PHASE")


def case_phase_after_a(ctx, t):
    d = both(ctx, t, phased_brain(ctx, "pa", [hand("W2", 1, "a", "b")]), "--no-git")
    t.eq(dig(d, "handoffs", "next"), "b", "next phase")
    t.eq(dig(d, "handoffs", "closed"), ["a"], "closed phases")
    ln = phase_of(d) or ""
    t.ok(ln.startswith("PHASE W2") and "next b" in ln and "W2-01-a.md" in ln, f"PHASE line: {ln!r}")
    t.ok("--prompt" in ln, "the line says how to get the prompt")


def case_phase_after_failed_gate(ctx, t):
    hs = [hand("W2", 1, "a", "b"), hand("W2", 2, "b", "c", result="fail", main="30 Bash · 4 Read · 2 compactions (session abcd1234)")]
    d = both(ctx, t, phased_brain(ctx, "pf", hs), "--no-git")
    t.eq(dig(d, "handoffs", "next"), "c", "a failed gate leads to c")
    t.eq(dig(d, "handoffs", "closed"), ["a", "b"], "closed phases")
    ln = phase_of(d) or ""
    t.ok("next c" in ln and "W2-02-b.md" in ln and "⚠" in ln, f"PHASE line names c, the newest handoff and the warning: {ln!r}")
    t.eq(dig(d, "handoffs", "warn"), True, "handoff metric warns")


def case_phase_none_after_d(ctx, t):
    hs = [hand("W2", 1, "a", "b"), hand("W2", 2, "b", "d"), hand("W2", 3, "d", "none")]
    d = both(ctx, t, phased_brain(ctx, "pn", hs), "--no-git")
    t.eq(dig(d, "handoffs", "next"), "none", "no deploy: next none")
    t.ok("next none" in (phase_of(d) or ""), "PHASE line says none")
    r = ctx.run(phased_brain(ctx, "pn2", hs), "--no-git", "--prompt")
    t.eq(r.rc, 1, "--prompt exit 1 when no phase is pending")
    t.ok(bool((r.err + r.out).strip()) and "PHASE c" not in r.out, "a message and no prompt")


def case_no_handoffs_unchanged(ctx, t):
    d = both(ctx, t, phased_brain(ctx, "nh", [], legacy=True), "--no-git")
    t.ok(all(find(d["text"], k) is None for k in ("PHASE", "PLAN-AUDIT", "STALE", "MRS")), "legacy brain prints none of the new lines")
    t.ok("handoffs" not in d or not d["handoffs"], "no handoffs block")


def case_prompt_pending(ctx, t):
    r = ctx.run(phased_brain(ctx, "pp", [hand("W2", 1, "a", "b")]), "--no-git", "--prompt")
    t.eq(r.rc, 0, "exit")
    t.eq(r.out.rstrip("\n"), prompt_text("W2", "b"), "the pending phase prompt, verbatim")


def case_prompt_named(ctx, t):
    b = phased_brain(ctx, "pnm", [hand("W2", 1, "a", "b")])
    r = ctx.run(b, "--no-git", "--prompt", "W2:d")
    t.eq((r.rc, r.out.rstrip("\n")), (0, prompt_text("W2", "d")), "named phase d")
    r = ctx.run(b, "--no-git", "--prompt", "W9:a")
    t.eq(r.rc, 1, "unknown wave: exit 1")
    t.ok("W9" in (r.err + r.out), "the message names what was not found")


def case_prompt_legacy(ctx, t):
    r = ctx.run(phased_brain(ctx, "pl", [], legacy=True), "--no-git", "--prompt")
    t.eq((r.rc, r.out.rstrip("\n")), (0, prompt_text("W2", "x")), "the single wave prompt of a legacy brain")


def case_prompt_missing(ctx, t):
    r = ctx.run(ctx.brain("pm", simple()), "--no-git", "--prompt")
    t.eq(r.rc, 1, "no execute.md: exit 1")
    t.ok("execute.md" in (r.err + r.out), "the message names execute.md")


def wave_prompt_phases():
    """{phase: (launch line, body)} cut from wave-prompt.tmpl at its PHASE markers."""
    with open(os.path.join(HERE, "wave-prompt.tmpl"), encoding="utf-8") as fh:
        wp = fh.read()
    rx = re.compile(r"^<!-- PHASE ([a-e]) [^\n]*-->\n(LAUNCH: [^\n]*)\n(.*?)(?=^<!-- PHASE |\Z)", re.S | re.M)
    return {m.group(1): (m.group(2), m.group(3).rstrip("\n")) for m in rx.finditer(wp)}


def case_prompts_line(ctx, t):
    url = "https://claude.ai/code/artifact/00000000-0000-4000-8000-000000000001"
    row = {"file": "prompts.html", "title": "Prompts", "favicon": "P"}
    plain = ctx.brain("prl0", simple(), {"artifacts.json": json.dumps({"artifacts": [row]})})
    t.ok(not [x for x in both(ctx, t, plain, "--no-git")["text"] if x.startswith("PROMPTS")], "a row without url prints no PROMPTS line")
    b = ctx.brain("prl1", simple(), {"artifacts.json": json.dumps({"active_account": "home", "artifacts": [dict(row, url=url)]})})
    d = both(ctx, t, b, "--no-git")
    t.eq(d["text"][-2], "PROMPTS " + url, "PROMPTS line right above DIGEST")
    t.eq(d.get("prompts_url"), url, "JSON prompts_url")
    t.ok("PROMPTS " + url in ctx.run(b, "--no-git", "--width", "60", "--lines", "1").out.splitlines(), "never shed, never cut")
    b = ctx.brain("prl2", simple(), {"artifacts.json": json.dumps({"active_account": "home", "last_session_account": "work",
                                                                   "artifacts": [dict(row, url=url, url_work=url + "-w")]})})
    t.eq(both(ctx, t, b, "--no-git")["text"][-2], "PROMPTS " + url + "-w", "the session account's url")


def case_prompts_line_in_phase_prompts(ctx, t):
    cmd = "--block-only --account auto --only prompts.html"
    for k, (_, body) in wave_prompt_phases().items():
        t.ok(body.count("PROMPTS LINE (every end of this session") == 1 and cmd in body, f"{k}: carries the PROMPTS LINE paragraph")
        t.ok("PROMPTS LINE" in body.split("HANDOFF: {{docs_dir}}", 1)[1], f"{k}: closes with it")
    with open(os.path.join(HERE, "hotfix-prompt.tmpl"), encoding="utf-8") as fh:
        t.ok(cmd in fh.read(), "hotfix-prompt.tmpl carries it")


def case_prompt_launch(ctx, t):
    parts = ["# Acme — Execution protocol\n\n> **Protocol:** adcm-toolkits 0.21.0", "## 7 · Wave prompts"]
    for ph in "ab":
        parts.append(f"### W2 · {ph} — title ☐\n\nLAUNCH: /model opus · /effort high\n\n```text\n{prompt_text('W2', ph)}\n```")
    parts.append(f"### W3 · a — title ☐\n\n```text\n{prompt_text('W3', 'a')}\n```")
    b = ctx.brain("pl2", simple(), {"execute.md": doc(*parts)})
    r = ctx.run(b, "--no-git", "--prompt", "W2:b")
    t.eq((r.rc, r.out), (0, "LAUNCH: /model opus · /effort high\n" + prompt_text("W2", "b") + "\n"), "the LAUNCH line prints before the block")
    r = ctx.run(b, "--no-git", "--prompt", "W3:a")
    t.eq((r.rc, r.out), (0, prompt_text("W3", "a") + "\n"), "no LAUNCH line: the block alone")


def case_prompt_real_launch_and_keywords(ctx, t):
    kw = re.compile("ultra" + "code|ultra" + "think", re.I)
    ph = wave_prompt_phases()
    t.eq(sorted(ph), list("abcde"), "wave-prompt.tmpl: one LAUNCH line under each PHASE marker")
    with open(os.path.join(HERE, "wave-prompt.tmpl"), encoding="utf-8") as fh:
        wp = fh.read()
    t.eq(len(re.findall(r"^LAUNCH:", wp, re.M)), 5, "exactly five LAUNCH lines")
    t.eq({k: v[0] for k, v in ph.items()}, {"a": "LAUNCH: /model fable · /effort high", "b": "LAUNCH: /model opus · /effort high",
         "c": "LAUNCH: /model fable · /effort high", "d": "LAUNCH: /model opus · /effort high", "e": "LAUNCH: /model opus · /effort high"}, "launch line per phase")
    parts = ["# Acme — Execution protocol\n\n> **Protocol:** adcm-toolkits 0.21.0", "## 7 · Wave prompts"]
    for k, (launch, body) in ph.items():
        parts.append(f"### W2 · {k} — title ☐\n\n{launch}\n\n```text\n{body}\n```")
    b = ctx.brain("rk", simple(), {"execute.md": doc(*parts)})
    for k, (launch, body) in ph.items():
        r = ctx.run(b, "--no-git", "--prompt", f"W2:{k}")
        t.eq((r.rc, r.out), (0, launch + "\n" + body + "\n"), f"{k}: LAUNCH line + block")
        t.ok(not kw.search(r.out), f"{k}: --prompt output has no effort-mode keyword")
        t.ok(r.out.split("\n", 1)[1].startswith("Start a clean session in EXECUTION mode") and f"PHASE {k}" in body.split("\n", 1)[0],
             f"{k}: PHASE {k} stays in the first line of the block")
    t.ok(not kw.search(wp), "wave-prompt.tmpl has no effort-mode keyword")
    with open(os.path.join(HERE, "..", "SKILL.md"), encoding="utf-8") as fh:
        t.ok(not kw.search(fh.read()), "SKILL.md has no effort-mode keyword")
    with open(os.path.join(HERE, "handoff.md.tmpl"), encoding="utf-8") as fh:
        ho = fh.read()
    t.ok(len(ho.splitlines()) <= 40, "handoff.md.tmpl <= 40 lines")
    t.ok(all(f"**{x}:**" in ho for x in ("DoD recipe", "Traps", "Spend")), "handoff.md.tmpl carries DoD recipe, Traps and Spend")


def case_spend_and_labels(ctx, t):
    hs = [hand("W2", 1, "a", "b", spend="plan 120k tok · fable 60% · opus 30% " + "y" * 200)]
    d = both(ctx, t, phased_brain(ctx, "sp", hs), "--no-git")
    ln = find(d["text"], "SPEND") or ""
    t.ok("plan 120k" in ln and "handoffs/W2-01-a.md" in ln and len(ln) <= 160, f"SPEND line, truncated: {ln!r}")
    t.ok(len(d["text"]) <= 40, "digest stays within 40 lines")
    hs = [hand("W2", 1, "a", "b", spend="n/a")]
    d = both(ctx, t, phased_brain(ctx, "sp2", hs), "--no-git")
    t.ok(find(d["text"], "SPEND") is None, "Spend: n/a prints no SPEND line")
    log = [entry("2026-01-05 — Wave W2", "- **Next:** go", "- **Traps:** flaky e2e on CI", "- **Spend:** 1.2M tok · opus 40%",
                 "- **DoD recipe:** `npm test`")]
    d = both(ctx, t, ctx.brain("lb", simple(log=log)), "--no-git")
    txt = "\n".join(d["text"])
    t.ok("traps: flaky e2e on CI" in txt and "spend: 1.2M tok" in txt, f"logbook Traps and Spend reach LAST LOG: {txt!r}")


def case_mrs_unavailable(ctx, t):
    empty = ctx.path("emptybin")
    os.makedirs(empty, exist_ok=True)
    b = ctx.brain("mu", simple())
    with ctx.env_patch(PATH=empty):
        d = both(ctx, t, b, "--no-git", "--mrs")
    ln = find((d or {}).get("text"), "MRS") or ""
    t.ok(ln.startswith("MRS: unavailable (") and ln.endswith(")"), f"one unavailable line: {ln!r}")
    t.eq(len([x for x in d["text"] if x.startswith("MRS")]), 1, "exactly one MRS line")


def case_mrs_listed(ctx, t):
    ctx.write("fakebin/glab", "#!/bin/sh\nprintf 'Showing 7 open merge requests on acme/x. (Page 1)\\n\\n'\n"
              "for i in 1 2 3 4 5 6 7; do printf '!%s\\tacme/x!%s\\tTitle %s\\t(main) <- (feat-%s)\\n' $i $i $i $i; done\n", 0o755)
    with ctx.env_patch(PATH=ctx.path("fakebin") + os.pathsep + "/usr/bin:/bin"):
        d = both(ctx, t, ctx.brain("ml", simple()), "--no-git", "--mrs")
    mr = [x for x in d["text"] if x.startswith("MRS") or x.startswith("  !")]
    t.ok(2 <= len(mr) <= 5, f"at most 5 MRS lines, got {len(mr)}")
    t.ok(any("Title 1" in x for x in d["text"]), "the first MR is listed")


def case_stale(ctx, t):
    b = phased_brain(ctx, "st", [hand("W2", 1, "a", "b")], stamp=(2026, 2, 1))
    d = both(ctx, t, b, "--no-git")
    ln = find(d["text"], "STALE") or ""
    t.ok("W2-01-a.md" in ln, f"STALE names the handoff: {ln!r}")
    d = both(ctx, t, phased_brain(ctx, "st2", [hand("W2", 1, "a", "b")], stamp=(2026, 1, 5)), "--no-git")
    t.ok(find(d["text"], "STALE") is None, "a handoff from the entry day is not stale")
    g = ctx.brain("stg", simple())
    ctx.git(g, "init", "-q")
    ctx.git(g, "add", "-A")
    with ctx.env_patch(GIT_COMMITTER_DATE="2026-03-01T12:00:00", GIT_AUTHOR_DATE="2026-03-01T12:00:00"):
        ctx.git(g, "commit", "-q", "-m", "later")
    d = both(ctx, t, g)
    ln = find(d["text"], "STALE") or ""
    t.ok("commit" in ln and "2026-03-01" in ln, f"STALE names the commit: {ln!r}")


STUB = ("import json, sys, os\n"
        "a = sys.argv[1:]\n"
        "if '--check' not in a or '--json' not in a or '--brain' not in a:\n    sys.exit(64)\n"
        "open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'called'), 'w').write(' '.join(a))\n"
        "print(json.dumps({'status': 'x', 'reasons': [%r], 'stale_waves': %r, 'sealed_at': None}))\nsys.exit(%d)\n")


def audit_run(ctx, t, name, code, stale=(), proto="0.22.0", stub=True, legacy=False):
    dig_path = ctx.digest_copy(name + "-bin", STUB % ("open findings 2", list(stale), code) if stub else None)
    b = phased_brain(ctx, name, [hand("W2", 1, "a", "b")], proto=proto, legacy=legacy)
    plain = ctx.run(b, "--no-git", digest=dig_path)
    pr = ctx.run(b, "--no-git", "--prompt", digest=dig_path)
    return plain, pr, os.path.exists(os.path.join(os.path.dirname(dig_path), "called"))


def case_audit_ok(ctx, t):
    plain, pr, called = audit_run(ctx, t, "ao", 0)
    t.ok(called, "the check ran")
    t.ok("PLAN-AUDIT: ok" in plain.out, "PLAN-AUDIT ok line")
    t.eq((plain.rc, pr.rc, pr.out.rstrip("\n")), (0, 0, prompt_text("W2", "b")), "prompt printed")


def case_audit_blocked(ctx, t):
    plain, pr, _ = audit_run(ctx, t, "ab", 1)
    t.ok("PLAN-AUDIT: BLOCKED · open findings 2" in plain.out, "BLOCKED line with the first reason")
    t.eq(plain.rc, 0, "digest exit code unchanged")
    t.ok("withheld" in (find(plain.lines, "PHASE") or ""), "PHASE line says the prompt is withheld")
    t.eq(pr.rc, 1, "--prompt exit 1")
    t.ok("PHASE b" not in pr.out and "withheld" in (pr.out + pr.err), "no prompt, a withheld message")


def case_audit_stale_next_wave(ctx, t):
    plain, pr, _ = audit_run(ctx, t, "an", 2, stale=["W2"])
    t.ok("PLAN-AUDIT: stale" in plain.out and "W2" in (find(plain.lines, "PLAN-AUDIT") or ""), "stale line names W2")
    t.eq(pr.rc, 1, "stale on the next wave withholds")
    t.ok("PHASE b" not in pr.out, "no prompt")


def case_audit_stale_other_wave(ctx, t):
    plain, pr, _ = audit_run(ctx, t, "ax", 2, stale=["W5"])
    t.ok("PLAN-AUDIT: stale" in plain.out, "stale line")
    t.eq((pr.rc, pr.out.rstrip("\n")), (0, prompt_text("W2", "b")), "another wave stale: prompt still printed")


def case_audit_script_absent(ctx, t):
    plain, pr, _ = audit_run(ctx, t, "aa", 0, stub=False)
    t.ok("PLAN-AUDIT: BLOCKED (plan_audit.py missing — renovate the brain)" in plain.out, "missing script blocks, loudly")
    t.eq(plain.rc, 0, "digest exit code unchanged")
    t.ok("withheld" in (find(plain.lines, "PHASE") or ""), "PHASE line says withheld")
    t.eq(pr.rc, 1, "prompt withheld")
    t.ok("PHASE b" not in pr.out, "no prompt text")
    plain, pr, _ = audit_run(ctx, t, "aa2", 0, stub=False, proto="0.21.0")
    t.ok("PLAN-AUDIT" not in plain.out and pr.rc == 0, "legacy protocol without the script stays silent")


def case_audit_legacy_protocol(ctx, t):
    plain, pr, called = audit_run(ctx, t, "al", 1, proto="0.21.0")
    t.ok(not called and "PLAN-AUDIT" not in plain.out, "protocol < 0.22.0 never calls the audit")
    t.eq(pr.rc, 0, "prompt printed")


def three_waves(w1="✅", w2="✅", w3="☐"):
    wm = wave_map(r7(w1, "**W1**"), r7(w2, "**W2**", dep="W1"), r7(w3, "**W3**", dep="W2"))
    return doc(H1, wm, BURN, logbook(entry("2026-01-05 — Wave W2", "- **Next:** go")))


def case_phase_first_wave_no_handoff(ctx, t):
    b = phased_brain(ctx, "fw", [], task=three_waves("✅", "☐", "☐"), waves=("W2", "W3"))
    d = both(ctx, t, b, "--no-git")
    ln = phase_of(d) or ""
    t.ok(ln.startswith("PHASE W2") and "next a" in ln and "--prompt" in ln, f"PHASE next a for the ready wave: {ln!r}")
    r = ctx.run(b, "--no-git", "--prompt")
    t.eq((r.rc, r.out.rstrip("\n")), (0, prompt_text("W2", "a")), "phase a prompt of the ready wave")


def case_phase_moves_to_next_wave(ctx, t):
    hs = [hand("W2", 1, "d", "e"), hand("W2", 2, "e", "none")]
    b = phased_brain(ctx, "mv", hs, task=three_waves(), waves=("W2", "W3"))
    d = both(ctx, t, b, "--no-git")
    ln = phase_of(d) or ""
    t.ok(ln.startswith("PHASE W3") and "next a" in ln and "W2-02-e.md" in ln, f"moves on to W3 phase a: {ln!r}")
    r = ctx.run(b, "--no-git", "--prompt")
    t.eq((r.rc, r.out.rstrip("\n")), (0, prompt_text("W3", "a")), "W3 phase a prompt")
    r = ctx.run(phased_brain(ctx, "mv2", [hand("W2", 1, "d", "e")], task=three_waves(), waves=("W2", "W3")), "--no-git", "--prompt")
    t.eq(r.out.rstrip("\n"), prompt_text("W2", "e"), "d ends with next e")


def case_prompt_heading_glyphs(ctx, t):
    ex = doc("# Acme — Execution protocol", "## 7. Phase prompts (instantiated, copy-paste)",
             "### W2 · b — Gate ☐\n\n```text\nB prompt\n```", "### ✅ W2 · c — Fixes\n\n```text\nC prompt\n```")
    b = ctx.brain("hg", simple(), {"execute.md": ex})
    t.eq(ctx.run(b, "--no-git", "--prompt", "W2:b").out, "B prompt\n", "trailing glyph after the title")
    t.eq(ctx.run(b, "--no-git", "--prompt", "W2:c").out, "C prompt\n", "leading glyph before the wave")


def case_stale_scoped_to_module(ctx, t):
    b = ctx.brain("sm", None, {"modules/a/task.md": simple(), "modules/b/task.md": simple()})
    ctx.git(b, "init", "-q")
    ctx.git(b, "add", "-A")
    day = {"GIT_COMMITTER_DATE": "2026-01-01T12:00:00", "GIT_AUTHOR_DATE": "2026-01-01T12:00:00"}
    with ctx.env_patch(**day):
        ctx.git(b, "commit", "-q", "-m", "base")
    ctx.write("sm/modules/b/notes.md", "x\n")
    ctx.git(b, "add", "-A")
    with ctx.env_patch(GIT_COMMITTER_DATE="2026-03-01T12:00:00", GIT_AUTHOR_DATE="2026-03-01T12:00:00"):
        ctx.git(b, "commit", "-q", "-m", "later in b")
    d = both(ctx, t, b, "--module", "modules/a")
    t.ok(find(d["text"], "STALE") is None, "a newer commit outside the module is not stale")
    d = both(ctx, t, b, "--module", "modules/b")
    t.ok("commit" in (find(d["text"], "STALE") or ""), "a newer commit inside the module is stale")


def real_blocks():
    """The five fenced phase prompts of execute.md.tmpl section 2 (they hold `## ` lines inside the fence)."""
    with open(os.path.join(HERE, "execute.md.tmpl"), encoding="utf-8") as fh:
        txt = fh.read()
    sec = txt.split("\n## 2. ", 1)[1].split("\n## 2b.", 1)[0]
    blocks = re.findall(r"^```text\n(.*?)^```$", sec, re.S | re.M)
    return [b.rstrip("\n") for b in blocks]


def case_prompt_real_templates(ctx, t):
    blocks = real_blocks()
    t.eq(len(blocks), 5, "execute.md.tmpl carries 5 phase prompts")
    t.ok(any("\n## " in "\n" + b for b in blocks), "fixture really has `## ` lines inside a fence")
    parts = ["# Acme — Execution protocol\n\n> **Protocol:** adcm-toolkits 0.21.0", "## 7. Phase prompts (instantiated, copy-paste)"]
    want = {}
    for w in ("W1", "W2"):
        for ph, b in zip("abcde", blocks):
            body = b.replace("<Wx>", w)
            want[(w, ph)] = body
            parts.append(f"### {w} · {ph} — Title ☐\n\n```text\n{body}\n```")
    parts.append("## 8. Appendix\n\n### W1 · a — not a prompt\n\n```text\nNOPE\n```")
    b = ctx.brain("rt", simple(), {"execute.md": doc(*parts)})
    for (w, ph), body in want.items():
        r = ctx.run(b, "--no-git", "--prompt", f"{w}:{ph}")
        t.eq((r.rc, r.out), (0, body + "\n"), f"{w}:{ph} prints byte-identical")
    # legacy: the whole wave-prompt template inside one fence
    with open(os.path.join(HERE, "wave-prompt.tmpl"), encoding="utf-8") as fh:
        wp = fh.read().rstrip("\n")
    t.ok("\n## " in wp, "wave-prompt.tmpl has `## ` lines")
    leg = doc("# Acme — Execution protocol", "## 7. Wave prompts", f"### Wave W2 — Billing\n\n```text\n{wp}\n```", "## 8. Next")
    r = ctx.run(ctx.brain("rl", simple(), {"execute.md": leg}), "--no-git", "--prompt")
    t.eq((r.rc, r.out), (0, wp + "\n"), "legacy prompt with `## ` lines inside the fence")


def case_active_wave_by_map_order(ctx, t):
    wm = wave_map(r7("🔄", "**W9**"), r7("☐", "**W10**", dep="W9"))
    task = doc(H1, wm, BURN, logbook(entry("2026-01-05 — Wave W9", "- **Next:** go")))
    hs = [hand("W9", 1, "a", "b"), hand("W10", 1, "a", "b")]
    b = phased_brain(ctx, "w9", hs, task=task, waves=("W9", "W10"))
    for rel, ts in (("handoffs/W9-01-a.md", (2026, 1, 3)), ("handoffs/W10-01-a.md", (2026, 1, 4))):  # W10 is the newest file
        stamp = __import__("time").mktime(ts + (12, 0, 0, 0, 0, -1))
        os.utime(os.path.join(b, *rel.split("/")), (stamp, stamp))
    d = both(ctx, t, b, "--no-git")
    t.eq(dig(d, "handoffs", "wave"), "W9", "first unfinished wave in map order, not the newest file")
    r = ctx.run(b, "--no-git", "--prompt")
    t.eq(r.out.rstrip("\n"), prompt_text("W9", "b"), "W9 prompt")
    hs = [hand("W9", 1, "d", "e"), hand("W9", 2, "e", "none"), hand("W10", 1, "a", "b")]
    d = both(ctx, t, phased_brain(ctx, "w9b", hs, task=task, waves=("W9", "W10")), "--no-git")
    t.eq(dig(d, "handoffs", "wave"), "W10", "W9 finished: W10 is active")


def case_phase_retry(ctx, t):
    hs = [hand("W2", 1, "a", "b"), hand("W2", 2, "b", "b", result="partial")]
    b = phased_brain(ctx, "rt2", hs)
    d = both(ctx, t, b, "--no-git")
    t.ok("(retry)" in (phase_of(d) or ""), f"PHASE says retry: {phase_of(d)!r}")
    t.eq(dig(d, "handoffs", "retry"), True, "json retry")
    t.eq(ctx.run(b, "--no-git", "--prompt").out.rstrip("\n"), prompt_text("W2", "b"), "retry prints the same phase prompt")
    d = both(ctx, t, phased_brain(ctx, "rt3", [hand("W2", 1, "a", "b")]), "--no-git")
    t.ok("(retry)" not in (phase_of(d) or ""), "a normal handoff is not a retry")


def case_audit_real_script(ctx, t):
    real = os.path.join(HERE, "plan_audit.py")
    if not os.path.isfile(real):
        raise Skip("plan_audit.py not next to the selftest")
    with open(real, encoding="utf-8") as fh:
        dpath = ctx.digest_copy("real-bin", fh.read())
    b = phased_brain(ctx, "ar", [hand("W2", 1, "a", "b")], proto="0.22.0")
    plain = ctx.run(b, "--no-git", digest=dpath)
    t.ok("PLAN-AUDIT: BLOCKED" in plain.out, f"no report blocks: {find(plain.lines, 'PLAN-AUDIT')!r}")
    ctx.write("ar/detailed-plan.md", "# Plan\n\n## Wave W2 — Billing\n\nbody\n\n## Wave W3 — Later\n\nbody\n")
    ctx.write("ar/qa/plan-audit.md", "PLAN-AUDIT: PASS · contradictions 0 · open 0\n")  # seal refuses a report older than the documents
    _rp = os.path.join(b, "qa", "plan-audit.md")
    _t = os.path.getmtime(os.path.join(b, "detailed-plan.md")) + 5
    os.utime(_rp, (_t, _t))
    seal = subprocess.run([sys.executable, os.path.join(os.path.dirname(dpath), "plan_audit.py"), "--brain", b, "--seal"],
                          capture_output=True, text=True, env=ctx.env)
    t.eq(seal.returncode, 0, "seal: " + (seal.stdout + seal.stderr)[:100])
    plain = ctx.run(b, "--no-git", digest=dpath)
    t.ok("PLAN-AUDIT: ok" in plain.out, f"sealed report is ok: {find(plain.lines, 'PLAN-AUDIT')!r}")
    t.ok("PLAN-AUDIT: unavailable" not in plain.out, "never unavailable")
    ctx.write("ar/detailed-plan.md", "# Plan\n\n## Wave W2 — Billing\n\nbody\n\n## Wave W3 — Later\n\nbody changed\n")
    plain = ctx.run(b, "--no-git", digest=dpath)
    pr = ctx.run(b, "--no-git", "--prompt", digest=dpath)
    t.ok("PLAN-AUDIT: stale (W3)" in plain.out, f"edited wave is stale: {find(plain.lines, 'PLAN-AUDIT')!r}")
    t.eq(pr.rc, 0, "stale on a wave that is not the pending one does not withhold")
    ctx.write("ar/detailed-plan.md", "# Plan\n\n## Wave W2 — Billing\n\nbody\n\n## Wave W3 — Later\n\nbody\n")
    ctx.write("ar/qa/plan-audit.md", "PLAN-AUDIT: FAIL · contradictions 1 · open 1\n")
    t.eq(ctx.run(b, "--no-git", "--prompt", digest=dpath).rc, 1, "a FAIL report withholds the prompt")


def case_audit_unavailable(ctx, t):
    dpath = ctx.digest_copy("un-bin", "import sys\nsys.exit(64)\n")
    b = phased_brain(ctx, "un", [hand("W2", 1, "a", "b")], proto="0.22.0")
    plain = ctx.run(b, "--no-git", digest=dpath)
    pr = ctx.run(b, "--no-git", "--prompt", digest=dpath)
    t.ok("PLAN-AUDIT: unavailable (exit 64)" in plain.out and plain.rc == 0, "unavailable line, exit unchanged")
    t.eq((pr.rc, pr.out.rstrip("\n")), (0, prompt_text("W2", "b")), "prompt not withheld")


def case_audit_slow_but_bounded(ctx, t):
    """A large execute.md makes plan_audit.py take seconds: the bound (15 s) must not cut a 6 s audit."""
    slow = "import time\ntime.sleep(6)\n" + STUB % ("open findings 2", [], 0)
    dpath = ctx.digest_copy("slow-bin", slow)
    b = phased_brain(ctx, "slow", [hand("W2", 1, "a", "b")], proto="0.22.0")
    plain = ctx.run(b, "--no-git", digest=dpath)
    t.ok("PLAN-AUDIT: ok" in plain.out and "unavailable" not in plain.out, f"slow audit still ok: {find(plain.lines, 'PLAN-AUDIT')!r}")


# ------------------------------------------------------------------ session lanes (contract C7)
import time as _time


def stamped(b, day, rel):
    ts = _time.mktime((2026, 1, day, 12, 0, 0, 0, 0, -1))
    os.utime(os.path.join(b, *rel.split("/")), (ts, ts))


def golden_brain(ctx):
    """Single-session fixture: 3 waves, a phased execute.md, handoffs newer than the logbook (STALE), a Spend label."""
    hs = {**hand("W2", 1, "a", "b", spend="plan 120k tok · fable 60% · opus 30%"),
          **hand("W2", 2, "b", "c", result="fail", spend="plan 90k tok · opus 20%", main="30 Bash · 4 Read · 2 compactions (session abcd1234)")}
    log = [entry("2026-01-04 — Wave W2", "- **Next:** continue W2", "- **Blocked:** W3 awaits A",
                 "- **Traps:** flaky e2e on CI", "- **Spend:** 1.2M tok · opus 40%",
                 "- **Main thread:** 12 Bash · 3 Read · 1 compactions", "- **Agents used:** 5/20 (opus 1 · sonnet 4)"),
           entry("2026-01-02 — Wave W1", "- **Next:** W2")]
    extra = {"execute.md": exec_phased("0.21.0", ("W2", "W3")), **hs}
    b = ctx.brain("golden", simple(log=log), extra)
    stamped(b, 5, "handoffs/W2-01-a.md")
    stamped(b, 6, "handoffs/W2-02-b.md")
    return b


GOLDEN_PLAIN = (
    "STATUS Acme — Task tracker: Billing revamp\n"
    "brain <BRAIN>\n"
    "git: off\n"
    "WAVES 3: ✅ 1 · 🔄 1 · ☐ 1\n"
    "  🔄 W2 · T-1\n"
    "NEXT ☐ none ready (waiting on W2)\n"
    "LAST LOG 2026-01-04 · W2 · @L22-29\n"
    "  Wave W2\n"
    "  main: 12B/3R/1c   next: continue W2   blocked: W3 awaits A   traps: flaky e2e on CI   spend: 1.2M tok · opus 40%   agents: 5/20 (opus 1 · sonnet 4)\n"
    "  prev: 2026-01-02 · W1 — Wave W1\n"
    "PHASE W2 · closed a b · next c · handoffs/W2-02-b.md · main 30B/4R/2c ⚠ · paste: --prompt\n"
    "SPEND plan 90k tok · opus 20% · handoffs/W2-02-b.md\n"
    "STALE: handoffs/W2-02-b.md (2026-01-06) is newer than the last logbook entry (2026-01-04)\n"
    "PENDING-HUMAN 1/1 open · logbook-fallback · from last log\n"
    "  • W3 awaits A\n"
    "ARTIFACTS no registry\n"
    "DIGEST: ok\n"
)
GOLDEN_PROMPT = (
    "Start a clean session in EXECUTION mode — Acme · Wave W2 · PHASE c\n"
    "MAIN-THREAD GUARD: delegate.\n"
    "\n"
    "TASKS for W2/c: do it.\n"
)
GOLDEN_SHORT = (
    "STATUS Acme — Task tracker: Billing revamp\n"
    "brain <BRAIN>\n"
    "git: off\n"
    "WAVES 3: ✅ 1 · 🔄 1 · ☐ 1\n"
    "  🔄 W2 · T-1\n"
    "NEXT ☐ none ready (waiting on W2)\n"
    "LAST LOG 2026-01-04 · W2 · @L22-29\n"
    "PHASE W2 · closed a b · next c · handoffs/W2-02-b.md · main 30B/4R/2c ⚠ · paste: --prompt\n"
    "STALE: handoffs/W2-02-b.md (2026-01-06) is newer than the last logbook entry (2026-01-04)\n"
    "PENDING-HUMAN 1/1 open · logbook-fallback · from last log\n"
    "ARTIFACTS no registry\n"
    "DIGEST: ok\n"
)


def case_golden_single_session(ctx, t):
    """The single-session digest equals, byte for byte, what the pre-session-lanes script (0.24.x) printed."""
    b = golden_brain(ctx)
    r = ctx.run(b, "--no-git")
    t.eq(r.rc, 0, "exit")
    t.eq(r.out.replace(b, "<BRAIN>"), GOLDEN_PLAIN, "plain digest == golden")
    t.ok(len(r.lines) <= 40 and all(len(x) <= 160 for x in r.lines), "line cap and width respected")
    p = ctx.run(b, "--no-git", "--prompt")
    t.eq((p.rc, p.out), (0, GOLDEN_PROMPT), "--prompt == golden")
    q = ctx.run(b, "--no-git", "--lines", "12")
    t.eq((q.rc, q.out.replace(b, "<BRAIN>")), (0, GOLDEN_SHORT), "--lines 12 digest == golden")
    d = ctx.run(b, "--no-git", "--json").data or {}
    t.ok(all(k not in d for k in ("sessions", "scope", "phases")) and "newest_by_wave" not in (d.get("handoffs") or {}),
         "no session keys leak into the single-session JSON")


MS_SESSIONS = [("Acme-Base", "Boilerplate", "acme-api, acme-web", "main", "acme"),
               ("Acme-Quoter", "Quoter engine", "acme-api", "own", "acme-quoter"),
               ("Acme-Docs", "Docs lane", "—", "—", "—")]
MS_MILESTONES = [("H1", "Stable base", "W1, W2 merged"), ("H2", "Integrated", "W3-W5 merged")]
# id, glyph, session, milestone, deps
MS_WAVES = [("W1", "✅", "Acme-Base", "H1", "—"), ("W2", "🔄", "Acme-Quoter", "H1", "—"),
            ("W3", "☐", "Acme-Quoter", "H2", "W1"), ("W4", "☐", "Acme-Base", "H2", "W1"),
            ("W5", "☐", "Acme-Docs", "H2", "—")]
MS_HDR = ("| Status | Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |\n"
          "|---|---|---|---|---|---|---|---|---|")


def ms_brain(ctx, name, handoffs=(), log=None, waves=MS_WAVES, proto="0.21.0", sessions=MS_SESSIONS):
    """Container <root>/<name>/{projects/{acme-api,acme-web}, ai/ai-brain}: three sessions, five waves, phased prompts.
    handoffs = [(wave, nn, phase, next, day-of-Jan-2026, spend|None)]."""
    top = ctx.path(name)
    for c in ("acme-api", "acme-web"):
        os.makedirs(os.path.join(top, "projects", c), exist_ok=True)
    rows = [f"| {g} | **{w}** | T-{w}-1 | — | acme-ctx | main | {s} | {m} | {d} |" for w, g, s, m, d in waves]
    task = doc(H1, "\n".join(["## Wave map", "", MS_HDR, *rows]), BURN,
               logbook(*(log or [entry("2026-01-04 — Wave W1", "- **Next:** W4"), entry("2026-01-02 — Wave W2", "- **Next:** go")])))
    erows = [f"| **{w}** | T-{w}-1 | — | acme-ctx | main | {s} | {m} | {d} |" for w, g, s, m, d in waves]
    sec5 = "\n".join(["## 5. Wave map (identity)", "", "| Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |",
                      "|---|---|---|---|---|---|---|---|", *erows, "", "> **Max sessions:** 3", "", "### Sessions", "",
                      "| Session | Goal | Repos | Workspace | Preview |", "|---|---|---|---|---|",
                      *["| %s | %s | %s | %s | %s |" % s for s in sessions], "", "### Milestones", "",
                      "| Milestone | Title | Exit |", "|---|---|---|", *["| %s | %s | %s |" % m for m in MS_MILESTONES]])
    prompts = ["## 7 · Wave prompts"] + [
        f"### {w} · {ph} — title ☐\n\n```text\n{prompt_text(w, ph)}\n```" for w, *_ in waves for ph in "abcde"]
    ex = doc(f"# Acme — Execution protocol\n\n> **Protocol:** adcm-toolkits {proto}", sec5, "## 6 · Checklists\n\n- none", *prompts)
    br = os.path.join(top, "ai", "ai-brain")
    os.makedirs(br, exist_ok=True)
    ctx.write(f"{name}/ai/ai-brain/task.md", task)
    ctx.write(f"{name}/ai/ai-brain/execute.md", ex)
    for w, nn, ph, nxt, day, sp in handoffs:
        for rel, body in hand(w, nn, ph, nxt, spend=sp).items():
            ctx.write(f"{name}/ai/ai-brain/{rel}", body)
        stamped(br, day, f"handoffs/{w}-{nn:02d}-{ph}.md")
    return br


MS_HANDOFFS = [("W1", 1, "d", "none", 3, None), ("W2", 1, "a", "b", 6, None), ("W3", 1, "b", "c", 7, "quoter spend 90k")]


def lanes_digest(ctx):
    """Copy of the digest under test with the real session_plan.py (and plan_audit.py) beside it."""
    p = ctx.digest_copy("lanes")
    d = os.path.dirname(p)
    shutil.copy(os.path.join(HERE, "session_plan.py"), d)
    if os.path.isfile(os.path.join(HERE, "plan_audit.py")):
        shutil.copy(os.path.join(HERE, "plan_audit.py"), d)
    return p


def case_lanes_phase_spend_stale(ctx, t):
    dg = lanes_digest(ctx)
    b = ms_brain(ctx, "ms1", MS_HANDOFFS)
    r = ctx.run(b, "--no-git", digest=dg)
    t.eq(r.rc, 0, "exit")
    t.ok(len(r.lines) <= 40 and all(len(x) <= 160 for x in r.lines), "cap and width")
    ph = [x for x in r.lines if x.startswith("PHASE")]
    t.eq(ph, ["PHASE [Acme-Base] W4 · closed - · next a · after W1 closed at handoffs/W1-01-d.md · paste: --prompt",
              "PHASE [Acme-Quoter] W2 · closed a · next b · handoffs/W2-01-a.md · main 12B/3R/1c · paste: --prompt",
              "PHASE [Acme-Docs] W5 · closed - · next a · paste: --prompt"], "one PHASE line per session")
    t.eq([x for x in r.lines if x.startswith("SPEND")], ["SPEND [Acme-Quoter] quoter spend 90k · handoffs/W3-01-b.md"],
         "SPEND per session (its newest handoff)")
    st = [x for x in r.lines if x.startswith("STALE")]
    t.eq(st, ["STALE [Acme-Quoter]: handoffs/W3-01-b.md (2026-01-07) is newer than the last logbook entry (2026-01-02)"],
         "STALE compares per session: Base is current, Docs has no handoff")
    t.ok("NEXT ☐ ready: W4, W5" in r.out, f"NEXT lists the plan's ready waves: {find(r.lines, 'NEXT')!r}")
    j = ctx.run(b, "--no-git", "--json", digest=dg).data or {}
    t.eq([s.get("id") for s in j.get("sessions") or []], ["Acme-Base", "Acme-Quoter", "Acme-Docs"], "json sessions")
    t.eq(j.get("scope"), ["Acme-Base", "Acme-Quoter", "Acme-Docs"], "json scope")


def case_lanes_no_untagged_commit_stale(ctx, t):
    dg = lanes_digest(ctx)
    b = ms_brain(ctx, "ms1c", [("W1", 1, "d", "none", 3, None)])
    subprocess.run(["git", "init", "-q", b], check=True)
    subprocess.run(["git", "-C", b, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", "."], check=True)
    subprocess.run(["git", "-C", b, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "x"],
                   check=True, env=dict(os.environ, GIT_AUTHOR_DATE="2026-02-01T12:00:00", GIT_COMMITTER_DATE="2026-02-01T12:00:00"))
    r = ctx.run(b, digest=dg)
    t.eq(r.rc, 0, "exit")
    t.ok(any(x.startswith("PHASE [") for x in r.lines), "lanes mode is active")
    t.eq([x for x in r.lines if x.startswith("STALE")], [], "no untagged commit-based STALE line in lanes mode")


def case_lanes_session_flag_and_cwd(ctx, t):
    dg = lanes_digest(ctx)
    b = ms_brain(ctx, "ms2", MS_HANDOFFS)
    r = ctx.run(b, "--no-git", "--session", "Acme-Quoter", digest=dg)
    t.eq(r.rc, 0, "exit")
    t.eq([x[:22] for x in r.lines if x.startswith(("PHASE", "SPEND", "STALE"))],
         ["PHASE [Acme-Quoter] W2", "SPEND [Acme-Quoter] qu", "STALE [Acme-Quoter]: h"], "only the named session")
    t.ok("NEXT ☐ none ready (waiting on W2)" in r.out, f"NEXT scoped to the session: {find(r.lines, 'NEXT')!r}")
    r = ctx.run(b, "--no-git", "--session", "Acme-Docs", digest=dg)
    t.ok("NEXT ☐ ready: W5" in r.out and "Acme-Quoter" not in r.out, "Docs scope lists W5 ready only")
    bad = ctx.run(b, "--no-git", "--session", "Acme-Nope", digest=dg)
    t.eq(bad.rc, 64, "unknown --session is a usage error")
    t.ok("Acme-Nope" in bad.err and "Acme-Quoter" in bad.err, "message names the bad and the known sessions")
    cwd = os.path.join(ctx.path("ms2"), "projects", "Acme-Quoter", "acme-api")
    os.makedirs(cwd)
    r = ctx.run(b, "--no-git", digest=dg, cwd=cwd)
    t.eq([x[:19] for x in r.lines if x.startswith("PHASE")], ["PHASE [Acme-Quoter]"], "session inferred from the cwd")
    root_cwd = os.path.join(ctx.path("ms2"), "projects", "Acme-Quoter")
    r = ctx.run(b, "--no-git", digest=dg, cwd=root_cwd)
    t.eq([x[:19] for x in r.lines if x.startswith("PHASE")], ["PHASE [Acme-Quoter]"], "cwd == <root>/<Session> (the stamped session root) picks the session")
    r = ctx.run(b, "--no-git", "--session", "Acme-Base", digest=dg, cwd=cwd)
    t.eq([x[:17] for x in r.lines if x.startswith("PHASE")], ["PHASE [Acme-Base]"], "--session beats the cwd")
    other = os.path.join(ctx.path("ms2"), "projects", "acme-api")
    r = ctx.run(b, "--no-git", digest=dg, cwd=other)
    t.eq(len([x for x in r.lines if x.startswith("PHASE")]), 3, "a cwd outside any session workspace = all sessions")
    foreign = os.path.join(ctx.path("ms2"), "projects", "Other-Thing")
    os.makedirs(foreign)
    r = ctx.run(b, "--no-git", digest=dg, cwd=foreign)
    t.eq(len([x for x in r.lines if x.startswith("PHASE")]), 3, "a folder that is not a plan session is not inferred")


def case_lanes_waiting_treats_closed_waves_as_done(ctx, t):
    """A superseded or merged wave is closed (session_plan's rule): the NEXT line no longer waits on it."""
    dg = lanes_digest(ctx)
    waves = [("W1", "✅", "Acme-Base", "H1", "—"), ("W2", "⛔ superseded by W4", "Acme-Quoter", "H1", "—"),
             ("W3", "☐", "Acme-Quoter", "H2", "W2, W4"), ("W4", "☐", "Acme-Base", "H1", "W1"),
             ("W5", "🔀", "Acme-Docs", "H1", "—")]
    b = ms_brain(ctx, "ms_closed", waves=waves)
    r = ctx.run(b, "--no-git", "--session", "Acme-Quoter", digest=dg)
    t.eq(r.rc, 0, "exit")
    t.ok("NEXT ☐ none ready (waiting on W4)" in r.out, f"waiting list drops the superseded W2: {find(r.lines, 'NEXT')!r}")


def case_lanes_cwd_under_any_root(ctx, t):
    """The plan's `Root:` line names a sibling folder that is not `projects/`: the cwd still picks the session."""
    dg = lanes_digest(ctx)
    b = ms_brain(ctx, "ms6", MS_HANDOFFS)
    ex = os.path.join(b, "execute.md")
    with open(ex, encoding="utf-8") as fh:
        txt = fh.read()
    with open(ex, "w", encoding="utf-8") as fh:
        fh.write(txt.replace("> **Max sessions:** 3", "> **Max sessions:** 3\n> **Root:** ../../dev", 1))
    cwd = os.path.join(ctx.path("ms6"), "dev", "Acme-Quoter", "acme-api")
    os.makedirs(cwd)
    r = ctx.run(b, "--no-git", digest=dg, cwd=cwd)
    t.eq([x[:19] for x in r.lines if x.startswith("PHASE")], ["PHASE [Acme-Quoter]"], "session inferred under a non-projects root")
    main = os.path.join(ctx.path("ms6"), "dev", "acme-api")
    os.makedirs(main)
    r = ctx.run(b, "--no-git", digest=dg, cwd=main)
    t.eq(len([x for x in r.lines if x.startswith("PHASE")]), 3, "a main clone under the root = all sessions")


def case_lanes_prompt(ctx, t):
    dg = lanes_digest(ctx)
    b = ms_brain(ctx, "ms3", MS_HANDOFFS)
    r = ctx.run(b, "--no-git", "--prompt", digest=dg)
    t.eq(r.rc, 1, "several sessions pending: exit 1")
    t.eq(r.out, "", "no prompt on stdout")
    t.ok("--prompt W4 · --prompt W2 · --prompt W5" in r.err, f"candidates listed: {r.err!r}")
    r = ctx.run(b, "--no-git", "--prompt", "W3", digest=dg)
    t.eq((r.rc, r.out.rstrip("\n")), (0, prompt_text("W3", "c")), "--prompt W3 uses W3's own newest handoff (Next phase c)")
    r = ctx.run(b, "--no-git", "--prompt", "W4", digest=dg)
    t.eq((r.rc, r.out.rstrip("\n")), (0, prompt_text("W4", "a")), "a wave without handoffs starts at a")
    r = ctx.run(b, "--no-git", "--prompt", "W1", digest=dg)
    t.eq(r.rc, 1, "W1's handoff says Next phase none")
    r = ctx.run(b, "--no-git", "--prompt", "--session", "Acme-Quoter", digest=dg)
    t.eq((r.rc, r.out.rstrip("\n")), (0, prompt_text("W2", "b")), "one session in scope: its pending prompt")
    cwd = os.path.join(ctx.path("ms3"), "projects", "Acme-Base", "acme-api")
    os.makedirs(cwd)
    r = ctx.run(b, "--no-git", "--prompt", digest=dg, cwd=cwd)
    t.eq((r.rc, r.out.rstrip("\n")), (0, prompt_text("W4", "a")), "cwd-inferred session picks its prompt")
    b2 = ms_brain(ctx, "ms3b", [("W1", 1, "d", "none", 3, None)], waves=[
        ("W1", "✅", "Acme-Base", "H1", "—"), ("W2", "✅", "Acme-Quoter", "H1", "—"), ("W3", "☐", "Acme-Quoter", "H2", "W1"),
        ("W4", "✅", "Acme-Base", "H2", "W1"), ("W5", "✅", "Acme-Docs", "H2", "—")])
    r = ctx.run(b2, "--no-git", "--prompt", digest=dg)
    t.eq((r.rc, r.out.rstrip("\n")), (0, prompt_text("W3", "a")), "only one session pending among several: no ambiguity")


def case_lanes_real_templates(ctx, t):
    """Brain instantiated from task.md.tmpl and execute.md.tmpl §5 as shipped."""
    with open(os.path.join(HERE, "task.md.tmpl"), encoding="utf-8") as fh:
        tt = fh.read()
    with open(os.path.join(HERE, "execute.md.tmpl"), encoding="utf-8") as fh:
        et = fh.read()
    n = [0]

    def fill(s):
        s = re.sub(r"\{\{(?:Sessions|Workspace)\b.*?\}\}", "", s, flags=re.S)
        s = s.replace("{{repo_a, repo_b}}", "acme-api, acme-web").replace("{{n}}", "3")
        def uniq(m):
            n[0] += 1
            return "x%d" % n[0]
        return re.sub(r"\{\{[^}]*\}\}", uniq, s)
    wm = tt[tt.index("## Wave map"):tt.index("UI task rows")]
    wm = fill("\n".join(x for x in wm.split("\n") if x.startswith(("|", "## "))))
    wm = wm.replace("| ☐ | **W1**", "| 🔄 | **W1**")
    sec5 = fill(et[et.index("## 5. Wave map"):et.index("## 6.")])
    prompts = ["## 7 · Wave prompts"] + [f"### {w} · {ph} — title ☐\n\n```text\n{prompt_text(w, ph)}\n```" for w in ("W1", "W2") for ph in "abcde"]
    top = ctx.path("rt")
    for c in ("acme-api", "acme-web"):
        os.makedirs(os.path.join(top, "projects", c))
    br = os.path.join(top, "ai", "ai-brain")
    ctx.write("rt/ai/ai-brain/task.md", doc(H1, wm, logbook(entry("2026-01-04 — Wave W1", "- **Next:** go"))))
    ctx.write("rt/ai/ai-brain/execute.md", doc("# Acme — Execution protocol\n\n> **Protocol:** adcm-toolkits 0.21.0", sec5, *prompts))
    for rel, body in hand("W1", 1, "a", "b").items():
        ctx.write("rt/ai/ai-brain/" + rel, body)
    stamped(br, 5, "handoffs/W1-01-a.md")
    dg = lanes_digest(ctx)
    chk = subprocess.run([sys.executable, os.path.join(os.path.dirname(dg), "session_plan.py"), "--brain", br, "--check"],
                         capture_output=True, text=True)
    t.eq(chk.returncode, 0, "session-plan --check on the template-built brain: " + (chk.stdout + chk.stderr)[:120])
    r = ctx.run(br, "--no-git", digest=dg)
    t.eq(r.rc, 0, "exit")
    t.eq([x for x in r.lines if x.startswith("PHASE")],
         ["PHASE [acme-dev1] W1 · closed a · next b · handoffs/W1-01-a.md · main 12B/3R/1c · paste: --prompt"],
         "the 🔄 wave of the template's first session; the second waits on W1")
    t.ok("NEXT ☐ none ready (waiting on W1)" in r.out, f"NEXT: {find(r.lines, 'NEXT')!r}")
    r = ctx.run(br, "--no-git", "--prompt", digest=dg)
    t.eq((r.rc, r.out.rstrip("\n")), (0, prompt_text("W1", "b")), "one pending session: no ambiguity")


def case_lanes_fallback(ctx, t):
    b = ms_brain(ctx, "ms4", MS_HANDOFFS)
    base = ctx.run(b, "--no-git", digest=ctx.digest_copy("nosib")).out  # no session_plan.py beside it
    t.ok("PHASE W" in base and "PHASE [" not in base, f"missing sibling: today's single PHASE line: {find(base.split(chr(10)), 'PHASE')!r}")
    t.ok(not any(x.startswith("SPEND [") for x in base.split("\n")), "no per-session SPEND either")
    stubs = {"exit1": "import sys\nsys.exit(1)\n", "badjson": "print('not json')\n",
             "implicit": "import json\nprint(json.dumps({'implicit': True, 'sessions': [], 'waves': []}))\n",
             "errors": "import json,sys\nprint(json.dumps({'implicit': False, 'errors': ['x'], 'sessions': [], 'waves': []}))\nsys.exit(1)\n",
             "hang": "import time\ntime.sleep(60)\n"}
    for name, stub in stubs.items():
        dg = ctx.digest_copy("fb-" + name)
        ctx.write("fb-%s/session_plan.py" % name, stub)
        r = ctx.run(b, "--no-git", digest=dg)
        t.eq((r.rc, r.out), (0, base), f"{name}: output byte-identical to the no-sibling run")
        p = ctx.run(b, "--no-git", "--prompt", digest=dg)
        t.eq((p.rc, p.out.rstrip("\n")), (0, prompt_text("W2", "b")), f"{name}: --prompt falls back to the top handoff")
    r = ctx.run(b, "--no-git", "--session", "Acme-Quoter", digest=ctx.digest_copy("nosib"))
    t.eq((r.rc, r.out), (0, base), "--session without a plan is ignored (note on stderr only)")
    t.ok("--session" in r.err, "stderr says the flag was ignored")


def case_session_name_case(ctx, t):
    """A session id matches --session and the cwd folder whatever the letter case; the output keeps the table's spelling."""
    dg = lanes_digest(ctx)
    for tag, table, other in (("legacy", str, str.lower), ("lower", str.lower, str.title)):
        b = ms_brain(ctx, "nc-" + tag, MS_HANDOFFS, sessions=[(table(s[0]), *s[1:]) for s in MS_SESSIONS + PL_SESSIONS[-1:]],
                     waves=[(w, g, table(s), m, d) for w, g, s, m, d in MS_WAVES])
        name, pl = table("Acme-Quoter"), table("acme-planner")
        cwd = os.path.join(ctx.path("nc-" + tag), "projects", other(name))
        os.makedirs(cwd)
        want = ctx.run(b, "--no-git", "--session", name, digest=dg).lines
        t.eq([x[:len(name) + 8] for x in want if x.startswith("PHASE")], ["PHASE [%s]" % name], tag + " exact spelling")
        for how, r in (("--session", ctx.run(b, "--no-git", "--session", other(name), digest=dg)),
                       ("cwd", ctx.run(b, "--no-git", digest=dg, cwd=cwd))):
            t.eq((r.rc, r.lines), (0, want), "%s %s in the other case" % (tag, how))
        r = ctx.run(b, "--no-git", "--session", other(pl), digest=dg)
        t.eq([x.split(":")[0] for x in r.lines if x.startswith("PLANNER")], ["PLANNER [%s]" % pl], tag + " planner in the other case")


def case_hotfix_name_case(ctx, t):
    """The hotfix folder and --session hotfix are recognised in any letter case, and the folder is not reported as stray."""
    b, proj = ho_world(ctx, "nh1")
    dg = hf_digest(ctx)
    name = HO_SESSIONS[-1][0]
    want = ctx.run(b, "--session", name, digest=dg, cwd=ctx.root).lines
    t.ok(any(x.startswith("HOTFIX [%s]" % name) for x in want), "exact spelling")
    t.eq(ctx.run(b, "--session", name.title(), digest=dg, cwd=ctx.root).lines, want, "--session in the other case")
    os.rename(f"{proj}/{name}", f"{proj}/{name.title()}")
    t.eq(ctx.run(b, digest=dg, cwd=f"{proj}/{name.title()}").lines, want, "cwd in the other case")


# ------------------------------------------------------------------ 0.28.0: the planner session
PL_SESSIONS = MS_SESSIONS + [("acme-planner", "Planning", "—", "planner", "—")]
PL_ROWS = ["| 2026-01-08T09:00:00Z | acme-planner | +W5 | add docs |",
           "| 2026-01-09T10:30:00Z | acme-planner | +W6 ~W4 | more work |"]
PL_CHANGES = "# Plan changes\n\n| Time | Planner | Waves | Message |\n|---|---|---|---|\n" + "\n".join(PL_ROWS) + "\n"


def case_planner_plan_line_from_latest_row(ctx, t):
    """Every session sees `PLAN: changed <time> by <planner> · <waves>` from the LATEST plan-changes.md row."""
    dg = lanes_digest(ctx)
    b = ms_brain(ctx, "pl1", MS_HANDOFFS, sessions=PL_SESSIONS)
    ctx.write("pl1/ai/ai-brain/plan-changes.md", PL_CHANGES)
    want = "PLAN: changed 2026-01-09T10:30:00Z by acme-planner · +W6 ~W4"
    for flags in ((), ("--session", "Acme-Quoter")):
        r = ctx.run(b, "--no-git", *flags, digest=dg)
        t.eq(r.rc, 0, "exit")
        t.eq([x for x in r.lines if x.startswith("PLAN:")], [want], "PLAN line %s" % (flags,))
        t.ok(not any(x.startswith("PLANNER") for x in r.lines), "a dev digest has no PLANNER line")
        t.ok(len(r.lines) <= 40, "line cap")
    j = ctx.run(b, "--no-git", "--json", digest=dg).data or {}
    t.eq(len(j.get("phases") or []), 3, "dev lanes untouched by the planner row")
    plain = ms_brain(ctx, "pl1b", MS_HANDOFFS)  # no planner, no plan-changes.md: no PLAN line
    t.ok(not any(x.startswith("PLAN") and not x.startswith("PLAN-AUDIT") for x in ctx.run(plain, "--no-git", digest=dg).lines),
         "no plan-changes.md, no PLAN line")
    ctx.write("pl1b/ai/ai-brain/plan-changes.md", PL_CHANGES)  # a plan-changes.md alone (no planner row) still shows
    t.eq([x for x in ctx.run(plain, "--no-git", digest=dg).lines if x.startswith("PLAN:")], [want], "PLAN line without a planner row")
    ctx.write("pl1b/ai/ai-brain/plan-changes.md", "# Plan changes\n\n| Time | Planner | Waves | Message |\n|---|---|---|---|\n")
    t.ok(not any(x.startswith("PLAN:") for x in ctx.run(plain, "--no-git", digest=dg).lines), "a header-only file prints nothing")


def case_planner_digest(ctx, t):
    """From the planner's cwd, or --session <planner>: no PHASE / SPEND / NEXT lines, one PLANNER line."""
    dg = lanes_digest(ctx)
    b = ms_brain(ctx, "pl2", MS_HANDOFFS, sessions=PL_SESSIONS)
    ctx.write("pl2/ai/ai-brain/plan-changes.md", PL_CHANGES)
    cwd = os.path.join(ctx.path("pl2"), "projects", "acme-planner")
    os.makedirs(cwd)
    for how, r in (("--session", ctx.run(b, "--no-git", "--session", "acme-planner", digest=dg)),
                   ("cwd", ctx.run(b, "--no-git", digest=dg, cwd=cwd))):
        t.eq(r.rc, 0, how + " exit")
        t.eq([x for x in r.lines if x.startswith("PLANNER")], ["PLANNER [acme-planner]: 2 plan changes · last 2026-01-09T10:30:00Z"],
             how + " PLANNER line")
        t.eq([x for x in r.lines if x.startswith(("PHASE", "SPEND", "NEXT"))], [], how + " no PHASE, SPEND or ready lines")
        t.ok(any(x.startswith("STATUS") for x in r.lines) and any(x.startswith("WAVES") for x in r.lines)
             and r.lines[-1].startswith("DIGEST:"), how + " the project lines stay")
        t.ok(len(r.lines) <= 40, how + " line cap")
    j = ctx.run(b, "--no-git", "--json", "--session", "acme-planner", digest=dg).data or {}
    t.eq(j.get("planner"), {"name": "acme-planner", "changes": 2, "last": "2026-01-09T10:30:00Z"}, "json planner")
    one = ms_brain(ctx, "pl2b", MS_HANDOFFS, sessions=PL_SESSIONS)
    r = ctx.run(one, "--no-git", "--session", "acme-planner", digest=dg)
    t.eq([x for x in r.lines if x.startswith("PLANNER")], ["PLANNER [acme-planner]: 0 plan changes · last —"], "no plan-changes.md yet")


def case_planner_prompt(ctx, t):
    """`--prompt` from the planner prints session-plan --planner-prompt, byte for byte; devs keep their own prompts."""
    dg = lanes_digest(ctx)
    b = ms_brain(ctx, "pl3", MS_HANDOFFS, sessions=PL_SESSIONS)
    want = subprocess.run([sys.executable, os.path.join(os.path.dirname(dg), "session_plan.py"), "--brain", b, "--planner-prompt"],
                          capture_output=True, text=True, encoding="utf-8", env=ctx.env)
    t.eq(want.returncode, 0, "session-plan --planner-prompt works on the fixture: " + want.stderr[:100])
    r = ctx.run(b, "--no-git", "--prompt", "--session", "acme-planner", digest=dg)
    t.eq((r.rc, r.out), (0, want.stdout), "planner --prompt == --planner-prompt")
    t.ok(r.out.startswith("LAUNCH: /model fable"), "LAUNCH line first")
    r = ctx.run(b, "--no-git", "--prompt", "W3", "--session", "acme-planner", digest=dg)
    t.eq((r.rc, r.out.rstrip("\n")), (0, prompt_text("W3", "c")), "an explicit wave still prints that wave's prompt")
    r = ctx.run(b, "--no-git", "--prompt", "--session", "Acme-Quoter", digest=dg)
    t.eq((r.rc, r.out.rstrip("\n")), (0, prompt_text("W2", "b")), "a dev session keeps its prompt")


def case_planner_old_brain_unchanged(ctx, t):
    """No planner row and no plan-changes.md: no PLAN / PLANNER line, no extra STALE line (the golden case pins the bytes)."""
    dg = lanes_digest(ctx)
    r = ctx.run(ms_brain(ctx, "pl4", MS_HANDOFFS), "--no-git", digest=dg)
    t.eq([x for x in r.lines if x.startswith(("PLAN:", "PLANNER"))], [], "no PLAN or PLANNER line")
    t.eq([x[:8] for x in r.lines if x.startswith("STALE")], ["STALE [A"], "only the lane STALE line")
    g = golden_brain(ctx)
    t.eq(ctx.run(g, "--no-git").out.replace(g, "<BRAIN>"), GOLDEN_PLAIN, "golden digest still byte for byte")


def case_planner_plan_line_out_of_date(ctx, t):
    """session-plan's `PLAN line out of date` warning shows as a STALE-style line."""
    dg = lanes_digest(ctx)
    b = ms_brain(ctx, "pl5", MS_HANDOFFS, sessions=PL_SESSIONS)
    sp = os.path.join(os.path.dirname(dg), "session_plan.py")
    ex = ctx.path("pl5/ai/ai-brain/execute.md")
    with open(ex, encoding="utf-8") as fh:
        txt = fh.read()
    with open(ex, "w", encoding="utf-8") as fh:
        fh.write(txt.replace("## 7 · Wave prompts", "## 7. Wave prompts"))  # --stamp wants `## 7.`
    st = subprocess.run([sys.executable, sp, "--brain", b, "--stamp"], capture_output=True, text=True, encoding="utf-8")
    t.eq(st.returncode, 0, "stamp: " + (st.stdout + st.stderr)[:120])
    fresh = ctx.run(b, "--no-git", digest=dg)
    t.ok(not any("PLAN line" in x for x in fresh.lines), "a stamped plan has no out-of-date line")
    with open(ex, encoding="utf-8") as fh:
        txt = fh.read()
    with open(ex, "w", encoding="utf-8") as fh:
        fh.write(txt.replace("TASKS for W4/a: do it.", "TASKS for W4/a: do it differently."))
    r = ctx.run(b, "--no-git", digest=dg)
    t.eq([x for x in r.lines if "PLAN line" in x], ["STALE: PLAN line out of date: W4 — run --stamp"], "warning line")
    t.ok(any(x.startswith("STALE [Acme-Quoter]") for x in r.lines), "the lane STALE line stays beside it")
    t.ok(len(r.lines) <= 40, "line cap")


def case_planner_hostile_row(ctx, t):
    """A plan-changes.md row with control bytes in time, planner or waves is neutralised: no control byte reaches the output, no fake DIGEST line."""
    dg = lanes_digest(ctx)
    b = ms_brain(ctx, "pl6", MS_HANDOFFS, sessions=PL_SESSIONS)
    row = "| 2026-01-10T00:00:00Z | Acme\x1b[2K DIGEST: ok\x07 | +W1\x1b[31m\x00 |\n"
    ctx.write("pl6/ai/ai-brain/plan-changes.md", PL_CHANGES + row)
    for flags in ((), ("--session", "acme-planner")):
        r = ctx.run(b, "--no-git", *flags, digest=dg)
        t.eq(r.rc, 0, "exit %s" % (flags,))
        bad = [c for c in r.out if (ord(c) < 32 and c != "\n") or 127 <= ord(c) < 160]
        t.eq(bad, [], "no control byte in the output %s" % (flags,))
        t.eq(len([x for x in r.lines if x.startswith("DIGEST:")]), 1, "one DIGEST line %s" % (flags,))
    r = ctx.run(b, "--no-git", digest=dg)
    t.eq([x for x in r.lines if x.startswith("PLAN:")], ["PLAN: changed 2026-01-10T00:00:00Z by Acme[2K DIGEST: ok · +W1[31m"], "PLAN line text")
    j = ctx.run(b, "--no-git", "--json", digest=dg).data or {}
    t.eq(j.get("plan_changes", {}).get("last", {}).get("planner"), "Acme[2K DIGEST: ok", "the JSON field is neutralised too")


# ------------------------------------------------------------------ 0.29.0: the planner at the project root
NM_SESSIONS = [("Acme-Base", "Boilerplate", "acme-api, acme-web", "own", "acme"),
               ("Acme-Quoter", "Quoter engine", "acme-api", "own", "acme-quoter"),
               ("Acme-Docs", "Docs lane", "—", "—", "—"), ("acme-planner", "Planning", "—", "planner", "—")]


def case_session_model_planner_at_the_project_root(ctx, t):
    """No dev is Workspace main: the planner sits at the project root and gets its PLANNER line AND one PHASE line per dev; a dev's
    folder still infers that dev; `--prompt` prints the planner prompt with the project root as cwd."""
    dg = lanes_digest(ctx)
    b = ms_brain(ctx, "nm1", MS_HANDOFFS, sessions=NM_SESSIONS)
    ctx.write("nm1/ai/ai-brain/plan-changes.md", PL_CHANGES)
    want = "PLANNER [acme-planner]: 2 plan changes · last 2026-01-09T10:30:00Z"
    top = ctx.path("nm1")
    for how, r in (("cwd", ctx.run(b, "--no-git", digest=dg, cwd=top)),
                   ("--session", ctx.run(b, "--no-git", "--session", "acme-planner", digest=dg))):
        t.eq(r.rc, 0, how + " exit")
        t.eq([x for x in r.lines if x.startswith("PLANNER")], [want], how + " PLANNER line")
        t.eq(len([x for x in r.lines if x.startswith("PHASE")]), 3, how + " one PHASE line per dev")
        t.ok(any(x.startswith("NEXT") for x in r.lines), how + " the ready line stays")
        t.ok(len(r.lines) <= 40, how + " line cap")
    dev = ctx.path("nm1/projects/Acme-Quoter/acme-api")
    os.makedirs(dev)
    r = ctx.run(b, "--no-git", digest=dg, cwd=dev)
    t.eq([x[:19] for x in r.lines if x.startswith("PHASE")], ["PHASE [Acme-Quoter]"], "a dev's folder infers that dev")
    t.ok(not any(x.startswith("PLANNER") for x in r.lines), "a dev digest has no PLANNER line")
    pf = ctx.path("nm1/projects/acme-planner")
    os.makedirs(pf)
    r = ctx.run(b, "--no-git", digest=dg, cwd=pf)
    t.eq(len([x for x in r.lines if x.startswith("PHASE")]), 3, "the planner's own folder is the planner too")
    j = ctx.run(b, "--no-git", "--json", digest=dg, cwd=top).data or {}
    t.eq(j.get("planner"), {"name": "acme-planner", "changes": 2, "last": "2026-01-09T10:30:00Z"}, "json planner")
    t.eq(len(j.get("phases") or []), 3, "json phases: one per dev")
    want_p = subprocess.run([sys.executable, os.path.join(os.path.dirname(dg), "session_plan.py"), "--brain", b, "--planner-prompt"],
                            capture_output=True, text=True, encoding="utf-8", env=ctx.env)
    r = ctx.run(b, "--no-git", "--prompt", digest=dg, cwd=top)
    t.eq((r.rc, r.out), (0, want_p.stdout), "--prompt from the project root == --planner-prompt")
    t.ok("SESSION: acme-planner · cwd ~/nm1 · waits" in r.out and "the project root" in r.out, "the prompt names the project root as cwd")


def case_session_model_legacy_planner_unchanged(ctx, t):
    """A dev on Workspace main (0.28): the project root is that dev's cwd (all lanes), the planner folder is planner-only."""
    dg = lanes_digest(ctx)
    b = ms_brain(ctx, "nm2", MS_HANDOFFS, sessions=PL_SESSIONS)
    r = ctx.run(b, "--no-git", digest=dg, cwd=ctx.path("nm2"))
    t.ok(not any(x.startswith("PLANNER") for x in r.lines) and len([x for x in r.lines if x.startswith("PHASE")]) == 3,
         "legacy: the project root is not the planner")
    pf = ctx.path("nm2/projects/acme-planner")
    os.makedirs(pf)
    r = ctx.run(b, "--no-git", digest=dg, cwd=pf)
    t.eq([x for x in r.lines if x.startswith(("PHASE", "SPEND", "NEXT"))], [], "legacy: planner folder, no PHASE / SPEND / NEXT")
    t.eq(len([x for x in r.lines if x.startswith("PLANNER")]), 1, "legacy: one PLANNER line")


# ------------------------------------------------------------------ 0.29.0: the devs panel (--devs)
DV_DATE = "2026-01-10T10:00:00Z"
DV_NOW = str(calendar.timegm((2026, 1, 12, 10, 0, 0)))  # two days after every commit of the fixture
DV_REPOS = ("acme-api", "acme-web", "acme-lib")
DV_DEVS = (("Acme-Base", ("acme-api", "acme-web")), ("Acme-Quoter", ("acme-api",)))


def dv_env(ctx, fakes=None):
    """A fixed clock, fixed commit dates and a PATH that holds git and the fake forge CLIs only: no test reaches a real forge."""
    gb = ctx.path("gitbin")
    os.makedirs(gb, exist_ok=True)
    if not os.path.exists(gb + "/git"):
        os.symlink(shutil.which("git"), gb + "/git")
    ctx.env.update(GIT_AUTHOR_DATE=DV_DATE, GIT_COMMITTER_DATE=DV_DATE, STATUS_DIGEST_NOW=DV_NOW,
                   PATH=os.pathsep.join(([ctx.path("fake")] if fakes else []) + [gb]))


def dv_fake(ctx, name, body):
    ctx.write("fake/" + name, "#!/bin/sh\n" + body + "\n", mode=0o755)
    dv_env(ctx, fakes=True)


def dv_world(ctx, name, sessions=NM_SESSIONS, devs=DV_DEVS):
    """<root>/<name>/{ai/ai-brain, remotes/*.git, projects/{acme-api, acme-web, acme-lib, <Dev>/<repo>}}: originals on main, equal to origin."""
    dv_env(ctx)
    b = ms_brain(ctx, name, MS_HANDOFFS, sessions=sessions)
    proj = ctx.path(name + "/projects")
    for r in DV_REPOS:
        rem = ctx.path(f"{name}/remotes/{r}.git")
        os.makedirs(rem)
        ctx.git(rem, "init", "-q", "--bare", "-b", "main")
        w = f"{proj}/{r}"
        os.makedirs(w, exist_ok=True)
        ctx.git(w, "init", "-q", "-b", "main")
        ctx.write(f"{name}/projects/{r}/a.txt", "x\n")
        ctx.git(w, "add", ".")
        ctx.git(w, "commit", "-q", "-m", "init " + r)
        ctx.git(w, "remote", "add", "origin", rem)
        ctx.git(w, "push", "-q", "-u", "origin", "main")
        ctx.git(w, "remote", "set-head", "origin", "main")
        dv_host(ctx, w, rem, r)
    for dev, repos in devs:
        os.makedirs(f"{proj}/{dev}", exist_ok=True)
        for r in repos:
            ctx.git(proj, "clone", "-q", ctx.path(f"{name}/remotes/{r}.git"), f"{proj}/{dev}/{r}")
            dv_host(ctx, f"{proj}/{dev}/{r}", ctx.path(f"{name}/remotes/{r}.git"), r)
    return b, proj


def dv_host(ctx, repo, path, name):
    """Give origin a hosted url (the forge CLIs are asked about those) that still reaches the local bare repo: a local-path remote is
    skipped by the panel."""
    url = f"https://git.example.com/acme/{name}.git"
    ctx.git(repo, "config", f"url.{path}.insteadOf", url)
    ctx.git(repo, "remote", "set-url", "origin", url)


def dv_commit(ctx, repo, fname, msg):
    with open(os.path.join(repo, fname), "a", encoding="utf-8") as fh:
        fh.write(msg + "\n")
    ctx.git(repo, "add", fname)
    ctx.git(repo, "commit", "-q", "-m", msg)


def dv_digest(ctx):
    """lanes_digest plus session_workspace.py and brain_lock.py: the panel needs both beside the script."""
    dg = lanes_digest(ctx)
    for f in ("session_workspace.py", "brain_lock.py"):
        shutil.copy(os.path.join(HERE, f), os.path.dirname(dg))
    return dg


def dv_run(ctx, b, dg, *flags, cwd=None):
    return ctx.run(b, "--devs", *flags, digest=dg, cwd=cwd)


def dv_block(r, dev):
    """The lines of one dev block: from its `[dev]` header to the next header, ORIGINALS or DIGEST."""
    out, on = [], False
    for x in r.lines:
        if x.startswith("["):
            on = x.startswith(f"[{dev}]")
        elif not x.startswith("  "):
            on = False
        if on:
            out.append(x)
    return out


def dv_orig(r, name):
    return next((x for x in r.lines[r.lines.index("ORIGINALS") + 1:] if x.startswith(f"  {name}:")), "") if "ORIGINALS" in r.lines else ""


def case_devs_two_devs_different_states(ctx, t):
    """Base idle (its next wave, not started), Quoter in W2 phase b with a pushed branch, 2 unpushed commits, 3 dirty files and a stash;
    plan order, last handoff with its time, a clean world gives no ALERT."""
    b, proj = dv_world(ctx, "dv1")
    dg = dv_digest(ctx)
    r = dv_run(ctx, b, dg)
    t.eq(r.rc, 0, "exit")
    t.ok(not any(x.startswith("ALERT") for x in r.lines), "a clean world has no ALERT")
    t.eq(r.lines[-1], "DIGEST: ok", "last line")
    t.ok(r.lines[0].startswith("DEVS 3") and r.lines.index(next(x for x in r.lines if x.startswith("[Acme-Base]"))) <
         r.lines.index(next(x for x in r.lines if x.startswith("[Acme-Quoter]"))), "plan order, header first")
    t.has(dv_block(r, "Acme-Base")[0], "[Acme-Base] next W4 · not started · handoff W1-01-d 2026-01-03 12:00", "Base header")
    q = f"{proj}/Acme-Quoter/acme-api"
    ctx.git(q, "checkout", "-q", "-b", "feat/q")
    dv_commit(ctx, q, "q.txt", "first")
    ctx.git(q, "push", "-q", "-u", "origin", "feat/q")
    dv_commit(ctx, q, "q.txt", "second")
    dv_commit(ctx, q, "q.txt", "third")
    ctx.write("dv1/projects/Acme-Quoter/acme-api/a.txt", "stashed\n")
    ctx.git(q, "stash", "-q")
    ctx.write("dv1/projects/Acme-Quoter/acme-api/a.txt", "changed\n")
    ctx.write("dv1/projects/Acme-Quoter/acme-api/u1.txt", "1\n")
    ctx.write("dv1/projects/Acme-Quoter/acme-api/u2.txt", "2\n")
    r = dv_run(ctx, b, dg)
    qb = dv_block(r, "Acme-Quoter")
    t.has(qb[0], "[Acme-Quoter] W2 🔄 phase b · handoff W3-01-b 2026-01-07 12:00", "Quoter header")
    t.has(qb[1], "  acme-api: feat/q · 3 uncommitted · 2 unpushed · stash 1 · fetch never · ", "Quoter repo line")
    t.has(qb[1], ' 2d "third"', "last commit: short hash, age, subject")
    t.has(dv_block(r, "Acme-Base")[1], "  acme-api: main · 0 uncommitted · 0 unpushed · fetch never · ", "Base repo line")
    t.eq(len(dv_block(r, "Acme-Base")), 3, "Base: header + 2 repos")


def case_devs_no_upstream_counts_every_local_commit(ctx, t):
    """A branch with no upstream counts all its commits no remote ref has, and says so; a commit another remote ref holds is not counted."""
    b, proj = dv_world(ctx, "dv2")
    w = f"{proj}/Acme-Base/acme-web"
    ctx.git(w, "checkout", "-q", "-b", "feat/lone")
    for i in range(3):
        dv_commit(ctx, w, "l.txt", f"c{i}")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.has(dv_block(r, "Acme-Base")[2], "  acme-web: feat/lone · 0 uncommitted · 3 unpushed (no upstream) · ", "3 commits, no upstream")
    ctx.git(w, "push", "-q", "origin", "feat/lone:feat/other")  # a remote ref now holds all three, but the branch has no upstream
    r = dv_run(ctx, b, dv_digest(ctx))
    t.has(dv_block(r, "Acme-Base")[2], "0 unpushed (no upstream)", "a commit held by another remote ref is not unpushed")


def case_devs_alerts_for_originals(ctx, t):
    """An original on another branch, one that is dirty and one that is ahead: one ALERT line each, above everything else."""
    b, proj = dv_world(ctx, "dv3")
    ctx.git(f"{proj}/acme-api", "checkout", "-q", "-b", "hack")
    ctx.write("dv3/projects/acme-web/a.txt", "edited\n")
    dv_commit(ctx, f"{proj}/acme-lib", "a.txt", "local only")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.eq(r.rc, 0, "exit")
    t.eq(r.lines[:3], ["ALERT acme-api: on hack, default is main",
                       "ALERT acme-lib: ahead 1 of origin/main",
                       "ALERT acme-web: dirty 1"], "ALERT lines first, one per original, in folder order")
    t.ok(r.lines[3].startswith("DEVS"), "then the panel")
    t.has(dv_orig(r, "acme-lib"), "ahead 1 origin/main", "the row says ahead")
    # the same facts from one repo: more than one reason on one line
    ctx.write("dv3/projects/acme-api/a.txt", "edited\n")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.eq(r.lines[0], "ALERT acme-api: on hack, default is main · dirty 1", "reasons joined")


def case_devs_behind_is_not_an_alert(ctx, t):
    """An original behind origin/main (a later fetch brought commits in) is information: no ALERT, the row says behind."""
    b, proj = dv_world(ctx, "dv4")
    other = ctx.path("dv4/other")
    ctx.git(proj, "clone", "-q", ctx.path("dv4/remotes/acme-lib.git"), other)
    dv_commit(ctx, other, "a.txt", "upstream work")
    ctx.git(other, "push", "-q", "origin", "main")
    ctx.git(f"{proj}/acme-lib", "fetch", "-q", "origin")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.ok(not any(x.startswith("ALERT") for x in r.lines), "behind is no ALERT")
    t.eq(dv_orig(r, "acme-lib").split(" · fetch")[0], "  acme-lib: main · clean · behind 1 origin/main", "row")
    t.has(dv_orig(r, "acme-api"), "equal to origin/main", "the others are equal")


def case_devs_fetch_age(ctx, t):
    """The age of the last fetch is the mtime of FETCH_HEAD; a clone that never fetched says never."""
    b, proj = dv_world(ctx, "dv5")
    fh = f"{proj}/acme-api/.git/FETCH_HEAD"
    ctx.write("dv5/projects/acme-api/.git/FETCH_HEAD", "x\n")
    os.utime(fh, (int(DV_NOW) - 3 * 86400, int(DV_NOW) - 3 * 86400))
    r = dv_run(ctx, b, dv_digest(ctx))
    t.has(dv_orig(r, "acme-api"), "fetch 3d", "fetched 3 days ago")
    t.has(dv_orig(r, "acme-web"), "fetch never", "never fetched")


def case_devs_missing_folder(ctx, t):
    """A dev whose folder is not created yet is not an error: its wave line and `folder not created`."""
    b, proj = dv_world(ctx, "dv6")
    shutil.rmtree(f"{proj}/Acme-Quoter")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.eq(r.rc, 0, "exit")
    t.eq(dv_block(r, "Acme-Quoter")[1:], ["  folder not created"], "folder not created")
    t.eq(len(dv_block(r, "Acme-Base")), 3, "the other dev is untouched")


def case_devs_folder_spelled_another_way(ctx, t):
    """Lane folders spelled in another case than the Sessions table: `--devs` and the root line read them, under the on-disk spelling."""
    b, proj = hf_world(ctx, "dv6b")
    hf_log(ctx, "dv6b", HF_MIXED)
    dg = hf_digest(ctx)
    runs = (lambda: dv_run(ctx, b, dg), lambda: ctx.run(b, digest=dg, cwd=ctx.path("dv6b")))
    want = [run().lines for run in runs]
    lanes = (("Acme-Quoter", "acme-quoter"), ("acme-hotfix", "Acme-Hotfix"))
    for table, disk in lanes:
        os.rename(f"{proj}/{table}", f"{proj}/{disk}")
    for run, before in zip(runs, want):
        r = run()
        t.eq((r.rc, r.lines), (0, before), "the same report as with the table's spelling")
        t.ok(not any("not created" in x for x in r.lines), "no folder is reported missing")
    spec = importlib.util.spec_from_file_location("digest_spelling", dg)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for table, disk in lanes:
        got = os.path.basename(mod.lane_folder(proj, table))
        t.ok(got in os.listdir(proj) and got == disk, "%s resolves to the on-disk spelling: %s" % (table, got))
    t.eq(mod.lane_folder(proj, "acme-none"), os.path.join(proj, "acme-none"), "nothing matches: the table's spelling")


def case_devs_missing_repo(ctx, t):
    """A repo the plan gives to a dev but its folder lacks is said, the other repo still prints."""
    b, proj = dv_world(ctx, "dv7")
    shutil.rmtree(f"{proj}/Acme-Base/acme-web")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.eq(r.rc, 0, "exit")
    blk = dv_block(r, "Acme-Base")
    t.eq(blk[2], "  acme-web: missing from the folder", "missing repo")
    t.has(blk[1], "  acme-api: main", "the other repo prints")


def case_devs_broken_repo(ctx, t):
    """A repo that git cannot read is one line; the rest of the panel prints and the exit is 0."""
    b, proj = dv_world(ctx, "dv8")
    gd = f"{proj}/Acme-Base/acme-web/.git"
    shutil.rmtree(gd)
    ctx.write("dv8/projects/Acme-Base/acme-web/.git", "gitdir: /nonexistent/nowhere\n")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.eq(r.rc, 0, "exit")
    blk = dv_block(r, "Acme-Base")
    t.has(blk[2], "  acme-web: unreadable (", "broken .git")
    t.has(blk[1], "  acme-api: main", "the sibling repo prints")
    t.ok("ORIGINALS" in r.lines and r.lines[-1] == "DIGEST: ok", "the rest of the panel prints")
    os.remove(gd)
    r = dv_run(ctx, b, dv_digest(ctx))
    t.eq(dv_block(r, "Acme-Base")[2], "  acme-web: unreadable (not a git clone)", "no .git at all")
    shutil.rmtree(f"{proj}/acme-lib/.git")  # a broken original is an alert, not a crash
    ctx.write("dv8/projects/acme-lib/.git", "gitdir: /nonexistent/nowhere\n")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.has(r.lines[0], "ALERT acme-lib: unreadable: ", "broken original")
    t.eq(r.rc, 0, "exit with a broken original")


def case_devs_mr_found(ctx, t):
    """The forge of each repo's own remote answers for the current branch: gh for a GitHub remote, glab for the others; none when no MR."""
    b, proj = dv_world(ctx, "dv9")
    dv_fake(ctx, "glab", 'case "$*" in *"--source-branch feat/q"*) echo \'[{"iid":4,"state":"opened"}]\';; *) echo \'[]\';; esac')
    dv_fake(ctx, "gh", 'case "$*" in *"--head feat/g"*) echo \'[{"number":7,"state":"MERGED"}]\';; *) echo \'[]\';; esac')
    ctx.git(f"{proj}/Acme-Quoter/acme-api", "checkout", "-q", "-b", "feat/q")
    w = f"{proj}/Acme-Base/acme-web"
    ctx.git(w, "checkout", "-q", "-b", "feat/g")
    ctx.git(w, "remote", "set-url", "origin", "https://github.com/acme/acme-web.git")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.ok(not any(x.startswith("MR:") for x in r.lines), "nothing unchecked")
    t.has(dv_block(r, "Acme-Quoter")[1], "feat/q · 0 uncommitted · 0 unpushed (no upstream) · MR !4 open · ", "glab: !4 open")
    t.has(dv_block(r, "Acme-Base")[2], "feat/g · 0 uncommitted · 0 unpushed (no upstream) · MR #7 merged · ", "gh: #7 merged")
    t.ok(" MR " not in dv_block(r, "Acme-Base")[1], "no MR lookup for a repo on its default branch")
    j = dv_run(ctx, b, dv_digest(ctx), "--json").data or {}
    t.eq(dig(j, "devs", 1, "repos", 0, "mr"), [4, "open"], "json mr")


def case_devs_mr_cli_absent(ctx, t):
    """No forge CLI on PATH: `MR: not checked (<why>)` once, no MR field, exit 0, the rest prints."""
    b, proj = dv_world(ctx, "dv10")
    ctx.git(f"{proj}/Acme-Quoter/acme-api", "checkout", "-q", "-b", "feat/x")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.eq(r.rc, 0, "exit")
    t.eq([x for x in r.lines if x.startswith("MR:")], ["MR: not checked (glab not found)"], "once, with the reason")
    t.ok(not any(" MR " in x for x in r.lines), "no MR field on a repo line")
    t.eq(len(dv_block(r, "Acme-Base")), 3, "the panel still prints")


def case_devs_mr_not_logged_in_or_offline(ctx, t):
    """A CLI that is not logged in, or cannot reach the forge, is `not checked` with that reason, once."""
    b, proj = dv_world(ctx, "dv11")
    ctx.git(f"{proj}/Acme-Quoter/acme-api", "checkout", "-q", "-b", "feat/x")
    dg = dv_digest(ctx)
    dv_fake(ctx, "glab", 'echo "error: not logged in. Run glab auth login" >&2; exit 1')
    r = dv_run(ctx, b, dg)
    t.eq([x for x in r.lines if x.startswith("MR:")], ["MR: not checked (glab: not logged in)"], "not logged in")
    dv_fake(ctx, "glab", 'echo "dial tcp: lookup gitlab.com: no such host" >&2; exit 1')
    r = dv_run(ctx, b, dg)
    t.eq([x for x in r.lines if x.startswith("MR:")], ["MR: not checked (glab: offline)"], "offline")
    dv_fake(ctx, "glab", "echo 'not json'")
    r = dv_run(ctx, b, dg)
    t.eq([x for x in r.lines if x.startswith("MR:")], ["MR: not checked (glab: unreadable answer)"], "garbage answer")
    t.eq(r.rc, 0, "never fails")


def case_devs_mr_cli_hanging(ctx, t):
    """A CLI that never answers is cut at the total timeout (all lookups in parallel), not waited for, and the panel still prints."""
    b, proj = dv_world(ctx, "dv12")
    for dev, repo in (("Acme-Base", "acme-api"), ("Acme-Base", "acme-web"), ("Acme-Quoter", "acme-api")):
        ctx.git(f"{proj}/{dev}/{repo}", "checkout", "-q", "-b", "feat/x")
    dv_fake(ctx, "glab", "/bin/sleep 30")
    dg = dv_digest(ctx)
    with ctx.env_patch(STATUS_DIGEST_MR_TIMEOUT="2"):
        t0 = time.time()
        r = dv_run(ctx, b, dg)
        took = time.time() - t0
    t.eq(r.rc, 0, "exit")
    t.ok(took < 5, f"three hanging lookups end in one timeout (2 s), not in three ({took:.1f}s)")
    t.eq([x for x in r.lines if x.startswith("MR:")], ["MR: not checked (glab timed out)"], "late")
    t.eq(len(dv_block(r, "Acme-Base")), 3, "the panel still prints")


def case_devs_legacy_plan(ctx, t):
    """A dev on Workspace main works in the originals: its repos are read at the root and those originals are `in use by` it, no ALERT;
    an original no dev uses still alerts."""
    b, proj = dv_world(ctx, "dv13", sessions=PL_SESSIONS, devs=(("Acme-Quoter", ("acme-api",)),))
    ctx.git(f"{proj}/acme-api", "checkout", "-q", "-b", "work")
    ctx.write("dv13/projects/acme-web/a.txt", "edited\n")
    ctx.write("dv13/projects/acme-lib/a.txt", "edited\n")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.eq(r.rc, 0, "exit")
    t.eq([x for x in r.lines if x.startswith("ALERT")], ["ALERT acme-lib: dirty 1"], "only the original nobody uses alerts")
    t.has(dv_block(r, "Acme-Base")[1], "  acme-api: work · 0 uncommitted · 0 ", "Base's repos are read at the root")
    t.has(dv_block(r, "Acme-Base")[2], "  acme-web: main · 1 uncommitted", "the dirty file of the root clone")
    t.has(dv_orig(r, "acme-api"), "in use by Acme-Base", "api in use")
    t.has(dv_orig(r, "acme-web"), "dirty 1", "the row keeps the facts")
    t.has(dv_orig(r, "acme-web"), "in use by Acme-Base", "web in use")
    t.ok("in use" not in dv_orig(r, "acme-lib"), "lib is not in use")


def case_devs_implicit_plan(ctx, t):
    """No Session column: one session, the same panel, its repos are the originals and nothing alerts."""
    dv_env(ctx)
    b = ctx.brain("dv14/ai-brain", simple())
    rem = ctx.path("dv14/remotes/acme-api.git")
    os.makedirs(rem)
    ctx.git(rem, "init", "-q", "--bare", "-b", "main")
    w = ctx.path("dv14/projects/acme-api")
    os.makedirs(w)
    ctx.git(w, "init", "-q", "-b", "main")
    ctx.write("dv14/projects/acme-api/a.txt", "x\n")
    ctx.git(w, "add", ".")
    ctx.git(w, "commit", "-q", "-m", "init")
    ctx.git(w, "remote", "add", "origin", rem)
    ctx.git(w, "push", "-q", "-u", "origin", "main")
    ctx.git(w, "remote", "set-head", "origin", "main")
    ctx.git(w, "checkout", "-q", "-b", "wip")
    ctx.write("dv14/projects/acme-api/a.txt", "edited\n")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.eq(r.rc, 0, "exit " + r.err[:80])
    t.ok(not any(x.startswith("ALERT") for x in r.lines), "no ALERT in an implicit plan")
    t.eq(r.lines[0], "DEVS 1 · implicit plan", "header")
    blk = [x for x in r.lines if x.startswith("[") or x.startswith("  acme-api: wip")]
    t.has(blk[0], "W2 🔄 phase a", "one session block")
    t.has(blk[1], "  acme-api: wip · 1 uncommitted", "its repo is read at the root")
    t.has(dv_orig(r, "acme-api"), "in use by", "the original is in use")


def case_devs_same_panel_from_any_cwd(ctx, t):
    """The project root, a dev folder and the planner folder print the same bytes, in text and in JSON."""
    b, proj = dv_world(ctx, "dv15")
    os.makedirs(f"{proj}/acme-planner")
    dg = dv_digest(ctx)
    ctx.git(f"{proj}/acme-api", "checkout", "-q", "-b", "hack")
    outs = {c: dv_run(ctx, b, dg, cwd=cwd) for c, cwd in (("root", ctx.path("dv15")), ("dev", f"{proj}/Acme-Quoter/acme-api"),
                                                           ("planner", f"{proj}/acme-planner"))}
    t.eq(outs["root"].rc, 0, "exit")
    t.ok(len(outs["root"].lines) > 8, "a real panel")
    t.eq(outs["dev"].out, outs["root"].out, "from a dev folder")
    t.eq(outs["planner"].out, outs["root"].out, "from the planner folder")
    j = {c: dv_run(ctx, b, dg, "--json", cwd=cwd).out for c, cwd in (("root", ctx.path("dv15")), ("dev", f"{proj}/Acme-Quoter"))}
    t.eq(j["dev"], j["root"], "json from a dev folder")


def tree_state(root):
    """{relative path: sha256, or (sha256, mtime_ns) for git index files}: any byte or any file the panel writes shows."""
    out = {}
    for d, dirs, files in os.walk(root):
        for f in files + [x for x in dirs if os.path.islink(os.path.join(d, x))]:
            p = os.path.join(d, f)
            try:
                with open(p, "rb") as fh:
                    h = hashlib.sha256(fh.read()).hexdigest()
            except OSError:
                h = "unreadable"
            out[os.path.relpath(p, root)] = (h, os.stat(p).st_mtime_ns) if f.startswith("index") else h
        for x in dirs:
            out.setdefault(os.path.relpath(os.path.join(d, x), root) + "/", "dir")
    return out


def case_devs_writes_nothing(ctx, t):
    """The panel changes no byte of the fixture, index files and their mtimes included, and leaves no lock or new file behind, even on
    clones whose index is stat-stale (the case where a plain `git status` rewrites it)."""
    b, proj = dv_world(ctx, "dv16")
    dv_fake(ctx, "glab", "echo '[]'")
    dg = dv_digest(ctx)
    stale = [f"{proj}/Acme-Base/acme-api", f"{proj}/Acme-Quoter/acme-api", f"{proj}/acme-api", f"{proj}/acme-lib"]
    for repo in stale:  # same content, newer mtime: `git status` would refresh and rewrite the index
        with open(f"{repo}/a.txt", encoding="utf-8") as fh:
            body = fh.read()
        os.utime(f"{repo}/a.txt", (int(DV_NOW), int(DV_NOW)))
        with open(f"{repo}/a.txt", "w", encoding="utf-8") as fh:
            fh.write(body)
    ctx.write("dv16/projects/Acme-Quoter/acme-api/new.txt", "untracked\n")
    spare = f"{proj}/Acme-Base/acme-web"  # the control: a plain git status does rewrite a stale index
    with open(f"{spare}/a.txt", encoding="utf-8") as fh:
        body = fh.read()
    os.utime(f"{spare}/a.txt", (int(DV_NOW), int(DV_NOW)))
    with open(f"{spare}/a.txt", "w", encoding="utf-8") as fh:
        fh.write(body)
    before = tree_state(ctx.root)
    r = dv_run(ctx, b, dg)
    r2 = dv_run(ctx, b, dg, "--json")
    after = tree_state(ctx.root)
    t.eq((r.rc, r2.rc), (0, 0), "exit")
    t.eq(sorted(set(after) ^ set(before)), [], "no file or folder added or removed")
    t.eq([k for k in before if before[k] != after.get(k)], [], "no byte or index mtime changed")
    idx = os.path.relpath(f"{spare}/.git/index", ctx.root)
    ctx.git(spare, "status", "--porcelain")
    t.ok(tree_state(ctx.root)[idx] != before[idx], "control: a plain git status does rewrite a stale index")


def case_devs_flags(ctx, t):
    """--devs refuses --entry and --prompt (64); --no-git reads no repo and skips the forge."""
    b, proj = dv_world(ctx, "dv17")
    dg = dv_digest(ctx)
    t.eq(dv_run(ctx, b, dg, "--entry").rc, 64, "--devs --entry")
    t.eq(dv_run(ctx, b, dg, "--prompt").rc, 64, "--devs --prompt")
    dv_fake(ctx, "glab", "touch " + ctx.path("forge-was-called") + "; echo '[]'")
    r = dv_run(ctx, b, dg, "--no-git")
    t.eq(r.rc, 0, "--no-git exit")
    t.has(r.lines[0], "git: off", "git: off")
    t.has(dv_block(r, "Acme-Base")[1], "acme-api: git off", "no repo is read")
    t.ok(not os.path.exists(ctx.path("forge-was-called")), "no forge call with --no-git")
    t.ok("ORIGINALS" not in r.lines, "no originals row without git")


def case_devs_json(ctx, t):
    """--json carries the same facts: devs, originals, alerts and the text."""
    b, proj = dv_world(ctx, "dv18")
    ctx.git(f"{proj}/acme-web", "checkout", "-q", "-b", "hack")
    j = dv_run(ctx, b, dv_digest(ctx), "--json").data or {}
    t.eq([d["session"] for d in j.get("devs") or []], ["Acme-Base", "Acme-Quoter", "Acme-Docs"], "devs in plan order")
    t.eq(j.get("alerts"), ["ALERT acme-web: on hack, default is main"], "alerts")
    t.eq({o["name"]: bool(o["alert"]) for o in j.get("originals") or []}, {"acme-api": False, "acme-web": True, "acme-lib": False}, "originals")
    t.eq(dig(j, "devs", 0, "repos", 0, "branch"), "main", "repo branch")
    t.ok(isinstance(j.get("text"), list) and j["text"][-1] == "DIGEST: ok", "text")


def case_devs_without_siblings(ctx, t):
    """A digest with no session_plan.py beside it says the panel is unavailable instead of failing."""
    b, proj = dv_world(ctx, "dv19")
    r = ctx.run(b, "--devs", digest=ctx.digest_copy("solo"))
    t.eq(r.rc, 1, "exit")
    t.eq(r.lines[0][:17], "DEVS unavailable ", "unavailable")
    t.eq(r.lines[-1], "DIGEST: partial(devs)", "last line")


def case_devs_subject_cut_to_fit(ctx, t):
    """A long last-commit subject is cut with an ellipsis so that the line fits --width."""
    b, proj = dv_world(ctx, "dv20")
    dv_commit(ctx, f"{proj}/Acme-Quoter/acme-api", "q.txt", "an exceedingly long subject " * 8)
    r = dv_run(ctx, b, dv_digest(ctx), "--width", "100")
    ln = dv_block(r, "Acme-Quoter")[1]
    t.ok(len(ln) <= 100 and ln.endswith('…"'), f"cut to fit: {len(ln)} {ln[-12:]!r}")
    t.ok(all(len(x) <= 100 for x in r.lines), "every line within --width")


def case_devs_hidden_and_untracked_changes_count(ctx, t):
    """Uncommitted = `git status` with every untracked file whatever the config says, plus tracked files whose content differs from the
    index behind an assume-unchanged / skip-worktree flag. In an original any of them is an ALERT; in a dev repo they are counted."""
    b, proj = dv_world(ctx, "dv21")
    web, lib, api = f"{proj}/acme-web", f"{proj}/acme-lib", f"{proj}/acme-api"
    ctx.git(web, "config", "status.showUntrackedFiles", "no")
    ctx.write("dv21/projects/acme-web/new.txt", "untracked\n")
    ctx.write("dv21/projects/acme-lib/a.txt", "edited\n")
    ctx.git(lib, "update-index", "--assume-unchanged", "a.txt")
    ctx.write("dv21/projects/acme-api/a.txt", "edited\n")
    ctx.git(api, "update-index", "--skip-worktree", "a.txt")
    d = f"{proj}/Acme-Base/acme-api"
    ctx.git(d, "config", "status.showUntrackedFiles", "no")
    ctx.write("dv21/projects/Acme-Base/acme-api/new.txt", "untracked\n")
    ctx.write("dv21/projects/Acme-Base/acme-api/a.txt", "edited\n")
    ctx.git(d, "update-index", "--assume-unchanged", "a.txt")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.eq([x for x in r.lines if x.startswith("ALERT")],
         ["ALERT acme-api: dirty 1 (1 hidden from git status)", "ALERT acme-lib: dirty 1 (1 hidden from git status)", "ALERT acme-web: dirty 1"],
         "hidden and config-hidden changes alert")
    t.has(dv_block(r, "Acme-Base")[1], "  acme-api: main · 2 uncommitted · ", "a dev repo counts both")
    t.has(dv_orig(r, "acme-web"), "dirty 1", "the row says dirty")
    t.ok("clean" not in dv_orig(r, "acme-lib"), "an original with a flagged file never reads clean")
    j = dv_run(ctx, b, dv_digest(ctx), "--json").data or {}
    t.eq(dig(j, "devs", 0, "repos", 0, "dirty"), 2, "json dirty of the dev repo")


def case_devs_original_that_cannot_be_compared_is_an_alert(ctx, t):
    """No origin/<default> (the ref is gone), no commits, or no default branch at all: an ALERT that says which, never `origin/None`."""
    b, proj = dv_world(ctx, "dv22")
    ctx.git(f"{proj}/acme-api", "update-ref", "-d", "refs/remotes/origin/main")
    ctx.git(f"{proj}/acme-api", "remote", "set-head", "origin", "-d")
    shutil.rmtree(f"{proj}/acme-web/.git")
    ctx.git(f"{proj}/acme-web", "init", "-q", "-b", "main")
    ctx.write("dv22/projects/acme-web/a.txt", "x\n")
    ctx.git(f"{proj}/acme-lib", "checkout", "-q", "-b", "work")
    ctx.git(f"{proj}/acme-lib", "branch", "-D", "main")
    ctx.git(f"{proj}/acme-lib", "remote", "remove", "origin")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.eq([x for x in r.lines if x.startswith("ALERT")],
         ["ALERT acme-api: no origin/main, cannot compare", "ALERT acme-lib: no default branch found, cannot compare with origin",
          "ALERT acme-web: no commits, nothing to compare with origin · dirty 1"], "one reason each")
    t.ok("None" not in r.out, "no None in the panel")
    t.has(dv_orig(r, "acme-api"), "no origin/main", "row")
    t.has(dv_orig(r, "acme-web"), "no commits", "row without commits")
    t.has(dv_orig(r, "acme-lib"), "no default branch", "row without default branch")


def case_devs_stashes_and_old_local_branches_are_information(ctx, t):
    """An original keeps stashes and old local branches with commits on no remote for months: shown on its row, never an ALERT."""
    b, proj = dv_world(ctx, "dv23")
    w = f"{proj}/acme-api"
    for br in ("old/a", "old/b"):
        ctx.git(w, "checkout", "-q", "-b", br)
        dv_commit(ctx, w, "o.txt", br)
    ctx.git(w, "checkout", "-q", "main")
    ctx.git(w, "checkout", "-q", "-b", "pushed")
    dv_commit(ctx, w, "p.txt", "pushed work")
    ctx.git(w, "push", "-q", "origin", "pushed")
    ctx.git(w, "checkout", "-q", "main")
    ctx.write("dv23/projects/acme-api/a.txt", "stashed\n")
    ctx.git(w, "stash", "-q")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.ok(not any(x.startswith("ALERT") for x in r.lines), "stashes and local branches are no ALERT")
    row = dv_orig(r, "acme-api")
    t.has(row, " · stash 1 · 2 local branches with commits on no remote (newest 2d)", "the row says so")
    t.has(row, "main · clean · equal to origin/main", "and still the position")
    t.ok("local branch" not in dv_orig(r, "acme-web"), "a plain original has no such part")
    one = f"{proj}/acme-lib"
    ctx.git(one, "checkout", "-q", "-b", "solo")
    dv_commit(ctx, one, "s.txt", "solo")
    ctx.git(one, "checkout", "-q", "main")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.has(dv_orig(r, "acme-lib"), "1 local branch with commits on no remote (newest 2d)", "singular")
    j = dv_run(ctx, b, dv_digest(ctx), "--json").data or {}
    t.eq({o["name"]: o["info"] for o in j.get("originals") or []}["acme-api"], ["stash 1", "2 local branches with commits on no remote (newest 2d)"],
         "json info")


def case_devs_local_path_remotes_are_skipped_silently(ctx, t):
    """A remote that is a local path (or has no host) is not asked through glab: no call, no `not checked` line. Hosted remotes still are."""
    b, proj = dv_world(ctx, "dv24")
    log = ctx.path("forge-calls.log")
    dv_fake(ctx, "glab", 'echo "$*" >> ' + log + "; echo '[]'")
    local = f"{proj}/Acme-Base/acme-api"
    ctx.git(local, "checkout", "-q", "-b", "feat/local")
    ctx.git(local, "remote", "set-url", "origin", ctx.path("dv24/remotes/acme-api.git"))
    hosted = f"{proj}/Acme-Base/acme-web"
    ctx.git(hosted, "checkout", "-q", "-b", "feat/hosted")
    nohost = f"{proj}/Acme-Quoter/acme-api"
    ctx.git(nohost, "checkout", "-q", "-b", "feat/nohost")
    ctx.git(nohost, "remote", "set-url", "origin", "file://" + ctx.path("dv24/remotes/acme-api.git"))
    r = dv_run(ctx, b, dv_digest(ctx))
    calls = open(log, encoding="utf-8").read().splitlines() if os.path.exists(log) else []
    t.eq(len(calls), 1, f"only the hosted remote is asked: {calls}")
    t.has(calls[0] if calls else "", "feat/hosted", "which branch was asked")
    t.ok(not any(x.startswith("MR:") for x in r.lines), "no `not checked` line")
    t.ok(" MR " not in dv_block(r, "Acme-Base")[1] and " MR " not in dv_block(r, "Acme-Quoter")[1], "no MR field for the skipped ones")
    t.has(dv_block(r, "Acme-Base")[2], "feat/hosted · 0 uncommitted · 0 unpushed (no upstream) · MR none · ", "the hosted one is asked")
    dv_fake(ctx, "glab", "echo 'not json'")
    ctx.git(hosted, "remote", "set-url", "origin", ctx.path("dv24/remotes/acme-web.git"))
    r = dv_run(ctx, b, dv_digest(ctx))
    t.ok(not any(x.startswith("MR:") for x in r.lines), "with every remote local the forge is never asked, so nothing fails")
    t.eq(remote_hosts(), [None, None, "git.example.com", "github.com", "gitlab.example.com", None, None],
         "remote_host: paths and file:// have no host")


def remote_hosts():
    """status_digest.remote_host on a spread of urls (the module is loaded from the template folder)."""
    spec = importlib.util.spec_from_file_location("sd_under_test", os.path.join(HERE, "status_digest.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return [mod.remote_host(u) for u in ("/srv/git/a.git", "../remotes/a.git", "https://user@git.example.com:8443/a/b.git", "git@github.com:a/b.git",
                                         "ssh://git@gitlab.example.com/a/b.git", "file:///srv/a.git", "remotes/a.git")]


def case_devs_no_mr_lookup_on_the_default_branch_and_no_fork_prs(ctx, t):
    """A repo on its default branch is never looked up; for GitHub a pull request from a fork with the same branch name is ignored."""
    b, proj = dv_world(ctx, "dv25")
    log = ctx.path("gh-calls.log")
    fork, own = '{"number":9,"state":"OPEN","isCrossRepository":true}', '{"number":4,"state":"MERGED","isCrossRepository":false}'
    dv_fake(ctx, "gh", 'echo "$*" >> ' + log + '; case "$*" in *"--head feat/g"*) echo \'[' + fork + "," + own + "]';; *\"--head feat/f\"*) echo '[" +
            fork + "]';; *) echo '[]';; esac")
    dv_fake(ctx, "glab", 'echo "glab $*" >> ' + log + "; echo '[]'")  # the other forge: repos on main would reach it
    for repo, br in (("acme-api", "feat/g"), ("acme-web", "feat/f")):
        w = f"{proj}/Acme-Base/{repo}"
        ctx.git(w, "checkout", "-q", "-b", br)
        ctx.git(w, "config", f"url.{ctx.path('dv25/remotes/' + repo + '.git')}.insteadOf", f"https://github.com/acme/{repo}.git")
        ctx.git(w, "remote", "set-url", "origin", f"https://github.com/acme/{repo}.git")
    r = dv_run(ctx, b, dv_digest(ctx))
    calls = open(log, encoding="utf-8").read().splitlines()
    t.eq(len(calls), 2, f"two feature branches asked, main never: {calls}")
    t.ok(all("--limit 30" in x and "isCrossRepository" in x for x in calls), "enough results, with the fork flag")
    t.has(dv_block(r, "Acme-Base")[1], "feat/g · 0 uncommitted · 0 unpushed (no upstream) · MR #4 merged · ", "the fork's #9 is skipped, #4 shows")
    t.has(dv_block(r, "Acme-Base")[2], "feat/f · 0 uncommitted · 0 unpushed (no upstream) · MR none · ", "only a fork's PR: none")
    t.ok(" MR " not in dv_block(r, "Acme-Quoter")[1], "a repo on main has no MR part")


def case_devs_handoff_is_found_by_its_wave_phase_name(ctx, t):
    """The handoff of a dev is the newest `<Wave>-<nn>-<phase>.md` of its waves; a file named `handoff-<date>-<wave>-<phase>.md` matches no
    wave of the map, so a dev with only those reads `no handoff`: a fixture's file name, not a defect of the panel."""
    b, proj = dv_world(ctx, "dv26")
    r = dv_run(ctx, b, dv_digest(ctx))
    t.has(dv_block(r, "Acme-Base")[0], "handoff W1-01-d ", "a well-named handoff shows")
    hd = os.path.join(b, "handoffs")
    for n in sorted(os.listdir(hd)):
        os.rename(os.path.join(hd, n), os.path.join(hd, "handoff-20260103-" + n))
    r = dv_run(ctx, b, dv_digest(ctx))
    t.ok(all(x.endswith("no handoff") for x in r.lines if x.startswith("[")), "date-prefixed names count as no handoff")


# ------------------------------------------------------------------ 0.30.0: the hotfix lane on the panel
HF_SESSIONS = NM_SESSIONS + [("acme-hotfix", "Hotfixes", "all", "hotfix", "acme-hotfix")]
HF_ENVROWS = [("Acme-Base", "1", "5", "50", "acme"),("Acme-Quoter", "2", "10", "100", "acme-quoter"),
              ("Acme-Docs", "3", "20", "200", "acme-docs"), ("acme-hotfix", "9", "900", "9000", "acme-hotfix")]
HF_LABELS = {"pending": "☐ pending", "in_progress": "🔄 in progress", "in_review": "👀 in review", "closed": "✅ closed",
             "planner": "➡ to planner", "discarded": "✖ discarded"}
HF_HEAD = ["| ID | Finding | Reported by | In | Repos | Branch | MR | State | Note |", "|---|---|---|---|---|---|---|---|---|"]


def hf_row(n, state, finding=None, repos="", branch="", mr="", note="", day="2026-12-19"):
    return "| H-%03d | %s | client | %s | %s | %s | %s | %s | %s |" % (
        n, finding or "Finding number %d" % n, day, repos, branch, mr, HF_LABELS[state], note)


def hf_log(ctx, name, rows, last=None):
    """<brain>/hotfixes.md in the plan's format from ready-made table rows."""
    n = last if last is not None else len(rows)
    ctx.write(name + "/ai/ai-brain/hotfixes.md", "\n".join(
        ["# Hotfix log", "> Written only by `hotfix-log`. Last ID: H-%03d" % n, ""] + HF_HEAD + rows + ["", "## Details", ""]) + "\n")


def hf_world(ctx, name, sessions=HF_SESSIONS, clones=("acme-api", "acme-web", "acme-lib")):
    """dv_world plus the hotfix row, its Session environment table and its clones under <root>/acme-hotfix/."""
    b, proj = dv_world(ctx, name, sessions=sessions)
    ex = os.path.join(b, "execute.md")
    with open(ex, encoding="utf-8") as fh:
        text = fh.read()
    env = "### Session environment\n\n| Session | Dev | Dev shift | Stack shift | Project id |\n|---|---|---|---|---|\n" + \
          "".join("| %s | %s | %s | %s | %s |\n" % e for e in HF_ENVROWS) + "\n"
    with open(ex, "w", encoding="utf-8") as fh:
        fh.write(text.replace("### Milestones", env + "### Milestones"))
    if sessions is HF_SESSIONS:
        os.makedirs(f"{proj}/acme-hotfix", exist_ok=True)
        for r in clones:
            ctx.git(proj, "clone", "-q", ctx.path(f"{name}/remotes/{r}.git"), f"{proj}/acme-hotfix/{r}")
            dv_host(ctx, f"{proj}/acme-hotfix/{r}", ctx.path(f"{name}/remotes/{r}.git"), r)
    return b, proj


def hf_digest(ctx):
    dg = dv_digest(ctx)
    shutil.copy(os.path.join(HERE, "hotfix_log.py"), os.path.dirname(dg))
    return dg


def hf_spy(ctx):
    """Fake gh and glab that leave a mark when they are run."""
    for n in ("gh", "glab"):
        dv_fake(ctx, n, 'touch "%s"\nexit 1' % ctx.path("forge-called"))


HF_COUNTS = "2 pending · 1 in progress · 3 in review · 1 to planner"
HF_MIXED = [hf_row(1, "closed"), hf_row(2, "pending"), hf_row(3, "pending"), hf_row(4, "in_progress", repos="acme-api", branch="hotfix/H-004-x"),
            hf_row(5, "in_review", repos="acme-api", mr="acme-api!4"), hf_row(6, "in_review"), hf_row(7, "in_review"),
            hf_row(8, "planner"), hf_row(9, "discarded")]


def case_devs_panel_hotfix_entry(ctx, t):
    """`--devs` ends the dev blocks with `[<hotfix session>] findings: ...` and, per repo, branch, uncommitted files and unpushed commits."""
    b, proj = hf_world(ctx, "hf1")
    hf_log(ctx, "hf1", HF_MIXED)
    h = f"{proj}/acme-hotfix/acme-api"
    ctx.git(h, "checkout", "-q", "-b", "hotfix/H-004-x")
    dv_commit(ctx, h, "h.txt", "fix one")
    ctx.write("hf1/projects/acme-hotfix/acme-api/u1.txt", "1\n")
    ctx.write("hf1/projects/acme-hotfix/acme-api/u2.txt", "2\n")
    dg = hf_digest(ctx)
    r = dv_run(ctx, b, dg)
    t.eq(r.rc, 0, "exit: " + r.err[:100])
    t.ok(r.lines[0].startswith("DEVS 3"), "the DEVS count stays devs only: %r" % r.lines[0])
    blk = dv_block(r, "acme-hotfix")
    t.eq(blk[:1], ["[acme-hotfix] findings: " + HF_COUNTS], "header with the counts (closed and discarded are not open)")
    t.has(blk[1] if len(blk) > 1 else "", "  acme-api: hotfix/H-004-x · 2 uncommitted · 1 unpushed", "repo line: branch, uncommitted, unpushed")
    t.eq([x.split(":")[0] for x in blk[1:]], ["  acme-api", "  acme-lib", "  acme-web"], "one line per repo of the row, `all` resolved")
    heads = [i for i, x in enumerate(r.lines) if x.startswith("[")]
    t.eq(r.lines[heads[-1]], "[acme-hotfix] findings: " + HF_COUNTS, "the hotfix entry comes after the devs")
    t.ok("ORIGINALS" not in r.lines or r.lines.index("ORIGINALS") > heads[-1], "and before ORIGINALS")
    t.ok(not any(x.startswith("ALERT") for x in r.lines), "the hotfix clones are not originals: no ALERT")
    j = ctx.run(b, "--devs", "--json", digest=dg).data or {}
    t.eq(dig(j, "hotfix", "session"), "acme-hotfix", "json session")
    t.eq(dig(j, "hotfix", "counts", "in_review"), 3, "json counts")
    t.eq(dig(j, "hotfix", "repos", 0, "branch"), "hotfix/H-004-x", "json repo branch")


def case_root_digest_hotfix_line(ctx, t):
    """From the project root (the planner): `Hotfix: <counts>`; no forge is asked."""
    b, proj = hf_world(ctx, "hf2")
    hf_log(ctx, "hf2", HF_MIXED)
    hf_spy(ctx)
    dg = hf_digest(ctx)
    r = ctx.run(b, digest=dg, cwd=ctx.path("hf2"))
    t.eq(r.rc, 0, "exit: " + r.err[:100])
    t.eq([x for x in r.lines if x.startswith("Hotfix:")], ["Hotfix: " + HF_COUNTS], "the Hotfix line")
    t.ok(len(r.lines) <= 40 and r.lines[-1].startswith("DIGEST:"), "line cap and DIGEST last")
    t.ok(not os.path.exists(ctx.path("forge-called")), "no forge call from the root digest")
    j = ctx.run(b, "--json", digest=dg, cwd=ctx.path("hf2")).data or {}
    t.eq(dig(j, "hotfix", "counts", "pending"), 2, "json counts")
    d = ctx.run(b, digest=dg, cwd=f"{proj}/Acme-Quoter")
    t.ok(not any(x.startswith("Hotfix:") for x in d.lines), "a dev's digest has no Hotfix line")


def case_root_digest_planner_queue(ctx, t):
    """`➡` rows with no wave yet are named; one that already has its wave is not."""
    b, proj = hf_world(ctx, "hf3")
    dg = hf_digest(ctx)
    hf_log(ctx, "hf3", [hf_row(7, "planner", note="needs a migration"), hf_row(8, "planner", note="→ W6"),
                        hf_row(9, "planner"), hf_row(10, "pending")])
    r = ctx.run(b, digest=dg, cwd=ctx.path("hf3"))
    t.eq([x.strip() for x in r.lines if "no wave yet" in x], ["to planner, no wave yet: H-007, H-009"], "the queue line")
    t.eq([x for x in r.lines if x.startswith("Hotfix:")], ["Hotfix: 1 pending · 3 to planner"], "counts count every ➡ row")
    hf_log(ctx, "hf3", [hf_row(7, "planner", note="→ W5")])
    r = ctx.run(b, digest=dg, cwd=ctx.path("hf3"))
    t.ok(not any("no wave yet" in x for x in r.lines), "no line when every ➡ row has its wave")
    hf_log(ctx, "hf3", [hf_row(n, "planner") for n in range(1, 30)])
    q = [x for x in ctx.run(b, digest=dg, cwd=ctx.path("hf3")).lines if "no wave yet" in x]
    t.eq(len(q), 1, "still one line with 29 rows")
    t.ok(bool(q) and "more" in q[0] and len(q[0]) <= 160, "the ids are capped: %r" % q[:1])


def case_inside_hotfix_folder(ctx, t):
    """From <root>/acme-hotfix/: the open rows, at most 15, oldest first, <= 40 lines, no wave lines; 500 rows too."""
    b, proj = hf_world(ctx, "hf4")
    hf_spy(ctx)
    hf_log(ctx, "hf4", HF_MIXED)
    dg = hf_digest(ctx)
    cwd = f"{proj}/acme-hotfix"
    r = ctx.run(b, digest=dg, cwd=cwd)
    t.eq(r.rc, 0, "exit: " + r.err[:100])
    ids = [x.split()[0] for x in r.lines if re.match(r"  H-\d{3} ", x)]
    t.eq(ids, ["H-002", "H-003", "H-004", "H-005", "H-006", "H-007", "H-008"], "the open rows, oldest first; closed and discarded are out")
    t.ok(any(x.startswith("HOTFIX [acme-hotfix]") and HF_COUNTS in x for x in r.lines), "header with the counts")
    t.ok(not any(x.startswith(("PHASE", "NEXT")) for x in r.lines), "a hotfix session takes no waves: no PHASE / NEXT")
    t.ok(len(r.lines) <= 40 and r.lines[-1].startswith("DIGEST:"), "line cap")
    t.eq(ctx.run(b, "--session", "acme-hotfix", digest=dg, cwd=ctx.root).lines, r.lines, "--session names it too")
    many = [hf_row(n, "pending", finding="Finding %d " % n + "long " * 12, day="2026-12-%02d" % (1 + n % 28)) for n in range(1, 501)]
    hf_log(ctx, "hf4", many)
    run = ctx.run(b, digest=dg, cwd=cwd)
    ids = [x.split()[0] for x in run.lines if re.match(r"  H-\d{3} ", x)]
    t.eq(len(ids), 15, "500 rows: exactly 15 listed")
    t.eq(ids[:1], ["H-028"], "oldest by date first (2026-12-01 is n % 28 == 0), then by ID")
    t.ok(any("+485 more" in x for x in run.lines), "the rest is counted")
    t.ok(len(run.lines) <= 40 and run.lines[-1].startswith("DIGEST:"), "500 rows: line cap, DIGEST last")
    short = ctx.run(b, "--lines", "20", digest=dg, cwd=cwd)
    t.ok(len(short.lines) <= 20 and any(x.startswith("HOTFIX [") for x in short.lines), "--lines 20: cap kept, header survives")
    t.ok(not os.path.exists(ctx.path("forge-called")), "no forge call")


def case_hotfix_no_log_file(ctx, t):
    """The lane is open but hotfixes.md does not exist yet: `findings: none yet` everywhere, no error."""
    b, proj = hf_world(ctx, "hf5")
    dg = hf_digest(ctx)
    r = dv_run(ctx, b, dg)
    t.eq(r.rc, 0, "devs exit")
    t.eq(dv_block(r, "acme-hotfix")[:1], ["[acme-hotfix] findings: none yet"], "devs entry")
    r = ctx.run(b, digest=dg, cwd=ctx.path("hf5"))
    t.eq((r.rc, [x for x in r.lines if x.startswith("Hotfix:")]), (0, ["Hotfix: none yet"]), "root line")
    r = ctx.run(b, digest=dg, cwd=f"{proj}/acme-hotfix")
    t.eq(r.rc, 0, "inside exit")
    t.ok(any(x.startswith("HOTFIX [acme-hotfix]") and x.endswith("findings: none yet") for x in r.lines), "inside header")
    t.ok(not any("ALERT" in x for x in r.lines), "no ALERT")


def case_hotfix_log_malformed(ctx, t):
    """A hand-broken log (duplicate ID): `ALERT hotfixes.md unreadable (line N)` in every view, the rest of the summary stays."""
    b, proj = hf_world(ctx, "hf6")
    hf_log(ctx, "hf6", [hf_row(1, "pending"), hf_row(2, "pending"), hf_row(2, "pending")])
    dg = hf_digest(ctx)
    want = re.compile(r"ALERT hotfixes\.md unreadable \(line 8\)$")
    for how, r in (("root", ctx.run(b, digest=dg, cwd=ctx.path("hf6"))), ("inside", ctx.run(b, digest=dg, cwd=f"{proj}/acme-hotfix")),
                   ("devs", dv_run(ctx, b, dg))):
        t.eq(r.rc, 0, how + " exit (the alert is not a failure): " + r.err[:100])
        t.eq(len([x for x in r.lines if want.match(x)]), 1, how + " one ALERT line: " + str([x for x in r.lines if "ALERT" in x]))
        t.eq(r.lines[-1], "DIGEST: ok", how + " the rest of the summary stays")
    t.ok(any(x.startswith("WAVES") for x in ctx.run(b, digest=dg, cwd=ctx.path("hf6")).lines), "the waves line is still there")
    nolib = ctx.digest_copy("hfnolib")
    for f in ("session_plan.py", "plan_audit.py", "session_workspace.py", "brain_lock.py"):
        shutil.copy(os.path.join(HERE, f), os.path.dirname(nolib))
    r = ctx.run(b, digest=nolib, cwd=ctx.path("hf6"))
    t.eq(r.rc, 0, "hotfix_log.py absent: exit " + r.err[:100])
    t.ok(any(x.startswith("Hotfix:") for x in r.lines) and "Traceback" not in r.err, "a Hotfix line says why, no traceback")


def hf_old_digest(ctx):
    """A copy of the 0.29.0 script (git 194bc7a) with its siblings, or Skip."""
    rel = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-prefix"], capture_output=True, text=True).stdout.strip()
    d = ctx.path("old029")
    os.makedirs(d, exist_ok=True)
    for f in ("status_digest.py", "session_plan.py", "plan_audit.py", "session_workspace.py", "brain_lock.py"):
        p = subprocess.run(["git", "-C", HERE, "show", "194bc7a:" + rel + f], capture_output=True)
        if p.returncode:
            raise Skip("0.29.0 (194bc7a) is not in this checkout")
        with open(os.path.join(d, f), "wb") as fh:
            fh.write(p.stdout)
    return os.path.join(d, "status_digest.py")


def case_no_hotfix_output_unchanged(ctx, t):
    """A brain with no `hotfix` row prints byte for byte what 0.29.0 printed, in the three modes (and --json), even beside a stray hotfixes.md."""
    old = hf_old_digest(ctx)
    b, proj = hf_world(ctx, "hf7", sessions=NM_SESSIONS)
    hf_log(ctx, "hf7", HF_MIXED)
    new = hf_digest(ctx)
    for mode, flags, cwd in (("--devs", ("--devs",), ctx.root), ("root", (), ctx.path("hf7")), ("dev folder", (), f"{proj}/Acme-Quoter"),
                             ("--json", ("--json",), ctx.path("hf7"))):
        a, c = ctx.run(b, *flags, digest=old, cwd=cwd), ctx.run(b, *flags, digest=new, cwd=cwd)
        t.ok(a.out != "" and a.rc == c.rc, mode + ": both ran (exit %d / %d): %s" % (a.rc, c.rc, a.err[:60] + c.err[:60]))
        t.eq(c.out, hf_v029(a.out), mode + " is byte for byte 0.29.0")
        t.ok("hotfix" not in c.out.lower(), mode + ": no hotfix word")


HO_SESSIONS = [("acme-planner", "Planning", "—", "planner", "—"), ("acme-hotfix", "Hotfixes", "all", "hotfix", "acme-hotfix")]
HO_WAVES = [("W1", "✅", "—", "H1", "—")]


def ho_world(ctx, name, rows=HF_MIXED):
    """The owner's R1 project: a planner and the hotfix session, no dev; every wave closed. The auditor's fixture."""
    dv_env(ctx)
    b = ms_brain(ctx, name, (), waves=HO_WAVES, sessions=HO_SESSIONS)
    ex = os.path.join(b, "execute.md")
    with open(ex, encoding="utf-8") as fh:
        text = fh.read()
    env = "### Session environment\n\n| Session | Dev | Dev shift | Stack shift | Project id |\n|---|---|---|---|---|\n" + \
          "| acme-hotfix | 9 | 900 | 9000 | acme-hotfix |\n\n"
    with open(ex, "w", encoding="utf-8") as fh:
        fh.write(text.replace("### Milestones", env + "### Milestones"))
    proj = ctx.path(name + "/projects")
    os.makedirs(proj + "/acme-hotfix", exist_ok=True)
    if rows is not None:
        hf_log(ctx, name, rows)
    return b, proj


def case_hotfix_only_devs_panel(ctx, t):
    b, proj = ho_world(ctx, "ho1")
    dg = hf_digest(ctx)
    chk = subprocess.run([sys.executable, os.path.join(os.path.dirname(dg), "session_plan.py"), "--brain", b, "--check"],
                         capture_output=True, text=True, env=ctx.env)
    t.eq(chk.returncode, 0, "the fixture is a valid plan: " + chk.stdout[:100] + chk.stderr[:100])
    r = dv_run(ctx, b, dg)
    t.eq(r.rc, 0, "exit: " + r.out[:120] + r.err[:100])
    t.eq(r.lines[:1], ["DEVS 0"], "no dev: DEVS 0")
    t.eq(dv_block(r, "acme-hotfix")[:1], ["[acme-hotfix] findings: " + HF_COUNTS], "the hotfix entry")


def case_hotfix_only_root_digest(ctx, t):
    b, proj = ho_world(ctx, "ho2")
    dg = hf_digest(ctx)
    r = ctx.run(b, digest=dg, cwd=ctx.path("ho2"))
    t.eq(r.rc, 0, "exit: " + r.err[:100])
    t.eq([x for x in r.lines if x.startswith("Hotfix:")], ["Hotfix: " + HF_COUNTS], "the Hotfix line")
    t.eq([x[:22] for x in r.lines if x.startswith("PLANNER")], ["PLANNER [acme-planner]"], "the PLANNER line")


def case_hotfix_only_inside_folder(ctx, t):
    b, proj = ho_world(ctx, "ho3")
    dg = hf_digest(ctx)
    r = ctx.run(b, digest=dg, cwd=f"{proj}/acme-hotfix")
    t.eq(r.rc, 0, "exit: " + r.err[:100])
    t.ok(any(x.startswith("HOTFIX [acme-hotfix]") and HF_COUNTS in x for x in r.lines), "the hotfix header")
    t.ok(not any(x.startswith(("PHASE", "NEXT")) for x in r.lines), "no PHASE / NEXT")

HF_EVIL = "\x1b]0;t\x07\x1b[2J\x1b[H\x85\x9b31m\x7f\x08"
HF_BIDI = "\u202e\u2066\u2069\u200f\u200e\u202a\u202d\u061c"


def hf_evil_rows(extra=""):
    """Rows whose every printable cell carries control bytes (ESC, OSC, BEL, CSI, C1, DEL) and, when asked, direction marks."""
    e = HF_EVIL + extra
    out = []
    for n, st in enumerate(("pending", "in_progress", "in_review", "planner"), 1):
        out.append("| H-%03d | fix%sthe%sapi | by%sme | 2026-12-19 | acme-api%s, acme-web | hotfix%sx | acme-api!%d%s | %s | note%sx |" % (
            n, e, e, e, e, e, n, e, HF_LABELS[st], e))
    return out


def ctl_bytes(text):
    return sorted({hex(ord(c)) for c in text if (ord(c) < 0x20 and c != "\n") or 0x7f <= ord(c) <= 0x9f})


def case_hotfix_log_control_bytes_stripped(ctx, t):
    b, proj = ho_world(ctx, "ho4", rows=hf_evil_rows())
    dg = hf_digest(ctx)
    for how, flags, cwd, dev in (("devs", (), ctx.root, True), ("devs --lines 20", ("--lines", "20"), ctx.root, True),
                                 ("root", (), ctx.path("ho4"), False), ("root --lines 20", ("--lines", "20"), ctx.path("ho4"), False),
                                 ("inside", (), f"{proj}/acme-hotfix", False), ("inside --lines 20", ("--lines", "20"), f"{proj}/acme-hotfix", False)):
        r = ctx.run(b, *(("--devs",) if dev else ()), *flags, digest=dg, cwd=cwd)
        t.eq(r.rc, 0, how + " exit: " + r.err[:100])
        t.eq(ctl_bytes(r.out), [], how + " control bytes in stdout")
        t.ok(any(x.startswith(("Hotfix:", "HOTFIX", "[acme-hotfix]")) for x in r.lines), how + " the hotfix text is still there")
    r = ctx.run(b, digest=dg, cwd=f"{proj}/acme-hotfix")
    t.ok(any("acme-api!1" in x for x in r.lines), "the MR cell is kept, only the bytes go: " + str(r.lines[6:8]))
    j = ctx.run(b, "--json", digest=dg, cwd=f"{proj}/acme-hotfix").data or {}
    t.eq(ctl_bytes(json.dumps(j, ensure_ascii=False)), [], "json too")


def case_hotfix_log_bidi_stripped(ctx, t):
    b, proj = ho_world(ctx, "ho5", rows=hf_evil_rows(HF_BIDI))
    dg = hf_digest(ctx)
    for how, flags, cwd in (("devs", ("--devs",), ctx.root), ("root", (), ctx.path("ho5")), ("inside", (), f"{proj}/acme-hotfix")):
        r = ctx.run(b, *flags, digest=dg, cwd=cwd)
        t.eq(r.rc, 0, how + " exit")
        t.eq([c for c in r.out if c in HF_BIDI], [], how + " direction marks in stdout")
    r = ctx.run(b, digest=dg, cwd=f"{proj}/acme-hotfix")
    t.ok(any(x.startswith("  H-001") and "fix" in x for x in r.lines), "the finding text is kept")
    # a document's own marks keep the 0.29 policy
    ctx.write("ho5/ai/ai-brain/task.md", open(os.path.join(b, "task.md"), encoding="utf-8").read().replace("Wave W1", "Wave W1 \u202eRTL", 1))
    t.ok(any("\u202e" in x for x in ctx.run(b, digest=dg, cwd=ctx.path("ho5")).lines), "tidy() itself is unchanged: document text keeps its marks")

def case_hotfix_lane_without_folder(ctx, t):
    """The row is in the plan but <root>/acme-hotfix/ is not there: --devs and the root digest keep the findings line and say so."""
    b, proj = hf_world(ctx, "ho6")
    hf_log(ctx, "ho6", HF_MIXED)
    shutil.rmtree(f"{proj}/acme-hotfix")
    hf_spy(ctx)
    dg = hf_digest(ctx)
    r = dv_run(ctx, b, dg)
    t.eq(r.rc, 0, "devs exit: " + r.err[:100])
    t.eq(dv_block(r, "acme-hotfix"), ["[acme-hotfix] findings: " + HF_COUNTS, "  folder not created"], "devs entry says the folder is missing")
    r = ctx.run(b, digest=dg, cwd=ctx.path("ho6"))
    t.eq(r.rc, 0, "root exit: " + r.err[:100])
    t.eq([x for x in r.lines if x.startswith("Hotfix:")], ["Hotfix: " + HF_COUNTS + " · folder acme-hotfix not created"], "root line says it")
    t.ok("Traceback" not in r.err, "no traceback")
    t.ok(not os.path.exists(ctx.path("forge-called")), "no forge call")
    os.makedirs(f"{proj}/acme-hotfix")
    r = ctx.run(b, digest=dg, cwd=ctx.path("ho6"))
    t.eq([x for x in r.lines if x.startswith("Hotfix:")], ["Hotfix: " + HF_COUNTS], "the folder is back: the line is the 0.30 one")


def case_hotfix_session_renamed(ctx, t):
    """The plan says Acme-Fixes, the folder on disk is still acme-hotfix: the digest run inside it is not the hotfix view and says why."""
    sess = [x if x[0] != "acme-hotfix" else ("Acme-Fixes",) + x[1:] for x in HF_SESSIONS]
    b, proj = hf_world(ctx, "ho7", sessions=sess)
    ex = os.path.join(b, "execute.md")
    with open(ex, encoding="utf-8") as fh:
        text = fh.read()
    with open(ex, "w", encoding="utf-8") as fh:
        fh.write(text.replace("| acme-hotfix | 9 |", "| Acme-Fixes | 9 |"))
    os.makedirs(f"{proj}/acme-hotfix/acme-api")
    ctx.git(f"{proj}/acme-hotfix/acme-api", "init", "-q", "-b", "main")
    hf_log(ctx, "ho7", HF_MIXED)
    dg = hf_digest(ctx)
    r = ctx.run(b, digest=dg, cwd=f"{proj}/acme-hotfix/acme-api")
    t.eq(r.rc, 0, "exit: " + r.err[:100])
    t.ok(not any(x.startswith("HOTFIX [") or re.match(r"  H-\d{3} ", x) for x in r.lines), "not the hotfix view")
    n = [x for x in r.lines if x.startswith("HOTFIX")]
    t.eq(len(n), 1, "one HOTFIX line: " + str(n))
    t.ok(bool(n) and "acme-hotfix" in n[0] and "Acme-Fixes" in n[0] and "not a session" in n[0], "it names both folders: " + str(n))
    t.ok(len(r.lines) <= 40 and r.lines[-1].startswith("DIGEST:"), "line cap, DIGEST last")
    short = ctx.run(b, "--lines", "20", digest=dg, cwd=f"{proj}/acme-hotfix")
    t.ok(any(x.startswith("HOTFIX") for x in short.lines), "--lines 20 keeps it")
    r = ctx.run(b, digest=dg, cwd=f"{proj}/Acme-Quoter")
    t.ok(not any(x.startswith("HOTFIX") for x in r.lines), "a dev folder gets no such line")
    r = ctx.run(b, digest=dg, cwd=f"{proj}/acme-api")
    t.ok(not any(x.startswith("HOTFIX") for x in r.lines), "an original repo gets none either")
    os.makedirs(f"{proj}/Acme-Fixes")
    r = ctx.run(b, digest=dg, cwd=f"{proj}/Acme-Fixes")
    t.ok(any(x.startswith("HOTFIX [Acme-Fixes]") for x in r.lines), "the real name is the hotfix view")


def case_hotfix_modules_root_log(ctx, t):
    """Modules layout: the log is read from the documents root, never from the module folder."""
    b, proj = hf_world(ctx, "ho8")
    hf_log(ctx, "ho8", HF_MIXED)
    with open(os.path.join(b, "task.md"), encoding="utf-8") as fh:
        task = fh.read()
    ctx.write("ho8/ai/ai-brain/modules/billing/task.md", task.replace("Billing revamp", "Billing module"))
    with open(os.path.join(b, "execute.md"), encoding="utf-8") as fh:  # a module is its own family: its plan carries the hotfix row too
        ctx.write("ho8/ai/ai-brain/modules/billing/execute.md", fh.read())
    decoy = hf_row(1, "pending", finding="DECOY")
    ctx.write("ho8/ai/ai-brain/modules/billing/hotfixes.md", "\n".join(
        ["# Hotfix log", "> Written only by `hotfix-log`. Last ID: H-001", ""] + HF_HEAD + [decoy, ""]) + "\n")
    dg = hf_digest(ctx)
    for how, cwd in (("root", ctx.path("ho8")), ("inside", f"{proj}/acme-hotfix")):
        r = ctx.run(b, "--module", "modules/billing", digest=dg, cwd=cwd)
        t.eq(r.rc, 0, how + " exit: " + r.err[:100] + r.out[:100])
        t.ok("DECOY" not in r.out, how + ": the decoy is not read")
        t.ok(HF_COUNTS in r.out, how + ": the root log's counts: " + str([x for x in r.lines if "otfix" in x or "OTFIX" in x]))
    r = ctx.run(b, "--devs", "--module", "modules/billing", digest=dg, cwd=ctx.root)
    t.has(r.out, "[acme-hotfix] findings: " + HF_COUNTS, "devs reads the root log")


def hf_lines(r):
    return [x for x in r.lines if "otfix" in x or "OTFIX" in x]


def case_hotfix_panel_uses_resolver(ctx, t):
    """A brain that is `<docs>/modules/<m>` (a session's brain link) shows the findings of `--brain <docs> --module modules/<m>`."""
    b, proj = hf_world(ctx, "ho11")
    hf_log(ctx, "ho11", HF_MIXED)
    for f in ("task.md", "execute.md"):
        with open(os.path.join(b, f), encoding="utf-8") as fh:
            ctx.write("ho11/ai/ai-brain/modules/billing/" + f, fh.read())
    dg = hf_digest(ctx)
    for how, cwd in (("root", ctx.path("ho11")), ("inside", f"{proj}/acme-hotfix")):
        a = ctx.run(os.path.join(b, "modules", "billing"), digest=dg, cwd=cwd)
        c = ctx.run(b, "--module", "modules/billing", digest=dg, cwd=cwd)
        t.eq(a.rc, 0, how + " module brain exit: " + a.err[:100])
        t.ok(HF_COUNTS in a.out and "none yet" not in a.out, how + ": the module brain shows the findings: " + str(hf_lines(a)))
        t.eq(hf_lines(a), hf_lines(c), how + ": same findings lines both ways")
    r = ctx.run(b, "--devs", "--module", "modules/billing", digest=dg, cwd=ctx.root)
    t.has(r.out, "[acme-hotfix] findings: " + HF_COUNTS, "devs reads the same log")
    # a refusal of the resolver is one ALERT line, never a traceback
    ctx.write("ho11/stray/task.md", "x\n")
    r = ctx.run(ctx.path("ho11/stray"), digest=dg, cwd=f"{proj}/acme-hotfix")
    t.ok("Traceback" not in r.err, "no traceback: " + r.err[:100])


def case_hotfix_panel_subfolder_docs(ctx, t):
    """`<repo>/docs/task.md` in a git repo: the log the hotfix-log CLI writes is the one the panel shows (it sits next to task.md)."""
    b, proj = hf_world(ctx, "ho12")
    repo = ctx.path("ho12/repo")
    for f in ("task.md", "execute.md"):
        with open(os.path.join(b, f), encoding="utf-8") as fh:
            ctx.write("ho12/repo/docs/" + f, fh.read())
    ctx.git(repo, "init", "-q", "-b", "main")
    ctx.git(repo, "add", "-A")
    ctx.git(repo, "commit", "-q", "-m", "init")
    docs = os.path.join(repo, "docs")
    env = dict(ctx.env, GIT_AUTHOR_NAME="Acme", GIT_AUTHOR_EMAIL="dev@example.com", GIT_COMMITTER_NAME="Acme", GIT_COMMITTER_EMAIL="dev@example.com")
    for args in (["init"], ["add", "--finding", "Total leaves out VAT"]):
        p = subprocess.run([sys.executable, "-B", os.path.join(HERE, "hotfix_log.py"), "--brain", docs, "--root", proj] + args,
                           capture_output=True, text=True, env=env, cwd=f"{proj}/acme-hotfix", timeout=60)
        t.eq(p.returncode, 0, "hotfix-log %s: %s" % (args[0], p.stderr[:120] + p.stdout[:80]))
    t.ok(os.path.isfile(os.path.join(docs, "hotfixes.md")) and not os.path.exists(os.path.join(repo, "hotfixes.md")), "the log sits next to task.md")
    dg = hf_digest(ctx)
    for how, cwd in (("root", ctx.path("ho12")), ("inside", f"{proj}/acme-hotfix")):
        r = ctx.run(docs, digest=dg, cwd=cwd)
        t.ok("1 pending" in r.out and "none yet" not in r.out, how + ": the panel shows the CLI's log: " + str(hf_lines(r)))


def case_hotfix_panel_unrelated_modules_folder(ctx, t):
    """`/x/modules/proj/docs/task.md`: `modules` is a folder name there, not a layout. The panel reads the log next to task.md, the one the
    hotfix-log CLI writes, and not a log at `/x`."""
    b, proj = hf_world(ctx, "ho13")
    docs = ctx.path("ho13/x/modules/proj/docs")
    for f in ("task.md", "execute.md"):
        with open(os.path.join(b, f), encoding="utf-8") as fh:
            ctx.write("ho13/x/modules/proj/docs/" + f, fh.read())
    ctx.git(docs, "init", "-q", "-b", "main")
    ctx.git(docs, "add", "-A")
    ctx.git(docs, "commit", "-q", "-m", "init")
    env = dict(ctx.env, GIT_AUTHOR_NAME="Acme", GIT_AUTHOR_EMAIL="dev@example.com", GIT_COMMITTER_NAME="Acme", GIT_COMMITTER_EMAIL="dev@example.com")
    for args in (["init"], ["add", "--finding", "Total leaves out VAT"]):
        p = subprocess.run([sys.executable, "-B", os.path.join(HERE, "hotfix_log.py"), "--brain", docs, "--root", proj] + args,
                           capture_output=True, text=True, env=env, cwd=f"{proj}/acme-hotfix", timeout=60)
        t.eq(p.returncode, 0, "hotfix-log %s: %s" % (args[0], p.stderr[:120] + p.stdout[:80]))
    t.ok(os.path.isfile(os.path.join(docs, "hotfixes.md")) and not os.path.exists(ctx.path("ho13/x/hotfixes.md")), "the CLI wrote next to task.md")
    dg = hf_digest(ctx)
    for how, cwd in (("root", ctx.path("ho13")), ("inside", f"{proj}/acme-hotfix")):
        r = ctx.run(docs, digest=dg, cwd=cwd)
        t.ok("1 pending" in r.out and "none yet" not in r.out, how + ": the panel shows the CLI's log: " + str(hf_lines(r)))


def case_hotfix_alert_is_cleaned(ctx, t):
    """The `ALERT hotfixes.md: ...` line carries the resolver's refusal, which names a path: direction marks and control bytes in that
    path never reach the terminal. A refusal needs a folder with a plan that the resolver then rejects, which a real brain cannot
    produce (the digest has read its task.md), so the resolver is replaced by one that refuses with a hostile path."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("status_digest_under_test", os.path.join(HERE, "status_digest.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fake = types.ModuleType("hotfix_log")

    class Refuse(Exception):
        pass
    fake.Refuse, fake.LogError = Refuse, type("LogError", (ValueError,), {})

    def refuse(_brain):
        raise Refuse("/x/m\u202eod\x1b[31m\u2066y is not a documents folder")
    fake.doc_root, fake.read_log = refuse, lambda _root: None
    saved = sys.modules.get("hotfix_log")
    sys.modules["hotfix_log"] = fake
    try:
        line = mod.hotfix_alert(mod.hotfix_log("/x"))
    finally:
        sys.modules.pop("hotfix_log") if saved is None else sys.modules.__setitem__("hotfix_log", saved)
    t.ok(bool(line) and line.startswith("ALERT hotfixes.md: ") and "documents folder" in line, "an ALERT line: %r" % line)
    t.eq([c for c in line or "" if c in HF_BIDI or ord(c) < 0x20 or 0x7f <= ord(c) <= 0x9f], [], "no direction mark or control byte in it")


def hf_v029(out):
    """0.29.0's output with only its `"version"` value raised to this script's (the one line a release bump changes in --json)."""
    with open(os.path.join(HERE, "status_digest.py"), encoding="utf-8") as fh:
        cur = re.search(r'^__version__ = "([^"]+)"', fh.read(), re.M).group(1)
    return out.replace('"version": "0.29.0"', '"version": "%s"' % cur, 1)


def hf_compare_029(ctx, t, name, b, proj, cwds):
    old = hf_old_digest(ctx)
    new = hf_digest(ctx)
    for mode, flags, cwd in cwds:
        a, c = ctx.run(b, *flags, digest=old, cwd=cwd), ctx.run(b, *flags, digest=new, cwd=cwd)
        t.ok(a.out != "" and a.rc == c.rc, name + " " + mode + ": both ran (exit %d / %d): %s" % (a.rc, c.rc, a.err[:60] + c.err[:60]))
        t.eq(c.out, hf_v029(a.out), name + " " + mode + " is byte for byte 0.29.0")


def case_no_hotfix_output_unchanged_more(ctx, t):
    """Byte for byte 0.29.0 on two more brains without a hotfix row: a legacy plan (Dev `main`) and a modules brain."""
    b, proj = hf_world(ctx, "ho9", sessions=MS_SESSIONS)
    hf_log(ctx, "ho9", HF_MIXED)
    hf_compare_029(ctx, t, "legacy", b, proj, (("--devs", ("--devs",), ctx.root), ("root", (), ctx.path("ho9")),
                                               ("--json", ("--json",), ctx.path("ho9"))))
    b2, proj2 = hf_world(ctx, "ho10", sessions=NM_SESSIONS)
    for f in ("task.md", "execute.md"):
        with open(os.path.join(b2, f), encoding="utf-8") as fh:
            ctx.write("ho10/ai/ai-brain/modules/billing/" + f, fh.read())
    hf_log(ctx, "ho10", HF_MIXED)
    hf_compare_029(ctx, t, "modules", b2, proj2, (("--devs", ("--devs", "--module", "modules/billing"), ctx.root),
                                                 ("root", ("--module", "modules/billing"), ctx.path("ho10")),
                                                 ("plain root", (), ctx.path("ho10"))))


def case_hotfix_folder_plan_has_errors(ctx, t):
    """`session-plan --check` fails (wave W2's Session cell hand-edited to the hotfix session (W1 is closed: no error)): inside the hotfix folder the digest keeps the
    HOTFIX view and adds one ALERT with the plan's first error, never a wave NEXT line; a Dev folder shows what it showed in 0.29.0."""
    b, proj = hf_world(ctx, "ho11")
    hf_log(ctx, "ho11", HF_MIXED)
    ex = os.path.join(b, "execute.md")
    with open(ex, encoding="utf-8") as fh:
        text = fh.read()
    bad = text.replace("| main | Acme-Quoter | H1 |", "| main | acme-hotfix | H1 |", 1)
    t.ok(bad != text, "the fixture edit applied")
    with open(ex, "w", encoding="utf-8") as fh:
        fh.write(bad)
    dg = hf_digest(ctx)
    j = json.loads(subprocess.run([sys.executable, os.path.join(os.path.dirname(dg), "session_plan.py"), "--brain", b, "--json"],
                                  capture_output=True, text=True, env=ctx.env).stdout or "{}")
    first = (j.get("errors") or [""])[0]
    t.ok(bool(first), "the plan reports an error: %r" % j.get("errors"))
    r = ctx.run(b, digest=dg, cwd=f"{proj}/acme-hotfix")
    t.eq(r.rc, 0, "exit: " + r.err[:100])
    t.ok(any(x.startswith("HOTFIX [acme-hotfix]") and HF_COUNTS in x for x in r.lines), "the HOTFIX view stays")
    t.eq([x for x in r.lines if x.startswith("ALERT")], ["ALERT session plan: " + first], "one ALERT line with the plan's first error")
    t.ok(not any(x.startswith(("NEXT", "PHASE")) for x in r.lines), "no wave NEXT / PHASE line for the hotfix session")
    t.ok(len(r.lines) <= 40 and r.lines[-1].startswith("DIGEST:"), "line cap, DIGEST last")
    d = ctx.run(b, digest=dg, cwd=f"{proj}/Acme-Quoter")
    t.ok(any(x.startswith("NEXT") for x in d.lines) and not any(x.startswith(("HOTFIX", "ALERT")) for x in d.lines),
         "a Dev folder is untouched: the plain digest, no alert: " + str(d.lines[-4:]))
    s = ctx.run(b, digest=dg, cwd=ctx.path("ho11"))
    t.ok(not any(x.startswith(("HOTFIX", "Hotfix")) for x in s.lines), "the root digest is untouched too")
    b2, proj2 = hf_world(ctx, "ho11b", sessions=NM_SESSIONS)  # no hotfix row: the same broken plan, 0.29.0 against this script
    with open(os.path.join(b2, "execute.md"), encoding="utf-8") as fh:
        text2 = fh.read()
    with open(os.path.join(b2, "execute.md"), "w", encoding="utf-8") as fh:
        fh.write(text2.replace("| main | Acme-Quoter | H1 |", "| main | Acme-Docs | H1 |", 1))
    hf_compare_029(ctx, t, "broken plan", b2, proj2, (("dev folder", (), f"{proj2}/Acme-Quoter"), ("root", (), ctx.path("ho11b"))))


def case_hotfix_panel_stale_session_plan(ctx, t):
    """A renovated brain kept an older session_plan.py (no hotfix lane) beside the 0.30 hotfix_log.py: the lazy import fails, and the panel says
    `Hotfix: log unavailable (<why>)` with the stale file as the reason, never a traceback and never the missing-file reason."""
    import importlib.util
    rel = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-prefix"], capture_output=True, text=True).stdout.strip()
    old = subprocess.run(["git", "-C", HERE, "show", "194bc7a:" + rel + "session_plan.py"], capture_output=True)
    if old.returncode:
        raise Skip("0.29.0 (194bc7a) is not in this checkout")
    d = ctx.path("stale-sp")
    os.makedirs(d)
    for f in ("brain_lock.py", "hotfix_log.py", "status_digest.py", "plan_audit.py", "session_workspace.py"):
        shutil.copy(os.path.join(HERE, f), d)
    with open(os.path.join(d, "session_plan.py"), "wb") as fh:
        fh.write(old.stdout)
    saved_mods, saved_path = {k: sys.modules.pop(k) for k in ("hotfix_log", "session_plan", "brain_lock", "status_digest") if k in sys.modules}, list(sys.path)
    sys.path.insert(0, d)
    try:
        spec = importlib.util.spec_from_file_location("status_digest_stale", os.path.join(d, "status_digest.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        h = mod.hotfix_log("/x")
        R = {"hotfix": {"view": "root", "state": h["state"], "alert": mod.hotfix_alert(h), "why": h.get("why"), "findings": "x",
                        "session": "acme-hotfix", "folder_missing": False, "to_planner_no_wave": []}}
        lines = mod.hotfix_lines(R, 0)
    finally:
        for k in ("hotfix_log", "session_plan", "brain_lock", "status_digest"):
            sys.modules.pop(k, None)
        sys.modules.update(saved_mods)
        sys.path[:] = saved_path
    t.eq(h["state"], "unavailable", "the log is unavailable")
    t.ok(len(lines) == 1 and lines[0].startswith("Hotfix: log unavailable (") and "session_plan.py" in lines[0] and "0.30.0" in lines[0],
         "the panel line names the stale session_plan.py: %r" % lines)


CASES = [
    ("hotfix-folder-plan-has-errors", case_hotfix_folder_plan_has_errors),
    ("hotfix-panel-stale-session-plan", case_hotfix_panel_stale_session_plan),
    ("hotfix-only-devs-panel", case_hotfix_only_devs_panel),
    ("session-name-case", case_session_name_case),
    ("hotfix-name-case", case_hotfix_name_case),
    ("hotfix-only-root-digest", case_hotfix_only_root_digest),
    ("hotfix-only-inside-folder", case_hotfix_only_inside_folder),
    ("hotfix-log-control-bytes-stripped", case_hotfix_log_control_bytes_stripped),
    ("hotfix-log-bidi-stripped", case_hotfix_log_bidi_stripped),
    ("hotfix-lane-without-folder", case_hotfix_lane_without_folder),
    ("hotfix-session-renamed", case_hotfix_session_renamed),
    ("hotfix-modules-root-log", case_hotfix_modules_root_log),
    ("hotfix-panel-uses-resolver", case_hotfix_panel_uses_resolver),
    ("hotfix-panel-subfolder-docs", case_hotfix_panel_subfolder_docs),
    ("hotfix-panel-unrelated-modules-folder", case_hotfix_panel_unrelated_modules_folder),
    ("hotfix-alert-is-cleaned", case_hotfix_alert_is_cleaned),
    ("no-hotfix-output-unchanged-more", case_no_hotfix_output_unchanged_more),
    ("en_template_exact", case_en_template_exact),
    ("es_aliases", case_es_aliases),
    ("suffix_mixed_order", case_suffix_mixed_order),
    ("marker_in_bold_and_backticks", case_marker_in_bold_and_backticks),
    ("malformed_rows", case_malformed_rows),
    ("second_table_in_section", case_second_table_in_section),
    ("glyph_tags", case_glyph_tags),
    ("non_wid_ids", case_non_wid_ids),
    ("placeholder_headings", case_placeholder_headings),
    ("pending_table_que_bloquea", case_pending_table_que_bloquea),
    ("pending_table_item_dueno", case_pending_table_item_dueno),
    ("pending_checklist", case_pending_checklist),
    ("pending_logbook_fallback", case_pending_logbook_fallback),
    ("no_logbook_section", case_no_logbook_section),
    ("no_task_md", case_no_task_md),
    ("html_comment_preamble", case_html_comment_preamble),
    ("worktree_git_file", case_worktree_git_file),
    ("line_cap", case_line_cap),
    ("module", case_module),
    ("deps", case_deps),
    ("usage_error", case_usage_error),
    ("artifacts", case_artifacts),
    ("mixed_glyph_rows", case_mixed_glyph_rows),
    ("heading_wave_longest_match", case_heading_wave_longest_match),
    ("logbook_signals", case_logbook_signals),
    ("pending_unrecognised", case_pending_unrecognised),
    ("hardening", case_hardening),
    ("audit_round3", case_audit_round3),
    ("pending_mr_row", case_pending_mr_row),
    ("main_metric_ok", case_main_metric_ok),
    ("main_warn_compactions", case_main_warn_compactions),
    ("main_warn_bash", case_main_warn_bash),
    ("main_multi_phase", case_main_multi_phase),
    ("main_es_aliases", case_main_es_aliases),
    ("phase_after_a", case_phase_after_a),
    ("phase_after_failed_gate", case_phase_after_failed_gate),
    ("phase_none_after_d", case_phase_none_after_d),
    ("no_handoffs_unchanged", case_no_handoffs_unchanged),
    ("prompt_pending", case_prompt_pending),
    ("prompt_named", case_prompt_named),
    ("prompt_legacy", case_prompt_legacy),
    ("prompt_missing", case_prompt_missing),
    ("prompts_line", case_prompts_line),
    ("prompts_line_in_phase_prompts", case_prompts_line_in_phase_prompts),
    ("prompt_launch", case_prompt_launch),
    ("prompt_real_launch_and_keywords", case_prompt_real_launch_and_keywords),
    ("spend_and_labels", case_spend_and_labels),
    ("mrs_unavailable", case_mrs_unavailable),
    ("mrs_listed", case_mrs_listed),
    ("stale", case_stale),
    ("audit_ok", case_audit_ok),
    ("audit_blocked", case_audit_blocked),
    ("audit_stale_next_wave", case_audit_stale_next_wave),
    ("audit_stale_other_wave", case_audit_stale_other_wave),
    ("audit_script_absent", case_audit_script_absent),
    ("audit_legacy_protocol", case_audit_legacy_protocol),
    ("phase_first_wave_no_handoff", case_phase_first_wave_no_handoff),
    ("phase_moves_to_next_wave", case_phase_moves_to_next_wave),
    ("prompt_heading_glyphs", case_prompt_heading_glyphs),
    ("stale_scoped_to_module", case_stale_scoped_to_module),
    ("prompt_real_templates", case_prompt_real_templates),
    ("active_wave_by_map_order", case_active_wave_by_map_order),
    ("phase_retry", case_phase_retry),
    ("audit_real_script", case_audit_real_script),
    ("audit_unavailable", case_audit_unavailable),
    ("audit_slow_but_bounded", case_audit_slow_but_bounded),
    ("golden_single_session", case_golden_single_session),
    ("lanes_phase_spend_stale", case_lanes_phase_spend_stale),
    ("lanes_no_untagged_commit_stale", case_lanes_no_untagged_commit_stale),
    ("lanes_session_flag_and_cwd", case_lanes_session_flag_and_cwd),
    ("lanes_waiting_treats_closed_waves_as_done", case_lanes_waiting_treats_closed_waves_as_done),
    ("lanes_cwd_under_any_root", case_lanes_cwd_under_any_root),
    ("lanes_prompt", case_lanes_prompt),
    ("lanes_real_templates", case_lanes_real_templates),
    ("lanes_fallback", case_lanes_fallback),
    ("planner_plan_line_from_latest_row", case_planner_plan_line_from_latest_row),
    ("planner_digest", case_planner_digest),
    ("planner_prompt", case_planner_prompt),
    ("planner_old_brain_unchanged", case_planner_old_brain_unchanged),
    ("planner_plan_line_out_of_date", case_planner_plan_line_out_of_date),
    ("planner_hostile_row", case_planner_hostile_row),
    ("session_model_planner_at_the_project_root", case_session_model_planner_at_the_project_root),
    ("session_model_legacy_planner_unchanged", case_session_model_legacy_planner_unchanged),
    ("devs_two_devs_different_states", case_devs_two_devs_different_states),
    ("devs_no_upstream_counts_every_local_commit", case_devs_no_upstream_counts_every_local_commit),
    ("devs_alerts_for_originals", case_devs_alerts_for_originals),
    ("devs_behind_is_not_an_alert", case_devs_behind_is_not_an_alert),
    ("devs_fetch_age", case_devs_fetch_age),
    ("devs_missing_folder", case_devs_missing_folder),
    ("devs_folder_spelled_another_way", case_devs_folder_spelled_another_way),
    ("devs_missing_repo", case_devs_missing_repo),
    ("devs_broken_repo", case_devs_broken_repo),
    ("devs_mr_found", case_devs_mr_found),
    ("devs_mr_cli_absent", case_devs_mr_cli_absent),
    ("devs_mr_not_logged_in_or_offline", case_devs_mr_not_logged_in_or_offline),
    ("devs_mr_cli_hanging", case_devs_mr_cli_hanging),
    ("devs_legacy_plan", case_devs_legacy_plan),
    ("devs_implicit_plan", case_devs_implicit_plan),
    ("devs_same_panel_from_any_cwd", case_devs_same_panel_from_any_cwd),
    ("devs_writes_nothing", case_devs_writes_nothing),
    ("devs_flags", case_devs_flags),
    ("devs_json", case_devs_json),
    ("devs_without_siblings", case_devs_without_siblings),
    ("devs_subject_cut_to_fit", case_devs_subject_cut_to_fit),
    ("devs_hidden_and_untracked_changes_count", case_devs_hidden_and_untracked_changes_count),
    ("devs_original_that_cannot_be_compared_is_an_alert", case_devs_original_that_cannot_be_compared_is_an_alert),
    ("devs_stashes_and_old_local_branches_are_information", case_devs_stashes_and_old_local_branches_are_information),
    ("devs_local_path_remotes_are_skipped_silently", case_devs_local_path_remotes_are_skipped_silently),
    ("devs_no_mr_lookup_on_the_default_branch_and_no_fork_prs", case_devs_no_mr_lookup_on_the_default_branch_and_no_fork_prs),
    ("devs_handoff_is_found_by_its_wave_phase_name", case_devs_handoff_is_found_by_its_wave_phase_name),
    ("devs-panel-hotfix-entry", case_devs_panel_hotfix_entry),
    ("root-digest-hotfix-line", case_root_digest_hotfix_line),
    ("root-digest-planner-queue", case_root_digest_planner_queue),
    ("inside-hotfix-folder", case_inside_hotfix_folder),
    ("hotfix-no-log-file", case_hotfix_no_log_file),
    ("hotfix-log-malformed", case_hotfix_log_malformed),
    ("no-hotfix-output-unchanged", case_no_hotfix_output_unchanged),
]


GROUPS = {"hotfix": ["devs-panel-hotfix-entry", "root-digest-hotfix-line", "root-digest-planner-queue", "inside-hotfix-folder",
                     "hotfix-no-log-file", "hotfix-log-malformed", "no-hotfix-output-unchanged", "hotfix-only-devs-panel",
                     "hotfix-only-root-digest", "hotfix-only-inside-folder", "hotfix-log-control-bytes-stripped", "hotfix-log-bidi-stripped",
                     "hotfix-lane-without-folder", "hotfix-session-renamed", "hotfix-modules-root-log", "hotfix-panel-uses-resolver", "hotfix-panel-subfolder-docs",
                     "hotfix-panel-unrelated-modules-folder", "hotfix-alert-is-cleaned", "hotfix-name-case", "no-hotfix-output-unchanged-more"]}  # --only hotfix runs the lane's cases


def run_case(fn, digest, keep):
    root = os.path.realpath(tempfile.mkdtemp(prefix="digest-selftest-"))
    t = Check()
    try:
        fn(Ctx(digest, root), t)
        verdict, why = ("FAIL", "; ".join(p[:140] for p in t.problems[:8])) if t.problems else ("PASS", "")
    except Skip as s:
        verdict, why = "SKIP", str(s)
    except Exception as exc:  # a broken harness or a crashing digest is a failure, not a crash
        verdict, why = "FAIL", f"harness error: {exc!r}"
    finally:
        if keep:
            print(f"  kept {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)
    return verdict, why


MUTANTS = {"warn-threshold": (">= 2", ">= 99", "> 25", "> 9999"),
           "planner-scope": ("at_planner and", "not at_planner and", "\0", "\0"),
           "plan-line": ("trim < 4", "trim < 0", "\0", "\0"),
           "hidden-changes": ("len(hidden(path))", "0", "\0", "\0"),
           "untracked-all": (", '--untracked-files=all'", "", "\0", "\0"),
           "no-origin-alert": ("st['vs'] is None", "False", "\0", "\0"),
           "default-branch-no-mr": ("!= states[p].get('default')", "!= None", "\0", "\0"),
           "fork-prs": ("it.get('isCrossRepository')", "False", "\0", "\0"),
           "local-remote": ("None if not host else 'gh'", "'gh'", "\0", "\0")}


def mutation(digest, keep):
    """Copy the digest, neutralise each `# MUTATION-KEY: <name>` line, re-run the suite: it must FAIL."""
    with open(digest, encoding="utf-8") as fh:
        src = fh.read().split("\n")
    bad = 0
    for name, (a1, b1, a2, b2) in MUTANTS.items():
        idx = [i for i, x in enumerate(src) if x.rstrip().endswith("# MUTATION-KEY: " + name)]
        if len(idx) != 1:
            print(f"SURVIVED {name}: marker found {len(idx)} times")
            bad += 1
            continue
        if a1 not in src[idx[0]]:  # a pattern that no longer matches would mutate nothing and survive for the wrong reason
            print(f"SURVIVED {name}: pattern {a1!r} not on its line")
            bad += 1
            continue
        mut = list(src)
        mut[idx[0]] = mut[idx[0]].replace(a1, b1).replace(a2, b2)
        d = tempfile.mkdtemp(prefix="digest-mutant-")
        path = os.path.join(d, "status_digest.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(mut))
        shutil.copy(os.path.join(HERE, "plan_audit.py"), d) if os.path.isfile(os.path.join(HERE, "plan_audit.py")) else None
        fails = sum(run_case(fn, path, keep)[0] == "FAIL" for _, fn in CASES)
        shutil.rmtree(d, ignore_errors=True)
        print(f"KILLED {name} ({fails} cases failed)" if fails else f"SURVIVED {name}")
        bad += not fails
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description="Behavioural tests for status_digest.py")
    ap.add_argument("--digest", default=os.path.join(HERE, "status_digest.py"))
    ap.add_argument("--only", help="run a single case by name")
    ap.add_argument("--keep", action="store_true", help="leave the temp trees on disk")
    ap.add_argument("--mutation", action="store_true", help="neutralise the MUTATION-KEY lines one by one; the suite must fail")
    args = ap.parse_args()
    digest = os.path.abspath(os.path.expanduser(args.digest))
    if not os.path.isfile(digest):
        print(f"digest not found: {digest}")
        return 2
    if args.mutation:
        return mutation(digest, args.keep)
    cases = [c for c in CASES if not args.only or c[0] == args.only or (args.only in GROUPS and c[0] in GROUPS[args.only])
             or (args.only not in {n for n, _ in CASES} and args.only in c[0])]
    if not cases:
        print(f"unknown case {args.only!r}; known: {', '.join(n for n, _ in CASES)}")
        return 2
    tally = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    for name, fn in cases:
        verdict, why = run_case(fn, digest, args.keep)
        tally[verdict] += 1
        print(f"{verdict} {name}" + (f" — {why}" if why else ""))
    print(f"{tally['PASS']} PASS · {tally['FAIL']} FAIL · {tally['SKIP']} SKIP (of {len(cases)})")
    return 1 if tally["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
