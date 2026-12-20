#!/usr/bin/env python3
"""originals-guard-selftest - O1 of main-thread-guard.py: the original code clones stay on main.

Usage:
  python3 originals-guard-selftest.py [--only SUBSTRING] [--guard PATH] [--mutation]

Harness as in compaction-breaker-selftest.py (imported from the same folder). Each case builds a throwaway project
(brain with an explicit plan, originals under `projects/`, a dev folder, the planner folder) and runs the guard as a
subprocess. --mutation replaces one piece of the guard's O1 code per mutant, re-runs the suite and requires it to fail.
"""
import importlib.util
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("mtg_harness", os.path.join(HERE, "compaction-breaker-selftest.py"))
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
allowed, denied, first = H.allowed, H.denied, H.first
TEMPLATES = os.path.join(os.path.dirname(HERE), "skills", "execution-prompt-architect", "templates")

_init = H.Ctx.__init__


def _init_with_plan_dir(self, guard):
    _init(self, guard)
    self.env["ADCM_GUARD_PLAN_DIR"] = TEMPLATES  # a mutant copy of the guard sits outside the plugin tree


H.Ctx.__init__ = _init_with_plan_dir

SESSIONS = ("| Session | Goal | Repos | Workspace | Preview |\n|---|---|---|---|---|\n| Acme-Dev1 | Build | {repos} | {ws} | — |\n"
            "| Acme-Planner | Planning | — | planner | — |\n")
HOTFIX_ROW = "| Acme-Hotfix | Hotfixes | all | hotfix | acme-hotfix |\n"


class World:
    """<base>/ai/ai-brain (docs) · <base>/projects/{web,api} originals · {Acme-Dev1/web} dev clone · Acme-Planner/ai-brain."""

    def __init__(self, c, base="proj", glyph="☐", ws="own", explicit=True, stamp=None, link=True, keep_docs=True,
                 rootname="projects", rootline=False, repos="web", hotfix=False, devs=True):
        self.c, self.P = c, c.path(base)
        self.rootline, self.repos, self.hotfix_row, self.devs = rootline, repos, hotfix, devs
        c.prompt("modo directo")  # R2 off: bulk cases make many calls; O1 does not depend on it (see the direct-mode case)
        self.R, self.docs = os.path.join(self.P, rootname), os.path.join(self.P, "ai", "ai-brain")
        self.web, self.api = os.path.join(self.R, "web"), os.path.join(self.R, "api")
        self.dev, self.devweb = os.path.join(self.R, "Acme-Dev1"), os.path.join(self.R, "Acme-Dev1", "web")
        self.planner = os.path.join(self.R, "Acme-Planner")
        for d in (self.web, self.api, self.devweb, os.path.join(self.planner, "ai-brain"), self.docs):
            os.makedirs(d, exist_ok=True)
        for d in (self.web, self.api, self.devweb):
            os.makedirs(os.path.join(d, ".git"), exist_ok=True)
            open(os.path.join(d, "README.md"), "w").close()
        self.hotfix, self.hotfixweb = os.path.join(self.R, "Acme-Hotfix"), os.path.join(self.R, "Acme-Hotfix", "web")
        self.hotfixapi = os.path.join(self.hotfix, "api")
        if hotfix:
            for d in (self.hotfixweb, self.hotfixapi):
                os.makedirs(os.path.join(d, ".git"))
                open(os.path.join(d, "README.md"), "w").close()
            if link:
                os.symlink("../../../ai/ai-brain", os.path.join(self.hotfixweb, "ai-brain"))  # the session's brain link
        if link:
            for d, rel in ((self.web, "../../ai/ai-brain"), (self.api, "../../ai/ai-brain"), (self.devweb, "../../../ai/ai-brain")):
                os.symlink(rel, os.path.join(d, "ai-brain"))
        if keep_docs:
            self.docs_write(glyph, ws, explicit, stamp)

    def docs_write(self, glyph="☐", ws="own", explicit=True, stamp=None):
        cols = "Session | Milestone | " if explicit else ""
        seps = "---|---|" if explicit else ""
        row = "| %s | **W1** | T-W1-1 | — | acme-ctx | main | %s— |\n" % (glyph, "Acme-Dev1 | H1 | " if explicit else "")
        with open(os.path.join(self.docs, "task.md"), "w", encoding="utf-8") as fh:
            fh.write("# Acme\n\n## Wave map\n\n| Status | Wave | Tasks | Gate | Skills to load | Base branch | %sDepends on |\n|---|---|---|---|---|---|%s---|\n%s\n## Logbook\n"
                     % (cols, seps, row))
        sec5 = ("## 5. Wave map (identity)\n\n| Wave | Tasks | Gate | Skills to load | Base branch | %sDepends on |\n"
                "|---|---|---|---|---|%s---|\n| **W1** | T-W1-1 | — | acme-ctx | main | %s— |\n" % (cols, seps, "Acme-Dev1 | H1 | " if explicit else ""))
        if explicit:
            if self.rootline:
                sec5 += "\n> **Root:** %s\n" % os.path.relpath(self.R, self.docs)
            table = SESSIONS.format(ws=ws, repos=self.repos)
            if not self.devs:
                table = table.replace("| Acme-Dev1 | Build | %s | %s | — |\n" % (self.repos, ws), "")
            sec5 += ("\n> **Max sessions:** 2\n\n### Sessions\n\n" + table + (HOTFIX_ROW if self.hotfix_row else "")
                     + "\n### Milestones\n\n| Milestone | Title | Exit |\n|---|---|---|\n| H1 | Base | W1 merged |\n")
        s7 = ""
        if stamp:
            s7 = "### W1 · a — Title — 🔄 started\n\n```text\nStart a clean session\nSESSION: Acme-Dev1 · cwd %s · waits —\n```\n" % stamp
        with open(os.path.join(self.docs, "execute.md"), "w", encoding="utf-8") as fh:
            fh.write("# Acme\n\n" + sec5 + "\n## 6. Attack checklists\n\n- none\n\n## 7. Phase prompts\n\n" + s7)


def q(path):
    return shlex.quote(path)


def run_at(c, cwd, cmd, sub=False, **kw):
    c.cwd = cwd
    return c.bash(cmd, sub=sub, **kw)


def deny_all(c, cwd, cmds, name=None, subs=(False, True)):
    return first(*[denied(run_at(c, cwd, x, sub=s), "O1", *([name] if name else [])) and
                   f"{x!r} (sub={s}): {denied(run_at(c, cwd, x, sub=s), 'O1', *([name] if name else []))}" for x in cmds for s in subs])


def allow_all(c, cwd, cmds, subs=(False, True)):
    return first(*[allowed(run_at(c, cwd, x, sub=s)) and f"{x!r}: {allowed(run_at(c, cwd, x, sub=s))}" for x in cmds for s in subs])


def real_clone(c, w, name="web", default="trunk"):
    """Swap the fake .git of an original for a real clone whose remote's default branch is `default` (with a `feat` branch too)."""
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")

    def git(cwd, *a):
        return subprocess.run(["git"] + list(a), cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()
    rem, seed, clone = c.path("remotes", name + ".git"), c.path("seed-" + name), c.path("clone-" + name)
    os.makedirs(rem)
    os.makedirs(seed)
    git(rem, "init", "-q", "--bare", "-b", default)
    git(seed, "init", "-q", "-b", default)
    with open(os.path.join(seed, "a.txt"), "w") as fh:
        fh.write("x\n")
    git(seed, "add", ".")
    git(seed, "commit", "-q", "-m", "init")
    git(seed, "branch", "feat")
    git(seed, "push", "-q", rem, default, "feat")
    git(c.tmp, "clone", "-q", rem, clone)
    shutil.rmtree(os.path.join(getattr(w, name), ".git"))
    shutil.move(os.path.join(clone, ".git"), os.path.join(getattr(w, name), ".git"))
    return git(getattr(w, name), "symbolic-ref", "--short", "refs/remotes/origin/HEAD")  # origin/<default>


def cases():
    out = []

    def add(name):
        def deco(fn):
            out.append((name, fn))
            return fn
        return deco

    @add("o1_edit_tools_in_original")
    def _(c):
        w = World(c)
        c.cwd = w.dev
        probes = [("Write", {"file_path": os.path.join(w.web, "src", "new.txt"), "content": "x"}),
                  ("Edit", {"file_path": os.path.join(w.web, "README.md"), "old_string": "a", "new_string": "b"}),
                  ("MultiEdit", {"file_path": os.path.join(w.api, "x.py"), "edits": []}),
                  ("NotebookEdit", {"notebook_path": os.path.join(w.web, "n.ipynb"), "new_source": "x"})]
        got = [denied(c.tool(t, i, sub=s), "O1", "es un repo original", "<DevN>") for t, i in probes for s in (False, True)]
        name = c.tool("Write", probes[0][1])
        return first(*got, None if "`web`" in name.reason and f"{w.R}/<DevN>/web" in name.reason else f"text: {name.reason}")

    @add("o1_edit_tools_allowed_places")
    def _(c):
        w = World(c)
        c.cwd = w.web
        ok = [os.path.join(w.devweb, "src", "a.txt"), os.path.join(w.dev, "notes.md"), os.path.join(w.planner, "ai-brain", "t.md"),
              os.path.join(w.P, "root-note.md"), os.path.join(w.docs, "task.md"), os.path.join(w.web, "ai-brain", "task.md"),
              os.path.join(w.devweb, "ai-brain", "x.md"), os.path.join(c.tmp, "elsewhere", "f.txt")]
        return first(*[allowed(c.tool(t, {"file_path": p, "content": "x", "old_string": "a", "new_string": "b"}, sub=s))
                       for p in ok for t in ("Write", "Edit") for s in (False, True)])

    @add("o1_git_writes_denied_in_original")
    def _(c):
        w = World(c)
        verbs = ["add .", "commit -m x", "switch main", "checkout -b x", "checkout -- f", "restore f", "reset --hard", "merge x",
                 "rebase main", "cherry-pick abc", "revert abc", "am p.patch", "apply p.patch", "stash", "stash pop", "stash push -m x",
                 "clean -fd", "rm f", "mv a b", "tag v1", "tag -a v1 -m x", "tag -d v1", "branch topic", "branch -D topic", "branch -m new",
                 "push", "push origin main", "worktree add ../x", "pull", "pull origin main", "pull --rebase", "commit --amend",
                 "-c user.name=x commit -m y", "--no-pager add -A"]
        return deny_all(c, w.web, ["git " + v for v in verbs], "web")

    @add("o1_git_reads_allowed_in_original")
    def _(c):
        w = World(c)
        reads = ["status", "status -sb", "log --oneline -5", "diff", "diff --stat HEAD", "show HEAD", "blame README.md", "branch", "branch -a",
                 "branch -vv", "branch --list 'feat*'", "branch --show-current", "branch -r", "branch --merged main", "tag", "tag -l 'v*'",
                 "tag --contains HEAD", "stash list", "stash show -p", "fetch", "fetch --all --prune", "pull --ff-only", "pull --ff-only origin main",
                 "worktree list", "remote -v", "config --get user.name", "rev-parse HEAD", "ls-files", "apply --check p.patch",
                 "commit --dry-run", "push --dry-run", "push -n", "clean -n", "clean -nd", "add -n .", "merge-base HEAD main", "describe --tags",
                 "-C . log -1", "--no-pager log -1"]
        return allow_all(c, w.web, ["git " + v for v in reads])

    @add("o1_git_targets_by_cwd_cd_C_gitdir_worktree")
    def _(c):
        w = World(c)
        rel = os.path.relpath(w.web, w.devweb)
        forms = [(w.web, "git commit -m x"), (w.dev, f"git -C web/../../web commit -m x"),
                 (w.devweb, f"git -C {q(w.web)} commit -m x"), (w.devweb, f"git -C {rel} commit -m x"),
                 (w.dev, f"cd {q(w.web)} && git commit -m x"), (w.dev, f"cd ../web && git commit -m x"),
                 (w.devweb, f"git --git-dir={q(w.web)}/.git commit -m x"), (w.devweb, f"git --git-dir {q(w.web)}/.git --work-tree {q(w.web)} add ."),
                 (w.devweb, f"git --work-tree={q(w.web)} checkout ."), (w.P, "git -C projects/web commit -m x"),
                 (w.devweb, f"GIT_DIR={q(w.web)}/.git git commit -m x"), (w.devweb, f"GIT_WORK_TREE={q(w.web)} git add ."),
                 (w.devweb, f"env GIT_DIR={q(w.web)}/.git git reset --hard"), (w.devweb, f"git -C {q(w.R)} -C web commit -m x"),
                 (w.devweb, f"bash -c 'git -C {q(w.web)} commit -m x'"), (w.devweb, f"sh -c \"cd {q(w.web)} && git add .\""),
                 (w.devweb, f"pushd {q(w.web)} && git commit -m x"), (w.devweb, f"echo go; git -C {q(w.api)} push")]
        return first(*[denied(run_at(c, cwd, cmd, sub=s), "O1", "es un repo original") for cwd, cmd in forms for s in (False, True)])

    @add("o1_dev_and_planner_git_allowed")
    def _(c):
        w = World(c)
        cmds = [(w.devweb, "git commit -m x"), (w.devweb, "git add -A && git commit -m x && git push"), (w.dev, f"git -C {q(w.devweb)} checkout -b t"),
                (w.dev, "cd web && git commit -m x"), (w.dev, f"cd {q(w.devweb)} && git reset --hard"), (w.devweb, "git rebase origin/main"),
                (w.P, f"git -C {q(w.planner)}/ai-brain commit -m x"), (w.planner, "git -C ai-brain push"), (w.docs, "git commit -m x"),
                (w.web, f"git -C {q(w.devweb)} commit -m x"), (w.devweb, "git -C ../.. status"), (w.web, "cd ../Acme-Dev1/web && git add .")]
        return first(*[allowed(run_at(c, cwd, cmd, sub=s)) and f"{cmd!r}: {allowed(run_at(c, cwd, cmd, sub=s))}" for cwd, cmd in cmds for s in (False, True)])

    @add("o1_shell_writes_denied")
    def _(c):
        w = World(c)
        web = q(w.web)
        cmds = [f"echo x > {web}/f", f"echo x >> {web}/f", f"cat a | tee {web}/f", f"tee -a {web}/f < a", f"rm {web}/f", f"rm -rf {web}/src",
                f"mv a {web}/b", f"mv {web}/a /tmp/b", f"cp a {web}/b", f"cp -r a b {web}/", f"cp -t {web} a", f"install a {web}/b", f"rsync -a src/ {web}/",
                f"ln -s a {web}/l", f"sed -i 's/a/b/' {web}/f", f"sed -i.bak 's/a/b/' {web}/f", f"sed --in-place 's/a/b/' {web}/f", f"touch {web}/n",
                f"mkdir {web}/d", f"dd if=/dev/zero of={web}/z", f"find {web} -name x -delete", f"truncate -s 0 {web}/f", f"chmod +x {web}/f",
                f"perl -pi -e 's/a/b/' {web}/f", f"echo x 2> {web}/err", f"cat <<EOF > {web}/f\nbody\nEOF", f"true && rm ../../web/f"]
        got = [deny_all(c, w.devweb, [x for x in cmds if "../../web" not in x], "web")]
        inside = [deny_all(c, w.web, ["echo x > f", "rm f", "rm -rf .", "touch n", "rm *", "sed -i s/a/b/ f", "cp /etc/hosts ./h"], "web")]
        return first(*got, *inside, deny_all(c, w.dev, ["rm ../web/f", "echo x > ../web/f", "mv a ../web/b"], "web"))

    @add("o1_shell_reads_allowed")
    def _(c):
        w = World(c)
        web = q(w.web)
        cmds = [f"cat {web}/README.md", f"ls -la {web}", f"grep -rn 'git commit' {web}", f"cp {web}/a {q(w.devweb)}/a", f"cp -r {web}/src {q(w.devweb)}/",
                f"rsync -a {web}/ {q(w.devweb)}/", f"cat {web}/a > /tmp/out.txt", f"diff {web}/a {q(w.devweb)}/a", f"head -5 {web}/a | wc -l",
                f"echo 'rm -rf {w.web}'", f"echo \"git -C {w.web} commit\" > /tmp/note", f"find {web} -name '*.py'", f"find {web} -type f | xargs wc -l",
                f"sed -n '1,5p' {web}/a", f"sed 's/a/b/' {web}/a > /tmp/b", f"tee /tmp/x < {web}/a", f"cd {web} && ls && cat README.md", f"stat {web}",
                f"python3 -c 'print(1)' {web}", f"ln -s {web}/a /tmp/lnk", f"mkdir -p /tmp/d && touch /tmp/d/f", f"dd if={web}/a of=/tmp/a", f"rm /tmp/old",
                "python3 /x/session_workspace.py --brain /x --session Acme-Planner --refresh", f"cd {web} && git status && git log -1 | head -3"]
        return allow_all(c, w.dev, cmds)

    @add("o1_dev_folder_writes_allowed")
    def _(c):
        w = World(c)
        d = q(w.devweb)
        cmds = [f"echo x > {d}/f", f"rm -rf {d}/build", f"touch {d}/n", f"mv {d}/a {d}/b", f"sed -i s/a/b/ {d}/f", f"cp /tmp/a {d}/a", "echo x > f", "rm -rf build",
                f"mkdir -p {q(w.dev)}/other", f"echo x > {q(w.P)}/note", f"echo x > {q(w.planner)}/ai-brain/f", f"rsync -a /tmp/s/ {d}/", "git clean -fd"]
        return first(allow_all(c, w.devweb, cmds), allow_all(c, w.dev, cmds[:5]))

    @add("o1_compound_commands")
    def _(c):
        w = World(c)
        web, dev = q(w.web), q(w.devweb)
        bad = [f"cd {web} && git commit -m x", f"cd {dev} && cd {web} && git add .", f"ls; cd {web}; rm -f a", f"git status && git -C {web} reset --hard",
               f"echo ok || git -C {web} push", f"cat a | tee {web}/f", f"cd /tmp && cd {web} && echo x > f", f"cd {web}\ngit commit -m x", f"cd {web} && sh -c 'git add .'"]
        good = [f"cd {dev} && git commit -m x", f"cd {web} && git status && cd {dev} && git commit -m x", f"git -C {web} log | head -3 && git -C {dev} add .",
                f"cd {web} && git fetch && git pull --ff-only", f"cd {dev}\ngit commit -m x"]
        return first(deny_all(c, w.devweb, bad, "web"), allow_all(c, w.web, good))

    @add("o1_heredocs_only_mention_paths")
    def _(c):
        w = World(c)
        mention = (f"cat <<'EOF' > /tmp/note.md\nrun git -C {w.web} commit -m x\nrm -rf {w.web}\necho x > {w.web}/f\nEOF")
        dashed = f"cat <<-EOF > /tmp/n.md\n\tgit commit -m x\n\t{w.web}/f\n\tEOF\nls"
        two = f"cat <<A > /tmp/a; cat <<B > /tmp/b\ngit add .\nA\ngit commit\nB"
        msg = f"git commit -m \"$(cat <<'EOF'\nfix: touch {w.web}/f via git add\nEOF\n)\""
        real = f"cat <<EOF > {w.web}/f\nhello\nEOF"
        after = f"cat <<EOF > /tmp/x\ntext\nEOF\ngit -C {w.web} commit -m x"
        return first(allow_all(c, w.devweb, [mention, dashed, two, msg]), deny_all(c, w.devweb, [real, after], "web"))

    @add("o1_quoted_mentions_and_reads_pass")
    def _(c):
        w = World(c)
        cmds = [f"git commit -m 'update {w.web}/f and git -C {w.web} reset'", f"echo 'cd {w.web} && git commit'", f"grep -n 'git push' {q(w.web)}/docs.md",
                f"git log --grep 'git commit' -- {q(w.web)}/a", f"cat {q(w.web)}/a | grep -c 'rm -rf'", f"echo {q(w.web)}"]
        return allow_all(c, w.devweb, cmds)

    @add("o1_paths_with_spaces")
    def _(c):
        w = World(c, base="my proj dir")
        web, dev = q(w.web), q(w.devweb)
        bad = [f"git -C {web} commit -m x", f"cd {web} && git add .", f"echo x > {web}/a\\ b", f"rm {web}/f"]
        good = [f"git -C {dev} commit -m x", f"cd {dev} && git add .", f"cat {web}/a", f"cp {web}/a {dev}/a"]
        c.cwd = w.devweb
        edit = [denied(c.tool("Write", {"file_path": os.path.join(w.web, "a b.txt"), "content": "x"}), "O1", "`web`"),
                allowed(c.tool("Write", {"file_path": os.path.join(w.devweb, "a b.txt"), "content": "x"}))]
        return first(deny_all(c, w.devweb, bad, "web"), allow_all(c, w.devweb, good), *edit)

    @add("o1_symlinked_paths")
    def _(c):
        w = World(c)
        alias = c.path("alias-web")
        os.symlink(w.web, alias)
        inner = os.path.join(w.devweb, "lnk")
        os.symlink(w.web, inner)
        shortcut = os.path.join(w.R, "shortcut")
        os.symlink(w.devweb, shortcut)
        c.cwd = w.dev
        edit = [denied(c.tool("Write", {"file_path": alias + "/f", "content": "x"}), "O1", "`web`"),
                denied(c.tool("Edit", {"file_path": inner + "/f", "old_string": "a", "new_string": "b"}), "O1", "`web`"),
                allowed(c.tool("Write", {"file_path": shortcut + "/f", "content": "x"}))]
        bad = [f"git -C {alias} commit -m x", f"echo x > {inner}/f", f"cd {alias} && git add .", f"rm {alias}/f"]
        good = [f"git -C {shortcut} commit -m x", f"echo x > {shortcut}/f", f"cat {alias}/f", f"git -C {alias} status"]
        return first(*edit, deny_all(c, w.dev, bad, "web"), allow_all(c, w.dev, good))

    @add("o1_shared_brain_through_symlink_writable")
    def _(c):
        w = World(c)
        c.cwd = w.devweb
        files = [os.path.join(w.devweb, "ai-brain", "task.md"), os.path.join(w.web, "ai-brain", "execute.md"), os.path.join(w.docs, "handoffs", "h.md")]
        cmds = [f"echo x >> {q(w.devweb)}/ai-brain/task.md", f"git -C {q(w.devweb)}/ai-brain commit -m x", f"rm {q(w.devweb)}/ai-brain/old.md",
                f"cd ai-brain && git add -A && git commit -m x && git push", f"echo x > {q(w.web)}/ai-brain/n.md", f"sed -i s/a/b/ {q(w.web)}/ai-brain/task.md"]
        return first(*[allowed(c.tool(t, {"file_path": f, "content": "x", "old_string": "a", "new_string": "b"}, sub=s)) for f in files for t in ("Write", "Edit") for s in (False, True)],
                     allow_all(c, w.devweb, cmds), allow_all(c, w.dev, cmds[:1]))

    @add("o1_brain_folder_inside_an_original_stays_writable")
    def _(c):
        w = World(c, link=False)
        inside = os.path.join(w.web, "_brain")
        os.makedirs(inside)
        shutil_copy = [os.path.join(w.docs, f) for f in ("task.md", "execute.md")]
        for f in shutil_copy:
            shutil.copy(f, inside)
        os.symlink("_brain", os.path.join(w.web, "ai-brain"))
        c.cwd = w.dev
        return first(allowed(c.tool("Write", {"file_path": os.path.join(inside, "task.md"), "content": "x"})),
                     allowed(c.tool("Write", {"file_path": os.path.join(w.web, "ai-brain", "n.md"), "content": "x"})),
                     denied(c.tool("Write", {"file_path": os.path.join(w.web, "src", "a.py"), "content": "x"}), "O1", "`web`"),
                     allow_all(c, w.dev, [f"echo x > {q(inside)}/n.md"]), deny_all(c, w.dev, [f"echo x > {q(w.web)}/n.md"], "web"))

    @add("o1_applies_to_sub_agents_and_ignores_direct_mode_and_counters")
    def _(c):
        w = World(c)
        c.cwd = w.dev
        cmd = f"git -C {q(w.web)} commit -m x"
        sub = denied(c.bash(cmd, sub=True), "O1", "web")
        sub_edit = denied(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"}, sub=True), "O1", "web")
        c.prompt("modo directo")
        direct = [denied(c.bash(cmd), "O1", "web"), denied(c.bash(cmd, sub=True), "O1", "web"),
                  denied(c.tool("Edit", {"file_path": os.path.join(w.web, "f"), "old_string": "a", "new_string": "b"}), "O1")]
        c.prompt("modo orquestador")
        for i in range(25):
            c.bash(f"echo {i}")
        spent = [denied(c.bash("echo again"), "R2"), denied(c.bash(cmd), "O1", "web")]
        unattended = denied(c.bash(cmd, env={"ADCM_GUARD_FORCE": "", "CLAUDE_CODE_SESSION_ATTENDED": "0"}), "O1")
        return first(sub, sub_edit, *direct, *spent, unattended, allowed(c.bash("echo fine", sub=True)))

    @add("o1_text_is_short_names_original_and_where_to_work")
    def _(c):
        w = World(c)
        o = run_at(c, w.devweb, f"git -C {q(w.web)} commit -m x")
        text = o.reason.split("]: ", 1)[1] if "]: " in o.reason else o.reason
        return first(denied(o, "O1", "`web`", f"{w.R}/<DevN>/web", "planner"), None if len(text) < 260 and "\n" not in text else f"too long: {len(text)}")

    @add("o1_inactive_legacy_workspace_main")
    def _(c):
        w = World(c, ws="main")
        return first(allow_all(c, w.web, ["git commit -m x", "echo x > f", f"rm {q(w.web)}/f"]),
                     allowed(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"})))

    @add("o1_inactive_implicit_plan")
    def _(c):
        w = World(c, explicit=False)
        return first(allow_all(c, w.web, ["git commit -m x", "echo x > f"]), allowed(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"})))

    @add("o1_inactive_while_a_started_wave_is_stamped_at_the_root")
    def _(c):
        w = World(c, glyph="🔄", stamp="__ROOT__")
        w.docs_write("🔄", "own", True, w.P)
        quiet = [allow_all(c, w.web, ["git commit -m x", "echo x > f"]), allowed(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"}))]
        w.docs_write("🔄", "own", True, w.dev)  # the same wave stamped at its dev folder: the model is in force
        live = [deny_all(c, w.devweb, [f"git -C {q(w.web)} commit -m x"], "web")]
        w.docs_write("☐", "own", True, w.P)  # a pending wave carrying a root stamp does not count
        pending = [deny_all(c, w.devweb, [f"git -C {q(w.web)} commit -m x"], "web")]
        return first(*quiet, *live, *pending)

    @add("o1_verdict_follows_the_plan_files_cache_invalidation")
    def _(c):
        w = World(c)
        cmd = f"git -C {q(w.web)} commit -m x"
        a = deny_all(c, w.devweb, [cmd], "web", subs=(False,))
        w.docs_write("☐", "main")
        b = allow_all(c, w.devweb, [cmd], subs=(False,))
        w.docs_write("☐", "own")
        d = deny_all(c, w.devweb, [cmd], "web", subs=(False,))
        w.docs_write("🔄", "own", True, w.P)
        e = allow_all(c, w.devweb, [cmd], subs=(False,))
        return first(a, b, d, e)

    @add("o1_project_without_brain_or_plan_is_untouched")
    def _(c):
        w = World(c, link=False)
        w2 = World(c, base="bare", link=False, keep_docs=False)
        for d in (w.web, w2.web):
            pass
        os.symlink("../../ai/ai-brain", os.path.join(w2.web, "ai-brain"))  # a link to a folder with no plan files
        nobrain = [allow_all(c, w.web, ["git commit -m x", "echo x > f"]), allowed(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"}))]
        noplan = [allow_all(c, w2.web, ["git commit -m x", "echo x > f"]), allowed(c.tool("Write", {"file_path": os.path.join(w2.web, "f"), "content": "x"}))]
        return first(*nobrain, *noplan)

    @add("o1_corrupt_plan_fails_open_and_silent")
    def _(c):
        w = World(c)
        for name in ("task.md", "execute.md"):
            with open(os.path.join(w.docs, name), "wb") as fh:
                fh.write(b"\xff\xfe\x00| | |\n" + os.urandom(300) + b"\n## 5.\n| Wave | Session |\n|---|\n### Sessions\n| Session | Workspace |\n")
        return first(allow_all(c, w.web, ["git commit -m x", "echo x > f"]), allowed(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"})))

    @add("o1_no_session_plan_module_fails_open_and_silent")
    def _(c):
        w = World(c)
        empty = c.path("no-templates")
        os.makedirs(empty)
        env = {"ADCM_GUARD_PLAN_DIR": empty}
        return first(allowed(run_at(c, w.web, "git commit -m x", env=env)), allowed(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"}, env=env)),
                     allowed(run_at(c, w.web, "git commit -m x", env=env, sub=True)))

    @add("o1_forced_fault_fails_open_and_silent")
    def _(c):
        w = World(c)
        env = {"ADCM_GUARD_TEST_FAULT": "originals"}
        return first(allowed(run_at(c, w.web, "git commit -m x", env=env)), allowed(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"}, env=env)))

    @add("o1_unreadable_plan_dir_and_oversize_command_fail_open")
    def _(c):
        w = World(c)
        huge = "echo " + "x" * 20000 + f" > {q(w.web)}/f"
        os.chmod(w.docs, 0)
        try:
            gone = allowed(run_at(c, w.web, "git commit -m x"))
        finally:
            os.chmod(w.docs, 0o755)
        return first(gone, allowed(run_at(c, w.devweb, huge)))

    @add("o1_other_tools_and_non_project_dirs_pass")
    def _(c):
        w = World(c)
        c.cwd = w.web
        plain = c.path("plain")
        os.makedirs(plain)
        return first(allowed(c.tool("Read", {"file_path": os.path.join(w.web, "README.md")})), allowed(c.tool("Grep", {"pattern": "x", "path": w.web})),
                     allowed(c.tool("Glob", {"pattern": "*", "path": w.web})), allow_all(c, plain, ["git commit -m x", "echo x > f", "rm -rf build"]))

    @add("o1_the_other_original_and_unlinked_repos")
    def _(c):
        w = World(c)
        c.cwd = w.dev
        extra = os.path.join(w.R, "docs-only")
        os.makedirs(os.path.join(extra, ".git"))  # no ai-brain link: not under a plan, left alone
        return first(deny_all(c, w.dev, [f"git -C {q(w.api)} commit -m x", f"echo x > {q(w.api)}/f"], "api"),
                     allow_all(c, w.dev, [f"git -C {q(extra)} commit -m x"]))

    @add("o1_custom_root_name_found_through_the_brain_link")
    def _(c):
        w = World(c, rootname="code", rootline=True)
        web = q(w.web)
        edit = [denied(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"}), "O1", "`web`"),
                allowed(c.tool("Write", {"file_path": os.path.join(w.devweb, "f"), "content": "x"}))]
        return first(*edit, deny_all(c, w.devweb, [f"git -C {web} commit -m x", f"echo x > {web}/f"], "web"),
                     deny_all(c, w.P, ["git -C code/web commit -m x", "rm code/web/README.md"], "web"),
                     deny_all(c, w.web, ["git commit -m x"], "web"), allow_all(c, w.devweb, ["git commit -m x", f"cat {web}/README.md"]),
                     allow_all(c, w.P, ["git -C code/web log -1", "ls code"]))

    @add("o1_custom_root_without_a_root_line_is_not_covered")
    def _(c):
        w = World(c, rootname="code")
        return first(allow_all(c, w.devweb, [f"git -C {q(w.web)} commit -m x"]), allowed(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"})))

    @add("o1_named_repo_without_link_is_protected")
    def _(c):
        w = World(c, repos="web")
        os.remove(os.path.join(w.web, "ai-brain"))
        free = os.path.join(w.R, "free")
        os.makedirs(os.path.join(free, ".git"))
        os.remove(os.path.join(w.api, "ai-brain"))
        got = [deny_all(c, w.devweb, [f"git -C {q(w.web)} commit -m x", f"echo x > {q(w.web)}/f"], "web"),
               denied(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"}), "O1", "`web`"),
               allow_all(c, w.devweb, [f"git -C {q(w.api)} commit -m x", f"git -C {q(free)} commit -m x"])]
        return first(*got)

    @add("o1_every_clone_named_when_a_dev_has_all")
    def _(c):
        w = World(c, repos="—")
        os.remove(os.path.join(w.api, "ai-brain"))
        return first(deny_all(c, w.devweb, [f"git -C {q(w.api)} commit -m x"], "api"), allow_all(c, w.devweb, ["git commit -m x"]))

    @add("o1_subshell_cd_does_not_leak")
    def _(c):
        w = World(c)
        web = q(w.web)
        good = [f"(cd {web} && ls); git commit -m x", f"(cd {web}); echo x > f", f"(cd {web} && git log -1) && rm build", f"echo \"(cd {web})\"; git commit -m x",
                f"( cd {web}; ls ) ; (cd /tmp; git commit -m x)", f"x=$(cd {web} && ls); git add ."]
        bad = [f"(cd {web} && git commit -m x)", f"( cd {web} ; rm f )", f"cd /tmp; (cd {web}; echo x > f)", f"(ls; (cd {web} && git add .))",
               f"((cd {web} && git commit -m x))", f"(git -C {web} push)", f"echo a; (cd {web} && touch n); ls"]
        return first(allow_all(c, w.dev, good), deny_all(c, w.dev, bad, "web"))

    @add("o1_entries_are_judged_by_their_parent_folder")
    def _(c):
        w = World(c)
        web, dev = q(w.web), q(w.devweb)
        bad = [f"rm {web}/ai-brain", f"rm -f {web}/ai-brain", f"mv {web}/ai-brain /tmp/x", f"mv /tmp/x {web}/ai-brain", f"ln -sfn ../x {web}/ai-brain",
               f"ln -s /tmp/x {web}/newlink", f"unlink {web}/ai-brain", f"cd {web} && rm ai-brain"]
        good = [f"rm {web}/ai-brain/old.md", f"mv /tmp/x {web}/ai-brain/n.md", f"rm -f {dev}/ai-brain", f"ln -sfn ../x {dev}/ai-brain", f"mv {dev}/ai-brain /tmp/y",
                f"ln -s {web}/README.md /tmp/l", f"echo x >> {web}/ai-brain/task.md", f"cp /tmp/x {web}/ai-brain/c.md"]
        return first(deny_all(c, w.dev, bad, "web"), allow_all(c, w.dev, good))

    @add("o1_git_reads_are_an_allowlist_unknown_subcommands_denied")
    def _(c):
        w = World(c)
        web = q(w.web)
        reads = ["status", "log --oneline", "diff HEAD~1", "show HEAD:README.md", "blame -L1,2 README.md", "grep -n todo", "ls-files -o", "ls-tree HEAD",
                 "ls-remote origin", "cat-file -p HEAD", "rev-parse --show-toplevel", "rev-list --count HEAD", "describe --always", "shortlog -sn",
                 "merge-base HEAD main", "name-rev HEAD", "for-each-ref refs/heads", "show-ref --heads", "count-objects -v", "check-ignore -v x",
                 "diff-tree --no-commit-id -r HEAD", "diff-index HEAD", "reflog", "reflog show HEAD", "var GIT_AUTHOR_IDENT", "version", "--version",
                 "help log", "fsck", "branch", "branch -vv", "tag -l", "stash list", "stash show", "worktree list", "remote", "remote -v", "remote show origin",
                 "remote get-url origin", "config --get user.name", "config --get-regexp 'remote.*'", "config --list", "config -l", "config get user.name",
                 "config list", "config user.name", "submodule", "submodule status", "submodule summary", "notes list", "notes show HEAD", "bisect log",
                 "symbolic-ref HEAD", "symbolic-ref --short HEAD", "sparse-checkout list", "format-patch --stdout -1", "archive HEAD", "archive -o /tmp/o.tar HEAD", "remote update", "bundle create /tmp/b.bundle --all",
                 "apply --check p.patch", "apply --stat p.patch", "commit --dry-run", "push --dry-run", "add -n .", "clean -n", "commit --help", "commit -h",
                 "rebase -h", "checkout --help", "fetch", "fetch origin", "pull --ff-only", "diff --output=/tmp/d.diff", "format-patch -o /tmp/p -1",
                 "hash-object README.md", "bundle verify /tmp/b.bundle", "lfs ls-files", "whatchanged -1", "cherry -v"]
        writes = ["checkout-index -a -f", "read-tree HEAD", "update-index --skip-worktree README.md", "update-index --assume-unchanged README.md",
                  "submodule update --init", "config user.email x@example.com", "config --add a.b c", "config --unset a.b", "config set a.b c", "config -e",
                  "remote add up git@example.com:a/b.git", "remote set-url origin x", "remote remove origin", "bisect start", "bisect reset",
                  "sparse-checkout set src", "symbolic-ref HEAD refs/heads/x", "symbolic-ref -d HEAD", "notes add -m x", "format-patch -1", "lfs pull", "prune",
                  "init", "mergetool", "difftool", "reflog expire --all", "reflog delete HEAD@{1}", "fsck --lost-found", "hash-object -w README.md",
                  "gc", "repack -a", "update-ref refs/heads/x HEAD", "worktree add ../x", "worktree remove x", "stash push", "stash drop", "stash clear",
                  "bundle create web/b.bundle HEAD", "lfs pull", "replace a b", "commit-tree HEAD^{tree}", "mktag", "foo", "some-new-subcommand", "svn rebase",
                  "archive -o web/out.tar HEAD", "diff --output=README.md", "format-patch -o src -1", "pull --ff-only origin feat",
                  "push git@example.com:x/y.git"]
        out_of = f"archive -o {q(os.path.join(w.devweb, 'o.tar'))} HEAD"
        return first(allow_all(c, w.web, ["git " + x for x in reads], subs=(False,)), allow_all(c, w.web, ["git " + out_of], subs=(False,)),
                     deny_all(c, w.web, ["git " + x for x in writes], "web", subs=(False,)),
                     deny_all(c, w.devweb, [f"git -C {web} {x}" for x in ("update-index --skip-worktree README.md", "read-tree HEAD", "config a.b c")], "web"))

    @add("o1_fetch_and_pull_in_a_real_clone_by_refspec")
    def _(c):
        w = World(c)
        head = real_clone(c, w, "web", "trunk")
        ok = ["fetch", "fetch origin", "fetch --all --prune", "fetch origin feat", "fetch origin trunk:refs/remotes/origin/trunk",
              "fetch origin '+refs/heads/*:refs/remotes/origin/*'", "fetch git@example.com:team/web.git", "fetch https://example.com/team/web.git",
              "fetch --tags origin", "fetch --dry-run origin feat:feat", "pull --ff-only", "pull --ff-only origin", "pull --ff-only origin trunk",
              "pull --ff-only origin HEAD", "pull --ff-only origin refs/heads/trunk", "pull --dry-run", "status", "log -1"]
        bad = ["fetch origin feat:feat", "fetch origin trunk:trunk", "fetch origin +feat:refs/heads/feat", "fetch --update-head-ok origin trunk:trunk",
               "fetch origin feat:refs/remotes-not/x", "pull --ff-only origin feat", "pull --ff-only origin main", "pull origin trunk", "pull",
               "pull --rebase", "pull --ff-only origin trunk feat", "pull --ff-only origin feat:feat"]
        # a clone with no origin/HEAD file falls back to main and master
        w2 = World(c, base="p2")
        fallback_ok = ["pull --ff-only origin main", "pull --ff-only origin master", "pull --ff-only"]
        fallback_bad = ["pull --ff-only origin feat", "pull --ff-only origin develop"]
        return first(None if head == "origin/trunk" else f"fixture: origin/HEAD is {head}", allow_all(c, w.web, ["git " + x for x in ok], subs=(False,)),
                     deny_all(c, w.web, ["git " + x for x in bad], "web", subs=(False,)),
                     deny_all(c, w.devweb, [f"git -C {q(w.web)} {x}" for x in ("fetch origin feat:feat", "pull --ff-only origin feat")], "web", subs=(False,)),
                     allow_all(c, w2.web, ["git " + x for x in fallback_ok], subs=(False,)),
                     deny_all(c, w2.web, ["git " + x for x in fallback_bad], "web", subs=(False,)))

    @add("o1_sed_and_perl_in_place_only_with_a_real_switch")
    def _(c):
        w = World(c)
        web = q(w.web)
        bad = [f"sed -i s/a/b/ {web}/f", f"sed -i.bak s/a/b/ {web}/f", f"sed -ni 's/a/b/p' {web}/f", f"sed --in-place s/a/b/ {web}/f",
               f"sed --in-place=.bak s/a/b/ {web}/f", f"sed -i '' s/a/b/ {web}/f", f"sed -E -i s/a/b/ {web}/f", f"perl -pi -e 's/a/b/' {web}/f",
               f"perl -i.bak -pe 's/a/b/' {web}/f", f"perl -pi.bak -e 's/a/b/' {web}/f", f"perl -lpi -e 's/a/b/' {web}/f", f"perl -i -ne 'print' {web}/f",
               f"perl -Mstrict -pi -e 1 {web}/f", f"perl --in-place -pe 1 {web}/f"]
        good = [f"perl -MList::Util=sum -e 'print 1' {web}/f", f"perl -Mstrict -ne 'print' {web}/f", f"perl -I lib -ne print {web}/f",
                f"perl -Ilib -e 1 {web}/f", f"perl -le 'print 1' {web}/f", f"perl -ne 'print if /i/' {web}/f", f"perl -e 'print \"hi\"' {web}/f",
                f"perl -MFile::Spec -MData::Dumper -e 1 {web}/f", f"perl -lne 'print' {web}/f", f"perl -nle 'print $_' {web}/f",
                f"sed -n 1p {web}/f", f"sed -E 's/a/b/' {web}/f", f"sed -e 's/i/j/' {web}/f", f"sed -n -e 's/a/b/p' {web}/f", f"sed -l 5 p {web}/f",
                f"sed -s -n 1p {web}/f", f"perl -v {web}", f"perl -c {web}/f"]
        return first(deny_all(c, w.devweb, bad, "web", subs=(False,)), allow_all(c, w.devweb, good, subs=(False,)),
                     deny_all(c, w.web, ["sed -i s/a/b/ f", "perl -pi -e 1 f"], "web", subs=(False,)), allow_all(c, w.web, ["perl -MList::Util -e 1 f", "sed -n 1p f"], subs=(False,)))

    @add("o1_find_exec_xargs_patch_tar_unzip_curl_wget_write_to_an_original")
    def _(c):
        w = World(c)
        web, tmp = q(w.web), "/tmp"
        bad = [f"find {web} -name '*.pyc' -exec rm {{}} +", f"find {web} -name x -exec rm -f {{}} \\;", f"find {web} -execdir rm {{}} \\;",
               f"find {web} -ok rm {{}} \\;", f"find {web} -name x -exec sed -i s/a/b/ {{}} +", f"find {web} -type f -exec chmod 600 {{}} +",
               f"find {web} -name x -exec touch {{}} \\;", f"find {web} -name x -exec mv {{}} /tmp/ \\;", f"find /tmp -name x -exec cp {{}} {web}/ \\;",
               f"find {web} -name x | xargs rm", f"find {web} -name x | xargs rm -f", f"find {web} -name x | xargs -n1 rm", f"find {web} -name x | xargs -I{{}} mv {{}} /tmp/",
               f"find {web} -name '*.sh' | xargs chmod +x", f"find {web} -name x | xargs sed -i s/a/b/", f"find {web} -print0 | xargs -0 rm",
               f"patch -p1 -d {web} < /tmp/p.diff", f"patch -p1 --directory={web} < /tmp/p.diff", f"cd {web} && patch -p1 < /tmp/p.diff",
               f"tar -xzf /tmp/x.tgz -C {web}", f"tar xzf /tmp/x.tgz -C {web}", f"tar -xf /tmp/x.tar --directory={web}", f"tar -zxvf /tmp/x.tgz -C {web}",
               f"cd {web} && tar -xzf /tmp/x.tgz", f"unzip /tmp/x.zip -d {web}", f"unzip -o /tmp/x.zip -d {web}", f"cd {web} && unzip /tmp/x.zip",
               f"curl -o {web}/f https://example.com/x", f"curl -sSo {web}/f https://example.com/x", f"curl --output {web}/f https://example.com/x",
               f"curl -fsSL https://example.com/x -o {web}/f", f"cd {web} && curl -O https://example.com/x", f"cd {web} && curl -sSLO https://example.com/x",
               f"curl --output-dir {web} -O https://example.com/x", f"wget -O {web}/f https://example.com/x", f"wget -qO {web}/f https://example.com/x",
               f"wget -P {web} https://example.com/x", f"wget --directory-prefix={web} https://example.com/x", f"cd {web} && wget https://example.com/x",
               f"cd {web} && bash <<'EOF'\nrm f\nEOF", f"bash <<'EOF'\ncd {web}\ngit commit -am x\nEOF", f"sh <<EOF\ngit -C {web} add .\nEOF",
               f"cat <<'EOF' | bash\nrm {web}/f\nEOF", f"bash -s <<'EOF'\necho x > {web}/f\nEOF", f"sudo bash <<EOF\ntouch {web}/f\nEOF",
               f"bash -c \"$(cat <<'EOF'\nrm {web}/f\nEOF\n)\""]
        good = [f"find {web} -name x -exec grep -l y {{}} +", f"find {web} -name x -exec cat {{}} \\;", f"find {web} -name x | xargs wc -l", f"find {web} -name x | xargs grep -l y",
                f"find {web} -name x | xargs ls -l", f"find /tmp -name x -exec rm {{}} +", f"find /tmp -name x | xargs rm", f"find {web} -name x -exec cp {{}} /tmp/ \\;",
                "patch --dry-run -p1 < /tmp/p.diff", f"cd {web} && patch --dry-run -p1 < /tmp/p.diff", "patch -p1 -d /tmp/x < /tmp/p.diff",
                f"tar -tzf /tmp/x.tgz", f"tar -czf /tmp/x.tgz -C {web} .", f"tar -xzf /tmp/x.tgz -C /tmp/out", f"tar -xOf /tmp/x.tar a", f"cd {web} && tar -tf /tmp/x.tar",
                f"cd {web} && tar -czf /tmp/web.tgz .", "unzip -l /tmp/x.zip", f"cd {web} && unzip -l /tmp/x.zip", "unzip /tmp/x.zip -d /tmp/out", f"unzip -p /tmp/x.zip a",
                "curl -s https://example.com/x", f"cd {web} && curl -s https://example.com/x | jq .", "curl -o /tmp/f https://example.com/x", "curl -sSL https://example.com/x -o /tmp/f",
                f"cd {web} && curl -o /tmp/f https://example.com/x", f"cd {web} && curl -o - https://example.com/x", f"cd {web} && curl -sS -H 'X-A: b' https://example.com/x",
                "wget -O /tmp/f https://example.com/x", "wget -qO- https://example.com/x", f"cd {web} && wget -qO- https://example.com/x", f"cd {web} && wget -O - https://example.com/x",
                f"cd {web} && wget --spider https://example.com/x", "wget -P /tmp https://example.com/x", f"bash <<'EOF'\nls {web}\ngit -C {web} log -1\ncat {web}/README.md\nEOF",
                f"cat <<'EOF' | bash\necho hi\nEOF", f"cat <<'EOF' > /tmp/s.sh\nrm {web}/f\nEOF", f"cat <<'EOF' | tee /tmp/s.sh\nrm {web}/f\nEOF",
                f"bash <<'EOF'\ncd /tmp\ngit commit -am x\nEOF"]
        return first(deny_all(c, w.devweb, bad, "web", subs=(False,)), allow_all(c, w.devweb, good, subs=(False,)))

    @add("o1_a_heredoc_marker_inside_quotes_is_text_not_a_heredoc")
    def _(c):
        w = World(c)
        web = q(w.web)
        bad = [f"echo '<<EOF'\ngit -C {web} commit -m x\nEOF", f"echo \"use <<EOF here\"\nrm {web}/f", f"git commit -m 'doc <<EOF' --allow-empty\necho x > {web}/f",
               f"echo '<<-EOF'\nrm {web}/f\nEOF", f"echo \"a <<'EOF'\"\ntouch {web}/f\nEOF", f"echo 'it'\"'\"'s <<EOF'\nrm {web}/f",
               f"x='<<EOF'; echo $x\ncd {web} && git add .\nEOF"]
        good = [f"echo '<<EOF'\nls\nEOF", f"cat <<'EOF' > /tmp/n\nmention {web}/f and git -C {web} commit\nEOF", f"git commit -m \"$(cat <<'EOF'\nfix {web}/f\nEOF\n)\"",
                f"echo \"$(cat <<EOF\nrm {web}/f\nEOF\n)\" > /tmp/o", f"# it's a note\ncat <<'EOF' > /tmp/n\nrm {web}/f\nEOF", f"echo 'a' <<EOF > /tmp/x\nrm {web}/f\nEOF"]
        return first(deny_all(c, w.devweb, bad, "web", subs=(False,)), allow_all(c, w.devweb, good, subs=(False,)))

    @add("o1_inactive_while_a_started_wave_is_stamped_at_the_folder_of_the_repos")
    def _(c):
        w = World(c, glyph="🔄", stamp="__ROOT__")
        cmd = f"git -C {q(w.web)} commit -m x"
        w.docs_write("🔄", "own", True, w.R)  # the folder that holds the repos (<project>/projects)
        at_repos = [allow_all(c, w.devweb, [cmd, f"echo x > {q(w.web)}/f"], subs=(False,)), allowed(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"}))]
        w.docs_write("🔄", "own", True, w.P)
        at_project = [allow_all(c, w.devweb, [cmd], subs=(False,))]
        w.docs_write("🔄", "own", True, w.dev)
        live = [deny_all(c, w.devweb, [cmd], "web", subs=(False,))]
        w.docs_write("☐", "own", True, w.R)
        pending = [deny_all(c, w.devweb, [cmd], "web", subs=(False,))]
        return first(*at_repos, *at_project, *live, *pending)

    @add("o1_edit_tools_with_a_file_path_that_is_not_a_string_behave_as_before")
    def _(c):
        w = World(c)
        c.cwd = w.web
        odd = [5, ["x"], {"a": 1}, None, True, 0, "", [os.path.join(w.web, "f")], {"path": os.path.join(w.web, "f")}]
        got = [allowed(c.tool(t, {"file_path": v, "content": "x", "old_string": "a", "new_string": "b"}, sub=s)) for v in odd for t in ("Write", "Edit") for s in (False, True)]
        got += [allowed(c.tool("NotebookEdit", {"notebook_path": v, "new_source": "x"})) for v in odd]
        return first(*got, denied(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"}), "O1", "`web`"))

    @add("o1_relative_cd_and_C_from_above_the_project")
    def _(c):
        w = World(c)
        rel = os.path.relpath(w.web, c.tmp)  # proj/projects/web: the cwd is above the whole project
        reldev = os.path.relpath(w.devweb, c.tmp)
        bad = [f"cd {rel} && git commit -m x", f"git -C {rel} commit -m x", f"cd {rel} && echo x > f", f"cd {rel}\ngit commit -m x", f"git -C {os.path.dirname(rel)} -C web commit -m x",
               f"cd {os.path.dirname(rel)} && cd web && git commit -m x", f"pushd {rel} && rm -f f"]
        good = [f"cd {reldev} && git commit -m x", f"git -C {reldev} commit -m x", f"cd {rel} && git status", f"git -C {rel} log -1", f"cd {rel} && ls && cat README.md",
                f"cd {reldev} && echo x > f", f"git -C {rel} fetch && git -C {rel} pull --ff-only"]
        return first(deny_all(c, c.tmp, bad, "web", subs=(False,)), allow_all(c, c.tmp, good, subs=(False,)))

    @add("o1_git_writing_outputs_and_a_push_to_the_path_of_an_original")
    def _(c):
        w = World(c)
        web = q(w.web)
        bad = [f"git archive -o {web}/o.tar HEAD", f"git diff --output={web}/d.diff", f"git log --output {web}/l.txt", f"git format-patch -o {web}/p -1",
               f"git push {web} HEAD:refs/heads/x", f"git push {w.web} main", "git push ../../web main"]
        good = ["git archive -o /tmp/o.tar HEAD", "git diff --output=/tmp/d.diff", "git push origin main", "git push ../Acme-Dev1/web main", "git push git@example.com:a/b.git"]
        return first(deny_all(c, w.devweb, bad, "web", subs=(False,)), allow_all(c, w.devweb, good, subs=(False,)))

    @add("o1_ordinary_commands_are_never_denied_corpus")
    def _(c):
        w = World(c)
        real_clone(c, w, "web", "main")
        plain = c.path("plain")
        os.makedirs(os.path.join(plain, ".git"))
        web, dev = q(w.web), q(w.devweb)
        in_original = [  # the originals are read, searched, fetched, fast-forwarded: never denied
            "git status", "git status -sb", "git status --porcelain=v2 --branch", "git log --oneline -20", "git log --graph --decorate --all", "git log -p -- README.md",
            "git log --since=2.weeks --author=x", "git log origin/main..HEAD", "git diff", "git diff --stat", "git diff --name-only HEAD~1", "git diff origin/main...HEAD",
            "git diff --cached", "git show HEAD", "git show HEAD --stat", "git blame README.md", "git branch -a", "git branch -vv", "git branch -r --merged",
            "git branch --show-current", "git branch --list 'feat/*'", "git tag", "git tag -l 'v*'", "git tag --sort=-creatordate", "git describe --tags --abbrev=0",
            "git remote -v", "git remote show origin", "git remote get-url origin", "git config --get remote.origin.url", "git config user.email", "git config --list --show-origin",
            "git stash list", "git stash show -p stash@{0}", "git worktree list", "git submodule status", "git ls-files", "git ls-files -o --exclude-standard",
            "git ls-tree -r HEAD --name-only", "git ls-remote --heads origin", "git rev-parse --abbrev-ref HEAD", "git rev-parse HEAD", "git rev-list --count HEAD",
            "git rev-list --left-right --count origin/main...HEAD", "git cat-file -t HEAD", "git cat-file -p HEAD:README.md", "git grep -n TODO", "git grep -il foo -- '*.py'",
            "git shortlog -sn", "git merge-base HEAD origin/main", "git for-each-ref --sort=-committerdate refs/heads", "git count-objects -vH", "git reflog -10",
            "git symbolic-ref --short HEAD", "git fetch", "git fetch --all --prune", "git fetch origin", "git fetch origin main", "git fetch --tags", "git pull --ff-only",
            "git pull --ff-only origin main", "git --no-pager log -1", "git -C . status", "git -c color.ui=never diff", "git --version", "git help commit", "git commit --help",
            "git var GIT_AUTHOR_IDENT", "git check-ignore -v node_modules", "git diff-tree --no-commit-id --name-only -r HEAD", "git whatchanged -1",
            f"git -C {web} log -1", f"cd {web} && git status && git diff --stat | tail -3", f"git -C {web} fetch --prune && git -C {web} log origin/main -3"]
        shell_in_original = [
            "ls", "ls -la", "ls -R src | head", "cat README.md", "head -20 README.md", "tail -f /dev/null | head -1", "wc -l README.md", "grep -rn 'TODO' .", "grep -c foo README.md",
            "find . -name '*.py'", "find . -type f -newer README.md", "find . -name '*.tmp' -print", "find . -name '*.py' | xargs wc -l", "find . -name '*.py' | xargs grep -l def",
            "find . -name x -exec grep -l y {} +", "sed -n '1,10p' README.md", "sed -E 's/a/b/' README.md", "awk '{print $1}' README.md", "perl -ne 'print if /x/' README.md",
            "perl -MList::Util=sum -e 'print sum(1,2)'", "perl -le 'print 1'", "cut -d, -f1 README.md", "sort README.md | uniq -c", "diff README.md /tmp/other", "du -sh .", "stat README.md",
            "file README.md", "tree -L 2", "cp README.md /tmp/README.copy", "cp -r src /tmp/src.copy", "rsync -a ./ /tmp/web-copy/", "tar -czf /tmp/web.tgz .", "tar -tzf /tmp/web.tgz",
            "unzip -l /tmp/x.zip", "curl -s https://example.com/api | jq .", "curl -o /tmp/out.json https://example.com/api", "curl -I https://example.com", "wget -qO- https://example.com",
            "wget -O /tmp/f https://example.com", "patch --dry-run -p1 < /tmp/p.diff", "python3 -c 'print(1)'", "python3 -m json.tool README.md", "node -e 'console.log(1)'",
            "echo hello", "echo hello > /tmp/hello.txt", "pwd", "which git", "env | sort", "date", "true && echo ok", "jq . package.json", "shasum README.md", "md5 README.md",
            "bash -c 'ls'", "cat README.md | grep -n x | head -3", "echo 'git commit' | cat", "ls $HOME > /dev/null"]
        in_dev = [
            "git add -A", "git commit -m x", "git commit --amend --no-edit", "git checkout -b feat/x", "git switch main", "git reset --hard origin/main", "git rebase origin/main",
            "git merge origin/main", "git stash", "git stash pop", "git clean -fd", "git push -u origin HEAD", "git pull", "git cherry-pick abc", "git tag v1", "git branch -D x",
            "git config user.name x", "git remote add up git@example.com:a/b.git", "git submodule update --init", "git worktree add ../x", "git restore .", "git rm -r old", "git mv a b",
            "echo x > f", "echo x >> f", "rm -rf build", "rm f", "mv a b", "cp /tmp/a a", "touch n", "mkdir -p d/e", "sed -i s/a/b/ f", "sed -i.bak s/a/b/ f", "perl -pi -e 's/a/b/' f",
            "chmod +x f", "ln -s a b", "tar -xzf /tmp/x.tgz", "tar -xzf /tmp/x.tgz -C .", "unzip /tmp/x.zip", "curl -O https://example.com/x", "curl -o f https://example.com/x",
            "wget https://example.com/x", "wget -O f https://example.com/x", "patch -p1 < /tmp/p.diff", "find . -name '*.pyc' -delete", "find . -name x -exec rm {} +",
            "find . -name x | xargs rm", "dd if=/dev/zero of=z bs=1 count=1", "tee f < /tmp/a", "npm install", "python3 build.py", f"git -C {dev} commit -m x",
            f"cd {dev} && git add . && git commit -m x", f"bash <<'EOF'\ncd {dev}\ngit commit -am x\nEOF", f"echo x > {dev}/f", f"rm {dev}/f", f"cp /tmp/a {dev}/a",
            f"curl -o {dev}/f https://example.com", f"tar -xzf /tmp/x.tgz -C {dev}", f"unzip /tmp/x.zip -d {dev}", f"find {dev} -name x -exec rm {{}} +", f"find {dev} | xargs rm"]
        in_planner = ["git -C ai-brain commit -am x", "git -C ai-brain push", "echo x > ai-brain/f", "rm ai-brain/old.md", "cp /tmp/a ai-brain/a", "sed -i s/a/b/ ai-brain/task.md",
                      "git add -A", "git commit -m x", "tar -xzf /tmp/x.tgz", "curl -o plan.md https://example.com", "mkdir new", "touch note.md", "git status",
                      "echo x > f", "cd ai-brain && git commit -m x && git push", f"git -C {q(w.docs)} commit -m x", f"echo x > {q(w.docs)}/handoffs/h.md"]
        unrelated = ["git add -A", "git commit -m x", "git reset --hard", "git push", "git checkout -b x", "git pull", "echo x > f", "rm -rf build", "sed -i s/a/b/ f", "touch f",
                     "tar -xzf /tmp/x.tgz", "unzip /tmp/x.zip", "curl -O https://example.com/x", "wget https://example.com/x", "patch -p1 < /tmp/p.diff", "find . -delete",
                     "find . -name x | xargs rm", "cp /tmp/a a", "mv a b", "perl -pi -e 1 f", "cd /tmp && rm -f zz", "git -C . commit -m x", "dd if=/dev/zero of=z count=1",
                     f"git -C {q(plain)} commit -m x", f"echo x > {q(plain)}/f", f"bash <<'EOF'\nrm f\nEOF", "git stash", "git clean -fd"]
        total = len(in_original) + len(shell_in_original) + len(in_dev) + len(in_planner) + len(unrelated)
        return first(None if total >= 120 else f"corpus too small: {total}",
                     allow_all(c, w.web, in_original + shell_in_original, subs=(False,)), allow_all(c, w.devweb, in_dev, subs=(False,)),
                     allow_all(c, w.planner, in_planner, subs=(False,)), allow_all(c, plain, unrelated, subs=(False,)),
                     allow_all(c, w.dev, [x for x in in_dev if dev not in x][:20], subs=(True,)))

    @add("hotfix-folder-writable")
    def _(c):
        w = World(c, hotfix=True)
        d = q(w.hotfixweb)
        cmds = [f"git -C {d} commit -m x", f"git -C {d} checkout -b hotfix/H-001-x", f"git -C {d} push -u origin HEAD", f"echo x > {d}/f", f"rm -rf {d}/build",
                f"cd {d} && git add -A && git commit -m x", "git commit -m x", "echo x > f"]
        edits = [allowed(c.tool(t, {"file_path": os.path.join(w.hotfixweb, "src", "a.txt"), "content": "x", "old_string": "a", "new_string": "b"}, sub=s))
                 for t in ("Write", "Edit") for s in (False, True)]
        c.cwd = w.hotfixweb
        return first(*edits, allow_all(c, w.hotfixweb, cmds), allow_all(c, w.hotfix, cmds[:5]))

    @add("originals-denied-from-hotfix")
    def _(c):
        w = World(c, hotfix=True)
        web = q(w.web)
        cmds = [f"git -C {web} commit -m x", f"cd {web} && git add .", f"echo x > {web}/f", f"rm {web}/f", "git -C ../../web commit -m x", "echo x > ../../web/f"]
        c.cwd = w.hotfixweb
        edit = denied(c.tool("Write", {"file_path": os.path.join(w.web, "f"), "content": "x"}), "O1", "`web`")
        return first(edit, deny_all(c, w.hotfixweb, cmds[:3] + [cmds[4], cmds[5]], "web"), deny_all(c, w.hotfix, cmds[:3], "web"))

    @add("planner-plus-hotfix-only-active")
    def _(c):
        w = World(c, hotfix=True, devs=False)
        cmd = f"git -C {q(w.web)} commit -m x"
        return first(deny_all(c, w.hotfixweb, [cmd, f"echo x > {q(w.web)}/f"], "web"), allow_all(c, w.hotfixweb, ["git commit -m x"]))

    @add("hotfix-not-legacy")
    def _(c):
        w = World(c, hotfix=True)
        cmd = f"git -C {q(w.web)} commit -m x"
        got = [deny_all(c, w.devweb, [cmd], "web", subs=(False,)), deny_all(c, w.hotfixweb, [cmd], "web", subs=(False,))]
        w.docs_write("☐", "main", True)  # a Workspace main dev stays the 0.28 model whatever else the table holds
        return first(*got, allow_all(c, w.devweb, [cmd], subs=(False,)))

    # Tables of real tool calls: (label, tool, payload). Tool "Bash" payload is the command, any other tool payload is a file path.
    # Tokens: @H = the hotfix clone (quoted, absolute) · @O = the original `web` (quoted, absolute) · @UP = relative path from the cwd to <root>
    # ("../.." from the clone, ".." from the session root). Every entry runs from both cwds, as main thread and as sub-agent.
    HOTFIX_ALLOWED = [
        ("git fetch", "Bash", "git fetch"),
        ("git fetch prune", "Bash", "git fetch origin --prune"),
        ("git switch -c from origin/main", "Bash", "git switch -c hotfix/H-012-total-leaves-out-vat origin/main"),
        ("git checkout -b", "Bash", "git checkout -b hotfix/H-013-x origin/main"),
        ("git add -A", "Bash", "git add -A"),
        ("git add path", "Bash", "git add src/total.ts tests/total.test.ts"),
        ("git commit -m", "Bash", 'git commit -m "fix(total): include VAT in the total"'),
        ("git commit -am", "Bash", "git commit -am 'fix: vat'"),
        ("git commit --amend", "Bash", "git commit --amend --no-edit"),
        ("git push -u origin", "Bash", "git push -u origin hotfix/H-012-total-leaves-out-vat"),
        ("git rebase origin/main", "Bash", "git rebase origin/main"),
        ("git rebase --continue", "Bash", "git rebase --continue"),
        ("git push --force-with-lease", "Bash", "git push --force-with-lease origin hotfix/H-012-total-leaves-out-vat"),
        ("git stash", "Bash", "git stash"),
        ("git stash pop", "Bash", "git stash pop"),
        ("git restore file", "Bash", "git restore src/total.ts"),
        ("git restore --staged", "Bash", "git restore --staged ."),
        ("git status + diff + log", "Bash", "git status --short && git diff && git log --oneline -5"),
        ("git -C clone commit", "Bash", 'git -C @H commit -m "fix: vat"'),
        ("git -C clone add", "Bash", "git -C @H add -A"),
        ("git -C clone push", "Bash", "git -C @H push -u origin HEAD"),
        ("git -C clone fetch", "Bash", "git -C @H fetch origin"),
        ("npm test", "Bash", "npm test"),
        ("npm run build", "Bash", "npm run build"),
        ("pnpm install", "Bash", "pnpm install --frozen-lockfile"),
        ("pnpm test filter", "Bash", "pnpm test -- --run total"),
        ("yarn install", "Bash", "yarn install"),
        ("pytest -q", "Bash", "pytest -q tests/test_total.py"),
        ("python3 -m pytest", "Bash", "python3 -m pytest -x -q"),
        ("python3 -m pip install", "Bash", "python3 -m pip install -r requirements.txt"),
        ("make test", "Bash", "make test"),
        ("make build", "Bash", "make build"),
        ("echo > file", "Bash", "echo 'export const VAT = 0.16' > src/vat.ts"),
        ("echo >> file", "Bash", "echo 'more' >> CHANGELOG.md"),
        ("redirect abs path", "Bash", "echo x > @H/src/vat.ts"),
        ("printf > file", "Bash", "printf '%s\\n' one two > notes.txt"),
        ("sed -i", "Bash", "sed -i 's/0.15/0.16/' src/vat.ts"),
        ("sed -i abs path", "Bash", "sed -i.bak 's/a/b/' @H/src/vat.ts"),
        ("mkdir -p", "Bash", "mkdir -p src/lib/tax"),
        ("rm file in clone", "Bash", "rm src/old-total.ts"),
        ("rm -rf build dir", "Bash", "rm -rf dist"),
        ("rm abs path in clone", "Bash", "rm @H/src/old-total.ts"),
        ("cp inside clone", "Bash", "cp src/total.ts src/total.bak"),
        ("mv inside clone", "Bash", "mv src/total.ts src/totals.ts"),
        ("touch", "Bash", "touch src/new.ts"),
        ("gh pr create", "Bash", "gh pr create --fill --title 'H-012: total leaves out VAT' --base main"),
        ("glab mr create", "Bash", "glab mr create --fill --target-branch main --title 'H-012: total leaves out VAT'"),
        ("hotfix-log take", "Bash", "hotfix-log take H-012 --repos web"),
        ("hotfix-log review", "Bash", "hotfix-log review H-012 --mr 'web!87'"),
        ("cross-repo cd ../api commit", "Bash", 'cd ../api && git commit -m "fix: vat in api"', "web"),
        ("cross-repo git -C ../api", "Bash", "git -C ../api commit -am 'fix: vat'", "web"),
        ("cross-repo cd api commit", "Bash", 'cd api && git commit -m "fix: vat in api"', "root"),
        ("cross-repo abs api clone add", "Bash", "git -C @HA add -A && git -C @HA commit -m x"),
        ("cross-repo write in api clone", "Bash", "echo x > @HA/src/vat.ts"),
        ("cross-repo Write in api clone", "Write", "@HA/src/vat.ts"),
        ("brain handoff via abs brain path", "Bash", "echo '# handoff H-012' > @B/handoffs/h-012.md"),
        ("brain handoff via brain link", "Bash", "echo '# handoff H-012' > @H/ai-brain/handoffs/h-012.md"),
        ("brain Write via brain link", "Write", "@H/ai-brain/handoffs/h-012.md"),
        ("source session env and dev", "Bash", "source ../.session-env && npm run dev", "web"),
        ("docker compose session project", "Bash", 'docker compose -p "$SESSION_PROJECT_ID" up -d'),
        ("git pull --rebase", "Bash", "git pull --rebase"),
        ("git branch -D", "Bash", "git branch -D hotfix/H-011-x"),
        ("gh pr view", "Bash", "gh pr view 12"),
        ("glab mr view", "Bash", "glab mr view 12"),
        ("screenshot evidence in clone", "Bash", "echo x > evidence/H-012-before.png"),
        ("Write screenshot evidence", "Write", "@H/evidence/H-012-after.png"),
        ("python3 launcher hotfix-log", "Bash", "python3 ~/.claude/bin/hotfix-log take H-012"),
        ("chain &&", "Bash", "git fetch && git switch -c hotfix/H-014-x origin/main && npm test"),
        ("cd sub/dir && first", "Bash", "cd src/lib && npm test && git add -A"),
        ("cd sub/dir && write", "Bash", "cd src/lib && echo x > out.txt"),
        ("env prefix", "Bash", "CI=1 NODE_ENV=test npm test"),
        ("env prefix git", "Bash", "GIT_AUTHOR_NAME=Acme git commit -m x"),
        ("quoted path with spaces", "Bash", 'echo x > "docs/release notes/a b.md"'),
        ("quoted abs path with spaces", "Bash", 'cp "@H/docs/a b.md" "@H/docs/c d.md"'),
        ("mkdir quoted spaces", "Bash", 'mkdir -p "docs/release notes"'),
        ("pipe to tee in clone", "Bash", "npm test 2>&1 | tee test.log"),
        ("Write abs path", "Write", "@H/src/total.ts"),
        ("Edit abs path", "Edit", "@H/src/total.ts"),
        ("Write relative path", "Write", "src/total.ts"),
        ("Edit relative path", "Edit", "src/total.ts"),
        ("Write new test file", "Write", "@H/tests/total.test.ts"),
        ("MultiEdit abs path", "MultiEdit", "@H/src/total.ts"),
    ]
    HOTFIX_DENIED = [
        ("redirect abs path into original", "Bash", "echo x > @O/src/total.ts"),
        ("redirect append into original", "Bash", "echo x >> @O/CHANGELOG.md"),
        ("redirect ../../repo", "Bash", "echo x > @UP/web/src/total.ts"),
        ("git -C original commit", "Bash", "git -C @O commit -m x"),
        ("git -C original add", "Bash", "git -C @O add -A"),
        ("git -C ../../repo commit", "Bash", "git -C @UP/web commit -m x"),
        ("cd original && git add", "Bash", "cd @O && git add -A"),
        ("cd original && git commit", "Bash", "cd @O && git add -A && git commit -m x"),
        ("cd ../../repo && git add", "Bash", "cd @UP/web && git add ."),
        ("rm in original", "Bash", "rm @O/src/total.ts"),
        ("cp from clone into original", "Bash", "cp @H/src/total.ts @O/src/total.ts"),
        ("cp relative into original", "Bash", "cp src/total.ts @UP/web/src/total.ts"),
        ("mv into original", "Bash", "mv @H/src/total.ts @O/src/total.ts"),
        ("sed -i on original", "Bash", "sed -i 's/a/b/' @O/src/total.ts"),
        ("sed -i ../../repo", "Bash", "sed -i 's/a/b/' @UP/web/src/total.ts"),
        ("mkdir in original", "Bash", "mkdir -p @O/src/new"),
        ("tee into original", "Bash", "echo x | tee @O/f"),
        ("tee -a into original", "Bash", "npm test 2>&1 | tee -a @O/test.log"),
        ("ln -s link inside original", "Bash", "ln -s @H/src/total.ts @O/total-link.ts"),
        ("git -C original checkout -b", "Bash", "git -C @O checkout -b x"),
        ("git -C original pull", "Bash", "git -C @O pull"),
        ("Write original abs", "Write", "@O/src/total.ts"),
        ("Edit original abs", "Edit", "@O/src/total.ts"),
        ("Write original README", "Write", "@O/README.md"),
        ("Edit via ../../repo", "Edit", "@UP/web/src/total.ts"),
    ]

    def table_problems(c, cwd, rows, up, verdict, label):
        """First wrong row as `[label] command -> guard's verdict`, from `cwd`, main thread and sub-agent."""
        w = c.world
        for lab, tool, payload, *only in rows:
            if only and only[0] != ("web" if cwd == w.hotfixweb else "root"):  # a row with a 4th field runs from that cwd only
                continue
            for sub in (False, True):
                fix = q if tool == "Bash" else str
                text = payload.replace("@HA", fix(w.hotfixapi)).replace("@H", fix(w.hotfixweb)).replace("@O", fix(w.web)).replace("@B", fix(w.docs))
                text = text.replace("@UP", up)
                c.cwd = cwd
                if tool == "Bash":
                    out = c.bash(text, sub=sub)
                else:
                    path = text if os.path.isabs(text) else os.path.join(cwd, text)
                    out = c.tool(tool, {"file_path": text if os.path.isabs(text) else path, "content": "x", "old_string": "a", "new_string": "b", "edits": []}, sub=sub)
                bad = verdict(out)
                if bad:
                    return f"[{label}: {lab}] cwd={os.path.basename(cwd)} sub={sub} {tool}: {text!r} -> {bad}"
        return None

    @add("hotfix-folder-real-commands")
    def _(c):
        w = c.world = World(c, hotfix=True)
        if len(HOTFIX_ALLOWED) < 50:
            return f"corpus too small: {len(HOTFIX_ALLOWED)}"
        return first(table_problems(c, w.hotfixweb, HOTFIX_ALLOWED, "../..", allowed, "allowed"),
                     table_problems(c, w.hotfix, HOTFIX_ALLOWED, "..", allowed, "allowed"))

    @add("hotfix-session-originals-denied-real-commands")
    def _(c):
        w = c.world = World(c, hotfix=True)
        if len(HOTFIX_DENIED) < 12:
            return f"corpus too small: {len(HOTFIX_DENIED)}"

        def o1(out):
            return denied(out, "O1", "web")
        return first(table_problems(c, w.hotfixweb, HOTFIX_DENIED, "../..", o1, "denied"),
                     table_problems(c, w.hotfix, HOTFIX_DENIED, "..", o1, "denied"))

    return out


MUTANTS = [
    ("sub_agents_skipped", 'why = originals(tool, ti, cwd)', 'why = None if is_sub(d) else originals(tool, ti, cwd)'),
    ("legacy_ignored", 'if not devs or sp.is_legacy(', 'if not devs or False and sp.is_legacy('),
    ("implicit_ignored", 'if not explicit:', 'if False:'),
    ("root_stamp_ignored", 'in tops:', 'in set():'),
    ("brain_not_exempt", 'if any(under(rp, b) for b in brains):', 'if False:'),
    ("pull_always_allowed", 'if "--ff-only" not in opts or len(pos) > 2:\n        return True', 'if True:\n        return False'),
    ("pull_always_denied", 'if "--ff-only" not in opts or len(pos) > 2:\n        return True', 'if True:\n        return True'),
    ("pull_any_branch", 'return len(pos) == 2 and pos[1].replace("refs/heads/", "", 1) not in default_branches(eff)', 'return False'),
    ("pull_origin_head_ignored", 'if head.startswith("ref: refs/remotes/origin/"):', 'if False:'),
    ("fetch_local_destination_allowed", 'if colon and dest and not dest.startswith("refs/remotes/"):', 'if False:'),
    ("fetch_update_head_ok_allowed", 'if "--update-head-ok" in opts:', 'if False:'),
    ("unknown_git_subcommand_allowed", '    else:\n        write = True\n    return dirs if write else outs', '    else:\n        write = False\n    return dirs if write else outs'),
    ("git_help_denied", 'if sub is None or "--help" in opts or "-h" in opts:', 'if sub is None:'),
    ("git_config_set_allowed", 'return len(pos) > 1\n\n\ndef default_branches', 'return False\n\n\ndef default_branches'),
    ("git_remote_add_allowed", '"remote": (("show", "get-url", "update"), True)', '"remote": ((), True)'),
    ("git_output_file_ignored", 'out.append(nxt)\n        elif a.split("=", 1)[0] in names', 'pass\n        elif a.split("=", 1)[0] in names'),
    ("push_to_a_path_ignored", 'remote = pos[0] if pos and ("/" in pos[0] or pos[0][:1] in ".~") else ""', 'remote = ""'),
    ("dry_run_ignored", 'if sub in GIT_WRITES and ("--dry-run" in opts or', 'if sub in GIT_WRITES and (False and "--dry-run" in opts or'),
    ("sed_perl_any_i", 'if ch in INPLACE_ARG[prog]:\n                    break', 'pass'),
    ("sed_in_place_ignored", 'elif prog in INPLACE_ARG and edits_in_place(prog, core):', 'elif False:'),
    ("find_exec_ignored", 'for sub in find_exec(core):', 'for sub in []:'),
    ("xargs_roots_ignored", 'if XARGS in argv and prev and', 'if False and'),
    ("unpack_ignored", 'elif prog in ("tar", "gtar", "bsdtar", "unzip", "patch"):', 'elif False:'),
    ("download_ignored", 'elif prog in ("curl", "wget"):', 'elif False:'),
    ("shell_heredoc_body_dropped", 'elif waiting[0][2]:  # MUTATION-KEY: o_shell_heredoc', 'elif False:'),
    ("quoted_heredoc_marker_counts", 'if m.start() in spots:', 'if True:'),
    ("folder_stamp_not_root", 'real(os.path.dirname(root)), real(root)}', 'real(os.path.dirname(root))}'),
    ("cd_and_C_not_search_starts", '+ reach[:16]))', '+ []))'),
    ("non_string_file_path_judged", 'named = next((v for v in (ti.get("file_path"), ti.get("notebook_path")) if isinstance(v, str) and v), "")', 'named = ti.get("file_path") or ti.get("notebook_path") or ""'),
    ("cache_ignores_execute", 'sig(os.path.join(docs, "execute.md")),', 'None,'),
    ("heredoc_bodies_parsed", 'strip_heredocs(str(ti.get("command") or ""))', 'str(ti.get("command") or "")'),
    ("git_C_ignored", 'if a == "-C":', 'if a == "-Cx":'),
    ("cp_reads_denied", '.extend(dest or args[-1:] if len(args) > 1 or dest else [])', '.extend(args)'),
    ("realpath_skipped", 'return fs(os.path.realpath, path, default=path)\n\n\ndef under', 'return path\n\n\ndef under'),
    ("errors_not_swallowed", 'except (Exception, SystemExit):', 'except KeyboardInterrupt:'),
    ("stash_list_denied", '"stash": (("list", "show"), False)', '"stash": ((), False)'),
    ("branch_listing_denied", '    return bool(positional(rest))\n\n\ndef config_writes', '    return True\n\n\ndef config_writes'),
    ("redirects_ignored", 'through, entry = list(writes), []', 'through, entry = [], []'),
    ("gitdir_ignored", 'dirs += [a.split("=", 1)[1] for a in env', 'dirs += [] and [a.split("=", 1)[1] for a in env'),
    ("root_line_ignored", 'sp.find_root(docs, None, sp.parse_meta(execute)["root"])', 'sp.find_root(docs, None, None)'),
    ("scan_off", 'for name in kids[:12] if len(kids) <= 12 else []:', 'for name in []:'),
    ("named_repos_ignored", 'if brain == docs or (brain is None and "*" in repos) or name in repos:', 'if brain == docs:'),
    ("all_ignored", 'if brain == docs or (brain is None and "*" in repos) or name in repos:', 'if brain == docs or name in repos:'),
    ("subshell_leaks", 'cmd = scope_subshells(raw)', 'cmd = raw'),
    ("entry_through_link", 'os.path.join(real(os.path.dirname(p)), os.path.basename(p)) if entry else real(p)', 'real(p)'),
    ("ln_dest_through", '(entry if prog == "ln" else through)', '(through)'),
    ("cd_not_followed", 'for argv, here in (commands(cmd, cwd) if tool == "Bash" else []):', 'for argv, here in ([(a, cwd) for a, _ in commands(cmd, cwd)] if tool == "Bash" else []):'),
]

# First case that kills each mutant (measured with every case run per mutant). Mutation runs it first and stops there, so a
# mutant costs one case instead of every case before its killer; a stale name falls back to the full order, so nothing is
# skipped. The two hotfix tables kill no mutant first: the guard's O1 code is exercised by the earlier cases, the tables
# pin real commands and run at full size (every entry, both cwds, both threads) in the plain run and in this fallback.
KILLER = {
    "sub_agents_skipped": "o1_edit_tools_in_original",
    "legacy_ignored": "o1_inactive_legacy_workspace_main",
    "implicit_ignored": "o1_unreadable_plan_dir_and_oversize_command_fail_open",
    "root_stamp_ignored": "o1_inactive_while_a_started_wave_is_stamped_at_the_root",
    "brain_not_exempt": "o1_brain_folder_inside_an_original_stays_writable",
    "pull_always_allowed": "o1_git_writes_denied_in_original",
    "pull_always_denied": "o1_git_reads_allowed_in_original",
    "pull_any_branch": "o1_git_reads_are_an_allowlist_unknown_subcommands_denied",
    "pull_origin_head_ignored": "o1_fetch_and_pull_in_a_real_clone_by_refspec",
    "fetch_local_destination_allowed": "o1_fetch_and_pull_in_a_real_clone_by_refspec",
    "fetch_update_head_ok_allowed": "o1_unreadable_plan_dir_and_oversize_command_fail_open",
    "unknown_git_subcommand_allowed": "o1_git_writes_denied_in_original",
    "git_help_denied": "o1_git_reads_are_an_allowlist_unknown_subcommands_denied",
    "git_config_set_allowed": "o1_git_reads_are_an_allowlist_unknown_subcommands_denied",
    "git_remote_add_allowed": "o1_git_reads_are_an_allowlist_unknown_subcommands_denied",
    "git_output_file_ignored": "o1_git_reads_are_an_allowlist_unknown_subcommands_denied",
    "push_to_a_path_ignored": "o1_git_writing_outputs_and_a_push_to_the_path_of_an_original",
    "dry_run_ignored": "o1_git_reads_allowed_in_original",
    "sed_perl_any_i": "o1_sed_and_perl_in_place_only_with_a_real_switch",
    "sed_in_place_ignored": "o1_shell_writes_denied",
    "find_exec_ignored": "o1_find_exec_xargs_patch_tar_unzip_curl_wget_write_to_an_original",
    "xargs_roots_ignored": "o1_find_exec_xargs_patch_tar_unzip_curl_wget_write_to_an_original",
    "unpack_ignored": "o1_find_exec_xargs_patch_tar_unzip_curl_wget_write_to_an_original",
    "download_ignored": "o1_find_exec_xargs_patch_tar_unzip_curl_wget_write_to_an_original",
    "shell_heredoc_body_dropped": "o1_find_exec_xargs_patch_tar_unzip_curl_wget_write_to_an_original",
    "quoted_heredoc_marker_counts": "o1_a_heredoc_marker_inside_quotes_is_text_not_a_heredoc",
    "folder_stamp_not_root": "o1_inactive_while_a_started_wave_is_stamped_at_the_folder_of_the_repos",
    "cd_and_C_not_search_starts": "o1_relative_cd_and_C_from_above_the_project",
    "non_string_file_path_judged": "o1_edit_tools_with_a_file_path_that_is_not_a_string_behave_as_before",
    "cache_ignores_execute": "o1_unreadable_plan_dir_and_oversize_command_fail_open",
    "heredoc_bodies_parsed": "o1_heredocs_only_mention_paths",
    "git_C_ignored": "o1_git_reads_allowed_in_original",
    "cp_reads_denied": "o1_shell_reads_allowed",
    "realpath_skipped": "o1_symlinked_paths",
    "errors_not_swallowed": "o1_no_session_plan_module_fails_open_and_silent",
    "stash_list_denied": "o1_git_reads_allowed_in_original",
    "branch_listing_denied": "o1_git_reads_allowed_in_original",
    "redirects_ignored": "o1_shell_writes_denied",
    "gitdir_ignored": "o1_git_targets_by_cwd_cd_C_gitdir_worktree",
    "root_line_ignored": "o1_custom_root_name_found_through_the_brain_link",
    "scan_off": "o1_custom_root_name_found_through_the_brain_link",
    "named_repos_ignored": "o1_named_repo_without_link_is_protected",
    "all_ignored": "o1_every_clone_named_when_a_dev_has_all",
    "subshell_leaks": "o1_subshell_cd_does_not_leak",
    "entry_through_link": "o1_entries_are_judged_by_their_parent_folder",
    "ln_dest_through": "o1_entries_are_judged_by_their_parent_folder",
    "cd_not_followed": "o1_git_targets_by_cwd_cd_C_gitdir_worktree",
}


def mutate(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"pattern found {source.count(old)} times: {old[:60]!r}")
    return source.replace(old, new)


def mutation_run(cases_, guard, only):
    source = open(guard, encoding="utf-8").read()
    tmp = tempfile.mkdtemp(prefix="mtg-o1-mutant-")
    survivors = 0
    try:
        for name, old, new in MUTANTS:
            path = os.path.join(tmp, "main-thread-guard.py")
            try:
                text = mutate(source, old, new)
            except ValueError as exc:
                print(f"SURVIVED {name}: {exc}")
                survivors += 1
                continue
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            hit = [c for c in cases_ if c[0] == KILLER.get(name)]
            failed, _ = H.run_cases(hit + [c for c in cases_ if c not in hit], path, only, quiet=True)
            print(f"KILLED {name}" if failed else f"SURVIVED {name}")
            survivors += 0 if failed else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(MUTANTS) - survivors}/{len(MUTANTS)} mutants killed")
    return 1 if survivors else 0


if __name__ == "__main__":
    argv = sys.argv[1:]
    only = argv[argv.index("--only") + 1] if "--only" in argv else None
    guard = os.path.abspath(argv[argv.index("--guard") + 1]) if "--guard" in argv else H.GUARD
    if "--mutation" in argv:
        sys.exit(mutation_run(cases(), guard, only))
    failed, total = H.run_cases(cases(), guard, only)
    print(f"{total - failed}/{total} passed")
    sys.exit(1 if failed else 0)
