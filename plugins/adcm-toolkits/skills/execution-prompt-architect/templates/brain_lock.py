#!/usr/bin/env python3
"""brain-lock - one advisory lock for every writer of a project brain (stdlib only).

The brain is a git repo shared by several sessions. Every writer (plan-audit --seal, docsync-apply --write,
session-plan --stamp, the doc-sync commit, the courier commit) takes the same flock on
`<git-common-dir>/adcm-brain.lock`, so two sessions never interleave an add/commit/push or a file rewrite.
Without `fcntl` (Windows) the lock degrades to a one-time warning and the work goes on.

Library: `with brain_lock.held(brain): ...`  (raises LockTimeout after `timeout` seconds, default 120)
CLI:
  brain_lock.py --brain DIR [--timeout 120] run -- CMD...   (exports ADCM_BRAIN_LOCK=<lock path>: a child that
                                                            takes the same lock does not wait for its parent)
  brain_lock.py --brain DIR [--timeout 120] commit (-m MSG | -F FILE) [--push] -- PATH...
`run` executes CMD (cwd = the current dir) inside the lock and exits with its status. `commit` does an
explicit-pathspec `git add` + `git commit` (+ `git push`) inside the lock; nothing to commit -> exit 0, but
with --push a branch ahead of its upstream (or with none, when a remote exists) is still pushed.
Re-entrancy trade-off: a process that inherits ADCM_BRAIN_LOCK for the same lock path skips the lock.
PATHs are relative to --brain. Exit codes: 0 ok · 1 error · 64 usage · 75 lock timeout.
"""
import argparse
import contextlib
import hashlib
import os
import subprocess
import sys
import tempfile
import time

LOCK_NAME = 'adcm-brain.lock'
ENV_HELD = 'ADCM_BRAIN_LOCK'
DEFAULT_TIMEOUT = 120
GIT_ENV = {k: v for k, v in os.environ.items() if k not in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR')}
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
    return subprocess.run(['git', '-C', brain] + list(args), capture_output=True, text=True, env=GIT_ENV)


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


def do_commit(brain, message_args, push, paths):
    """0 ok (also nothing to commit) · 1 a git step failed."""
    add = git(brain, 'add', '--', *paths)
    if add.returncode:
        return failed('add', add)
    staged = git(brain, 'diff', '--cached', '--quiet', '--', *paths)
    if staged.returncode == 0:
        print('brain-lock: nothing to commit')
        if not (push and unpushed(brain)):
            return 0
    elif staged.returncode != 1:
        print('brain-lock: git diff failed: ' + staged.stderr.strip(), file=sys.stderr)
        return 1
    else:
        com = git(brain, 'commit', *message_args, '--', *paths)
        if com.returncode:
            return failed('commit', com)
        print('brain-lock: committed ' + ' '.join(paths))
    if push:
        ps = git(brain, 'push')
        if ps.returncode:
            return failed('push', ps)
        print('brain-lock: pushed')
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
    ap.add_argument('cmd', choices=('run', 'commit'))
    ap.add_argument('-m', dest='message')
    ap.add_argument('-F', dest='message_file')
    ap.add_argument('--push', action='store_true')
    args = ap.parse_args(argv)
    brain = os.path.abspath(os.path.expanduser(args.brain))
    if not os.path.isdir(brain):
        ap.error('brain dir not found: %s' % brain)
    if not tail:
        ap.error('%s needs `-- %s`' % (args.cmd, 'CMD...' if args.cmd == 'run' else 'PATH...'))
    if args.cmd == 'commit':
        if bool(args.message) == bool(args.message_file):
            ap.error('commit needs exactly one of -m MSG or -F FILE')
        margs = ['-m', args.message] if args.message else ['-F', os.path.abspath(args.message_file)]
    elif args.message or args.message_file or args.push:
        ap.error('-m, -F and --push belong to commit')
    try:
        with held(brain, args.timeout):
            if args.cmd == 'run':
                try:
                    return subprocess.call(tail, env=dict(os.environ, **{ENV_HELD: lock_path(brain)}))
                except OSError as exc:
                    print('brain-lock: cannot run %s: %s' % (tail[0], exc), file=sys.stderr)
                    return 1
            return do_commit(brain, margs, args.push, tail)
    except LockTimeout as exc:
        print('brain-lock: ' + str(exc), file=sys.stderr)
        return 75


if __name__ == '__main__':
    sys.exit(main())
