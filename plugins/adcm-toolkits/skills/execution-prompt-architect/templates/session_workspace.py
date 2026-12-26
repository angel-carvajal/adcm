#!/usr/bin/env python3
"""session-workspace - one folder of full clones per session (stdlib only).

Usage:
  session_workspace.py --brain DIR --session NAME (--create | --status | --remove | --repair) [--apply] [--module M] [--root DIR] [--memory-from DIR]
  session_workspace.py --brain DIR --session PLANNER --refresh
  session_workspace.py --brain DIR --session DEV --migrate [--apply]
  session_workspace.py --brain DIR --session NAME --rename-lower [--apply] [--module M]
  session_workspace.py --brain DIR --return-originals [--apply]

Reads the lanes of the brain with session_plan (a sibling module) and manages `<root>/<Session>/<repo>/`, where
<root> is the container's `projects/` folder. The sessions run it, and the owner gives the OK; it is NOT copied into the brain.
NAMES: a session and its folder are lowercase `<project>-<name>`. `--session` matches the Sessions table ignoring case (the
table's spelling is the session's name); the folder is used as the disk spells it (a warning when the two differ). A capitalised
name of 0.31.0 keeps working on a folder that exists, with a warning; --create (and --migrate) never make a new folder with one: they
say to rename the row first with --rename-lower (a 0.28 plan renames, then migrates).
Without --apply only the plan is printed and nothing on disk changes; a problem that --apply would refuse on (a main
clone with no pre-push hook) is marked `would refuse` in the plan, printed once, and the exit is 1 after the plan.

  --create  per repo of the session: a full clone of the main clone's origin URL (fallback: local clone + `remote set-url`);
            copies local user.name/user.email, core.hooksPath and .git/hooks/pre-push (the main clone must have a pre-push
            hook by one route or the other, else exit 1 before anything is created); mirrors the main clone's `ai-brain`
            symlink at the new depth and checks it is git-ignored; copies .claude/settings.local.json and the untracked
            top-level `.env*` files (content never printed; they are added to .git/info/exclude unless already ignored);
            links the auto memory ONCE, at the session root: "autoMemoryDirectory" in <root>/<Session>/.claude/settings.local.json
            (sessions start in that folder, never inside a repo) points at the memory of the project where the main session
            starts: --memory-from DIR, else the project root (session_plan.project_root, computed from the MAIN brain: the nearest folder that holds both the brain and the workspace root; when the common folder is the home directory or above it, or is the brain or the workspace root itself, the brain's parent; a planner's clone, which sits inside the root, reads it from its `adcm.projectRoot` git config). Target = that folder's own
            autoMemoryDirectory (its .claude/settings.local.json) else <config>/projects/<slug>/memory (config = $CLAUDE_CONFIG_DIR
            or ~/.claude; slug = the path with every non-alphanumeric character replaced by `-`). The target must be a folder with
            at least one file, else a warning and no key. An existing different root key is kept unless --memory-from is given.
            It never writes the key in a clone and REMOVES it from each clone's settings (that key only);
            upserts a row in the brain's README.md (Spanish `| projects/<S>/ | Workspace de sesión (<repos>) |
            por clone |` under a `| Carpeta |` table, English under a `| Folder |` table) and commits it with `brain-lock commit --push`. Idempotent.
  --status  branch, dirty, ahead/behind, hook, identity and symlink per repo (`legacy memory link (run --repair)` when a clone still
            carries the key) and one memory line for the session root.
  --repair  for a workspace that already exists (dry run by default, --apply writes): removes the key from each clone (a planner's
            clones also lose an `env` key, that key only), links the memory at the session root, rewrites the env files that
            differ, prints the Trust line. Never clones a code repo, never touches the brain or its README; a planner whose
            brain clone is missing gets it back through --create's own checks and clone (a path that is not that clone: error). A missing session folder: error, run --create. Idempotent. Last line: `repair: N change(s)`
            or `repair: nothing to change`.
  --remove  refuses on anything dirty (git-ignored content never blocks; it is listed per repo and goes with the folder),
            commits not pushed, a branch with no upstream, or a top-level entry other than the session's repos, or anything in the session `.claude/` other than settings.local.json;
            otherwise deletes ONLY `<root>/<Session>/` (with its .session-env, SESSION-ENV.md and .claude/) and the README row
            (same brain-lock commit).
After the clones, --create writes `<root>/<Session>/.session-env` (SESSION_NAME, SESSION_DEV, SESSION_DEV_SHIFT,
SESSION_STACK_SHIFT, SESSION_PROJECT_ID, SESSION_PREVIEW, from the session's `env` in session_plan) and a short
SESSION-ENV.md beside it on how that dev starts an own stack; both sit outside every repo, are rewritten only when
they differ and are shown by --status. No environment row: a warning, no file. It never starts containers.
HOTFIX lane only (the plan's `hotfix` session): `.session-env` ends with SESSION_KIND=hotfix, SESSION_BRAIN='<documents root of the shared
brain>' and, in a module, SESSION_MODULE='<module>' (what the lane's commands pass as `hotfix-log --brain ... --module ...`; the brain is
found through the main clones' `ai-brain` links, never the planner's clone), and --create/--repair add `model` and `effortLevel`, from the
LAUNCH line of hotfix-prompt.tmpl, to the folder's .claude/settings.local.json (a key already there is never overwritten).
--create --apply and --repair --apply also record the lane in ~/.config/adcm-toolkits/hotfix-lanes.json (the user's, outside every repository;
0600): the SessionStart hook gives its prompt only to a folder listed there. --remove deletes the entry, --status says when it is missing or differs.
PLANNER (a `### Sessions` row with Workspace `planner`, read from the `planner` key of session_plan; owns no wave, no environment): --create
builds `<root>/<Planner>/` with a clean full clone of EVERY repo under the root (same per-clone rules as a dev, but no `.env*`
files, no `.session-env`, no `SESSION-ENV.md`) and `<root>/<Planner>/<brain folder>` = a real `git clone` of the main brain's
origin on its current branch, with the main brain's identity, core.hooksPath and pre-push (same rule as a code clone: the main brain
needs an executable pre-push, and a remote, else --apply refuses). A brain that is a FOLDER of its git repo: the planner clones the whole
repo to `<root>/<Planner>/<repo folder>` (session_plan `planner.brain_repo`) and the brain is the same subfolder inside it (`planner.brain`).
Each repo's `ai-brain` symlink points at the brain folder of that clone. --create and --repair store the absolute workspace root and
project root, computed from the MAIN brain, in the brain clone's git config (`adcm.root`, `adcm.projectRoot`), so session-plan,
status-digest and prompts-regen resolve the root there with `--brain` alone. The settings file copied to a planner loses its `env` key.
  --refresh  planner only (a dev is refused: devs rebase per their REBASE line); acts at once, no --apply: per repo, clean and on its
            default branch -> `git pull --ff-only`, anything else skipped with its reason (dirty, other branch, diverged); a clone with no
            origin/HEAD asks the remote (`git ls-remote --symref`, writes nothing) after the dirty check, local main/master only as fallback; the brain
            clone gets brain-lock do_sync under the lock. One line per clone, exit 1 only when a git step failed.
  --status / --remove / --repair cover the brain clone too (--repair restores the memory link, the brain clone's identity and hooks,
            and the `ai-brain` symlinks).
SESSION MODEL PLANNER (explicit plan with no dev on Workspace `main`; session_plan `planner.folder` is set, its cwd is the project root, which
holds the planner's memory natively): the planner owns ONE clone, the brain's, at `<root>/<Planner>/<brain folder>`.
  --create  that brain clone only, with the same checks (row upstream, remote, executable pre-push, identity) and `adcm.root` /
            `adcm.projectRoot`; no code clones, no `.env*`, no memory link, no trust line; README row `(<brain folder>)`.
  --refresh acts at once: per ORIGINAL clone under the root (never a session folder): clean and on its default branch -> fetch +
            `pull --ff-only`; any other (other branch, dirty, diverged, no remote, no upstream) is left untouched with one reason line;
            fetch and pull stop at the 15 s remote timeout (process group killed); one failing original does not stop the rest; then
            the brain clone is synced under the lock. Exit 1 when a git step failed.
  --status  the brain clone, then one line per original: branch · dirty|clean · ahead/behind · `ok` (default branch, clean, equal to
            origin) or `not ok: <reasons>`; reads only, fetches nothing: ahead/behind is against each clone's last fetch.
  --repair  the brain clone (identity, hook, roots; a missing one is cloned again) and the stored roots; code clones a 0.28 folder
            still holds are listed as no longer used, each `safe to delete` or `NOT safe to delete: <refusals>`; nothing is deleted.
            An old clone is `NOT safe to delete` also when a commit is held only by a local tag (one the remote lacks), when the planner folder is
            a symlink, and a clone with git-ignored content names it on the same line (it goes with the clone).
  --remove  as above: refuses on dirty or unpushed work, a stash or a commit held only by a local tag in the brain clone or in an old code clone;
            deletes only `<root>/<Planner>/`.
  A symlink under the root that resolves into a session folder is not an original: --refresh and --status skip it with one line.
A plan with a dev on Workspace `main` (the 0.28 model) and the implicit ones keep every rule above this paragraph.
A session whose Workspace is `main` or that has no repos creates nothing. Claude Code only honours the memory setting
after the session folder is trusted once.
RENAME TO LOWERCASE (0.31.1; dry run unless --apply; run from the project root with the lane's Claude session closed):
  --rename-lower  one existing dev, planner or hotfix lane. Refuses on: a name the Sessions table has not, a lowercase form that is not
            `<project>-<name>`, two rows or two folders that differ by case only, a cwd or --brain inside the lane folder. Then, each step
            repeatable: 1 the folder, two renames through `.<name>.rename-lower-tmp` (nothing inside is touched); 2 the brain, one commit
            made like --migrate's (sync, HEAD's text plus the edit, push): the Session cells of task.md, execute.md and the timeframe
            plan, the SESSION/ENV lines, `--session` arguments and `<root>/<Name>` paths of execute.md (a PLAN fp that was current follows),
            the README row, and the plan-audit seal rows that were current (the name is the only change); 3 --repair of the lane (env
            files, settings, hotfix registry). Lanes are full clones, not git worktrees: no git link needs repair. Project ids stay.
MOVE OUT OF THE ORIGINALS (0.29, a dev on Workspace `main` of a 0.28 plan; dry run unless --apply):
  --migrate  1 checks every original of the dev's `Repos` and refuses (exit 1, nothing changed) listing per repo what is missing: an
            uncommitted change (untracked and hidden ones too), a merge, rebase or similar operation in progress, a stash, a detached
            HEAD, a current branch `origin` lacks, commits of the CURRENT branch that `origin` does not have (the dev folder is cloned
            from origin; other local branches never refuse: they are listed as staying in the original);
            2 creates the dev folder as --create does, each clone on the original's branch and commit with its upstream: it fetches
            origin first and moves a clone only by fast-forward, only when it is clean and holds no commit of its own (else it stops);
            3 verifies branch and commit against the original (stops before the plan when they differ);
            4 re-checks the originals, then writes the plan the way `session-plan --claim` writes the brain (lock, sync, HEAD's text plus
            the edit, push): Workspace main -> own and the environment row (env-census's next free shift pair, project id `<base>-dev<N>`);
            5 stamps the dev's prompts, ☐ and 🔄 (new SESSION and ENV lines, repo paths of the moved repos; the PLAN line and the claim stay);
            6 prints where to open the session, what stays behind in the originals and that the database of the new project id is empty.
            Repeatable: an interruption after any step is finished by the next run; a dev already own with nothing stamped at the root
            says so and exits 0 (only when nothing is left to stamp). An uncommitted planner draft of execute.md stays in the working tree, out of the commit.
  --return-originals  (no --session) refused in a legacy plan and while a 🔄 wave is stamped at the project root; per original: on its
            default branch -> fetch and fast-forward; on another branch -> only if clean and with the current branch on origin:
            `git switch <default>` and fast-forward; else skipped with the reason (exit 1). Before any move (and after the fetch, in the
            dry run as well) it compares the git-ignored files on disk with the tree it would write: a different file there (or a
            file where the other side has a directory) skips the repo (`would overwrite the git-ignored file <path>: move or rename it
            first`) and changes nothing in it; the same rule guards --refresh and the dev folder's branch alignment, and git's own
            --no-overwrite-ignore is a second barrier. Never deletes a branch, a stash or a file.
Exit codes: 0 ok · 1 error or refusal · 64 usage · 75 brain lock timeout.
"""
import argparse
import fnmatch
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import brain_lock  # noqa: E402
    import session_plan  # noqa: E402
except ImportError as exc:
    print('session-workspace: sibling module missing (%s): renovate or reinstall the plugin' % exc, file=sys.stderr)
    sys.exit(1)

SETTINGS = os.path.join('.claude', 'settings.local.json')
ENV_FILE, ENV_DOC = '.session-env', 'SESSION-ENV.md'
MEMORY_KEY = 'autoMemoryDirectory'
# git-ignored content a clone may lose with its folder: folders recognised by NAME as dependencies, caches or build output (the name is all
# that is judged: a hand-written file inside one is not noticed, which is why the dry run of --remove and --repair counts their files)
REGENERABLE = ('node_modules', '.venv', 'venv', '__pycache__', '*.pyc', '.next', '.nuxt', '.turbo', '.parcel-cache', '.svelte-kit', 'dist',
               'build', 'coverage', '.cache', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.tox', '.gradle', '.eslintcache', '*.tsbuildinfo',
               '.DS_Store')
LANE_TMPL = 'hotfix-prompt.tmpl'  # its LAUNCH line says the lane's model and effort
EFFORT_LEVELS = ('low', 'medium', 'high', 'xhigh')  # what `effortLevel` accepts in a settings file
QUOTED_ENV = ('SESSION_BRAIN', 'SESSION_MODULE')  # paths: single-quoted in .session-env
LS_REMOTE_TIMEOUT = 15  # seconds the one network question of --refresh may take
BRAIN_CLONE = 'ai-brain clone'  # the label of a planner's clone of the brain in plans and refusals
NEW_NAME = re.compile(r'^[a-z][a-z0-9]+-[a-z][a-z0-9]+$')  # the name of a lane created from now on
LEGACY_NAME = re.compile(r'^[A-Z][A-Za-z0-9]+-[A-Z][A-Za-z0-9]+$')  # 0.31.0: valid for a lane that already exists


def trust_line(ctx):
    return ('Trust: open the session folder %s in Claude Code once and accept the trust dialog (sessions start there, '
            'not in a repo); the memory link takes effect only after that.' % ctx.base)


def planner_line(ctx):
    return ('Planner: it opens at the project root %s, with that memory natively: no code clones, no .env files and no memory link '
            'are made here; this folder holds only its brain clone.' % ctx.project_root)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        print('usage error: ' + message, file=sys.stderr)
        sys.exit(64)


def git(cwd, *args):
    return subprocess.run(['git', '-C', cwd] + list(args), capture_output=True, text=True, env=brain_lock.GIT_ENV)


def gout(cwd, *args):
    p = git(cwd, *args)
    return p.stdout.strip() if p.returncode == 0 else ''


def say(msg):
    print(msg)


def warn(msg):
    print('warning: ' + msg)


def same_name(a, b):
    """True when two session or folder names differ by case only, or not at all."""
    return (a or '').casefold() == (b or '').casefold()


def table_name(names, typed):
    """The Sessions table's spelling of `typed` (an exact row first), or None when no row has that name."""
    if typed in names:
        return typed
    return next((n for n in names if same_name(n, typed)), None)


def folder_on_disk(root, name):
    """The entry of `root` that is `name`, spelled as the disk spells it (the exact spelling first), or None. os.listdir, not isdir: on a
    case-insensitive disk every spelling `exists`. Two entries that differ by case only, neither exact: exits, nothing is guessed."""
    try:
        entries = os.listdir(root)
    except OSError:
        return None
    if name in entries:
        return name
    found = sorted(e for e in entries if same_name(e, name))
    if len(found) > 1:
        sys.exit('session-workspace: %s holds %s: they differ by case only and none is %s: nothing done' % (root, ' and '.join(found), name))
    return found[0] if found else None


def lane_exists(base):
    """True when the folder `base` holds a lane: a clone, a .session-env or a .claude folder. An empty (or other) folder is not one."""
    try:
        names = os.listdir(base)
    except OSError:
        return False
    return (os.path.isfile(os.path.join(base, ENV_FILE)) or os.path.isdir(os.path.join(base, '.claude'))
            or any(os.path.exists(os.path.join(base, n, '.git')) for n in names))


def handle_name(brain, root, name, module=None):
    """The warnings of the session this run works on (table spelling `name`): a folder spelled another way, a legacy name."""
    folder = folder_on_disk(root, name) or name
    if folder != name:
        warn('session %s: its folder on disk is spelled %s: using %s' % (name, folder, os.path.join(root, folder)))
    for n in dict.fromkeys((name, folder)):
        if LEGACY_NAME.match(n):
            warn("legacy session name '%s': rename it with session-workspace --brain %s --session %s --rename-lower%s"
                 % (n, brain, n, ' --module %s' % module if module else ''))


def config_dir():
    return os.path.abspath(os.path.expanduser(os.environ.get('CLAUDE_CONFIG_DIR') or '~/.claude'))


def read_json(path):
    """(dict, None) · (None, None) when absent · (None, 'invalid') when not a JSON object. Never echoes content."""
    if not os.path.isfile(path):
        return None, None
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None, 'invalid'
    return (data, None) if isinstance(data, dict) else (None, 'invalid')


def memory_target(src):
    """(path of the memory folder of project folder src, None) or (None, reason). src's own key wins, else <config>/projects/<slug>/memory."""
    data, err = read_json(os.path.join(src, SETTINGS))
    if err:
        return None, '%s is not valid JSON' % os.path.join(src, SETTINGS)
    if data and data.get(MEMORY_KEY):
        return data[MEMORY_KEY], None
    slugs = list(dict.fromkeys(re.sub(r'[^A-Za-z0-9]', '-', p) for p in (os.path.abspath(src), os.path.realpath(src))))
    if any(len(s) > 200 for s in slugs):
        return None, 'the project path is over 200 characters (the project slug carries a hash)'
    paths = [os.path.join(config_dir(), 'projects', s, 'memory') for s in slugs]
    return next((p for p in paths if memory_files(p)), paths[0]), None


def memory_files(path):
    """Number of files under path (0 when it is missing or empty)."""
    return sum(len(f) for _, _, f in os.walk(path)) if os.path.isdir(path) else 0


def gitdir(repo):
    return os.path.join(repo, '.git')


def main_hook(repo):
    """'hooksPath' · 'file' · None: the pre-push git runs here (git resolves the hooks folder), if executable."""
    h = gout(repo, 'rev-parse', '--git-path', 'hooks')
    f = os.path.join(repo, h, 'pre-push') if h else ''
    ok = os.path.isfile(f) and os.access(f, os.X_OK)
    return ('hooksPath' if gout(repo, 'config', '--get', 'core.hooksPath') else 'file') if ok else None


def link_target(main):
    """Absolute target of the main clone's ai-brain symlink, or None (none / a real directory)."""
    p = os.path.join(main, 'ai-brain')
    return os.path.abspath(os.path.join(main, os.readlink(p))) if os.path.islink(p) else None


def untracked_env(main):
    out = []
    for n in sorted(os.listdir(main)):
        if n.startswith('.env') and os.path.isfile(os.path.join(main, n)) and git(main, 'ls-files', '--error-unmatch', n).returncode:
            out.append(n)
    return out


def exclude(dest, rel):
    """Add rel to .git/info/exclude unless git already ignores it."""
    if git(dest, 'check-ignore', '-q', rel).returncode == 0:
        return
    path = os.path.join(gitdir(dest), 'info', 'exclude')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cur = ''
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as fh:
            cur = fh.read()
    if rel not in cur.split('\n'):
        with open(path, 'a', encoding='utf-8') as fh:
            fh.write(('' if cur.endswith('\n') or not cur else '\n') + rel + '\n')


def same_file(a, b):
    try:
        with open(a, 'rb') as x, open(b, 'rb') as y:
            return x.read() == y.read()
    except OSError:
        return False


def copy_file(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)


class Ctx:
    def __init__(self, apply, root, session, repos, brain, env=None, preview=None):
        self.apply, self.root, self.session, self.repos, self.brain = apply, root, session, repos, brain
        self.env, self.preview = env, preview
        self.module = None  # --module, for the commands a message suggests
        self.lane = []  # hotfix lane only: the extra [(name, value)] of its .session-env (lane_env)
        self.hotfix = False  # the session is the plan's hotfix session: --remove also unregisters it
        found = folder_on_disk(root, session)
        self.folder = found or session  # the folder as the disk spells it; session: as the table does
        self.base = os.path.join(root, self.folder)
        self.existed = found is not None and lane_exists(self.base)  # a lane is there, not just a folder
        self.changes, self.memory_from, self.project_root, self.failed = 0, None, None, False
        self.planner, self.pbrain = False, None  # planner: pbrain = the brain folder of its own clone of the brain's repo
        self.pbrain_repo, self.brain_top = None, brain  # the clone's git root, and the main brain's git root
        self.exec_path = None  # planner: the main brain's execute.md, whose Sessions row must be upstream
        self.links = {}  # session model: a symlink under the root that resolves into a session folder {name: that session}: not an original
        self.nm, self.originals = False, []  # session model planner (plan['planner']['folder']): only the brain clone; the originals under root

    @property
    def clones(self):
        """[(name, source main clone, destination)]: the repos, plus the brain clone of a planner."""
        out = [(r, os.path.join(self.root, r), os.path.join(self.base, r)) for r in (leftovers(self) if self.nm else self.repos)]
        return out + ([(BRAIN_CLONE, self.brain_top, self.pbrain_repo)] if self.planner else [])

    def act(self, text, fn=None):
        self.changes += 1
        say('  %s%s' % ('' if self.apply else 'would ', text))
        if self.apply and fn:
            fn()


def leftovers(ctx):
    """Session model planner: the code clones a 0.28 planner folder still holds (every clone in it but the brain clone's repo)."""
    keep = os.path.basename(ctx.pbrain_repo)
    try:
        names = sorted(os.listdir(ctx.base))
    except OSError:
        return []
    return [n for n in names if n != keep and os.path.isdir(gitdir(os.path.join(ctx.base, n)))]


# ---------------------------------------------------------------- create
def preflight(ctx):
    """({repo: problem}, set of repos whose problem blocks the plan itself); each problem once."""
    errs, hard = {}, set()
    base = os.path.realpath(ctx.base)
    for r in ctx.repos:
        main = os.path.join(ctx.root, r)
        if os.path.dirname(os.path.realpath(os.path.join(ctx.base, r))) != base:
            errs[r] = '%s: destination is outside %s' % (r, ctx.base)
            hard.add(r)
        elif not os.path.isdir(gitdir(main)):
            errs[r] = '%s: main clone not found at %s' % (r, main)
            hard.add(r)
        elif not main_hook(main):
            errs[r] = '%s: the main clone has no pre-push hook (.git/hooks/pre-push or core.hooksPath): install it first' % r
    if ctx.planner:
        mb, k = ctx.brain_top, BRAIN_CLONE
        if os.path.basename(ctx.pbrain_repo) in ctx.repos:
            errs[k] = '%s: the brain folder name %s is also a repo of the root' % (k, os.path.basename(ctx.pbrain_repo))
            hard.add(k)
        elif not gout(mb, 'config', '--get', 'remote.origin.url'):
            errs[k] = '%s: the main brain %s has no remote origin: the planner needs its own clone of it' % (k, mb)
            hard.add(k)
        elif not gout(mb, 'symbolic-ref', '-q', '--short', 'HEAD'):
            errs[k] = '%s: the main brain is on a detached HEAD: check out its branch first' % k
            hard.add(k)
        elif not main_hook(mb):
            errs[k] = '%s: the main brain has no pre-push hook (.git/hooks/pre-push or core.hooksPath): install it first' % k
        elif ctx.exec_path and not row_upstream(ctx):
            errs[k] = ('%s: the planner row of %s is not in the brain\'s upstream branch (the clone would have no planner): run '
                       '`brain-lock --brain %s commit -m "docs: planner row" --push -- %s`' % (k, ctx.session, ctx.brain, os.path.relpath(ctx.exec_path, ctx.brain)))
    return errs, hard


def row_upstream(ctx):
    """True when execute.md of the upstream branch of the main brain holds the planner's `### Sessions` row (no fetch: the last push or fetch)."""
    top = ctx.brain_top
    up = gout(top, 'rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}') or 'origin/' + (gout(top, 'symbolic-ref', '-q', '--short', 'HEAD') or '')
    rel = os.path.relpath(os.path.realpath(ctx.exec_path), os.path.realpath(top))
    shown = gout(top, 'show', '%s:%s' % (up, rel))
    return any(re.match(r'^\|\s*%s\s*\|.*\|\s*planner\s*\|' % re.escape(ctx.session), ln, re.I) for ln in (shown or '').split('\n'))


def store_roots(ctx):
    """Planner: the absolute root and project root (from the MAIN brain) in the brain clone's git config, where session-plan reads them."""
    for key, val in (('adcm.root', ctx.root), ('adcm.projectRoot', ctx.project_root)):
        if gout(ctx.pbrain_repo, 'config', '--local', '--get', key) != val:
            ctx.act('set git config %s = %s in the %s' % (key, val, BRAIN_CLONE),
                    lambda k=key, v=val: git(ctx.pbrain_repo, 'config', '--local', k, v))


def clone(ctx, main, dest, branch=None):
    url = gout(main, 'config', '--get', 'remote.origin.url')
    b = ['--branch', branch] if branch else []

    def go():
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if url and git(main, 'clone', *b, url, dest).returncode == 0:
            return
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        p = git(main, 'clone', *b, main, dest)
        if p.returncode:
            raise RuntimeError('git clone failed')
        if url:
            git(dest, 'remote', 'set-url', 'origin', url)
            warn('origin URL not reachable, cloned locally and set origin to it: run `git fetch` in %s later' % dest)
    ctx.act('clone %s -> %s' % (url or main, dest), go)


def foreign_path(dest):
    """The `error:` line for a file, or a folder with content, that is not a clone at a clone path; '' when the path is free or a clone."""
    if os.path.lexists(dest) and not os.path.isdir(gitdir(dest)) and (not os.path.isdir(dest) or os.listdir(dest)):
        return 'error: %s exists and is not a clone' % dest
    return ''


def create_repo(ctx, repo, main=None, dest=None):
    code = main is None  # False for the planner's brain clone: no ai-brain link, settings or .env files
    if code:
        main, dest = os.path.join(ctx.root, repo), os.path.join(ctx.base, repo)
    say('%s:' % repo)
    if repo in ctx.errs:  # dry run only: --apply refuses before any repo is touched
        say('  would refuse: ' + ctx.errs[repo])
        if repo in ctx.hard:
            return 0
    exists = os.path.isdir(gitdir(dest))
    if foreign_path(dest):
        say(foreign_path(dest))
        return 1
    if not exists:
        clone(ctx, main, dest, None if code else gout(main, 'symbolic-ref', '-q', '--short', 'HEAD'))
        if not ctx.apply:
            say('  would copy identity and pre-push hook' + (
                (', link ai-brain, copy settings' + ('' if ctx.planner else ' and .env* files') + ', drop any memory key') if code else ''))
            return 0
    copy_git_setup(ctx, main, dest)
    if code:
        link_brain(ctx, main, dest, repo)
        copy_local_files(ctx, main, dest)
        strip_key(ctx, dest)
    if ctx.apply and not main_hook(dest):
        say('error: %s: the clone is unprotected, no executable pre-push runs there and its hooks folder does not come '
            'with a fresh clone: set it up there and re-run' % dest)
        ctx.unprotected = True
    if ctx.apply:
        for k in ('user.name', 'user.email'):
            if gout(dest, 'config', '--get', k) != gout(main, 'config', '--get', k):
                say('error: %s: its identity differs from the main clone\'s (%s): set it there and re-run' % (dest, k))
                ctx.unprotected = True
    return 0


def copy_git_setup(ctx, main, dest):
    """The main clone's identity, core.hooksPath and .git/hooks/pre-push."""
    for key in ('user.name', 'user.email', 'core.hooksPath'):
        val = gout(main, 'config', '--local', '--get', key)
        if val and gout(dest, 'config', '--local', '--get', key) != val:
            ctx.act('copy git config %s' % key, lambda k=key, v=val: git(dest, 'config', '--local', k, v))
    src = os.path.join(gitdir(main), 'hooks', 'pre-push')
    dst = os.path.join(gitdir(dest), 'hooks', 'pre-push')
    if gout(main, 'config', '--get', 'core.hooksPath'):
        if not gout(main, 'config', '--local', '--get', 'core.hooksPath'):
            say('  skip pre-push copy: core.hooksPath comes from the global or system config')
    elif os.path.isfile(src) and not same_file(src, dst):
        ctx.act('copy .git/hooks/pre-push', lambda: (copy_file(src, dst), os.chmod(dst, os.stat(dst).st_mode | 0o111)))


def link_brain(ctx, main, dest, repo):
    """The main clone's ai-brain symlink, re-pointed for the clone's depth and git-ignored."""
    tgt, lnk = link_target(main), os.path.join(dest, 'ai-brain')
    if tgt is not None and ctx.planner:
        tgt = ctx.pbrain  # a planner's clones see ITS clone of the brain, never the shared one
    if tgt is None:
        say('  skip ai-brain symlink: the main clone has none (or a real directory)')
    elif os.path.lexists(lnk):
        if not os.path.islink(lnk):
            say('  skip ai-brain symlink: %s is a real file or directory' % lnk)
    else:
        rel = os.path.relpath(tgt, dest)
        ctx.act('link ai-brain -> %s' % rel, lambda: os.symlink(rel, lnk))
    if ctx.apply and os.path.islink(lnk) and git(dest, 'check-ignore', '-q', 'ai-brain').returncode:
        exclude(dest, 'ai-brain')
        warn('ai-brain is not git-ignored in %s: added it to .git/info/exclude' % repo)


def copy_local_files(ctx, main, dest):
    """The settings file and the untracked top-level .env* files, kept out of git."""
    s_src, s_dst = os.path.join(main, SETTINGS), os.path.join(dest, SETTINGS)
    if os.path.isfile(s_src) and not os.path.lexists(s_dst):
        ctx.act('copy %s' % SETTINGS, lambda: (copy_file(s_src, s_dst), exclude(dest, SETTINGS), ctx.planner and drop_env(ctx, s_dst)))
    for n in [] if ctx.planner else untracked_env(main):  # a planner never runs the stack: no .env* files
        if not os.path.lexists(os.path.join(dest, n)):
            ctx.act('copy %s' % n, lambda n=n: (copy_file(os.path.join(main, n), os.path.join(dest, n)), exclude(dest, n)))
        elif ctx.apply:
            exclude(dest, n)


def drop_env(ctx, path):
    """A planner runs no stack: its copied settings lose the `env` key (that key only)."""
    data, err = read_json(path)
    if err:
        warn('%s is not valid JSON: left untouched' % path)
    elif data and 'env' in data:
        write_settings(ctx, path, {k: v for k, v in data.items() if k != 'env'})


def write_settings(ctx, path, data):
    """Write a settings file; an OS error is a warning naming the file (never its content) and a failed run."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(json.dumps(data, indent=2) + '\n')
    except OSError as exc:
        warn('cannot write %s: %s' % (path, exc.strerror or exc.__class__.__name__))
        ctx.failed = True


def strip_key(ctx, dest, key=MEMORY_KEY):
    """Remove one key (default autoMemoryDirectory; that key only) from a clone's settings; the file stays. Only the memory path is shown."""
    path = os.path.join(dest, SETTINGS)
    if os.path.islink(path):
        warn('%s is a symlink: left untouched' % path)
        return
    if os.path.lexists(path):
        inside = os.path.realpath(path).startswith(os.path.realpath(dest) + os.sep)
        if not inside or os.stat(path).st_nlink > 1:  # write_settings writes in place: a link would edit the main clone's file
            warn('%s is %s: left untouched' % (path, 'outside the clone (a linked folder)' if not inside else 'hard-linked to another file'))
            return
    data, err = read_json(path)
    if err:
        warn('%s is not valid JSON: left untouched' % path)
    elif data and key in data:
        was = ' (was %s)' % data[key] if key == MEMORY_KEY else ''
        ctx.act('remove %s from %s%s' % (key, os.path.join(os.path.basename(dest), SETTINGS), was),
                lambda: write_settings(ctx, path, {k: v for k, v in data.items() if k != key}))


def link_root(ctx):
    """The one memory link, at the session root (valid target only; an existing different key is sticky)."""
    src = os.path.abspath(os.path.expanduser(ctx.memory_from)) if ctx.memory_from else ctx.project_root
    val, why = memory_target(src)
    if val is None:
        warn('memory link left out: ' + why)
        return
    if not memory_files(val):
        warn('memory link left out: no memory files at %s (missing or empty; config dir %s): pass --memory-from DIR with the '
             'project root where the main session starts, or set CLAUDE_CONFIG_DIR to the config dir that holds its memory'
             % (val, config_dir()))
        return
    path = os.path.join(ctx.base, SETTINGS)
    if os.path.islink(path):
        warn('memory link left out: %s is a symlink' % path)
        return
    data, err = read_json(path)
    if err:
        warn('memory link left out: %s is not valid JSON' % path)
        return
    cur = (data or {}).get(MEMORY_KEY)
    if cur == val:
        say('  memory link already set')
    elif cur and not ctx.memory_from:
        say('  memory link kept: %s (the project says %s; pass --memory-from DIR to replace it)' % (cur, val))
        if not memory_files(cur):
            warn('the kept memory folder %s is missing or empty' % cur)
    else:
        ctx.act('%s %s in %s -> %s' % ('replace' if cur else 'set', MEMORY_KEY, os.path.join(ctx.folder, SETTINGS),
                                       '%s -> %s' % (cur, val) if cur else val),
                lambda: write_settings(ctx, path, dict(data or {}, **{MEMORY_KEY: val})))


def launch_settings():
    """{model[, effortLevel]} of the `LAUNCH: /model X · /effort Y` first line of the lane's template; None without one."""
    try:
        with open(os.path.join(HERE, LANE_TMPL), encoding='utf-8') as fh:
            m = re.match(r'LAUNCH:\s*/model\s+(\S+)\s+·\s+/effort\s+(\S+)\s*$', fh.readline())
    except (OSError, ValueError):
        return None
    if not m:
        return None
    return dict({'model': m.group(1)}, **({'effortLevel': m.group(2)} if m.group(2) in EFFORT_LEVELS else {}))


def lane_settings(ctx):
    """Hotfix lane: model and effort in the folder's settings (a hook cannot run `/model`); only the keys it does not have yet."""
    if not ctx.lane:
        return
    want = launch_settings()
    if want is None:
        warn('model and effort left out: no `LAUNCH: /model X · /effort Y` line in %s' % os.path.join(HERE, LANE_TMPL))
        return
    path = os.path.join(ctx.base, SETTINGS)
    data, err = read_json(path)
    if os.path.islink(path) or err:
        warn('model and effort left out: %s is %s' % (path, 'not valid JSON' if err else 'a symlink'))
        return
    add = {k: v for k, v in want.items() if k not in (data or {})}
    if add:
        ctx.act('set %s in %s' % (', '.join('%s %s' % kv for kv in add.items()), os.path.join(ctx.folder, SETTINGS)),
                lambda: write_settings(ctx, path, dict(data or {}, **add)))


def readme_row(session, repos, es=True):
    return ('| projects/%s/ | Workspace de sesión (%s) | por clone |' if es else
            '| projects/%s/ | Session workspace (%s) | per clone |') % (session, ', '.join(repos))


def is_row(line, session):
    """True for the README row of the session's folder, however its name is capitalised."""
    return line.casefold().startswith(('| projects/%s/ |' % session).casefold())


def upsert_row(text, session, repos):
    """Text with the row replaced or added under the container table; None when there is no such table.
    The row's language follows the header (Carpeta: Spanish, Folder: English)."""
    lines = text.split('\n')
    hdr = next(((i, m.group(1)) for i, m in ((i, re.match(r'^\|\s*(Folder|Carpeta)\s*\|', l)) for i, l in enumerate(lines)) if m), None)
    row = readme_row(session, repos, bool(hdr) and hdr[1] == 'Carpeta')
    mine = [i for i, l in enumerate(lines) if is_row(l, session)]
    if mine:
        lines[mine[0]] = row
        return '\n'.join(l for i, l in enumerate(lines) if i not in mine[1:])
    if hdr:
        j = hdr[0] + 1
        while j < len(lines) and lines[j].startswith('|'):
            j += 1
        lines.insert(j, row)
        return '\n'.join(lines)
    return None


def drop_row(text, session):
    return '\n'.join(l for l in text.split('\n') if not is_row(l, session))


def commit_readme(ctx, change, msg):
    """Apply change(text) -> text|None to the brain's README.md and commit + push it under the brain lock: 0 · 1 · 75."""
    path = os.path.join(ctx.brain, 'README.md')
    if not os.path.isfile(path):
        warn('brain README.md not found: container row not written')
        return 0
    if not ctx.apply:
        say('  would update the README row and commit it with brain-lock commit --push')
        return 0
    try:
        with brain_lock.held(ctx.brain):
            with open(path, encoding='utf-8') as fh:
                text = fh.read()
            new = change(text)
            if new is None:
                warn('README.md has no `| Folder |` or `| Carpeta |` table: container row not written')
                return 0
            if new != text:
                with open(path, 'w', encoding='utf-8') as fh:
                    fh.write(new)
            rc = brain_lock.do_commit(ctx.brain, ['-m', msg], True, ['README.md'])
            return rc if rc in (0, 75) else 1
    except brain_lock.LockTimeout as exc:
        print('session-workspace: ' + str(exc), file=sys.stderr)
        return 75


def lane_env(ctx, brain, module):
    """The keys only a hotfix lane's .session-env carries. SESSION_BRAIN is the documents root of the SHARED brain: where the main
    clones' `ai-brain` links point (the lane's clones link there too), so a run given the planner's draft clone names it as well; with
    no link, the documents root of --brain unless that is the planner's clone. SESSION_MODULE: the module the plan was read from.
    Exits with a message when the brain cannot be told or a value cannot be single-quoted."""
    import hotfix_log  # only a lane needs it: its doc_root is the one rule for where a brain's documents root is
    def stop(why):
        sys.exit('session-workspace: %s' % why)
    try:
        found_root, found_module = hotfix_log.doc_root(brain)
        links = (link_target(os.path.join(ctx.root, r)) for r in ctx.repos)
        roots = sorted({hotfix_log.doc_root(t)[0] for t in links if t and os.path.isdir(t)})
    except hotfix_log.Refuse as exc:
        stop(exc)
    if len(roots) > 1:
        stop('the ai-brain links of the main clones point at different brains (%s): point them at one' % ', '.join(roots))
    if not roots and session_plan.clone_config(brain, 'adcm.root'):
        stop('%s is the planner\'s clone and no main clone has an ai-brain link to the shared brain: pass --brain <the shared brain>' % brain)
    module = (module or '').strip('/') or found_module
    keys = [('SESSION_KIND', 'hotfix'), ('SESSION_BRAIN', roots[0] if roots else found_root)] + ([('SESSION_MODULE', module)] if module else [])
    for name, val in keys:
        if any(c == "'" or unicodedata.category(c) in ('Cc', 'Zl', 'Zp') for c in val):
            stop('%s value %r of session %s holds a single quote, a newline or a control character: %s is sourced by the shell, '
                 'refusing to write it' % (name, val, ctx.session, ENV_FILE))
    return keys


def registry_path():
    return os.path.join(os.path.expanduser('~'), '.config', 'adcm-toolkits', 'hotfix-lanes.json')


def read_registry():
    """(data, None) or (None, why): the user's list of hotfix lanes, the only folders the SessionStart hook trusts. Absent: an empty one.
    A file the hook would not trust (not a regular file of this user that only this user can write, or not JSON of version 1) is never
    rewritten."""
    path = registry_path()
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return {'version': 1, 'lanes': {}}, None
    except OSError as exc:
        return None, exc.strerror or exc.__class__.__name__
    if not stat.S_ISREG(st.st_mode) or (hasattr(os, 'getuid') and (st.st_uid != os.getuid() or st.st_mode & 0o022)):
        return None, 'not a regular file of this user that only this user can write'
    data, err = read_json(path)
    if err or type(data.get('version')) is not int or data['version'] != 1 or not isinstance(data.get('lanes'), dict):
        return None, 'not readable JSON of version 1'
    return data, None


def write_registry(ctx, data):
    """Replace the registry atomically (0600, its folder created 0700); an OS error is a warning and a failed run."""
    path, tmp = registry_path(), None
    folder = os.path.dirname(path)
    try:
        if not os.path.isdir(folder):
            os.makedirs(folder, exist_ok=True)
            os.chmod(folder, 0o700)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix='.hotfix-lanes-')
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(json.dumps(data, indent=2) + '\n')
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except OSError as exc:
        if tmp and os.path.lexists(tmp):
            os.unlink(tmp)
        warn('cannot write %s: %s' % (path, exc.strerror or exc.__class__.__name__))
        ctx.failed = True


def lane_key(ctx):
    """The lane folder as the registry names it: its real path, spelled as the disk spells it."""
    import hotfix_log
    return hotfix_log.on_disk(os.path.realpath(ctx.base))


def lane_entry(ctx):
    keys = dict(ctx.lane)
    return {'session': ctx.session, 'brain': os.path.realpath(keys['SESSION_BRAIN']), 'module': keys.get('SESSION_MODULE')}


def stale_keys(lanes, key, exists=os.path.exists, samefile=os.path.samefile):
    """The other keys that name the lane folder `key` in another capitalisation: the same directory, or one that is gone (also after a
    removal). A variant whose folder is there and is another directory (a case-sensitive disk) is another project's lane: kept."""
    return [k for k in lanes if k != key and same_name(k, key) and (not exists(k) or (exists(key) and samefile(k, key)))]


def set_lane(ctx, key, entry):
    """Set the registry's entry of the lane folder `key` (None: delete it); the other entries stay as they are."""
    data, why = read_registry()
    if why:
        warn('lane registry %s left untouched: %s (fix or delete it, then run --repair)' % (registry_path(), why))
        ctx.failed = True
        return
    lanes = data['lanes']
    # the same folder registered under another capitalisation (it was renamed, or is gone): one entry per folder
    stale = stale_keys(lanes, key)
    if lanes.get(key) == entry and not stale:
        return
    for k in stale:
        del lanes[k]
    if entry is None:
        lanes.pop(key, None)
    else:
        lanes[key] = entry
    verb = 'unregister the lane from' if entry is None else 'register the lane in'
    ctx.act('%s %s' % (verb, registry_path()), lambda: write_registry(ctx, data))


def register(ctx):
    """Hotfix lane with its env file: the entry the SessionStart hook looks for."""
    if ctx.lane and env_values(ctx) is not None:
        set_lane(ctx, lane_key(ctx), lane_entry(ctx))


def registry_status(ctx):
    """'' when the lane is registered as --repair would write it (or has nothing to register), else the --status line that says why not."""
    if not ctx.lane or env_values(ctx) is None:
        return ''
    data, why = read_registry()
    if why:
        return 'lane registry: %s cannot be used (%s): the session-start hook adds no prompt' % (registry_path(), why)
    got = data['lanes'].get(lane_key(ctx))
    if got == lane_entry(ctx):
        return ''
    return 'lane registry: %s (run --repair --apply)' % ('the lane is not registered' if got is None else 'the entry of the lane differs')


def env_values(ctx):
    """[(name, value)] of the session's environment, or None without a complete environment row."""
    e = ctx.env or {}
    if any(e.get(k) is None for k in ('dev', 'dev_shift', 'stack_shift', 'project_id')):
        return None
    vals = [('SESSION_NAME', ctx.session), ('SESSION_DEV', e['dev']), ('SESSION_DEV_SHIFT', e['dev_shift']),
            ('SESSION_STACK_SHIFT', e['stack_shift']), ('SESSION_PROJECT_ID', e['project_id']),
            ('SESSION_PREVIEW', ctx.preview or '')]
    # The file is sourced by a shell (`. ../.session-env`): a value is a plain identifier or nothing is written.
    for name, val in vals[4:]:  # the two table-fed strings; the rest is a session name or an integer
        if str(val) and not session_plan.SAFE_ENV_VALUE.match(str(val)):
            sys.exit('session-workspace: %s value %r of session %s is not a plain identifier (letters, digits, dot, dash, '
                     'underscore): %s is sourced by the shell, refusing to write it' % (name, str(val), ctx.session, ENV_FILE))
    return vals + ctx.lane


def env_texts(ctx, vals):
    """{file name: content} of .session-env and SESSION-ENV.md."""
    v = dict(vals)
    env = ('# Written by session-workspace for session %s; not versioned, rewritten by --create or --repair.\n' % ctx.session
           + ''.join(("%s='%s'\n" if kv[0] in QUOTED_ENV else '%s=%s\n') % kv for kv in vals))
    doc = '\n'.join([
        '# Session environment · %s (dev %s)' % (ctx.session, v['SESSION_DEV']), '',
        'This folder is one developer\'s workspace: full clones of %s. Its local environment is its own:' % ', '.join(ctx.repos), '',
        'This folder is the session\'s working directory: Claude Code opens here, the repos are subfolders, and the auto memory '
        'comes from the project through `.claude/settings.local.json` here.', '',
        '| Variable | Value |', '|---|---|',
        '| SESSION_DEV | %s |' % v['SESSION_DEV'],
        '| SESSION_DEV_SHIFT | %s (dev-server ports = base port + shift) |' % v['SESSION_DEV_SHIFT'],
        '| SESSION_STACK_SHIFT | %s (local stack ports = base port + shift) |' % v['SESSION_STACK_SHIFT'],
        '| SESSION_PROJECT_ID | %s (local stack project id and container names) |' % v['SESSION_PROJECT_ID'],
        '| SESSION_PREVIEW | %s |' % (v['SESSION_PREVIEW'] or '—'),
    ] + ['| %s | %s (%s) |' % (k, x.replace('|', '\\|'), {'SESSION_KIND': 'this folder is the hotfix lane',
                                                    'SESSION_BRAIN': 'the shared brain: `hotfix-log --brain`',
                                                    'SESSION_MODULE': '`hotfix-log --module`'}[k]) for k, x in ctx.lane] + [
        '',
        'Start your own stack, from a repo of this folder:', '',
        '1. `set -a; . ../%s; set +a` loads the values into the shell.' % ENV_FILE,
        '2. Start the stack with the project\'s own command (for example `supabase start` or `docker compose up -d`). '
        'The repo scripts read the `SESSION_` variables once the environment-per-session wave is merged '
        '(`env-census --brain <docs_dir> --expect-zero` says whether they do), so ports and containers are this dev\'s.',
        '3. Stop it the same way. The main clones keep the base values.', '',
        'A prompt or script that needs a shifted value writes it in these standard forms:', '',
        '- dev-server port: `$((<base port> + SESSION_DEV_SHIFT))`',
        '- local stack port: `$((<base port> + SESSION_STACK_SHIFT))`',
        '- local stack project id and container names: `${SESSION_PROJECT_ID}`', '',
        'session-workspace never starts containers and never edits a versioned file; `%s` and this file go with `--remove`.' % ENV_FILE, ''])
    return {ENV_FILE: env, ENV_DOC: doc}


def write_env(ctx):
    vals = env_values(ctx)
    if vals is None:
        warn('session %s has no environment row (### Session environment): %s not written' % (ctx.session, ENV_FILE))
        return
    for name, text in env_texts(ctx, vals).items():
        path = os.path.join(ctx.base, name)
        cur = None
        if os.path.isfile(path):
            with open(path, encoding='utf-8') as fh:
                cur = fh.read()
        if cur == text:
            continue

        def go(path=path, text=text):
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(text)
        ctx.act('write %s' % os.path.join(ctx.folder, name), go)


def env_status(ctx):
    vals = env_values(ctx)
    if vals is None:
        return 'env: no environment row'
    path = os.path.join(ctx.base, ENV_FILE)
    if not os.path.isfile(path):
        return 'env: %s missing (run --create --apply, or --repair)' % ENV_FILE
    with open(path, encoding='utf-8') as fh:
        ok = fh.read() == env_texts(ctx, vals)[ENV_FILE]
    v = dict(vals)
    return 'env: %s %s · dev %s · dev shift %s · stack shift %s · project %s' % (
        ENV_FILE, 'ok' if ok else 'differs from the plan (run --create --apply, or --repair)', v['SESSION_DEV'],
        v['SESSION_DEV_SHIFT'], v['SESSION_STACK_SHIFT'], v['SESSION_PROJECT_ID'])


def legacy_row_line(ctx):
    """The refusal for a capitalised Sessions row (ctx.session is the table's spelling): the row is renamed first, typing it in lowercase
    changes nothing."""
    return ('error: new lanes must be lowercase: rename the row first with session-workspace --brain %s --session %s --rename-lower%s'
            % (ctx.brain, ctx.session, ' --module %s' % ctx.module if ctx.module else ''))


def do_create(ctx):
    if not ctx.existed and not NEW_NAME.match(ctx.session):
        say(legacy_row_line(ctx))
        return 1
    ctx.errs, ctx.hard = preflight(ctx)
    if ctx.errs and ctx.apply:
        for e in ctx.errs.values():
            say('error: ' + e)
        return 1
    say('session %s: %s -> %s%s' % (ctx.session, 'brain clone only' if ctx.nm else '%d repo(s)' % len(ctx.repos), ctx.base,
                                    '' if ctx.apply else ' (plan only: add --apply)'))
    if not ctx.nm:
        say('config dir: ' + config_dir())
    ctx.unprotected = False
    if any(create_repo(ctx, r) for r in ctx.repos):
        return 1
    if ctx.planner and create_repo(ctx, BRAIN_CLONE, ctx.brain_top, ctx.pbrain_repo):
        return 1
    if ctx.planner:
        store_roots(ctx)
    if ctx.apply:
        os.makedirs(ctx.base, exist_ok=True)
    if not ctx.nm:
        link_root(ctx)
        lane_settings(ctx)
    if not ctx.planner:
        write_env(ctx)
        register(ctx)
    rows = [os.path.basename(ctx.pbrain_repo)] if ctx.nm else ctx.repos
    rc = commit_readme(ctx, lambda t: upsert_row(t, ctx.folder, rows),
                       'docs: workspace row for session %s' % ctx.session) or int(ctx.unprotected)
    if ctx.nm:
        say(planner_line(ctx))
        if leftovers(ctx):
            say('  %d code clone(s) from 0.28 are still in %s: --repair lists them (nothing deletes them but you)' % (len(leftovers(ctx)), ctx.base))
        return rc or int(bool(ctx.errs))
    say(trust_line(ctx))
    say('config dir used: ' + config_dir())
    return rc or int(bool(ctx.errs))


# ---------------------------------------------------------------- status
def do_status(ctx):
    say('session %s -> %s%s' % (ctx.session, ctx.base, '' if ctx.nm else ' · config dir %s' % config_dir()))
    bad = 0
    for r in ctx.repos:
        main, dest = os.path.join(ctx.root, r), os.path.join(ctx.base, r)
        if not os.path.isdir(gitdir(dest)):
            say('%s: missing (run --create --apply)' % r)
            bad = 1
            continue
        ab = git(dest, 'rev-list', '--left-right', '--count', '@{u}...HEAD').stdout.split()
        ident = all(gout(dest, 'config', '--get', k) == gout(main, 'config', '--get', k) for k in ('user.name', 'user.email'))
        tgt = link_target(main)
        lnk = os.path.join(dest, 'ai-brain')
        sym = 'n/a' if tgt is None else ('ok' if os.path.islink(lnk) and os.path.isdir(lnk) and
                                         (not ctx.planner or os.path.realpath(lnk) == os.path.realpath(ctx.pbrain)) else 'missing or broken')
        data, _ = read_json(os.path.join(dest, SETTINGS))
        legacy = ' · legacy memory link (run --repair)' if data and data.get(MEMORY_KEY) else ''
        say('%s: branch %s · %s · %s · hook %s · identity %s · symlink %s%s' % (
            r, gout(dest, 'rev-parse', '--abbrev-ref', 'HEAD') or '?',
            'dirty' if gout(dest, 'status', '--porcelain') else 'clean',
            ('ahead %s behind %s' % (ab[1], ab[0])) if len(ab) == 2 else 'no upstream',
            'ok' if main_hook(dest) else 'missing',
            'ok' if ident else 'differs', sym, legacy))
    if ctx.planner:
        bad |= brain_status(ctx)
    if ctx.nm:
        originals_status(ctx)
        return bad
    data, _ = read_json(os.path.join(ctx.base, SETTINGS))
    tgt = (data or {}).get(MEMORY_KEY)
    say('memory: %s' % ('%s · %d file(s)' % (tgt, memory_files(tgt)) if tgt else 'not set'))
    if not ctx.planner:
        say(env_status(ctx))
    if registry_status(ctx):
        say(registry_status(ctx))
    return bad


def original_state(dest):
    """(branch, dirty, (behind, ahead) or None, default branch, why it is not ok): reads only, fetches nothing, takes no lock."""
    cur = gout(dest, 'rev-parse', '--abbrev-ref', 'HEAD') or '?'
    dirty = bool(gout(dest, '--no-optional-locks', 'status', '--porcelain'))
    ab = git(dest, 'rev-list', '--left-right', '--count', '@{u}...HEAD').stdout.split()
    ab = (int(ab[0]), int(ab[1])) if len(ab) == 2 else None
    want = default_branch(dest, ask=False)
    why = ([] if cur == want else ['on branch %s, not the default branch %s' % (cur, want or '?')]) + (['dirty'] if dirty else []) \
        + (['no upstream'] if ab is None else ['ahead %d' % ab[1]] * bool(ab[1]) + ['behind %d' % ab[0]] * bool(ab[0]))
    return cur, dirty, ab, want, why


def link_line(ctx, r):
    return 'skipped: a symlink into the session folder %s, not an original' % ctx.links[r]


def originals_status(ctx):
    """One line per original clone under the root: branch, dirty or clean, ahead/behind and `ok` (default branch, clean, equal to origin)."""
    say('originals (ahead/behind compares with the last fetch of each clone; --status fetches nothing, --refresh does):')
    for r in sorted(ctx.originals + list(ctx.links)):
        if r in ctx.links:
            say('  %s: %s' % (r, link_line(ctx, r)))
            continue
        dest = os.path.join(ctx.root, r)
        cur, dirty, ab, _want, why = original_state(dest)
        say('  %s: branch %s · %s · %s · %s' % (r, cur, 'dirty' if dirty else 'clean',
                                                 ('ahead %d behind %d' % (ab[1], ab[0])) if ab else 'no upstream',
                                                 'ok' if not why else 'not ok: ' + ', '.join(why)))
    if not ctx.originals and not ctx.links:
        say('  none')


def brain_status(ctx):
    """One line for the planner's clone of the brain (1 when it is missing)."""
    d = ctx.pbrain_repo
    if not os.path.isdir(gitdir(d)):
        say('%s: missing (run --create --apply)' % BRAIN_CLONE)
        return 1
    ab = git(d, 'rev-list', '--left-right', '--count', '@{u}...HEAD').stdout.split()
    ident = all(gout(d, 'config', '--get', k) == gout(ctx.brain, 'config', '--get', k) for k in ('user.name', 'user.email'))
    unpushed = int(gout(d, 'rev-list', '--count', 'HEAD', '--branches', '--not', '--remotes') or 0)
    say('%s: branch %s · %s · %s · unpushed %d · hook %s · identity %s' % (
        BRAIN_CLONE, gout(d, 'rev-parse', '--abbrev-ref', 'HEAD') or '?', 'dirty' if gout(d, 'status', '--porcelain') else 'clean',
        ('ahead %s behind %s' % (ab[1], ab[0])) if len(ab) == 2 else 'no upstream', unpushed,
        'ok' if main_hook(d) else 'missing', 'ok' if ident else 'differs'))
    return 0


# ---------------------------------------------------------------- repair
def repair_link(ctx, main, dest, repo):
    """Planner only: a missing, broken or misdirected ai-brain symlink is re-pointed at the planner's brain clone."""
    lnk = os.path.join(dest, 'ai-brain')
    if link_target(main) is None or (os.path.lexists(lnk) and not os.path.islink(lnk)):
        return
    rel = os.path.relpath(ctx.pbrain, dest)
    if os.path.islink(lnk) and os.path.realpath(lnk) == os.path.realpath(ctx.pbrain):
        return

    def go():
        if os.path.islink(lnk):
            os.unlink(lnk)
        os.symlink(rel, lnk)
        if git(dest, 'check-ignore', '-q', 'ai-brain').returncode:
            exclude(dest, 'ai-brain')
    ctx.act('link %s/ai-brain -> %s' % (repo, rel), go)


def repair_brain_clone(ctx):
    """Planner: a missing brain clone comes back through create_repo; 1 on an error (one `error:` line). The checks --create makes ran before."""
    ctx.unprotected = False
    try:
        if create_repo(ctx, BRAIN_CLONE, ctx.brain_top, ctx.pbrain_repo):
            return 1
    except RuntimeError as exc:
        say('error: %s: %s' % (BRAIN_CLONE, exc))
        return 1
    ctx.failed |= ctx.unprotected
    return 0


def list_leftovers(ctx):
    """Session model planner: each code clone a 0.28 folder still holds, `safe to delete` or the refusals that --remove would give. Deletes nothing."""
    bad = refusals(ctx)
    whole = bad if os.path.islink(ctx.base) else []  # a refusal of the whole folder (it is a symlink) holds for every clone in it
    for r in leftovers(ctx):
        why = [b[len(r) + 2:] for b in bad if b.startswith(r + ': ')] + whole
        ign = with_counts(os.path.join(ctx.base, r), ignored_entries(ctx, r, os.path.join(ctx.base, r)))
        say('  no longer used (0.28 code clone) %s: %s%s' % (os.path.join(ctx.base, r), 'safe to delete' if not why else 'NOT safe to delete: ' + '; '.join(why),
                                                          ' (git-ignored content goes with it: %s)' % ', '.join(ign) if ign else ''))


def do_repair(ctx):
    """Re-do what --create sets up. Last line: `repair: N change(s)` or `repair: nothing to change`; on a refusal (no base folder, or a
    missing brain clone that --create would refuse) it is the `error:` line, exit 1, and nothing was changed."""
    if not os.path.isdir(ctx.base):
        say('error: %s does not exist: run --create' % ctx.base)
        return 1
    if ctx.planner and not os.path.isdir(gitdir(ctx.pbrain_repo)):
        if foreign_path(ctx.pbrain_repo):
            say(foreign_path(ctx.pbrain_repo))
            return 1
        ctx.errs, ctx.hard = preflight(ctx)
        if BRAIN_CLONE in ctx.errs:
            say('error: ' + ctx.errs[BRAIN_CLONE])
            return 1
    say('session %s: repair %s%s' % (ctx.session, ctx.base, '' if ctx.apply else ' (plan only: add --apply)'))
    say('config dir: ' + config_dir())
    for r in ctx.repos:  # empty for the session model planner: it has no code clones
        dest = os.path.join(ctx.base, r)
        if not os.path.isdir(gitdir(dest)):
            warn('%s: clone missing at %s, skipped' % (r, dest))
            continue
        strip_key(ctx, dest)
        if ctx.planner:
            strip_key(ctx, dest, 'env')
            repair_link(ctx, os.path.join(ctx.root, r), dest, r)
    if ctx.planner:
        if os.path.isdir(gitdir(ctx.pbrain_repo)):
            copy_git_setup(ctx, ctx.brain_top, ctx.pbrain_repo)
        elif repair_brain_clone(ctx):
            return 1
        store_roots(ctx)
    if ctx.nm:
        list_leftovers(ctx)
        say(planner_line(ctx))
    else:
        link_root(ctx)
        lane_settings(ctx)
        if not ctx.planner:
            write_env(ctx)
            register(ctx)
        say(trust_line(ctx))
        say('config dir used: ' + config_dir())
    say('repair: nothing to change' if not ctx.changes else
        'repair: %d change(s)%s' % (ctx.changes, '' if ctx.apply else ' pending (add --apply)'))
    return 0


# ---------------------------------------------------------------- remove
def ignored_raw(dest):
    """Every git-ignored path of a clone, as git collapses them (a directory ends with a slash)."""
    return [p.strip('"') for p in (l[3:] for l in gout(dest, 'status', '--porcelain', '--ignored').split('\n') if l.startswith('!!'))]


def ignored_entries(ctx, repo, dest):
    """Git-ignored entries of a clone (git's collapsed paths, possibly nested) that --create did not make: they go with the folder."""
    main = os.path.join(ctx.root, repo)
    allowed = {'ai-brain', '.claude', SETTINGS} | (set() if ctx.planner else set(untracked_env(main)))
    return [p.rstrip('/') for p in ignored_raw(dest) if p.rstrip('/') not in allowed]


def with_counts(dest, paths):
    """The ignored paths of a clone as the dry run lists them: a folder carries its number of files, so a hand-written file in a folder
    recognised by name (dist, build, node_modules...) can be noticed before the folder goes."""
    out = []
    for p in paths:
        full = os.path.join(dest, p)
        n = sum(len(f) for _, _, f in os.walk(full)) if os.path.isdir(full) and not os.path.islink(full) else None
        out.append(p if n is None else '%s (%d file%s)' % (p, n, '' if n == 1 else 's'))
    return out


def regenerable(rel):
    """True when a path under a clone has a dependency, cache or build output name (REGENERABLE) as one of its parts."""
    return any(fnmatch.fnmatch(c, pat) for c in rel.split('/') for pat in REGENERABLE)


def all_regenerable(path, rel):
    """True when every file under the ignored directory `path` (git collapsed it as `rel`) is regenerable output."""
    for d, _dirs, files in os.walk(path):
        base = rel + '/' + os.path.relpath(d, path).replace(os.sep, '/')
        if any(not regenerable(base + '/' + n) for n in files):
            return False
    return True


def irreplaceable_ignored(ctx, repo, dest):
    """The git-ignored entries of a clone that one install, build or --create would not bring back: they are someone's work. Regenerable
    output (REGENERABLE) and what session-workspace copied in pass; a copied env file passes only while it still equals the
    original's, an edited one is named. One rule for --repair and --remove: both read it through refusals()."""
    main = os.path.join(ctx.root, repo)
    env = [] if ctx.planner else untracked_env(main)
    out = []
    for p in (x.rstrip('/') for x in ignored_raw(dest)):
        if p in ('ai-brain', '.claude', SETTINGS) or regenerable(p) or (os.path.isdir(os.path.join(dest, p)) and all_regenerable(os.path.join(dest, p), p)):
            continue
        if p in env:
            same = os.path.isfile(os.path.join(dest, p)) and open(os.path.join(dest, p), 'rb').read() == open(os.path.join(main, p), 'rb').read()
            if not same:
                out.append(p + ' (edited: it differs from the original\'s)')
            continue
        out.append(p)
    return out


def local_tags_only(dest):
    """Local tags whose commit no remote branch holds and that the remote does not have (by name and object): work only they keep.
    The remote is asked once (bounded, writes nothing); no answer counts as not there."""
    tags = {}
    for l in gout(dest, 'for-each-ref', '--format=%(refname:short) %(objectname) %(*objectname)', 'refs/tags').split('\n'):
        name, *objs = l.split() or ['']
        if name and gout(dest, 'rev-list', '-n1', 'refs/tags/' + name, '--not', '--remotes'):
            tags[name] = objs
    if not tags:
        return []
    rc, out, _ = bounded_git(dest, 'ls-remote', '--tags', 'origin')
    theirs = {}
    for l in (out.split('\n') if rc == 0 else []):
        sha, _, ref = l.partition('\t')
        theirs.setdefault(ref.replace('refs/tags/', '', 1).replace('^{}', ''), set()).add(sha)
    return sorted(n for n, objs in tags.items() if not (set(objs) & theirs.get(n, set())))


def hidden_changes(dest):
    """[(path, flag)] of tracked files marked assume-unchanged or skip-worktree whose content on disk differs from the index: git status
    does not show them. A sparse checkout (the file is simply absent) shows nothing here."""
    flagged = [l[2:] for l in git(dest, 'ls-files', '-v', '-z').stdout.split('\0') if l[:1] in 'hsS']
    if not flagged:
        return []
    staged = {}
    for l in git(dest, 'ls-files', '-s', '-z').stdout.split('\0'):
        meta, _, path = l.partition('\t')
        if meta.split()[2:3] == ['0']:
            staged[path] = meta.split()[1]
    out = []
    for f in sorted(flagged):
        full = os.path.join(dest, f)
        if os.path.lexists(full) and (os.path.islink(full) or os.path.isfile(full)) \
                and git(dest, 'hash-object', '--', f).stdout.strip() != staged.get(f):
            out.append((f, 'assume-unchanged or skip-worktree'))
    return out


def commits_on_no_remote(dest, current_only=False):
    """Commits reachable from a ref that is not the remote's copy, a stash or a tag (branches, HEAD, refs/keep/*) and from no remote branch.
    `current_only` (--migrate, --return-originals: nothing is deleted there): only the commits of HEAD that `origin` lacks: the dev folder is
    cloned from origin, so a commit that only another remote has is not safe."""
    if current_only:
        return int(gout(dest, 'rev-list', '--count', 'HEAD', '--not', '--remotes=origin') or 0)
    return int(gout(dest, 'rev-list', '--count', '--exclude=refs/remotes/*', '--exclude=refs/stash', '--exclude=refs/tags/*', '--all',
                    '--not', '--remotes') or 0)


def stashes(dest):
    return len([l for l in gout(dest, 'stash', 'list').split('\n') if l])


def refusals(ctx):
    out = []
    if os.path.islink(ctx.base):
        return ['%s is a symlink' % ctx.base]
    cl = os.path.join(ctx.base, '.claude')
    if os.path.isdir(cl) and not os.path.islink(cl):
        for n in sorted(os.listdir(cl)):
            sp = os.path.join(cl, n)
            if not (n == os.path.basename(SETTINGS) and (os.path.islink(sp) or os.path.isfile(sp))):
                out.append('.claude/%s: not created by session-workspace' % n)
    names = [c[0] for c in ctx.clones if c[0] != BRAIN_CLONE] + ([os.path.basename(ctx.pbrain_repo)] if ctx.planner else [])
    for n in sorted(os.listdir(ctx.base)):
        if n not in names and not (n in (ENV_FILE, ENV_DOC) and os.path.isfile(os.path.join(ctx.base, n))) \
                and not (n == '.claude' and os.path.isdir(os.path.join(ctx.base, n)) and not os.path.islink(os.path.join(ctx.base, n))):
            out.append('%s: not created by session-workspace' % n)
    for r, _main, dest in ctx.clones:
        if not os.path.isdir(gitdir(dest)):
            if os.path.lexists(dest):
                out.append('%s: not a clone' % r)
            continue
        # every untracked file one by one, whatever status.showUntrackedFiles says; raw: the first line keeps its leading space
        for l in git(dest, 'status', '--porcelain', '--untracked-files=all').stdout.split('\n'):
            if l.strip():
                out.append('%s: uncommitted change: %s' % (r, l[3:].strip('"')))
        out += ['%s: uncommitted change hidden from git status (%s): %s' % (r, why, f) for f, why in hidden_changes(dest)]
        # every ref that is not the remote's copy, a stash (counted below) or a tag (local_tags_only below): branches, HEAD, refs/keep/*
        n = commits_on_no_remote(dest)
        if n:
            out.append('%s: %d commits are on no remote' % (r, n))
        n = stashes(dest)
        if n:
            out.append('%s: %d stashes' % (r, n))
        tags = local_tags_only(dest) if ctx.nm else []
        if tags:
            out.append('%s: a commit is held only by the local tag(s) %s' % (r, ', '.join(tags)))
        ign = irreplaceable_ignored(ctx, r, dest)
        if ign:
            out.append('%s: git-ignored content that nothing brings back: %s (move it out of the folder or delete it first)' % (r, ', '.join(ign)))
        for l in gout(dest, 'for-each-ref', '--format=%(refname:short)|%(upstream:short)|%(upstream:track)', 'refs/heads').split('\n'):
            if not l:
                continue
            b, u, track = l.split('|', 2)
            if not u:
                out.append('%s: branch %s has no upstream' % (r, b))
            elif 'ahead' in track:
                out.append('%s: branch %s has unpushed commits' % (r, b))
    return out


def do_remove(ctx):
    say('session %s: remove %s%s' % (ctx.session, ctx.base, '' if ctx.apply else ' (plan only: add --apply)'))
    key = lane_key(ctx) if ctx.hotfix else None  # while the folder is still there
    if os.path.lexists(ctx.base):
        bad = refusals(ctx)
        if bad:
            for b in bad:
                say('refused: ' + b)
            return 1
        for r, _main, dest in ctx.clones:
            ign = with_counts(dest, ignored_entries(ctx, r, dest)) if os.path.isdir(gitdir(dest)) else []
            if ign:
                say('  %s: ignored content that goes with the folder: %s' % (r, ', '.join(ign)))
        cl = os.path.join(ctx.base, '.claude')
        if os.path.isdir(cl):
            if os.path.lexists(os.path.join(cl, os.path.basename(SETTINGS))):
                say('  .claude/%s (the session memory link) goes with the folder' % os.path.basename(SETTINGS))
            else:
                say('  .claude/ (empty) goes with the folder')
        ctx.act('delete %s' % ctx.base, lambda: shutil.rmtree(ctx.base))
    else:
        say('  nothing to delete: %s does not exist' % ctx.base)
    if ctx.hotfix:
        set_lane(ctx, key, None)
    return commit_readme(ctx, lambda t: drop_row(t, ctx.folder), 'docs: drop workspace row for session %s' % ctx.session)


# ---------------------------------------------------------------- refresh
def bounded_git(dest, *args):
    """git with the remote timeout: (returncode, stdout, stderr); 124 when the time ran out (the whole process group is killed:
    the transport helper dies with git)."""
    p = subprocess.Popen(['git', '-C', dest] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         env=brain_lock.GIT_ENV, start_new_session=True)
    try:
        out, err = p.communicate(timeout=LS_REMOTE_TIMEOUT)
        return p.returncode, out, err
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        p.communicate()
        return 124, '', 'timed out after %d s' % LS_REMOTE_TIMEOUT


_GIT_FLAGS = {}


def no_overwrite(cmd):
    """['--no-overwrite-ignore'] when the installed git's `cmd` (switch, merge) knows it, else []: git's own refusal to overwrite a git-ignored
    file, the second barrier behind ignored_clash. Always on: git does not compare content, so an identical ignored file refuses too."""
    if cmd not in _GIT_FLAGS:
        p = subprocess.run(['git', cmd, '-h'], capture_output=True, text=True, env=brain_lock.GIT_ENV)
        _GIT_FLAGS[cmd] = 'overwrite-ignore' in p.stdout + p.stderr
    return ['--no-overwrite-ignore'] if _GIT_FLAGS[cmd] else []


def blob_tree(dest, target):
    """{path: (mode, object)} of every file of `target`'s tree, or None when git cannot read it."""
    p = git(dest, 'ls-tree', '-r', '-z', '--full-name', target)
    if p.returncode:
        return None
    out = {}
    for l in p.stdout.split('\0'):
        meta, _, path = l.partition('\t')
        m = meta.split()
        if len(m) == 3 and m[1] == 'blob':
            out[path] = (m[0], m[2])
    return out


def differs_from_blob(dest, path, mode, obj):
    """True when the file on disk at `path` is not the blob `obj` (a symlink compares its text)."""
    full = os.path.join(dest, path)
    if os.path.islink(full):
        return mode != '120000' or git(dest, 'cat-file', 'blob', obj).stdout != os.readlink(full)
    if not os.path.isfile(full) or mode == '120000':
        return True
    return git(dest, 'hash-object', '--', path).stdout.strip() != obj


def _fold(path):
    return unicodedata.normalize('NFC', path).casefold()


def _is_tracked_entry(dest, path, by_fold):
    """True when the entry on disk at `path` is a tracked file under another spelling (a case-only or NFC/NFD rename): the same file.
    `by_fold` maps each folded tracked name to the names that fold to it."""
    full = os.path.join(dest, path)
    return any(q != path and os.path.lexists(os.path.join(dest, q)) and os.path.samefile(os.path.join(dest, q), full)
               for q in by_fold.get(_fold(path), ()))


def ignored_clash(dest, *targets, name=None):
    """'' or why moving the working tree to `targets` (trees, in the order they are written; a later one does not count the paths an earlier
    one tracks) would overwrite a file git does not track. git switch and a fast-forward treat ignored files as expendable when the target
    tracks the path. Every path the target tree has and the index does not is looked up on disk, as brain_lock.move_shared_tree does: it is a
    clash when something is there (the same content too: git refuses it anyway) or when a parent is a file or a symlink. An entry that is a
    tracked file under another spelling (a case-only rename) is not. `name` labels the target in the message."""
    ls = git(dest, 'ls-files', '-z')
    if ls.returncode:
        return 'cannot read the index to compare it with the files on disk'
    known = set(x for x in ls.stdout.split('\0') if x)
    by_fold = {}
    for x in known:
        by_fold.setdefault(_fold(x), []).append(x)
    for tgt in targets:
        tree = blob_tree(dest, tgt)
        if tree is None:
            return 'cannot read the tree %s to compare it with the files on disk' % (name or tgt)
        for path in sorted(p for p in tree if p not in known):
            full, parts = os.path.join(dest, path), path.split('/')
            for q in ('/'.join(parts[:i]) for i in range(1, len(parts))):
                fq = os.path.join(dest, q)
                if os.path.isfile(fq) or os.path.islink(fq):  # a file or a symlink where the target needs a directory
                    if q not in known and not _is_tracked_entry(dest, q, by_fold):
                        return 'would overwrite the git-ignored file %s: move or rename it first' % q
                if not os.path.lexists(fq):
                    break
            if os.path.lexists(full) and not _is_tracked_entry(dest, path, by_fold):
                if os.path.isfile(full) and not differs_from_blob(dest, path, *tree[path]):
                    return 'the git-ignored file %s is in the way (same content as %s): delete or move it first' % (path, name or tgt)
                return 'would overwrite the git-ignored file %s: move or rename it first' % path
        for x in set(tree) - known:
            by_fold.setdefault(_fold(x), []).append(x)
        known |= set(tree)
    return ''


def operation_in_progress(dest):
    """'' or the name of the merge, rebase, cherry-pick, revert or bisect a clone is in the middle of: moving it would break that operation."""
    for what, name in (('merge', 'MERGE_HEAD'), ('rebase', 'rebase-merge'), ('rebase', 'rebase-apply'), ('cherry-pick', 'CHERRY_PICK_HEAD'),
                       ('revert', 'REVERT_HEAD'), ('bisect', 'BISECT_LOG')):
        path = gout(dest, 'rev-parse', '--git-path', name)
        if path and os.path.lexists(path if os.path.isabs(path) else os.path.join(dest, path)):
            return what
    return ''


def fetch_origin(dest, bounded):
    """The `fetch` of one clone: (returncode, stderr); bounded by the remote timeout for an original."""
    if bounded:
        rc, _, err = bounded_git(dest, 'fetch', '-q', 'origin')
        return rc, err
    p = git(dest, 'fetch', '-q', 'origin')
    return p.returncode, p.stderr


def default_branch(dest, ask=True):
    h = gout(dest, 'symbolic-ref', '-q', '--short', 'refs/remotes/origin/HEAD')
    if h:
        return h.split('/', 1)[-1]
    asked = ''
    try:  # no answer within the time (or any failure) falls back to the local guess
        if ask:
            rc, out, _ = bounded_git(dest, 'ls-remote', '--symref', 'origin', 'HEAD')
            asked = out.strip() if rc == 0 else ''
    except OSError:
        pass
    ref = next((l.split()[1] for l in asked.split('\n') if l.startswith('ref:')), '')
    if ref.startswith('refs/heads/'):  # read-only: asks the remote, writes no ref
        return ref[len('refs/heads/'):]
    return next((b for b in ('main', 'master') if git(dest, 'rev-parse', '--verify', '-q', 'refs/heads/' + b).returncode == 0), None)


def refresh_repo(dest, original=False, apply=True):
    """(line, failed) for one code clone: fetch and fast-forward when clean, on its default branch and not diverged. `original`: an original
    clone of the root (session model): no remote is a skip, and fetch and merge stop at the remote timeout. `apply` False (the dry run of
    --return-originals) does everything but the merge: it fetches, so what it says is what the apply does. Before the merge, the git-ignored
    files on disk are compared with the tree it writes: one that would be overwritten is a skip, nothing moves."""
    if not os.path.isdir(gitdir(dest)):
        return 'missing (run --create --apply)', True
    if original and not gout(dest, 'config', '--get', 'remote.origin.url'):
        return 'skipped: no remote', False
    if gout(dest, 'status', '--porcelain'):
        return 'skipped: dirty', False
    if operation_in_progress(dest):
        return 'skipped: a %s is in progress (finish or abort it)' % operation_in_progress(dest), False
    cur, want = gout(dest, 'rev-parse', '--abbrev-ref', 'HEAD'), default_branch(dest)
    if cur != want:
        return 'skipped: on branch %s, not the default branch %s' % (cur, want or '?'), False
    rc, err = fetch_origin(dest, original)
    if rc:
        return 'fetch failed: %s' % (err.strip().split('\n')[-1] or 'git error'), True
    up = gout(dest, 'rev-parse', '--verify', '-q', '@{u}^{commit}')  # one commit: what is checked below is what is merged
    ab = git(dest, 'rev-list', '--left-right', '--count', up + '...HEAD').stdout.split() if up else []
    if len(ab) != 2:
        return 'skipped: no upstream', False
    behind, ahead = int(ab[0]), int(ab[1])
    if behind and ahead:
        return 'skipped: diverged (ahead %d, behind %d)' % (ahead, behind), False
    if not behind:
        return 'up to date' + (' (ahead %d)' % ahead if ahead else ''), False
    clash = ignored_clash(dest, up, name=gout(dest, 'rev-parse', '--abbrev-ref', '@{u}'))
    if clash:
        return 'skipped: ' + clash, False
    if not apply:
        return 'would pull --ff-only', False
    cmd = ['-c', 'submodule.recurse=false', 'merge', '--ff-only', '-q'] + no_overwrite('merge') + [up]
    if original:
        rc, _, err = bounded_git(dest, *cmd)
        p = argparse.Namespace(returncode=rc, stderr=err)
    else:
        p = git(dest, *cmd)
    if p.returncode:
        return 'pull failed: %s' % (p.stderr.strip().split('\n')[-1] or 'git error'), True
    return 'pulled %d commit(s)' % behind, False


def brain_clash(dest):
    """'' or why the planner's brain clone must not sync: after a fetch, a git-ignored file on disk that the upstream tree has with other
    content (brain_lock's sync would overwrite it). The fetch stops at the remote timeout, and a timeout skips; any other failed fetch is
    left to the sync, which reports it."""
    rc, err = fetch_origin(dest, True)
    up = gout(dest, 'rev-parse', '--verify', '-q', '@{u}^{commit}')
    if rc == 124:
        return 'fetch failed: ' + err.strip()
    return '' if rc or not up else ignored_clash(dest, up, name=gout(dest, 'rev-parse', '--abbrev-ref', '@{u}'))


def do_refresh(ctx):
    if ctx.nm:
        return refresh_originals(ctx)
    if not os.path.isdir(ctx.base):
        say('error: workspace %s does not exist: run --create --apply' % ctx.base)
        return 1
    bad = 0
    for r, _main, dest in ctx.clones:
        if r == BRAIN_CLONE:
            if not os.path.isdir(gitdir(dest)):
                line, fail = 'missing (run --create --apply)', True
            else:
                try:
                    with brain_lock.held(dest):
                        clash = brain_clash(dest)
                        rc = 0 if clash else brain_lock.do_sync(dest)
                except brain_lock.LockTimeout as exc:
                    print('session-workspace: ' + str(exc), file=sys.stderr)
                    return 75
                line, fail = ('skipped: ' + clash if clash else 'synced' if rc == 0 else 'sync failed (exit %d)' % rc), bool(clash) or rc != 0
        else:
            line, fail = refresh_repo(dest)
        say('%s: %s' % (r, line))
        bad |= int(fail)
    return bad


def refresh_originals(ctx):
    """Session model planner: fast-forward each original under the root that is clean and on its default branch, then sync the brain
    clone. Any other original is left as it is, with one reason line; one that fails never stops the others."""
    bad = 0
    for r in sorted(ctx.originals + list(ctx.links)):
        if r in ctx.links:
            say('%s: %s' % (r, link_line(ctx, r)))
            continue
        try:
            line, fail = refresh_repo(os.path.join(ctx.root, r), original=True)
        except Exception as exc:  # noqa: BLE001 - one original never stops the others
            line, fail = 'failed: %s' % exc.__class__.__name__, True
        say('%s: %s' % (r, line))
        bad |= int(fail)
    d = ctx.pbrain_repo
    if not os.path.isdir(gitdir(d)):
        say('%s: missing (run --create --apply)' % BRAIN_CLONE)
        return 1
    try:
        with brain_lock.held(d):
            clash = brain_clash(d)
            rc = 0 if clash else brain_lock.do_sync(d)
    except brain_lock.LockTimeout as exc:
        print('session-workspace: ' + str(exc), file=sys.stderr)
        return 75
    say('%s: %s' % (BRAIN_CLONE, 'skipped: ' + clash if clash else 'synced' if rc == 0 else 'sync failed (exit %d)' % rc))
    return bad | int(rc != 0 or bool(clash))


# ---------------------------------------------------------------- migrate and return-originals
def original_problems(dest, strict=True):
    """What an original holds that moving from it, or switching its branch, would put at risk: [one sentence each, with what to do].
    Reads only. `strict` (--migrate) adds a stash, a detached HEAD and a branch the remote does not have."""
    out = []
    for l in git(dest, 'status', '--porcelain', '--untracked-files=all').stdout.split('\n'):
        if l.strip():
            out.append('uncommitted change: %s (commit it)' % l[3:].strip('"'))
    out += ['uncommitted change hidden from git status (%s): %s (commit it, or undo the flag)' % (why, f) for f, why in hidden_changes(dest)]
    if operation_in_progress(dest):
        out.append('a %s is in progress (finish or abort it)' % operation_in_progress(dest))
    n = commits_on_no_remote(dest, current_only=True)
    if n:
        out.append('%d commit(s) of the current branch are not on origin (push them: git push origin <branch>)' % n)
    if strict:
        branch = gout(dest, 'symbolic-ref', '-q', '--short', 'HEAD')
        if stashes(dest):
            out.append('%d stash(es) (apply or drop them: a stash does not move to another folder)' % stashes(dest))
        if not branch:
            out.append('HEAD is detached (check out a branch)')
        elif not gout(dest, 'config', '--get', 'remote.origin.url'):
            out.append('no remote origin (the dev folder is cloned from it)')
        elif git(dest, 'rev-parse', '--verify', '-q', 'refs/remotes/origin/' + branch).returncode:
            out.append('branch %s is not on the remote (push it: git push -u origin %s)' % (branch, branch))
    return out


def other_branches(dest):
    """['<branch> (N commits on no remote)']: local branches other than the current one that hold commits no remote has. Information only:
    --migrate and --return-originals delete nothing, so they stay in the original."""
    cur, out = gout(dest, 'symbolic-ref', '-q', '--short', 'HEAD'), []
    for b in gout(dest, 'for-each-ref', '--format=%(refname:short)', 'refs/heads').split('\n'):
        n = int(gout(dest, 'rev-list', '--count', 'refs/heads/' + b, '--not', '--remotes') or 0) if b and b != cur else 0
        if n:
            out.append('%s (%d commits on no remote)' % (b, n))
    return out


def head_state(dest):
    """(branch, commit) of a clone."""
    return gout(dest, 'symbolic-ref', '-q', '--short', 'HEAD'), gout(dest, 'rev-parse', 'HEAD')


def move_env(plan, dev, brain, module):
    """The environment row `dev` has once it is own, by the rule of env-census --table (a row with shifts is kept, a 0 shift takes the next
    free pair, project id `<base>-dev<N>`): {dev, dev_shift, stack_shift, project_id}; None when the plan has no environment table."""
    import env_census  # only --migrate needs it: the digest's panel loads this module beside fewer siblings
    mine = next(s for s in plan['sessions'] if s['id'] == dev)
    if all(s.get('env') is None for s in plan['sessions']):
        return None
    base = (mine['env'] or {}).get('project_id') or session_plan.project_name(session_plan.module_dir(brain, module), brain).lower()
    row = next(r for r in env_census.session_table(plan, base) if r['session'] == dev)
    return {k: row[k] for k in ('dev', 'dev_shift', 'stack_shift', 'project_id')}


def align_clone(dest, branch, sha, apply=True):
    """Put a dev clone on `branch` at `sha` with upstream origin/<branch>: '' or the problem. It fetches origin first (the original may have
    pushed since the clone was made), then moves the clone only by fast-forward, and only when it is clean and holds no commit of its own:
    work already done in the dev folder is never reset or checked out over. Before it moves anything, the git-ignored files on disk are
    compared with the trees it writes."""
    if head_state(dest) != (branch, sha):
        rc, err = fetch_origin(dest, True)
        if rc:
            return '%s: fetch from origin failed: %s' % (dest, err.strip().split('\n')[-1] or 'git error')
        mine = original_problems(dest, strict=False)
        if mine:
            return '%s holds work of its own (%s): not moved' % (dest, mine[0])
        if git(dest, 'cat-file', '-e', sha + '^{commit}').returncode:
            return '%s: commit %s is not on origin even after a fetch: push the branch from the original (git push origin %s), then run it again' % (
                dest, sha[:9], branch)
        tip = gout(dest, 'rev-parse', '--verify', '-q', 'refs/heads/' + branch)
        if tip and tip != sha and git(dest, 'merge-base', '--is-ancestor', tip, sha).returncode:
            return '%s holds work of its own (branch %s has commits that are not in the original\'s): not moved' % (dest, branch)
        clash = ignored_clash(dest, *([tip] if tip and tip != sha else []), sha, name=branch)
        if clash:
            return '%s: %s' % (dest, clash)
        if not apply:
            return ''
        if gout(dest, 'symbolic-ref', '-q', '--short', 'HEAD') != branch or not tip:
            sw = git(dest, 'switch', '-q', '--no-recurse-submodules', *no_overwrite('switch'), *(['-c', branch, sha] if not tip else [branch]))
            if sw.returncode:
                return '%s: git switch %s failed: %s' % (dest, branch, sw.stderr.strip().split('\n')[-1] or 'git error')
        if gout(dest, 'rev-parse', 'HEAD') != sha:
            mg = git(dest, '-c', 'submodule.recurse=false', 'merge', '--ff-only', '-q', *no_overwrite('merge'), sha)
            if mg.returncode:
                return '%s: fast-forward to %s failed: %s' % (dest, sha[:9], mg.stderr.strip().split('\n')[-1] or 'git error')
    if gout(dest, 'rev-parse', '--abbrev-ref', '@{u}') != 'origin/' + branch \
            and git(dest, 'branch', '-q', '--set-upstream-to=origin/' + branch).returncode:
        return '%s: branch %s has no counterpart on the remote (push it from the original)' % (dest, branch)
    return ''


def step_check(ctx):
    """Step 1: {repo: [what is missing]} over every original the dev uses; nothing is changed."""
    out = {r: original_problems(os.path.join(ctx.root, r)) for r in ctx.repos if os.path.isdir(gitdir(os.path.join(ctx.root, r)))}
    for r in ctx.repos:
        dest = os.path.join(ctx.base, r)
        if r not in out:
            out[r] = ['main clone not found at %s' % os.path.join(ctx.root, r)]
        if foreign_path(dest):
            out[r].append(foreign_path(dest))
    errs, _hard = preflight(ctx)
    for r, e in errs.items():
        out.setdefault(r, []).append(e.split(': ', 1)[-1])
    return {r: p for r, p in out.items() if p}


def step_branches(ctx, state):
    """Step 2b: each clone of the dev folder on the same branch and commit as its original, upstream set. 1 on a problem."""
    bad = 0
    for r in ctx.repos:
        branch, sha = state[r]
        dest = os.path.join(ctx.base, r)
        why = align_clone(dest, branch, sha, ctx.apply) if ctx.apply or os.path.isdir(gitdir(dest)) else ''  # the dry run of a re-run checks what the apply checks
        if why:
            say('error: %s: %s' % (r, why))
            bad = 1
        elif not ctx.apply:
            say('%s: would put the clone on branch %s at %s with upstream origin/%s' % (r, branch, sha[:9], branch))
    return bad


def step_verify(ctx, state):
    """Step 3: branch and commit of every dev clone equal the original's (still, now). The problems found, [] when all equal."""
    out = []
    for r in ctx.repos:
        now, dest = head_state(os.path.join(ctx.root, r)), os.path.join(ctx.base, r)
        got = head_state(dest)
        if got != state[r] or now != state[r] or gout(dest, 'rev-parse', '--abbrev-ref', '@{u}') != 'origin/' + state[r][0]:
            out.append('%s: original %s@%s, clone %s@%s, original now %s@%s' % (r, state[r][0], state[r][1][:9], got[0], got[1][:9], now[0], now[1][:9]))
    return out


def leftover_lines(ctx, state):
    """What stays behind in the originals: git-ignored content that nothing brings back, and linked worktrees."""
    out = []
    for r in ctx.repos:
        d = os.path.join(ctx.root, r)
        ign = irreplaceable_ignored(ctx, r, d)
        if ign:
            out.append('%s: git-ignored content that is not regenerable stays in the original: %s' % (r, ', '.join(ign)))
        for b in other_branches(d):
            out.append('%s: stays in the original: %s' % (r, b))
        wt = [l[len('worktree '):] for l in gout(d, 'worktree', 'list', '--porcelain').split('\n') if l.startswith('worktree ')][1:]
        if wt:
            out.append('%s: linked worktree(s) stay where they are: %s' % (r, ', '.join(wt)))
    return out


def step_report(ctx, env, state):
    say('done: %s now works in its own folder.' % ctx.session)
    say('  Open the session of %s in: %s' % (ctx.session, ctx.base))
    say('  Close the old session: the one that worked in the original clones must not keep writing there.')
    left = leftover_lines(ctx, state)
    say('  Stays behind in the originals: %s' % ('' if left else 'nothing that is not regenerable (no ignored content, no linked worktrees)'))
    for l in left:
        say('    ' + l)
    if env:
        say('  The local database of project id %s starts empty: it is a new project id. Load the values from a repo of the folder with '
            '`set -a; . ../%s; set +a` and start the stack with the project\'s own command (see %s/%s).' % (env['project_id'], ENV_FILE, ctx.folder, ENV_DOC))
    else:
        say('  The plan has no Session environment table: no shifts were assigned, the local database is not separated.')
    say('  The originals stay on their branches until you run `--return-originals` (a separate approval).')


def follow_originals(ctx):
    """A re-run of a dev that is already own: its clones are not checked against the originals again. An original still on the clone's
    branch is followed by fast-forward; a clone that cannot follow is a note. An original on another branch (already returned) leaves the clone alone."""
    for r in ctx.repos:
        branch, sha = head_state(os.path.join(ctx.root, r))
        dest = os.path.join(ctx.base, r)
        why = align_clone(dest, branch, sha, ctx.apply) if branch and branch == head_state(dest)[0] else ''
        if why:
            say('  note: %s (the clone stays as it is)' % why)


def run_migrate(args, plan, ses, workspace, brain, root):
    dev = ses['id']
    if not ses['repos']:
        say('session %s has no clones under the root: nothing to move' % dev)
        return 0
    if not os.path.isdir(root):
        say('error: projects folder not found: %s' % root)
        return 1
    ctx = Ctx(args.apply, root, dev, ses['repos'], brain, ses.get('env'), ses.get('preview'))
    ctx.memory_from, ctx.project_root = args.memory_from, os.path.expanduser(plan['project_root'])
    ctx.module = args.module
    own = workspace.get(dev) != 'main'
    started = session_plan.waves_at_root(brain, args.module, plan) if own else set()
    started = {w['id'] for w in plan['waves'] if w['id'] in started and w['session'] == dev}
    if own and all(os.path.isdir(gitdir(os.path.join(ctx.base, r))) for r in ctx.repos) and not started \
            and session_plan.stamp_diff(brain, args.module, args.root, dev, ses.get('env')) == []:
        say('session %s is already own: %s holds its clones, nothing of it is stamped at the project root and no prompt is left to stamp: '
            'nothing to move' % (dev, ctx.base))
        return 0
    if not NEW_NAME.match(dev):  # before step 1: step 2 could not create the folder
        say(legacy_row_line(ctx))
        return 1
    kept = 'the plan row of %s is already written (Workspace own)' % dev if own else 'the plan is untouched'
    say('migrate %s: %d repo(s) %s -> %s%s' % (dev, len(ctx.repos), root, ctx.base, '' if args.apply else ' (plan only: add --apply)'))
    follow = own and all(os.path.isdir(gitdir(os.path.join(ctx.base, r))) for r in ctx.repos)
    if follow:  # already own: its clones exist, so steps 1 to 3 are no condition for the prompts
        say('steps 1-3/6 skipped: %s is already own; a clone follows its original only by fast-forward' % dev)
        ctx.env = ses.get('env')
        follow_originals(ctx)
        return step_plan(args, ctx, dev, own, ctx.env, brain) or step_stamp(args, ctx, dev, ctx.env, brain) or step_finish(ctx, ctx.env, {})
    say('step 1/6 check the originals (nothing is moved, committed, stashed or pushed for you)')
    bad = step_check(ctx)
    if bad:
        for r in sorted(bad):
            for p in bad[r]:
                say('  refused: %s: %s' % (r, p))
        say('migrate %s: refused, nothing was changed. Fix the lines above in the original clones, then run it again.' % dev)
        return 1
    state = {r: head_state(os.path.join(root, r)) for r in ctx.repos}
    for r in ctx.repos:
        say('  %s: branch %s at %s, clean, every commit on origin' % (r, state[r][0], state[r][1][:9]))
        for b in other_branches(os.path.join(root, r)):
            say('  %s: stays in the original: %s' % (r, b))
    env = ses.get('env') if own else move_env(plan, dev, brain, args.module)
    ctx.env = env
    say('step 2/6 create the dev folder (clones, ai-brain link, env, hook, identity, memory link)')
    if do_create(ctx):
        say('migrate %s: stopped at step 2 (%s); fix it and run it again' % (dev, kept))
        return 1
    if step_branches(ctx, state):
        say('migrate %s: stopped at step 2 (%s); fix it and run it again' % (dev, kept))
        return 1
    say('step 3/6 verify branch and commit of every clone against its original')
    if ctx.apply:
        bad = step_verify(ctx, state)
        if bad:
            for b in bad:
                say('  error: ' + b)
            say('migrate %s: stopped at step 3 (%s); the clones and the originals differ' % (dev, kept))
            return 1
        say('  verified: %d repo(s) equal' % len(ctx.repos))
    else:
        say('  would verify %d repo(s)' % len(ctx.repos))
    return step_plan(args, ctx, dev, own, env, brain) or step_stamp(args, ctx, dev, env, brain) or step_finish(ctx, env, state)


def step_plan(args, ctx, dev, own, env, brain):
    """Step 4: the dev's Sessions row (Workspace main -> own) and its environment row, written like --claim writes the brain."""
    say('step 4/6 plan: Workspace own and the environment row of %s' % dev)
    if own:
        say('  already own in the plan')
        return 0
    if ctx.apply:  # once the row says own the originals are protected: re-check them right before it flips
        again = step_check(ctx)
        if again:
            for r in sorted(again):
                for p in again[r]:
                    say('  refused: %s: %s' % (r, p))
            say('migrate %s: stopped before step 4, the plan is untouched: fix the original clones, then run it again' % dev)
            return 1
    say('  %s Workspace main -> own%s' % ('set' if ctx.apply else 'would set', ', shifts %d/%d, project id %s' % (
        env['dev_shift'], env['stack_shift'], env['project_id']) if env else ''))
    if not ctx.apply:
        return 0
    rc = session_plan.run_move(brain, args.module, args.root, dev, env, 'plan',
                               'docs: move session %s out of the original clones (Workspace own%s)' % (
                                   dev, ', dev shift %d, stack shift %d' % (env['dev_shift'], env['stack_shift']) if env else ''))
    if rc:
        say('migrate %s: stopped at step 4 (exit %d); the clones exist, run it again' % (dev, rc))
    return rc


def step_stamp(args, ctx, dev, env, brain):
    """Step 5: the dev's prompts, ☐ and 🔄, for its folder."""
    say('step 5/6 stamp the prompts of %s (☐ and 🔄: new SESSION and ENV lines, repo paths of the moved repos)' % dev)
    if not ctx.apply:
        diff = session_plan.stamp_diff(brain, args.module, args.root, dev, env)
        if diff is None:
            say('  the plan has errors or no section 7: run session-plan --check')
            return 1
        say('  would change %d line(s) of execute.md section 7%s' % (len([l for l in diff if l[:1] in '+-' and not l.startswith(('+++', '---'))]), ':' if diff else ''))
        for l in diff:
            say('    ' + l)
        return 0
    rc = session_plan.run_move(brain, args.module, args.root, dev, env, 'stamp', 'docs: stamp the prompts of session %s for its own folder' % dev)
    if rc:
        say('migrate %s: stopped at step 5 (exit %d); the row is written, run it again' % (dev, rc))
    return rc


def step_finish(ctx, env, state):
    say('step 6/6 report')
    if not ctx.apply:
        say('  plan only: add --apply to move it. Afterwards: open %s, close the old session, then --return-originals (separate approval).' % ctx.base)
        return 0
    step_report(ctx, env, state)
    return 0


def originals_of(root, plan):
    """([originals under the root], {symlink name: session folder it resolves into}): the planner's split of the root."""
    devs = [s['id'] for s in plan['sessions']]
    pl = plan.get('planner')
    repos = session_plan.clones_under(root, devs + ([pl['name']] if pl else []))
    links = {r: s for r in repos if os.path.islink(os.path.join(root, r))
             for s in [session_folder_of(root, r, devs + ([pl['name']] if pl else []))] if s}
    return [r for r in repos if r not in links], links


def return_original(dest, apply):
    """(line, skipped) for one original: back on its default branch, fast-forwarded. A clone on another branch moves only when clean and
    with every commit of the current branch on origin; branches, stashes and files are never deleted. The dry run fetches and compares the
    git-ignored files with the trees the apply would write, so both say the same."""
    if not os.path.isdir(gitdir(dest)):
        return 'skipped: not a clone', True
    if not gout(dest, 'config', '--get', 'remote.origin.url'):
        return 'skipped: no remote', True
    want, cur = default_branch(dest), gout(dest, 'symbolic-ref', '-q', '--short', 'HEAD')
    if want is None:
        return 'skipped: no default branch', True
    prefix = ''
    if cur != want:
        why = original_problems(dest, strict=False)
        if why:
            return 'skipped: on %s, not switched: %s' % (cur or 'a detached HEAD', '; '.join(why)), True
        rc, err = fetch_origin(dest, True)
        if rc:
            return 'skipped: fetch failed: %s' % (err.strip().split('\n')[-1] or 'git error'), True
        local = git(dest, 'rev-parse', '--verify', '-q', 'refs/heads/' + want).returncode == 0
        base = gout(dest, 'rev-parse', '--verify', '-q', ('refs/heads/' if local else 'refs/remotes/origin/') + want + '^{commit}')
        tip = gout(dest, 'rev-parse', '--verify', '-q', '%s@{u}^{commit}' % want) if local else ''
        trees = [base]
        if tip and git(dest, 'merge-base', '--is-ancestor', base, tip).returncode == 0:
            trees.append(tip)  # the fast-forward after the switch writes this tree too
        clash = ignored_clash(dest, *trees, name=want)
        if clash:
            return 'skipped: on %s, not switched: %s' % (cur or 'a detached HEAD', clash), True
        for l in gout(dest, 'worktree', 'list', '--porcelain').split('\n\n')[1:]:  # a branch another worktree holds cannot be switched to
            wt = dict(x.split(' ', 1) for x in l.split('\n') if ' ' in x)
            if wt.get('branch') == 'refs/heads/' + want:
                return 'skipped: on %s, not switched: branch %s is checked out in the linked worktree %s' % (cur or 'a detached HEAD', want, wt.get('worktree')), True
        if not apply:
            return 'would switch from %s to %s and fast-forward it' % (cur or 'a detached HEAD', want), False
        sw = git(dest, 'switch', '-q', '--no-recurse-submodules', *no_overwrite('switch'), want)
        if sw.returncode:
            return 'skipped: git switch %s failed: %s' % (want, sw.stderr.strip().split('\n')[-1] or 'git error'), True
        prefix = 'switched from %s to %s; ' % (cur or 'a detached HEAD', want)
    line, failed = refresh_repo(dest, original=True, apply=apply)
    stays = other_branches(dest) + ['a stash (%d)' % stashes(dest)] * bool(stashes(dest))
    return prefix + line + (' · stays in the original: ' + '; '.join(stays) if stays else ''), failed or line.startswith('skipped')


def run_return_originals(args, plan, workspace, brain, root):
    """--return-originals: refused in a legacy plan and while a 🔄 wave is stamped at the project root (an original is still in use)."""
    if session_plan.is_legacy(workspace.values()):
        say('error: the plan still has a dev on Workspace main (%s): move it with --migrate first; the originals are its working folders'
            % ', '.join(s for s, w in workspace.items() if w == 'main'))
        return 1
    started = sorted(session_plan.waves_at_root(brain, args.module, plan))
    if started:
        say('error: wave(s) %s in progress are still stamped at the project root (they work in the originals): finish or move them first'
            % ', '.join(started))
        return 1
    if not os.path.isdir(root):
        say('error: projects folder not found: %s' % root)
        return 1
    originals, links = originals_of(root, plan)
    say('return originals under %s%s' % (root, '' if args.apply else ' (plan only: add --apply)'))
    bad = 0
    for r in originals:
        try:
            line, skipped = return_original(os.path.join(root, r), args.apply)
        except Exception as exc:  # noqa: BLE001 - one original never stops the others
            line, skipped = 'failed: %s' % exc.__class__.__name__, True
        say('%s: %s' % (r, line))
        bad |= int(skipped)
    for r in sorted(links):
        say('%s: skipped: a symlink into the session folder %s, not an original' % (r, links[r]))
    if bad:
        say('return-originals: some originals were skipped (see above); nothing was deleted')
    return bad


def session_folder_of(root, name, sessions):
    """The folder a symlink under the root resolves into when that folder is not an original: a session folder of the plan, or any other
    direct child folder of the root that is no clone itself (a stale or foreign session folder). Else None: an original."""
    top, real = os.path.realpath(root), os.path.realpath(os.path.join(root, name))
    for n in sessions:
        f = os.path.realpath(os.path.join(root, folder_on_disk(root, n) or n))
        if real.casefold().startswith((f + os.sep).casefold()):
            return os.path.basename(f)
    rel = os.path.relpath(real, top).split(os.sep)
    if rel[0] != '..' and len(rel) > 1 and not os.path.exists(os.path.join(top, rel[0], '.git')):
        return rel[0]
    return None


def run_planner(args, plan, pl, brain, root):
    if not os.path.isdir(root):
        print('error: projects folder not found: %s' % root)
        return 1
    devs = [s['id'] for s in plan['sessions']]
    repos = session_plan.clones_under(root, devs + [pl['name']])
    ctx = Ctx(args.apply, root, pl['name'], repos, brain)
    # session_plan spells the planner's paths as the table does; the folder is used as the disk spells it
    named = os.path.join(root, pl['name'])
    ctx.planner, ctx.module = True, args.module
    ctx.pbrain, ctx.pbrain_repo = (os.path.normpath(os.path.join(ctx.base, os.path.relpath(os.path.expanduser(pl[k]), named)))
                                   for k in ('brain', 'brain_repo'))
    top = gout(brain, 'rev-parse', '--show-toplevel')
    ctx.brain_top = os.path.realpath(top) if top else brain
    ctx.exec_path = os.path.join(session_plan.module_dir(brain, args.module), 'execute.md')
    ctx.memory_from, ctx.project_root = args.memory_from, os.path.expanduser(plan['project_root'])
    if pl.get('folder'):  # the session model: only the brain clone lives in the folder; the originals are read and fast-forwarded
        ctx.originals, ctx.links = originals_of(root, plan)
        ctx.nm, ctx.repos = True, []
    elif not repos:
        print('error: no git clones under %s: nothing for the planner to clone' % root)
        return 1
    rc = {'create': do_create, 'status': do_status, 'remove': do_remove, 'repair': do_repair, 'refresh': do_refresh}[args.mode](ctx)
    return rc or int(ctx.failed)


# ---------------------------------------------------------------- rename to lowercase (0.31.1)
def lower_cells(lines, name):
    """Lines edited in place: the cell of every table's Session column that is `name` in another case."""
    col = None
    for i, ln in enumerate(lines):
        if not ln.lstrip().startswith('|'):
            col = None
            continue
        cs = session_plan.sd.cells(ln)
        if col is None:  # the header row of a table
            k = session_plan.sd.col(session_plan.norm_header(cs), r'(?:session|sesion)')
            col = -1 if k is None else k
        elif 0 <= col < len(cs) and same_name(session_plan.cell(cs[col]), name):
            p = session_plan.pipes(ln)  # the pipes that separate cells: one inside a code span is text
            a, b = p[col] + 1, p[col + 1] if len(p) > col + 1 else len(ln)
            lines[i] = ln[:a] + re.sub(re.escape(name), name, ln[a:b], flags=re.I) + ln[b:]


def lower_doc(text, name, root, wave):
    """A plan document with the lowercase `name` in its Session cells, SESSION lines, `--session` arguments and `<root>/<name>` paths
    (absolute, ~ and relative forms; the ENV line is one). A PLAN line that carried the fp of its wave's prompt gets the new fp; one
    that was already out of date stays so. Nothing else changes, whatever the wave's status."""
    lines = text.split('\n')
    crs = ['\r' if l.endswith('\r') else '' for l in lines]  # each line keeps its own ending: a mixed file stays mixed
    lines = [l[:-len(cr)] if cr else l for l, cr in zip(lines, crs)]
    start = session_plan.s7_start(lines)
    spans = [] if start is None else session_plan.pending_fences(lines, start, wave)[0]

    def fps():
        return {w: session_plan.fence_fp([lines[o + 1:c] for o, c, x in spans if x == w]) for _, _, w in spans}
    before = fps()
    ab = os.path.abspath(root)
    forms = sorted({ab, session_plan.tilde(ab), os.path.basename(ab)} - {''}, key=len, reverse=True)
    end = r'(?![A-Za-z0-9_-]|\.[A-Za-z0-9])'
    rxs = [re.compile(r'((?<![\w.~/:-])(?:%s)/)%s%s' % ('|'.join(map(re.escape, forms)), re.escape(name), end), re.I),
           re.compile(r'(^SESSION: )%s(?= )' % re.escape(name), re.I),
           re.compile(r'(--session[ =])%s%s' % (re.escape(name), end), re.I)]
    lower_cells(lines, name)
    for i in range(len(lines)):
        for rx in rxs:
            lines[i] = rx.sub(lambda m: m.group(1) + name, lines[i])
    after = fps()
    for o, c, w in spans:
        for k in range(o + 1, c):
            m = session_plan.PLAN_LINE.match(lines[k])
            if m and m.group(2) == before[w]:
                lines[k] = 'PLAN: %s · %s' % (m.group(1), after[w])
    return '\n'.join(l + cr for l, cr in zip(lines, crs))


def lower_readme(text, name):
    return re.sub(r'(?mi)^(\|\s*projects/)%s(?=/\s*\|)' % re.escape(name), lambda m: m.group(1) + name, text)


NOT_UTF8 = '%s is not UTF-8: convert it (and git add it if it is staged) first'


def rename_edits(brain, module, root, name, wave):
    """({path relative to the brain: edit(text) -> text}, {path: (working text, HEAD text or None)}, [paths not UTF-8]) of the documents
    that exist."""
    base = session_plan.module_dir(brain, module)
    top = brain_lock.repo_paths(brain)[0]
    texts, bad = {}, []
    for d, n in [(base, x) for x in ('task.md', 'execute.md') + session_plan.TIMEFRAMES + (os.path.join('qa', 'plan-audit.md'),)] \
            + [(brain, 'README.md')]:
        path = os.path.join(d, n)
        if os.path.isfile(path):
            tracked = os.path.relpath(os.path.realpath(path), os.path.realpath(top))
            blob = brain_lock.head_blob(top, tracked)
            staged = subprocess.run(['git', '-C', top, 'cat-file', 'blob', ':' + tracked], capture_output=True, env=brain_lock.GIT_ENV)
            rel = os.path.relpath(path, brain)
            try:  # all three are written back: a byte read as U+FFFD would damage the file
                with open(path, 'rb') as fh:
                    fh.read().decode('utf-8')
                if blob:
                    blob[2].decode('utf-8')
                if not staged.returncode:  # not in the index: nothing to read
                    staged.stdout.decode('utf-8')
            except UnicodeDecodeError:
                bad.append(rel)
            texts[rel] = (session_plan.read_keep(path), blob[2].decode('utf-8', 'replace') if blob else None)
    audit = session_plan.plan_audit
    seal_path, seals = os.path.relpath(os.path.join(base, 'qa', 'plan-audit.md'), brain), {}
    exe = texts.get(os.path.relpath(os.path.join(base, 'execute.md'), brain), ('', None))
    for text in (t.replace('\r\n', '\n') for t in exe if t and audit):
        new = lower_doc(text, name, root, wave)
        for w in audit.wave_map(base)[0]:
            old, now = (audit.digest(audit.wave_blocks(t, w)) for t in (text, new))
            if old != now:
                seals[(w, old)] = now

    def reseal(text):
        """A seal row that was current for the old text is current for the new one: the name is the only change to the wave."""
        a, b = text.find(audit.START), text.find(audit.END)
        if a < 0 or b < a:
            return text
        rows = text[a:b].split('\n')
        for i, line in enumerate(rows):
            m = audit.ROW.match(line.strip())
            if m and (m.group(1), m.group(3)) in seals:
                head, _, tail = line.rpartition(m.group(3))
                rows[i] = head + seals[(m.group(1), m.group(3))] + tail
        return text[:a] + '\n'.join(rows) + text[b:]

    def edit_of(rel):
        if rel == 'README.md':
            return lambda t: lower_readme(t, name)
        if rel == seal_path:
            return reseal if audit else lambda t: t
        return lambda t: lower_doc(t, name, root, wave)
    return {rel: edit_of(rel) for rel in texts}, texts, bad


def rename_pending(brain, message):
    """True when the rename commit of an interrupted run is still unpushed."""
    return brain_lock.upstream(brain) is not None and message in gout(brain, 'log', '--format=%s', '@{u}..HEAD').split('\n')


def rename_brain(brain, module, root, name, message):
    """The brain edit of --rename-lower, written the way run_move writes it: under the brain lock, sync, edit the working copy, commit
    HEAD's text plus the edit (an uncommitted draft stays out of the commit), push. 0 or the brain-lock exit code."""
    def cycle(last):
        rc = brain_lock.do_sync(brain)
        if rc:
            return rc
        plan, _ = session_plan.build(brain, module, root)
        edits, texts, bad = rename_edits(brain, module, os.path.expanduser(plan['root']), name, {w['id']: w for w in plan['waves']})
        if bad:  # it arrived with this sync: stop before anything is written
            print('error: rename-lower: ' + NOT_UTF8 % bad[0])
            return 1
        written = {}
        for rel, (working, _head) in texts.items():
            new = edits[rel](working)
            if new != working:
                with open(os.path.join(brain, rel), 'w', encoding='utf-8', newline='') as fh:
                    fh.write(new)
                written[rel] = (working, new)
        tracked = [rel for rel, (_w, head) in texts.items() if head is not None]
        if not tracked:
            return 0
        head = brain_lock.rev(brain, 'HEAD')
        rc = brain_lock.do_commit(brain, ['-m', message], brain_lock.upstream(brain) is not None, tracked,
                                  edit=lambda path, text: edits[path](text))
        if rc and brain_lock.rev(brain, 'HEAD') == head:  # nothing committed: the working copies go back to what they were
            for rel, (old, new) in written.items():
                if session_plan.read_keep(os.path.join(brain, rel)) == new:
                    with open(os.path.join(brain, rel), 'w', encoding='utf-8', newline='') as fh:
                        fh.write(old)
            if rc == brain_lock.EXIT_CONFLICT and not last:
                return session_plan.RETRY
        return rc

    def go():
        rc = cycle(False)
        return cycle(True) if rc is session_plan.RETRY else rc
    return session_plan.locked(brain, 'renaming a lane', go)


def lane_files_stale(ctx):
    """True when the env files or the registry entry of a lane whose folder has its final name differ from what --repair writes."""
    vals = env_values(ctx)
    if vals is None:
        return False
    for n, text in env_texts(ctx, vals).items():
        path = os.path.join(ctx.base, n)
        if not os.path.isfile(path) or session_plan.read(path) != text:
            return True
    return bool(registry_status(ctx))


def run_rename(args, plan, workspace, brain, root):
    """--rename-lower: folder, then brain documents, then the lane's local files through --repair. Every step is a no-op once done."""
    def refuse(why):
        print('error: rename-lower: %s' % why)
        return 1
    hf, pl = plan.get('hotfix'), plan.get('planner')
    rows = plan['sessions'] + ([hf] if hf else [])
    planner = bool(pl and same_name(pl['name'], args.session))
    ses = next((s for s in rows if same_name(s['id'], args.session)), None)
    if ses is None and not planner:
        return refuse('unknown session %s (known: %s)' % (args.session, ', '.join([s['id'] for s in rows] + ([pl['name']] if pl else []))))
    name = pl['name'] if planner else ses['id']
    target = name.lower()
    # a dev on Workspace main, or a session without repos, has no lane folder: only the brain names it
    folder_lane = planner or (workspace.get(name) != 'main' and bool(ses['repos']))
    tmp = '.%s.rename-lower-tmp' % target
    entries = os.listdir(root) if folder_lane and os.path.isdir(root) else []
    found = sorted(e for e in entries if same_name(e, target))
    if len(found) > 1:
        return refuse('%s holds %s: they differ by case only; move one away first' % (root, ' and '.join(found)))
    half = tmp in entries
    if half and found:
        return refuse('%s holds both %s and the leftover %s: move one away first' % (root, found[0], tmp))
    old = tmp if half else (found[0] if found else None)
    if old:
        path = os.path.join(root, old)
        if os.path.islink(path) or not os.path.isdir(path) or os.path.lexists(gitdir(path)):
            return refuse('%s is not a session folder (a link, a file or a git clone): the original repos are never renamed' % path)
        inside = os.path.realpath(path).casefold()
        for label, p in (('the current directory', os.getcwd()), ('--brain', brain)):
            # the folders above the path as typed too: <lane>/<repo>/ai-brain links out of the lane
            ups = [os.path.abspath(p), os.path.realpath(p)]
            for u in ups:
                if os.path.dirname(u) != u:
                    ups.append(os.path.dirname(u))
            if any(os.path.realpath(u).casefold() == inside for u in ups):
                return refuse('%s is inside %s: close the lane\'s Claude session and run this from the project root, with the shared '
                              'brain' % (label, path))
    message = 'docs: rename session %s to lowercase' % target
    def documents(plan):
        """(the brain documents the rename changes, the ones it cannot read as UTF-8)"""
        edits, texts, bad = rename_edits(brain, args.module, root, target, {w['id']: w for w in plan['waves']})
        return [rel for rel, pair in texts.items() if any(t is not None and edits[rel](t) != t for t in pair)], bad
    docs, bad = documents(plan)
    if bad:
        return refuse(NOT_UTF8 % bad[0])
    move = old is not None and old != target
    stale = False
    if old == target and not planner and not docs:
        stale = lane_files_stale(session_ctx(args, plan, ses, brain, root, apply=False))
    push = rename_pending(brain, message)
    if not (move or docs or stale or push):
        say('rename-lower: nothing to rename (%s is lowercase and nothing is stale)' % target)
        return 0
    say('rename-lower: %s -> %s%s' % (old if move and not half else name, target, '' if args.apply else ' (plan only: add --apply)'))
    say('  run it from the project root with the lane\'s Claude session closed')
    if args.apply and brain_lock.upstream(brain) is not None:  # before anything moves: a brain that cannot sync stops here
        def sync():
            return brain_lock.do_sync(brain)
        rc = session_plan.locked(brain, 'syncing', sync)
        if rc:
            say('error: rename-lower: the brain is not in sync with its upstream (see above): nothing was renamed')
            return rc
        up = brain_lock.upstream(brain)[2]
        if not brain_lock.is_ancestor(brain, up, 'HEAD'):  # the sync returns 0 when a draft keeps the tree behind
            behind = brain_lock.dirty_paths(brain) & set(gout(brain, 'diff', '--name-only', 'HEAD', up).split('\n'))
            return refuse('the brain is behind its upstream: commit or drop the draft %sfirst; nothing was renamed'
                          % ('in %s ' % ', '.join(sorted(behind)) if behind else ''))
        fresh = session_plan.build(brain, args.module, args.root)[0]  # the sync may have changed the plan: read it again
        if fresh['errors']:
            return refuse('the plan has errors after the brain sync (run session-plan --check): %s; nothing was renamed'
                          % '; '.join(fresh['errors']))
        left = fresh['sessions'] + ([fresh['hotfix']] if fresh.get('hotfix') else [])
        left = [s['id'] for s in left] + ([fresh['planner']['name']] if fresh.get('planner') else [])
        if not any(same_name(n, name) for n in left):
            return refuse('the brain sync removed the row of %s: nothing was renamed' % name)
        docs, bad = documents(fresh)
        if bad:
            return refuse(NOT_UTF8 % bad[0])
    will = '' if args.apply else 'would '
    if move:
        say('  %srename folder %s -> %s%s' % (will, os.path.join(root, old), target, ' (finishing an interrupted run)' if half else ''))
        if args.apply:
            if not half:
                os.rename(os.path.join(root, old), os.path.join(root, tmp))
            os.rename(os.path.join(root, tmp), os.path.join(root, target))
    for rel in docs:
        say('  %supdate %s in the brain' % (will, rel))
    if docs or push:
        say('  %scommit and push the brain: %s' % (will, message))
        if args.apply:
            rc = rename_brain(brain, args.module, args.root, target, message)
            if rc:
                say('rename-lower: the brain was not updated or not pushed (exit %d): run the same command again' % rc)
                return rc
    rc = 0
    if not old:
        at_main = not planner and workspace.get(name) == 'main' and bool(ses['repos']) and os.path.isdir(root)
        kept = [e for e in os.listdir(root) if same_name(e, target) and e != target] if at_main else []
        if kept:  # an interrupted 0.31.0 --migrate: its folder is there, the row is not own yet
            say('  folder %s exists, but the row is still Workspace main: only the brain is renamed; finish --migrate, then run this '
                'command again for the folder' % os.path.join(root, kept[0]))
        else:
            say('  no lane folder %s: the folder, lane-local files and registry steps are skipped' % ('yet' if folder_lane else 'for this lane'))
    if old and not args.apply:
        say('  would run --repair on the lane: %s' % ('brain clone settings and roots' if planner else
                                                     'env files, settings%s' % (', hotfix lane registry' if ses is hf else '')))
    elif old:
        plan, workspace = session_plan.build(brain, args.module, args.root)
        if planner:
            rc = run_planner(argparse.Namespace(**dict(vars(args), mode='repair')), plan, plan['planner'], brain, root)
        else:
            ses = next(s for s in plan['sessions'] + ([plan['hotfix']] if plan.get('hotfix') else []) if s['id'] == target)
            ctx = session_ctx(args, plan, ses, brain, root)
            rc = do_repair(ctx) or int(ctx.failed)
        if rc:
            say('rename-lower: --repair of the lane failed: fix the line above and run the same command again')
            return rc
    say('rename-lower: %s%s' % ('done' if args.apply else 'nothing was written', '' if args.apply else '; add --apply'))
    say('next:')
    if old:
        say('  - open Claude Code in %s and accept the trust dialog once (older conversations stay listed under the old path)'
            % (os.path.expanduser(plan['project_root']) if planner and pl.get('folder') else os.path.join(root, target)))
    say('  - paste a fresh prompt (`status-digest --brain %s --prompt <wave>:<phase>`): a prompt copied before the rename is stale; '
        'claims are kept' % session_plan.tilde(brain))
    say('  - run `prompts-regen` if the published prompts page shows the old name; the planner\'s `--refresh` brings the change to its clone')
    return rc


def session_ctx(args, plan, ses, brain, root, apply=None):
    """The Ctx of a dev or hotfix session."""
    ctx = Ctx(args.apply if apply is None else apply, root, ses['id'], ses['repos'], brain, ses.get('env'), ses.get('preview'))
    ctx.memory_from, ctx.project_root = args.memory_from, os.path.expanduser(plan['project_root'])
    ctx.module = args.module
    ctx.hotfix = ses is plan.get('hotfix')
    if ctx.hotfix and args.mode != 'remove':
        ctx.lane = lane_env(ctx, brain, args.module)
    return ctx


def main(argv=None):
    ap = Parser(description='Create, inspect and remove the clone folder of a session.')
    ap.add_argument('--brain', required=True)
    ap.add_argument('--session')
    ap.add_argument('--module')
    ap.add_argument('--root')
    ap.add_argument('--memory-from', dest='memory_from')
    ap.add_argument('--apply', action='store_true')
    mode = ap.add_mutually_exclusive_group(required=True)
    for m in ('create', 'status', 'remove', 'repair', 'refresh', 'migrate', 'return-originals', 'rename-lower'):
        mode.add_argument('--' + m, dest='mode', action='store_const', const=m.replace('-', '_'),
                          help='rename one lane to lowercase (dry run; --apply writes)' if m == 'rename-lower' else None)
    args = ap.parse_args(argv)
    if not args.session and args.mode != 'return_originals':
        ap.error('the following arguments are required: --session')
    brain = os.path.abspath(os.path.expanduser(args.brain))
    if not os.path.isdir(brain):
        ap.error('brain dir not found: %s' % brain)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    plan, workspace = session_plan.build(brain, args.module, args.root)
    hf = plan.get('hotfix')  # the hotfix session: a code session outside plan['sessions'], its folder is a Dev's
    pl = plan.get('planner')
    if args.session:  # from here on the session is named as the Sessions table spells it
        names = [s['id'] for s in plan['sessions'] + ([hf] if hf else [])] + ([pl['name']] if pl else [])
        args.session = table_name(names, args.session) or args.session
    for s in plan['sessions'] + ([hf] if hf else []):
        if same_name(s['id'], args.session):
            for r in s['repos']:
                if session_plan.bare_name(r) is False:
                    print('error: session %s: Repos cell %s is not a bare folder name: refused, nothing created' % (args.session, r))
                    return 1
    if args.mode == 'rename_lower':
        twins = [s['id'] for s in plan['sessions'] + ([hf] if hf else [])] + ([pl['name']] if pl else [])
        twins = [n for n in twins if same_name(n, args.session)]
        if twins and not NEW_NAME.match(args.session.lower()):
            print('error: rename-lower: %s is not a `<project>-<name>` name in lowercase either: nothing to rename it to' % args.session.lower())
            return 1
        if len(twins) > 1:
            print('error: rename-lower: the Sessions table has %s: rows that differ by case only, delete one first' % ' and '.join(twins))
            return 1
    if plan['errors']:
        for e in plan['errors']:
            print('error: session-plan: ' + e)
        return 1
    if plan['implicit']:
        print('error: the plan is implicit (no Session column): there are no session workspaces')
        return 1
    root = os.path.expanduser(plan['root'])
    if args.mode == 'return_originals':
        return run_return_originals(args, plan, workspace, brain, root)
    if args.mode == 'rename_lower':
        return run_rename(args, plan, workspace, brain, root)
    if table_name([s['id'] for s in plan['sessions'] + ([hf] if hf else [])] + ([pl['name']] if pl else []), args.session):
        handle_name(brain, root, args.session, args.module)
    if pl and same_name(pl['name'], args.session):
        if args.mode == 'migrate':
            print('error: %s is the planner: it owns no clones to move (--migrate moves a dev)' % args.session)
            return 1
        return run_planner(args, plan, pl, brain, root)
    ses = next((s for s in plan['sessions'] + ([hf] if hf else []) if same_name(s['id'], args.session)), None)
    if ses is None:
        print('error: unknown session %s (known: %s)%s' % (args.session, ', '.join(s['id'] for s in plan['sessions'] + ([hf] if hf else [])),
                                                         '' if pl else '; no planner declared (### Sessions row with Workspace planner)'))
        return 1
    if args.mode == 'refresh':
        print('error: --refresh is for the planner; %s is a dev session: devs rebase per their REBASE line' % args.session)
        return 1
    if args.mode == 'migrate':
        if ses is hf:
            print('error: a hotfix session never worked in the originals: nothing to migrate')
            return 1
        return run_migrate(args, plan, ses, workspace, brain, root)
    if workspace.get(args.session) == 'main':
        print('session %s uses the main clones under %s: nothing to %s' % (
            args.session, root, {'status': 'report'}.get(args.mode, args.mode)))
        return 0
    if not ses['repos']:
        print('session %s has no clones under the root: no workspace' % args.session)
        return 0
    if not os.path.isdir(root):
        print('error: projects folder not found: %s' % root)
        return 1
    ctx = session_ctx(args, plan, ses, brain, root)
    rc = {'create': do_create, 'status': do_status, 'remove': do_remove, 'repair': do_repair}[args.mode](ctx)
    return rc or int(ctx.failed)


if __name__ == '__main__':
    sys.exit(main())
