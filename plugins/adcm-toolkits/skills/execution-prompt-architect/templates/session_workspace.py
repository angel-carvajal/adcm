#!/usr/bin/env python3
"""session-workspace - one folder of full clones per session (stdlib only).

Usage:
  session_workspace.py --brain DIR --session NAME (--create | --status | --remove | --repair) [--apply] [--module M] [--root DIR] [--memory-from DIR]
  session_workspace.py --brain DIR --session PLANNER --refresh

Reads the lanes of the brain with session_plan (a sibling module) and manages `<root>/<Session>/<repo>/`, where
<root> is the container's `projects/` folder. The owner runs it himself (`!` in a session); it is NOT copied into the brain.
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
A session whose Workspace is `main` or that has no repos creates nothing. Claude Code only honours the memory setting
after the session folder is trusted once.
Exit codes: 0 ok · 1 error or refusal · 64 usage · 75 brain lock timeout.
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys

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
LS_REMOTE_TIMEOUT = 15  # seconds the one network question of --refresh may take
BRAIN_CLONE = 'ai-brain clone'  # the label of a planner's clone of the brain in plans and refusals


def trust_line(ctx):
    return ('Trust: open the session folder %s in Claude Code once and accept the trust dialog (sessions start there, '
            'not in a repo); the memory link takes effect only after that.' % ctx.base)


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
        self.base = os.path.join(root, session)
        self.changes, self.memory_from, self.project_root, self.failed = 0, None, None, False
        self.planner, self.pbrain = False, None  # planner: pbrain = the brain folder of its own clone of the brain's repo
        self.pbrain_repo, self.brain_top = None, brain  # the clone's git root, and the main brain's git root
        self.exec_path = None  # planner: the main brain's execute.md, whose Sessions row must be upstream

    @property
    def clones(self):
        """[(name, source main clone, destination)]: the repos, plus the brain clone of a planner."""
        out = [(r, os.path.join(self.root, r), os.path.join(self.base, r)) for r in self.repos]
        return out + ([(BRAIN_CLONE, self.brain_top, self.pbrain_repo)] if self.planner else [])

    def act(self, text, fn=None):
        self.changes += 1
        say('  %s%s' % ('' if self.apply else 'would ', text))
        if self.apply and fn:
            fn()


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
    return any(re.match(r'^\|\s*%s\s*\|.*\|\s*planner\s*\|' % re.escape(ctx.session), ln) for ln in (shown or '').split('\n'))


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
        ctx.act('%s %s in %s -> %s' % ('replace' if cur else 'set', MEMORY_KEY, os.path.join(ctx.session, SETTINGS),
                                       '%s -> %s' % (cur, val) if cur else val),
                lambda: write_settings(ctx, path, dict(data or {}, **{MEMORY_KEY: val})))


def readme_row(session, repos, es=True):
    return ('| projects/%s/ | Workspace de sesión (%s) | por clone |' if es else
            '| projects/%s/ | Session workspace (%s) | per clone |') % (session, ', '.join(repos))


def upsert_row(text, session, repos):
    """Text with the row replaced or added under the container table; None when there is no such table.
    The row's language follows the header (Carpeta: Spanish, Folder: English)."""
    lines = text.split('\n')
    prefix = '| projects/%s/ |' % session
    hdr = next(((i, m.group(1)) for i, m in ((i, re.match(r'^\|\s*(Folder|Carpeta)\s*\|', l)) for i, l in enumerate(lines)) if m), None)
    row = readme_row(session, repos, bool(hdr) and hdr[1] == 'Carpeta')
    for i, l in enumerate(lines):
        if l.startswith(prefix):
            lines[i] = row
            return '\n'.join(lines)
    if hdr:
        j = hdr[0] + 1
        while j < len(lines) and lines[j].startswith('|'):
            j += 1
        lines.insert(j, row)
        return '\n'.join(lines)
    return None


def drop_row(text, session):
    prefix = '| projects/%s/ |' % session
    return '\n'.join(l for l in text.split('\n') if not l.startswith(prefix))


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
    return vals


def env_texts(ctx, vals):
    """{file name: content} of .session-env and SESSION-ENV.md."""
    v = dict(vals)
    env = ('# Written by session-workspace for session %s; not versioned, rewritten by --create or --repair.\n' % ctx.session
           + ''.join('%s=%s\n' % kv for kv in vals))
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
        '| SESSION_PREVIEW | %s |' % (v['SESSION_PREVIEW'] or '—'), '',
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
        ctx.act('write %s' % os.path.join(ctx.session, name), go)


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


def do_create(ctx):
    ctx.errs, ctx.hard = preflight(ctx)
    if ctx.errs and ctx.apply:
        for e in ctx.errs.values():
            say('error: ' + e)
        return 1
    say('session %s: %d repo(s) -> %s%s' % (ctx.session, len(ctx.repos), ctx.base, '' if ctx.apply else ' (plan only: add --apply)'))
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
    link_root(ctx)
    if not ctx.planner:
        write_env(ctx)
    rc = commit_readme(ctx, lambda t: upsert_row(t, ctx.session, ctx.repos),
                       'docs: workspace row for session %s' % ctx.session) or int(ctx.unprotected)
    say(trust_line(ctx))
    say('config dir used: ' + config_dir())
    return rc or int(bool(ctx.errs))


# ---------------------------------------------------------------- status
def do_status(ctx):
    say('session %s -> %s · config dir %s' % (ctx.session, ctx.base, config_dir()))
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
    data, _ = read_json(os.path.join(ctx.base, SETTINGS))
    tgt = (data or {}).get(MEMORY_KEY)
    say('memory: %s' % ('%s · %d file(s)' % (tgt, memory_files(tgt)) if tgt else 'not set'))
    if not ctx.planner:
        say(env_status(ctx))
    return bad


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
    for r in ctx.repos:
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
    link_root(ctx)
    if not ctx.planner:
        write_env(ctx)
    say(trust_line(ctx))
    say('config dir used: ' + config_dir())
    say('repair: nothing to change' if not ctx.changes else
        'repair: %d change(s)%s' % (ctx.changes, '' if ctx.apply else ' pending (add --apply)'))
    return 0


# ---------------------------------------------------------------- remove
def ignored_entries(ctx, repo, dest):
    """Git-ignored entries of a clone (git's collapsed paths, possibly nested) that --create did not make: they go with the folder."""
    main = os.path.join(ctx.root, repo)
    allowed = {'ai-brain', '.claude', SETTINGS} | (set() if ctx.planner else set(untracked_env(main)))
    return [p.rstrip('/') for p in (l[3:].strip('"') for l in gout(dest, 'status', '--porcelain', '--ignored').split('\n')
                                    if l.startswith('!!')) if p.rstrip('/') not in allowed]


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
        for l in git(dest, 'status', '--porcelain').stdout.split('\n'):  # raw: the first line keeps its leading space
            if l.strip():
                out.append('%s: uncommitted change: %s' % (r, l[3:].strip('"')))
        n = int(gout(dest, 'rev-list', '--count', 'HEAD', '--branches', '--not', '--remotes') or 0)
        if n:
            out.append('%s: %d commits are on no remote' % (r, n))
        n = len([l for l in gout(dest, 'stash', 'list').split('\n') if l])
        if n:
            out.append('%s: %d stashes' % (r, n))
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
    if os.path.lexists(ctx.base):
        bad = refusals(ctx)
        if bad:
            for b in bad:
                say('refused: ' + b)
            return 1
        for r, _main, dest in ctx.clones:
            ign = ignored_entries(ctx, r, dest) if os.path.isdir(gitdir(dest)) else []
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
    return commit_readme(ctx, lambda t: drop_row(t, ctx.session), 'docs: drop workspace row for session %s' % ctx.session)


# ---------------------------------------------------------------- refresh
def default_branch(dest):
    h = gout(dest, 'symbolic-ref', '-q', '--short', 'refs/remotes/origin/HEAD')
    if h:
        return h.split('/', 1)[-1]
    asked = ''
    try:  # no answer within the time (or any failure) falls back to the local guess
        p = subprocess.Popen(['git', '-C', dest, 'ls-remote', '--symref', 'origin', 'HEAD'], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, env=brain_lock.GIT_ENV, start_new_session=True)  # own group: the transport helper dies with git
        try:
            out, _ = p.communicate(timeout=LS_REMOTE_TIMEOUT)
            asked = out.strip() if p.returncode == 0 else ''
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
            p.communicate()
    except OSError:
        pass
    ref = next((l.split()[1] for l in asked.split('\n') if l.startswith('ref:')), '')
    if ref.startswith('refs/heads/'):  # read-only: asks the remote, writes no ref
        return ref[len('refs/heads/'):]
    return next((b for b in ('main', 'master') if git(dest, 'rev-parse', '--verify', '-q', 'refs/heads/' + b).returncode == 0), None)


def refresh_repo(dest):
    """(line, failed) for one code clone: pull --ff-only when clean, on its default branch and not diverged."""
    if not os.path.isdir(gitdir(dest)):
        return 'missing (run --create --apply)', True
    if gout(dest, 'status', '--porcelain'):
        return 'skipped: dirty', False
    cur, want = gout(dest, 'rev-parse', '--abbrev-ref', 'HEAD'), default_branch(dest)
    if cur != want:
        return 'skipped: on branch %s, not the default branch %s' % (cur, want or '?'), False
    fe = git(dest, 'fetch', '-q', 'origin')
    if fe.returncode:
        return 'fetch failed: %s' % (fe.stderr.strip().split('\n')[-1] or 'git error'), True
    ab = git(dest, 'rev-list', '--left-right', '--count', '@{u}...HEAD').stdout.split()
    if len(ab) != 2:
        return 'skipped: no upstream', False
    behind, ahead = int(ab[0]), int(ab[1])
    if behind and ahead:
        return 'skipped: diverged (ahead %d, behind %d)' % (ahead, behind), False
    if not behind:
        return 'up to date' + (' (ahead %d)' % ahead if ahead else ''), False
    p = git(dest, 'pull', '--ff-only', '-q')
    if p.returncode:
        return 'pull failed: %s' % (p.stderr.strip().split('\n')[-1] or 'git error'), True
    return 'pulled %d commit(s)' % behind, False


def do_refresh(ctx):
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
                        rc = brain_lock.do_sync(dest)
                except brain_lock.LockTimeout as exc:
                    print('session-workspace: ' + str(exc), file=sys.stderr)
                    return 75
                line, fail = ('synced' if rc == 0 else 'sync failed (exit %d)' % rc), rc != 0
        else:
            line, fail = refresh_repo(dest)
        say('%s: %s' % (r, line))
        bad |= int(fail)
    return bad


def run_planner(args, plan, pl, brain, root):
    if not os.path.isdir(root):
        print('error: projects folder not found: %s' % root)
        return 1
    devs = [s['id'] for s in plan['sessions']]
    repos = session_plan.clones_under(root, devs + [pl['name']])
    ctx = Ctx(args.apply, root, pl['name'], repos, brain)
    ctx.planner, ctx.pbrain, ctx.pbrain_repo = True, os.path.expanduser(pl['brain']), os.path.expanduser(pl['brain_repo'])
    top = gout(brain, 'rev-parse', '--show-toplevel')
    ctx.brain_top = os.path.realpath(top) if top else brain
    ctx.exec_path = os.path.join(session_plan.module_dir(brain, args.module), 'execute.md')
    ctx.memory_from, ctx.project_root = args.memory_from, os.path.expanduser(plan['project_root'])
    if not repos:
        print('error: no git clones under %s: nothing for the planner to clone' % root)
        return 1
    rc = {'create': do_create, 'status': do_status, 'remove': do_remove, 'repair': do_repair, 'refresh': do_refresh}[args.mode](ctx)
    return rc or int(ctx.failed)


def main(argv=None):
    ap = Parser(description='Create, inspect and remove the clone folder of a session.')
    ap.add_argument('--brain', required=True)
    ap.add_argument('--session', required=True)
    ap.add_argument('--module')
    ap.add_argument('--root')
    ap.add_argument('--memory-from', dest='memory_from')
    ap.add_argument('--apply', action='store_true')
    mode = ap.add_mutually_exclusive_group(required=True)
    for m in ('create', 'status', 'remove', 'repair', 'refresh'):
        mode.add_argument('--' + m, dest='mode', action='store_const', const=m)
    args = ap.parse_args(argv)
    brain = os.path.abspath(os.path.expanduser(args.brain))
    if not os.path.isdir(brain):
        ap.error('brain dir not found: %s' % brain)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    plan, workspace = session_plan.build(brain, args.module, args.root)
    for s in plan['sessions']:
        if s['id'] == args.session:
            for r in s['repos']:
                if session_plan.bare_name(r) is False:
                    print('error: session %s: Repos cell %s is not a bare folder name: refused, nothing created' % (args.session, r))
                    return 1
    if plan['errors']:
        for e in plan['errors']:
            print('error: session-plan: ' + e)
        return 1
    if plan['implicit']:
        print('error: the plan is implicit (no Session column): there are no session workspaces')
        return 1
    root = os.path.expanduser(plan['root'])
    pl = plan.get('planner')
    if pl and pl['name'] == args.session:
        return run_planner(args, plan, pl, brain, root)
    ses = next((s for s in plan['sessions'] if s['id'] == args.session), None)
    if ses is None:
        print('error: unknown session %s (known: %s)%s' % (args.session, ', '.join(s['id'] for s in plan['sessions']),
                                                         '' if pl else '; no planner declared (### Sessions row with Workspace planner)'))
        return 1
    if args.mode == 'refresh':
        print('error: --refresh is for the planner; %s is a dev session: devs rebase per their REBASE line' % args.session)
        return 1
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
    ctx = Ctx(args.apply, root, args.session, ses['repos'], brain, ses.get('env'), ses.get('preview'))
    ctx.memory_from, ctx.project_root = args.memory_from, os.path.expanduser(plan['project_root'])
    rc = {'create': do_create, 'status': do_status, 'remove': do_remove, 'repair': do_repair}[args.mode](ctx)
    return rc or int(ctx.failed)


if __name__ == '__main__':
    sys.exit(main())
