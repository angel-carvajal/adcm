#!/usr/bin/env python3
"""brain-lock-selftest - behavioural tests for brain_lock.py (stdlib only).

Usage: python3 brain-lock-selftest.py [--script PATH] [--only SUBSTR] [--keep] [--mutation]

One temp git repo (brain) per case, with a bare remote; the script runs as a subprocess. Prints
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


class Env:
    def __init__(self, script, root):
        self.script, self.root = script, root
        self.brain = os.path.join(root, 'brain')
        self.remote = os.path.join(root, 'remote.git')
        subprocess.run(['git', 'init', '-q', '--bare', self.remote], check=True, env=ENV)
        subprocess.run(['git', 'init', '-q', '-b', 'main', self.brain], check=True, env=ENV)
        subprocess.run(['git', '-C', self.brain, 'remote', 'add', 'origin', self.remote], check=True, env=ENV)
        self.write('seed.md', 'seed\n')
        self.git('add', 'seed.md')
        self.git('commit', '-q', '-m', 'seed')
        self.git('push', '-q', '-u', 'origin', 'main')

    def write(self, name, text):
        with open(os.path.join(self.brain, name), 'w', encoding='utf-8') as fh:
            fh.write(text)

    def git(self, *args):
        return subprocess.run(['git', '-C', self.brain] + list(args), capture_output=True, text=True, env=ENV).stdout

    def cmd(self, *args):
        return [sys.executable, '-B', self.script, '--brain', self.brain] + list(args)

    def run(self, *args):
        p = subprocess.run(self.cmd(*args), capture_output=True, text=True, env=ENV)
        return p.returncode, p.stdout, p.stderr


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
    need(env.git('show', '--name-only', '--format=%s', 'HEAD').split() == ['add', 'a', 'a.md'], 'HEAD content: %r' % env.git('show', '--name-only', '--format=%s', 'HEAD'))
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
    need(brain_lock.lock_path(env.brain).startswith(os.path.join(os.path.realpath(env.brain), '.git') ) or
         brain_lock.lock_path(env.brain).startswith(os.path.join(env.brain, '.git')), 'lock must live in the git common dir')


@case
def t_without_fcntl_warns_once_and_continues(env):
    code = ('import sys; sys.modules["fcntl"] = None; sys.path.insert(0, %r); import brain_lock\n'
            'for _ in range(2):\n'
            '    with brain_lock.held(%r): print("inside")\n') % (HERE, env.brain)
    p = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True, env=ENV)
    need(p.returncode == 0 and p.stdout.split() == ['inside', 'inside'], '%s %r %r' % (p.returncode, p.stdout, p.stderr))
    need(p.stderr.count('fcntl not available') == 1, 'warning count: %r' % p.stderr)


@case
def t_usage_64(env):
    for args in (['run'], ['commit', '--', 'a.md'], ['commit', '-m', 'x'], ['commit', '-m', 'x', '-F', 'y', '--', 'a'],
                 ['run', '--push', '--', 'true'], ['bogus', '--', 'x']):
        code = env.run(*args)[0]
        need(code == 64, 'exit %d for %r' % (code, args))
    p = subprocess.run([sys.executable, '-B', env.script, 'run', '--', 'true'], capture_output=True, text=True, env=ENV)
    need(p.returncode == 64, 'missing --brain: %d' % p.returncode)


def run_suite(script, only=None, keep=False):
    ok = total = 0
    for name, fn in CASES:
        if only and only not in name:
            continue
        total += 1
        root = os.path.realpath(tempfile.mkdtemp(prefix='brain-lock-selftest-'))
        try:
            fn(Env(script, root))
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
