#!/usr/bin/env python3
"""brain-lock-selftest - behavioural tests for brain_lock.py (stdlib only).

Usage: python3 brain-lock-selftest.py [--script PATH] [--only SUBSTR] [--keep] [--mutation]

One temp git repo (brain) per case, with a bare remote and, for the sync cases, a second clone that pushes
ahead of the shared tree (`Env.other`); every sync case ends with `Env.clean()` (no stash, no leftover worktree or
rebase, no merge commit). Every case runs twice: the brain as the repo root, then as a folder of a repo that holds
another module too (`[sub]`). The script runs as a subprocess. Prints
`PASS|FAIL|SKIP <case>`, then `N/N passed`; exit 1 on any FAIL. --mutation is accepted and skipped.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ENV = {'PATH': os.environ.get('PATH', ''), 'HOME': os.environ.get('HOME', ''), 'GIT_AUTHOR_NAME': 'Test', 'GIT_AUTHOR_EMAIL': 't@example.com',
       'GIT_COMMITTER_NAME': 'Test', 'GIT_COMMITTER_EMAIL': 't@example.com', 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_SYSTEM': os.devnull}


LAYOUTS = ('root', 'sub')  # the brain is the repo root, or a folder of a repo holding several modules


class Env:
    def __init__(self, script, root, layout='root'):
        self.script, self.root, self.layout = script, root, layout
        self.repo = os.path.join(root, 'brain' if layout == 'root' else 'repo')
        self.prefix = '' if layout == 'root' else 'brain/'
        self.brain = os.path.join(self.repo, self.prefix.rstrip('/')) if self.prefix else self.repo
        self.remote = os.path.join(root, 'remote.git')
        subprocess.run(['git', 'init', '-q', '--bare', self.remote], check=True, env=ENV)
        subprocess.run(['git', 'init', '-q', '-b', 'main', self.repo], check=True, env=ENV)
        os.makedirs(self.brain, exist_ok=True)
        subprocess.run(['git', '-C', self.repo, 'remote', 'add', 'origin', self.remote], check=True, env=ENV)
        self.write('seed.md', 'seed\n')
        if self.prefix:  # another module of the same repo
            os.makedirs(os.path.join(self.repo, 'module-b'))
            with open(os.path.join(self.repo, 'module-b', 'other.md'), 'w', encoding='utf-8') as fh:
                fh.write('other module\n')
        self.top('add', '-A')
        self.git('commit', '-q', '-m', 'seed')
        self.git('push', '-q', '-u', 'origin', 'main')

    def write(self, name, text):
        with open(os.path.join(self.brain, name), 'w', encoding='utf-8') as fh:
            fh.write(text)

    def git(self, *args):
        return subprocess.run(['git', '-C', self.brain] + list(args), capture_output=True, text=True, env=ENV).stdout

    def top(self, *args):
        """git at the repo root (paths relative to the repo, the whole repo in view)."""
        return subprocess.run(['git', '-C', self.repo] + list(args), capture_output=True, text=True, env=ENV).stdout

    def cmd(self, *args):
        return [sys.executable, '-B', self.script, '--brain', self.brain] + list(args)

    def run(self, *args):
        p = subprocess.run(self.cmd(*args), capture_output=True, text=True, env=ENV)
        return p.returncode, p.stdout, p.stderr

    def read(self, name):
        with open(os.path.join(self.brain, name), 'rb') as fh:
            return fh.read()

    def other(self):
        """A second clone of the remote: another machine, or a planner session pushing from its own clone."""
        path = os.path.join(self.root, 'other')
        if not os.path.isdir(path):
            subprocess.run(['git', 'clone', '-q', '-b', 'main', self.remote, path], check=True, env=ENV)
        return path

    def remote_commit(self, name, text, msg=None):
        o = self.other()
        og = lambda *a: subprocess.run(['git', '-C', o] + list(a), capture_output=True, text=True, env=ENV, check=True)
        og('pull', '-q', '--ff-only')
        with open(os.path.join(o, self.prefix, name), 'w', encoding='utf-8') as fh:
            fh.write(text)
        og('add', self.prefix + name)
        og('commit', '-q', '-m', msg or 'remote ' + name)
        og('push', '-q', 'origin', 'main')
        return self.remote_head()

    def remote_head(self):
        return subprocess.run(['git', '-C', self.remote, 'rev-parse', 'main'], capture_output=True, text=True, env=ENV).stdout.strip()

    def remote_files(self):
        """The brain's files on the remote (relative to the brain)."""
        names = subprocess.run(['git', '-C', self.remote, 'ls-tree', '-r', '--name-only', 'main'], capture_output=True, text=True, env=ENV).stdout.split('\n')
        return [n[len(self.prefix):] for n in names if n and n.startswith(self.prefix)]

    def head(self):
        return self.git('rev-parse', 'HEAD').strip()

    def git_dir(self):
        return self.git('rev-parse', '--absolute-git-dir').strip()

    def snapshot(self):
        """Branch tip, index and status of the whole repo: the pre-call state a failed sync must restore."""
        return self.head(), self.top('ls-files', '-s'), self.top('status', '--porcelain', '-z', '--untracked-files=all')

    def clean(self):
        need(self.git('stash', 'list') == '', 'a stash was created: %r' % self.git('stash', 'list'))
        need(len(self.git('worktree', 'list').splitlines()) == 1, 'a worktree was left: %r' % self.git('worktree', 'list'))
        gd = self.git_dir()
        need(not any(os.path.exists(os.path.join(gd, d)) for d in ('rebase-merge', 'rebase-apply', 'MERGE_HEAD', 'CHERRY_PICK_HEAD')),
             'a half-done rebase/merge was left in the shared tree')
        need('U' not in ''.join(l[:2] for l in self.top('status', '--porcelain').splitlines()), 'conflicted entries left')
        merges = subprocess.run(['git', '-C', self.remote, 'rev-list', '--merges', 'main'], capture_output=True, text=True, env=ENV).stdout
        need(merges == '', 'a merge commit reached the remote: %r' % merges)
        local_merges = self.git('rev-list', '--merges', 'HEAD')
        need(local_merges == '', 'a merge commit in the local history: %r' % local_merges)


def need(cond, msg):
    if not cond:
        raise AssertionError(msg)


CASES = []


def case(fn):
    CASES.append((fn.__name__[2:], fn))
    return fn


@case
def t_run_passes_exit_code_and_output(env):
    code, out, err = env.run('run', '--', 'sh', '-c', 'echo hi; exit 3')
    need(code == 3 and out.strip() == 'hi', '%s %r' % (code, out))


@case
def t_two_runs_are_serialised(env):
    log = os.path.join(env.root, 'log')
    body = 'echo s >> "%s"; sleep 1; echo e >> "%s"' % (log, log)
    t0 = time.monotonic()
    procs = [subprocess.Popen(env.cmd('run', '--', 'sh', '-c', body), env=ENV) for _ in range(2)]
    codes = [p.wait(timeout=30) for p in procs]
    took = time.monotonic() - t0
    seq = open(log, encoding='utf-8').read().split()
    need(codes == [0, 0], 'exit codes %r' % codes)
    need(seq == ['s', 'e', 's', 'e'], 'critical sections overlapped: %r' % seq)
    need(took >= 1.9, 'two `sleep 1` finished in %.2fs: not serialised' % took)


@case
def t_timeout_exits_75(env):
    holder = subprocess.Popen(env.cmd('run', '--', 'sleep', '3'), env=ENV)
    time.sleep(0.6)
    t0 = time.monotonic()
    code, out, err = env.run('--timeout', '0.5', 'run', '--', 'echo', 'never')
    took = time.monotonic() - t0
    holder.wait(timeout=20)
    need(code == 75 and 'busy' in err and 'never' not in out, '%s %r %r' % (code, out, err))
    need(took < 2.5, 'timeout took %.2fs' % took)


@case
def t_commit_only_the_given_paths(env):
    env.write('a.md', 'a\n')
    env.write('b.md', 'b\n')
    code, out, err = env.run('commit', '-m', 'add a', '--', 'a.md')
    need(code == 0 and 'committed' in out, '%s %s %s' % (code, out, err))
    need(env.git('show', '--name-only', '--relative', '--format=%s', 'HEAD').split() == ['add', 'a', 'a.md'], 'HEAD content: %r' % env.git('show', '--name-only', '--format=%s', 'HEAD'))
    need('?? b.md' in env.git('status', '--short'), 'b.md must stay untracked')


@case
def t_commit_does_not_sweep_other_staged_files(env):
    env.write('a.md', 'a\n')
    env.write('b.md', 'b\n')
    env.git('add', 'b.md')  # another session staged this one
    code, out, err = env.run('commit', '-m', 'add a', '--', 'a.md')
    need(code == 0, '%s %s' % (out, err))
    need('A  b.md' in env.git('status', '--short'), 'staged b.md was swept into the commit: %r' % env.git('status', '--short'))


@case
def t_commit_nothing_to_commit(env):
    before = env.git('rev-parse', 'HEAD')
    code, out, err = env.run('commit', '-m', 'noop', '--', 'seed.md')
    need(code == 0 and 'nothing to commit' in out, '%s %s %s' % (code, out, err))
    need(env.git('rev-parse', 'HEAD') == before, 'a commit was created')


@case
def t_commit_push_nothing_to_commit_no_remote_or_detached(env):
    env.git('remote', 'remove', 'origin')
    code, out, err = env.run('commit', '-m', 'noop', '--push', '--', 'seed.md')
    need(code == 0 and 'nothing to commit' in out and 'pushed' not in out, 'no remote: %s %s %s' % (code, out, err))
    env.git('checkout', '-q', '--detach')
    code, out, err = env.run('commit', '-m', 'noop', '--push', '--', 'seed.md')
    need(code == 0 and 'nothing to commit' in out and 'pushed' not in out, 'detached HEAD: %s %s %s' % (code, out, err))


@case
def t_commit_message_file_and_push(env):
    env.write('c.md', 'c\n')
    msg = os.path.join(env.root, 'msg.txt')
    with open(msg, 'w', encoding='utf-8') as fh:
        fh.write('from a file\n\nbody line\n')
    code, out, err = env.run('commit', '-F', msg, '--push', '--', 'c.md')
    need(code == 0 and 'pushed' in out, '%s %s %s' % (code, out, err))
    need(env.git('log', '-1', '--format=%s').strip() == 'from a file', 'subject')
    remote = subprocess.run(['git', '-C', env.remote, 'log', '-1', '--format=%s', 'main'], capture_output=True, text=True, env=ENV).stdout.strip()
    need(remote == 'from a file', 'remote head %r' % remote)


@case
def t_commit_push_failure_exits_1(env):
    env.write('d.md', 'd\n')
    shutil.rmtree(env.remote)
    code, out, err = env.run('commit', '-m', 'd', '--push', '--', 'd.md')
    need(code == 1 and 'push failed' in err, '%s %s' % (code, err))


@case
def t_push_retry_after_a_failed_push(env):
    env.write('e.md', 'e\n')
    good = env.git('remote', 'get-url', 'origin').strip()
    env.git('remote', 'set-url', 'origin', os.path.join(env.root, 'gone.git'))
    code, out, err = env.run('commit', '-m', 'e', '--push', '--', 'e.md')
    need(code == 1 and 'push failed' in err, 'first push must fail: %s %s' % (code, err))
    code, out, err = env.run('commit', '-m', 'e', '--push', '--', 'e.md')
    need(code == 1 and 'push failed' in err, 'a retry against a dead remote still fails: %s %s' % (code, err))
    env.git('remote', 'set-url', 'origin', good)
    code, out, err = env.run('commit', '-m', 'e', '--push', '--', 'e.md')
    need(code == 0 and 'pushed' in out, 'retry must push the local commit: %s %s %s' % (code, out, err))
    remote = subprocess.run(['git', '-C', env.remote, 'log', '-1', '--format=%s', 'main'], capture_output=True, text=True, env=ENV).stdout.strip()
    need(remote == 'e', 'remote head %r' % remote)
    code, out, err = env.run('commit', '-m', 'e', '--push', '--', 'e.md')
    need(code == 0 and 'nothing to commit' in out and 'pushed' not in out, 'up to date: no second push: %s %s' % (out, err))


@case
def t_run_child_takes_the_same_lock(env):
    inner = [sys.executable, '-B', env.script, '--brain', env.brain, '--timeout', '2', 'run', '--', 'echo', 'hi']
    code, out, err = env.run('run', '--', *inner)
    need(code == 0 and out.strip() == 'hi', 'child of run deadlocked on its parent: %s %r %r' % (code, out, err))


@case
def t_held_library_blocks_a_second_holder(env):
    sys.path.insert(0, HERE)
    import brain_lock
    with brain_lock.held(env.brain):
        code, out, err = env.run('--timeout', '0.3', 'run', '--', 'true')
        need(code == 75, 'library holder did not block the CLI: %s' % code)
    need(env.run('--timeout', '2', 'run', '--', 'true')[0] == 0, 'lock not released')
    common = os.path.realpath(env.git('rev-parse', '--path-format=absolute', '--git-common-dir').strip())
    need(os.path.realpath(os.path.dirname(brain_lock.lock_path(env.brain))) == common, 'lock must live in the git common dir')


@case
def t_without_fcntl_warns_once_and_continues(env):
    code = ('import sys; sys.modules["fcntl"] = None; sys.path.insert(0, %r); import brain_lock\n'
            'for _ in range(2):\n'
            '    with brain_lock.held(%r): print("inside")\n') % (HERE, env.brain)
    p = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True, env=ENV)
    need(p.returncode == 0 and p.stdout.split() == ['inside', 'inside'], '%s %r %r' % (p.returncode, p.stdout, p.stderr))
    need(p.stderr.count('fcntl not available') == 1, 'warning count: %r' % p.stderr)


@case
def t_sync_remote_ahead_non_overlapping(env):
    tip = env.remote_commit('r.md', 'remote\n')
    env.write('a.md', 'a\n')
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--', 'a.md')
    need(code == 0 and 'pushed' in out, '%s %s %s' % (code, out, err))
    need(env.remote_head() == env.head(), 'shared tree not at the remote tip')
    need(env.git('rev-parse', 'HEAD^').strip() == tip, 'own commit not replayed on top of the remote tip')
    need(env.git('log', '-1', '--format=%s').strip() == 'add a', 'subject')
    need(sorted(env.remote_files()) == ['a.md', 'r.md', 'seed.md'], 'remote tree %r' % env.remote_files())
    need(env.read('r.md') == b'remote\n', 'incoming file not checked out')
    env.clean()


@case
def t_sync_preserves_other_sessions_dirty_files(env):
    env.remote_commit('r.md', 'remote\n')
    env.write('seed.md', 'seed\nedited by another session, never committed\n')
    env.write('u.md', 'untracked \x00 bytes \r\n kept\n')
    env.write('s.md', 'staged by another session\n')
    env.git('add', 's.md')
    before = {n: env.read(n) for n in ('seed.md', 'u.md', 's.md')}
    env.write('a.md', 'a\n')
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--', 'a.md')
    need(code == 0 and 'pushed' in out and 'behind' not in out + err, '%s %s %s' % (code, out, err))
    need(env.remote_head() == env.head(), 'shared tree not at the remote tip')
    need({n: env.read(n) for n in before} == before, 'another session\'s edits changed')
    st = env.git('status', '--short')
    need(' M seed.md' in st and '?? u.md' in st and 'A  s.md' in st, 'dirty state not preserved: %r' % st)
    need('s.md' not in env.remote_files() and 'u.md' not in env.remote_files(), 'another session\'s files were carried')
    need(env.git('show', 'main:./seed.md') == 'seed\n', 'the tracked edit was carried into a commit')
    env.clean()


@case
def t_sync_dirty_overlap_pushes_warns_behind_and_converges(env):
    tip = env.remote_commit('seed.md', 'seed\nremote line\n')
    env.write('seed.md', 'seed\nlocal edit of another session\n')
    env.write('a.md', 'a\n')
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--', 'a.md')
    need(code == 0 and 'pushed' in out, 'the push must still count: %s %s %s' % (code, out, err))
    need('behind:' in out + err and 'seed.md' in out + err, 'no behind warning naming the file: %r %r' % (out, err))
    need(env.git('rev-parse', 'main^').strip() != tip and env.git('rev-parse', '%s^' % env.remote_head()).strip() == tip, 'remote tip')
    need(env.read('seed.md') == b'seed\nlocal edit of another session\n', 'the overlapping dirty file was touched')
    env.clean()
    env.git('checkout', '--', 'seed.md')  # the other session drops (or saves elsewhere) its edit
    code, out, err = env.run('commit', '-m', 'noop', '--push', '--', 'a.md')
    need(code == 0 and 'behind' not in out + err, 'second call: %s %s %s' % (code, out, err))
    need(env.head() == env.remote_head(), 'the next call did not converge: %s vs %s' % (env.head(), env.remote_head()))
    need(env.read('seed.md') == b'seed\nremote line\n' and env.read('a.md') == b'a\n', 'converged tree content')
    env.clean()


@case
def t_sync_never_overwrites_an_ignored_local_file(env):
    env.write('.gitignore', '*.local\n')
    env.git('add', '.gitignore')
    env.git('commit', '-q', '-m', 'ignore')
    env.git('push', '-q')
    o = env.other()
    subprocess.run(['git', '-C', o, 'pull', '-q', '--ff-only'], env=ENV, check=True)
    with open(os.path.join(o, env.prefix, 'x.local'), 'w', encoding='utf-8') as fh:
        fh.write('remote\n')
    for a in (['add', '-f', env.prefix + 'x.local'],['commit', '-q', '-m', 'force-add'], ['push', '-q', 'origin', 'main']):
        subprocess.run(['git', '-C', o] + a, env=ENV, check=True, capture_output=True)
    env.write('x.local', 'another session, ignored\n')
    code, out, err = env.run('sync')
    need(code == 0 and 'behind:' in err and 'x.local' in err, '%s %s %s' % (code, out, err))
    need(env.read('x.local') == b'another session, ignored\n', 'an ignored local file was overwritten')
    env.clean()


def remote_force_add(env, name, text, ignore_line=None):
    """The remote gains `name` (force-added when the brain ignores it); the brain ignores `ignore_line` first."""
    if ignore_line:
        env.write('.gitignore', ignore_line + '\n')
        env.git('add', '.gitignore')
        env.git('commit', '-q', '-m', 'ignore')
        env.git('push', '-q')
    o = env.other()
    subprocess.run(['git', '-C', o, 'pull', '-q', '--ff-only'], env=ENV, check=True)
    path = os.path.join(o, env.prefix, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(text)
    for a in (['add', '-f', env.prefix + name], ['commit', '-q', '-m', 'add ' + name], ['push', '-q', 'origin', 'main']):
        subprocess.run(['git', '-C', o] + a, env=ENV, check=True, capture_output=True)


@case
def t_sync_never_replaces_an_ignored_file_by_a_directory(env):
    remote_force_add(env, 'd/x.md', 'remote\n', 'd')
    env.write('d', 'another session, ignored\n')
    code, out, err = env.run('sync')
    need(code == 0 and 'behind:' in err and 'kept at' in err, '%s %s %s' % (code, out, err))
    need(env.read('d') == b'another session, ignored\n' and os.path.isfile(os.path.join(env.brain, 'd')), 'an ignored file was replaced')
    env.clean()


@case
def t_sync_never_replaces_an_ignored_symlink_by_a_directory(env):
    remote_force_add(env, 'd/x.md', 'remote\n', 'd')
    os.symlink('seed.md', os.path.join(env.brain, 'd'))
    code, out, err = env.run('sync')
    need(code == 0 and 'behind:' in err, '%s %s %s' % (code, out, err))
    need(os.path.islink(os.path.join(env.brain, 'd')), 'an ignored symlink was replaced')
    env.clean()


@case
def t_sync_a_tracked_file_replaced_by_a_directory_passes(env):
    env.write('d', 'file\n')
    env.top('add', '-A')
    env.git('commit', '-q', '-m', 'd file')
    env.git('push', '-q')
    o = env.other()
    og = lambda *a: subprocess.run(['git', '-C', o] + list(a), env=ENV, check=True, capture_output=True)
    og('pull', '-q', '--ff-only')
    og('rm', '-q', env.prefix + 'd')
    os.makedirs(os.path.join(o, env.prefix, 'd'))
    with open(os.path.join(o, env.prefix, 'd', 'x.md'), 'w', encoding='utf-8') as fh:
        fh.write('x\n')
    og('add', '-A')
    og('commit', '-q', '-m', 'd becomes a directory')
    og('push', '-q', 'origin', 'main')
    code, out, err = env.run('sync')
    need(code == 0 and 'behind:' not in err and os.path.isfile(os.path.join(env.brain, 'd', 'x.md')), '%s %s %s' % (code, out, err))
    env.clean()


@case
def t_sync_race_upstream_moves_after_the_callers_check_keeps_the_ignored_file(env):
    env.write('.gitignore', 'd\n')
    env.git('add', '.gitignore')
    env.git('commit', '-q', '-m', 'ignore')
    env.git('push', '-q')
    other = env.other()
    subprocess.run(['git', '-C', other, 'pull', '-q', '--ff-only'], env=ENV, check=True)
    hook = os.path.join(env.git_dir(), 'hooks', 'pre-push')
    marker = os.path.join(env.root, 'raced')
    with open(hook, 'w', encoding='utf-8') as fh:
        fh.write('#!/bin/sh\nunset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_PREFIX\n[ -f "%s" ] && exit 0\ntouch "%s"\n'
                 'cd "%s" && git pull -q --ff-only && mkdir -p d && echo t > d/x.md && git add -f d/x.md && git commit -qm race && '
                 'git push -q origin main\nexit 0\n' % (marker, marker, os.path.join(other, env.prefix)))
    os.chmod(hook, 0o755)
    env.write('d', 'another session, ignored\n')
    env.write('a.md', 'a\n')
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--', 'a.md')
    need(os.path.exists(marker), 'the race hook never ran')
    need(env.read('d') == b'another session, ignored\n', 'the ignored file was replaced after the race: %s %s %s' % (code, out, err))
    need('a.md' in env.remote_files() and 'd/x.md' in env.remote_files(), 'remote %r' % env.remote_files())
    env.clean()


@case
def t_sync_real_conflict_restores_state(env):
    tip = env.remote_commit('seed.md', 'seed\nremote line\n')
    env.write('seed.md', 'seed\nmy conflicting line\n')
    env.write('u.md', 'untracked\n')
    before = env.snapshot()
    code, out, err = env.run('commit', '-m', 'mine', '--push', '--', 'seed.md')
    need(code == 3, 'conflict must exit 3: %s %s %s' % (code, out, err))
    need('seed.md' in err and 'conflict' in err, 'conflicting files not listed: %r' % err)
    need('committed' not in out + err, 'a refused commit must not say committed: %r %r' % (out, err))
    need(env.snapshot() == before, 'pre-call state not restored:\n%r\n%r' % (before, env.snapshot()))
    need(env.read('seed.md') == b'seed\nmy conflicting line\n', 'own edit lost')
    need(env.remote_head() == tip, 'something was pushed')
    env.clean()


@case
def t_sync_conflict_in_older_unpushed_commit(env):
    env.write('seed.md', 'seed\nolder local line\n')
    env.git('commit', '-q', '-am', 'older')
    older = env.head()
    tip = env.remote_commit('seed.md', 'seed\nremote line\n')
    env.write('a.md', 'a\n')
    before = env.snapshot()
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--', 'a.md')
    need(code == 3 and 'older' in err and older[:7] in err and 'seed.md' in err, '%s %s %s' % (code, out, err))
    need(env.snapshot() == before and env.head() == older, 'pre-call state not restored (older commit kept)')
    need(env.remote_head() == tip, 'something was pushed')
    env.clean()


@case
def t_sync_push_race_is_retried(env):
    other = env.other()
    hook = os.path.join(env.git_dir(), 'hooks', 'pre-push')
    marker = os.path.join(env.root, 'raced')
    with open(hook, 'w', encoding='utf-8') as fh:
        fh.write('#!/bin/sh\nunset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_PREFIX\n[ -f "%s" ] && exit 0\ntouch "%s"\n'
                 'cd "%s" && git pull -q --ff-only && echo race > race.md && git add race.md && git commit -qm race && '
                 'git push -q origin main\nexit 0\n' % (marker, marker, os.path.join(other, env.prefix)))
    os.chmod(hook, 0o755)
    env.write('a.md', 'a\n')
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--', 'a.md')
    need(os.path.exists(marker), 'the race hook never ran')
    need(code == 0 and 'pushed' in out and 'retry' in out + err, 'race not retried: %s %s %s' % (code, out, err))
    need(sorted(env.remote_files()) == ['a.md', 'race.md', 'seed.md'] and env.head() == env.remote_head(), 'remote %r' % env.remote_files())
    env.clean()


@case
def t_commit_dropped_by_the_replay_does_not_say_committed(env):
    env.remote_commit('a.md', 'a\n')  # another clone pushed the very same change first
    env.write('a.md', 'a\n')
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--', 'a.md')
    need(code == 0 and 'committed' not in out + err, 'the replay dropped this call\'s commit: %s %s %s' % (code, out, err))
    need(env.head() == env.remote_head(), 'in sync')
    env.clean()


@case
def t_first_commit_of_an_empty_repo_says_committed(env):
    fresh, rem = os.path.join(env.root, 'fresh'), os.path.join(env.root, 'fresh.git')
    subprocess.run(['git', 'init', '-q', '--bare', rem], check=True, env=ENV)
    subprocess.run(['git', 'init', '-q', '-b', 'main', fresh], check=True, env=ENV)
    for conf in (['remote', 'add', 'origin', rem], ['config', 'push.autoSetupRemote', 'true']):
        subprocess.run(['git', '-C', fresh] + conf, check=True, env=ENV)
    with open(os.path.join(fresh, 'x.md'), 'w', encoding='utf-8') as fh:
        fh.write('x\n')  # no HEAD yet: there is no base to compare the branch with
    p = subprocess.run([sys.executable, '-B', env.script, '--brain', fresh, 'commit', '-m', 'first', '--push', '--', 'x.md'], capture_output=True, text=True, env=ENV)
    need('Traceback' not in p.stderr and 'committed' in p.stdout, 'first commit: %s %s %s' % (p.returncode, p.stdout, p.stderr))


@case
def t_sync_failing_verify_pushes_nothing(env):
    tip = env.remote_commit('r.md', 'remote\n')
    env.write('a.md', 'a\n')
    seen = os.path.join(env.root, 'seen')
    before = env.snapshot()
    probe = 'echo "$ADCM_BRAIN_SYNCED_TREE|$ADCM_BRAIN_UPSTREAM" > "%s"; ls "$ADCM_BRAIN_SYNCED_TREE/%s" >> "%s"; exit 7' % (seen, env.prefix, seen)
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--verify', probe, '--', 'a.md')
    need(code == 4 and 'verify' in err, 'failing verify must exit 4: %s %s %s' % (code, out, err))
    need('committed' not in out + err, 'a refused commit must not say committed: %r %r' % (out, err))
    need(env.snapshot() == before and env.remote_head() == tip, 'state not restored or something pushed')
    lines = open(seen, encoding='utf-8').read().split()
    need(lines[0].endswith('|origin/main') and 'r.md' in lines and 'a.md' in lines, 'verify env/tree: %r' % lines)
    env.clean()
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--verify', 'test -f "$ADCM_BRAIN_SYNCED_TREE/%sa.md"' % env.prefix, '--', 'a.md')
    need(code == 0 and 'pushed' in out and env.head() == env.remote_head(), 'passing verify: %s %s %s' % (code, out, err))
    env.clean()


@case
def t_sync_no_upstream_behaves_as_before(env):
    env.git('branch', '--unset-upstream')
    tip = env.remote_head()
    env.write('a.md', 'a\n')
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--', 'a.md')
    need(code == 1 and 'push failed' in err, '%s %s %s' % (code, out, err))
    need(env.git('log', '-1', '--format=%s').strip() == 'add a' and env.remote_head() == tip, 'commit must stay local')
    code, out, err = env.run('sync')
    need(code == 0 and 'no upstream' in out, 'sync without upstream: %s %s %s' % (code, out, err))
    env.clean()


@case
def t_sync_offline_keeps_the_commit_local(env):
    env.remote_commit('r.md', 'remote\n')
    good = env.git('remote', 'get-url', 'origin').strip()
    env.git('remote', 'set-url', 'origin', os.path.join(env.root, 'gone.git'))
    env.write('a.md', 'a\n')
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--', 'a.md')
    need(code == 1 and 'fetch failed' in err and 'push failed' in err, '%s %s %s' % (code, out, err))
    need(env.git('log', '-1', '--format=%s').strip() == 'add a' and env.top('status', '--porcelain') == '', 'commit must stay local')
    code, out, err = env.run('sync')
    need(code == 1 and 'fetch failed' in err, 'offline sync: %s %s %s' % (code, out, err))
    env.git('remote', 'set-url', 'origin', good)
    env.clean()


@case
def t_sync_nothing_to_commit_but_unpushed(env):
    env.write('l.md', 'local\n')
    env.git('add', 'l.md')
    env.git('commit', '-q', '-m', 'unpushed')
    env.remote_commit('r.md', 'remote\n')
    code, out, err = env.run('commit', '-m', 'noop', '--push', '--', 'seed.md')
    need(code == 0 and 'nothing to commit' in out and 'pushed' in out, '%s %s %s' % (code, out, err))
    need(env.head() == env.remote_head() and sorted(env.remote_files()) == ['l.md', 'r.md', 'seed.md'], 'remote %r' % env.remote_files())
    env.clean()


@case
def t_sync_alone(env):
    tip = env.remote_commit('r.md', 'remote\n')
    env.write('u.md', 'untracked\n')
    code, out, err = env.run('sync')
    need(code == 0 and env.head() == tip and env.read('r.md') == b'remote\n', 'fast-forward: %s %s %s' % (code, out, err))
    env.write('l.md', 'local\n')
    env.git('add', 'l.md')
    env.git('commit', '-q', '-m', 'unpushed')
    tip = env.remote_commit('r2.md', 'remote 2\n')
    code, out, err = env.run('sync')
    need(code == 0 and env.git('rev-parse', 'HEAD^').strip() == tip, 'unpushed commit not replayed: %s %s %s' % (code, out, err))
    need(env.git('log', '-1', '--format=%s').strip() == 'unpushed' and env.remote_head() == tip, 'sync must not push')
    need(env.read('u.md') == b'untracked\n' and env.read('r2.md') == b'remote 2\n', 'tree content')
    env.clean()


@case
def t_sync_discard_named_paths_only(env):
    env.write('page.html', 'v1\n')
    env.git('add', 'page.html')
    env.git('commit', '-q', '-m', 'page')
    env.git('push', '-q')
    tip = env.remote_commit('page.html', 'v2 from remote\n')
    env.write('page.html', 'regenerated locally\n')
    env.write('gen.html', 'new output\n')
    env.write('other.md', 'another session\n')
    env.write('seed.md', 'seed\nanother session edit\n')
    code, out, err = env.run('sync', '--discard', '--', 'page.html', 'gen.html')
    need(code == 0 and 'discarded: page.html' in out and 'discarded: gen.html' in out, '%s %s %s' % (code, out, err))
    need(env.head() == tip and env.read('page.html') == b'v2 from remote\n', 'not synced after the discard')
    need(not os.path.exists(os.path.join(env.brain, 'gen.html')), 'untracked named path not dropped')
    need(env.read('other.md') == b'another session\n' and env.read('seed.md') == b'seed\nanother session edit\n', 'unnamed paths touched')
    env.clean()


def index_of(env, status_z):
    """{top-relative path: (status XY, ls-files -s line)} for every path of a `status --porcelain -z` output."""
    fields, out, skip = status_z.split('\0'), {}, False
    for f in fields:
        if skip or not f:
            skip = False
            continue
        out[f[3:]] = (f[:2], env.top('ls-files', '-s', '--', ':(literal)' + f[3:]))
        skip = 'R' in f[:2] or 'C' in f[:2]
    return out


@case
def t_sync_keeps_other_sessions_staged_entries(env):
    env.write('k.md', 'k\n')
    env.write('p.md', 'p\n')
    env.git('add', 'k.md', 'p.md')
    env.git('commit', '-q', '-m', 'k p')
    env.git('push', '-q')
    env.remote_commit('r.md', 'remote\n')
    env.write('k.md', 'k\nstaged by another session\n')
    env.write('p.md', 'p\nstaged\n')
    env.git('add', 'k.md', 'p.md')
    env.write('p.md', 'p\nstaged\nthen edited\n')
    if env.prefix:  # a staged edit in another module of the repo
        with open(os.path.join(env.repo, 'module-b', 'other.md'), 'a', encoding='utf-8') as fh:
            fh.write('staged in module-b\n')
        env.top('add', 'module-b/other.md')
    before = index_of(env, env.top('status', '--porcelain', '-z'))
    env.write('a.md', 'a\n')
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--', 'a.md')
    need(code == 0 and 'pushed' in out and 'behind' not in out + err, '%s %s %s' % (code, out, err))
    after = index_of(env, env.top('status', '--porcelain', '-z'))
    need(after == before, 'another session\'s index entries changed:\n%r\n%r' % (before, after))
    need(env.head() == env.remote_head(), 'shared tree not at the remote tip')
    env.clean()


@case
def t_sync_keeps_intent_to_add(env):
    env.remote_commit('r.md', 'remote\n')
    env.write('n.md', 'new, intent to add\n')
    env.git('add', '-N', 'n.md')
    before = index_of(env, env.top('status', '--porcelain', '-z'))
    need(before[env.prefix + 'n.md'][0] == ' A', 'setup: %r' % before)
    env.write('a.md', 'a\n')
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--', 'a.md')
    need(code == 0 and 'pushed' in out, '%s %s %s' % (code, out, err))
    after = index_of(env, env.top('status', '--porcelain', '-z'))
    need(after == before, 'intent-to-add not kept:\n%r\n%r' % (before, after))
    env.clean()


@case
def t_sync_worktree_rename_is_an_overlap(env):
    env.write('old name.md', 'one\n')
    env.git('add', 'old name.md')
    env.git('commit', '-q', '-m', 'old')
    env.git('push', '-q')
    env.remote_commit('old name.md', 'one\nremote line\n')
    os.rename(os.path.join(env.brain, 'old name.md'), os.path.join(env.brain, 'new name.md'))
    env.git('add', '-N', 'new name.md')  # another session's rename, still in the working tree only
    env.write('a.md', 'a\n')
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--', 'a.md')
    need(code == 0 and 'pushed' in out, '%s %s %s' % (code, out, err))
    need('behind:' in err and 'old name.md' in err, 'the renamed-away path is not an overlap: %r %r' % (out, err))
    need(not os.path.exists(os.path.join(env.brain, 'old name.md')), 'another session\'s rename was undone')
    need(env.read('new name.md') == b'one\n', 'the renamed file changed')
    env.clean()


@case
def t_sync_conflict_restores_a_prestaged_own_path(env):
    env.remote_commit('seed.md', 'seed\nremote line\n')
    env.write('seed.md', 'staged by me\n')
    env.git('add', 'seed.md')
    env.write('seed.md', 'then edited by me\n')
    env.write('n.md', 'mine, intent to add\n')
    env.git('add', '-N', 'n.md')
    env.write('s.md', 'staged by another session\n')
    env.git('add', 's.md')
    before = env.snapshot()
    code, out, err = env.run('commit', '-m', 'mine', '--push', '--', 'seed.md', 'n.md')
    need(code == 3 and 'pre-call state restored' in err, 'conflict must exit 3: %s %s %s' % (code, out, err))
    need(env.snapshot() == before, 'index not restored:\n%r\n%r' % (before, env.snapshot()))
    need(env.read('seed.md') == b'then edited by me\n', 'own edit lost')
    env.clean()


@case
def t_leaked_worktree_is_cleaned_by_the_next_call(env):
    env.remote_commit('r.md', 'remote\n')
    env.write('a.md', 'a\n')
    code, out, err = env.run('commit', '-m', 'add a', '--push', '--verify', 'kill -9 $PPID; sleep 1', '--', 'a.md')
    leaked = [l.split()[0] for l in env.git('worktree', 'list').splitlines()[1:]]
    need(code == -9 and len(leaked) == 1 and 'brain-lock-sync-' in leaked[0], 'setup: %s %r' % (code, leaked))
    code, out, err = env.run('sync')
    need(code == 0, 'next call: %s %s %s' % (code, out, err))
    need(not os.path.exists(leaked[0]), 'the leaked worktree dir is still on disk: %s' % leaked[0])
    env.clean()
    nested = '%s -B %s --brain %s sync && test -d "$ADCM_BRAIN_SYNCED_TREE"' % (sys.executable, env.script, env.brain)
    env.write('b.md', 'b\n')
    code, out, err = env.run('commit', '-m', 'add b', '--push', '--verify', nested, '--', 'b.md')
    need(code == 0 and 'pushed' in out, 'a nested call removed its live parent\'s worktree: %s %s %s' % (code, out, err))
    env.clean()


@case
def t_paths_are_literal(env):
    for name in ('x[1].md', 'x1.md', '*.md', 'a.md', ':x.md', 'x.md'):
        env.write(name, name + '\n')
    for name in ('x[1].md', '*.md', ':x.md'):
        code, out, err = env.run('commit', '-m', 'one', '--', name)
        need(code == 0 and 'committed' in out, '%s: %s %s %s' % (name, code, out, err))
        shown = env.git('show', '--name-only', '--relative', '--format=', 'HEAD').split('\n')
        need([s for s in shown if s] == [name], '%s committed %r' % (name, shown))
    st = env.git('status', '--short', '--untracked-files=all')
    need(all('?? %s' % n in st for n in ('x1.md', 'a.md', 'x.md')), 'other files swept: %r' % st)
    env.write('*.md', 'edited\n')
    code, out, err = env.run('sync', '--discard', '--', '*.md', 'x[1].md')
    need(code == 0 and 'discarded: *.md' in out, '%s %s %s' % (code, out, err))
    need(env.read('*.md') == b'*.md\n', 'the literal file was not discarded')
    need(all(os.path.exists(os.path.join(env.brain, n)) for n in ('x1.md', 'a.md', 'x.md')), 'a glob widened the discard')
    env.clean()


HOOKS = ('pre-commit', 'commit-msg', 'post-commit', 'pre-push', 'pre-rebase', 'post-checkout', 'post-rewrite', 'reference-transaction')


@case
def t_hooks_never_see_literal_pathspecs(env):
    """The brain's own hooks (identity and privacy gates that filter with a glob pathspec) run with stock pathspec rules,
    even when the caller exported GIT_LITERAL_PATHSPECS: a commit with a replay and a push, a sync, a sync --discard."""
    seen = os.path.join(env.root, 'hook-env')
    for name in HOOKS:
        path = os.path.join(env.git_dir(), 'hooks', name)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('#!/bin/sh\necho "%s ${GIT_LITERAL_PATHSPECS:-unset} ${GIT_ICASE_PATHSPECS:-unset} ${GIT_GLOB_PATHSPECS:-unset} ${GIT_NOGLOB_PATHSPECS:-unset}" >> "%s"\ncat > /dev/null 2>&1 || true\nexit 0\n' % (name, seen))
        os.chmod(path, 0o755)
    literal = dict(ENV, GIT_LITERAL_PATHSPECS='1', GIT_ICASE_PATHSPECS='1', GIT_GLOB_PATHSPECS='1')
    env.remote_commit('r.md', 'remote\n')
    env.write('a.md', 'a\n')
    p = subprocess.run(env.cmd('commit', '-m', 'add a', '--push', '--', 'a.md'), capture_output=True, text=True, env=literal)
    need(p.returncode == 0 and 'pushed' in p.stdout and env.head() == env.remote_head(), 'commit: %s %s %s' % (p.returncode, p.stdout, p.stderr))
    env.write('b.md', 'b\n')  # --noglob-pathspecs cannot be set together with --glob-pathspecs
    p = subprocess.run(env.cmd('commit', '-m', 'add b', '--push', '--', 'b.md'), capture_output=True, text=True, env=dict(ENV, GIT_NOGLOB_PATHSPECS='1'))
    need(p.returncode == 0 and env.head() == env.remote_head(), 'noglob commit: %s %s %s' % (p.returncode, p.stdout, p.stderr))
    env.write('l.md', 'local\n')
    env.git('add', 'l.md')
    env.git('commit', '-q', '-m', 'unpushed')
    env.remote_commit('r2.md', 'remote 2\n')
    code, out, err = env.run('sync')
    need(code == 0 and 'replayed' in out, 'sync: %s %s %s' % (code, out, err))
    env.write('seed.md', 'dropped\n')
    code, out, err = env.run('sync', '--discard', '--', 'seed.md')
    need(code == 0 and 'discarded: seed.md' in out, 'sync --discard: %s %s %s' % (code, out, err))
    lines = [l.split() for l in open(seen, encoding='utf-8').read().splitlines()]
    ran = set(l[0] for l in lines)
    need(ran == set(HOOKS), 'hooks that never ran: %r' % sorted(set(HOOKS) - ran))
    leaked = sorted(set(' '.join(l) for l in lines if l[1:] != ['unset'] * 4))
    need(not leaked, 'a hook saw a pathspec variable: %r' % leaked)
    env.clean()


# ---------------------------------------------------------------- 0.28.2: do_commit(edit=...) commits the HEAD text plus the edit
LINES = ['l%d' % i for i in range(1, 11)]
DRIVER = (
    'import importlib.util, sys\n'
    'spec = importlib.util.spec_from_file_location("bl", sys.argv[1]); bl = importlib.util.module_from_spec(spec); spec.loader.exec_module(bl)\n'
    'def edit(path, text):\n'
    '    return text.replace("l2", "l2 DOING", 1) if "l2 DOING" not in text else None\n'
    'brain, push, verify = sys.argv[2], sys.argv[3] == "push", (sys.argv[4] or None)\n'
    'with bl.held(brain):\n'
    '    sys.exit(bl.do_commit(brain, ["-m", "claim w"], push, ["w.md"], verify=verify, edit=edit))\n')


def with_flip(lines):
    return '\n'.join(l if l != 'l2' else 'l2 DOING' for l in lines) + '\n'


def lib_commit(env, push=True, verify='', tmp=None):
    """do_commit with an `edit` that flips `l2` to `l2 DOING` (the claim's shape), run as a library under the brain lock."""
    drv = os.path.join(env.root, 'driver.py')
    with open(drv, 'w', encoding='utf-8') as fh:
        fh.write(DRIVER)
    run_env = dict(ENV, TMPDIR=tmp) if tmp else ENV
    p = subprocess.run([sys.executable, '-B', drv, env.script, env.brain, 'push' if push else 'local', verify], capture_output=True, text=True, env=run_env)
    return p.returncode, p.stdout, p.stderr


def edit_setup(env, staged, upstream):
    """w.md committed and pushed; another session's hunk (line 5) is in the working tree (staged or not) next to the claim's flip,
    which the caller has written to the tree; `upstream` moves 'none' | 'other' (another file) | 'same' (w.md, line 9)."""
    env.write('w.md', '\n'.join(LINES) + '\n')
    env.git('add', 'w.md')
    env.git('commit', '-q', '-m', 'w')
    env.git('push', '-q')
    foreign = [l if l != 'l5' else 'l5 FOREIGN' for l in LINES]
    env.write('w.md', '\n'.join(foreign) + '\n')
    if staged:
        env.git('add', 'w.md')
    env.write('w.md', with_flip(foreign))  # the tree as run_claim leaves it before the commit: foreign hunk + flip
    if staged:
        env.git('add', 'w.md')
        env.git('reset', '-q', '--', 'w.md')
        env.git('add', 'w.md')
    if upstream == 'other':
        env.remote_commit('r.md', 'remote\n')
    elif upstream == 'same':
        env.remote_commit('w.md', '\n'.join(l if l != 'l9' else 'l9 UP' for l in LINES) + '\n')
    return with_flip(foreign).encode('utf-8')


def porcelain(env):
    return env.top('status', '--porcelain', '--untracked-files=all')


def edit_case(env, staged, upstream):
    tree = edit_setup(env, staged, upstream)
    if staged:  # the index holds the foreign hunk only: the flip is in the tree
        env.git('reset', '-q', '--', 'w.md')
        env.write('w.md', '\n'.join(l if l != 'l5' else 'l5 FOREIGN' for l in LINES) + '\n')
        env.git('add', 'w.md')
        env.write('w.md', tree.decode('utf-8'))
    code, out, err = lib_commit(env)
    need(code == 0 and 'pushed' in out, 'commit: %s %s %s' % (code, out, err))
    pushed = subprocess.run(['git', '-C', env.remote, 'show', 'main:' + env.prefix + 'w.md'], capture_output=True, text=True, env=ENV).stdout
    want = [l if l != 'l9' or upstream != 'same' else 'l9 UP' for l in LINES]
    need(pushed == with_flip(want), 'the pushed blob is HEAD + the flip (+ the upstream line), no foreign hunk: %r' % pushed)
    need(env.read('w.md') == tree, 'the working tree changed: %r' % env.read('w.md'))
    need(porcelain(env) == ('M  ' if staged else ' M ') + env.prefix + 'w.md\n', 'status: %r' % porcelain(env))
    if staged:
        need(env.top('show', ':' + env.prefix + 'w.md') == with_flip(l if l != 'l5' else 'l5 FOREIGN' for l in LINES) or
             env.top('show', ':' + env.prefix + 'w.md') == with_flip([l if l != 'l5' else 'l5 FOREIGN' for l in LINES]), 'the staged text is flip + foreign hunk')
    else:
        need(env.top('show', ':' + env.prefix + 'w.md') == env.top('show', 'HEAD:' + env.prefix + 'w.md'), 'the index equals HEAD')
    env.clean()


@case
def t_edit_commit_leaves_an_unstaged_foreign_hunk_upstream_unmoved(env):
    edit_case(env, False, 'none')


@case
def t_edit_commit_leaves_an_unstaged_foreign_hunk_upstream_moved_in_another_file(env):
    edit_case(env, False, 'other')


@case
def t_edit_commit_leaves_an_unstaged_foreign_hunk_upstream_moved_in_the_same_file(env):
    edit_case(env, False, 'same')


@case
def t_edit_commit_leaves_a_staged_foreign_hunk_upstream_unmoved(env):
    edit_case(env, True, 'none')


@case
def t_edit_commit_leaves_a_staged_foreign_hunk_upstream_moved_in_another_file(env):
    edit_case(env, True, 'other')


@case
def t_edit_commit_leaves_a_staged_foreign_hunk_upstream_moved_in_the_same_file(env):
    edit_case(env, True, 'same')


@case
def t_edit_commit_hooks_see_only_the_edit_and_a_refusal_changes_nothing(env):
    tree = edit_setup(env, True, 'none')
    env.git('reset', '-q', '--', 'w.md')
    env.write('w.md', '\n'.join(l if l != 'l5' else 'l5 FOREIGN' for l in LINES) + '\n')
    env.git('add', 'w.md')
    env.write('w.md', tree.decode('utf-8'))
    seen = os.path.join(env.root, 'hook-saw')
    hook = os.path.join(env.git_dir(), 'hooks', 'pre-commit')
    with open(hook, 'w', encoding='utf-8') as fh:
        fh.write('#!/bin/sh\ngit diff --cached -U0 | grep "^[+-][^+-]" > "%s"\nexit 1\n' % seen)
    os.chmod(hook, 0o755)
    tmp = os.path.join(env.root, 'tmp')
    os.makedirs(tmp)
    before = env.snapshot()
    code, out, err = lib_commit(env, tmp=tmp)
    need(code == 1 and 'commit failed' in err, 'a refusing hook: %s %s %s' % (code, out, err))
    saw = open(seen, encoding='utf-8').read().split('\n')
    need(saw[:2] == ['-l2', '+l2 DOING'] and 'FOREIGN' not in ''.join(saw), 'the hook saw only the flip: %r' % saw)
    need(env.snapshot() == before and env.read('w.md') == tree, 'index, branch, status or tree changed by a refused commit')
    need(os.listdir(tmp) == [], 'a temporary index was left: %r' % os.listdir(tmp))
    need(env.remote_head() == env.git('rev-parse', 'origin/main').strip(), 'nothing pushed')


@case
def t_edit_commit_with_a_failing_verify_restores_index_and_tree(env):
    for staged in (False, True):
        tree = edit_setup(env, staged, 'none')
        if staged:
            env.git('reset', '-q', '--', 'w.md')
            env.write('w.md', '\n'.join(l if l != 'l5' else 'l5 FOREIGN' for l in LINES) + '\n')
            env.git('add', 'w.md')
            env.write('w.md', tree.decode('utf-8'))
        before, tip = env.snapshot(), env.remote_head()
        code, out, err = lib_commit(env, verify='exit 7')
        need(code == 4 and 'verify failed' in err and 'committed' not in out + err, 'verify failure: %s %s %s' % (code, out, err))
        after = env.snapshot()
        # the index entry of w.md is what it was before the call: the HEAD blob (unstaged hunk) or the staged hunk
        need(after[0] == before[0] and after[2] == before[2] and env.remote_head() == tip, 'branch, status or remote changed: %r %r' % (before, after))
        need(env.read('w.md') == tree, 'the working tree changed')
        env.clean()
        env.git('reset', '-q', '--hard', 'HEAD')


@case
def t_edit_commit_with_nothing_to_edit_commits_nothing_and_pushes_the_waiting_commit(env):
    env.write('w.md', with_flip(LINES))
    env.git('add', 'w.md')
    env.git('commit', '-q', '-m', 'w already flipped')
    head = env.head()
    code, out, err = lib_commit(env)
    need(code == 0 and 'nothing to commit' in out and env.head() == head and env.remote_head() == head, 'unpushed commit pushed: %s %s %s' % (code, out, err))
    env.clean()


@case
def t_usage_64(env):
    for args in (['run'], ['commit', '--', 'a.md'], ['commit', '-m', 'x'], ['commit', '-m', 'x', '-F', 'y', '--', 'a'],
                 ['run', '--push', '--', 'true'], ['bogus', '--', 'x'], ['sync', '--push'], ['sync', '--', 'x'], ['sync', '--discard'],
                 ['run', '--verify', 'true', '--', 'true'], ['commit', '-m', 'x', '--verify', 'true', '--', 'a'],
                 ['commit', '-m', 'x', '--discard', '--', 'a']):
        code = env.run(*args)[0]
        need(code == 64, 'exit %d for %r' % (code, args))
    p = subprocess.run([sys.executable, '-B', env.script, 'run', '--', 'true'], capture_output=True, text=True, env=ENV)
    need(p.returncode == 64, 'missing --brain: %d' % p.returncode)


def run_suite(script, only=None, keep=False):
    ok = total = 0
    for layout, (base, fn) in [(lay, c) for lay in LAYOUTS for c in CASES]:
        name = base if layout == 'root' else '%s[%s]' % (base, layout)
        if only and only not in name:
            continue
        total += 1
        root = os.path.realpath(tempfile.mkdtemp(prefix='brain-lock-selftest-'))
        try:
            fn(Env(script, root, layout))
            ok += 1
            print('PASS ' + name)
        except Exception as exc:
            print('FAIL %s: %s' % (name, str(exc)[:300]))
        finally:
            if keep:
                print('kept ' + root)
            else:
                shutil.rmtree(root, ignore_errors=True)
    return ok, total


def main():
    ap = argparse.ArgumentParser(description='Behavioural tests for brain_lock.py')
    ap.add_argument('--script', default=os.path.join(HERE, 'brain_lock.py'))
    ap.add_argument('--only')
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--mutation', action='store_true')
    args = ap.parse_args()
    if args.mutation:
        print('SKIP mutation: no mutation keys in brain_lock.py')
        return 0
    ok, total = run_suite(os.path.abspath(args.script), args.only, args.keep)
    print('%d/%d passed' % (ok, total))
    return 0 if ok == total and total else 1


if __name__ == '__main__':
    sys.exit(main())
