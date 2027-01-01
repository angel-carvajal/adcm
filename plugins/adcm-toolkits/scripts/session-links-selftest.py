#!/usr/bin/env python3
"""session-links-selftest - behavioural tests for session-links.py (stdlib only).

Usage:
  python3 session-links-selftest.py [--only SUBSTRING]

Per case: a throwaway project (brain, original clone, session folders with their clones) and a transcript; the hook runs as a
subprocess with the hook JSON on stdin, and every accepted close also goes through the real artifact-guard.py, which must
stay silent. Prints `PASS <case>` or `FAIL <case>: <why>`; exit 1 when any case fails.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
HOOK = os.path.join(HERE, "session-links.py")
GUARD = os.path.join(PLUGIN, "skills", "execution-prompt-architect", "templates", "artifact-guard.py")
TAILNET = os.path.join(PLUGIN, "skills", "artifact-courier", "scripts", "tailnet_preview.py")

PLANS = "https://example.test/artifact/plans"
PROMPTS = "https://example.test/artifact/prompts"
DESIGN = "https://example.test/artifact/design"
REPO = "https://forge.test/grp/app"
MR6 = REPO + "/-/merge_requests/6"

MR_LINE = f"- [🔀 MR !6 · W2 · open]({MR6})"
PLANS_LINE = f"- [P Planes]({PLANS})"
DESIGN_LINE = f"- [D Design]({DESIGN})"
PROMPTS_LINE = f"- [N Prompts]({PROMPTS})"
BLOCK = [MR_LINE, PLANS_LINE, PROMPTS_LINE]
FULL = [MR_LINE, DESIGN_LINE, PLANS_LINE, PROMPTS_LINE]
CLOSE = "Done.\n\n" + "\n".join(BLOCK)

TASK = """# Task

## Wave map

| Status | Wave | Tasks | Session | Depends on |
|---|---|---|---|---|
| ✅ merged | **W1** | T-1 | demo-dev1 | — |
| 🔄 | **W2** | T-2 | demo-dev1 | W1 |
| ☐ | **W3** | T-3 | demo-dev2 | W2 |
"""
EXECUTE = """# Execute

## 5. Wave map

> **Root:** ../projects

### Sessions

| Session | Repos | Workspace | Preview |
|---|---|---|---|
| demo-dev1 | all | own | demo-dev1 |
| demo-dev2 | all | own | demo-dev2 |
"""


def module(path):
    spec = importlib.util.spec_from_file_location(os.path.basename(path)[:-3].replace("-", "_"), path)
    out = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(out)
    return out


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def stamp(seconds_ago=0):
    return datetime.fromtimestamp(time.time() - seconds_ago, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def user(content, ago=30, **extra):
    return {"type": "user", "timestamp": stamp(ago), "message": {"role": "user", "content": content}, **extra}


def assistant(*blocks, key="m"):
    return {"type": "assistant", "timestamp": stamp(), "message": {"id": key, "role": "assistant", "content": list(blocks)}}


def text(value):
    return {"type": "text", "text": value}


def tool(name, ident="t1", **inp):
    return {"type": "tool_use", "id": ident, "name": name, "input": inp}


def courier(*lines):
    """A courier launched and returned in this turn, with the links block `lines`."""
    note = ("<task-notification><task-id>c1</task-id><tool-use-id>a1</tool-use-id><status>completed</status>"
            "<result>COURIER\n=== LINKS ===\n" + "\n".join(lines) + "</result></task-notification>")
    return [assistant(tool("Agent", "a1", subagent_type="adcm-toolkits:courier"), key="c"),
            user([{"type": "tool_result", "tool_use_id": "a1", "content": "Async agent launched. agentId: c1"}], 0),
            user(note, 0, origin={"kind": "task-notification"})]


class Project:
    def __init__(self, remote=REPO + ".git", registry=None, mr="wave/W2 · MR !6 abierto, sin mergear", repos=("app",)):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="session-links-selftest-"))
        root = os.path.join(self.tmp, "demo")
        self.brain = os.path.join(root, "ai-brain")
        rows = [{"file": "plans.html", "title": "Planes", "favicon": "P", "url": PLANS},
                {"file": "design.html", "title": "Design", "favicon": "D", "url": DESIGN},
                {"file": "prompts.html", "title": "Prompts", "favicon": "N", "url": PROMPTS}]
        write(os.path.join(self.brain, "artifacts.json"), json.dumps({"artifacts": rows}) if registry is None else registry)
        write(os.path.join(self.brain, "task.md"), TASK)
        write(os.path.join(self.brain, "execute.md"), EXECUTE)
        old = time.time() - 3600  # untouched by the turn: the guard asks no courier for them
        for name in ("task.md", "execute.md"):
            os.utime(os.path.join(self.brain, name), (old, old))
        self.handoff = os.path.join(self.brain, "handoffs", "W2-01-a.md")
        write(self.handoff, f"# Handoff\n\n- **Branch/MR:** {mr}\n")
        for lane in ("", "demo-dev1", "demo-dev2"):
            for repo in repos:
                clone = os.path.join(root, "projects", lane, repo)
                os.makedirs(clone)
                subprocess.run(["git", "init", "-q", clone], check=True)
                url = remote.replace("app", repo) if repo != "app" else remote
                subprocess.run(["git", "-C", clone, "remote", "add", "origin", url], check=True)
                os.symlink(self.brain, os.path.join(clone, "ai-brain"))
        self.dev1, self.dev2 = (os.path.join(root, "projects", d) for d in ("demo-dev1", "demo-dev2"))
        for lane in (self.dev1, self.dev2):
            write(os.path.join(lane, ".session-env"), f"SESSION_NAME={os.path.basename(lane)}\n"
                                                       f"SESSION_PREVIEW={os.path.basename(lane)}\n")
        self.entries = [user("go")]
        self.transcript = os.path.join(self.tmp, "t.jsonl")
        self.env = {"PATH": os.environ.get("PATH", ""), "HOME": self.tmp, "CLAUDE_PLUGIN_DATA": os.path.join(self.tmp, "data"),
                    "TAILNET_PREVIEW_HOME": os.path.join(self.tmp, "tp"),
                    "CLAUDE_CONFIG_DIR": os.path.join(self.tmp, "config")}

    def proc(self, args, stdin=""):
        p = subprocess.run([sys.executable, "-B", *args], input=stdin, capture_output=True, text=True, env=self.env, timeout=30)
        return p.returncode, p.stdout.strip(), p.stderr.strip()

    def payload(self, message, cwd, **extra):
        with open(self.transcript, "w", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(e) + "\n" for e in self.entries + [assistant(text(message), key="final")]))
        data = {"cwd": cwd or self.dev1, "session_id": "s1", "hook_event_name": "Stop", "stop_hook_active": False,
                "transcript_path": self.transcript, "last_assistant_message": message}
        data.update(extra)
        return json.dumps(data)

    def stop(self, message="Working.", cwd=None, **extra):
        rc, out, err = self.proc([HOOK], self.payload(message, cwd, **extra))
        assert rc == 0 and not err, f"exit {rc}, stderr {err[:200]}"
        return json.loads(out) if out else {}

    def guard(self, message, cwd=None):
        return self.proc([GUARD], self.payload(message, cwd))[1]

    def blocked(self, message, cwd=None, **extra):
        if not extra.get("stop_hook_active"):  # each probe is its own turn: the cap counts per turn
            state = os.path.join(self.tmp, "data", "session-links", "s1.json")
            if os.path.isfile(state):
                os.remove(state)
        out = self.stop(message, cwd, **extra)
        assert out.get("decision") == "block", f"not blocked: {out} for {message!r}"
        lines = out["reason"].split("\n")
        assert "only these lines" in lines[0], lines[0]
        assert "nothing after them" in lines[-1] and "every other hook" in lines[-1], lines[-1]
        return lines[1:-1]

    def install_guard(self):
        """The guard as the owner installs it: `<config dir>/hooks/artifact-guard.py`."""
        path = os.path.join(self.tmp, "config", "hooks", "artifact-guard.py")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copy(GUARD, path)
        return path

    def turn(self, *entries):
        """A new human prompt, then `entries`."""
        self.entries = [user("go", ago=20)] + list(entries)

    def accepted(self, message, cwd=None):
        out = self.stop(message, cwd)
        assert not out, f"rejected: {out}"
        said = self.guard(message, cwd)
        assert not said, f"the guard rejects an accepted close: {said[:300]}"

    def post(self, path, **extra):
        data = {"cwd": self.dev1, "session_id": "s1", "hook_event_name": "PostToolUse", "tool_name": "Write",
                "tool_input": {"file_path": path}, **extra}
        rc, out, err = self.proc([HOOK], json.dumps(data))
        assert rc == 0 and not err, f"exit {rc}, stderr {err[:200]}"
        return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""

    def block(self, cwd=None):
        return self.proc([HOOK, "--block", "--cwd", cwd or self.dev1])[1].split("\n")

    def errors(self):
        path = os.path.join(self.tmp, "data", "session-links", "errors.log")
        if not os.path.isfile(path):
            return ""
        with open(path, encoding="utf-8") as fh:
            return fh.read()


CASES = []


def case(fn=None, **project):
    def add(f):
        CASES.append((f.__name__, f, project))
        return f
    return add(fn) if fn else add


def same(got, want):
    assert got == want, f"got {got}, want {want}"


@case
def block_cli_order_and_no_clutter(p):
    same(p.block(), BLOCK)


@case
def block_cli_for_a_waiting_session(p):
    same(p.block(p.dev2), BLOCK)


@case
def signal_handoff_variants(p):
    for line, sent in ((p.handoff, p.handoff), (p.handoff + " (phase a)", p.handoff),
                       (f"[W2-01-a.md]({p.handoff})", p.handoff), ("/x/notes of W2/close.md", "/x/notes of W2/close.md"),
                       ("docs/close.md", "docs/close.md"), (f"`{p.handoff}`", p.handoff)):
        same(p.blocked(f"Summary.\n\nHANDOFF: {line}\nRun /clear."), [f"HANDOFF: {sent}", "Run /clear."] + BLOCK)


@case
def signal_stop_line(p):
    same(p.blocked("**⛔ STOP**: missing key."), ["**⛔ STOP**: missing key."] + BLOCK)


@case
def signal_handoff_written_this_turn(p):
    p.entries.append(assistant(tool("Write", file_path=p.handoff)))
    same(p.blocked("Saved."), BLOCK)


@case
def pasted_prompt_alone_is_not_an_end(p):
    p.entries = [user("Start a clean session in EXECUTION mode — wave W2.")]
    same(p.stop("Should I take option A or B?"), {})
    p.entries += [assistant(tool("Bash", "b1", command="npm test", run_in_background=True)),
                  user([{"type": "tool_result", "tool_use_id": "b1", "content": "Running in background with ID: b1"}], 0)]
    same(p.stop("Waiting for the tests."), {})


@case
def signal_status_turn(p):
    p.entries.append(assistant(tool("Bash", command="status-digest --brain x --prompt")))
    same(p.blocked("W2 is running."), [PROMPTS_LINE])
    p.accepted(f"W2 is running.\n\n{PROMPTS_LINE}")


@case
def signal_courier_delivery(p):
    p.turn(*courier(PLANS_LINE, DESIGN_LINE, PROMPTS_LINE))
    same(p.blocked("Republished."), FULL)
    p.accepted("Republished.\n\n" + "\n".join(FULL))


@case
def non_end_turn_is_silent(p):
    p.entries.append(assistant(tool("Write", file_path=os.path.join(p.brain, "task.md"))))
    same(p.stop("An answer."), {})


@case
def sub_agent_in_flight_is_silent(p):
    p.entries.append(assistant(tool("Agent", "a9", subagent_type="adcm-toolkits:executor")))
    p.entries.append(user([{"type": "tool_result", "tool_use_id": "a9", "content": "Async agent launched. agentId: e1"}], 0))
    same(p.stop(f"HANDOFF: {p.handoff}"), {})


@case
def blocks_twice_then_system_message(p):
    p.blocked("⛔ stuck.")
    p.blocked("still no links", stop_hook_active=True)
    out = p.stop("still no links", stop_hook_active=True)
    assert list(out) == ["systemMessage"] and PROMPTS_LINE in out["systemMessage"], out
    p.turn()
    p.blocked("⛔ stuck.")  # a new turn counts from zero


@case
def reply_with_the_lines_ends_the_chain(p):
    lines = p.blocked("⛔ stuck.")
    same(p.stop("\n".join(lines), stop_hook_active=True), {})
    same(p.guard("\n".join(lines)), "")


@case
def accept_and_reject_phases_a_b_c(p):
    write(os.path.join(p.brain, "task.md"), TASK)  # a phase a, b or c close needs no courier even so
    for phase in "abc":
        path = os.path.join(p.brain, "handoffs", f"W2-02-{phase}.md")
        head = f"Para ti: nothing.\n\nHANDOFF: {path}\nRun /clear and paste the next prompt.\n\n"
        p.accepted(head + "\n".join(BLOCK))
        p.accepted(head + "\n".join([MR_LINE, DESIGN_LINE, PLANS_LINE, "", PROMPTS_LINE]))
        for bad in ([PLANS_LINE, PROMPTS_LINE], BLOCK + ["Bye."], [f"- [handoff]({REPO}/-/blob/x.md)"] + BLOCK,
                    [PROMPTS_LINE, MR_LINE, PLANS_LINE], [PLANS, MR6, PROMPTS], [MR_LINE, PLANS_LINE]):
            same(p.blocked(head + "\n".join(bad)), [f"HANDOFF: {path}", "Run /clear and paste the next prompt."] + BLOCK)


@case
def reject_lan_without_localhost(p):
    p.entries = [user("Start a clean session in EXECUTION mode — wave W2.")] + courier(PLANS_LINE, DESIGN_LINE, PROMPTS_LINE)
    p.blocked(f"HANDOFF: {p.handoff}\n\n" + "\n".join(FULL[:-1] + ["- [x · LAN](http://192.168.1.2:3000/)", PROMPTS_LINE]))


@case
def mr_named_without_an_address_is_rejected_and_the_lines_pass_the_guard(p):
    lines = p.blocked(f"MR !9 pending.\n\nHANDOFF: {p.handoff}\n\n{PROMPTS_LINE}")
    assert any("merge_requests/9)" in x for x in lines), lines
    same(p.guard("\n".join(lines)), "")


def phase_d(p, *rows):
    path = os.path.join(p.brain, "handoffs", "W2-04-d.md")
    write(path, "# Handoff\n\n- **Branch/MR:** MR !6 abierto\n")
    write(os.path.join(p.brain, "task.md"), TASK)  # a close doc changed this turn: the guard wants the courier's rows
    p.entries += courier(*rows)
    return f"Para ti:\n- MR !6 → review and merge\n\nHANDOFF: {path}\nRun /clear after the merge.\n\n", path


@case
def phase_d_courier_verbatim_is_corrected_in_one_step(p):
    rows = ["- [x · localhost](http://localhost:3000/app)", "- [x · LAN](http://192.168.1.2:3000/app)",
            PLANS_LINE, DESIGN_LINE, PROMPTS_LINE]
    head, _ = phase_d(p, *rows)
    message = head + "\n".join(rows)
    if p.stop(message):
        message = "\n".join(p.blocked(message))
    same(p.stop(message, stop_hook_active=True), {})
    same(p.guard(message), "")


@case
def phase_d_post_tool_use_block_passes_first_try(p):
    head, path = phase_d(p, PLANS_LINE, DESIGN_LINE, PROMPTS_LINE)
    context = p.post(path)
    assert "in place of the courier's" in context, context
    block = context.split("\n")[1:]
    same(block, FULL)
    p.accepted(head + "\n".join(block))


@case
def phase_d_hidden_courier_row_is_kept(p):
    url = "https://example.test/artifact/hidden"
    hidden = f"- [H Hidden]({url})"
    with open(os.path.join(p.brain, "artifacts.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    data["artifacts"].insert(0, {"file": "h.html", "title": "Hidden", "favicon": "H", "url": url,
                                 "in_close_block": False})
    write(os.path.join(p.brain, "artifacts.json"), json.dumps(data))
    head, _ = phase_d(p, hidden, PLANS_LINE, DESIGN_LINE, PROMPTS_LINE)
    lines = p.blocked(head + PROMPTS_LINE)
    assert hidden in lines, lines
    same(p.guard("\n".join(lines)), "")


def preview(p, mapped=False, alive=True):
    tp = module(TAILNET)
    child = subprocess.Popen(["sleep", "30"], start_new_session=True)
    info = tp.proc_info(child.pid)
    write(os.path.join(p.tmp, "tp", "run", "demo-dev1.json"), json.dumps({
        "slug": "demo-dev1", "status": "up", "pid": child.pid, "pgid": info["pgid"], "lstart_epoch": info["epoch"],
        "port": 3190, "https_port": 8444, "mapped": mapped, "tailnet_host": "mac.tail.ts.net" if mapped else None}))
    if not alive:
        child.kill()
        child.wait()
    return child


@case
def preview_of_a_live_lane(p):
    child = preview(p, mapped=True)
    try:
        same(p.block(), [MR_LINE, "- [🖥️ demo-dev1 · localhost](http://localhost:3190/)",
                         "- [🌐 demo-dev1 · tailnet](https://mac.tail.ts.net:8444/)", PLANS_LINE, PROMPTS_LINE])
        p.accepted(f"HANDOFF: {p.handoff}\n\n" + "\n".join(p.block()))
    finally:
        child.kill()


@case
def preview_of_a_dead_process_is_left_out(p):
    preview(p, alive=False)
    same(p.block(), BLOCK)


@case
def post_tool_use_main_thread_only(p):
    context = p.post(p.handoff)
    same(context.split("\n")[1:], BLOCK)
    assert "/clear" in context and "last two lines" in context and "in place of" not in context, context
    same(p.post(p.handoff, agent_id="a1"), "")
    same(p.post(os.path.join(p.brain, "task.md")), "")


@case(repos=("app", "ops"), mr="ops `feat/app-x` · MR !6 · open — app `feat/y` · MR !7")
def mr_repo_named_in_the_bullet(p):
    same(p.block()[:2], [f"- [🔀 MR !6 · W2 · open]({REPO[:-3]}ops/-/merge_requests/6)",
                         f"- [🔀 MR !7 · W2]({REPO}/-/merge_requests/7)"])


@case(repos=("app", "ops"), mr="MR !6 https://forge.test/grp/ops/-/merge_requests/6 · open")
def mr_address_written_in_the_handoff_wins(p):
    same(p.block()[0], "- [🔀 MR !6 · W2 · open](https://forge.test/grp/ops/-/merge_requests/6)")


@case(repos=("app", "ops"), mr="MR !6 abierto")
def mr_without_a_derivable_address_is_logged(p):
    same(p.block(), [PLANS_LINE, PROMPTS_LINE])
    assert "MR 6: no URL derivable" in p.errors(), p.errors()


@case(remote="https://user:secret@github.com/grp/app.git")
def github_pull_url(p):
    same(p.block()[0], "- [🔀 PR #6 · W2 · open](https://github.com/grp/app/pull/6)")


@case(remote="git@forge-alias:grp/app.git")
def ssh_host_alias_resolved(p):
    stub = os.path.join(p.tmp, "bin", "ssh")
    write(stub, "#!/bin/sh\necho 'user git'\necho 'hostname forge.test'\n")
    os.chmod(stub, 0o755)
    p.env["PATH"] = os.path.dirname(stub) + os.pathsep + p.env["PATH"]
    same(p.block()[0], MR_LINE)


@case
def no_registry_is_silent(p):
    other = os.path.join(p.tmp, "elsewhere")
    os.makedirs(other)
    same(p.stop("⛔ x", cwd=other), {})
    same(p.block(other), [""])
    same(p.post(p.handoff, cwd=other), "")


@case(registry='{"artifacts": [{"file": "plans.html", "title": "Planes", "url": "https://example.test/artifact/plans"}]}')
def no_prompts_row_still_closes_with_what_exists(p):
    block = [MR_LINE, f"- [🔗 Planes]({PLANS})"]  # that registry row has no favicon
    same(p.blocked("⛔ x"), ["⛔ x"] + block)
    p.accepted("⛔ x\n\n" + "\n".join(block))


@case(registry="{not json")
def malformed_registry_is_silent(p):
    same(p.stop("⛔ x"), {})


@case
def sub_agent_stop_is_silent(p):
    same(p.stop("⛔ x", agent_id="a1"), {})


@case
def exception_path_logs_one_line(p):
    rc, out, err = p.proc([HOOK], "{nope")
    same((rc, json.loads(out), err), (0, {"systemMessage": "session-links failed, see errors.log"}, ""))
    assert p.errors().count("\n") == 1 and "JSONDecodeError" in p.errors(), p.errors()


def brain_file(p, rel, value):
    path = os.path.join(p.brain, rel)
    write(path, value)
    return path


@case
def guard_owns_a_close_without_courier(p):
    path = brain_file(p, "handoffs/W2-04-d.md", "# Handoff\n\n- **Branch/MR:** MR !6 abierto\n")
    write(os.path.join(p.brain, "task.md"), TASK)
    p.install_guard()
    message = f"HANDOFF: {path}\nRun /clear."
    same(p.stop(message), {})
    assert "courier" in p.guard(message), p.guard(message)
    assert p.stop(message, stop_hook_active=True).get("decision") == "block", "the guard only warns there"


@case
def guard_owns_a_close_with_a_stale_page(p):
    brain_file(p, "plans.html", "<html></html>")
    p.install_guard()
    message = f"HANDOFF: {p.handoff}\nRun /clear."
    same(p.stop(message), {})
    assert '"block"' in p.guard(message), p.guard(message)


@case
def mr_message_address_never_validates_itself(p):
    wrong = "\n".join(BLOCK).replace("grp/app", "grp/typo")
    lines = p.blocked(f"MR !6: {REPO[:-3]}typo/-/merge_requests/6\n\nHANDOFF: {p.handoff}\n\n{wrong}")
    same(lines, [f"HANDOFF: {p.handoff}"] + BLOCK)


@case
def mr_address_in_the_handoff_body_beats_the_clone(p):
    with open(p.handoff, "a", encoding="utf-8") as fh:
        fh.write("\n" * 70 + "Opened https://forge.test/grp/other/-/merge_requests/6 today.\n")
    same(p.block()[0], "- [🔀 MR !6 · W2 · open](https://forge.test/grp/other/-/merge_requests/6)")


@case(repos=("app", "ops"), mr="MR !6 abierto")
def mr_message_address_is_the_last_resort(p):
    head = f"MR !6: {MR6}\n\nHANDOFF: {p.handoff}\n\n"
    line = f"- [🔀 MR !6 · W2 · open]({MR6})"
    same(p.blocked(head + PROMPTS_LINE), [f"HANDOFF: {p.handoff}", line, PLANS_LINE, PROMPTS_LINE])
    p.accepted(head + "\n".join([line, PLANS_LINE, PROMPTS_LINE]))


@case
def mr_and_page_address_forms_are_equivalent(p):
    head = f"HANDOFF: {p.handoff}\nRun /clear.\n\n"
    block = "\n".join(BLOCK)
    for form in ("/", "/diffs", "/commits/", "#note_1", "/diffs?tab=1"):
        p.accepted(head + block.replace("requests/6)", f"requests/6{form})"))
    p.accepted(head + block.replace("artifact/plans)", "artifact/plans/)"))
    for form in ("", "/diffs", "#note_2"):
        p.accepted(head + f"- [MR !9]({REPO}/-/merge_requests/9{form})\n" + block)


@case(repos=("app", "ops"), mr="app · MR !6 abierto")
def mr_named_only_in_prose_is_the_guards_business(p):
    same(p.stop(f"MR !99 and PR #12 landed upstream.\n\nHANDOFF: {p.handoff}\n\n" + "\n".join(BLOCK)), {})


@case
def handoff_line_forms(p):
    h = p.handoff
    for line in (f"handoff: {h}", f"Handoff: {h}", f"**HANDOFF:** `{h}`", f"**HANDOFF**: {h}", f"### HANDOFF: {h}",
                 f"1. HANDOFF: {h}", f"2) **Handoff:** {h}", f"📄 HANDOFF: {h}", f"• HANDOFF: {h}", f"> HANDOFF: {h}",
                 f"HANDOFF (partial): {h}", f"**HANDOFF** (phase a): {h}", f"```\nHANDOFF: {h}\n```", f"HANDOFF:\n{h}",
                 f"HANDOFF:\n- [the handoff]({h})", f"HANDOFF: {h} — phase a.", f"HANDOFF: {h}\r"):
        lines = p.blocked(f"Summary.\n\n{line}")
        same(lines, [f"HANDOFF: {h}"] + BLOCK)
    for prose in ("HANDOFF: el archivo W2-01-a.md dice que falta X", f"HANDOFF: {h} says X is missing", "HANDOFF: none",
                  "HANDOFF:\n\nNothing.", f"The HANDOFF: {h}", f"| HANDOFF: {h} |"):
        same(p.stop(f"I read this:\n{prose}"), {})


@case
def reason_keeps_the_clear_sentence(p):
    for tail, clear in ((f"\nAfter the merge, run /clear.", "After the merge, run /clear."),
                        (" — then run /clear.", "then run /clear."), ("", None)):
        lines = p.blocked(f"Summary.\n\nHANDOFF: {p.handoff}{tail}")
        same(lines, [f"HANDOFF: {p.handoff}"] + ([clear] if clear else []) + BLOCK)
        same(p.stop("\n".join(lines), stop_hook_active=True), {})


@case
def cap_is_two_per_turn_whatever_the_flag(p):
    for _ in range(2):
        assert p.stop("⛔ stuck.").get("decision") == "block"
    for active in (False, True):
        out = p.stop("⛔ stuck.", stop_hook_active=active)
        assert list(out) == ["systemMessage"], out
    p.turn()
    assert p.stop("⛔ stuck.").get("decision") == "block"


@case
def accepted_close_clears_the_counter(p):
    for _ in range(2):
        assert p.stop("⛔ stuck.").get("decision") == "block"
    same(p.stop("⛔ stuck.\n\n" + "\n".join(BLOCK)), {})
    assert p.stop("⛔ stuck.").get("decision") == "block"


@case
def handoff_outside_the_brain_does_not_count(p):
    other = os.path.join(p.dev1, "app", "docs", "handoffs", "guide.md")
    write(other, "# Guide\n")
    p.turn(assistant(tool("Write", file_path=other)))
    same(p.stop("Guide ready, going on."), {})
    same(p.post(other), "")
    assert p.post(os.path.join(p.brain, "modules", "x", "handoffs", "W1-01-a.md")), "a module's handoffs folder counts"
    assert p.post(os.path.join(p.dev1, "app", "ai-brain", "handoffs", "W2-01-a.md")), "the brain through its symlink counts"


@case
def indented_links_are_rejected(p):
    head = f"HANDOFF: {p.handoff}\n\n"
    p.blocked(head + "\n".join("    " + line for line in BLOCK))
    p.blocked(head + "\n".join("\t" + line for line in BLOCK))
    p.accepted(head + "\n".join("   " + line for line in BLOCK))


@case
def phase_d_lists_the_closing_module_and_the_returned_rows(p):
    rows = [{"file": "plans.html", "title": "Planes", "favicon": "P", "url": PLANS},
            {"file": "design.html", "title": "Design", "favicon": "D", "url": DESIGN},
            {"file": "prompts.html", "title": "Prompts", "favicon": "N", "url": PROMPTS}]
    for mod in ("alpha", "beta"):
        rows += [{"file": f"modules/{mod}/{name}.html", "title": f"{name} {mod}", "favicon": "X",
                  "url": f"https://example.test/{mod}/{name}"} for name in ("design", "plans", "prompts")]
    write(os.path.join(p.brain, "artifacts.json"), json.dumps({"artifacts": rows}))
    path = brain_file(p, "modules/alpha/handoffs/W2-04-d.md", "# Handoff\n")
    alpha = [f"- [X {name} alpha](https://example.test/alpha/{name})" for name in ("design", "plans", "prompts")]
    context = p.post(path)
    same([x for x in context.split("\n")[1:] if "example.test" in x], alpha)
    p.turn(*courier(DESIGN_LINE, *alpha))
    lines = p.blocked(f"HANDOFF: {path}\nRun /clear.")
    same([x for x in lines if "example.test" in x], [DESIGN_LINE, *alpha])


@case
def output_is_ascii(p):
    rc, out, err = p.proc([HOOK], p.payload("⛔ stuck.", None))
    assert out.isascii() and "Prompts" in json.loads(out)["reason"], out
    rc, out, err = p.proc([HOOK], json.dumps({"cwd": p.dev1, "session_id": "s1", "hook_event_name": "PostToolUse",
                                              "tool_input": {"file_path": p.handoff}}))
    assert out.isascii() and out, out


@case
def latin1_locale_still_prints_the_lines(p):
    with open(os.path.join(p.brain, "artifacts.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    data["artifacts"][-1]["favicon"] = "📒"
    write(os.path.join(p.brain, "artifacts.json"), json.dumps(data))
    p.env["PYTHONIOENCODING"] = "latin-1"
    out = subprocess.run([sys.executable, "-B", HOOK, "--block", "--cwd", p.dev1], capture_output=True, env=p.env, timeout=30)
    assert out.stdout.decode("utf-8").count("\n") == 3, (out.stdout, p.errors())
    raw = json.dumps(json.loads(p.payload("⛔ stuck.", None)), ensure_ascii=False).encode("utf-8")
    out = subprocess.run([sys.executable, "-B", HOOK], input=raw, capture_output=True, env=p.env, timeout=30)
    assert json.loads(out.stdout)["decision"] == "block", (out.stdout, p.errors())


@case
def unreadable_session_env_only_drops_the_preview(p):
    path = os.path.join(p.dev1, ".session-env")
    os.chmod(path, 0)
    try:
        same(p.block(), BLOCK)
        assert "unreadable" in p.errors(), p.errors()
    finally:
        os.chmod(path, 0o600)


@case
def heartbeat_on_a_main_thread_stop_only(p):
    folder = os.path.join(p.tmp, "data", "session-links")
    p.stop("An answer.", session_id="s-stop")
    p.post("/nowhere/x.txt", session_id="s-post")
    p.stop("x", session_id="s-sub", agent_id="a1")
    other = os.path.join(p.tmp, "elsewhere")
    os.makedirs(other)
    p.stop("x", cwd=other, session_id="s/none")
    same(sorted(x for x in os.listdir(folder) if x.startswith("alive-")), ["alive-s-stop", "alive-s_none"])
    old = os.path.join(folder, "alive-s-stop")
    os.utime(old, (1, 1))
    p.stop("An answer.", session_id="s-stop")
    assert os.path.getmtime(old) > 1, "not touched again"


def installed_pair(p):
    """Both Stop hooks as installed: the guard under the config dir, session-links writing its data under the same one."""
    path = p.install_guard()
    p.env["CLAUDE_PLUGIN_DATA"] = os.path.join(p.tmp, "config", "plugins", "data", "adcm-toolkits-adcm")
    return path


@case
def without_an_installed_guard_the_block_is_asked(p):
    brain_file(p, "plans.html", "<html></html>")
    assert p.blocked(f"HANDOFF: {p.handoff}\nRun /clear."), "nobody else would ask"
    path = brain_file(p, "handoffs/W2-04-d.md", "# Handoff\n")
    write(os.path.join(p.brain, "task.md"), TASK)
    assert p.blocked(f"HANDOFF: {path}\nRun /clear."), "nobody else would ask"


@case
def forgotten_links_block_once_with_both_hooks(p):
    guard = installed_pair(p)
    message = f"HANDOFF: {p.handoff}\nRun /clear."
    ours = p.stop(message)
    theirs = p.proc([guard], p.payload(message, None))[1]
    same((ours.get("decision"), theirs), ("block", ""))
    reply = "\n".join(ours["reason"].split("\n")[1:-1])
    same(p.stop(reply, stop_hook_active=True), {})
    same(p.proc([guard], p.payload(reply, None))[1], "")


@case
def guard_started_first_waits_for_the_heartbeat(p):
    guard = installed_pair(p)
    os.makedirs(p.env["CLAUDE_PLUGIN_DATA"])  # the guard only waits when the plugin has a data folder
    payload = p.payload(f"HANDOFF: {p.handoff}\nRun /clear.", None)
    first = subprocess.Popen([sys.executable, "-B", guard], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                             env=p.env)
    first.stdin.write(payload)
    first.stdin.close()
    time.sleep(0.4)
    same(json.loads(p.proc([HOOK], payload)[1])["decision"], "block")
    same(first.stdout.read().strip(), "")
    first.wait(timeout=30)


@case
def stop_marker_after_bold_quote_or_heading(p):
    for line in ("⛔ x", "  ⛔ x", "**⛔ STOP**", "__⛔ STOP__", "> ⛔ STOP", "> **⛔ STOP**", "## ⛔ STOP"):
        p.blocked(line)
        p.accepted(f"{line}\n\n" + "\n".join(BLOCK))
    for line in ("- ⛔ W3 waits", "* ⛔ x", "1. ⛔ x", "• ⛔ x", "- **⛔ x**", "STOP ⛔ x", "| ⛔ | x |"):
        same(p.stop(line), {})


@case
def prompts_address_compares_normalised(p):
    guard = installed_pair(p)
    message = f"HANDOFF: {p.handoff}\nRun /clear.\n\n" + "\n".join(BLOCK).replace("artifact/prompts)", "artifact/prompts/)")
    same(p.stop(message), {})
    same(p.proc([guard], p.payload(message, None))[1], "")


def running(kind="shell"):
    return [{"id": "b1", "type": kind, "status": "running"}]


@case
def weak_signals_wait_for_running_work_and_questions(p):
    for entries in ([assistant(tool("Write", file_path=p.handoff))], courier(PLANS_LINE, DESIGN_LINE, PROMPTS_LINE)):
        p.turn(*entries)
        same(p.stop("Waiting for the tests.", background_tasks=running()), {})
        same(p.stop("CI is green. ¿Go on with W3?"), {})
        same(p.stop("**Go on with W3?**"), {})
        assert p.blocked("Saved.", background_tasks=[{"id": "b1", "status": "completed"}]), "a finished task is no wait"


@case
def strong_signals_ignore_running_work(p):
    for message in (f"HANDOFF: {p.handoff}", "⛔ stuck.", f"HANDOFF: {p.handoff}\nGo on?"):
        assert p.blocked(message, background_tasks=running("agent")), message


@case(registry=json.dumps({"artifacts": [{"file": "plans.html", "title": "Planes", "favicon": "P", "url": PLANS},
                                          {"file": "prompts.html", "title": "Prompts", "url_alt": PROMPTS}]}))
def prompts_row_of_another_account_only_is_not_demanded(p):
    lines = p.blocked(f"HANDOFF: {p.handoff}")
    same(lines, [f"HANDOFF: {p.handoff}", MR_LINE, PLANS_LINE])
    same(p.stop("\n".join(lines), stop_hook_active=True), {})


def failing_preflight(p, fault):
    write(os.path.join(p.tmp, "site", "sitecustomize.py"),
          "import os, sys, time\nif any('courier_preflight' in a for a in getattr(sys, 'orig_argv', [])):\n    "
          + fault + "\n")
    p.env["PYTHONPATH"] = os.path.join(p.tmp, "site")


@case
def preflight_exit_falls_back_to_the_registry_pages(p):
    failing_preflight(p, "os._exit(2)")
    same(p.blocked(f"HANDOFF: {p.handoff}"), [f"HANDOFF: {p.handoff}"] + BLOCK)
    assert "exit 2" in p.errors(), p.errors()


@case
def preflight_timeout_falls_back_to_the_registry_pages(p):
    failing_preflight(p, "time.sleep(6)")
    same(p.blocked(f"HANDOFF: {p.handoff}"), [f"HANDOFF: {p.handoff}"] + BLOCK)
    assert "TimeoutExpired" in p.errors(), p.errors()


@case
def state_file_that_is_not_a_dict_counts_as_empty(p):
    write(os.path.join(p.tmp, "data", "session-links", "s1.json"), "[1]")
    assert p.stop("⛔ x").get("decision") == "block", p.errors()


@case
def stop_remedy_keeps_the_stop_and_clear_lines(p):
    lines = p.blocked(f"⛔ missing key\n\nHANDOFF: {p.handoff}\nRun /clear.")
    same(lines, ["⛔ missing key", f"HANDOFF: {p.handoff}", "Run /clear."] + BLOCK)
    same(p.blocked("⛔ fix it, then /clear."), ["⛔ fix it, then /clear."] + BLOCK)
    same(p.stop("\n".join(lines), stop_hook_active=True), {})


@case
def handoff_line_with_a_dash(p):
    for dash in ("—", "-", "–"):
        same(p.blocked(f"HANDOFF {dash} {p.handoff}"), [f"HANDOFF: {p.handoff}"] + BLOCK)
    same(p.stop(f"HANDOFF-notes live in {p.handoff}"), {})


@case
def link_forms_compare_equal(p):
    head, block = f"HANDOFF: {p.handoff}\n\n", "\n".join(BLOCK)
    for good in (block.replace("https://forge.test", "HTTPS://Forge.Test"), block.replace("/-/", "/%2D/"),
                 block.replace("artifact/plans)", 'artifact/plans "Planes")'), block + "\u200b\n\ufeff",
                 block.replace("artifact/plans)", "artifact/plans?v=2)"), block.replace("/-/", "/%2D/") + "\u200b"):
        same(p.stop(head + good), {})
    for bad in (block.replace(f"({PLANS})", f"(<{PLANS}>)"), block.replace("- [", "[")):
        p.blocked(head + bad)


@case
def a_page_published_by_the_main_session_is_listed(p):
    rows = [{"file": f"{d}{name}.html", "title": f"{name} {d}", "favicon": "X",
             "url": f"https://example.test/{d}{name}"} for d in ("", "modules/alpha/") for name in ("plans", "prompts", "design")]
    write(os.path.join(p.brain, "artifacts.json"), json.dumps({"artifacts": rows}))
    path = brain_file(p, "modules/alpha/design.html", "<html></html>")
    url = "https://example.test/modules/alpha/design"
    line = f"- [X design modules/alpha/]({url})"
    for named in ({"file_path": path}, {"file_path": "/elsewhere/x.html", "url": url}):
        p.turn(assistant(tool("Artifact", action="publish", **named)))
        assert line in p.blocked("Published."), "the published page is missing"


def main():
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    failed = total = 0
    for name, fn, project in CASES:
        if only and only not in name:
            continue
        total += 1
        p = Project(**project)
        try:
            fn(p)
            print(f"PASS {name}")
        except Exception as exc:
            failed += 1
            print(f"FAIL {name}: {str(exc)[:600] if isinstance(exc, AssertionError) else repr(exc)}")
        finally:
            shutil.rmtree(p.tmp, ignore_errors=True)
    print(f"{total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
