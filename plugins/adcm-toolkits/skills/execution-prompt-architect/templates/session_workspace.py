#!/usr/bin/env python3
"""session-workspace - one folder of full clones per session (stdlib only).

Usage:
  session_workspace.py --brain DIR --session NAME (--create | --status | --remove | --repair) [--apply] [--module M] [--root DIR] [--memory-from DIR]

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
            starts: --memory-from DIR, else the project root (session_plan.project_root: the nearest folder that holds both the brain and the workspace root; when the common folder is the home directory or above it, or is the brain or the workspace root itself, the brain's parent). Target = that folder's own
            autoMemoryDirectory (its .claude/settings.local.json) else <config>/projects/<slug>/memory (config = $CLAUDE_CONFIG_DIR
            or ~/.claude; slug = the path with every non-alphanumeric character replaced by `-`). The target must be a folder with
            at least one file, else a warning and no key. An existing different root key is kept unless --memory-from is given.
            It never writes the key in a clone and REMOVES it from each clone's settings (that key only);
            upserts a row in the brain's README.md (Spanish `| projects/<S>/ | Workspace de sesión (<repos>) |
            por clone |` under a `| Carpeta |` table, English under a `| Folder |` table) and commits it with `brain-lock commit --push`. Idempotent.
  --status  branch, dirty, ahead/behind, hook, identity and symlink per repo (`legacy memory link (run --repair)` when a clone still
            carries the key) and one memory line for the session root.
  --repair  for a workspace that already exists (dry run by default, --apply writes): removes the key from each clone, links the
            memory at the session root, rewrites the env files that differ, prints the Trust line. Never clones, never touches
            the brain or its README. A missing session folder: error, run --create. Idempotent. Last line: `repair: N change(s)`
            or `repair: nothing to change`.
  --remove  refuses on anything dirty (git-ignored content never blocks; it is listed per repo and goes with the folder),
            commits not pushed, a branch with no upstream, or a top-level entry other than the session's repos, or anything in the session `.claude/` other than settings.local.json;
            otherwise deletes ONLY `<root>/<Session>/` (with its .session-env, SESSION-ENV.md and .claude/) and the README row
            (same brain-lock commit).
After the clones, --create writes `<root>/<Session>/.session-env` (SESSION_NAME, SESSION_DEV, SESSION_DEV_SHIFT,
SESSION_STACK_SHIFT, SESSION_PROJECT_ID, SESSION_PREVIEW, from the session's `env` in session_plan) and a short
SESSION-ENV.md beside it on how that dev starts an own stack; both sit outside every repo, are rewritten only when
they differ and are shown by --status. No environment row: a warning, no file. It never starts containers.
A session whose Workspace is `main` or that has no repos creates nothing. Claude Code only honours the memory setting
after the session folder is trusted once.
Exit codes: 0 ok · 1 error or refusal · 64 usage · 75 brain lock timeout.
"""
import argparse
import json
import os
import re
import shutil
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
    return errs, hard


def clone(ctx, main, dest):
    url = gout(main, 'config', '--get', 'remote.origin.url')

    def go():
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if url and git(main, 'clone', url, dest).returncode == 0:
            return
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        p = git(main, 'clone', main, dest)
        if p.returncode:
            raise RuntimeError('git clone failed')
        if url:
            git(dest, 'remote', 'set-url', 'origin', url)
            warn('origin URL not reachable, cloned locally and set origin to it: run `git fetch` in %s later' % dest)
    ctx.act('clone %s -> %s' % (url or main, dest), go)


def create_repo(ctx, repo):
    main, dest = os.path.join(ctx.root, repo), os.path.join(ctx.base, repo)
    say('%s:' % repo)
    if repo in ctx.errs:  # dry run only: --apply refuses before any repo is touched
        say('  would refuse: ' + ctx.errs[repo])
        if repo in ctx.hard:
            return 0
    exists = os.path.isdir(gitdir(dest))
    if os.path.lexists(dest) and not exists and (not os.path.isdir(dest) or os.listdir(dest)):
        say('error: %s exists and is not a clone' % dest)
        return 1
    if not exists:
        clone(ctx, main, dest)
        if not ctx.apply:
            say('  would copy identity and pre-push hook, link ai-brain, copy settings and .env* files, drop any memory key')
            return 0
    copy_git_setup(ctx, main, dest)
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
        ctx.act('copy %s' % SETTINGS, lambda: (copy_file(s_src, s_dst), exclude(dest, SETTINGS)))
    for n in untracked_env(main):
        if not os.path.lexists(os.path.join(dest, n)):
            ctx.act('copy %s' % n, lambda n=n: (copy_file(os.path.join(main, n), os.path.join(dest, n)), exclude(dest, n)))
        elif ctx.apply:
            exclude(dest, n)


def write_settings(ctx, path, data):
    """Write a settings file; an OS error is a warning naming the file (never its content) and a failed run."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(json.dumps(data, indent=2) + '\n')
    except OSError as exc:
        warn('cannot write %s: %s' % (path, exc.strerror or exc.__class__.__name__))
        ctx.failed = True


def strip_key(ctx, dest):
    """Remove autoMemoryDirectory (that key only) from a clone's settings; the file stays."""
    path = os.path.join(dest, SETTINGS)
    if os.path.islink(path):
        warn('%s is a symlink: left untouched' % path)
        return
    data, err = read_json(path)
    if err:
        warn('%s is not valid JSON: left untouched' % path)
    elif data and MEMORY_KEY in data:
        old = data[MEMORY_KEY]
        ctx.act('remove %s from %s (was %s)' % (MEMORY_KEY, os.path.join(os.path.basename(dest), SETTINGS), old),
                lambda: write_settings(ctx, path, {k: v for k, v in data.items() if k != MEMORY_KEY}))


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
    if ctx.apply:
        os.makedirs(ctx.base, exist_ok=True)
    link_root(ctx)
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
        sym = 'n/a' if tgt is None else ('ok' if os.path.islink(lnk) and os.path.isdir(lnk) else 'missing or broken')
        data, _ = read_json(os.path.join(dest, SETTINGS))
        legacy = ' · legacy memory link (run --repair)' if data and data.get(MEMORY_KEY) else ''
        say('%s: branch %s · %s · %s · hook %s · identity %s · symlink %s%s' % (
            r, gout(dest, 'rev-parse', '--abbrev-ref', 'HEAD') or '?',
            'dirty' if gout(dest, 'status', '--porcelain') else 'clean',
            ('ahead %s behind %s' % (ab[1], ab[0])) if len(ab) == 2 else 'no upstream',
            'ok' if main_hook(dest) else 'missing',
            'ok' if ident else 'differs', sym, legacy))
    data, _ = read_json(os.path.join(ctx.base, SETTINGS))
    tgt = (data or {}).get(MEMORY_KEY)
    say('memory: %s' % ('%s · %d file(s)' % (tgt, memory_files(tgt)) if tgt else 'not set'))
    say(env_status(ctx))
    return bad


# ---------------------------------------------------------------- repair
def do_repair(ctx):
    if not os.path.isdir(ctx.base):
        say('error: %s does not exist: run --create' % ctx.base)
        return 1
    say('session %s: repair %s%s' % (ctx.session, ctx.base, '' if ctx.apply else ' (plan only: add --apply)'))
    say('config dir: ' + config_dir())
    for r in ctx.repos:
        dest = os.path.join(ctx.base, r)
        if not os.path.isdir(gitdir(dest)):
            warn('%s: clone missing at %s, skipped' % (r, dest))
            continue
        strip_key(ctx, dest)
    link_root(ctx)
    write_env(ctx)
    say(trust_line(ctx))
    say('config dir used: ' + config_dir())
    say('repair: nothing to change' if not ctx.changes else
        'repair: %d change(s)%s' % (ctx.changes, '' if ctx.apply else ' pending (add --apply)'))
    return 0


# ---------------------------------------------------------------- remove
def ignored_entries(ctx, repo):
    """Git-ignored entries of a clone (git's collapsed paths, possibly nested) that --create did not make: they go with the folder."""
    main, dest = os.path.join(ctx.root, repo), os.path.join(ctx.base, repo)
    allowed = {'ai-brain', '.claude', SETTINGS} | set(untracked_env(main))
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
    for n in sorted(os.listdir(ctx.base)):
        if n not in ctx.repos and not (n in (ENV_FILE, ENV_DOC) and os.path.isfile(os.path.join(ctx.base, n))) \
                and not (n == '.claude' and os.path.isdir(os.path.join(ctx.base, n)) and not os.path.islink(os.path.join(ctx.base, n))):
            out.append('%s: not created by session-workspace' % n)
    for r in ctx.repos:
        main, dest = os.path.join(ctx.root, r), os.path.join(ctx.base, r)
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
        for r in ctx.repos:
            ign = ignored_entries(ctx, r) if os.path.isdir(gitdir(os.path.join(ctx.base, r))) else []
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


def main(argv=None):
    ap = Parser(description='Create, inspect and remove the clone folder of a session.')
    ap.add_argument('--brain', required=True)
    ap.add_argument('--session', required=True)
    ap.add_argument('--module')
    ap.add_argument('--root')
    ap.add_argument('--memory-from', dest='memory_from')
    ap.add_argument('--apply', action='store_true')
    mode = ap.add_mutually_exclusive_group(required=True)
    for m in ('create', 'status', 'remove', 'repair'):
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
    ses = next((s for s in plan['sessions'] if s['id'] == args.session), None)
    if ses is None:
        print('error: unknown session %s (known: %s)' % (args.session, ', '.join(s['id'] for s in plan['sessions'])))
        return 1
    root = os.path.expanduser(plan['root'])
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
