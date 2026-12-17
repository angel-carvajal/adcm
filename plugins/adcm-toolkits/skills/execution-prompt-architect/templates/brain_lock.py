#!/usr/bin/env python3
"""brain-lock - one advisory lock for every writer of a project brain (stdlib only).

The brain is a git repo shared by several sessions. Every writer (plan-audit --seal, docsync-apply --write,
session-plan --stamp, the doc-sync commit, the courier commit) takes the same flock on
`<git-common-dir>/adcm-brain.lock`, so two sessions never interleave an add/commit/push or a file rewrite.
Without `fcntl` (Windows) the lock degrades to a one-time warning and the work goes on.

Library: `with brain_lock.held(brain): ...`  (raises LockTimeout after `timeout` seconds, default 120);
  under it, `do_commit(brain, ['-m', msg], push, paths, verify=None, edit=None)` and `do_sync(brain)` (after `discard(brain, paths)`).
  With `edit(path, text) -> new text | None` (library only) the commit holds the HEAD text of each path plus that edit and nothing else
  (built in a temporary index, so the hooks run and see only it): another session's uncommitted hunk in the same file stays in the working
  tree byte for byte, and staged if it was staged; without `edit` the CLI `commit` and `--publish` commit the whole file.
CLI:
  brain_lock.py --brain DIR [--timeout 120] run -- CMD...   (exports ADCM_BRAIN_LOCK=<lock path>: a child that
                                                            takes the same lock does not wait for its parent)
  brain_lock.py --brain DIR [--timeout 120] commit (-m MSG | -F FILE) [--push [--verify CMD]] -- PATH...
  brain_lock.py --brain DIR [--timeout 120] sync [--discard -- PATH...]
`run` executes CMD (cwd = the current dir) inside the lock and exits with its status. `commit` does an
explicit-pathspec `git add` + `git commit` inside the lock; nothing to commit -> exit 0, but with --push a branch
ahead of its upstream (or with none, when a remote exists) is still pushed. With --push and an upstream it syncs:
fetch -> the unpushed commits are rebased onto the upstream in a temporary detached worktree (never in the shared
tree) -> --verify CMD (a shell command, cwd = that tree, env ADCM_BRAIN_SYNCED_TREE + ADCM_BRAIN_UPSTREAM) -> push
`<tip>:<branch>` (a rejected push re-syncs, 3 attempts) -> `reset --keep` the shared tree to the tip. Another
session's uncommitted file in the way of that reset leaves the tree behind with a `behind:` warning (exit 0; the
next call converges). Never a stash, a force-push or a merge commit; other sessions' edits are never carried.
`sync` does the same without a commit or a push; `--discard` first drops the uncommitted changes of the named
paths only. Re-entrancy trade-off: a process that inherits ADCM_BRAIN_LOCK for the same lock path skips the lock.
PATHs are relative to --brain and literal (no glob, no pathspec magic); the brain may be a folder of a bigger repo (one
repo, a folder per module): every index operation then runs at the repo root. A run killed mid-sync leaves its temporary
worktree behind; the next sync removes it. Exit codes: 0 ok · 1 error, offline or no upstream push (an own commit stays local)
· 3 conflict with the upstream (pre-call state restored, nothing pushed) · 4 --verify failed (same) · 64 usage
· 75 lock timeout.
"""
import argparse
import contextlib
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time

LOCK_NAME = 'adcm-brain.lock'
ENV_HELD = 'ADCM_BRAIN_LOCK'
ENV_SYNCED_TREE = 'ADCM_BRAIN_SYNCED_TREE'
ENV_UPSTREAM = 'ADCM_BRAIN_UPSTREAM'
DEFAULT_TIMEOUT = 120
MAX_ATTEMPTS = 3
EXIT_CONFLICT = 3
EXIT_VERIFY = 4
SYNC_PREFIX = 'brain-lock-sync-'  # + <pid>-: the temporary worktree of one run
GIT_ENV = {k: v for k, v in os.environ.items()  # no GIT_*_PATHSPECS: the brain's hooks run with stock pathspecs
           if k not in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR', 'GIT_LITERAL_PATHSPECS',
                        'GIT_ICASE_PATHSPECS', 'GIT_GLOB_PATHSPECS', 'GIT_NOGLOB_PATHSPECS')}
GIT_ENV.update(GIT_TERMINAL_PROMPT='0', LC_ALL='C')
_warned = [False]


class LockTimeout(Exception):
    pass


def lock_path(brain):
    """<git-common-dir>/adcm-brain.lock; outside a git repo, a file in the temp dir keyed by the brain path."""
    brain = os.path.abspath(os.path.expanduser(str(brain)))
    try:
        out = subprocess.run(['git', '-C', brain, 'rev-parse', '--git-common-dir'], capture_output=True, text=True,
                             env=GIT_ENV, timeout=10)
        common = out.stdout.strip()
        if out.returncode == 0 and common:
            return os.path.join(os.path.abspath(os.path.join(brain, common)), LOCK_NAME)
    except (OSError, subprocess.SubprocessError):
        pass
    key = hashlib.sha256(os.path.realpath(brain).encode('utf-8')).hexdigest()[:16]
    return os.path.join(tempfile.gettempdir(), 'adcm-brain-%s.lock' % key)


@contextlib.contextmanager
def held(brain, timeout=DEFAULT_TIMEOUT):
    try:
        import fcntl
    except ImportError:
        if not _warned[0]:
            _warned[0] = True
            print('brain-lock: fcntl not available, continuing without the lock', file=sys.stderr)
        yield
        return
    path = lock_path(brain)
    if os.environ.get(ENV_HELD) == path:  # a child of `run`: the parent already holds this lock
        yield
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'a+') as fh:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise LockTimeout('brain lock busy after %ss: %s' % (timeout, path))
                time.sleep(0.05)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def git(brain, *args):
    """git in `brain`, env GIT_ENV: every hook it runs sees the caller's pathspec rules, never GIT_LITERAL_PATHSPECS."""
    return subprocess.run(['git', '-C', brain] + list(args), capture_output=True, text=True, env=GIT_ENV)


def literal(paths):
    """Each path as a `:(literal)` pathspec: a PATH with `*`, `[` or a leading `:` names that one file."""
    return [':(literal)' + p for p in paths]


def repo_paths(brain, paths=()):
    """(repo root, the brain's folder from the root, `paths` from the root). The brain may be a folder of a bigger repo:
    every index and path operation runs at the root with root-relative paths; PATHs stay relative to the brain."""
    p = git(brain, 'rev-parse', '--show-toplevel')
    top = p.stdout.strip() if p.returncode == 0 and p.stdout.strip() else brain
    real_top = os.path.realpath(top)

    def rel(path):
        full = os.path.join(brain, path)
        return os.path.relpath(os.path.join(os.path.realpath(os.path.dirname(full)), os.path.basename(full)), real_top)
    return top, rel('.'), [rel(path) for path in paths]


def failed(step, proc):
    print('brain-lock: git %s failed: %s' % (step, proc.stderr.strip() or proc.stdout.strip()), file=sys.stderr)
    return 1


def unpushed(brain):
    """True when the branch is ahead of its upstream, or has none while HEAD is a branch and a remote exists
    (a previous push failed). No remote or a detached HEAD has nothing to push."""
    ahead = git(brain, 'rev-list', '--count', '@{u}..HEAD')
    if ahead.returncode == 0:
        return ahead.stdout.strip() not in ('', '0')
    on_branch = git(brain, 'symbolic-ref', '-q', 'HEAD').returncode == 0
    return on_branch and bool(git(brain, 'remote').stdout.strip())


def rev(brain, ref):
    p = git(brain, 'rev-parse', '-q', '--verify', ref + '^{commit}')
    return p.stdout.strip() if p.returncode == 0 else None


def is_ancestor(brain, a, b):
    return git(brain, 'merge-base', '--is-ancestor', a, b).returncode == 0


def upstream(brain):
    """(remote, 'refs/heads/<b>', '<remote>/<b>') of the checked-out branch, or None (no upstream, detached HEAD)."""
    branch = git(brain, 'symbolic-ref', '-q', '--short', 'HEAD').stdout.strip()
    short = git(brain, 'rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}')
    remote = git(brain, 'config', 'branch.%s.remote' % branch).stdout.strip() if branch else ''
    merge = git(brain, 'config', 'branch.%s.merge' % branch).stdout.strip() if branch else ''
    if not (branch and short.returncode == 0 and remote and remote != '.' and merge):
        return None
    return remote, merge, short.stdout.strip()


def status_entries(top, *paths):
    """[(XY, path, rename/copy source or None)] of `status --porcelain -z` at the repo root (all paths, or `paths`)."""
    fields = git(top, 'status', '--porcelain', '-z', '--untracked-files=all', *(['--'] + literal(paths) if paths else ())).stdout.split('\0')
    entries, i = [], 0
    while i < len(fields):
        entry, i = fields[i], i + 1
        if not entry:
            continue
        src = None
        if 'R' in entry[:2] or 'C' in entry[:2]:  # a rename or copy, in either column, carries its source as the next field
            src, i = fields[i], i + 1
        entries.append((entry[:2], entry[3:], src))
    return entries


def dirty_paths(brain):
    """Every path (from the repo root) with an uncommitted change in the shared tree: staged, unstaged or untracked."""
    paths = set()
    for _, path, src in status_entries(repo_paths(brain)[0]):
        paths.update(p for p in (path, src) if p)
    return paths


INTENT_TO_ADD = None  # the index_entries value of an intent-to-add path (`git add -N`): restored as one, never as an empty blob


def index_entries(top, paths):
    out = git(top, 'ls-files', '-s', '-z', '--', *literal(paths)).stdout
    saved = {e.split('\t', 1)[1]: e for e in out.split('\0') if '\t' in e}
    for xy, path, _ in status_entries(top, *paths):
        if path in saved and xy[0] == ' ' and xy[1] in 'AR':  # ` A` new, ` R` renamed in the working tree: intent-to-add
            saved[path] = INTENT_TO_ADD
    return saved


def set_index(top, saved, paths):
    """Put the index entries of `paths` back to `saved` (from index_entries); the working tree is not touched."""
    for path in set(index_entries(top, paths)) - set(saved):
        git(top, 'update-index', '--force-remove', '--', path)
    real = [e for e in saved.values() if e is not INTENT_TO_ADD]
    if real:
        subprocess.run(['git', '-C', top, 'update-index', '-z', '--index-info'], input='\0'.join(real) + '\0',
                       capture_output=True, text=True, env=GIT_ENV)
    ita = sorted(p for p, e in saved.items() if e is INTENT_TO_ADD)
    if ita:
        git(top, 'update-index', '--force-remove', '--', *ita)
        git(top, 'add', '-f', '-N', '--', *literal(ita))


def restore(top, base, own, saved_index, paths):
    """Undo the call's own commit: branch back to `base`, its paths' index entries as they were, the files untouched."""
    if not own or rev(top, 'HEAD') != own:
        return
    git(top, 'reset', '-q', '--soft', base)
    set_index(top, saved_index, paths)


def prune_leaked(top):
    """Remove the temporary worktrees a killed run left registered (their owner process is gone), then prune."""
    for line in git(top, 'worktree', 'list', '--porcelain').stdout.splitlines():
        path = line[len('worktree '):] if line.startswith('worktree ') else ''
        name = os.path.basename(path)
        if not name.startswith(SYNC_PREFIX):
            continue
        owner = name[len(SYNC_PREFIX):].split('-')[0]
        if owner.isdigit() and alive(int(owner)):  # a live run (a --verify that calls brain-lock again) keeps its tree
            continue
        if git(top, 'worktree', 'remove', '--force', path).returncode:
            shutil.rmtree(path, ignore_errors=True)
    git(top, 'worktree', 'prune')


def alive(pid):
    if os.name == 'nt':  # os.kill would terminate it there: keep the tree, `worktree prune` still drops a deleted one
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


class Synced(object):
    """A temporary detached worktree on top of `start`, removed on exit; the shared tree is never rebased."""

    def __init__(self, brain, start):
        self.brain, self.start, self.path = brain, start, None

    def __enter__(self):
        self.path = tempfile.mkdtemp(prefix='%s%d-' % (SYNC_PREFIX, os.getpid()))
        add = git(self.brain, 'worktree', 'add', '-q', '--detach', self.path, self.start)
        if add.returncode:
            os.rmdir(self.path)
            raise GitError('worktree add', add)
        return self

    def __exit__(self, *exc):
        git(self.path, 'rebase', '--abort')  # no rebase in progress -> a harmless error
        if git(self.brain, 'worktree', 'remove', '--force', self.path).returncode:
            shutil.rmtree(self.path, ignore_errors=True)
            git(self.brain, 'worktree', 'prune')


class GitError(Exception):
    def __init__(self, step, proc):
        Exception.__init__(self, step)
        self.step, self.proc = step, proc


class Conflict(Exception):
    def __init__(self, commit, files):
        Exception.__init__(self, commit)
        self.commit, self.files = commit, files


def replay(tree, onto):
    """Rebase the worktree's detached HEAD onto `onto` (linear, already-upstream patches dropped); the new tip."""
    rb = git(tree, '-c', 'rebase.autoStash=false', '-c', 'rebase.updateRefs=false', 'rebase', '-q', '--no-autosquash', onto)
    if rb.returncode:
        files = [f for f in git(tree, 'diff', '--name-only', '--diff-filter=U').stdout.splitlines() if f]
        if not files:
            raise GitError('rebase', rb)
        raise Conflict(rev(tree, 'REBASE_HEAD'), files)
    return rev(tree, 'HEAD')


def tip_for(brain, local, up, tree_needed, hold):
    """(tip, tree) for this attempt: `local` replayed onto `up` when both moved; a Synced tree when asked or needed."""
    if is_ancestor(brain, up, local):
        tip = local
    elif is_ancestor(brain, local, up):
        tip = up
    else:
        tip = None
    if tip and not tree_needed:
        return tip, None
    tree = hold.enter_context(Synced(brain, tip or local))
    return (tip or replay(tree.path, up)), tree


def run_verify(cmd, tree_path, up_name, brain):
    env = dict(os.environ, **{ENV_SYNCED_TREE: tree_path, ENV_UPSTREAM: up_name, ENV_HELD: lock_path(brain)})
    return subprocess.call(cmd, shell=True, cwd=tree_path, env=env)


def move_shared_tree(top, local, tip, up_name):
    """Bring the shared tree from `local` to `tip` with `reset --keep`; files another session left dirty block it -> warn."""
    if tip == local:
        return
    changed = set(f for f in git(top, 'diff', '--name-only', '-z', local, tip).stdout.split('\0') if f)
    dirty = dirty_paths(top)
    tracked = set(git(top, 'ls-files', '-z').stdout.split('\0'))
    ignored = set(p for p in changed - dirty - tracked if os.path.lexists(os.path.join(top, p)))  # reset would overwrite them
    for p in changed:  # an untracked file or symlink where the new tree needs a directory is replaced just the same
        parts = p.split('/')
        ignored |= set(q for q in ('/'.join(parts[:i]) for i in range(1, len(parts)))
                       if q not in tracked and (os.path.isfile(os.path.join(top, q)) or os.path.islink(os.path.join(top, q))))
    overlap = sorted((changed & dirty) | ignored)
    if not overlap:
        kept = sorted(dirty)
        staged = index_entries(top, kept) if kept else {}
        rk = git(top, 'reset', '-q', '--keep', tip)
        if rk.returncode == 0:
            if kept:
                set_index(top, staged, kept)  # reset --keep resets the index: another session's staged entries go back
            print('brain-lock: shared tree at %s (%s)' % (tip[:7], up_name))
            return
        overlap = sorted(changed & dirty_paths(top)) or [rk.stderr.strip()]
    print('brain-lock: behind: %s moved past the shared tree, kept at %s for uncommitted edits in: %s '
          '(the next brain-lock call converges once they are committed or dropped)' % (up_name, local[:7], ', '.join(overlap)),
          file=sys.stderr)


def do_sync(brain, push=False, verify=None, own=None, base=None, saved_index=None, paths=()):
    """fetch -> replay the unpushed commits onto the upstream in a temp worktree -> [verify] -> [push, retry on a race]
    -> reset --keep the shared tree. 0 ok · 1 error/offline (an own commit stays local) · EXIT_CONFLICT · EXIT_VERIFY.
    `paths` (do_commit's own, from the repo root) and `saved_index` are what a failed sync restores."""
    top = repo_paths(brain)[0]
    prune_leaked(top)
    up = upstream(top)
    if up is None:
        if push:
            ps = git(top, 'push')
            if ps.returncode:
                return failed('push', ps)
            print('brain-lock: pushed')
        else:
            print('brain-lock: no upstream: nothing to sync')
        return 0
    remote, merge, up_name = up
    fe = git(top, 'fetch', '-q', remote)
    if fe.returncode:
        failed('fetch', fe)
        if push:
            print('brain-lock: push failed: the commit stays local', file=sys.stderr)
        return 1
    local = rev(top, 'HEAD')
    for attempt in range(1, MAX_ATTEMPTS + 1):
        upsha = rev(top, up_name)
        try:
            with contextlib.ExitStack() as hold:
                tip, tree = tip_for(top, local, upsha, bool(verify), hold)
                if verify:
                    rc = run_verify(verify, tree.path, up_name, brain)
                    if rc:
                        restore(top, base, own, saved_index or {}, paths)
                        print('brain-lock: verify failed (exit %d): nothing pushed, pre-call state restored' % rc, file=sys.stderr)
                        return EXIT_VERIFY
                if not push or tip == upsha:
                    break
                ps = git(top, 'push', remote, '%s:%s' % (tip, merge))
                if ps.returncode == 0:
                    print('brain-lock: pushed')
                    break
                fe = git(top, 'fetch', '-q', remote)
                if fe.returncode or rev(top, up_name) == upsha or attempt == MAX_ATTEMPTS:
                    return failed('push', ps)
                print('brain-lock: push rejected, %s moved: retry %d of %d' % (up_name, attempt + 1, MAX_ATTEMPTS))
        except Conflict as exc:
            restore(top, base, own, saved_index or {}, paths)
            older = exc.commit and exc.commit != own
            print('brain-lock: conflict with %s in: %s. %s' % (up_name, ', '.join(exc.files),
                  ('it is in the older unpushed commit %s, left in place; nothing pushed%s' % (
                      exc.commit[:7], ', this call\'s commit undone' if own else '')) if older
                  else 'nothing pushed, pre-call state restored (own commit undone, the edits back in the working tree)'),
                  file=sys.stderr)
            return EXIT_CONFLICT
        except GitError as exc:
            return failed(exc.step, exc.proc)
    if not push and tip != upsha:
        print('brain-lock: %d unpushed commit(s) replayed on %s, not pushed' % (
            int(git(top, 'rev-list', '--count', '%s..%s' % (upsha, tip)).stdout.strip() or 0), up_name))
    move_shared_tree(top, local, tip, up_name)
    return 0


def discard(brain, paths):
    """Drop the uncommitted changes of the named paths only (back to HEAD; untracked files removed), printing each."""
    if not paths:  # an empty pathspec would match the whole tree
        return
    top, folder, named = repo_paths(brain, paths)
    listed = set(git(top, 'ls-files', '-z', '--others', '--cached', '--', *literal(named)).stdout.split('\0')) - {''}
    for path in sorted(dirty_paths(top) & listed):
        if git(top, 'cat-file', '-e', 'HEAD:' + path).returncode == 0:
            git(top, 'restore', '--source=HEAD', '--staged', '--worktree', '--', *literal([path]))
        else:
            git(top, 'rm', '-q', '--cached', '--ignore-unmatch', '--', *literal([path]))
            with contextlib.suppress(OSError):
                os.remove(os.path.join(top, path))
        print('brain-lock: discarded: ' + os.path.relpath(path, folder))


def kept_in_branch(top, base, own):
    """True when this call's commit (replayed, so matched by its message) is in base..HEAD: the replay drops one already upstream."""
    msg = git(top, 'log', '-1', '--format=%B', own).stdout.strip()
    span = base + '..HEAD' if base else 'HEAD'  # no base: the first commit of an empty repo
    return msg in [m.strip() for m in git(top, 'log', '-z', '--format=%B', span).stdout.split('\0')]


def head_blob(top, path):
    """(mode, sha, bytes) of `path` (from the repo root) at HEAD, or None when HEAD has no such file."""
    ls = subprocess.run(['git', '-C', top, 'ls-tree', '-z', 'HEAD', '--', path], capture_output=True, env=GIT_ENV)
    for entry in ls.stdout.split(b'\0'):
        meta, _, name = entry.partition(b'\t')
        fields = meta.split()
        if name.decode('utf-8', 'surrogateescape') == path and len(fields) == 3 and fields[1] == b'blob':
            data = subprocess.run(['git', '-C', top, 'cat-file', 'blob', fields[2].decode()], capture_output=True, env=GIT_ENV).stdout
            return fields[0].decode(), fields[2].decode(), data
    return None


def put_blob(top, data, env=None):
    p = subprocess.run(['git', '-C', top, 'hash-object', '-w', '--stdin'], input=data, capture_output=True, env=env or GIT_ENV)
    return p.stdout.decode().strip() if p.returncode == 0 else None


def edited(edit, path, data):
    """`edit(path, text)` on UTF-8 bytes: the new bytes, or None when it changes nothing (bytes in, bytes out: no newline translation)."""
    new = edit(path, data.decode('utf-8'))
    return None if new is None or new.encode('utf-8') == data else new.encode('utf-8')


def commit_edited(top, paths, named, message_args, edit):
    """The commit of `edit` applied to the HEAD text of each path and nothing else, built in a temporary index (`git commit` with
    GIT_INDEX_FILE, so the hooks run and see only that change). (0, None) nothing to change · (0, [(path, mode, old sha, new sha, original
    path)]) committed · (rc, None) a git step failed. The real index and the working tree are not touched."""
    changes = []
    for orig, path in zip(paths, named):
        blob = head_blob(top, path)
        if blob is None:
            print('brain-lock: %s is not in HEAD: nothing to edit' % orig, file=sys.stderr)
            return 1, None
        new = edited(edit, orig, blob[2])
        if new is not None:
            changes.append((path, blob[0], blob[1], new, orig))
    if not changes:
        return 0, None
    tmp = tempfile.mkdtemp(prefix='brain-lock-index-')
    try:
        env = dict(GIT_ENV, GIT_INDEX_FILE=os.path.join(tmp, 'index'))
        rt = subprocess.run(['git', '-C', top, 'read-tree', 'HEAD'], capture_output=True, text=True, env=env)
        if rt.returncode:
            return failed('read-tree', rt), None
        done = []
        for path, mode, old, new, orig in changes:
            sha = put_blob(top, new, env)
            ui = subprocess.run(['git', '-C', top, 'update-index', '--cacheinfo', '%s,%s,%s' % (mode, sha, path)], capture_output=True, text=True, env=env) \
                if sha else None
            if ui is None or ui.returncode:
                return failed('update-index', ui) if ui else 1, None
            done.append((path, mode, old, sha, orig))
        com = subprocess.run(['git', '-C', top, 'commit'] + list(message_args), capture_output=True, text=True, env=env)
        if com.returncode:
            return failed('commit', com), None
        return 0, done
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def fix_index(top, saved, done, edit):
    """After a commit_edited commit: the real index of each path follows HEAD. An entry equal to the old HEAD blob becomes the new one;
    a different one (another session's staged hunk) gets `edit` applied to its staged text; the hunk itself stays staged."""
    for path, _, old, new, orig in done:
        entry = saved.get(path)
        if not entry:  # not in the index, or intent-to-add: left as it is
            continue
        meta = entry.split('\t', 1)[0].split()
        if len(meta) != 3 or meta[2] != '0':
            continue
        mode, sha = meta[0], meta[1]
        if sha != old:
            staged = subprocess.run(['git', '-C', top, 'cat-file', 'blob', sha], capture_output=True, env=GIT_ENV).stdout
            fresh = edited(edit, orig, staged)
            sha = put_blob(top, fresh) if fresh is not None else None
        else:
            sha = new
        if sha:
            git(top, 'update-index', '--cacheinfo', '%s,%s,%s' % (mode, sha, path))


def do_commit(brain, message_args, push, paths, verify=None, edit=None):
    """0 ok (also nothing to commit) · 1 a git step failed or offline (the commit stays local) · EXIT_CONFLICT · EXIT_VERIFY.
    With `edit(path, text) -> new text | None` (path as given, relative to the brain) the commit holds only that edit applied to the HEAD
    text of each path: another session's uncommitted hunk in the same file is never committed, stays in the working tree byte for byte
    and, if staged, stays staged. Without `edit`: the whole current content of PATHS."""
    top, _, named = repo_paths(brain, paths)
    base, saved = rev(top, 'HEAD'), index_entries(top, named)
    own = None
    if edit is not None:
        rc, done = commit_edited(top, paths, named, message_args, edit)
        if rc:
            return rc
        if done is None:
            print('brain-lock: nothing to commit')
            if not (push and unpushed(top)):
                return 0
        else:
            own = rev(top, 'HEAD')
            fix_index(top, saved, done, edit)
            if not push:
                print('brain-lock: committed ' + ' '.join(paths))
    else:
        add = git(top, 'add', '--', *literal(named))
        if add.returncode:
            return failed('add', add)
        staged = git(top, 'diff', '--cached', '--quiet', '--', *literal(named))
        if staged.returncode == 0:
            print('brain-lock: nothing to commit')
            if not (push and unpushed(top)):
                return 0
        elif staged.returncode != 1:
            print('brain-lock: git diff failed: ' + staged.stderr.strip(), file=sys.stderr)
            return 1
        else:
            com = git(top, 'commit', *message_args, '--', *literal(named))
            if com.returncode:
                return failed('commit', com)
            own = rev(top, 'HEAD')
            if not push:
                print('brain-lock: committed ' + ' '.join(paths))
    if push:
        rc = do_sync(brain, True, verify, own, base, saved, named)
        if own and rc not in (EXIT_CONFLICT, EXIT_VERIFY) and kept_in_branch(top, base, own):  # exit 3 and 4 undid the commit: their refusal line says so
            print('brain-lock: committed ' + ' '.join(paths))
        return rc
    return 0


class Parser(argparse.ArgumentParser):
    def error(self, message):
        print('usage error: ' + message, file=sys.stderr)
        sys.exit(64)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    tail = []
    if '--' in argv:
        k = argv.index('--')
        argv, tail = argv[:k], argv[k + 1:]
    ap = Parser(description='Serialise the writers of a project brain.')
    ap.add_argument('--brain', required=True)
    ap.add_argument('--timeout', type=float, default=DEFAULT_TIMEOUT)
    ap.add_argument('cmd', choices=('run', 'commit', 'sync'))
    ap.add_argument('-m', dest='message')
    ap.add_argument('-F', dest='message_file')
    ap.add_argument('--push', action='store_true')
    ap.add_argument('--verify', metavar='CMD')
    ap.add_argument('--discard', action='store_true')
    args = ap.parse_args(argv)
    brain = os.path.abspath(os.path.expanduser(args.brain))
    if not os.path.isdir(brain):
        ap.error('brain dir not found: %s' % brain)
    if args.cmd == 'sync':
        if bool(args.discard) != bool(tail):
            ap.error('sync takes `-- PATH...` only with --discard, and --discard needs it')
    elif not tail:
        ap.error('%s needs `-- %s`' % (args.cmd, 'CMD...' if args.cmd == 'run' else 'PATH...'))
    if args.cmd == 'commit':
        if bool(args.message) == bool(args.message_file):
            ap.error('commit needs exactly one of -m MSG or -F FILE')
        if args.verify and not args.push:
            ap.error('--verify needs --push')
        margs = ['-m', args.message] if args.message else ['-F', os.path.abspath(args.message_file)]
    elif args.message or args.message_file or args.push or args.verify:
        ap.error('-m, -F, --push and --verify belong to commit')
    if args.discard and args.cmd != 'sync':
        ap.error('--discard belongs to sync')
    try:
        with held(brain, args.timeout):
            if args.cmd == 'run':
                try:
                    return subprocess.call(tail, env=dict(os.environ, **{ENV_HELD: lock_path(brain)}))
                except OSError as exc:
                    print('brain-lock: cannot run %s: %s' % (tail[0], exc), file=sys.stderr)
                    return 1
            if args.cmd == 'sync':
                discard(brain, tail)
                return do_sync(brain)
            return do_commit(brain, margs, args.push, tail, args.verify)
    except LockTimeout as exc:
        print('brain-lock: ' + str(exc), file=sys.stderr)
        return 75


if __name__ == '__main__':
    sys.exit(main())
