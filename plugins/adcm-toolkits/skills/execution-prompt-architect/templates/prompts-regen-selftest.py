#!/usr/bin/env python3
"""prompts-regen-selftest - behavioural tests for prompts-regen.py (stdlib only).

Usage:
  python3 prompts-regen-selftest.py [--script PATH] [--only NAME] [--keep]

Builds one throwaway `tempfile` tree per case: a `bin/` dir holding a COPY of the script (plus plan_audit.py)
and a minimal stand-in `prompts-html.tmpl` that honours the v7 template contract, so the suite never depends
on the real template's CSS or renderer; a brain dir holding execute.md (and task.md where needed); and a
session-plan JSON handed over with `--session-json` (the subprocess path is tested with a stub
`session_plan.py`). The script runs as a subprocess and prints `PASS|FAIL|SKIP <case> [- why]`.

Asserted: the `prompts-data` JSON blob (waves, phases, `open`, `cd`, deliveries, `--closed summary|full`,
project name precedence, the embedded plan) and the contract hooks only (`<html lang>`, `{{PROJECT_NAME}}`,
the `shell v7` marker before `<style>`, sections intro/timeline/picker, the blob's escaping), plus the CLI:
--init, --check (bytes; lists the waves whose JSON changed), two runs byte-identical, v1-v4 pages rebuilt
whole, v5/v7 pages accepted (a v5 shell is refreshed to v7), a wave with no §7 block rendered as "needs planning"
(warning on stderr, exit 0, no `## 7.` still aborts), the deduplicated line table (round trip), zero-width and null-session waves, the plan-audit gate and the session-plan gate (errors, sibling missing).

Fixtures use `### Wave <ID> — <title> — <glyph> <status text>`; names are Acme-... only. --keep leaves the temp trees.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
STATUS = {"✅": "✅ DONE", "☐": "☐ pending", "🔄": "🔄 IN PROGRESS", "⛔": "⛔ BLOCKED"}
BIG = "".join(f"lorem ipsum {i} dolor sit amet consectetur\n" for i in range(700))  # ~30 KB prompt body of distinct lines (the page dedups repeats)

STAND_IN = """<!-- stand-in doc comment mentioning {{DATA_JSON}} and {{PROJECT_NAME}}: never part of the page -->
<!DOCTYPE html>
<html lang="{{LANG}}">
<head><meta charset="utf-8"><title>Prompts {{PROJECT_NAME}}</title>
<!-- prompts-html shell v7 -->
<style>body{margin:0}</style></head>
<body><h1>{{PROJECT_NAME}}</h1>
<section id="intro"></section><section id="timeline"></section><section id="picker"></section>
<script type="application/json" id="prompts-data">{{DATA_JSON}}</script>
</body></html>
"""
STUB_PLAN_PY = """import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.stdout.write(open(os.path.join(here, 'stub-plan.json'), encoding='utf-8').read())
sys.exit(int(os.environ.get('STUB_RC', '0')))
"""


class Skip(Exception):
    pass


# ------------------------------------------------------------------ harness
class R:
    def __init__(self, p):
        self.rc, self.out, self.err = p.returncode, p.stdout, p.stderr
        self.text = p.stdout + p.stderr


def implicit_plan(ids, **over):
    plan = {"implicit": True, "max_sessions": None, "root": "~/acme", "errors": [], "warnings": [], "total": len(ids),
            "sessions": [{"id": "Acme", "goal": "", "repos": [], "preview": None, "cwd": "~/acme/brain", "lane": 0}],
            "milestones": [],
            "waves": [{"id": w, "title": "", "session": "Acme", "milestone": None, "duration": 1, "start": n, "end": n + 1,
                       "deps": [], "waits": [], "status": "☐", "ready": True, "cwd": "~/acme/brain"}
                      for n, w in enumerate(ids)],
            "edges": []}
    plan.update(over)
    return plan


class Ctx:
    def __init__(self, script, root):
        self.root = root
        self.env = dict(os.environ)
        self.env.update({"PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "HOME": root})
        self.bin = os.path.join(root, "bin")
        os.makedirs(self.bin)
        self.script = os.path.join(self.bin, "prompts-regen.py")
        shutil.copyfile(script, self.script)
        for sib in ["plan_audit.py"] + [os.path.basename(p) for p in glob.glob(os.path.join(HERE, "brain_lock.py"))]:
            if os.path.isfile(os.path.join(HERE, sib)):
                shutil.copyfile(os.path.join(HERE, sib), os.path.join(self.bin, sib))
        with open(os.path.join(self.bin, "prompts-html.tmpl"), "w", encoding="utf-8") as fh:
            fh.write(STAND_IN)

    def path(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def write(self, rel, content):
        p = self.path(rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(content)
        return p

    def read(self, rel):
        p = self.path(rel)
        if not os.path.isfile(p):
            return ""
        with open(p, encoding="utf-8") as fh:
            return fh.read()

    def brain(self, name, execute_md, task_md=None):
        os.makedirs(self.path(name), exist_ok=True)
        self.write(f"{name}/execute.md", execute_md)
        if task_md is not None:
            self.write(f"{name}/task.md", task_md)
        return self.path(name)

    def run(self, ids, out, brain, *flags, script=None, plan="auto"):
        cmd = [sys.executable, script or self.script, ids, self.path(out), "--brain", brain] + list(flags)
        if plan == "auto":
            plan = implicit_plan(ids.split(","))
        if plan is not None:
            cmd += ["--session-json", self.write("plan.json", json.dumps(plan))]
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=self.env, cwd=self.root, timeout=60)
        return R(p)


class Check:
    def __init__(self):
        self.problems = []

    def ok(self, cond, what):
        if not cond:
            self.problems.append(what)

    def eq(self, got, want, what):
        if got != want:
            self.problems.append(f"{what}: got {got!r}, want {want!r}")

    def has(self, hay, needle, what):
        if needle not in (hay or ""):
            self.problems.append(f"{what}: {needle!r} not in {(hay or '')[:80]!r}")

    def lacks(self, hay, needle, what):
        if needle in (hay or ""):
            self.problems.append(f"{what}: {needle!r} must not be present")


# ------------------------------------------------------------------ fixtures
def fence(body):
    return "```text\n" + body + "\n```"


def wave(wid, title, glyph, *parts, word="Wave", status=None):
    """One §7 block. A part is a body string (headingless fence) or (heading, body)."""
    out = [f"### {word} {wid} — {title} — {status or STATUS[glyph]}"]
    for part in parts:
        if isinstance(part, tuple):
            out.append(part[0])
            out.append(fence(part[1]))
        else:
            out.append(fence(part))
    return "\n\n".join(out)


def execute_md(*blocks):
    return ("# Acme — Execution protocol\n\n## 1. Intro\n\nProtocol text.\n\n"
            "## 7. Wave prompts (instantiated, copy-paste)\n\n" + "\n\n".join(blocks) + "\n")


def v4_page(project="Acme", cards=(), extra=""):
    """A pre-v5 page: shell v4 marker, `<title>Prompts X</title>`, one old card per (id, tid, title)."""
    body = "".join(f'<section class="card" id="{i}">\n<header class="card-h"><div><span class="tid">{t}</span> '
                   f'<span class="badge pending">☐</span>\n<h2>{h}</h2></div></header>\n</section>\n' for i, t, h in cards)
    return (f'<!DOCTYPE html><html lang="es"><head><title>Prompts {project}</title>\n<!-- prompts-html shell v4 -->\n'
            f'<style>body{{margin:0}}</style></head><body>{extra}<main>{body}</main></body></html>\n')


# ------------------------------------------------------------------ output helpers
BLOB = re.compile(r'<script type="application/json" id="prompts-data">(.*?)</script>', re.S)


def raw_blob(text):
    m = BLOB.search(text or "")
    return json.loads(m.group(1)) if m else None


def decode(d):
    """The blob with every delivery's `t` indexes joined back into `text` through the page-wide `lines` table
    (what the page's browser code does), and the table itself dropped: old assertions read `heading`/`text`."""
    if d is None:
        return None
    d = json.loads(json.dumps(d))
    lines = d.pop("lines", [])
    for w in d.get("waves", []):
        for ph in w.get("phases", []):
            for x in ph.get("deliveries", []):
                if "t" in x:
                    x["text"] = "\n".join(lines[i] for i in x.pop("t"))
    return d


def blob(text):
    return decode(raw_blob(text))


def W(d, wid):
    return next((w for w in (d or {}).get("waves", []) if w["id"] == wid), None)


def texts(w):
    return [x["text"] for ph in w["phases"] for x in ph["deliveries"]]


def build(ctx, ids, md, name="brain", out="prompts.html", *flags, plan="auto"):
    r = ctx.run(ids, out, ctx.brain(name, md), "--init", *flags, plan=plan)
    t = ctx.read(out)
    return r, blob(t), t


# ------------------------------------------------------------------ cases
def case_contract_hooks(ctx, t):
    r, d, out = build(ctx, "W1", execute_md(wave("W1", "Alpha", "☐", "B")), "brain", "prompts.html", "--lang", "en",
                      "--project", "Acme <Q> & Co")
    t.eq(r.rc, 0, "exit code: " + r.text[:120])
    t.has(out, '<html lang="en">', "{{LANG}} substituted")
    t.has(out, "<title>Prompts Acme &lt;Q&gt; &amp; Co</title>", "{{PROJECT_NAME}} substituted, HTML-escaped")
    t.ok(re.search(r"<!-- prompts-html shell v7 -->\s*<style>", out) is not None, "shell marker right before <style>")
    for sec in ("intro", "timeline", "picker"):
        t.has(out, f'id="{sec}"', f"section {sec}")
    t.lacks(out, "{{", "no placeholder left")
    t.lacks(out, "stand-in doc comment", "the template's leading doc comment is not part of the page")
    t.eq(len(BLOB.findall(out)), 1, "exactly one data blob")
    raw = raw_blob(out)
    t.eq((raw["v"], raw["lang"], raw["project"]), (7, "en", "Acme <Q> & Co"), "blob header")
    t.eq(list(raw), ["v", "lang", "project", "plan", "lines", "waves"], "blob key order")
    t.eq(d["plan"], implicit_plan(["W1"]), "the session plan is embedded as given")


def case_ids_lowercase_suffix(ctx, t):
    md = execute_md(wave("W2a", "A", "✅", "BODY-A <1> & x"), wave("W2b", "B", "☐", "BODY-B"), wave("W2", "C", "🔄", "BODY-C"))
    r, d, out = build(ctx, "W2a,W2b,W2", md, "brain", "prompts.html", "--closed", "full")
    t.eq(r.rc, 0, "exit code")
    t.eq([w["id"] for w in d["waves"]], ["W2a", "W2b", "W2"], "three distinct waves, in list order")
    t.eq([w["status"] for w in d["waves"]], ["✅", "☐", "🔄"], "own statuses")
    t.eq([texts(W(d, i)) for i in ("W2a", "W2b", "W2")], [["BODY-A <1> & x"], ["BODY-B"], ["BODY-C"]],
         "each wave keeps its own prompt (full)")
    t.eq([W(d, i)["title"] for i in ("W2a", "W2b", "W2")], ["A", "B", "C"], "titles")
    t.eq(W(d, "W2")["phases"][0]["p"], None, "legacy wave: one phase with p null")
    t.eq(W(d, "W2")["open"], None, "legacy wave: open null")


def case_multi_delivery(ctx, t):
    md = execute_md(
        wave("W3", "Gamma", "☐", "BODY-W3"),
        wave("W4", "Delta", "☐", ("## Entrega 1 — backend", "BODY-W4-A"), ("## Entrega 2 — frontend", "BODY-W4-B")),
        "## Notas\n\nNotes about W4.\n\n" + fence("NOTES-FENCE-MARKER"),
        wave("W5", "Omega", "☐", "BODY-W5"),
        "## 8. Apéndice\n\n" + fence("APPENDIX-FENCE-MARKER"))
    r, d, out = build(ctx, "W3,W4,W5", md)
    t.eq(r.rc, 0, "exit code")
    t.eq(W(d, "W4")["phases"][0]["deliveries"],
         [{"heading": "Entrega 1 — backend", "text": "BODY-W4-A"}, {"heading": "Entrega 2 — frontend", "text": "BODY-W4-B"}],
         "W4: one delivery per heading, in order")
    t.eq(W(d, "W3")["phases"][0]["deliveries"], [{"heading": None, "text": "BODY-W3"}], "W3: one headingless delivery")
    t.eq(texts(W(d, "W5")), ["BODY-W5"], "W5 is not affected by the appendix")
    t.lacks(out, "NOTES-FENCE-MARKER", "a following `## Notas` fence is not absorbed")
    t.lacks(out, "APPENDIX-FENCE-MARKER", "a following `## 8.` fence is not absorbed")


def case_bold_status(ctx, t):
    md = execute_md(wave("W3", "F", "🔄", "BODY-F", status="🔄 **IN PROGRESS** (phase 2)"))
    r, d, out = build(ctx, "W3", md)
    t.eq(r.rc, 0, "exit code")
    t.eq(W(d, "W3")["status"], "🔄", "wave glyph")
    t.ok(W(d, "W3")["phases"][0]["status"].startswith("🔄"), "phase status text starts with its glyph")


def case_leading_nontext_fence(ctx, t):
    body1 = "BODY-W1 prompt\n## SCOPE inside the prompt\nitem"
    md = execute_md("### Wave W1 — Alpha — ☐ pending\n\nSetup first:\n\n```bash\n## not a heading, inside a fence\necho hi\n```\n\n"
                    + fence(body1), wave("W2", "Beta", "☐", "BODY-W2"))
    r, d, out = build(ctx, "W1,W2", md)
    t.eq(r.rc, 0, "exit code")
    t.eq(texts(W(d, "W1")), [body1], "W1: the ```text prompt, whole")
    t.lacks(out, "echo hi", "the ```bash block is not the prompt")
    t.eq(texts(W(d, "W2")), ["BODY-W2"], "W2 not affected by W1's fences")


def case_summary_promptless_from_wave_map(ctx, t):
    task = ("# Acme — Task tracker\n\n## Wave map\n\n"
            "| Status | Wave | Tasks | Gate | Skills | Base branch | Depends on |\n|---|---|---|---|---|---|---|\n"
            "| ✅ | **W1** | T-W1-1 | — | acme-ctx | main | — |\n| ☐ | **W2** | T-W2-1 | — | acme-ctx | main | W1 |\n")
    md = execute_md("### Wave W1 — Alpha\n\nExecuted under a previous flow.", wave("W2", "Beta", "☐", "BODY-W2"))
    r = ctx.run("W1,W2", "prompts.html", ctx.brain("b", md, task), "--init")
    t.eq(r.rc, 0, "exit code")
    d = blob(ctx.read("prompts.html"))
    t.eq((W(d, "W1")["status"], W(d, "W1")["phases"][0]["status"]), ("✅", "✅"), "W1 takes ✅ from the wave map")
    t.eq(W(d, "W1")["phases"][0]["deliveries"], [], "W1: no prompt")
    t.eq(texts(W(d, "W2")), ["BODY-W2"], "W2 (pending) keeps its prompt")


def case_closed_summary(ctx, t):
    md = execute_md(
        wave("W1", "Alpha", "✅", "BODY-W1-MARKER\n" + BIG),
        wave("W2", "Beta", "✅", ("## Entrega 1 — a", "BODY-W2-A"), ("## Entrega 2 — b", "BODY-W2-B")),
        wave("W3", "Gamma", "☐", "BODY-W3"), wave("W4", "Delta", "🔄", "BODY-W4"), wave("W5", "Omega", "⛔", "BODY-W5"))
    ids = "W1,W2,W3,W4,W5"
    r, ds, summ = build(ctx, ids, md, "b-summary", "summary.html")
    t.eq(r.rc, 0, "exit code (default)")
    t.eq([w["status"] for w in ds["waves"]], ["✅", "✅", "☐", "🔄", "⛔"], "every wave stays listed with its status")
    for wid in ("W1", "W2"):
        ph = W(ds, wid)["phases"][0]
        t.eq((ph["deliveries"], ph["collapsed"]), ([], True), f"{wid} (done): deliveries [] and collapsed")
    t.lacks(summ, "BODY-W1-MARKER", "closed W1 prompt is not inlined")
    for wid, body in (("W3", "BODY-W3"), ("W4", "BODY-W4"), ("W5", "BODY-W5")):
        t.eq((texts(W(ds, wid)), W(ds, wid)["phases"][0]["collapsed"]), ([body], False), f"{wid} keeps its prompt")
    r, _, explicit = build(ctx, ids, md, "b-explicit", "explicit.html", "--closed", "summary")
    t.ok(explicit == summ, "--closed summary is the default (byte-identical)")
    r, df, full = build(ctx, ids, md, "b-full", "full.html", "--closed", "full")
    t.eq(r.rc, 0, "exit code (--closed full)")
    t.eq(texts(W(df, "W1")), ["BODY-W1-MARKER\n" + BIG], "full: done W1 keeps its prompt")
    t.eq(texts(W(df, "W2")), ["BODY-W2-A", "BODY-W2-B"], "full: done W2 keeps both deliveries")
    t.eq([w["status"] for w in df["waves"]], [w["status"] for w in ds["waves"]], "statuses are the same in full and summary")
    t.ok(len(summ) + 20000 < len(full), f"summary page is much smaller than full ({len(summ)} vs {len(full)} bytes)")
    open_md = execute_md(wave("W1", "Alpha", "☐", "BODY-A"), wave("W2", "Beta", "🔄", "BODY-B"))
    _, _, s_out = build(ctx, "W1,W2", open_md, "b-open-s", "open-s.html", "--closed", "summary")
    _, _, f_out = build(ctx, "W1,W2", open_md, "b-open-f", "open-f.html", "--closed", "full")
    t.ok(bool(s_out) and s_out == f_out, "with no done wave, summary == full byte-for-byte")


def case_init_template_missing(ctx, t):
    bare = ctx.path("bare")
    os.makedirs(bare)
    script = os.path.join(bare, "prompts-regen.py")
    shutil.copyfile(ctx.script, script)  # a copy: the template next to the original must not be found
    brain = ctx.brain("b", execute_md(wave("W1", "Alpha", "☐", "BODY")))
    r = ctx.run("W1", "prompts.html", brain, "--init", script=script)
    t.eq(r.rc, 2, "exit code when prompts-html.tmpl is missing")
    t.lacks(r.text, "Traceback", "no traceback")
    t.has(r.text, "prompts-html.tmpl", "the message names the missing template")
    t.ok(not os.path.exists(ctx.path("prompts.html")), "no output file is created")


def case_init_cases(ctx, t):
    brain = ctx.brain("b", execute_md(wave("W1", "Alpha", "☐", "BODY")))
    r = ctx.run("W1", "prompts.html", brain, "--init", "--check")
    t.ok(r.rc != 0, f"--init --check on a missing output is not 'up to date', exit {r.rc}")
    t.ok(not os.path.exists(ctx.path("prompts.html")), "--check never creates the output (even with --init)")
    t.lacks(r.text, "Traceback", "no traceback")
    r = ctx.run("W1", "prompts.html", brain)
    t.eq(r.rc, 1, "no --init and no output: exit 1")
    t.has(r.text, "--init", "the message points at --init")
    t.ok(not os.path.exists(ctx.path("prompts.html")), "nothing written without --init")
    r = ctx.run("W1", "sub/dir/prompts.html", brain, "--init")
    t.eq(r.rc, 0, "--init creates missing directories")
    t.has(r.out, "--init: materialized", "the run says it materialized the page")
    t.ok(blob(ctx.read("sub/dir/prompts.html")) is not None, "page has a blob")


def case_check_idempotent(ctx, t):
    md = execute_md(wave("W2a", "A", "✅", "BODY-A"), wave("W2b", "B", "☐", "BODY-B"), wave("W2", "C", "🔄", "BODY-C"),
                    wave("W4", "D", "☐", ("## Entrega 1 — x", "BODY-D1"), ("## Entrega 2 — y", "BODY-D2")))
    ids = "W2a,W2b,W2,W4"
    brain = ctx.brain("b", md)
    t.eq(ctx.run(ids, "prompts.html", brain, "--init").rc, 0, "first build exit code")
    first = ctx.read("prompts.html")
    t.eq(ctx.run(ids, "prompts.html", brain, "--check").rc, 0, "--check right after a build is 0")
    t.eq(ctx.run(ids, "prompts.html", brain).rc, 0, "rebuild exit code")
    t.ok(ctx.read("prompts.html") == first, "two runs are byte-identical")
    # change one wave's prompt: --check is 1 and names exactly that wave
    ctx.write("b/execute.md", md.replace("BODY-B", "BODY-B-CHANGED"))
    r = ctx.run(ids, "prompts.html", brain, "--check")
    t.eq(r.rc, 1, "--check is 1 after a change")
    t.has(r.text, "['W2b']", "--check lists only the wave whose JSON object changed")
    t.ok(ctx.read("prompts.html") == first, "--check writes nothing")
    t.eq(ctx.run(ids, "prompts.html", brain).rc, 0, "rebuild after the change")
    t.eq(ctx.run(ids, "prompts.html", brain, "--check").rc, 0, "--check is 0 again")
    ctx.write("b/execute.md", ctx.read("b/execute.md") + "\n### Wave W6 — E — ☐ pending\n\n" + fence("BODY-E") + "\n")
    t.eq(ctx.run(ids + ",W6", "prompts.html", brain, "--check").rc, 1, "--check is 1 once a wave is added")
    # a byte-level difference outside any wave is still stale
    ctx.write("prompts.html", ctx.read("prompts.html") + "\n")
    r = ctx.run(ids, "prompts.html", brain, "--check")
    t.eq(r.rc, 1, "--check compares bytes (a trailing newline is stale)")


def case_title_fallbacks(ctx, t):
    md = execute_md("### Wave W2a — 🔄 IN PROGRESS (phase 1)\n\n" + fence("BODY-A"),
                    "### Wave W3 — ☐ pending\n\n" + fence("BODY-3"))
    ctx.write("prompts.html", v4_page(cards=[("w2a", "W2a", "Hand Title A")]))
    brain = ctx.brain("b", md)
    r = ctx.run("W2a,W3", "prompts.html", brain)
    t.eq(r.rc, 0, "exit code")
    d = blob(ctx.read("prompts.html"))
    t.eq(W(d, "W2a")["title"], "Hand Title A", "no title: falls back to the old card's <h2> (case-insensitive id)")
    t.eq(W(d, "W3")["title"], "W3", "no title anywhere: the wave id")
    # a v5 page's JSON titles are the fallback too, and prompts-titles.json beats both
    r = ctx.run("W2a,W3", "prompts.html", brain)
    d = blob(ctx.read("prompts.html"))
    t.eq(W(d, "W2a")["title"], "Hand Title A", "second run: the title now comes from the old JSON blob")
    ctx.write("b/prompts-titles.json", json.dumps({"W2a": "From Titles File"}))
    ctx.run("W2a,W3", "prompts.html", brain)
    t.eq(W(blob(ctx.read("prompts.html")), "W2a")["title"], "From Titles File", "prompts-titles.json wins")


def case_v4_rebuilt_to_v7(ctx, t):
    md = execute_md(wave("W1", "Alpha", "☐", "BODY-1"), wave("W2", "Beta", "🔄", "BODY-2"))
    brain = ctx.brain("b", md)
    old = v4_page("Acme-Old", [("w1", "W1", "Alpha"), ("w2", "W2", "Beta")], extra="<!-- hand-edited hero -->")
    ctx.write("prompts.html", old)
    r = ctx.run("W1,W2", "prompts.html", brain, "--check")
    t.eq(r.rc, 1, "--check flags a v4 page as stale")
    t.has(r.text, "shell: would rebuild v4→v7", "--check names the shell change")
    t.has(r.text, "['W1', 'W2']", "--check lists every wave of a page with no blob")
    t.eq(ctx.read("prompts.html"), old, "--check writes nothing")
    r = ctx.run("W1,W2", "prompts.html", brain)
    t.eq(r.rc, 0, "rebuild exit code: " + r.text[:120])
    t.has(r.text, "shell: rebuilt v4→v7", "the run reports the rebuild")
    new = ctx.read("prompts.html")
    t.has(new, "<!-- prompts-html shell v7 -->", "v7 marker written")
    t.lacks(new, "shell v4", "old marker gone")
    t.lacks(new, "hand-edited hero", "the page is rebuilt whole")
    t.lacks(new, '<section class="card"', "no cards")
    d = blob(new)
    t.eq((raw_blob(new)["v"], d["project"]), (7, "Acme-Old"), "project kept from the old <title>")
    t.eq([texts(W(d, i)) for i in ("W1", "W2")], [["BODY-1"], ["BODY-2"]], "waves rebuilt from §7")
    r = ctx.run("W1,W2", "prompts.html", brain)
    t.has(r.text, "shell: current", "second run: shell current")
    t.eq(ctx.read("prompts.html"), new, "second run is byte-identical")


def case_v5_page_accepted_and_junk_rejected(ctx, t):
    brain = ctx.brain("b", execute_md(wave("W1", "Alpha", "☐", "BODY")))
    t.eq(ctx.run("W1", "prompts.html", brain, "--init").rc, 0, "build")
    t.lacks(ctx.read("prompts.html"), '<section class="card"', "a v5 page has no cards")
    r = ctx.run("W1", "prompts.html", brain)
    t.eq(r.rc, 0, "a v5 page (no cards) is accepted: " + r.text[:100])
    ctx.write("junk.html", "<html>hello</html>\n")
    r = ctx.run("W1", "junk.html", brain)
    t.eq(r.rc, 1, "a page with neither cards nor a blob is rejected")
    t.has(r.text, "not a regen page", "message")
    t.eq(ctx.read("junk.html"), "<html>hello</html>\n", "nothing written")


def case_project_precedence(ctx, t):
    md = execute_md(wave("W1", "Alpha", "☐", "BODY"))
    brain = ctx.brain("acme-container/brain", md)
    r = ctx.run("W1", "a.html", brain, "--init")
    t.eq(blob(ctx.read("a.html"))["project"], "acme-container", "container name is the last resort")
    ctx.write("b.html", v4_page("Title-Proj", [("w1", "W1", "Alpha")]))
    ctx.run("W1", "b.html", brain)
    t.eq(blob(ctx.read("b.html"))["project"], "Title-Proj", "old <title> beats the container name")
    page = v4_page("Title-Proj").replace("</body>", '<script type="application/json" id="prompts-data">'
                                         '{"v":5,"project":"Json-Proj","waves":[]}</script></body>')
    ctx.write("c.html", page)
    ctx.run("W1", "c.html", brain)
    t.eq(blob(ctx.read("c.html"))["project"], "Json-Proj", "old JSON project beats the old <title>")
    ctx.write("d.html", page)
    ctx.run("W1", "d.html", brain, "--project", "Flag-Proj")
    t.eq(blob(ctx.read("d.html"))["project"], "Flag-Proj", "--project beats everything")
    t.has(ctx.read("d.html"), "<title>Prompts Flag-Proj</title>", "and reaches {{PROJECT_NAME}}")
    r = ctx.run("W1", "d.html", brain)
    t.eq(blob(ctx.read("d.html"))["project"], "Flag-Proj", "the name survives the next run without the flag")


def case_script_escape(ctx, t):
    nasty = "echo '</script><!-- x -->' && a<b>c & {{PROJECT_NAME}} {{DATA_JSON}} {{LANG}}\n</SCRIPT>"
    md = execute_md(wave("W1", "Alpha <b> & co", "☐", nasty))
    r, d, out = build(ctx, "W1", md)
    t.eq(r.rc, 0, "exit code")
    t.eq(texts(W(d, "W1")), [nasty], "the prompt round-trips through the blob, placeholders inside it untouched")
    t.eq(W(d, "W1")["title"], "Alpha <b> & co", "title round-trips")
    t.eq(len(re.findall(r"</script>", out, re.I)), 1, "only the blob's own closing tag in the page")
    t.lacks(out, "<!-- x", "no raw comment opener from the data")
    m = BLOB.search(out)
    t.ok(m is not None and "<" not in m.group(1) and ">" not in m.group(1) and "&" not in m.group(1),
         "blob has no raw < > &")
    t.has(out, "\\u003c/script\\u003e", "escaped like design-board")


def case_phase_cards(ctx, t):
    md = execute_md(
        "### W1 · a — Implement — ✅ DONE\n\n```text\nStart a clean session — W1 · PHASE a\n```",
        "### W1 · b — Gate — ☐ pending\n\nLAUNCH: /model opus · /effort high\n\n```text\nStart a clean session — W1 · PHASE b <x>\n```",
        "### W1 · c — Fixes — ☐ pending\n\n```text\nPHASE c\n```",
        "### Wave W2 — Legacy — ☐ pending\n\n```text\nlegacy body\n```")
    plan = implicit_plan(["W1", "W2"])
    plan["waves"][0].update(cwd="~/acme/projects/acme-quoter/acme-api", session="acme-quoter")
    r, d, out = build(ctx, "W1,W2", md, plan=plan)
    t.eq(r.rc, 0, "build: " + r.text[:120])
    w1, w2 = W(d, "W1"), W(d, "W2")
    t.eq([p["p"] for p in w1["phases"]], ["a", "b", "c"], "one phase per header, in order")
    t.eq(w1["open"], "b", "open is the first phase not done")
    t.eq(w1["session"], "acme-quoter", "session from the plan")
    t.eq({p["cd"] for p in w1["phases"]}, {"~/acme/projects/acme-quoter/acme-api"}, "cd = the wave's cwd from the plan")
    t.eq(w2["phases"][0]["cd"], "~/acme/brain", "legacy wave cd from the plan")
    a, b, c = w1["phases"]
    t.eq((a["deliveries"], a["collapsed"]), ([], True), "done phase collapses")
    t.eq(texts({"phases": [b]}), ["Start a clean session — W1 · PHASE b <x>"], "open phase keeps its prompt")
    t.eq((b["launch"], a["launch"], c["launch"]), ("/model opus · /effort high", None, None), "LAUNCH carried per phase")
    t.eq(w1["status"], "☐", "aggregate of ✅ ☐ ☐ is ☐")
    t.eq((w2["phases"][0]["p"], w2["open"]), (None, None), "legacy wave: phases [{p:null}], open null")
    t.eq(texts(w2), ["legacy body"], "legacy body")
    t.eq(ctx.run("W1,W2", "prompts.html", ctx.path("brain"), "--check", plan=plan).rc, 0, "phase page is idempotent")
    _, df, _ = build(ctx, "W1,W2", md, "brain2", "full.html", "--closed", "full", plan=plan)
    t.eq(len(W(df, "W1")["phases"][0]["deliveries"]), 1, "--closed full keeps the done phase prompt")
    t.eq(W(df, "W1")["open"], "b", "open does not depend on --closed")


def case_phase_aggregate(ctx, t):
    done = lambda ph: f"### W1 · {ph} — T — ✅ DONE\n\n```text\nx\n```"
    _, d, _ = build(ctx, "W1", execute_md(done("a"), done("b")))
    t.eq((W(d, "W1")["status"], W(d, "W1")["open"]), ("✅", None), "all phases done: ✅ and open null")
    mixed = execute_md(done("a"), "### W1 · b — T — 🔄 IN PROGRESS\n\n```text\ny\n```")
    _, d, _ = build(ctx, "W1", mixed, "brain2", "p2.html")
    t.eq((W(d, "W1")["status"], W(d, "W1")["open"]), ("🔄", "b"), "any phase in progress: 🔄, open b")
    blocked = execute_md(done("a"), "### W1 · b — T — ⛔ BLOCKED\n\n```text\ny\n```", "### W1 · c — T — 🔄 x\n\n```text\nz\n```")
    _, d, _ = build(ctx, "W1", blocked, "brain3", "p3.html")
    t.eq(W(d, "W1")["status"], "⛔", "⛔ outranks 🔄")
    gated = execute_md("### W1 · a — Gate ⚠ — ☐ pending\n\n```text\nx\n```", wave("W2", "Plain", "☐", "y"))
    _, d, _ = build(ctx, "W1,W2", gated, "brain4", "p4.html")
    t.eq((W(d, "W1")["gate"], W(d, "W2")["gate"]), (True, False), "gate flag from ⚠")
    r = ctx.run("W1,W9", "p2.html", ctx.path("brain2"))
    t.ok(r.rc == 0 and "W9" in r.err, "an allow-listed wave with no §7 block is a warning on stderr, not an abort")


def case_claimed_wave_shows_the_wave_map_status(ctx, t):
    md = execute_md("### W1 \u00b7 a \u2014 Implement \u2014 \u2610 pending\n\n```text\nx\n```",
                    "### W2 \u00b7 a \u2014 Implement \u2014 \u2610 pending\n\n```text\ny\n```")
    plan = implicit_plan(["W1", "W2"])
    plan["waves"][0].update(status="\U0001F504", ready=False)  # claimed: the wave map says in progress, the §7 heading still says pending
    _, d, _ = build(ctx, "W1,W2", md, plan=plan)
    t.eq((W(d, "W1")["status"], W(d, "W2")["status"]), ("\U0001F504", "\u2610"), "a claimed wave is 🔄 on the page, an unclaimed one stays ☐")
    t.eq(W(d, "W1")["open"], "a", "its open phase is untouched")


def case_wave_title_precedence(ctx, t):
    phased = lambda w: (f"### {w} \u00b7 a \u2014 Implement + DoD \u2014 \u2610 pending\n\n```text\nx\n```\n\n"
                        f"### {w} \u00b7 d \u2014 Doc-sync \u2014 \u2610 pending\n\n```text\ny\n```")
    md = execute_md(phased("W1"), phased("W2"), phased("W3"), wave("W4", "Legacy heading", "\u2610", "z"),
                    wave("W5", "Legacy five", "\u2610", "z"))
    plan = implicit_plan(["W1", "W2", "W3", "W4", "W5"])
    for w, ttl in zip(plan["waves"], ["Plan one", "Plan two", "", "Plan four", ""]):
        w["title"] = ttl
    brain = ctx.brain("brain", md)
    ctx.write("brain/prompts-titles.json", json.dumps({"W1": "File one"}))
    r = ctx.run("W1,W2,W3,W4,W5", "prompts.html", brain, "--init", plan=plan)
    t.eq(r.rc, 0, "build: " + r.text[:120])
    d = blob(ctx.read("prompts.html"))
    t.eq([w["title"] for w in d["waves"]], ["File one", "Plan two", "Implement + DoD", "Plan four", "Legacy five"],
         "wave title: titles file > plan title > legacy heading > first phase title")
    t.eq([p["title"] for p in W(d, "W2")["phases"]], ["Implement + DoD", "Doc-sync"], "phase tabs keep their own titles")


def case_summary_wording_follows_wave_status(ctx, t):
    md = execute_md("### W1 \u00b7 a \u2014 Impl \u2014 \u2705 DONE\n\n```text\nx\n```\n\n### W1 \u00b7 b \u2014 Gate \u2014 \U0001f504 IN PROGRESS\n\n```text\ny\n```",
                    wave("W2", "Beta", "\u2705", "z"))
    r, d, _ = build(ctx, "W1,W2", md)
    t.eq(r.rc, 0, "build")
    t.has(r.out, "done waves carried as summaries (1): W2", "a done wave is called done")
    t.has(r.out, "waves in progress with closed phases carried as summaries (1): W1", "an in-progress wave is not called done")
    t.lacks(r.out, "done waves carried as summaries (2)", "W1 is not counted as a done wave")


# ------------------------------------------------------------------ session-plan gate and flag
def case_session_json_flag(ctx, t):
    ids = ["W1", "W2"]
    plan = implicit_plan(ids, implicit=False, max_sessions=2, warnings=["acme-docs has no repo clone"])
    plan["waves"][1].update(session="acme-docs", cwd="~/acme/brain", ready=False, waits=["W1"])
    md = execute_md(wave("W1", "A", "☐", "x"), wave("W2", "B", "☐", "y"))
    r, d, out = build(ctx, "W1,W2", md, plan=plan)
    t.eq(r.rc, 0, "exit code")
    t.eq(d["plan"], plan, "the plan is embedded verbatim")
    t.eq([w["session"] for w in d["waves"]], ["Acme", "acme-docs"], "per-wave session from the plan")
    t.has(r.text, "session-plan warning: acme-docs has no repo clone", "plan warnings are printed")
    ctx.write("bad.json", "not json")
    r = ctx.run("W1,W2", "o.html", ctx.path("brain"), "--init", "--session-json", ctx.path("bad.json"), plan=None)
    t.ok(r.rc == 1 and "session-plan gate:" in r.text, "unreadable plan blocks")
    r = ctx.run("W1,W2", "o.html", ctx.path("brain"), "--init", "--session-json", ctx.path("nope.json"), plan=None)
    t.ok(r.rc == 1 and "session-plan gate:" in r.text, "missing plan file blocks")
    t.ok(not os.path.exists(ctx.path("o.html")), "nothing written")


def case_session_gate_errors(ctx, t):
    md = execute_md(wave("W1", "A", "☐", "x"))
    brain = ctx.brain("brain", md)
    bad = implicit_plan(["W1"], errors=["dependency cycle W1 -> W2 -> W1", "unknown session acme-nope"])
    r = ctx.run("W1", "prompts.html", brain, "--init", plan=bad)
    t.eq(r.rc, 1, "plan errors: exit 1")
    t.has(r.text, "session-plan gate:", "message names the gate")
    t.has(r.text, "dependency cycle W1 -> W2 -> W1; unknown session acme-nope", "every error listed")
    t.ok(not os.path.exists(ctx.path("prompts.html")), "nothing written on --init")
    ctx.write("prompts.html", v4_page())
    r = ctx.run("W1", "prompts.html", brain, plan=bad)
    t.ok(r.rc == 1 and ctx.read("prompts.html") == v4_page(), "an existing page is left untouched")
    r = ctx.run("W1", "prompts.html", brain, "--check", plan=bad)
    t.eq(r.rc, 1, "--check is blocked by errors too")


def case_session_sibling(ctx, t):
    brain = ctx.brain("brain", execute_md(wave("W1", "A", "☐", "x")))
    r = ctx.run("W1", "prompts.html", brain, "--init", plan=None)
    t.eq(r.rc, 1, "sibling session_plan.py missing: exit 1")
    t.has(r.text, "renovate the brain", "message tells to renovate")
    t.has(r.text, "session-plan gate:", "message names the gate")
    t.ok(not os.path.exists(ctx.path("prompts.html")), "nothing written")
    ctx.write("bin/session_plan.py", STUB_PLAN_PY)
    good = implicit_plan(["W1"], warnings=[])
    good["waves"][0]["cwd"] = "~/acme/from-stub"
    ctx.write("bin/stub-plan.json", json.dumps(good))
    r = ctx.run("W1", "prompts.html", brain, "--init", plan=None)
    t.eq(r.rc, 0, "stub sibling runs by subprocess: " + r.text[:120])
    d = blob(ctx.read("prompts.html"))
    t.eq(d["plan"], good, "the subprocess plan is embedded")
    t.eq(W(d, "W1")["phases"][0]["cd"], "~/acme/from-stub", "cd from the subprocess plan")
    ctx.write("bin/stub-plan.json", json.dumps(implicit_plan(["W1"], errors=["boom"])))
    ctx.env["STUB_RC"] = "1"
    before = ctx.read("prompts.html")
    r = ctx.run("W1", "prompts.html", brain, plan=None)
    t.ok(r.rc == 1 and "session-plan gate: boom" in r.text, "stub JSON with errors blocks even with a nonzero exit")
    t.eq(ctx.read("prompts.html"), before, "nothing rewritten")
    ctx.write("bin/stub-plan.json", "garbage")
    r = ctx.run("W1", "prompts.html", brain, plan=None)
    t.ok(r.rc == 1 and "session-plan gate:" in r.text, "unparsable subprocess output blocks")


# ------------------------------------------------------------------ plan-audit gate
TASK_MD = ("# Acme — Task tracker\n\n## Wave map\n\n| Status | Wave | Tasks |\n|---|---|---|\n"
           "| ☐ | **W1** | T-W1-1 |\n| ☐ | **W2** | T-W2-1 |\n")


def protocol_md(version, *blocks):
    md = execute_md(*blocks)
    return md.replace("# Acme — Execution protocol\n", "# Acme — Execution protocol\n\n> **Protocol:** adcm-toolkits "
                      + version + "\n", 1) if version else md


def seal_audit(ctx, brain):
    ctx.write("brain/qa/plan-audit.md", "PLAN-AUDIT: PASS · contradictions 0 · open 0\n")
    p = subprocess.run([sys.executable, os.path.join(ctx.bin, "plan_audit.py"), "--brain", brain, "--seal"],
                       capture_output=True, text=True, env=ctx.env)
    assert p.returncode == 0, p.stdout + p.stderr


def case_gate_blocks(ctx, t):
    b = ctx.brain("brain", protocol_md("0.22.0", wave("W1", "Intake", "☐", "do it")), TASK_MD)
    r = ctx.run("W1", "prompts.html", b, "--init")
    t.ok(r.rc != 0, "no audit report must block (rc != 0)")
    t.has(r.text, "plan-audit gate", "message names the gate")
    t.ok(not os.path.exists(ctx.path("prompts.html")), "nothing written when the gate blocks")
    ctx.write("brain/qa/plan-audit.md", "PLAN-AUDIT: FAIL · contradictions 1 · open 0\n")
    r = ctx.run("W1", "prompts.html", b, "--init")
    t.ok(r.rc != 0 and not os.path.exists(ctx.path("prompts.html")), "FAIL report blocks too")


def case_gate_passes_sealed(ctx, t):
    b = ctx.brain("brain", protocol_md("0.22.0", wave("W1", "Intake", "☐", "do it")), TASK_MD)
    seal_audit(ctx, b)
    r = ctx.run("W1", "prompts.html", b, "--init")
    t.eq(r.rc, 0, "sealed audit renders: " + r.text[:120])
    t.lacks(r.text, "plan-audit", "no gate noise when fresh")
    t.ok(os.path.exists(ctx.path("prompts.html")), "page written")


def case_gate_warns_stale(ctx, t):
    b = ctx.brain("brain", protocol_md("0.22.0", wave("W1", "Intake", "☐", "do it")), TASK_MD)
    seal_audit(ctx, b)
    ctx.write("brain/execute.md", protocol_md("0.22.0", wave("W1", "Intake", "☐", "do it differently")))
    r = ctx.run("W1", "prompts.html", b, "--init")
    t.eq(r.rc, 0, "stale only continues")
    t.has(r.text, "plan-audit warning", "warning line")
    t.has(r.text, "W1", "names the stale wave")
    t.ok(os.path.exists(ctx.path("prompts.html")), "page still written")


def case_gate_legacy_untouched(ctx, t):
    for n, ver in enumerate((None, "0.21.0", "0.9.5")):
        b = ctx.brain(f"brain{n}", protocol_md(ver, wave("W1", "Intake", "☐", "do it")), TASK_MD)
        r = ctx.run("W1", f"p{n}.html", b, "--init")
        t.eq(r.rc, 0, f"protocol {ver}: no audit needed")
        t.lacks(r.text, "plan-audit", f"protocol {ver}: silent")
        t.ok(os.path.exists(ctx.path(f"p{n}.html")), f"protocol {ver}: written")


def case_gate_missing_sibling_blocks(ctx, t):
    lone_dir = ctx.path("lone")
    os.makedirs(lone_dir)
    for f in ("prompts-regen.py", "prompts-html.tmpl"):
        shutil.copy(os.path.join(ctx.bin, f), lone_dir)
    lone = os.path.join(lone_dir, "prompts-regen.py")
    b = ctx.brain("brain", protocol_md("0.22.0", wave("W1", "Intake", "☐", "do it")), TASK_MD)
    r = ctx.run("W1", "prompts.html", b, "--init", script=lone)
    t.ok(r.rc != 0, "missing plan_audit.py blocks")
    t.has(r.text, "plan-audit gate: plan_audit.py is missing next to prompts-regen.py — renovate the brain", "message")
    t.ok(not os.path.exists(ctx.path("prompts.html")), "nothing written")
    b2 = ctx.brain("brain2", protocol_md("0.21.0", wave("W1", "Intake", "☐", "do it")), TASK_MD)
    r = ctx.run("W1", "p2.html", b2, "--init", script=lone)
    t.eq(r.rc, 0, "legacy protocol does not need the plan_audit sibling")


def case_gate_cell_dash_values_are_not_gates(ctx, t):
    for sib in ("session_plan.py", "status_digest.py"):
        shutil.copyfile(os.path.join(HERE, sib), os.path.join(ctx.bin, sib))
    task = ("# Acme — Task tracker\n\n## Wave map\n\n"
            "| Status | Wave | Tasks | Gate | Skills to load | Base branch | Depends on |\n|---|---|---|---|---|---|---|\n"
            "| ☐ | **W1** | T-1 | – | x | main | — |\n| ☐ | **W2** | T-2 | n/a | x | main | W1 |\n"
            "| ☐ | **W3** | T-3 | ⚠ gate: verifier | x | main | W2 |\n")
    md = execute_md(*("### %s · a — T — ☐ pending\n" % w + fence(w) for w in ("W1", "W2", "W3")))
    brain = ctx.brain("brain", md, task)
    r = ctx.run("W1,W2,W3", "prompts.html", brain, "--init", plan=None)
    t.eq(r.rc, 0, "build: " + r.text[:200])
    d = blob(ctx.read("prompts.html"))
    t.eq([W(d, w)["gate"] for w in ("W1", "W2", "W3")], [False, False, True], "en dash and n/a are not gates, a warning-sign cell is")


def case_real_sibling_and_gate_cell(ctx, t):
    for sib in ("session_plan.py", "status_digest.py"):
        shutil.copyfile(os.path.join(HERE, sib), os.path.join(ctx.bin, sib))
    task = ("# Acme — Task tracker\n\n## Wave map\n\n"
            "| Status | Wave | Tasks | Gate | Skills to load | Base branch | Depends on |\n|---|---|---|---|---|---|---|\n"
            "| ☐ | **W1** | T-1 | — | x | main | — |\n| ☐ | **W2** | T-2 | ⚠ gate: verifier | x | main | W1 |\n")
    md = execute_md("### W1 · a — Alpha — ☐ pending\n" + fence("one"), "### W2 · a — Bravo — ☐ pending\n" + fence("two"))
    brain = ctx.brain("brain", md, task)
    r = ctx.run("W1,W2", "prompts.html", brain, "--init", plan=None)
    t.eq(r.rc, 0, "the real session_plan.py runs as the sibling: " + r.text[:200])
    d = blob(ctx.read("prompts.html"))
    t.eq((W(d, "W1")["gate"], W(d, "W2")["gate"]), (False, True), "gate flag from the wave map's Gate cell")
    t.eq([w["id"] for w in d["plan"]["waves"]], ["W1", "W2"], "the plan came from the real script")
    os.remove(os.path.join(ctx.bin, "status_digest.py"))
    r = ctx.run("W1,W2", "prompts.html", brain, plan=None)
    t.ok(r.rc == 1 and "renovate the brain" in r.text and "Traceback" not in r.text,
         "status_digest.py missing: one line, no traceback: " + r.text[:200])
    ctx.write("bin/session_plan.py", "import sys\nsys.stderr.write('x' * 500 + 'THE-END')\nsys.exit(1)\n")
    r = ctx.run("W1,W2", "prompts.html", brain, plan=None)
    t.ok(r.rc == 1 and "THE-END" in r.text, "the end of the child's stderr is shown, not the start")


def case_v5_shell_refreshed(ctx, t):
    """A page built by the v5 shell (full `text` deliveries, shell v5 marker) is refreshed whole to v7."""
    md = execute_md(wave("W1", "Alpha", "☐", "BODY-1"))
    brain = ctx.brain("b", md)
    old = ('<!DOCTYPE html><html lang="es"><head><title>Prompts Acme-V5</title>\n<!-- prompts-html shell v5 -->\n<style>x{}</style></head><body>'
           '<script type="application/json" id="prompts-data">{"v":5,"lang":"es","project":"Acme-V5","plan":{},"waves":'
           '[{"id":"W1","title":"Alpha","status":"☐","gate":false,"session":"Acme","open":null,"phases":[{"p":null,"title":"Alpha",'
           '"status":"☐ pending","launch":null,"cd":"~/acme/brain","collapsed":false,"deliveries":[{"heading":null,"text":"BODY-1"}]}]}]}</script></body></html>\n')
    ctx.write("prompts.html", old)
    r = ctx.run("W1", "prompts.html", brain, "--check")
    t.eq(r.rc, 1, "--check flags the v5 shell")
    t.has(r.text, "shell: would rebuild v5→v7", "--check names the shell change")
    t.has(r.text, "0/1 waves differ", "the decoded prompt is unchanged, so no wave is listed as changed: " + r.text[:160])
    r = ctx.run("W1", "prompts.html", brain)
    t.eq(r.rc, 0, "refresh exit code: " + r.text[:120])
    t.has(r.text, "shell: rebuilt v5→v7", "the run reports the refresh")
    new = ctx.read("prompts.html")
    t.has(new, "<!-- prompts-html shell v7 -->", "v7 marker written")
    t.eq((raw_blob(new)["v"], blob(new)["project"], texts(W(blob(new), "W1"))), (7, "Acme-V5", ["BODY-1"]), "rebuilt as v7")


def case_missing_prompt(ctx, t):
    md = execute_md(wave("W1", "Alpha", "☐", "BODY-1"), wave("W3", "Gamma", "☐", "BODY-3"))
    plan = implicit_plan(["W1", "W2", "W3"])
    plan["waves"][1]["title"] = "Beta from the plan"
    r, d, out = build(ctx, "W1,W2,W3", md, "brain", "prompts.html", plan=plan)
    t.eq(r.rc, 0, "exit 0 with an allow-listed wave that has no §7 block: " + r.text[:160])
    t.has(r.err, "W2", "the missing id is listed on stderr")
    t.lacks(r.out, "Traceback", "no crash")
    t.ok(d is not None, "the page is written")
    w2 = W(d, "W2")
    t.eq((w2["id"], w2["title"], w2["phases"], w2.get("missing")), ("W2", "Beta from the plan", [], True), "W2 is a card with no phases, flagged missing")
    t.eq([w["id"] for w in d["waves"]], ["W1", "W2", "W3"], "order kept")
    t.ok("missing" not in W(d, "W1") and "missing" not in W(d, "W3"), "waves with a prompt carry no `missing` key")
    t.eq((texts(W(d, "W1")), texts(W(d, "W3"))), (["BODY-1"], ["BODY-3"]), "the others are intact")
    r2 = ctx.run("W1,W2,W3", "prompts.html", ctx.path("brain"), "--check", plan=plan)
    t.eq(r2.rc, 0, "--check with a missing wave is stable: " + r2.text[:120])
    t.has(r2.text, "up to date", "check text")


def case_no_s7_aborts(ctx, t):
    brain = ctx.brain("b", "# Acme\n\n## 1. Intro\n\n### Wave W1 — Alpha — ☐ pending\n\n" + fence("X") + "\n")
    r = ctx.run("W1", "prompts.html", brain, "--init")
    t.ok(r.rc != 0 and "no §7 header" in r.text, "a brain with no `## 7.` header still aborts: " + r.text[:160])
    t.eq(ctx.read("prompts.html"), "", "nothing written")


def case_dedup_round_trip(ctx, t):
    common = "MAIN-THREAD GUARD — hooks cap this session\nAuto-accept edits, never plan mode.\n\n  indented line\twith tab\n" + "x" * 300
    bodies = {f"W{n}": f"Start a clean session — Wave W{n} · PHASE a\n{common}\nSCOPE W{n}: src/mod{n}/file.ts\n\n{common}\n" for n in range(1, 13)}
    bodies["W13"] = "trailing blank lines\n\n\n"
    bodies["W14"] = "<script>alert('&')</script> ünïcode ✅ \"q\""
    md = execute_md(*[wave(w, f"T{w}", "☐", b) for w, b in bodies.items()],
                    wave("W15", "Multi", "☐", ("## Entrega 1", "ONE\n" + common), ("## Entrega 2", "TWO\n" + common)))
    ids = ",".join(list(bodies) + ["W15"])
    r, d, out = build(ctx, ids, md)
    t.eq(r.rc, 0, "build: " + r.text[:120])
    raw = raw_blob(out)
    for w, b in bodies.items():
        got = texts(W(d, w))
        t.eq(got, [b], f"{w}: text rebuilt from the table equals the §7 fence body")
    t.eq(texts(W(d, "W15")), ["ONE\n" + common, "TWO\n" + common], "several deliveries round-trip")
    t.eq(W(d, "W15")["phases"][0]["deliveries"][0]["heading"], "Entrega 1", "the delivery heading is kept")
    t.ok(all("text" not in x for w in raw["waves"] for ph in w["phases"] for x in ph["deliveries"]), "the raw blob carries index lists, not text")
    t.ok(all(isinstance(i, int) and 0 <= i < len(raw["lines"]) for w in raw["waves"] for ph in w["phases"] for x in ph["deliveries"] for i in x["t"]), "every index points into the table")
    t.eq(len(raw["lines"]), len(set(raw["lines"])), "the line table holds each line once")
    t.eq(out.count(common.split("\n")[0]), 1, "a boilerplate line shared by 14 prompts appears ONCE in the page")
    t.ok(len(out) < sum(len(b) for b in bodies.values()), f"the page ({len(out)} B) is smaller than the prompts it carries")
    # `--check` stays stable and a changed line table order does not flag untouched waves
    r2 = ctx.run(ids, "prompts.html", ctx.path("brain"), "--check")
    t.eq(r2.rc, 0, "--check right after build: " + r2.text[:120])


def case_zero_width_null_session(ctx, t):
    """session-plan will emit done waves of width 0 (milestone H0, session null): the data builder must not crash."""
    md = execute_md(wave("W1", "Old", "✅", "BODY-1"), wave("W2", "Older", "✅", "BODY-2"), wave("W3", "Now", "🔄", "BODY-3"))
    plan = implicit_plan(["W1", "W2", "W3"])
    plan["implicit"] = False
    plan["milestones"] = [{"id": "H0", "title": "Done", "exit": "", "start": 0, "end": 0, "reached": True, "waves": ["W1", "W2"]}]
    for n, w in enumerate(plan["waves"][:2]):
        w.update({"session": None, "milestone": "H0", "duration": 0, "start": 0, "end": 0, "status": "✅", "ready": False})
    plan["waves"][2].update({"start": 0, "end": 1})
    r, d, out = build(ctx, "W1,W2,W3", md, plan=plan)
    t.eq(r.rc, 0, "exit 0 with width-0 waves and a null session: " + r.text[:160])
    t.lacks(r.text, "Traceback", "no traceback")
    t.eq([W(d, "W1")["session"], W(d, "W2")["session"], W(d, "W3")["session"]], ["", "", "Acme"], "a null session becomes an empty string in the data")
    t.eq(d["plan"]["waves"][0]["session"], None, "the plan keeps the null as given")
    t.eq(texts(W(d, "W3")), ["BODY-3"], "the live wave keeps its prompt")
    r2 = ctx.run("W1,W2,W3", "prompts.html", ctx.path("brain"), "--check", plan=plan)
    t.eq(r2.rc, 0, "--check stable: " + r2.text[:120])


def case_real_template(ctx, t):
    """The shipped template (not the stand-in) carries the v7 contract and the renderer pieces this release added."""
    tmpl = open(os.path.join(HERE, "prompts-html.tmpl"), encoding="utf-8").read()
    t.ok(re.search(r"<!-- prompts-html shell v7 -->\s*<style>", tmpl) is not None, "shell v7 marker right before <style>")
    for needle, what in [("D.lines", "reads the shared line table"), ("dchip", "the compact 'N done' chip"), ("T.np_t", "the needs-planning card"),
                         ("overflow-x:clip", "no sideways scroll of the page body"), ("z-index:0;overflow:visible", "arrows drawn behind the bars"),
                         ("hidden=w=>", "zero-width done waves draw no bar")]:
        t.has(tmpl, needle, what)
    ctx.write("bin/prompts-html.tmpl", tmpl)
    md = execute_md(wave("W1", "Alpha", "☐", "BODY"))
    r, d, out = build(ctx, "W1,W2", md)
    t.eq(r.rc, 0, "the real template renders with a missing wave: " + r.text[:120])
    t.lacks(out, "{{", "no placeholder left")
    t.eq(len(BLOB.findall(out)), 1, "one data blob")


def case_typo_id_exits(ctx, t):
    md = execute_md(wave("W1", "Alpha", "☐", "BODY-1"))
    r = ctx.run("W1,WX9", "prompts.html", ctx.brain("brain", md), "--init", plan=implicit_plan(["W1", "W2"]))
    t.eq(r.rc, 1, "an id in neither the wave map nor §7 exits 1: " + r.text[:160])
    t.has(r.text, "WX9", "the message names the id")
    t.lacks(r.text, "Traceback", "no traceback")
    t.eq(ctx.read("prompts.html"), "", "nothing written")


def case_heading_without_fence_is_card(ctx, t):
    md = execute_md(wave("W1", "Alpha", "☐", "BODY-1"), "### Wave W2 — Beta — ☐ pending\n\nProse only, no fenced prompt.")
    r, d, out = build(ctx, "W1,W2", md, "brain", "prompts.html", plan=implicit_plan(["W1", "W2"]))
    t.eq(r.rc, 0, "exit 0: " + r.text[:120])
    t.eq((W(d, "W2").get("missing"), W(d, "W2")["phases"]), (True, []), "a §7 heading with no fence is the no-prompt card")
    t.has(r.err, "W2", "listed on stderr")


def case_open_waves_missing_from_page_warn(ctx, t):
    md = execute_md(wave("W1", "Alpha", "☐", "BODY-1"), wave("W2", "Beta", "☐", "BODY-2"), wave("W3", "Gamma", "✅", "BODY-3"))
    plan = implicit_plan(["W1", "W2", "W3"])
    plan["waves"][2].update(status="✅", closed=True)
    r, d, out = build(ctx, "W1", md, "brain", "prompts.html", plan=plan)
    t.eq(r.rc, 0, "a warning, never an error: " + r.text[:120])
    t.has(r.err, "not in the page wave list: W2", "the open wave absent from the page is warned about")
    t.lacks(r.err, "W3", "a closed wave is not warned about")


def case_init_project_from_brain(ctx, t):
    for sib in ("session_plan.py", "status_digest.py"):
        shutil.copyfile(os.path.join(HERE, sib), os.path.join(ctx.bin, sib))
    md = execute_md(wave("W1", "Alpha", "☐", "BODY")).replace("# Acme — Execution protocol", "# Zeta — Execution protocol")
    brain = ctx.brain("folder-name/brain", md)
    r = ctx.run("W1", "a.html", brain, "--init")
    t.eq(r.rc, 0, "exit: " + r.text[:120])
    t.eq(blob(ctx.read("a.html"))["project"], "Zeta", "--init takes the project name from the brain, not the folder")
    ctx.run("W1", "b.html", brain, "--init", "--project", "Flag-Proj")
    t.eq(blob(ctx.read("b.html"))["project"], "Flag-Proj", "an explicit --project still wins")


def case_help_shell_version(ctx, t):
    p = subprocess.run([sys.executable, ctx.script, "--help"], capture_output=True, text=True, encoding="utf-8", env=ctx.env)
    t.has(p.stdout, "(v7, data-driven)", "help says v7")
    t.lacks(p.stdout, "v5, data-driven", "help no longer says v5")


# ------------------------------------------------------------------ 0.28.0: the planner block
PLANNER = {"name": "acme-planner", "cwd": "~/acme/acme-planner", "brain": "~/acme/acme-planner/ai-brain"}
PL_PROMPT = ("LAUNCH: /model fable · /effort max\n\n```text\nSESSION: acme-planner · cwd ~/acme/acme-planner · waits —\n"
             "BRAIN: ~/acme/acme-planner/ai-brain\nPlan <the wave> & more.\n```\n")
PL_STUB = """import sys
if '--planner-prompt' in sys.argv:
    sys.stdout.write(%r)
    sys.exit(0)
sys.exit(1)
""" % PL_PROMPT


def real_tmpl(ctx):
    ctx.write("bin/prompts-html.tmpl", open(os.path.join(HERE, "prompts-html.tmpl"), encoding="utf-8").read())


def case_planner_block(ctx, t):
    """The Planner block is DRAWN BY THE SHELL from `data.planner` (no static HTML, no inline onclick); null = no key; --check names it."""
    ctx.write("bin/session_plan.py", PL_STUB)
    real_tmpl(ctx)
    md = execute_md(wave("W1", "A", "☐", "x"))
    plan = implicit_plan(["W1"], implicit=False, planner=PLANNER)
    r, d, page = build(ctx, "W1", md, plan=plan)
    t.eq(r.rc, 0, "exit code: " + r.text[:120])
    t.eq(page.count('id="planner"'), 1, "one planner section, the shell's own")
    t.lacks(page, 'onclick="', "no inline onclick attribute")
    t.has(page, 'id="nav-planner"', "a nav pill for the Planner")
    t.eq(d.get("planner"), {"name": "acme-planner", "launch": "/model fable · /effort max",
                            "prompt": "SESSION: acme-planner · cwd ~/acme/acme-planner · waits —\nBRAIN: ~/acme/acme-planner/ai-brain\nPlan <the wave> & more."},
         "the planner data rides in the blob: LAUNCH apart from the fence body")
    t.has(page, "<!-- prompts-html shell v7 -->", "shell v7")
    t.eq(d["plan"]["planner"], PLANNER, "the planner key rides in the blob")
    t.has(ctx.run("W1", "prompts.html", ctx.path("brain"), "--check", plan=plan).text, "is up to date", "--check is stable with the block")
    none = implicit_plan(["W1"], implicit=False, planner=None)
    r, d2, page2 = build(ctx, "W1", md, "brain2", "p2.html", plan=none)
    t.eq(r.rc, 0, "exit code without a planner")
    t.ok("planner" not in d2, "no planner data when the key is null")
    plain = implicit_plan(["W1"], implicit=False)
    r, d3, page3 = build(ctx, "W1", md, "brain3", "p3.html", plan=plain)
    t.ok("planner" not in d3, "no planner data when the key is absent")
    ctx.write("bin/session_plan.py", "import sys\nsys.exit(1)\n")
    r, d4, page4 = build(ctx, "W1", md, "brain4", "p4.html", plan=plan)
    t.ok(r.rc == 0 and "planner" not in d4 and "planner prompt" in r.text, "an unavailable prompt warns and skips the block")


def case_planner_check_names_block(ctx, t):
    """--check on a page built before (no planner in the blob) says STALE and names the Planner block; a changed prompt says differs."""
    ctx.write("bin/session_plan.py", PL_STUB)
    real_tmpl(ctx)
    md = execute_md(wave("W1", "A", "☐", "x"))
    none = implicit_plan(["W1"], implicit=False, planner=None)
    plan = implicit_plan(["W1"], implicit=False, planner=PLANNER)
    build(ctx, "W1", md, "brain", "prompts.html", plan=none)
    r = ctx.run("W1", "prompts.html", ctx.path("brain"), "--check", plan=plan)
    t.eq(r.rc, 1, "stale: " + r.text[:160])
    t.has(r.text, "STALE, 0/1 waves differ", "no wave differs")
    t.has(r.text, "Planner block missing", "the block is named")
    ctx.run("W1", "prompts.html", ctx.path("brain"), plan=plan)
    ctx.write("bin/session_plan.py", PL_STUB.replace("Plan <the wave>", "Plan the next wave"))
    r = ctx.run("W1", "prompts.html", ctx.path("brain"), "--check", plan=plan)
    t.has(r.text, "Planner block differs", "a changed prompt is named")
    ctx.write("bin/session_plan.py", PL_STUB)
    r = ctx.run("W1", "prompts.html", ctx.path("brain"), "--check", plan=none)
    t.has(r.text, "Planner block removed", "a removed planner is named")


# ------------------------------------------------------------------ 0.30.0: the hotfix block
HOTFIX = {"id": "acme-hotfix", "repos": ["acme-api", "acme-web"], "all": True, "preview": "acme-hotfix",
          "env": {"dev": 9, "dev_shift": 900, "stack_shift": 9000, "project_id": "acme-hotfix"}}


def hotfix_tmpl(ctx):
    ctx.write("bin/hotfix-prompt.tmpl", open(os.path.join(HERE, "hotfix-prompt.tmpl"), encoding="utf-8").read())


def case_hotfix_prompt_block(ctx, t):
    """With a `hotfix` row the page carries ONE block of its own (outside the wave list) with the lane's fixed prompt, LAUNCH apart,
    copyable; the commands carry the brain and the module; --check names the block; a missing template warns and skips it."""
    hotfix_tmpl(ctx)
    real_tmpl(ctx)
    md = execute_md(wave("W1", "A", "☐", "x"))
    plan = implicit_plan(["W1"], implicit=False, hotfix=HOTFIX)
    r, d, page = build(ctx, "W1", md, plan=plan)
    t.eq(r.rc, 0, "exit code: " + r.text[:160])
    h = d.get("hotfix") or {}
    t.eq((h.get("name"), h.get("launch")), ("acme-hotfix", "/model fable · /effort high"), "name and LAUNCH ride in the blob")
    p = h.get("prompt", "")
    t.has(p, "SESSION: acme-hotfix · cwd ~/acme/acme-hotfix · waits —", "the SESSION line names the folder")
    t.has(p, "hotfix-log --brain ~/brain", "the commands carry the brain (tilde form)")
    t.lacks(p, "{{", "no placeholder left")
    t.lacks(p, "LAUNCH:", "LAUNCH is apart from the fence body")
    at = [p.find(k) for k in ("`pwd`", "LOG sync", "LOG take", "SIZE FILTER", "git switch -c", "REPRODUCE FIRST", "FIX: ONE `adcm-toolkits:executor`",
                              "RISK FILTER", "more than 8 files", "LOG review", "WITHOUT waiting", "--force-with-lease", "«Para ti»")]
    t.ok(all(x >= 0 for x in at) and at == sorted(at), "the steps are all there, in the design's order: %r" % at)
    t.eq(page.count('id="hotfix"'), 1, "one hotfix section")
    t.has(page, 'id="nav-hotfix"', "a nav pill")
    t.ok(page.index('id="hotfix-js"') < page.index('id="prompts-data"') and "addEventListener('DOMContentLoaded'" in page,
         "the block's script sits before the data blob, so it waits for DOMContentLoaded (else it reads null)")
    t.ok(page.index('id="hotfix"') < page.index("</main>"), "the section sits inside <main>, after the wave sections")
    t.eq([w["id"] for w in d["waves"]], ["W1"], "the lane is no wave")
    t.lacks(page, 'onclick="', "no inline onclick attribute")
    for word in ("Referencia y respaldo", "hook SessionStart del plugin", "hotfix-log --brain"):
        t.has(page, word, "the block says it is reference and fallback")
    r, d_en, page_en = build(ctx, "W1", md, "brain-en", "en.html", "--lang", "en", plan=plan)
    t.has(page_en, "Reference and fallback", "the English wording")
    t.has(page_en, "Paste it only if the hook did not run", "paste only as a fallback")
    t.has(ctx.run("W1", "prompts.html", ctx.path("brain"), "--check", plan=plan).text, "is up to date", "--check is stable with the block")
    ctx.brain("root/mod-a", md)
    r = ctx.run("W1", "m.html", ctx.path("root"), "--init", "--module", "mod-a", "--project", "Acme", plan=plan)
    t.eq(r.rc, 0, "module run: " + r.text[:160])
    t.has(blob(ctx.read("m.html"))["hotfix"]["prompt"], "hotfix-log --brain ~/root --module mod-a", "the module goes BEFORE the command")
    none = implicit_plan(["W1"], implicit=False)
    ctx.run("W1", "prompts.html", ctx.path("brain"), plan=none)
    r = ctx.run("W1", "prompts.html", ctx.path("brain"), "--check", plan=plan)
    t.eq(r.rc, 1, "stale: " + r.text[:160])
    t.has(r.text, "Hotfix block missing", "the block is named")
    ctx.run("W1", "prompts.html", ctx.path("brain"), plan=plan)
    other = implicit_plan(["W1"], implicit=False, hotfix=dict(HOTFIX, repos=["acme-api"]))
    r = ctx.run("W1", "prompts.html", ctx.path("brain"), "--check", plan=other)
    t.has(r.text, "Hotfix block differs", "a changed prompt is named")
    os.remove(ctx.path("bin/hotfix-prompt.tmpl"))
    r, d3, page3 = build(ctx, "W1", md, "brain3", "p3.html", plan=plan)
    t.ok(r.rc == 0 and "hotfix" not in d3 and 'id="hotfix"' not in page3 and "hotfix-prompt.tmpl" in r.text,
         "a missing template warns and skips the block")


def case_no_hotfix_no_block(ctx, t):
    """Without a `hotfix` row (key absent or null) the page has no hotfix key, section or pill: it renders as in 0.29.0."""
    hotfix_tmpl(ctx)
    real_tmpl(ctx)
    md = execute_md(wave("W1", "A", "☐", "x"))
    for n, plan in enumerate((implicit_plan(["W1"], implicit=False), implicit_plan(["W1"], implicit=False, hotfix=None))):
        r, d, page = build(ctx, "W1", md, "brain%d" % n, "p%d.html" % n, plan=plan)
        t.eq(r.rc, 0, "exit code: " + r.text[:120])
        t.ok("hotfix" not in d, "no hotfix key in the blob")
        t.lacks(page, 'id="hotfix"', "no hotfix section")
        t.lacks(page, "nav-hotfix", "no hotfix pill")
        t.lacks(page, "hotfix-js", "no hotfix script")
    r, d, page = build(ctx, "W1", md, "brain9", "p9.html", plan=implicit_plan(["W1"], implicit=False, hotfix=None))
    stand = open(os.path.join(HERE, "prompts-html.tmpl"), encoding="utf-8").read()
    t.ok(page.count("</main>") == 1 and stand.count("</main>") == 1, "the shell is the one of 0.29.0 (no hotfix markup added)")


def case_no_hotfix_same_bytes_as_0_30_0(ctx, t):
    """A page of a plan without a `hotfix` row is byte-identical to what the 0.30.0 script writes."""
    old = ctx.path("old")
    os.makedirs(old)
    rel = "plugins/adcm-toolkits/skills/execution-prompt-architect/templates/"
    for name in ("prompts-regen.py", "prompts-html.tmpl", "hotfix-prompt.tmpl", "plan_audit.py", "brain_lock.py"):
        p = subprocess.run(["git", "-C", HERE, "show", "ea0ea56:" + rel + name], capture_output=True)
        if p.returncode:
            raise Skip("the 0.30.0 commit is not in this checkout")
        with open(os.path.join(old, name), "wb") as fh:
            fh.write(p.stdout)
    real_tmpl(ctx)
    hotfix_tmpl(ctx)
    md = execute_md(wave("W1", "A", "☐", "x"))
    for n, plan in enumerate((implicit_plan(["W1"], implicit=False), implicit_plan(["W1"], implicit=False, hotfix=None))):
        for lang in ("es", "en"):
            brain = ctx.brain("b%d%s" % (n, lang), md)
            flags = ("--init", "--project", "Acme", "--lang", lang)
            a = ctx.run("W1", "new.html", brain, *flags, plan=plan)
            b = ctx.run("W1", "was.html", brain, *flags, plan=plan, script=os.path.join(old, "prompts-regen.py"))
            t.eq((a.rc, b.rc), (0, 0), "both run: " + a.text[:100] + b.text[:100])
            t.ok(ctx.read("new.html") and ctx.read("new.html") == ctx.read("was.html"), "same bytes (%d, %s)" % (n, lang))
            os.remove(ctx.path("new.html"))
            os.remove(ctx.path("was.html"))


MOD_STUB = """import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, 'argv.log'), 'a', encoding='utf-8') as fh:
    fh.write(json.dumps(sys.argv[1:]) + '\\n')
mod = ' --module ' + sys.argv[sys.argv.index('--module') + 1] if '--module' in sys.argv else ''
if '--planner-prompt' in sys.argv:
    sys.stdout.write("LAUNCH: /model fable · /effort max\\n\\n```text\\nstatus-digest --brain B" + mod + " --mrs\\n```\\n")
else:
    sys.stdout.write(open(os.path.join(here, 'stub-plan.json'), encoding='utf-8').read())
"""


def case_module_flag_reaches_session_plan(ctx, t):
    """--module REL: --brain is the docs root, execute.md lives in <brain>/REL, and both session_plan calls carry `--module REL`;
    without it the two calls are exactly `--brain B --json` / `--brain B --planner-prompt` as before."""
    ctx.write("bin/session_plan.py", MOD_STUB)
    ctx.write("bin/stub-plan.json", json.dumps(implicit_plan(["W1"], implicit=False, planner=PLANNER)))
    real_tmpl(ctx)
    md = execute_md(wave("W1", "A", "☐", "x"))
    ctx.brain("root/mod-a", md)
    root = ctx.path("root")
    r = ctx.run("W1", "m.html", root, "--init", "--module", "mod-a", "--project", "Acme", plan=None)
    t.eq(r.rc, 0, "module run: " + r.text[:160])
    calls = [json.loads(l) for l in ctx.read("bin/argv.log").splitlines()]
    t.eq(calls, [["--brain", root, "--module", "mod-a", "--json"], ["--brain", root, "--module", "mod-a", "--planner-prompt"]],
         "both calls carry the module")
    t.has(blob(ctx.read("m.html"))["planner"]["prompt"], "--brain B --module mod-a --mrs", "the Planner block's commands carry the module")
    os.remove(ctx.path("bin/argv.log"))
    ctx.brain("plain", md)
    r = ctx.run("W1", "p.html", ctx.path("plain"), "--init", "--project", "Acme", plan=None)
    t.eq(r.rc, 0, "plain run: " + r.text[:160])
    calls = [json.loads(l) for l in ctx.read("bin/argv.log").splitlines()]
    t.eq(calls, [["--brain", ctx.path("plain"), "--json"], ["--brain", ctx.path("plain"), "--planner-prompt"]], "no --module without the flag")
    t.ok("--module" not in blob(ctx.read("p.html"))["planner"]["prompt"], "no module in the plain Planner block")
    r = ctx.run("W1", "m.html", root, "--check", "--module", "mod-a", "--project", "Acme", plan=None)
    t.eq(r.rc, 0, "--check with the module is stable: " + r.text[:160])


def session_model_brain(ctx, workspace, name="proj"):
    """A real explicit plan with the real session_plan.py beside the script: <proj>/projects/{acme-api}, <proj>/ai/ai-brain,
    one dev (`workspace`) and a planner row."""
    shutil.copyfile(os.path.join(HERE, "session_plan.py"), os.path.join(ctx.bin, "session_plan.py"))
    if os.path.isfile(os.path.join(HERE, "status_digest.py")):
        shutil.copyfile(os.path.join(HERE, "status_digest.py"), os.path.join(ctx.bin, "status_digest.py"))
    os.makedirs(ctx.path(name + "/projects/acme-api"))
    task = ("# Acme — Task tracker\n\n## Wave map\n\n"
            "| Status | Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |\n|---|---|---|---|---|---|---|---|---|\n"
            "| ☐ | **W1** | T-1 | — | x | main | acme-dev1 | H1 | — |\n")
    sec5 = ("## 5. Wave map (identity)\n\n| Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |\n|---|---|---|---|---|---|---|---|\n"
            "| **W1** | T-1 | — | x | main | acme-dev1 | H1 | — |\n\n### Sessions\n\n| Session | Goal | Repos | Workspace | Preview |\n|---|---|---|---|---|\n"
            "| acme-dev1 | Dev | acme-api | %s | acme-dev1 |\n| acme-planner | Planning | — | planner | — |\n\n"
            "### Milestones\n\n| Milestone | Title | Exit |\n|---|---|---|\n| H1 | One | W1 merged |\n\n" % workspace)
    md = execute_md("### W1 · a — Alpha — ☐ pending\n" + fence("one"))
    md = md.replace("## 7. Wave prompts", sec5 + "## 7. Wave prompts", 1)
    return ctx.brain(name + "/ai/ai-brain", md, task)


def case_session_model_planner_block_uses_the_project_root(ctx, t):
    """With the real sibling: the Planner block of a session-model plan (no dev on main) is the new prompt, cwd = the project root;
    a legacy plan (a dev on main) keeps the old block, cwd = the planner's folder."""
    brain = session_model_brain(ctx, "own")
    r = ctx.run("W1", "prompts.html", brain, "--init", "--project", "Acme", plan=None)
    t.eq(r.rc, 0, "run: " + r.text[:200])
    d = blob(ctx.read("prompts.html"))
    t.ok(d.get("planner"), "planner block: " + r.text[:300])
    t.eq(d["planner"]["name"], "acme-planner", "planner block present")
    t.has(d["planner"]["prompt"], "SESSION: acme-planner · cwd ~/proj · waits —", "step zero names the project root as cwd (HOME is the temp root)")
    t.has(d["planner"]["prompt"], "the project root", "the new prompt text")
    t.eq(d["plan"]["planner"]["folder"], "~/proj/projects/acme-planner", "the plan blob carries the folder")
    t.eq(d["plan"]["planner"]["cwd"], "~/proj", "the plan blob carries the project root as cwd")
    legacy = session_model_brain(ctx, "main", "leg")
    r = ctx.run("W1", "leg.html", legacy, "--init", "--project", "Acme", plan=None)
    t.eq(r.rc, 0, "legacy run: " + r.text[:200])
    d = blob(ctx.read("leg.html"))
    t.has(d["planner"]["prompt"], "SESSION: acme-planner · cwd ~/leg/projects/acme-planner · waits —", "legacy: the planner's folder")
    t.ok("folder" not in d["plan"]["planner"] and "the project root" not in d["planner"]["prompt"], "legacy block is the 0.28 one")


CASES = [
    ("gate_cell_dash_values_are_not_gates", case_gate_cell_dash_values_are_not_gates),
    ("real_sibling_and_gate_cell", case_real_sibling_and_gate_cell),    ("contract-hooks", case_contract_hooks),
    ("claimed_wave_shows_the_wave_map_status", case_claimed_wave_shows_the_wave_map_status),
    ("planner_block", case_planner_block),
    ("planner_check_names_block", case_planner_check_names_block),
    ("hotfix-prompt-block", case_hotfix_prompt_block),
    ("no-hotfix-no-block", case_no_hotfix_no_block),
    ("no-hotfix-same-bytes-as-0.30.0", case_no_hotfix_same_bytes_as_0_30_0),
    ("module_flag_reaches_session_plan", case_module_flag_reaches_session_plan),
    ("session_model_planner_block_uses_the_project_root", case_session_model_planner_block_uses_the_project_root),
    ("ids_lowercase_suffix", case_ids_lowercase_suffix),
    ("multi_delivery", case_multi_delivery),
    ("bold_status", case_bold_status),
    ("leading_nontext_fence", case_leading_nontext_fence),
    ("summary_promptless_from_wave_map", case_summary_promptless_from_wave_map),
    ("closed_summary", case_closed_summary),
    ("init_template_missing", case_init_template_missing),
    ("init_cases", case_init_cases),
    ("check_idempotent", case_check_idempotent),
    ("title_fallbacks", case_title_fallbacks),
    ("v4_rebuilt_to_v7", case_v4_rebuilt_to_v7),
    ("v5_shell_refreshed_to_v7", case_v5_shell_refreshed),
    ("missing_prompt_card", case_missing_prompt),
    ("typo_id_exits", case_typo_id_exits),
    ("heading_without_fence_is_card", case_heading_without_fence_is_card),
    ("open_waves_missing_from_page_warn", case_open_waves_missing_from_page_warn),
    ("init_project_from_brain", case_init_project_from_brain),
    ("help_shell_version", case_help_shell_version),
    ("missing_without_s7_aborts", case_no_s7_aborts),
    ("dedup_round_trip", case_dedup_round_trip),
    ("zero_width_and_null_session", case_zero_width_null_session),
    ("real_template_hooks", case_real_template),
    ("v5_accepted_junk_rejected", case_v5_page_accepted_and_junk_rejected),
    ("project_precedence", case_project_precedence),
    ("script_escape", case_script_escape),
    ("phase_cards", case_phase_cards),
    ("phase_aggregate", case_phase_aggregate),
    ("wave_title_precedence", case_wave_title_precedence),
    ("summary_wording_follows_wave_status", case_summary_wording_follows_wave_status),
    ("session_json_flag", case_session_json_flag),
    ("session_gate_errors", case_session_gate_errors),
    ("session_sibling", case_session_sibling),
    ("gate-blocks", case_gate_blocks),
    ("gate-passes-sealed", case_gate_passes_sealed),
    ("gate-warns-stale", case_gate_warns_stale),
    ("gate-legacy-untouched", case_gate_legacy_untouched),
    ("gate-missing-sibling-blocks", case_gate_missing_sibling_blocks),
]


def run_case(fn, script, keep):
    root = os.path.realpath(tempfile.mkdtemp(prefix="prompts-regen-selftest-"))
    t = Check()
    try:
        fn(Ctx(script, root), t)
        verdict, why = ("FAIL", "; ".join(p[:150] for p in t.problems[:8])) if t.problems else ("PASS", "")
    except Skip as s:
        verdict, why = "SKIP", str(s)
    except Exception as exc:  # a broken harness or a crashing script is a failure, not a crash
        verdict, why = "FAIL", f"harness error: {exc!r}"
    finally:
        if keep:
            print(f"  kept {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)
    return verdict, why


def main():
    ap = argparse.ArgumentParser(description="Behavioural tests for prompts-regen.py")
    ap.add_argument("--script", default=os.path.join(HERE, "prompts-regen.py"))
    ap.add_argument("--only", help="run a single case by name")
    ap.add_argument("--keep", action="store_true", help="leave the temp trees on disk")
    args = ap.parse_args()
    script = os.path.abspath(os.path.expanduser(args.script))
    if not os.path.isfile(script):
        print(f"script not found: {script}")
        return 2
    cases = [c for c in CASES if not args.only or c[0] == args.only]
    if not cases:
        print(f"unknown case {args.only!r}; known: {', '.join(n for n, _ in CASES)}")
        return 2
    tally = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    for name, fn in cases:
        verdict, why = run_case(fn, script, args.keep)
        tally[verdict] += 1
        print(f"{verdict} {name}" + (f" — {why}" if why else ""))
    print(f"{tally['PASS']} PASS · {tally['FAIL']} FAIL · {tally['SKIP']} SKIP (of {len(cases)})")
    return 1 if tally["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
