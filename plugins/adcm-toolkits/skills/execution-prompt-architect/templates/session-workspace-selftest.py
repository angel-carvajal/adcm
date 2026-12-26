#!/usr/bin/env python3
"""session-workspace-selftest - behavioural tests for session_workspace.py (stdlib only).

Usage: python3 session-workspace-selftest.py [--script PATH] [--only SUBSTR] [--keep] [--mutation]

One temp container per case (`projects/` with two main clones of local bare remotes, `ai/ai-brain` as a git repo with a
bare remote); every subprocess runs with HOME and CLAUDE_CONFIG_DIR pointed at temp dirs. Prints `PASS|FAIL|SKIP <case>`,
then `N/N passed` (`N/T passed · S SKIP` when a case could not compare); exit 1 on any FAIL. --keep leaves the temp dirs; --mutation is accepted and skipped.
"""
import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SECRET = 'SENTINEL-SECRET-4f9a1c'
REPOS = ('acme-api', 'acme-web')
SESSIONS = [('acme-dev2', 'Quoter engine', 'acme-api, acme-web', 'own', 'acme-quoter'),
            ('acme-dev1', 'Base', 'acme-api', 'main', 'acme'),
            ('acme-dev3', 'Docs lane', '—', 'own', '—')]
MILESTONES = [('H1', 'Stable', 'W1, W2, W3 merged')]
WAVES = [('W1', '☐', 'acme-dev2', 'H1', '—', 1), ('W2', '☐', 'acme-dev1', 'H1', '—', 1), ('W3', '☐', 'acme-dev3', 'H1', '—', 1)]
README = '# Acme brain\n\n| Folder | What it is | Git |\n|---|---|---|\n| docs/ | Docs | own |\n\nStatus line.\n'

spec = importlib.util.spec_from_file_location('plan_selftest', os.path.join(HERE, 'session-plan-selftest.py'))
plan_st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan_st)


def sh(cwd, *args, env=None):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=env or GIT_ENV)
    if p.returncode:
        raise RuntimeError('%s failed: %s' % (' '.join(args), p.stderr.strip()))
    return p.stdout.strip()


GIT_ENV = {'PATH': os.environ.get('PATH', ''), 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1', 'LC_ALL': 'C'}


def need(cond, msg):
    if not cond:
        raise AssertionError(msg)


class Skip(Exception):
    """A case that could not compare anything: reported SKIP and counted apart, never as passed."""


class Fx:
    """A container: projects/<clones>, ai/ai-brain (git, with a bare remote), cfg and home dirs."""

    def __init__(self, script, tmp, brain_fixture=True, hook=True, settings=None, make_cfg=True, env_content=None, sessions=None, readme=None,
                 env_rows=None, empty_memory=False, flat=False, brain_hook=False, sub_repo=False, waves=None, s7=None):
        self.script, self.tmp = script, tmp
        self.root = os.path.join(tmp, 'c')
        self.home, self.cfg = os.path.join(tmp, 'home'), os.path.join(tmp, 'cfg')
        self.projects = os.path.join(self.root, 'projects')
        self.output = []
        os.makedirs(self.home)
        os.makedirs(self.cfg)
        self.brain = plan_st.make(self.root, waves=waves or WAVES, sessions=sessions or SESSIONS, milestones=MILESTONES, clones=(),
                                  s7=s7(self.projects) if callable(s7) else s7) if brain_fixture \
            else plan_st.make(self.root, waves=[('W1', '☐', 'acme-dev2', 'H1', '—', 1)], sessions=None, milestones=None,
                  task_columns=False, clones=())
        if not brain_fixture:  # implicit mode: no Session column anywhere
            with open(os.path.join(self.brain, 'execute.md'), 'w', encoding='utf-8') as fh:
                fh.write('# Acme\n\n## 5. Wave map (identity)\n\n| Wave | Tasks | Gate | Skills to load | Base branch | Depends on |\n'
                         '|---|---|---|---|---|---|\n| **W1** | T-W1-1 | — | acme-ctx | main | — |\n\n## 7. Phase prompts\n')
        if flat:  # <root>/ai-brain next to <root>/projects: the brain's parent is the project root
            flat_brain = os.path.join(self.root, 'ai-brain')
            shutil.move(self.brain, flat_brain)
            self.brain = flat_brain
        if env_rows is not None:  # the `### Session environment` table, appended to section 5
            ex = os.path.join(self.brain, 'execute.md')
            text = open(ex, encoding='utf-8').read()
            table = ('\n### Session environment\n\n| Session | Dev | Dev shift | Stack shift | Project id |\n|---|---|---|---|---|\n'
                     + ''.join('| %s | %d | %d | %d | %s |\n' % r for r in env_rows))
            with open(ex, 'w', encoding='utf-8') as fh:
                fh.write(text.replace('\n## 6.', table + '\n## 6.', 1))
        with open(os.path.join(self.brain, 'README.md'), 'w', encoding='utf-8') as fh:
            fh.write(readme or README)
        self.top = os.path.dirname(self.brain) if sub_repo else self.brain  # the brain's git repo
        self.init_repo(self.top, os.path.join(tmp, 'remotes', 'brain.git'))
        if brain_hook:
            h = os.path.join(self.top, '.git', 'hooks', 'pre-push')
            with open(h, 'w') as fh:
                fh.write('#!/bin/sh\nexit 0\n')
            os.chmod(h, 0o755)
        for r in REPOS:
            bare = os.path.join(tmp, 'remotes', r + '.git')
            seed = os.path.join(tmp, 'seed-' + r)
            os.makedirs(seed)
            with open(os.path.join(seed, '.gitignore'), 'w') as fh:
                fh.write('ai-brain\n')
            with open(os.path.join(seed, 'app.txt'), 'w') as fh:
                fh.write('app\n')
            self.init_repo(seed, bare)
            main = os.path.join(self.projects, r)
            sh(tmp, 'git', 'clone', '-q', bare, main)
            sh(main, 'git', 'config', 'user.name', 'Acme Dev')
            sh(main, 'git', 'config', 'user.email', 'dev@acme.example')
            if hook:
                h = os.path.join(main, '.git', 'hooks', 'pre-push')
                with open(h, 'w') as fh:
                    fh.write('#!/bin/sh\nexit 0\n')
                os.chmod(h, 0o755)
            os.symlink('../../ai/ai-brain', os.path.join(main, 'ai-brain'))
            os.makedirs(os.path.join(main, '.claude'))
            with open(os.path.join(main, '.claude', 'settings.local.json'), 'w') as fh:
                fh.write(settings if settings is not None else json.dumps({'env': {'TOKEN': SECRET}}))
            with open(os.path.join(main, '.env.local'), 'w') as fh:
                fh.write('API_KEY=%s\n' % SECRET)
        self.proj = self.root  # the project root the default memory source resolves to (container `c` holds ai/ai-brain and projects)
        if make_cfg:
            self.memory_dir(self.proj, files=not empty_memory)

    def memory_dir(self, proj, files=True):
        d = os.path.join(self.cfg, 'projects', re.sub(r'[^A-Za-z0-9]', '-', proj), 'memory')
        os.makedirs(d, exist_ok=True)
        if files:
            with open(os.path.join(d, 'MEMORY.md'), 'w') as fh:
                fh.write('# memory\n')
        return d

    @staticmethod
    def init_repo(path, bare):
        os.makedirs(os.path.dirname(bare), exist_ok=True)
        sh(path, 'git', 'init', '-q', '-b', 'main')
        sh(path, 'git', 'config', 'user.name', 'Acme Dev')
        sh(path, 'git', 'config', 'user.email', 'dev@acme.example')
        sh(path, 'git', 'add', '-A')
        sh(path, 'git', 'commit', '-q', '-m', 'seed')
        sh(path, 'git', 'init', '-q', '--bare', '-b', 'main', bare)
        sh(path, 'git', 'remote', 'add', 'origin', bare)
        sh(path, 'git', 'push', '-q', '-u', 'origin', 'main')

    def run(self, *args):
        env = {'PATH': os.environ.get('PATH', ''), 'HOME': self.home, 'CLAUDE_CONFIG_DIR': self.cfg,
               'GIT_CONFIG_GLOBAL': getattr(self, 'gconfig', os.devnull), 'GIT_CONFIG_NOSYSTEM': '1'}
        p = subprocess.run([sys.executable, '-B', self.script, '--brain', self.brain] + list(args), capture_output=True,
                           text=True, env=env)
        self.output.append(p.stdout + p.stderr)
        return p.returncode, p.stdout, p.stderr

    def ws(self, s='acme-dev2', *p):
        return os.path.join(self.projects, s, *p)

    def snapshot(self):
        """Every file and symlink of the container, hashed, plus the brain's HEAD."""
        out = {}
        for d, dirs, files in os.walk(self.tmp):
            dirs[:] = [x for x in dirs if x != '.git']
            for n in files + dirs:
                p = os.path.join(d, n)
                if os.path.islink(p):
                    out[p] = 'link:' + os.readlink(p)
                elif os.path.isfile(p):
                    out[p] = hashlib.sha256(open(p, 'rb').read()).hexdigest()
                else:
                    out[p] = 'dir'
        out['HEAD'] = sh(self.brain, 'git', 'rev-parse', 'HEAD')
        return out


def created(fx):
    code, out, err = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(code == 0, 'create exit %s: %s %s' % (code, out, err))
    return out


CASES = []


def root_settings(fx):
    return fx.ws('acme-dev2', '.claude', 'settings.local.json')


def root_key(fx):
    p = root_settings(fx)
    return json.load(open(p)).get('autoMemoryDirectory') if os.path.isfile(p) else None


def clone_settings(fx, r):
    return fx.ws('acme-dev2', r, '.claude', 'settings.local.json')


def tree_stats(fx):
    """bytes and mtime of every file under the session folder, outside the clones' .git."""
    out = {}
    for d, dirs, files in os.walk(fx.ws('acme-dev2')):
        dirs[:] = [x for x in dirs if x != '.git']
        for n in files:
            p = os.path.join(d, n)
            out[p] = (hashlib.sha256(open(p, 'rb').read()).hexdigest(), os.stat(p).st_mtime_ns)
    return out


def make_old(fx):
    """A workspace as 0.26 made it: the key in each clone next to another key, no root .claude."""
    created(fx)
    shutil.rmtree(fx.ws('acme-dev2', '.claude'))
    for r in REPOS:
        with open(clone_settings(fx, r), 'w') as fh:
            json.dump({'env': {'TOKEN': SECRET}, 'autoMemoryDirectory': '/old/%s/memory' % r}, fh)


def case(fn):
    CASES.append(fn)
    return fn


@case
def dry_run_changes_nothing(fx):
    before = fx.snapshot()
    code, out, err = fx.run('--session', 'acme-dev2', '--create')
    need(code == 0 and 'would clone' in out and 'plan only' in out, 'dry run output: %s %s' % (out, err))
    need(os.path.expanduser(fx.cfg) in out and 'trust' in out.lower(), 'plan must name the config dir and the trust step')
    need(fx.snapshot() == before, 'a dry run changed the tree')
    for mode in (('--status',), ('--remove',)):
        fx.run('--session', 'acme-dev2', *mode)
    need(fx.snapshot() == before, 'status/remove without --apply changed the tree')


@case
def create_builds_the_workspace(fx):
    out = created(fx)
    need('trust' in out.lower() and fx.cfg in out, 'result must carry the trust line and config dir')
    for r in REPOS:
        main, d = os.path.join(fx.projects, r), fx.ws('acme-dev2', r)
        need(os.path.isdir(os.path.join(d, '.git')) and os.path.isfile(os.path.join(d, 'app.txt')), r + ' not cloned')
        need(sh(d, 'git', 'config', 'user.name') == 'Acme Dev' and sh(d, 'git', 'config', 'user.email') == 'dev@acme.example', 'identity')
        hook = os.path.join(d, '.git', 'hooks', 'pre-push')
        need(os.access(hook, os.X_OK), 'pre-push hook missing or not executable')
        link = os.path.join(d, 'ai-brain')
        need(os.readlink(link) == '../../../ai/ai-brain', 'symlink depth: %s' % os.readlink(link))
        need(os.path.isdir(link) and os.path.samefile(link, os.path.join(main, 'ai-brain')), 'symlink does not resolve to the brain')
        need(subprocess.run(['git', '-C', d, 'check-ignore', '-q', 'ai-brain'], env=GIT_ENV).returncode == 0, 'ai-brain not ignored')
        need(open(os.path.join(d, '.env.local')).read() == 'API_KEY=%s\n' % SECRET, '.env.local not copied')
        data = json.load(open(os.path.join(d, '.claude', 'settings.local.json')))
        need(data['env']['TOKEN'] == SECRET, 'settings content lost')
        need('autoMemoryDirectory' not in data, 'no clone may carry the memory key: %s' % data)
        excl = open(os.path.join(d, '.git', 'info', 'exclude')).read().split('\n')
        need('.claude/settings.local.json' in excl and '.env.local' in excl, 'exclude entries: %s' % excl)
        need(sh(d, 'git', 'status', '--porcelain') == '', 'fresh workspace must be clean')
    row = '| projects/acme-dev2/ | Session workspace (acme-api, acme-web) | per clone |'
    need(row in open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read(), 'README row missing')
    need(root_key(fx) == fx.memory_dir(fx.proj), 'one link at the session root: %s' % root_key(fx))
    remote = os.path.join(fx.tmp, 'remotes', 'brain.git')
    need(row in sh(remote, 'git', 'show', 'HEAD:README.md'), 'README row not pushed')
    need(sh(fx.brain, 'git', 'rev-parse', 'HEAD') == sh(remote, 'git', 'rev-parse', 'HEAD'), 'brain HEAD differs from remote')
    need(sh(fx.brain, 'git', 'status', '--porcelain') == '', 'brain left dirty')


@case
def second_create_is_idempotent(fx):
    created(fx)
    before = fx.snapshot()
    out = created(fx)
    need(fx.snapshot() == before, 'second create changed the tree')
    need('nothing to commit' in out, 'second create should commit nothing')
    # a missing piece is finished, the rest untouched
    os.unlink(fx.ws('acme-dev2', 'acme-web', '.env.local'))
    created(fx)
    need(os.path.isfile(fx.ws('acme-dev2', 'acme-web', '.env.local')), 'missing .env.local not restored')


@case
def status_reports_each_repo(fx):
    created(fx)
    code, out, err = fx.run('--session', 'acme-dev2', '--status')
    need(code == 0, 'status exit %s' % code)
    for r in REPOS:
        line = next((l for l in out.split('\n') if l.startswith(r + ':')), '')
        for piece in ('branch main', 'clean', 'ahead 0 behind 0', 'hook ok', 'identity ok', 'symlink ok'):
            need(piece in line, '%s: %r missing in %r' % (r, piece, line))
        need('legacy' not in line, 'a clean workspace has no legacy link: %r' % line)
    need('memory: %s · 1 file(s)' % fx.memory_dir(fx.proj) in out, 'root memory line: %s' % out)
    open(fx.ws('acme-dev2', 'acme-api', 'x.txt'), 'w').write('x')
    need('dirty' in fx.run('--session', 'acme-dev2', '--status')[1], 'dirty not reported')


@case
def remove_guards_then_removes(fx):
    created(fx)
    api = fx.ws('acme-dev2', 'acme-api')
    stray = os.path.join(api, 'x.txt')
    open(stray, 'w').write('x')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 1 and 'refused' in out and 'uncommitted' in out and os.path.isdir(api), 'dirty must refuse: %s' % out)
    sh(api, 'git', 'add', 'x.txt')
    sh(api, 'git', 'commit', '-q', '-m', 'local')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 1 and 'unpushed' in out and os.path.isdir(api), 'unpushed must refuse: %s' % out)
    sh(api, 'git', 'push', '-q')
    sh(api, 'git', 'checkout', '-q', '-b', 'feature')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 1 and 'no upstream' in out and os.path.isdir(api), 'no upstream must refuse: %s' % out)
    sh(api, 'git', 'checkout', '-q', 'main')
    sh(api, 'git', 'branch', '-q', '-D', 'feature')
    os.makedirs(os.path.join(fx.ws('acme-dev2'), 'notes'))
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 1 and 'not created' in out, 'foreign content must refuse: %s' % out)
    os.rmdir(os.path.join(fx.ws('acme-dev2'), 'notes'))
    os.makedirs(os.path.join(api, 'node_modules'))
    open(os.path.join(api, 'node_modules', 'a.js'), 'w').write('1')
    open(os.path.join(api, '.git', 'info', 'exclude'), 'a').write('node_modules\n')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove')
    need(code == 0 and 'refused' not in out and 'node_modules' in out and os.path.isdir(api), 'ignored content must be listed, not refuse: %s' % out)
    shutil.rmtree(os.path.join(api, 'node_modules'))
    before = fx.snapshot()
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove')
    need(code == 0 and 'plan only' in out and fx.snapshot() == before, 'remove without --apply must change nothing')
    code, out, err = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('acme-dev2')), 'remove failed: %s %s' % (out, err))
    need(os.path.isdir(os.path.join(fx.projects, 'acme-api')) and os.path.isdir(os.path.join(fx.projects, 'acme-web', '.git')), 'main clones touched')
    need('projects/acme-dev2/' not in open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read(), 'README row left')
    remote = os.path.join(fx.tmp, 'remotes', 'brain.git')
    need('projects/acme-dev2/' not in sh(remote, 'git', 'show', 'HEAD:README.md'), 'row removal not pushed')


@case
def main_session_creates_nothing_and_a_dash_repos_cell_means_every_repo(fx):
    before = fx.snapshot()
    code, out, _ = fx.run('--session', 'acme-dev1', '--create', '--apply')
    need(code == 0 and 'main clones' in out, 'main session: %s' % out)
    code, out, _ = fx.run('--session', 'acme-dev3', '--create')
    need(code == 0 and '2 repo(s)' in out and 'plan only' in out, 'Repos — must mean every repo: %s' % out)
    need(fx.snapshot() == before, 'nothing may be created')


@case
def unknown_and_implicit_sessions_fail(fx):
    code, out, _ = fx.run('--session', 'acme-nope', '--create')
    need(code == 1 and 'unknown session' in out, 'unknown session: %s' % out)
    code, _, _ = fx.run('--session', 'acme-dev2')
    need(code == 64, 'missing mode must be a usage error')


@case
def implicit_plan_fails(fx):
    code, out, _ = fx.run('--session', 'acme-dev2', '--create')
    need(code == 1 and 'implicit' in out, 'implicit plan: %s' % out)


@case
def missing_hook_refuses_before_creating(fx):
    before = fx.snapshot()
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(code == 1 and 'pre-push' in out and fx.snapshot() == before, 'missing hook: %s' % out)


@case
def dry_run_prints_the_full_plan_and_marks_a_missing_hook(fx):
    before = fx.snapshot()
    code, out, _ = fx.run('--session', 'acme-dev2', '--create')
    need(code == 1 and 'would clone' in out and 'plan only' in out and 'Trust:' in out, 'plan must appear: %s' % out)
    need(out.count('would refuse') == len(REPOS) and out.count('no pre-push hook') == len(REPOS), 'each problem once: %s' % out)
    need(out.rindex('would refuse') < out.index('Trust:'), 'order: %s' % out)
    need(fx.snapshot() == before, 'a dry run changed the tree')
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(code == 1 and out.count('no pre-push hook') == len(REPOS) and 'would clone' not in out, 'apply refuses once each: %s' % out)


@case
def memory_link_degrades_with_a_warning(fx):
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(code == 0 and 'warning: memory link left out' in out, 'missing projects dir must warn: %s' % out)
    data = json.load(open(fx.ws('acme-dev2', 'acme-api', '.claude', 'settings.local.json')))
    need('autoMemoryDirectory' not in data and data['env']['TOKEN'] == SECRET, 'no key expected, content kept')
    need(root_key(fx) is None and not os.path.exists(root_settings(fx)), 'no key at the root either')
    for piece in (fx.cfg, '--memory-from', 'CLAUDE_CONFIG_DIR', os.path.join(fx.cfg, 'projects')):
        need(piece in out, 'warning must carry %r: %s' % (piece, out))
    need('memory: not set' in fx.run('--session', 'acme-dev2', '--status')[1], 'status must say not set')


@case
def invalid_settings_json_warns_without_echo(fx):
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(code == 0 and 'not valid JSON' in out, 'invalid JSON must warn: %s' % out)
    need(open(fx.ws('acme-dev2', 'acme-api', '.claude', 'settings.local.json')).read() == '{ %s,' % SECRET, 'file must be copied untouched')


@case
def a_key_copied_from_the_main_clone_is_removed_from_the_clones(fx):
    out = created(fx)
    for r in REPOS:
        data = json.load(open(clone_settings(fx, r)))
        need('autoMemoryDirectory' not in data and data['env']['TOKEN'] == SECRET, 'clone key must go, the rest stay: %s' % data)
    need(os.path.join(fx.cfg, 'elsewhere', 'memory') in out and 'remove' in out, 'the removed value must be printed: %s' % out)
    need(root_key(fx) == fx.memory_dir(fx.proj), 'the root link comes from the project, not the clone key: %s' % root_key(fx))


@case
def empty_memory_warns_and_writes_no_key(fx):
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(code == 0 and 'warning: memory link left out' in out, 'empty memory must warn: %s' % out)
    need(fx.memory_dir(fx.proj, files=False) in out and '--memory-from' in out and 'CLAUDE_CONFIG_DIR' in out, 'warning text: %s' % out)
    need(not os.path.exists(root_settings(fx)) and not any('autoMemoryDirectory' in open(clone_settings(fx, r)).read() for r in REPOS),
         'no key anywhere')


@case
def the_source_projects_own_key_is_the_target(fx):
    elsewhere = os.path.join(fx.cfg, 'elsewhere', 'memory')
    os.makedirs(elsewhere)
    open(os.path.join(elsewhere, 'a.md'), 'w').write('a')
    os.makedirs(os.path.join(fx.proj, '.claude'))
    json.dump({'autoMemoryDirectory': elsewhere}, open(os.path.join(fx.proj, '.claude', 'settings.local.json'), 'w'))
    created(fx)
    need(root_key(fx) == elsewhere, 'the project key must win: %s' % root_key(fx))


@case
def default_memory_source_is_the_project_root_in_the_container_layout(fx):
    wrong = fx.memory_dir(os.path.join(fx.root, 'ai'))  # the brain's parent also holds memory: it must not win
    created(fx)
    need(root_key(fx) == fx.memory_dir(fx.root) and root_key(fx) != wrong, 'container layout: memory of the project root: %s' % root_key(fx))


@case
def default_memory_source_is_the_brains_parent_in_the_flat_layout(fx):
    created(fx)
    need(os.path.basename(fx.brain) == 'ai-brain' and os.path.dirname(fx.brain) == fx.root, 'flat fixture')
    need(root_key(fx) == fx.memory_dir(fx.root), 'flat layout: memory of the brain parent: %s' % root_key(fx))


@case
def memory_from_replaces_and_without_it_the_root_key_is_kept(fx):
    created(fx)
    first = fx.memory_dir(fx.proj)
    other_proj = os.path.join(fx.tmp, 'other-project')
    os.makedirs(other_proj)
    other = fx.memory_dir(other_proj)
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply', '--memory-from', other_proj)
    need(code == 0 and root_key(fx) == other and first + ' -> ' + other in out, 'replace with old -> new: %s' % out)
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(code == 0 and root_key(fx) == other and 'memory link kept' in out and 'kept memory folder' not in out, 'sticky key: %s' % out)
    os.unlink(os.path.join(other, 'MEMORY.md'))
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(root_key(fx) == other and 'warning: the kept memory folder %s is missing or empty' % other in out, 'a kept key with an empty folder must warn: %s' % out)
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply', '--memory-from', fx.proj)
    need(root_key(fx) == first and 'already set' not in out, 'back to the project: %s' % out)
    need('already set' in fx.run('--session', 'acme-dev2', '--create', '--apply', '--memory-from', fx.proj)[1], 'equal key: already set')


@case
def repair_fixes_an_old_workspace_once(fx):
    make_old(fx)
    before, stats = fx.snapshot(), tree_stats(fx)
    code, out, _ = fx.run('--session', 'acme-dev2', '--repair')
    need(code == 0 and out.rstrip().split('\n')[-1] == 'repair: 3 change(s) pending (add --apply)', 'dry run summary: %s' % out)
    need(fx.snapshot() == before, 'repair dry run wrote something')
    code, out, _ = fx.run('--session', 'acme-dev2', '--repair', '--apply')
    need(code == 0 and out.rstrip().split('\n')[-1] == 'repair: 3 change(s)', 'apply summary: %s' % out)
    for r in REPOS:
        need(json.load(open(clone_settings(fx, r))) == {'env': {'TOKEN': SECRET}}, 'key removed, other key intact in ' + r)
        need('/old/%s/memory' % r in out, 'removed value printed')
    need(root_key(fx) == fx.memory_dir(fx.proj), 'root link written')
    after, stats = fx.snapshot(), tree_stats(fx)
    code, out, _ = fx.run('--session', 'acme-dev2', '--repair', '--apply')
    need(code == 0 and out.rstrip().split('\n')[-1] == 'repair: nothing to change', 'second run: %s' % out)
    need(fx.snapshot() == after and tree_stats(fx) == stats, 'second repair changed a byte or an mtime')
    need('Trust:' in out and fx.ws('acme-dev2') in out, 'trust line with the real path: %s' % out)


@case
def repair_without_a_workspace_exits_1_and_skips_missing_clones(fx):
    code, out, _ = fx.run('--session', 'acme-dev2', '--repair', '--apply')
    need(code == 1 and 'run --create' in out and not os.path.exists(fx.ws('acme-dev2')), 'missing workspace: %s' % out)
    make_old(fx)
    shutil.rmtree(fx.ws('acme-dev2', 'acme-web'))
    code, out, _ = fx.run('--session', 'acme-dev2', '--repair', '--apply')
    need(code == 0 and 'warning' in out and 'acme-web' in out and not os.path.exists(fx.ws('acme-dev2', 'acme-web')), 'skip: %s' % out)
    need('autoMemoryDirectory' not in open(clone_settings(fx, 'acme-api')).read(), 'the present clone is repaired')


@case
def status_flags_a_legacy_link_and_remove_allows_the_root_claude(fx):
    make_old(fx)
    out = fx.run('--session', 'acme-dev2', '--status')[1]
    need(out.count('legacy memory link (run --repair)') == len(REPOS) and 'memory: not set' in out, 'legacy status: %s' % out)
    fx.run('--session', 'acme-dev2', '--repair', '--apply')
    need('legacy' not in fx.run('--session', 'acme-dev2', '--status')[1], 'legacy flag must clear')
    need(os.path.isdir(fx.ws('acme-dev2', '.claude')), 'root .claude expected')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove')
    need(code == 0 and '.claude' in out and 'refused' not in out, 'dry remove lists .claude: %s' % out)
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('acme-dev2')), 'remove with root .claude: %s' % out)
    created(fx)
    open(fx.ws('acme-dev2', 'stray.txt'), 'w').write('x')
    need('refused: stray.txt' in fx.run('--session', 'acme-dev2', '--remove', '--apply')[1], 'other entries still refuse')


@case
def remove_refuses_a_root_claude_that_holds_more_than_the_memory_link(fx):
    created(fx)
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove')
    need(code == 0 and '.claude/settings.local.json' in out and 'refused' not in out, 'settings only: listed, not refused: %s' % out)
    open(fx.ws('acme-dev2', '.claude', 'notes.md'), 'w').write('keep me')
    for flag in ((), ('--apply',)):
        code, out, _ = fx.run('--session', 'acme-dev2', '--remove', *flag)
        need(code == 1 and 'refused: .claude/notes.md: not created by session-workspace' in out, 'extra entry must refuse: %s' % out)
    need(os.path.isfile(fx.ws('acme-dev2', '.claude', 'notes.md')), 'nothing may be deleted')


@case
def a_brain_given_through_a_clone_symlink_does_not_make_the_clone_the_project_root(fx):
    fx.brain = os.path.join(fx.projects, 'acme-api', 'ai-brain')
    need(os.path.islink(fx.brain), 'fixture: the clone links the brain')
    created(fx)
    need(root_key(fx) == fx.memory_dir(fx.root), 'project root is the container: %s' % root_key(fx))


@case
def memory_source_falls_back_to_the_brains_parent_when_the_common_folder_is_above_the_home(fx):
    fx.home = os.path.join(fx.root, 'h')
    os.makedirs(fx.home)
    ai_mem = fx.memory_dir(os.path.join(fx.root, 'ai'))
    created(fx)
    need(root_key(fx) == ai_mem, 'common folder above the home: the brain parent: %s' % root_key(fx))


@case
def a_settings_symlink_is_never_written_through(fx):
    make_old(fx)
    outside = os.path.join(fx.tmp, 'outside.json')
    open(outside, 'w').write('{"keep": 1}\n')
    ghost = os.path.join(fx.tmp, 'ghost.json')
    os.makedirs(fx.ws('acme-dev2', '.claude'))
    os.symlink(outside, root_settings(fx))
    os.unlink(clone_settings(fx, 'acme-api'))
    os.symlink(outside, clone_settings(fx, 'acme-api'))
    os.unlink(clone_settings(fx, 'acme-web'))
    os.symlink(ghost, clone_settings(fx, 'acme-web'))
    code, out, _ = fx.run('--session', 'acme-dev2', '--repair', '--apply')
    need(open(outside).read() == '{"keep": 1}\n', 'symlink target changed: %s' % out)
    need(not os.path.lexists(ghost) and 'warning' in out and 'symlink' in out, 'dangling target created or no warning: %s' % out)
    os.unlink(root_settings(fx))
    os.symlink(ghost, root_settings(fx))
    fx.run('--session', 'acme-dev2', '--repair', '--apply')
    need(not os.path.lexists(ghost), 'dangling root symlink was written through')


@case
def a_read_only_settings_file_warns_and_repair_carries_on(fx):
    if hasattr(os, 'geteuid') and os.geteuid() == 0:
        return
    make_old(fx)
    os.makedirs(fx.ws('acme-dev2', '.claude'))
    json.dump({'other': 1}, open(root_settings(fx), 'w'))
    os.chmod(root_settings(fx), 0o444)
    code, out, _ = fx.run('--session', 'acme-dev2', '--repair', '--apply')
    os.chmod(root_settings(fx), 0o644)
    need(code == 1 and 'Traceback' not in out and 'warning' in out and root_settings(fx) in out, 'warning naming the file, exit 1: %s' % out)
    need(out.rstrip().split('\n')[-1].startswith('repair:'), 'summary still printed: %s' % out)
    need('autoMemoryDirectory' not in open(clone_settings(fx, 'acme-api')).read(), 'the rest carries on')


@case
def a_dangling_settings_or_env_link_in_a_clone_is_not_copied_through(fx):
    created(fx)
    ghost, ghost_env = os.path.join(fx.tmp, 'outside', 'ghost.json'), os.path.join(fx.tmp, 'outside', 'ghost.env')
    os.makedirs(os.path.dirname(ghost))
    os.unlink(clone_settings(fx, 'acme-api'))
    os.symlink(ghost, clone_settings(fx, 'acme-api'))
    env_path = fx.ws('acme-dev2', 'acme-web', '.env.local')
    os.unlink(env_path)
    os.symlink(ghost_env, env_path)
    fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(not os.path.lexists(ghost) and not os.path.lexists(ghost_env), 'copy was written through a dangling link')
    need(os.path.islink(clone_settings(fx, 'acme-api')) and os.path.islink(env_path), 'the links must stay links')


@case
def a_settings_directory_in_the_root_claude_is_refused_and_an_empty_one_is_worded(fx):
    created(fx)
    os.unlink(root_settings(fx))
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove')
    need(code == 0 and '.claude/ (empty) goes with the folder' in out and 'memory link' not in out, 'empty wording: %s' % out)
    os.mkdir(root_settings(fx))
    for flag in ((), ('--apply',)):
        code, out, _ = fx.run('--session', 'acme-dev2', '--remove', *flag)
        need(code == 1 and 'refused: .claude/settings.local.json: not created by session-workspace' in out, 'directory must refuse: %s' % out)
    need(os.path.isdir(root_settings(fx)), 'nothing may be deleted')


@case
def remove_lists_ignored_content_and_removes(fx):
    created(fx)
    api = fx.ws('acme-dev2', 'acme-api')
    os.makedirs(os.path.join(api, 'node_modules'))
    open(os.path.join(api, 'node_modules', 'a.js'), 'w').write('1')
    open(os.path.join(api, '.git', 'info', 'exclude'), 'a').write('node_modules\n')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove')
    need(code == 0 and 'acme-api' in out and 'node_modules' in out and 'refused' not in out, 'plan must list it: %s' % out)
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 0 and 'node_modules' in out and not os.path.exists(fx.ws('acme-dev2')), 'apply must list and remove: %s' % out)
    open(os.path.join(fx.projects, 'acme-api', 'x.txt'), 'w').write('x')


@case
def path_cell_is_refused_and_nothing_written(fx):
    for n, cell in enumerate(('../acme-web', '.', '..', 'sub/acme-web', '/tmp/acme-web')):
        d = os.path.join(fx.tmp, 'p%d' % n)
        os.makedirs(d)
        f = Fx(fx.script, d, sessions=[('acme-dev2', 'Q', 'acme-api, ' + cell, 'own', 'acme-quoter')] + SESSIONS[1:])
        before = f.snapshot()
        code, out, _ = f.run('--session', 'acme-dev2', '--create', '--apply')
        need(code == 1 and 'bare folder name' in out and 'session-plan' not in out, 'cell %r: %s' % (cell, out))
        need(f.snapshot() == before, 'nothing may be written for %r' % cell)
        need(not os.path.exists(f.ws('acme-dev2')), 'workspace created for %r' % cell)


@case
def spanish_readme_header_gets_a_spanish_row(fx):
    created(fx)
    text = open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read()
    need('| projects/acme-dev2/ | Workspace de sesión (acme-api, acme-web) | por clone |' in text, 'row: %s' % text)
    need(sh(fx.brain, 'git', 'log', '-1', '--format=%s').startswith('docs: workspace row'), 'no commit')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 0 and 'projects/acme-dev2/' not in open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read(), 'row not removed: %s' % out)


@case
def english_readme_header_gets_an_english_row(fx):
    created(fx)
    text = open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read()
    need('| projects/acme-dev2/ | Session workspace (acme-api, acme-web) | per clone |' in text, 'row: %s' % text)


@case
def status_hook_missing_when_hookspath_holds_no_pre_push(fx):
    created(fx)
    api = fx.ws('acme-dev2', 'acme-api')
    os.makedirs(os.path.join(api, 'emptyhooks'))
    sh(api, 'git', 'config', '--local', 'core.hooksPath', 'emptyhooks')
    os.remove(os.path.join(api, '.git', 'hooks', 'pre-push'))
    code, out, _ = fx.run('--session', 'acme-dev2', '--status')
    need('acme-api' in out and 'hook missing' in out.split('acme-web')[0], 'hooksPath without pre-push must say missing: %s' % out)


@case
def remove_refuses_work_that_is_on_no_remote(fx):
    created(fx)
    api = fx.ws('acme-dev2', 'acme-api')
    sh(api, 'git', 'checkout', '-q', '--detach')
    sh(api, 'git', 'commit', '-q', '--allow-empty', '-m', 'w')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 1 and '1 commits are on no remote' in out and os.path.isdir(api), 'detached commit must refuse: %s' % out)
    sh(api, 'git', 'checkout', '-q', 'main')
    sh(api, 'git', 'reflog', 'expire', '--expire=now', '--all')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove')
    need(code == 0 and 'refused' not in out, 'everything pushed must not refuse: %s' % out)
    open(os.path.join(api, 'README.md'), 'a').write('more\n')
    sh(api, 'git', 'stash', '-q', '-u')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 1 and 'acme-api: 1 stashes' in out and 'on no remote' not in out and os.path.isdir(api), 'stash must refuse: %s' % out)
    sh(api, 'git', 'stash', 'drop', '-q')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('acme-dev2')), 'pushed control must remove: %s' % out)


@case
def uncommitted_refusal_shows_the_full_path(fx):
    created(fx)
    api = fx.ws('acme-dev2', 'acme-api')
    os.makedirs(os.path.join(api, 'pkg', 'sub'))
    f = os.path.join(api, 'pkg', 'sub', 'a.txt')
    open(f, 'w').write('1\n')
    sh(api, 'git', 'add', 'pkg')
    sh(api, 'git', 'commit', '-q', '-m', 'sub')
    sh(api, 'git', 'push', '-q')
    open(f, 'a').write('2\n')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove')
    need(code == 1 and 'uncommitted change: pkg/sub/a.txt' in out, 'first entry must keep its full path: %s' % out)


@case
def hook_must_be_the_one_git_runs_and_executable(fx):
    created(fx)
    api = fx.ws('acme-dev2', 'acme-api')
    hook = os.path.join(api, '.git', 'hooks', 'pre-push')
    os.makedirs(os.path.join(api, 'emptyhooks'))
    sh(api, 'git', 'config', '--local', 'core.hooksPath', 'emptyhooks')
    code, out, _ = fx.run('--session', 'acme-dev2', '--status')
    need('hook missing' in out.split('acme-web')[0], 'hooksPath must hide .git/hooks: %s' % out)
    sh(api, 'git', 'config', '--local', '--unset', 'core.hooksPath')
    os.chmod(hook, 0o644)
    code, out, _ = fx.run('--session', 'acme-dev2', '--status')
    need('hook missing' in out.split('acme-web')[0], 'non-executable hook must say missing: %s' % out)
    main_hook = os.path.join(fx.projects, 'acme-web', '.git', 'hooks', 'pre-push')
    shutil.rmtree(fx.ws('acme-dev2'))
    os.chmod(main_hook, 0o644)
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(code == 1 and 'no pre-push hook' in out and not os.path.exists(fx.ws('acme-dev2')), 'non-executable main hook: %s' % out)


@case
def global_hookspath_counts_as_the_hook(fx):
    hooks = os.path.join(fx.tmp, 'globalhooks')
    os.makedirs(hooks)
    with open(os.path.join(hooks, 'pre-push'), 'w') as fh:
        fh.write('#!/bin/sh\nexit 0\n')
    os.chmod(os.path.join(hooks, 'pre-push'), 0o755)
    for r in ('acme-api', 'acme-web'):
        os.remove(os.path.join(fx.projects, r, '.git', 'hooks', 'pre-push'))
    fx.gconfig = os.path.join(fx.tmp, 'gitconfig')
    with open(fx.gconfig, 'w') as fh:
        fh.write('[core]\n\thooksPath = %s\n' % hooks)
    out = created(fx)
    need('skip pre-push copy: core.hooksPath comes from the global or system config' in out, 'create must say so: %s' % out)
    code, out, _ = fx.run('--session', 'acme-dev2', '--status')
    need(code == 0 and 'hook ok' in out and 'hook missing' not in out, 'status must say hook ok: %s' % out)


@case
def ignored_hooks_folder_leaves_the_clone_unprotected(fx):
    api = os.path.join(fx.projects, 'acme-api')
    hk = os.path.join(api, '.husky', '_')
    os.makedirs(hk)
    for n, body in (('pre-push', '#!/bin/sh\nexit 0\n'), ('.gitignore', '*\n')):
        open(os.path.join(hk, n), 'w').write(body)
    os.chmod(os.path.join(hk, 'pre-push'), 0o755)
    sh(api, 'git', 'config', '--local', 'core.hooksPath', '.husky/_')
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply')
    dest = fx.ws('acme-dev2', 'acme-api')
    need(code == 1 and 'error: %s: the clone is unprotected' % dest in out, 'create must exit 1 naming the clone: %s' % out)
    need(os.path.isdir(fx.ws('acme-dev2', 'acme-web', '.git')), 'every repo must still be processed')
    code, out, _ = fx.run('--session', 'acme-dev2', '--status')
    need('hook missing' in out.split('acme-web')[0], 'status must say hook missing: %s' % out)
    os.makedirs(os.path.join(dest, '.husky', '_'))
    shutil.copy(os.path.join(hk, 'pre-push'), os.path.join(dest, '.husky', '_', 'pre-push'))
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(code == 0 and 'unprotected' not in out, 'second create must exit 0 once the folder is there: %s' % out)


@case
def tilde_hookspath_is_a_hook_git_runs(fx):
    os.makedirs(os.path.join(fx.home, 'hk'))
    hook = os.path.join(fx.home, 'hk', 'pre-push')
    open(hook, 'w').write('#!/bin/sh\nexit 0\n')
    os.chmod(hook, 0o755)
    sh(os.path.join(fx.projects, 'acme-api'), 'git', 'config', '--local', 'core.hooksPath', '~/hk')
    out = created(fx)
    code, out, _ = fx.run('--session', 'acme-dev2', '--status')
    need(code == 0 and 'hook missing' not in out, 'tilde hooksPath must count: %s' % out)


@case
def remote_tag_on_an_off_branch_commit_does_not_refuse_remove(fx):
    created(fx)
    api = fx.ws('acme-dev2', 'acme-api')
    sh(api, 'git', 'checkout', '-q', '--detach')
    sh(api, 'git', 'commit', '-q', '--allow-empty', '-m', 'tagged')
    sh(api, 'git', 'tag', 'v1')
    sh(api, 'git', 'push', '-q', 'origin', 'v1')
    sh(api, 'git', 'checkout', '-q', 'main')
    sh(api, 'git', 'reflog', 'expire', '--expire=now', '--all')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 0 and 'refused' not in out and not os.path.exists(fx.ws('acme-dev2')), 'a remote tag must not refuse: %s' % out)


@case
def copied_settings_are_ignored_without_a_memory_link(fx):
    out = created(fx)
    need('memory link left out' in out, 'memory link must be left out: %s' % out)
    api = fx.ws('acme-dev2', 'acme-api')
    need(os.path.isfile(os.path.join(api, '.claude', 'settings.local.json')), 'settings must be copied')
    need(sh(api, 'git', 'status', '--porcelain') == '', 'settings must not show as untracked')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('acme-dev2')), 'remove must not refuse on .claude/: %s' % out)


@case
def identity_from_an_include_that_misses_the_clone_is_an_error(fx):
    main = os.path.join(fx.projects, 'acme-api')
    for k in ('user.name', 'user.email'):
        sh(main, 'git', 'config', '--local', '--unset', k)
    inc = os.path.join(fx.tmp, 'identity.inc')
    open(inc, 'w').write('[user]\n\tname = Acme Dev\n\temail = dev@acme.example\n')
    fx.gconfig = os.path.join(fx.tmp, 'gitconfig')
    open(fx.gconfig, 'w').write('[includeIf "gitdir:%s/"]\n\tpath = %s\n' % (main, inc))
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply')
    dest = fx.ws('acme-dev2', 'acme-api')
    need(code == 1 and 'error: %s: its identity differs' % dest in out, 'create must exit 1: %s' % out)
    need(os.path.isdir(fx.ws('acme-dev2', 'acme-web', '.git')), 'every repo must still be processed')
    sh(dest, 'git', 'config', '--local', 'user.name', 'Acme Dev')
    sh(dest, 'git', 'config', '--local', 'user.email', 'dev@acme.example')
    code, out, _ = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(code == 0 and 'identity differs' not in out, 'second create must exit 0: %s' % out)


@case
def create_dest_that_is_a_file_is_reported(fx):
    os.makedirs(fx.ws('acme-dev2'))
    open(fx.ws('acme-dev2', 'acme-api'), 'w').write('x')
    code, out, err = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(code == 1 and 'exists and is not a clone' in out and 'Traceback' not in err, 'file dest: %s %s' % (out, err))
    need(os.path.isfile(fx.ws('acme-dev2', 'acme-api')) and not os.path.exists(fx.ws('acme-dev2', 'acme-web')), 'nothing may be written')


@case
def exclude_closes_its_file_handle(fx):
    import gc
    import warnings
    spec = importlib.util.spec_from_file_location('sw_mod', fx.script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    repo = os.path.join(fx.tmp, 'ex')
    os.makedirs(repo)
    sh(repo, 'git', 'init', '-q')
    mod.exclude(repo, 'a.txt')
    with warnings.catch_warnings(record=True) as rec:
        warnings.simplefilter('always')
        mod.exclude(repo, 'b.txt')
        gc.collect()
    need(not [w for w in rec if issubclass(w.category, ResourceWarning)], 'exclude leaked a file handle')
    need(open(os.path.join(repo, '.git', 'info', 'exclude')).read().split('\n').count('b.txt') == 1, 'entry missing')


ENV_ROWS = [('acme-dev1', 1, 0, 0, 'acme'), ('acme-dev2', 2, 100, 1000, 'acme-dev2'), ('acme-dev3', 3, 200, 2000, 'acme-dev3')]


@case
def create_writes_the_session_env(fx):
    created(fx)
    env = open(fx.ws('acme-dev2', '.session-env'), encoding='utf-8').read().split('\n')
    for kv in ('SESSION_NAME=acme-dev2', 'SESSION_DEV=2', 'SESSION_DEV_SHIFT=100', 'SESSION_STACK_SHIFT=1000',
               'SESSION_PROJECT_ID=acme-dev2', 'SESSION_PREVIEW=acme-quoter'):
        need(kv in env, '%s missing in .session-env: %s' % (kv, env))
    doc = open(fx.ws('acme-dev2', 'SESSION-ENV.md'), encoding='utf-8').read()
    need('. ../.session-env' in doc and 'acme-dev2' in doc and 'never starts containers' in doc, 'SESSION-ENV.md: %s' % doc)
    for form in ('$((<base port> + SESSION_DEV_SHIFT))', '$((<base port> + SESSION_STACK_SHIFT))', '${SESSION_PROJECT_ID}'):
        need(form in doc, 'standard form %s missing in SESSION-ENV.md' % form)
    for r in REPOS:
        need(sh(fx.ws('acme-dev2', r), 'git', 'status', '--porcelain') == '', 'a versioned tree changed in ' + r)
    code, out, _ = fx.run('--session', 'acme-dev2', '--status')
    need(code == 0 and 'env: .session-env ok · dev 2 · dev shift 100 · stack shift 1000 · project acme-dev2' in out, 'status: %s' % out)
    before = fx.snapshot()
    created(fx)
    need(fx.snapshot() == before, 'second create rewrote the env files')
    with open(fx.ws('acme-dev2', '.session-env'), 'a', encoding='utf-8') as fh:
        fh.write('SESSION_DEV=9\n')
    need('differs from the plan' in fx.run('--session', 'acme-dev2', '--status')[1], 'a changed env file must be reported')
    created(fx)
    need(fx.snapshot() == before, 'create must restore the env file')
    code, out, err = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('acme-dev2')), 'remove with env files: %s %s' % (out, err))


# a backtick form: the cell parser drops the backticks of a pure `id` cell (markdown code span), so the injected one keeps a `;`
BAD_ENV_VALUES = ('x; touch pwned', '$(id)', 'x;`id`', 'a b', 'x\nid', '-rf', '.hidden', "a'b", 'a&b')


@case
def unsafe_project_id_or_preview_refuses_and_writes_no_env(fx):
    ex = os.path.join(fx.brain, 'execute.md')
    orig = open(ex, encoding='utf-8').read()
    table_row = '| acme-dev2 | 2 | 100 | 1000 | acme-dev2 |'
    need(table_row in orig, 'fixture env row not found')
    pwned = os.path.join(fx.ws('acme-dev2'), 'pwned')
    for col, good in (('project_id', 'acme-dev2'), ('preview', 'acme-quoter')):
        for bad in BAD_ENV_VALUES:
            if '\n' in bad:
                continue  # a table cell cannot hold a newline; the regex refuses it (\Z) and the plan parser never yields one
            text = orig.replace(table_row, '| acme-dev2 | 2 | 100 | 1000 | %s |' % bad) if col == 'project_id' \
                else orig.replace('| acme-quoter |', '| %s |' % bad, 1)
            need(text != orig, 'could not inject %r into %s' % (bad, col))
            with open(ex, 'w', encoding='utf-8') as fh:
                fh.write(text)
            sh(fx.brain, 'git', 'commit', '-q', '-am', 'bad value')
            code, out, err = fx.run('--session', 'acme-dev2', '--create', '--apply')
            need(code != 0 and 'not a plain identifier' in out + err,
                 '%s=%r: exit %s, output %r' % (col, bad, code, out + err))
            need(not os.path.exists(fx.ws('acme-dev2', '.session-env')) and not os.path.exists(pwned),
                 '%s=%r left a .session-env or ran the value' % (col, bad))
    with open(ex, 'w', encoding='utf-8') as fh:
        fh.write(orig)
    sh(fx.brain, 'git', 'commit', '-q', '-am', 'good value')
    for good in ('acme.dev_2-x', 'A1'):
        with open(ex, 'w', encoding='utf-8') as fh:
            fh.write(orig.replace(table_row, '| acme-dev2 | 2 | 100 | 1000 | %s |' % good, 1))
        sh(fx.brain, 'git', 'commit', '-q', '-am', 'plain value')
        created(fx)
        need(('SESSION_PROJECT_ID=%s' % good) in open(fx.ws('acme-dev2', '.session-env'), encoding='utf-8').read().split('\n'),
             'plain value %s not written' % good)
        fx.run('--session', 'acme-dev2', '--remove', '--apply')


@case
def no_env_row_warns_and_writes_no_file(fx):
    out = created(fx)
    need('no environment row' in out and not os.path.exists(fx.ws('acme-dev2', '.session-env'))
         and not os.path.exists(fx.ws('acme-dev2', 'SESSION-ENV.md')), 'no row: %s' % out)
    need('env: no environment row' in fx.run('--session', 'acme-dev2', '--status')[1], 'status must say no row')


HF = 'acme-hotfix'
HF_SESSIONS = SESSIONS + [(HF, 'Hotfixes', 'all', 'hotfix', 'acme-hotfix')]
HF_ENV_ROWS = ENV_ROWS + [(HF, 9, 900, 9000, 'acme-hotfix')]
HF_CFG = {'sessions': HF_SESSIONS, 'env_rows': HF_ENV_ROWS}


def hf_created(fx):
    code, out, err = fx.run('--session', HF, '--create', '--apply')
    need(code == 0, 'hotfix create exit %s: %s %s' % (code, out, err))
    return out


@case
def hotfix_create(fx):
    out = hf_created(fx)
    need('trust' in out.lower() and fx.cfg in out, 'result must carry the trust line and config dir')
    for r in REPOS:
        main, d = os.path.join(fx.projects, r), fx.ws(HF, r)
        need(os.path.isdir(os.path.join(d, '.git')) and os.path.isfile(os.path.join(d, 'app.txt')), r + ' not cloned')
        need(sh(d, 'git', 'config', 'user.name') == 'Acme Dev' and sh(d, 'git', 'config', 'user.email') == 'dev@acme.example', 'identity')
        need(os.access(os.path.join(d, '.git', 'hooks', 'pre-push'), os.X_OK), 'pre-push hook missing or not executable')
        link = os.path.join(d, 'ai-brain')
        need(os.readlink(link) == '../../../ai/ai-brain' and os.path.samefile(link, os.path.join(main, 'ai-brain')), 'brain link: %s' % os.readlink(link))
        need(sh(d, 'git', 'status', '--porcelain') == '', 'fresh workspace must be clean')
        need('autoMemoryDirectory' not in json.load(open(os.path.join(d, '.claude', 'settings.local.json'))), 'no clone may carry the memory key')
    need(json.load(open(fx.ws(HF, '.claude', 'settings.local.json'))).get('autoMemoryDirectory') == fx.memory_dir(fx.proj),
         'one memory link at the session root')
    env = open(fx.ws(HF, '.session-env'), encoding='utf-8').read().split('\n')
    for kv in ('SESSION_NAME=acme-hotfix', 'SESSION_DEV=9', 'SESSION_DEV_SHIFT=900', 'SESSION_STACK_SHIFT=9000',
               'SESSION_PROJECT_ID=acme-hotfix'):
        need(kv in env, '%s missing in .session-env: %s' % (kv, env))
    need('| projects/acme-hotfix/ | Session workspace (acme-api, acme-web) | per clone |'
         in open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read(), 'README row missing')
    need(sh(fx.brain, 'git', 'status', '--porcelain') == '', 'brain left dirty')


@case
def hotfix_create_dry(fx):
    before = fx.snapshot()
    code, out, err = fx.run('--session', HF, '--create')
    need(code == 0 and 'would clone' in out and 'plan only' in out, 'dry run output: %s %s' % (out, err))
    need(fx.snapshot() == before and not os.path.exists(fx.ws(HF)), 'a dry run created or changed something')


@case
def hotfix_status_remove_repair_refresh(fx):
    hf_created(fx)
    code, out, err = fx.run('--session', HF, '--status')
    need(code == 0 and 'env: .session-env ok · dev 9 · dev shift 900 · stack shift 9000 · project acme-hotfix' in out, 'status: %s %s' % (out, err))
    code, out, err = fx.run('--session', HF, '--repair', '--apply')
    need(code == 0 and out.rstrip().split('\n')[-1] == 'repair: nothing to change', 'repair: %s %s' % (out, err))
    code, out, err = fx.run('--session', HF, '--refresh')
    need(code == 1 and '--refresh is for the planner' in out, 'refresh must answer as for a dev: %s %s' % (out, err))
    before = fx.snapshot()
    need(fx.run('--session', HF, '--remove')[0] == 0 and fx.snapshot() == before, 'remove without --apply changed the tree')
    code, out, err = fx.run('--session', HF, '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws(HF)), 'remove: %s %s' % (out, err))
    need('projects/acme-hotfix/' not in open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read(), 'README row not dropped')


@case
def hotfix_migrate_refused(fx):
    before = fx.snapshot()
    code, out, err = fx.run('--session', HF, '--migrate', '--apply')
    need(code == 1 and 'a hotfix session never worked in the originals: nothing to migrate' in out, 'migrate: %s %s' % (code, out + err))
    need(fx.snapshot() == before, 'a refused migrate changed the tree')


@case
def hotfix_unknown_session_lists_hotfix(fx):
    code, out, err = fx.run('--status', '--session', 'acme-nope')
    need(code == 1 and 'unknown session acme-nope (known: ' in out + err and 'acme-hotfix' in (out + err).split('known:')[1], 'known list: %s %s' % (out, err))


@case
def hotfix_no_env_row(fx):
    # the plan (session_plan) makes a hotfix session without an environment row an error, so there is no folder to build
    code, out, err = fx.run('--session', HF, '--create', '--apply')
    need(code == 1 and 'has no row in the Session environment table' in out + err, 'no env row: %s %s' % (code, out + err))
    need(not os.path.exists(fx.ws(HF)) and not os.path.exists(fx.ws(HF, '.session-env')), 'nothing may be created')


@case
def create_clones_every_project_repo_by_default(fx):
    created(fx)
    for r in REPOS:
        need(os.path.isfile(fx.ws('acme-dev2', r, 'app.txt')), r + ' not cloned for a session with Repos all')


PLANNER = ('acme-planner', 'Planning', '—', 'planner', '—')
PSESSIONS = SESSIONS + [PLANNER]
PCFG = {'sessions': PSESSIONS, 'brain_hook': True}


def pcreated(fx, *extra):
    code, out, err = fx.run('--session', 'acme-planner', '--create', '--apply', *extra)
    need(code == 0, 'planner create exit %s: %s %s' % (code, out, err))
    return out


def pbrain(fx):
    return fx.ws('acme-planner', 'ai')


def pbrain_path(fx):
    return os.path.join(fx.ws('acme-planner'), os.path.basename(fx.brain))


def push_from(path, name, text):
    with open(os.path.join(path, name), 'w') as fh:
        fh.write(text)
    sh(path, 'git', 'add', '-A')
    sh(path, 'git', 'commit', '-q', '-m', 'add ' + name)
    sh(path, 'git', 'push', '-q')


@case
def planner_dry_run_prints_the_plan_and_writes_nothing(fx):
    before = fx.snapshot()
    code, out, err = fx.run('--session', 'acme-planner', '--create')
    need(code == 0 and 'would clone' in out and 'plan only' in out and 'ai-brain clone' in out, 'planner dry run: %s %s' % (out, err))
    need('.env' not in out.replace('.env* files', '').replace('drop any', ''), 'a planner plan must not mention .env files: %s' % out)
    need(fx.snapshot() == before and not os.path.exists(fx.ws('acme-planner')), 'dry run wrote something')


@case
def planner_create_builds_clean_clones_and_an_own_brain_clone(fx):
    out = pcreated(fx)
    b = pbrain_path(fx)
    need(os.path.isdir(os.path.join(b, '.git')) and not os.path.islink(b) and not os.path.isfile(os.path.join(b, '.git')),
         'brain clone must have its own .git directory')
    need(sh(b, 'git', 'remote', 'get-url', 'origin') == os.path.join(fx.tmp, 'remotes', 'brain.git'), 'origin is the main brain remote')
    need(sh(b, 'git', 'config', 'user.name') == 'Acme Dev' and os.access(os.path.join(b, '.git', 'hooks', 'pre-push'), os.X_OK),
         'identity and pre-push in the brain clone')
    need(sh(b, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == 'main', 'brain clone branch')
    for r in REPOS:
        d = fx.ws('acme-planner', r)
        need(os.path.isfile(os.path.join(d, 'app.txt')) and os.access(os.path.join(d, '.git', 'hooks', 'pre-push'), os.X_OK), r)
        lnk = os.path.join(d, 'ai-brain')
        need(os.path.realpath(lnk) == os.path.realpath(b), 'ai-brain must resolve to the planner brain clone: %s' % os.readlink(lnk))
        need(not os.path.lexists(os.path.join(d, '.env.local')), 'a planner gets no .env files')
        need(os.path.isfile(os.path.join(d, '.claude', 'settings.local.json')), 'settings copied')
    need(not os.path.lexists(fx.ws('acme-planner', '.session-env')) and not os.path.lexists(fx.ws('acme-planner', 'SESSION-ENV.md')), 'no env files')
    key = json.load(open(fx.ws('acme-planner', '.claude', 'settings.local.json'))).get('autoMemoryDirectory')
    need(key == fx.memory_dir(fx.proj), 'memory link: %s' % key)
    need('| projects/acme-planner/ |' in sh(os.path.join(fx.tmp, 'remotes', 'brain.git'), 'git', 'show', 'HEAD:README.md'), 'README row committed')
    before = fx.snapshot()
    pcreated(fx)
    need(fx.snapshot() == before, 'second create changed the tree')


@case
def planner_create_refuses_without_a_brain_remote_or_hook(fx):
    sh(fx.brain, 'git', 'remote', 'remove', 'origin')
    code, out, err = fx.run('--session', 'acme-planner', '--create', '--apply')
    need(code == 1 and 'no remote origin' in out and not os.path.exists(fx.ws('acme-planner')), 'no remote: %s %s' % (out, err))


@case
def planner_create_refuses_until_the_planner_row_is_pushed(fx):
    ex = os.path.join(fx.brain, 'execute.md')
    row = [l for l in open(ex, encoding='utf-8').read().split('\n') if l.startswith('| acme-planner |')][0]
    text = open(ex, encoding='utf-8').read()
    open(ex, 'w', encoding='utf-8').write(text.replace(row + '\n', ''))
    sh(fx.brain, 'git', 'commit', '-q', '-am', 'drop the planner row')
    sh(fx.brain, 'git', 'push', '-q')
    open(ex, 'w', encoding='utf-8').write(text)  # the row is back in the working tree, not committed
    code, out, err = fx.run('--session', 'acme-planner', '--create')
    need(code == 1 and 'would refuse' in out and 'planner row' in out and 'brain-lock' in out and '--push' in out, 'dry run: %s %s %s' % (code, out, err))
    sh(fx.brain, 'git', 'commit', '-q', '-am', 'planner row')
    code, out, err = fx.run('--session', 'acme-planner', '--create', '--apply')
    need(code == 1 and 'planner row' in out and not os.path.exists(fx.ws('acme-planner')), 'committed but not pushed still refuses: %s %s' % (out, err))
    sh(fx.brain, 'git', 'push', '-q')
    code, out, err = fx.run('--session', 'acme-planner', '--create', '--apply')
    need(code == 0 and os.path.isdir(fx.ws('acme-planner')), 'created once the row is upstream: %s %s' % (out, err))


@case
def planner_create_refuses_a_brain_without_pre_push(fx):
    os.unlink(os.path.join(fx.brain, '.git', 'hooks', 'pre-push'))
    code, out, err = fx.run('--session', 'acme-planner', '--create', '--apply')
    need(code == 1 and 'no pre-push' in out and not os.path.exists(fx.ws('acme-planner')), 'no hook: %s %s' % (out, err))


@case
def planner_refresh_pulls_clean_skips_dirty_and_other_branch_and_syncs_the_brain(fx):
    pcreated(fx)
    tidy_originals(fx)  # a real original ignores its .claude and .env* files: the commit below must not track them
    for r in REPOS:  # a new upstream commit for each repo, through the main clone
        push_from(os.path.join(fx.projects, r), 'new.txt', 'n\n')
    push_from(fx.brain, 'extra.md', 'x\n')
    with open(fx.ws('acme-planner', 'acme-web', 'app.txt'), 'a') as fh:
        fh.write('local edit\n')
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need(code == 0, 'refresh exit %s: %s %s' % (code, out, err))
    need(os.path.isfile(fx.ws('acme-planner', 'acme-api', 'new.txt')) and 'acme-api: pulled 1 commit(s)' in out, 'clean pulled: %s' % out)
    need(not os.path.exists(fx.ws('acme-planner', 'acme-web', 'new.txt')) and 'acme-web: skipped: dirty' in out, 'dirty skipped: %s' % out)
    need(os.path.isfile(os.path.join(pbrain_path(fx), 'extra.md')) and 'ai-brain clone: synced' in out, 'brain synced: %s' % out)
    sh(fx.ws('acme-planner', 'acme-api'), 'git', 'checkout', '-q', '-b', 'feature')
    push_from(os.path.join(fx.projects, 'acme-api'), 'more.txt', 'm\n')
    out = fx.run('--session', 'acme-planner', '--refresh')[1]
    need('acme-api: skipped: on branch feature' in out, 'other branch skipped: %s' % out)
    need(not os.path.exists(fx.ws('acme-planner', 'acme-api', 'more.txt')), 'a skipped repo must not move')


@case
def refresh_is_refused_for_a_dev_and_a_missing_workspace_or_planner_errors(fx):
    code, out, err = fx.run('--session', 'acme-dev2', '--refresh')
    need(code == 1 and 'REBASE' in out, 'dev refresh: %s %s' % (code, out))
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need(code == 1 and 'does not exist' in out, 'missing workspace: %s' % out)


@case
def no_planner_declared_is_an_error(fx):
    code, out, err = fx.run('--session', 'acme-planner', '--create')
    need(code == 1 and 'no planner declared' in out, 'no planner: %s %s' % (code, out))


@case
def planner_status_lists_the_brain_clone(fx):
    pcreated(fx)
    code, out, err = fx.run('--session', 'acme-planner', '--status')
    need(code == 0 and 'ai-brain clone: branch main · clean' in out and 'unpushed 0' in out and out.count('symlink ok') == 2, out)
    need('env:' not in out, 'planner status has no env line')


@case
def planner_remove_refuses_an_unpushed_brain_commit_then_removes(fx):
    pcreated(fx)
    b = pbrain_path(fx)
    with open(os.path.join(b, 'plan.md'), 'w') as fh:
        fh.write('p\n')
    sh(b, 'git', 'add', '-A')
    sh(b, 'git', 'commit', '-q', '-m', 'draft')
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 1 and 'ai-brain clone' in out and 'refused' in out and os.path.isdir(b), 'unpushed brain commit refused: %s' % out)
    sh(b, 'git', 'pull', '-q', '--rebase')
    sh(b, 'git', 'push', '-q')
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('acme-planner')), 'remove: %s %s' % (out, err))
    need('| projects/acme-planner/ |' not in open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read(), 'row dropped')


@case
def planner_repair_fixes_a_broken_symlink_and_the_brain_identity(fx):
    pcreated(fx)
    lnk = fx.ws('acme-planner', 'acme-api', 'ai-brain')
    os.unlink(lnk)
    os.symlink('../../../nowhere', lnk)
    sh(pbrain_path(fx), 'git', 'config', '--unset', 'user.email')
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(code == 0, out + err)
    need(os.path.realpath(lnk) == os.path.realpath(pbrain_path(fx)), 'symlink not repaired')
    need(sh(pbrain_path(fx), 'git', 'config', 'user.email') == 'dev@acme.example', 'brain identity not restored')


def stored(path, key):
    p = subprocess.run(['git', '-C', path, 'config', '--local', '--get', key], capture_output=True, text=True, env=GIT_ENV)
    return p.stdout.strip() if p.returncode == 0 else None


@case
def planner_settings_lose_the_env_block(fx):
    pcreated(fx)
    for r in REPOS:
        data = json.load(open(fx.ws('acme-planner', r, '.claude', 'settings.local.json')))
        need('env' not in data, 'a planner never runs the stack: its settings carry no env block (%s)' % data)
    need(json.load(open(os.path.join(fx.projects, 'acme-api', '.claude', 'settings.local.json')))['env']['TOKEN'] == SECRET, 'the main clone keeps its own')
    code, out, err = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(json.load(open(fx.ws('acme-dev2', 'acme-api', '.claude', 'settings.local.json')))['env']['TOKEN'] == SECRET, 'a dev keeps the env block')


@case
def planner_create_and_repair_store_the_roots_in_the_brain_clone(fx):
    code, out, err = fx.run('--session', 'acme-planner', '--create')
    need(code == 0 and 'adcm.root' in out and not os.path.exists(fx.ws('acme-planner')), 'the dry run names the keys and writes nothing: %s' % out)
    pcreated(fx)
    b = pbrain_path(fx)
    need(stored(b, 'adcm.root') == fx.projects and stored(b, 'adcm.projectRoot') == fx.proj,
         'absolute root and project root, from the main brain: %s %s' % (stored(b, 'adcm.root'), stored(b, 'adcm.projectRoot')))
    before = fx.snapshot()
    out = pcreated(fx)
    need(fx.snapshot() == before and 'would' not in out, 'second create changes nothing')
    sh(b, 'git', 'config', '--unset', 'adcm.root')
    sh(b, 'git', 'config', 'adcm.projectRoot', '/wrong')
    code, out, err = fx.run('--session', 'acme-planner', '--repair')
    need(code == 0 and stored(b, 'adcm.root') is None, 'the repair dry run writes nothing: %s' % out)
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(code == 0 and stored(b, 'adcm.root') == fx.projects and stored(b, 'adcm.projectRoot') == fx.proj, 'repair restores both: %s %s' % (out, err))


@case
def the_planner_clone_resolves_its_root_with_only_brain(fx):
    ex = os.path.join(fx.brain, 'execute.md')
    text = open(ex, encoding='utf-8').read()
    with open(ex, 'w', encoding='utf-8') as fh:  # a Root line relative to the MAIN brain, as every real brain has
        fh.write(text.replace('\n> **Max sessions:**', '\n> **Root:** ../../projects\n> **Max sessions:**', 1))
    sh(fx.brain, 'git', 'commit', '-q', '-am', 'root line')
    sh(fx.brain, 'git', 'push', '-q')
    pcreated(fx)
    b = pbrain_path(fx)
    env = {'PATH': os.environ.get('PATH', ''), 'HOME': fx.home, 'CLAUDE_CONFIG_DIR': fx.cfg, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}

    def run(script, *args):
        p = subprocess.run([sys.executable, '-B', os.path.join(HERE, script), '--brain', b] + list(args), capture_output=True, text=True, env=env)
        fx.output.append(p.stdout + p.stderr)
        return p
    p = run('session_plan.py', '--json')
    plan = json.loads(p.stdout)
    need(p.returncode == 0 and plan['root'] == fx.projects and plan['project_root'] == fx.proj and plan['planner']['brain'] == b,
         'session-plan --json from the clone: %d %s %s' % (p.returncode, p.stdout[:200], p.stderr))
    p = run('status_digest.py', '--session', 'acme-planner')
    need('PLANNER [acme-planner]' in p.stdout, 'status-digest prints the PLANNER line: %s %s' % (p.stdout, p.stderr))
    out = os.path.join(fx.tmp, 'prompts.html')
    p = subprocess.run([sys.executable, '-B', os.path.join(HERE, 'prompts-regen.py'), 'W1', out, '--brain', b, '--init'],
                       capture_output=True, text=True, env=env)
    need(p.returncode == 0 and os.path.isfile(out), 'prompts-regen --init from the clone: %d %s %s' % (p.returncode, p.stdout, p.stderr))
    sh(b, 'git', 'config', '--unset', 'adcm.root')
    need(run('session_plan.py', '--json').returncode == 1, 'without the key the relative Root line misses from the clone (the bug the key fixes)')


@case
def a_brain_that_is_a_folder_of_its_repo_gets_a_whole_repo_clone(fx):
    code, out, err = fx.run('--session', 'acme-planner', '--create')
    need(code == 0 and os.path.join('acme-planner', 'ai') in out, 'the dry run plans the repo clone: %s %s' % (out, err))
    pcreated(fx)
    repo = fx.ws('acme-planner', 'ai')
    b = os.path.join(repo, 'ai-brain')
    need(os.path.isdir(os.path.join(repo, '.git')) and os.path.isfile(os.path.join(b, 'task.md')) and not os.path.exists(fx.ws('acme-planner', 'ai-brain')),
         'a clone of the whole repo, the brain is the folder inside it')
    need(sh(repo, 'git', 'remote', 'get-url', 'origin') == os.path.join(fx.tmp, 'remotes', 'brain.git'), 'origin is the main brain remote')
    need(stored(repo, 'adcm.root') == fx.projects, 'the keys sit in the repo clone')
    for r in REPOS:
        lnk = fx.ws('acme-planner', r, 'ai-brain')
        need(os.path.realpath(lnk) == os.path.realpath(b), 'ai-brain resolves to the brain folder inside the clone: %s' % os.readlink(lnk))
    code, out, err = fx.run('--session', 'acme-planner', '--status')
    need(code == 0 and 'ai-brain clone: branch main · clean' in out and out.count('symlink ok') == 2, 'status: %s %s' % (out, err))
    push_from(fx.top, 'extra.md', 'x\n')
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need(code == 0 and 'ai-brain clone: synced' in out and os.path.isfile(os.path.join(repo, 'extra.md')), 'refresh: %s %s' % (out, err))
    need(fx.run('--session', 'acme-planner', '--create', '--apply')[0] == 0, 'second create passes')
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(code == 0, 'repair: %s %s' % (out, err))
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('acme-planner')), 'remove: %s %s' % (out, err))


@case
def planner_repair_drops_an_env_key_from_a_clone_and_a_dev_keeps_it(fx):
    pcreated(fx)
    path = fx.ws('acme-planner', 'acme-api', '.claude', 'settings.local.json')
    with open(path, 'w') as fh:
        json.dump({'env': {'TOKEN': SECRET}, 'permissions': {'allow': ['x']}}, fh)
    before = fx.snapshot()
    code, out, err = fx.run('--session', 'acme-planner', '--repair')
    need(code == 0 and 'remove env' in out and out.rstrip().split('\n')[-1] == 'repair: 1 change(s) pending (add --apply)', 'dry run: %s' % out)
    need(fx.snapshot() == before, 'the dry run wrote something')
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    data = json.load(open(path))
    need(code == 0 and data == {'permissions': {'allow': ['x']}}, 'env gone, other keys stay: %s %s' % (data, out))
    need(out.rstrip().split('\n')[-1] == 'repair: 1 change(s)', 'apply summary: %s' % out)
    after = fx.snapshot()
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(code == 0 and out.rstrip().split('\n')[-1] == 'repair: nothing to change' and fx.snapshot() == after, 'second run: %s' % out)
    fx.run('--session', 'acme-dev2', '--create', '--apply')
    fx.run('--session', 'acme-dev2', '--repair', '--apply')
    need(json.load(open(fx.ws('acme-dev2', 'acme-api', '.claude', 'settings.local.json')))['env']['TOKEN'] == SECRET, 'a dev keeps env')


@case
def planner_repair_reclones_a_missing_brain_clone_and_refuses_a_foreign_path(fx):
    pcreated(fx)
    b = pbrain_path(fx)
    shutil.rmtree(b)
    code, out, err = fx.run('--session', 'acme-planner', '--repair')
    need(code == 0 and 'clone' in out and not os.path.exists(b), 'the dry run announces the clone and writes nothing: %s' % out)
    need('pending' in out.rstrip().split('\n')[-1], 'dry run summary: %s' % out)
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(code == 0 and os.path.isdir(os.path.join(b, '.git')), 'the clone is back: %s %s' % (out, err))
    need(sh(b, 'git', 'config', 'user.email') == 'dev@acme.example' and os.access(os.path.join(b, '.git', 'hooks', 'pre-push'), os.X_OK), 'identity and hook')
    need(stored(b, 'adcm.root') == fx.projects and stored(b, 'adcm.projectRoot') == fx.proj, 'roots stored')
    need(fx.run('--session', 'acme-planner', '--repair', '--apply')[1].rstrip().split('\n')[-1] == 'repair: nothing to change', 'second run')
    shutil.rmtree(b)
    os.makedirs(b)
    with open(os.path.join(b, 'mine.txt'), 'w') as fh:
        fh.write('keep\n')
    path = fx.ws('acme-planner', 'acme-api', '.claude', 'settings.local.json')
    with open(path, 'w') as fh:
        json.dump({'env': {'TOKEN': SECRET}, 'permissions': {}}, fh)
    before = open(path, 'rb').read()
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(code == 1 and 'exists and is not a clone' in out and os.path.isfile(os.path.join(b, 'mine.txt')), 'a foreign path is never touched: %s' % out)
    need(open(path, 'rb').read() == before, 'the refusal came before any clone was changed: the code clone settings are byte-identical')
    shutil.rmtree(b)
    os.remove(os.path.join(fx.brain, '.git', 'hooks', 'pre-push'))
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(code == 1 and 'the main brain has no pre-push hook' in out and not os.path.exists(b), 'create\'s refusal: %s' % out)


@case
def refresh_asks_the_remote_for_the_default_branch_when_origin_head_is_missing(fx):
    pcreated(fx)
    tidy_originals(fx)
    main = os.path.join(fx.projects, 'acme-api')
    sh(main, 'git', 'push', '-q', 'origin', 'main:trunk')
    sh(fx.tmp, 'git', '--git-dir', os.path.join(fx.tmp, 'remotes', 'acme-api.git'), 'symbolic-ref', 'HEAD', 'refs/heads/trunk')
    cl = fx.ws('acme-planner', 'acme-api')
    sh(cl, 'git', 'fetch', '-q', 'origin')
    sh(cl, 'git', 'checkout', '-q', '-b', 'trunk', 'origin/trunk')
    sh(cl, 'git', 'remote', 'set-head', 'origin', '-d')
    with open(os.path.join(main, 'new.txt'), 'w') as fh:
        fh.write('n\n')
    sh(main, 'git', 'add', '-A')
    sh(main, 'git', 'commit', '-q', '-m', 'new')
    sh(main, 'git', 'push', '-q', 'origin', 'HEAD:trunk')
    web = fx.ws('acme-planner', 'acme-web')
    sh(web, 'git', 'remote', 'set-url', 'origin', os.path.join(fx.tmp, 'nowhere.git'))
    sh(web, 'git', 'remote', 'set-head', 'origin', '-d')
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need('acme-api: pulled 1 commit(s)' in out and os.path.isfile(os.path.join(cl, 'new.txt')), 'the remote default is trunk: %s' % out)
    need('acme-web: fetch failed' in out, 'nothing from the remote falls back to the local guess: %s' % out)
    sh(cl, 'git', 'remote', 'set-head', 'origin', '-d')  # a later fetch may recreate it: ask again, then look for the ref
    spec = importlib.util.spec_from_file_location('sw_under_test', fx.script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    need(mod.default_branch(cl) == 'trunk' and not os.path.exists(os.path.join(cl, '.git', 'refs', 'remotes', 'origin', 'HEAD')), 'asking the remote writes no ref')


def load_module(fx):
    spec = importlib.util.spec_from_file_location('sw_under_test', fx.script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@case
def refresh_does_not_hang_on_a_remote_that_never_answers_the_default_branch_question(fx):
    import socket
    import threading
    import time
    pcreated(fx)
    cl = fx.ws('acme-planner', 'acme-api')
    sh(cl, 'git', 'checkout', '-q', '-b', 'feature')
    sh(cl, 'git', 'remote', 'set-head', 'origin', '-d')
    srv = socket.socket()
    srv.bind(('127.0.0.1', 0))
    srv.listen(5)
    held, stop = [], threading.Event()

    def accept():
        srv.settimeout(0.2)
        while not stop.is_set():
            try:
                held.append(srv.accept()[0])
            except OSError:
                pass
    t = threading.Thread(target=accept, daemon=True)
    t.start()
    try:
        sh(cl, 'git', 'remote', 'set-url', 'origin', 'git://127.0.0.1:%d/x.git' % srv.getsockname()[1])
        mod = load_module(fx)
        mod.LS_REMOTE_TIMEOUT = 1
        def release():  # a missing timeout ends by the silence being cut, which the elapsed check catches
            stop.set()
            for c in list(held):
                c.close()
        threading.Timer(10, release).start()
        t0 = time.time()
        line, failed = mod.refresh_repo(cl)
        elapsed = time.time() - t0
    finally:
        stop.set()
        t.join()
        for c in held:
            c.close()
        srv.close()
    need(line == 'skipped: on branch feature, not the default branch main' and not failed, 'fallback line: %s' % line)
    need(elapsed < 6, 'the call waited %.1f s' % elapsed)


@case
def refresh_leaves_no_transport_helper_behind_when_the_remote_stays_silent(fx):
    """An https origin on a socket that accepts and says nothing: git's helper (git-remote-https) outlives a killed git, so the
    call runs in its own process group and the group is gone when the local guess comes back."""
    import socket
    import threading
    import time
    pcreated(fx)
    cl = fx.ws('acme-planner', 'acme-api')
    sh(cl, 'git', 'remote', 'set-head', 'origin', '-d')
    srv = socket.socket()
    srv.bind(('127.0.0.1', 0))
    srv.listen(5)
    held, stop = [], threading.Event()

    def accept():
        srv.settimeout(0.2)
        while not stop.is_set():
            try:
                held.append(srv.accept()[0])
            except OSError:
                pass
    t = threading.Thread(target=accept, daemon=True)
    t.start()
    pids, real = [], subprocess.Popen

    class Seen(real):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            try:
                if os.getpgid(self.pid) == self.pid:
                    pids.append(self.pid)
            except OSError:
                pass
    try:
        sh(cl, 'git', 'remote', 'set-url', 'origin', 'https://127.0.0.1:%d/x.git' % srv.getsockname()[1])
        mod = load_module(fx)
        mod.LS_REMOTE_TIMEOUT = 1
        subprocess.Popen = Seen
        try:
            t0 = time.time()
            got = mod.default_branch(cl)
            elapsed = time.time() - t0
        finally:
            subprocess.Popen = real
        time.sleep(0.5)
    finally:
        stop.set()
        t.join()
        for c in held:
            c.close()
        srv.close()
    need(got == 'main' and elapsed < 6, 'the local guess came back in time: %r after %.1f s' % (got, elapsed))
    need(pids, 'the call ran in a process group of its own')
    for pid in pids:  # with start_new_session the group id is the pid of the one process the call started
        try:
            os.killpg(pid, 0)
            alive = True
        except ProcessLookupError:
            alive = False
        if alive:
            os.killpg(pid, 9)
        need(not alive, 'a process of the group %d is still alive' % pid)


@case
def planner_repair_that_refuses_the_brain_clone_changes_nothing(fx):
    pcreated(fx)
    path = fx.ws('acme-planner', 'acme-api', '.claude', 'settings.local.json')
    with open(path, 'w') as fh:
        json.dump({'env': {'TOKEN': SECRET}}, fh)
    shutil.rmtree(pbrain_path(fx))
    os.remove(os.path.join(fx.brain, '.git', 'hooks', 'pre-push'))
    before = fx.snapshot()
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(code == 1 and 'the main brain has no pre-push hook' in out, 'refusal: %s' % out)
    need('repair:' not in out.split('error:')[-1] and json.load(open(path)) == {'env': {'TOKEN': SECRET}} and fx.snapshot() == before,
         'a refusal changes nothing: %s' % out)


@case
def planner_repair_reports_a_failing_brain_clone_as_one_error_line(fx):
    pcreated(fx)
    shutil.rmtree(pbrain_path(fx))
    folder = fx.ws('acme-planner')
    os.chmod(folder, 0o555)
    try:
        code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    finally:
        os.chmod(folder, 0o755)
    need(code == 1 and 'Traceback' not in err and [l for l in out.split('\n') if l.startswith('error:')], 'one error line: %s %s' % (out, err))


@case
def planner_repair_reclone_with_a_different_identity_exits_1(fx):
    pcreated(fx)
    top = fx.top
    for k in ('user.name', 'user.email'):
        sh(top, 'git', 'config', '--local', '--unset', k)
    inc = os.path.join(fx.tmp, 'identity.inc')
    open(inc, 'w').write('[user]\n\tname = Acme Dev\n\temail = dev@acme.example\n')
    fx.gconfig = os.path.join(fx.tmp, 'gitconfig')
    open(fx.gconfig, 'w').write('[includeIf "gitdir:%s/"]\n\tpath = %s\n' % (top, inc))
    shutil.rmtree(pbrain_path(fx))
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(code == 1 and 'its identity differs' in out, 'the mismatch exits 1: %s %s' % (code, out))


@case
def planner_repair_never_writes_through_a_link_into_the_main_clone(fx):
    pcreated(fx)
    main_file = os.path.join(fx.projects, 'acme-api', '.claude', 'settings.local.json')
    with open(main_file, 'w') as fh:
        json.dump({'env': {'TOKEN': SECRET}, 'autoMemoryDirectory': '/x/memory'}, fh)
    want = open(main_file, 'rb').read()
    cl = fx.ws('acme-planner', 'acme-api')
    shutil.rmtree(os.path.join(cl, '.claude'))
    os.symlink(os.path.join(fx.projects, 'acme-api', '.claude'), os.path.join(cl, '.claude'))
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(open(main_file, 'rb').read() == want, 'a linked .claude folder: the main file changed')
    need(os.path.join(cl, '.claude') in out and SECRET not in out + err, 'a warning names the path, never a value: %s' % out)
    os.unlink(os.path.join(cl, '.claude'))
    os.makedirs(os.path.join(cl, '.claude'))
    os.link(main_file, os.path.join(cl, '.claude', 'settings.local.json'))
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(open(main_file, 'rb').read() == want, 'a hard-linked file: the main file changed')
    need(SECRET not in out + err, 'no value in the output')


NM_SESSIONS = [('acme-dev2', 'Quoter engine', 'acme-api, acme-web', 'own', 'acme-quoter'),
               ('acme-dev1', 'Base', 'acme-api', 'own', 'acme'), ('acme-dev3', 'Docs lane', '—', 'own', '—'), PLANNER]
NMCFG = {'sessions': NM_SESSIONS, 'brain_hook': True}
BASE_REV = '1ee8dc5'  # 0.28.4: the legacy model's output must stay as it was there


def remote_of(fx, r):
    return os.path.join(fx.tmp, 'remotes', r + '.git')


def push_remote(fx, r, name, text='x\n'):
    """A new commit on the remote of repo r, pushed from a private clone (the original never sees it until it fetches)."""
    d = os.path.join(fx.tmp, 'pusher-' + r)
    if not os.path.isdir(d):
        sh(fx.tmp, 'git', 'clone', '-q', remote_of(fx, r), d)
        sh(d, 'git', 'config', 'user.name', 'Other Dev')
        sh(d, 'git', 'config', 'user.email', 'other@acme.example')
    sh(d, 'git', 'pull', '-q', '--ff-only')
    push_from(d, name, text)


def add_original(fx, name):
    """One more original clone under the root (own bare remote, executable pre-push)."""
    bare, seed = remote_of(fx, name), os.path.join(fx.tmp, 'seed-' + name)
    os.makedirs(seed)
    with open(os.path.join(seed, 'app.txt'), 'w') as fh:
        fh.write('app\n')
    fx.init_repo(seed, bare)
    main = os.path.join(fx.projects, name)
    sh(fx.tmp, 'git', 'clone', '-q', bare, main)
    sh(main, 'git', 'config', 'user.name', 'Acme Dev')
    sh(main, 'git', 'config', 'user.email', 'dev@acme.example')
    return main


def tidy_originals(fx):
    """Real originals ignore their .claude and .env* files: do the same, so a clean original is clean."""
    for r in sorted(os.listdir(fx.projects)):
        gd = os.path.join(fx.projects, r, '.git')
        if os.path.isdir(gd):
            with open(os.path.join(gd, 'info', 'exclude'), 'a') as fh:
                fh.write('.claude/\n.env*\n')


def original_hash(path, refs='refs/heads'):
    """Working tree (files, links, untracked ones too) + local branches + HEAD + stash of one original."""
    h = hashlib.sha256()
    for d, dirs, files in os.walk(path):
        dirs[:] = sorted(x for x in dirs if x != '.git')
        for n in sorted(files + [x for x in dirs if os.path.islink(os.path.join(d, x))]):
            q = os.path.join(d, n)
            h.update(('%s\0%s\0' % (os.path.relpath(q, path), os.readlink(q) if os.path.islink(q) else open(q, 'rb').read().hex())).encode())
    for args in (('for-each-ref', refs), ('rev-parse', 'HEAD'), ('stash', 'list'), ('status', '--porcelain')):
        h.update(sh(path, 'git', *args).encode())
    return h.hexdigest()


def originals_hash(fx, **kw):
    return {r: original_hash(os.path.join(fx.projects, r), **kw) for r in sorted(os.listdir(fx.projects))
            if os.path.isdir(os.path.join(fx.projects, r, '.git'))}


def nm_created(fx):
    tidy_originals(fx)
    code, out, err = fx.run('--session', 'acme-planner', '--create', '--apply')
    need(code == 0, 'create exit %s: %s %s' % (code, out, err))
    return out


def old_planner_clone(fx, r):
    """What 0.28 left in the planner folder: a full clone of a repo."""
    d = fx.ws('acme-planner', r)
    sh(fx.tmp, 'git', 'clone', '-q', remote_of(fx, r), d)
    sh(d, 'git', 'config', 'user.name', 'Acme Dev')
    sh(d, 'git', 'config', 'user.email', 'dev@acme.example')
    return d


@case
def session_model_planner_works_in_its_folder_and_never_at_the_project_root(fx):
    """0.29.0: the planner's cwd is the project root, but its brain clone and README row live under `<root>/<Planner>`:
    create, refresh, status and remove never write, clone or delete at the project root or in the originals' folder."""
    plan = json.loads(subprocess.run([sys.executable, '-B', os.path.join(HERE, 'session_plan.py'), '--brain', fx.brain, '--json'],
                                     capture_output=True, text=True).stdout)
    need(plan['errors'] == [] and plan['planner']['cwd'] == fx.root and plan['planner']['folder'] == fx.ws('acme-planner'),
         'session model planner block: %r %r' % (plan['errors'], plan['planner']))
    top, projects = sorted(os.listdir(fx.root)), sorted(os.listdir(fx.projects))
    nm_created(fx)
    need(sorted(os.listdir(fx.root)) == top, 'create wrote at the project root: %s' % sorted(os.listdir(fx.root)))
    need(sorted(os.listdir(fx.projects)) == sorted(projects + ['acme-planner']), 'create touched the projects folder: %s' % os.listdir(fx.projects))
    need(os.path.isdir(os.path.join(pbrain_path(fx), '.git')), 'the brain clone is under the planner folder')
    need(sorted(os.listdir(fx.ws('acme-planner'))) == [os.path.basename(fx.brain)], 'the folder holds only the brain clone: %s' % os.listdir(fx.ws('acme-planner')))
    for r in REPOS:
        push_remote(fx, r, 'new.txt', 'n\n')
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need(code == 0 and all(os.path.isfile(os.path.join(fx.projects, r, 'new.txt')) for r in REPOS), 'refresh pulls the originals: %s %s' % (out, err))
    need(sorted(os.listdir(fx.root)) == top and sorted(os.listdir(fx.ws('acme-planner'))) == [os.path.basename(fx.brain)],
         'refresh wrote outside the originals')
    need(fx.run('--session', 'acme-planner', '--status')[0] == 0, 'status')
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('acme-planner')), 'remove: %s %s' % (out, err))
    need(sorted(os.listdir(fx.root)) == top and sorted(os.listdir(fx.projects)) == projects, 'remove deleted or left something outside its folder')
    need(all(os.path.isfile(os.path.join(fx.projects, r, 'app.txt')) for r in REPOS), 'the originals are intact')


@case
def nm_create_clones_only_the_brain_clone_with_its_checks(fx):
    tidy_originals(fx)
    before, orig = fx.snapshot(), originals_hash(fx)
    code, out, err = fx.run('--session', 'acme-planner', '--create')
    need(code == 0 and 'brain clone only' in out and 'would clone' in out and 'plan only' in out, 'dry run: %s %s' % (out, err))
    need(fx.snapshot() == before and not os.path.exists(fx.ws('acme-planner')), 'dry run wrote something')
    out = nm_created(fx)
    b = pbrain_path(fx)
    need(os.listdir(fx.ws('acme-planner')) == [os.path.basename(fx.brain)], 'only the brain clone: %s' % os.listdir(fx.ws('acme-planner')))
    need(os.path.isdir(os.path.join(b, '.git')) and sh(b, 'git', 'remote', 'get-url', 'origin') == remote_of(fx, 'brain'), 'a real clone of the brain remote')
    need(sh(b, 'git', 'config', 'user.name') == 'Acme Dev' and os.access(os.path.join(b, '.git', 'hooks', 'pre-push'), os.X_OK), 'identity and pre-push')
    need(sh(b, 'git', 'config', '--local', 'adcm.root') == fx.projects and sh(b, 'git', 'config', '--local', 'adcm.projectRoot') == fx.proj,
         'the roots are stored in the brain clone')
    need(not os.path.lexists(fx.ws('acme-planner', '.claude')) and 'Trust' not in out
         and 'open the session folder' not in out and 'project root' in out, 'no memory link, no trust line, it says the planner opens at the root: %s' % out)
    need('| projects/acme-planner/ |' in sh(remote_of(fx, 'brain'), 'git', 'show', 'HEAD:README.md'), 'README row committed')
    need(originals_hash(fx) == orig, 'create touched an original')
    snap = fx.snapshot()
    nm_created(fx)
    need(fx.snapshot() == snap, 'second create changed the tree')


@case
def nm_create_refuses_without_remote_hook_or_pushed_row(fx):
    os.unlink(os.path.join(fx.brain, '.git', 'hooks', 'pre-push'))
    code, out, err = fx.run('--session', 'acme-planner', '--create', '--apply')
    need(code == 1 and 'no pre-push' in out and not os.path.exists(fx.ws('acme-planner')), 'no hook: %s %s' % (out, err))
    sh(fx.brain, 'git', 'remote', 'remove', 'origin')
    code, out, err = fx.run('--session', 'acme-planner', '--create', '--apply')
    need(code == 1 and 'no remote origin' in out and not os.path.exists(fx.ws('acme-planner')), 'no remote: %s %s' % (out, err))


@case
def nm_refresh_fast_forwards_only_clean_originals_on_their_default_branch(fx):
    api, web = os.path.join(fx.projects, 'acme-api'), os.path.join(fx.projects, 'acme-web')
    feat, div, nor, off = (add_original(fx, n) for n in ('acme-feat', 'acme-div', 'acme-nor', 'acme-off'))
    tidy_originals(fx)
    nm_created(fx)
    for r in ('acme-api', 'acme-web', 'acme-feat', 'acme-div', 'acme-off'):
        push_remote(fx, r, 'new.txt', 'n\n')
    with open(os.path.join(web, 'app.txt'), 'a') as fh:  # dirty
        fh.write('local edit\n')
    sh(feat, 'git', 'checkout', '-q', '-b', 'feature')  # other branch
    with open(os.path.join(div, 'mine.txt'), 'w') as fh:  # diverged: a local commit and a new remote one
        fh.write('m\n')
    sh(div, 'git', 'add', '-A')
    sh(div, 'git', 'commit', '-q', '-m', 'mine')
    sh(nor, 'git', 'remote', 'remove', 'origin')  # no remote
    sh(off, 'git', 'remote', 'set-url', 'origin', os.path.join(fx.tmp, 'remotes', 'gone.git'))  # offline: the remote does not answer
    push_from(os.path.join(fx.tmp, 'pusher-acme-api'), 'second.txt', 's\n')
    before = originals_hash(fx)
    sess = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(sess[0] == 0, 'dev workspace: %s' % sess[1])
    dev_before = original_hash(fx.ws('acme-dev2', 'acme-api'))
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need(code == 1, 'one original failed: exit 1, got %s: %s %s' % (code, out, err))  # acme-off: fetch failed
    need('acme-api: pulled 2 commit(s)' in out and os.path.isfile(os.path.join(api, 'second.txt')), 'clean original pulled: %s' % out)
    need('acme-web: skipped: dirty' in out and 'acme-feat: skipped: on branch feature, not the default branch main' in out, out)
    need('acme-div: skipped: diverged (ahead 1, behind 1)' in out and 'acme-nor: skipped: no remote' in out and 'acme-off: fetch failed' in out, out)
    need('acme-dev2' not in out and 'acme-dev1' not in out, 'a session folder is never an original: %s' % out)
    need('ai-brain clone: synced' in out, 'the brain clone is synced after the originals: %s' % out)
    after = originals_hash(fx)
    need({r for r in after if after[r] != before[r]} == {'acme-api'}, 'only the fast-forward changed: %s' % [r for r in after if after[r] != before[r]])
    need(not os.path.exists(os.path.join(web, 'new.txt')) and sh(feat, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == 'feature', 'a skipped original must not move')
    need(sh(web, 'git', 'stash', 'list') == '' and sh(div, 'git', 'log', '-1', '--format=%s') == 'mine', 'no stash, no reset')
    need(original_hash(fx.ws('acme-dev2', 'acme-api')) == dev_before, 'a dev folder is not touched')


@case
def nm_refresh_exits_0_and_syncs_the_brain_when_nothing_fails(fx):
    nm_created(fx)
    push_remote(fx, 'acme-api', 'new.txt', 'n\n')
    push_from(fx.brain, 'extra.md', 'x\n')
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need(code == 0 and 'acme-api: pulled 1 commit(s)' in out and 'acme-web: up to date' in out, out)
    need(os.path.isfile(os.path.join(pbrain_path(fx), 'extra.md')) and 'ai-brain clone: synced' in out, 'brain synced: %s' % out)


@case
def nm_refresh_stops_at_a_silent_remote_and_goes_on_with_the_others(fx):
    silent = add_original(fx, 'acme-silent')
    tidy_originals(fx)
    nm_created(fx)
    pid = os.path.join(fx.tmp, 'ssh.pid')
    script = os.path.join(fx.tmp, 'silent-ssh.sh')
    with open(script, 'w') as fh:
        fh.write('#!/bin/sh\necho $$ > %s\nexec sleep 120\n' % pid)
    os.chmod(script, 0o755)
    sh(silent, 'git', 'config', 'remote.origin.url', 'ssh://silent.invalid/repo.git')
    sh(silent, 'git', 'config', 'core.sshCommand', script)
    push_remote(fx, 'acme-web', 'new.txt', 'n\n')
    before = original_hash(silent)
    import time
    t = time.time()
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    took = time.time() - t
    need(code == 1 and 'acme-silent: fetch failed: timed out after 15 s' in out and 'acme-web: pulled 1 commit(s)' in out, 'silent remote: %s %s' % (out, err))
    need(took < 60, 'the run must stop at the timeout, took %.0f s' % took)
    time.sleep(0.3)
    gone = False
    try:
        os.kill(int(open(pid).read().strip()), 0)
    except (OSError, ValueError):
        gone = True
    need(gone, 'the silent transport process must be killed with its group')
    need(original_hash(silent) == before, 'the silent original did not change')


@case
def nm_status_one_line_per_original_and_ok_only_when_default_clean_and_equal(fx):
    feat, dirty = add_original(fx, 'acme-feat'), add_original(fx, 'acme-dirty')
    tidy_originals(fx)
    nm_created(fx)
    sh(feat, 'git', 'checkout', '-q', '-b', 'feature')
    with open(os.path.join(dirty, 'app.txt'), 'a') as fh:
        fh.write('edit\n')
    push_remote(fx, 'acme-web', 'new.txt', 'n\n')
    sh(os.path.join(fx.projects, 'acme-web'), 'git', 'fetch', '-q')  # behind 1, from the last fetch
    with open(os.path.join(fx.projects, 'acme-api', 'l.txt'), 'w') as fh:
        fh.write('l\n')
    sh(os.path.join(fx.projects, 'acme-api'), 'git', 'add', '-A')
    sh(os.path.join(fx.projects, 'acme-api'), 'git', 'commit', '-q', '-m', 'local')
    snap = originals_hash(fx, refs='refs')
    code, out, err = fx.run('--session', 'acme-planner', '--status')
    need(code == 0 and 'ai-brain clone: branch main · clean' in out and 'last fetch' in out, out)
    lines = {l.split(':')[0].strip(): l for l in out.split('\n') if l.startswith('  acme-')}
    need(len(lines) == 4, 'one line per original: %s' % out)
    need('branch main · clean · ahead 1 behind 0 · not ok: ahead 1' in lines['acme-api'], lines['acme-api'])
    need('branch main · clean · ahead 0 behind 1 · not ok: behind 1' in lines['acme-web'], lines['acme-web'])
    need('branch feature · clean' in lines['acme-feat'] and 'not on' not in lines['acme-feat'] and 'not the default branch main' in lines['acme-feat'], lines['acme-feat'])
    need('branch main · dirty' in lines['acme-dirty'] and 'not ok: dirty' in lines['acme-dirty'], lines['acme-dirty'])
    sh(os.path.join(fx.projects, 'acme-api'), 'git', 'reset', '-q', '--hard', 'origin/main')
    out = fx.run('--session', 'acme-planner', '--status')[1]
    need('acme-api: branch main · clean · ahead 0 behind 0 · ok' in out, 'equal to origin on its default branch is ok: %s' % out)
    need(originals_hash(fx, refs='refs') != snap, 'sanity: the test itself changed acme-api')
    snap = originals_hash(fx, refs='refs')
    fx.run('--session', 'acme-planner', '--status')
    need(originals_hash(fx, refs='refs') == snap, 'status changed an original (tree or any ref)')


@case
def nm_repair_restores_the_brain_clone_and_lists_old_code_clones_without_deleting(fx):
    nm_created(fx)
    clean, dirty = old_planner_clone(fx, 'acme-api'), old_planner_clone(fx, 'acme-web')
    with open(os.path.join(dirty, 'app.txt'), 'a') as fh:
        fh.write('edit\n')
    b = pbrain_path(fx)
    sh(b, 'git', 'config', '--local', '--unset', 'adcm.root')
    sh(b, 'git', 'config', '--local', 'user.name', 'Wrong')
    orig = originals_hash(fx, refs='refs')
    snap = {d: original_hash(d) for d in (clean, dirty)}
    code, out, err = fx.run('--session', 'acme-planner', '--repair')
    need(code == 0 and 'pending (add --apply)' in out and sh(b, 'git', 'config', 'user.name') == 'Wrong', 'dry run changes nothing: %s' % out)
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(code == 0 and sh(b, 'git', 'config', 'user.name') == 'Acme Dev' and sh(b, 'git', 'config', '--local', 'adcm.root') == fx.projects, 'brain clone restored: %s %s' % (out, err))
    need('no longer used' in out and '%s: safe to delete' % clean in out and '%s: NOT safe to delete: uncommitted change' % dirty in out, 'leftovers listed: %s' % out)
    need(all(os.path.isdir(d) for d in (clean, dirty)) and {d: original_hash(d) for d in (clean, dirty)} == snap, 'repair deleted or changed an old clone')
    need(originals_hash(fx, refs='refs') == orig, 'repair touched an original')
    shutil.rmtree(b)
    code, out, err = fx.run('--session', 'acme-planner', '--repair', '--apply')
    need(code == 0 and os.path.isdir(os.path.join(b, '.git')) and sh(b, 'git', 'config', '--local', 'adcm.root') == fx.projects, 'a missing brain clone comes back: %s %s' % (out, err))
    need(out.rstrip().split('\n')[-1].startswith('repair: '), 'last line is the repair summary: %s' % out)


@case
def nm_remove_refuses_unpushed_or_dirty_old_clones_and_never_touches_an_original(fx):
    nm_created(fx)
    api, web = old_planner_clone(fx, 'acme-api'), old_planner_clone(fx, 'acme-web')
    orig = originals_hash(fx, refs='refs')
    with open(os.path.join(api, 'x.txt'), 'w') as fh:
        fh.write('x\n')
    sh(api, 'git', 'add', '-A')
    sh(api, 'git', 'commit', '-q', '-m', 'unpushed')
    with open(os.path.join(web, 'app.txt'), 'a') as fh:
        fh.write('edit\n')
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 1 and 'acme-api: 1 commits are on no remote' in out and 'acme-web: uncommitted change' in out and os.path.isdir(api), 'refused: %s' % out)
    sh(api, 'git', 'push', '-q')
    sh(web, 'git', 'checkout', '-q', '--', '.')
    code, out, err = fx.run('--session', 'acme-planner', '--remove')
    need(code == 0 and os.path.isdir(api) and 'plan only' in out, 'dry run deletes nothing: %s' % out)
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('acme-planner')), 'remove: %s %s' % (out, err))
    need('| projects/acme-planner/ |' not in open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read(), 'row dropped')
    need(originals_hash(fx, refs='refs') == orig and all(os.path.isfile(os.path.join(fx.projects, r, 'app.txt')) for r in REPOS), 'an original changed')


# ---------------------------------------------------------------- 0.29.0 audit round
def repair_lines(fx):
    code, out, err = fx.run('--session', 'acme-planner', '--repair')
    need(code == 0, 'repair exit %s: %s %s' % (code, out, err))
    return out, {l.split(': ', 1)[0].strip().split(os.sep)[-1]: l for l in out.split('\n') if 'no longer used' in l}


@case
def nm_repair_names_the_refusal_of_a_whole_folder_on_every_leftover(fx):
    nm_created(fx)
    old_planner_clone(fx, 'acme-api'), old_planner_clone(fx, 'acme-web')
    real = os.path.join(fx.tmp, 'real-planner')
    shutil.move(fx.ws('acme-planner'), real)
    os.symlink(real, fx.ws('acme-planner'))
    out, lines = repair_lines(fx)
    need(set(lines) == {'acme-api', 'acme-web'}, 'both leftovers listed: %s' % out)
    for r, l in lines.items():
        need('NOT safe to delete' in l and 'is a symlink' in l and 'safe to delete: ' not in l.replace('NOT safe to delete: ', ''), '%s: %s' % (r, l))
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 1 and 'is a symlink' in out and os.path.isdir(real), 'remove refuses the symlinked folder: %s' % out)


def tagged_only(fx, d, push=False):
    """A commit that no branch holds (detached, tagged v1), as a leftover's only copy of some work; `push`: the tag goes to the remote."""
    sh(d, 'git', 'checkout', '-q', '--detach')
    sh(d, 'git', 'commit', '-q', '--allow-empty', '-m', 'only in a tag')
    sh(d, 'git', 'tag', 'v1')
    if push:
        sh(d, 'git', 'push', '-q', 'origin', 'v1')
    sh(d, 'git', 'checkout', '-q', 'main')
    sh(d, 'git', 'reflog', 'expire', '--expire=now', '--all')


@case
def nm_leftover_whose_commit_is_held_only_by_a_local_tag_is_not_safe_to_delete(fx):
    nm_created(fx)
    api, web = old_planner_clone(fx, 'acme-api'), old_planner_clone(fx, 'acme-web')
    tagged_only(fx, api)
    tagged_only(fx, web, push=True)
    out, lines = repair_lines(fx)
    need('NOT safe to delete' in lines['acme-api'] and 'v1' in lines['acme-api'] and 'tag' in lines['acme-api'], 'a local tag holds the commit: %s' % lines['acme-api'])
    need('acme-web: safe to delete' in lines['acme-web'].replace(os.path.join(fx.ws('acme-planner'), 'acme-web'), 'acme-web'), 'a tag the remote has: %s' % lines['acme-web'])
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 1 and 'acme-api' in out and 'tag' in out and os.path.isdir(api), 'remove refuses it too: %s' % out)


@case
def nm_leftover_with_git_ignored_content_names_it_on_the_same_line(fx):
    nm_created(fx)
    api, web = old_planner_clone(fx, 'acme-api'), old_planner_clone(fx, 'acme-web')
    os.makedirs(os.path.join(api, 'node_modules'))
    open(os.path.join(api, 'node_modules', 'a.js'), 'w').write('1')
    open(os.path.join(api, '.git', 'info', 'exclude'), 'a').write('node_modules\n')
    out, lines = repair_lines(fx)
    need('safe to delete' in lines['acme-api'] and 'node_modules' in lines['acme-api'], 'the ignored content is named on the line: %s' % lines['acme-api'])
    need('node_modules' not in lines['acme-web'] and 'ignored' not in lines['acme-web'], 'a clean leftover says nothing more: %s' % lines['acme-web'])


@case
def nm_leftover_with_a_stash_or_an_unpushed_branch_is_not_safe_to_delete(fx):
    nm_created(fx)
    api, web = old_planner_clone(fx, 'acme-api'), old_planner_clone(fx, 'acme-web')
    open(os.path.join(api, 'app.txt'), 'a').write('stashed\n')
    sh(api, 'git', 'stash')
    sh(web, 'git', 'checkout', '-q', '-b', 'side')
    sh(web, 'git', 'push', '-q', '-u', 'origin', 'side')
    sh(web, 'git', 'commit', '-q', '--allow-empty', '-m', 'ahead of its upstream')
    sh(web, 'git', 'checkout', '-q', 'main')
    out, lines = repair_lines(fx)
    need('NOT safe to delete' in lines['acme-api'] and '1 stashes' in lines['acme-api'], 'stash: %s' % lines['acme-api'])
    need('NOT safe to delete' in lines['acme-web'] and 'unpushed commits' in lines['acme-web'], 'unpushed commits of a branch: %s' % lines['acme-web'])
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 1 and '1 stashes' in out and 'unpushed commits' in out, 'remove refuses both: %s' % out)


@case
def nm_leftover_that_is_clean_and_pushed_is_safe_to_delete(fx):
    nm_created(fx)
    old_planner_clone(fx, 'acme-api')
    out, lines = repair_lines(fx)
    need(lines['acme-api'].endswith(': safe to delete'), 'clean and pushed: %s' % lines['acme-api'])


@case
def nm_a_symlink_into_a_session_folder_is_not_an_original(fx):
    nm_created(fx)
    need(fx.run('--session', 'acme-dev2', '--create', '--apply')[0] == 0, 'dev workspace')
    dev_api = fx.ws('acme-dev2', 'acme-api')
    os.symlink(dev_api, os.path.join(fx.projects, 'acme-link'))
    os.symlink(pbrain_path(fx), os.path.join(fx.projects, 'brain-link'))
    for r in REPOS:
        push_remote(fx, r, 'new.txt', 'n\n')
    before = original_hash(dev_api)
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need(code == 0 and 'acme-link: skipped: a symlink into the session folder acme-dev2, not an original' in out, 'refresh says why: %s %s' % (out, err))
    need('brain-link: skipped: a symlink into the session folder acme-planner, not an original' in out, 'the planner folder too: %s' % out)
    need(original_hash(dev_api) == before and not os.path.exists(os.path.join(dev_api, 'new.txt')), 'the dev clone never moved')
    need(os.path.isfile(os.path.join(fx.projects, 'acme-api', 'new.txt')), 'a real original is still pulled')
    code, out, err = fx.run('--session', 'acme-planner', '--status')
    need(code == 0 and any(l.startswith('  acme-link: skipped') and 'not an original' in l for l in out.split('\n')), 'status says why: %s' % out)
    need(not any(l.startswith('  acme-link: branch') for l in out.split('\n')), 'status gives it no original line: %s' % out)
    need(any(l.startswith('  acme-api: branch') for l in out.split('\n')), 'a real original keeps its line')
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 0, 'remove is unchanged: %s %s' % (out, err))


@case
def nm_refresh_only_fast_forwards_even_when_the_clone_asks_for_a_merge_commit(fx):
    nm_created(fx)
    api = os.path.join(fx.projects, 'acme-api')
    sh(api, 'git', 'config', 'pull.ff', 'false')
    sh(api, 'git', 'config', 'merge.ff', 'false')
    push_remote(fx, 'acme-api', 'new.txt', 'n\n')
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need(code == 0 and 'acme-api: pulled 1 commit(s)' in out, 'pulled: %s %s' % (out, err))
    need(sh(api, 'git', 'rev-parse', 'HEAD') == sh(api, 'git', 'rev-parse', 'origin/main') and sh(api, 'git', 'rev-list', '--merges', 'HEAD') == '',
         'a fast-forward, never a merge commit')


def base_scripts(tmp):
    """The 0.28.4 templates, extracted from git into tmp; None outside the repo or without that revision."""
    rel = subprocess.run(['git', '-C', HERE, 'rev-parse', '--show-prefix'], capture_output=True, text=True).stdout.strip()
    if not rel or subprocess.run(['git', '-C', HERE, 'cat-file', '-e', BASE_REV + '^{commit}'], capture_output=True).returncode:
        return None
    dest = os.path.join(tmp, 'base-templates')
    os.makedirs(dest)
    arc = subprocess.run(['git', '-C', HERE, 'archive', BASE_REV, '--', '.'], capture_output=True)
    if arc.returncode:
        return None
    subprocess.run(['tar', '-x', '-C', dest], input=arc.stdout, check=True)
    return os.path.join(dest, 'session_workspace.py')


@case
def legacy_planner_output_equals_0_28_4(fx):
    """A plan with a dev on Workspace `main` (and the implicit ones) goes through the code of 0.28.4: same output, line by line."""
    base = base_scripts(fx.tmp)
    if base is None:
        raise Skip('git revision %s not available here: the legacy output was not compared' % BASE_REV)
    steps = [('--create',), ('--create', '--apply'), ('--status',), ('--refresh',), ('--repair',), ('--repair', '--apply'), ('--remove',), ('--remove', '--apply')]
    runs = []
    for tag, script in (('old', base), ('new', os.path.join(HERE, 'session_workspace.py'))):
        f = Fx(script, os.path.join(fx.tmp, tag), **LEGACY_PCFG)  # 0.28.4 knows only capitalised names
        os.makedirs(f.ws(capital('acme-planner'), '.claude'))  # a lane that already exists: this release makes no new capitalised folder
        outs = []
        for st in steps:
            if st == ('--refresh',):
                tidy_originals(f)  # the commit must not track the .claude and .env* files the clones ignore (0.29 never overwrites an ignored file)
                for r in REPOS:
                    push_from(os.path.join(f.projects, r), 'new.txt', 'n\n')
                with open(f.ws(capital('acme-planner'), 'acme-web', 'app.txt'), 'a') as fh:
                    fh.write('local edit\n')
            if st == ('--remove', '--apply'):
                sh(f.ws(capital('acme-planner'), 'acme-web'), 'git', 'checkout', '-q', '--', '.')
            code, out, err = f.run('--session', capital('acme-planner'), *st)
            said = ''.join(l for l in (out + err).splitlines(True) if not l.startswith('warning: legacy session name '))
            outs.append((st, code, re.sub(r'\b[0-9a-f]{7,40}\b', '<H>', said.replace(re.sub(r'[^A-Za-z0-9]', '-', f.tmp), '<S>').replace(f.tmp, '<T>'))))
        runs.append(outs)
    for a, b in zip(*runs):
        need(a == b, 'legacy output differs from %s for %s:\n--old--\n%s\n--new--\n%s' % (BASE_REV, ' '.join(a[0]), a[2], b[2]))
    need(any('pulled' in o[2] for o in runs[1]), 'sanity: the refresh step pulled something')


def refused_lines(out):
    return [l for l in out.split('\n') if l.startswith('refused:')]


@case
def remove_refuses_work_hidden_from_git_status(fx):
    created(fx)
    api = fx.ws('acme-dev2', 'acme-api')
    # 1. an untracked file in a clone whose config hides untracked files
    sh(api, 'git', 'config', 'status.showUntrackedFiles', 'no')
    open(os.path.join(api, 'WORK.txt'), 'w').write('real work\n')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 1 and any('uncommitted change' in l and 'WORK.txt' in l for l in refused_lines(out)) and os.path.isdir(api), 'hidden untracked file: %s' % out)
    os.unlink(os.path.join(api, 'WORK.txt'))
    # 2. an edit of a file flagged assume-unchanged, then skip-worktree
    for flag in ('assume-unchanged', 'skip-worktree'):
        sh(api, 'git', 'update-index', '--' + flag, 'app.txt')
        open(os.path.join(api, 'app.txt'), 'a').write('EDIT\n')
        code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
        need(code == 1 and any('app.txt' in l and 'hidden from git status' in l for l in refused_lines(out)) and os.path.isdir(api), '%s edit: %s' % (flag, out))
        sh(api, 'git', 'update-index', '--no-' + flag, 'app.txt')
        sh(api, 'git', 'checkout', '-q', '--', 'app.txt')
    # 3. a sparse checkout: the file is flagged and simply absent, nothing of anyone's is lost
    sh(api, 'git', 'update-index', '--skip-worktree', 'app.txt')
    os.unlink(os.path.join(api, 'app.txt'))
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 0 and not refused_lines(out) and not os.path.exists(fx.ws('acme-dev2')), 'a sparse (absent) file does not refuse: %s' % out)


@case
def remove_refuses_ignored_content_that_nothing_brings_back_and_names_it(fx):
    created(fx)
    api, web = fx.ws('acme-dev2', 'acme-api'), fx.ws('acme-dev2', 'acme-web')
    open(os.path.join(api, '.git', 'info', 'exclude'), 'a').write('notes/\n')
    os.makedirs(os.path.join(api, 'notes'))
    open(os.path.join(api, 'notes', 'design.md'), 'w').write('real\n')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 1 and any('acme-api' in l and 'notes' in l and 'move it out' in l for l in refused_lines(out)) and os.path.isdir(api),
         'ignored notes refuse and are named: %s' % out)
    shutil.rmtree(os.path.join(api, 'notes'))
    # an env file session-workspace copied passes while it is untouched, and is named once someone edited it
    env = os.path.join(web, '.env.local')
    need(os.path.isfile(env), 'fixture: the env file was copied')
    open(env, 'a').write('EXTRA=1\n')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 1 and any('acme-web' in l and '.env.local' in l for l in refused_lines(out)) and os.path.isdir(web), 'an edited env file refuses: %s' % out)
    shutil.copyfile(os.path.join(fx.projects, 'acme-web', '.env.local'), env)
    # a hand-made ignored env file the original does not have is someone's too
    open(os.path.join(web, '.env.mine'), 'w').write('X=1\n')
    open(os.path.join(web, '.git', 'info', 'exclude'), 'a').write('.env.mine\n')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 1 and any('.env.mine' in l for l in refused_lines(out)), 'an env file the original lacks refuses: %s' % out)


@case
def a_healthy_pushed_clone_with_dependency_output_and_untouched_env_files_is_removable(fx):
    created(fx)
    api, web = fx.ws('acme-dev2', 'acme-api'), fx.ws('acme-dev2', 'acme-web')
    for d in (api, web):
        for rel in ('node_modules/a.js', 'dist/b.js', '.next/c.js', 'pkg/__pycache__/d.pyc', 'tsconfig.tsbuildinfo', '.DS_Store'):
            q = os.path.join(d, rel)
            os.makedirs(os.path.dirname(q), exist_ok=True)
            open(q, 'w').write('1')
        open(os.path.join(d, '.git', 'info', 'exclude'), 'a').write('node_modules\ndist\n.next\n__pycache__\n*.tsbuildinfo\n.DS_Store\n')
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove')
    need(code == 0 and not refused_lines(out) and 'node_modules' in out, 'plan: nothing refused, the ignored output is listed: %s' % out)
    code, out, err = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('acme-dev2')), 'removed: %s %s' % (out, err))


@case
def nm_leftover_with_regenerable_output_is_safe_and_with_real_ignored_content_is_not_and_repair_and_remove_agree(fx):
    nm_created(fx)
    api, web = old_planner_clone(fx, 'acme-api'), old_planner_clone(fx, 'acme-web')
    open(os.path.join(web, '.git', 'info', 'exclude'), 'a').write('node_modules\n.turbo\n')
    for rel in ('node_modules/a.js', '.turbo/b.json'):
        os.makedirs(os.path.dirname(os.path.join(web, rel)), exist_ok=True)
        open(os.path.join(web, rel), 'w').write('1')
    open(os.path.join(api, '.git', 'info', 'exclude'), 'a').write('scratch.txt\n')
    open(os.path.join(api, 'scratch.txt'), 'w').write('keep me\n')
    out, lines = repair_lines(fx)
    need('NOT safe to delete' in lines['acme-api'] and 'scratch.txt' in lines['acme-api'], 'real ignored content: %s' % lines['acme-api'])
    need(lines['acme-web'].strip().startswith('no longer used') and 'safe to delete' in lines['acme-web'] and 'NOT' not in lines['acme-web'],
         'regenerable output only: %s' % lines['acme-web'])
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 1 and any('acme-api' in l and 'scratch.txt' in l for l in refused_lines(out)) and not any('acme-web' in l for l in refused_lines(out)) and os.path.isdir(api),
         'remove refuses what repair called not safe, and only that: %s' % out)
    os.unlink(os.path.join(api, 'scratch.txt'))
    out, lines = repair_lines(fx)
    need(all('safe to delete' in l and 'NOT' not in l for l in lines.values()), 'both safe now: %s' % lines)
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('acme-planner')), 'and remove goes through: %s %s' % (out, err))


@case
def nm_leftover_whose_commit_is_held_only_by_a_custom_ref_is_not_safe_but_a_reflog_only_commit_is(fx):
    nm_created(fx)
    api, web = old_planner_clone(fx, 'acme-api'), old_planner_clone(fx, 'acme-web')
    sh(api, 'git', 'checkout', '-q', '--detach')
    sh(api, 'git', 'commit', '-q', '--allow-empty', '-m', 'only in a custom ref')
    sh(api, 'git', 'update-ref', 'refs/keep/work', sh(api, 'git', 'rev-parse', 'HEAD'))
    sh(api, 'git', 'checkout', '-q', 'main')
    sh(api, 'git', 'commit', '-q', '--allow-empty', '-m', 'amended away')
    sh(web, 'git', 'commit', '-q', '--allow-empty', '-m', 'amended away')
    sh(web, 'git', 'reset', '-q', '--hard', 'HEAD~1')  # the commit lives in the reflog only
    sh(api, 'git', 'reset', '-q', '--hard', 'HEAD~1')
    sh(api, 'git', 'reflog', 'expire', '--expire=now', '--all')
    out, lines = repair_lines(fx)
    need('NOT safe to delete' in lines['acme-api'] and 'commits are on no remote' in lines['acme-api'], 'refs/keep/* holds a commit: %s' % lines['acme-api'])
    need('safe to delete' in lines['acme-web'] and 'NOT' not in lines['acme-web'], 'a reflog-only commit stays allowed: %s' % lines['acme-web'])
    code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    need(code == 1 and any('acme-api' in l and 'no remote' in l for l in refused_lines(out)) and os.path.isdir(api), 'remove refuses it too: %s' % out)


@case
def nm_the_remote_is_asked_for_tags_once_per_clone(fx):
    nm_created(fx)
    api = old_planner_clone(fx, 'acme-api')
    tagged_only(fx, api)
    shim = os.path.join(fx.tmp, 'shim')
    os.makedirs(shim)
    log = os.path.join(fx.tmp, 'ls-remote.log')
    real = shutil.which('git')
    with open(os.path.join(shim, 'git'), 'w') as fh:
        fh.write('#!/bin/sh\ncase "$*" in *ls-remote*) echo x >> "%s";; esac\nexec "%s" "$@"\n' % (log, real))
    os.chmod(os.path.join(shim, 'git'), 0o755)
    old = os.environ['PATH']
    os.environ['PATH'] = shim + os.pathsep + old
    try:
        code, out, err = fx.run('--session', 'acme-planner', '--remove', '--apply')
    finally:
        os.environ['PATH'] = old
    need(code == 1 and 'v1' in out, 'refused through the tag: %s %s' % (out, err))
    asked = len(open(log).read().split()) if os.path.exists(log) else 0
    need(asked == 1, 'one ls-remote for the one clone, got %d' % asked)


@case
def nm_a_symlink_into_a_folder_of_no_session_is_not_an_original_either(fx):
    nm_created(fx)
    stale = os.path.join(fx.projects, 'acme-dev9')
    os.makedirs(stale)
    sh(fx.tmp, 'git', 'clone', '-q', remote_of(fx, 'acme-web'), os.path.join(stale, 'acme-web'))
    os.symlink(os.path.join(stale, 'acme-web'), os.path.join(fx.projects, 'stale-web'))
    os.symlink(os.path.join('acme-dev9', 'acme-web'), os.path.join(fx.projects, 'rel-web'))
    push_remote(fx, 'acme-web', 'n.txt')
    before = sh(os.path.join(stale, 'acme-web'), 'git', 'rev-parse', 'HEAD')
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need(code == 0 and 'stale-web: skipped: a symlink into the session folder acme-dev9, not an original' in out
         and 'rel-web: skipped: a symlink into the session folder acme-dev9, not an original' in out, 'refresh says why: %s %s' % (out, err))
    need(sh(os.path.join(stale, 'acme-web'), 'git', 'rev-parse', 'HEAD') == before, 'the stale clone never moved')
    need(os.path.isfile(os.path.join(fx.projects, 'acme-web', 'n.txt')), 'the real original is still pulled')
    code, out, err = fx.run('--session', 'acme-planner', '--status')
    need(any(l.startswith('  stale-web: skipped') for l in out.split('\n')), 'status says why: %s' % out)


# ---------------------------------------------------------------- 0.29: move a dev out of the originals (--migrate), --return-originals
MIG_SESSIONS = [('acme-dev2', 'Quoter engine', 'acme-api, acme-web', 'own', 'acme-quoter'),
                ('acme-dev1', 'Base', 'acme-api, acme-web', 'main', 'acme'),
                ('acme-dev3', 'Docs lane', 'acme-docs', 'own', '—'), PLANNER]
MIG_WAVES = [('W1', '☐', 'acme-dev2', 'H1', '—', 1), ('W2', '☐', 'acme-dev1', 'H1', '—', 1), ('W3', '☐', 'acme-dev3', 'H1', '—', 1),
             ('W4', '☐', 'acme-dev1', 'H1', 'W2', 1)]


def mig_s7(projects):
    def body(w):
        return ('Work in %s/acme-api/src and %s/acme-web/app, read %s/acme-docs/README.md and %s/acme-api.\n'
                'Own note for %s.' % (projects, projects, projects, projects, w))
    return ''.join(plan_st.prompt(w, 'a', body(w), claim=True) for w, *_ in MIG_WAVES)


MIGCFG = {'sessions': MIG_SESSIONS, 'env_rows': ENV_ROWS, 'brain_hook': True, 'waves': MIG_WAVES, 's7': mig_s7}
FEATURE = 'feat/x'


def sp(fx, *args):
    p = subprocess.run([sys.executable, '-B', os.path.join(HERE, 'session_plan.py'), '--brain', fx.brain] + list(args), capture_output=True,
                       text=True, env={'PATH': os.environ.get('PATH', ''), 'HOME': fx.home, 'GIT_CONFIG_GLOBAL': os.devnull,
                                       'GIT_CONFIG_NOSYSTEM': '1'})
    return p.returncode, p.stdout, p.stderr


def commit_brain(fx, msg):
    sh(fx.brain, 'git', 'add', '-A')
    sh(fx.brain, 'git', 'commit', '-q', '-m', msg)
    sh(fx.brain, 'git', 'push', '-q')


def exec_text(fx, ref=None):
    """execute.md of the brain: the working tree, or as the remote holds it."""
    if ref:
        return sh(remote_of(fx, 'brain'), 'git', 'show', 'HEAD:execute.md')
    return open(os.path.join(fx.brain, 'execute.md'), encoding='utf-8').read()


def fence_of(text, wid):
    """The prompt fence of wave `wid` (its body lines)."""
    m = re.search(r'### %s · a [^\n]*\n\n```text\n(.*?)\n```' % wid, text, re.S)
    need(m is not None, 'no fence for %s' % wid)
    return m.group(1).split('\n')


def mig_ready(fx, claim=True):
    """The 0.28 state: Dev1 works in the originals on a pushed feature branch, its prompts are stamped, W2 is claimed (🔄)."""
    add_original(fx, 'acme-docs')
    tidy_originals(fx)
    for r in REPOS:
        d = os.path.join(fx.projects, r)
        sh(d, 'git', 'checkout', '-q', '-b', FEATURE)
        push_from_branch(d, 'feat.txt', 'feature work\n')
    code, out, err = sp(fx, '--stamp')
    need(code == 0, 'legacy stamp: %s %s' % (out, err))
    commit_brain(fx, 'stamp')
    if claim:
        fp = re.search(r'PLAN: W2 · ([0-9a-f]{12})', exec_text(fx)).group(1)
        code, out, err = sp(fx, '--claim', 'W2', '--plan', fp, '--session', 'acme-dev1')
        need(code == 0 and 'claim ok' in out, 'claim: %s %s' % (out, err))


def push_from_branch(path, name, text):
    with open(os.path.join(path, name), 'w') as fh:
        fh.write(text)
    sh(path, 'git', 'add', '-A')
    sh(path, 'git', 'commit', '-q', '-m', 'add ' + name)
    sh(path, 'git', 'push', '-q', '-u', 'origin', sh(path, 'git', 'rev-parse', '--abbrev-ref', 'HEAD'))


def orig_state(fx):
    """Every original: working tree, index, branches, HEAD, stash (original_hash) plus the index listing."""
    out = {}
    for r in sorted(os.listdir(fx.projects)):
        p = os.path.join(fx.projects, r)
        if os.path.isdir(os.path.join(p, '.git')):
            out[r] = original_hash(p) + sh(p, 'git', 'ls-files', '-s') + sh(p, 'git', 'rev-parse', '--symbolic-full-name', 'HEAD')
    return out


def brain_state(fx):
    h = hashlib.sha256()
    for n in sorted(os.listdir(fx.brain)):
        q = os.path.join(fx.brain, n)
        if os.path.isfile(q):
            h.update(open(q, 'rb').read())
    return (sh(fx.brain, 'git', 'rev-parse', 'HEAD'), sh(remote_of(fx, 'brain'), 'git', 'rev-parse', 'HEAD'), h.hexdigest(),
            sh(fx.brain, 'git', 'status', '--porcelain'))


def migrate(fx, *extra, dev='acme-dev1'):
    return fx.run('--session', dev, '--migrate', *extra)


def env_rows_of(text):
    return [l for l in text.split('\n') if re.match(r'^\| acme-dev\d \| \d', l)]


def sessions_rows_of(text):
    return [l for l in text.split('\n') if re.match(r'^\| acme-(dev\d|planner) \| ', l) and ('own' in l or 'main' in l or 'planner' in l)]


@case
def migrate_refuses_each_missing_piece_before_changing_anything(fx):
    mig_ready(fx)
    api, web = os.path.join(fx.projects, 'acme-api'), os.path.join(fx.projects, 'acme-web')

    def tracked_edit():
        open(os.path.join(api, 'app.txt'), 'a').write('edit\n')
        return lambda: sh(api, 'git', 'checkout', '-q', '--', 'app.txt')

    def untracked():
        open(os.path.join(api, 'new.txt'), 'w').write('n\n')
        return lambda: os.unlink(os.path.join(api, 'new.txt'))

    def hidden():
        sh(api, 'git', 'update-index', '--assume-unchanged', 'app.txt')
        open(os.path.join(api, 'app.txt'), 'a').write('hidden\n')

        def undo():
            sh(api, 'git', 'update-index', '--no-assume-unchanged', 'app.txt')
            sh(api, 'git', 'checkout', '-q', '--', 'app.txt')
        return undo

    def unpushed():
        open(os.path.join(api, 'u.txt'), 'w').write('u\n')
        sh(api, 'git', 'add', '-A')
        sh(api, 'git', 'commit', '-q', '-m', 'unpushed')
        return lambda: sh(api, 'git', 'reset', '-q', '--hard', 'HEAD~1')

    def stash():
        open(os.path.join(api, 'app.txt'), 'a').write('stashed\n')
        sh(api, 'git', 'stash', '-q')
        return lambda: sh(api, 'git', 'stash', 'drop', '-q')

    def detached():
        sh(api, 'git', 'checkout', '-q', '--detach')
        return lambda: sh(api, 'git', 'checkout', '-q', FEATURE)

    def local_only():
        sh(api, 'git', 'checkout', '-q', '-b', 'local-only')
        return lambda: (sh(api, 'git', 'checkout', '-q', FEATURE), sh(api, 'git', 'branch', '-q', '-D', 'local-only'))

    scenarios = [('uncommitted change: app.txt', tracked_edit), ('uncommitted change: new.txt', untracked),
                 ('hidden from git status', hidden), ('1 commit(s) of the current branch are not on origin (push them: git push origin', unpushed), ('1 stash(es)', stash),
                 ('HEAD is detached', detached), ('branch local-only is not on the remote', local_only)]
    for needle, setup in scenarios:
        undo = setup()
        before, brain, snap = orig_state(fx), brain_state(fx), fx.snapshot()
        code, out, err = migrate(fx, '--apply')
        need(code == 1 and 'refused: acme-api: ' in out and needle in out and 'nothing was changed' in out, '%s: exit %s: %s %s' % (needle, code, out, err))
        need(not os.path.exists(fx.ws('acme-dev1')), '%s: a dev folder was created' % needle)
        need(orig_state(fx) == before and brain_state(fx) == brain and fx.snapshot() == snap, '%s: something changed' % needle)
        undo()
    # two repos at once: each one is listed with what it is missing
    undo = (stash(), untracked())
    open(os.path.join(web, 'w.txt'), 'w').write('w\n')
    code, out, _ = migrate(fx, '--apply')
    need(code == 1 and 'refused: acme-api: 1 stash(es)' in out and 'refused: acme-web: uncommitted change: w.txt' in out
         and 'commit it' in out and 'apply or drop' in out, 'both repos listed: %s' % out)
    code, out, _ = migrate(fx)
    need(code == 1 and 'refused' in out and not os.path.exists(fx.ws('acme-dev1')), 'the dry run refuses the same way: %s' % out)


@case
def migrate_dry_run_writes_nothing_and_lists_the_stamp_lines(fx):
    mig_ready(fx)
    before, orig, brain = fx.snapshot(), orig_state(fx), brain_state(fx)
    code, out, err = migrate(fx)
    need(code == 0 and 'plan only' in out and 'would set Workspace main -> own, shifts 300/3000, project id acme-dev1' in out, 'dry run: %s %s' % (out, err))
    need('would clone' in out and 'would put the clone on branch %s' % FEATURE in out and 'would verify 2 repo(s)' in out, out)
    need('would change' in out and 'cwd %s/acme-dev1' % fx.projects in out and 'ENV: %s/acme-dev1/.session-env' % fx.projects in out
         and '%s/acme-dev1/acme-api/src' % fx.projects in out, 'the stamp lines are listed: %s' % out)
    need(fx.snapshot() == before and orig_state(fx) == orig and brain_state(fx) == brain and not os.path.exists(fx.ws('acme-dev1')),
         'the dry run wrote something')


def migrated(fx, claim=True):
    mig_ready(fx, claim)
    code, out, err = migrate(fx, '--apply')
    need(code == 0, 'migrate exit %s: %s %s' % (code, out, err))
    return out


@case
def migrate_moves_the_dev_stamps_its_waves_and_leaves_the_originals_alone(fx):
    mig_ready(fx)
    old = exec_text(fx)
    legacy = {w: fence_of(old, w) for w in ('W1', 'W2', 'W3', 'W4')}
    claim_commit = sh(fx.brain, 'git', 'log', '--format=%H', '--grep', 'claim wave W2')
    nonce = re.search(r'claim-id: (\w+)', sh(fx.brain, 'git', 'log', '-1', '--format=%B', claim_commit)).group(1)
    code, out, _ = sp(fx, '--stamp')
    need(code == 0 and fence_of(exec_text(fx), 'W2') == legacy['W2'], 'a regular --stamp leaves the 🔄 wave alone')
    orig, state = orig_state(fx), {r: (sh(os.path.join(fx.projects, r), 'git', 'rev-parse', '--abbrev-ref', 'HEAD'), sh(os.path.join(fx.projects, r), 'git', 'rev-parse', 'HEAD')) for r in REPOS}
    code, out, err = migrate(fx, '--apply')
    need(code == 0, 'migrate: %s %s' % (out, err))
    for n in ('step 1/6', 'step 2/6', 'step 3/6', 'step 4/6', 'step 5/6', 'step 6/6'):
        need(n in out, n)
    need(out.index('step 1/6') < out.index('step 2/6') < out.index('step 3/6') < out.index('step 4/6') < out.index('step 5/6') < out.index('step 6/6'), 'order')
    need(orig_state(fx) == orig, 'an original changed (HEAD, branch, index or files)')
    for r in REPOS:  # the clone: same branch, same commit, upstream set
        d = fx.ws('acme-dev1', r)
        need((sh(d, 'git', 'rev-parse', '--abbrev-ref', 'HEAD'), sh(d, 'git', 'rev-parse', 'HEAD')) == state[r], r + ': branch and commit')
        need(sh(d, 'git', 'rev-parse', '--abbrev-ref', '@{u}') == 'origin/' + FEATURE and sh(d, 'git', 'status', '--porcelain') == '', r + ': upstream, clean')
        need(os.path.islink(os.path.join(d, 'ai-brain')) and os.access(os.path.join(d, '.git', 'hooks', 'pre-push'), os.X_OK), r + ': link and hook')
    env = open(fx.ws('acme-dev1', '.session-env')).read()
    need('SESSION_DEV_SHIFT=300' in env and 'SESSION_STACK_SHIFT=3000' in env and 'SESSION_PROJECT_ID=acme-dev1' in env, 'env with the dev shift: %s' % env)
    new = exec_text(fx, 'remote')
    need(new == exec_text(fx).strip(), 'the remote and the working tree hold the same execute.md')
    rows = {l.split('|')[1].strip(): l for l in sessions_rows_of(new)}
    need(rows['acme-dev1'].split('|')[4].strip() == 'own' and rows['acme-dev2'] == [l for l in sessions_rows_of(old) if 'dev2' in l][0]
         and rows['acme-dev3'] == [l for l in sessions_rows_of(old) if 'dev3' in l][0], 'only the Dev1 Sessions row changed: %s' % rows)
    need([l for l in env_rows_of(new) if 'dev1' not in l] == [l for l in env_rows_of(old) if 'dev1' not in l]
         and '| acme-dev1 | 1 | 300 | 3000 | acme-dev1 |' in env_rows_of(new) and len(env_rows_of(new)) == 3, 'the other shifts are unchanged: %s' % env_rows_of(new))
    f = fence_of(new, 'W2')  # 🔄: new SESSION and ENV lines, same PLAN, paths of the moved repos
    need(f[1] == 'SESSION: acme-dev1 · cwd %s/acme-dev1 · waits —' % fx.projects, 'SESSION line: %s' % f[1])
    need(f[2] == 'ENV: %s/acme-dev1/.session-env · dev 1 · dev shift 300 · stack shift 3000' % fx.projects, 'ENV line: %s' % f[2])
    body = '\n'.join(f)
    need('%s/acme-dev1/acme-api/src and %s/acme-dev1/acme-web/app' % (fx.projects, fx.projects) in body and '%s/acme-dev1/acme-api.' % fx.projects in body,
         'moved repos: %s' % body)
    need('%s/acme-docs/README.md' % fx.projects in body and '%s/acme-dev1/acme-docs' % fx.projects not in body, 'a repo that did not move keeps its path')
    need(any(l.startswith('CLAIM: ') for l in f) and any(l.startswith('PLAN: W2 · ') for l in f), 'the CLAIM and PLAN lines stay')
    g = fence_of(new, 'W4')  # ☐: stamped as --stamp does
    need(g[1] == 'SESSION: acme-dev1 · cwd %s/acme-dev1 · waits W2' % fx.projects and g[2].startswith('ENV: ') and '%s/acme-dev1/acme-api/src' % fx.projects in '\n'.join(g), 'W4: %s' % g[:4])
    need(fence_of(new, 'W1') == legacy['W1'] and fence_of(new, 'W3') == legacy['W3'], 'the other devs\' prompts are untouched')
    need(re.search(r'\| 🔄 \| \*\*W2\*\*', open(os.path.join(fx.brain, 'task.md'), encoding='utf-8').read()) is not None, 'W2 stays 🔄 in task.md')
    need(sh(fx.brain, 'git', 'log', '--format=%H', '--grep', 'claim-id: ' + nonce) == claim_commit, 'the claim commit (and its claim-id) is still in the brain')
    code, out, _ = sp(fx, '--check')
    need(code == 0 and 'still in the original clones' not in out, 'check after the move: %s' % out)
    code, out, _ = sp(fx, '--stamp')
    need(code == 0 and 'unchanged' in out and 'stamp unchanged' in out, 'a regular --stamp after the move changes nothing: %s' % out)


@case
def migrate_prints_where_to_open_what_stays_behind_and_the_empty_database(fx):
    mig_ready(fx)
    open(os.path.join(fx.projects, 'acme-api', 'local-notes.db'), 'w').write('db\n')
    sh(os.path.join(fx.projects, 'acme-api'), 'git', 'worktree', 'add', '-q', '-b', 'wt-branch', os.path.join(fx.tmp, 'linked-wt'))
    open(os.path.join(fx.projects, 'acme-api', '.git', 'info', 'exclude'), 'a').write('local-notes.db\n')
    code, out, err = migrate(fx, '--apply')
    need(code == 0, '%s %s' % (out, err))
    need('Open the session of acme-dev1 in: %s' % fx.ws('acme-dev1') in out and 'Close the old session' in out, 'open and close: %s' % out)
    need('acme-api: git-ignored content that is not regenerable stays in the original: local-notes.db' in out
         and 'linked worktree(s) stay where they are: %s' % os.path.join(fx.tmp, 'linked-wt') in out, 'what stays behind: %s' % out)
    need('local database of project id acme-dev1 starts empty' in out and 'set -a; . ../.session-env; set +a' in out and 'SESSION-ENV.md' in out, 'database line: %s' % out)
    need('--return-originals' in out, 'the originals are returned separately')


@case
def migrate_on_an_own_dev_says_so_and_changes_nothing(fx):
    migrated(fx)
    before, orig, brain = fx.snapshot(), orig_state(fx), brain_state(fx)
    code, out, err = migrate(fx, '--apply')
    need(code == 0 and 'already own' in out and 'nothing to move' in out, 'second run: %s %s' % (out, err))
    need(fx.snapshot() == before and orig_state(fx) == orig and brain_state(fx) == brain, 'a second run changed something')
    code, out, _ = migrate(fx)
    need(code == 0 and 'already own' in out, 'dry run too: %s' % out)
    code, out, _ = migrate(fx, '--apply', dev='acme-dev2')
    need(code == 0 and 'already own' in out, 'a dev that was always own: %s' % out)
    code, out, _ = migrate(fx, '--apply', dev='acme-planner')
    need(code == 1 and 'planner' in out and 'owns no clones' in out, 'the planner is not moved: %s' % out)


DRIVER = ('import importlib.util, sys\n'
          'spec = importlib.util.spec_from_file_location("swx", sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n'
          'def boom(*a, **k): raise SystemExit(99)\n'
          'setattr(m, sys.argv[2], boom)\n'
          'sys.exit(m.main(sys.argv[3:]))\n')


def interrupted(fx, step, *args):
    """Run session-workspace with function `step` replaced by one that stops the process (exit 99): what an interruption leaves."""
    env = {'PATH': os.environ.get('PATH', ''), 'HOME': fx.home, 'CLAUDE_CONFIG_DIR': fx.cfg, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
    p = subprocess.run([sys.executable, '-B', '-c', DRIVER, fx.script, step, '--brain', fx.brain] + list(args), capture_output=True, text=True, env=env)
    fx.output.append(p.stdout + p.stderr)
    need(p.returncode == 99, 'the run was not interrupted at %s: %s %s %s' % (step, p.returncode, p.stdout, p.stderr))
    return p.stdout


def dev1_row(fx, ref=None):
    return [l for l in sessions_rows_of(exec_text(fx, ref)) if 'acme-dev1' in l][0].split('|')[4].strip()


@case
def migrate_interrupted_after_step_2_3_or_4_finishes_on_the_next_run(fx):
    mig_ready(fx)
    orig = orig_state(fx)
    interrupted(fx, 'step_verify', '--session', 'acme-dev1', '--migrate', '--apply')  # after step 2: clones exist, plan untouched
    need(os.path.isdir(fx.ws('acme-dev1', 'acme-web', '.git')) and dev1_row(fx, 'remote') == 'main', 'after step 2 the plan is still main')
    interrupted(fx, 'step_plan', '--session', 'acme-dev1', '--migrate', '--apply')  # after step 3
    need(dev1_row(fx, 'remote') == 'main' and orig_state(fx) == orig, 'after step 3 the plan is still main')
    interrupted(fx, 'step_stamp', '--session', 'acme-dev1', '--migrate', '--apply')  # after step 4: own, but the 🔄 prompt still at the root
    need(dev1_row(fx, 'remote') == 'own' and 'cwd %s ·' % fx.root in '\n'.join(fence_of(exec_text(fx, 'remote'), 'W2')), 'after step 4: own, W2 still at the root')
    need(sp(fx, '--check')[0] == 0, 'the plan after step 4 is valid')
    code, out, err = migrate(fx, '--apply')
    need(code == 0 and 'already own in the plan' in out and 'stopped' not in out, 're-run: %s %s' % (out, err))
    new = exec_text(fx, 'remote')
    need(fence_of(new, 'W2')[1].startswith('SESSION: acme-dev1 · cwd %s/acme-dev1 ·' % fx.projects), 'W2 stamped by the re-run')
    need(len(env_rows_of(new)) == 3 and len([l for l in new.split('\n') if l.startswith('| projects/acme-dev1/ |')]) == 0, 'no duplicated row')
    need(sh(fx.brain, 'git', 'log', '--oneline', '--grep', 'move session acme-dev1').count('\n') == 0 and 'move session' in sh(fx.brain, 'git', 'log', '--oneline', '--grep', 'move session acme-dev1'),
         'the plan row was committed once')
    need(len(sh(fx.brain, 'git', 'log', '--oneline', '--grep', 'workspace row for session acme-dev1').split('\n')) == 1, 'the README row was committed once')
    need(orig_state(fx) == orig and migrate(fx, '--apply')[1].count('already own') == 1, 'originals intact, then it is own')


@case
def migrate_stops_before_the_plan_when_a_clone_differs_from_its_original(fx):
    mig_ready(fx)
    api = os.path.join(fx.projects, 'acme-api')
    interrupted(fx, 'step_verify', '--session', 'acme-dev1', '--migrate', '--apply')
    sh(fx.ws('acme-dev1', 'acme-api'), 'git', 'commit', '-q', '--allow-empty', '-m', 'dev work in the clone')  # the clone moves on
    brain = brain_state(fx)
    code, out, err = migrate(fx, '--apply')
    need(code == 1 and 'holds work of its own' in out, 'a clone with its own work is not moved: %s %s' % (out, err))
    need(brain_state(fx) == brain and dev1_row(fx, 'remote') == 'main', 'the plan is untouched')
    need(sh(api, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == FEATURE, 'the original stays')


@case
def migrate_leaves_an_unpublished_planner_draft_in_the_working_tree_and_out_of_the_commit(fx):
    mig_ready(fx)
    path = os.path.join(fx.brain, 'execute.md')
    text = open(path, encoding='utf-8').read()
    draft = text.replace('| acme-dev3 | Docs lane |', '| acme-dev3 | Docs lane DRAFT |', 1).replace('Own note for W3.', 'Own note for W3 DRAFT.', 1)
    need(draft != text, 'draft edit')
    open(path, 'w', encoding='utf-8').write(draft)
    code, out, err = migrate(fx, '--apply')
    need(code == 0, '%s %s' % (out, err))
    pub = exec_text(fx, 'remote')
    need('DRAFT' not in pub and dev1_row(fx, 'remote') == 'own', 'the pushed text holds the move and no draft')
    now = exec_text(fx)
    need('Docs lane DRAFT' in now and 'Own note for W3 DRAFT.' in now and dev1_row(fx) == 'own', 'the working tree keeps the draft and has the move')
    need(sh(fx.brain, 'git', 'status', '--porcelain') == 'M execute.md', 'the draft stays uncommitted: %s' % sh(fx.brain, 'git', 'status', '--porcelain'))


@case
def migrate_with_a_planner_draft_commit_unpushed_merges_when_it_is_away_from_the_row(fx):
    pcreated(fx)  # 0.28 planner: its own brain clone, with drafts
    mig_ready(fx)
    pb = pbrain_path(fx)
    sh(pb, 'git', 'pull', '-q', '--ff-only')

    def draft(old, new, msg):
        p = os.path.join(pb, 'execute.md')
        t = open(p, encoding='utf-8').read()
        need(old in t, 'draft target %s' % old)
        open(p, 'w', encoding='utf-8').write(t.replace(old, new, 1))
        sh(pb, 'git', 'add', '-A')
        sh(pb, 'git', 'commit', '-q', '-m', msg)
    draft('| acme-planner | Planning |', '| acme-planner | Planning v2 |', 'draft other row')
    code, out, err = migrate(fx, '--apply')
    need(code == 0, '%s %s' % (out, err))
    sync = subprocess.run([sys.executable, '-B', os.path.join(HERE, 'brain_lock.py'), '--brain', pb, 'sync'], capture_output=True, text=True,
                          env={'PATH': os.environ.get('PATH', ''), 'HOME': fx.home, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'})
    need(sync.returncode == 0, 'a draft on another row replays cleanly: %s %s' % (sync.stdout, sync.stderr))
    t = open(os.path.join(pb, 'execute.md'), encoding='utf-8').read()
    need('Planning v2' in t and dev1_row_text(t) == 'own', 'the clone has its draft and the move')


@case
def migrate_with_a_planner_draft_on_the_dev_row_conflicts_at_the_planners_sync_and_loses_nothing(fx):
    pcreated(fx)
    mig_ready(fx)
    pb = pbrain_path(fx)
    sh(pb, 'git', 'pull', '-q', '--ff-only')
    p = os.path.join(pb, 'execute.md')
    t = open(p, encoding='utf-8').read()
    open(p, 'w', encoding='utf-8').write(t.replace('| acme-dev1 | Base |', '| acme-dev1 | Base platform |', 1))
    sh(pb, 'git', 'add', '-A')
    sh(pb, 'git', 'commit', '-q', '-m', 'draft same row')
    need(migrate(fx, '--apply')[0] == 0, 'the move itself does not depend on the draft')
    sync = subprocess.run([sys.executable, '-B', os.path.join(HERE, 'brain_lock.py'), '--brain', pb, 'sync'], capture_output=True, text=True,
                          env={'PATH': os.environ.get('PATH', ''), 'HOME': fx.home, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'})
    need(sync.returncode == 3 and 'conflict' in sync.stderr and 'left in place' in sync.stderr, 'the planner is told: %s %s' % (sync.returncode, sync.stderr))
    need('Base platform' in open(p, encoding='utf-8').read() and 'draft same row' in sh(pb, 'git', 'log', '--format=%s'), 'the draft commit is kept')


def dev1_row_text(text):
    return [l for l in sessions_rows_of(text) if 'acme-dev1' in l][0].split('|')[4].strip()


@case
def return_originals_puts_each_original_back_and_skips_what_it_must(fx):
    migrated(fx)
    api, web, docs = (os.path.join(fx.projects, r) for r in ('acme-api', 'acme-web', 'acme-docs'))
    open(os.path.join(web, 'mine.txt'), 'w').write('not committed\n')  # acme-web: dirty -> skipped
    push_remote(fx, 'acme-docs', 'docs-new.txt')  # acme-docs: on main already, behind -> pulled
    before, snap = orig_state(fx), fx.snapshot()
    code, out, err = fx.run('--return-originals')
    need(code == 1 and 'acme-api: would switch from %s to main' % FEATURE in out and 'acme-web: skipped: on %s, not switched: uncommitted change: mine.txt' % FEATURE in out
         and 'acme-docs: would pull --ff-only' in out and 'plan only' in out, 'dry run: %s %s' % (out, err))
    need(orig_state(fx) == before and fx.snapshot() == snap, 'the dry run changed something')
    code, out, err = fx.run('--return-originals', '--apply')
    need(code == 1 and 'acme-api: switched from %s to main; pulled 0' % FEATURE not in out, 'exit 1 when one is skipped: %s' % out)
    need(sh(api, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == 'main' and 'switched from %s to main' % FEATURE in out, 'acme-api back on main: %s' % out)
    need(sh(web, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == FEATURE and os.path.isfile(os.path.join(web, 'mine.txt')), 'the dirty one did not move')
    need(os.path.isfile(os.path.join(docs, 'docs-new.txt')) and 'acme-docs: pulled 1 commit(s)' in out, 'on main: fast-forwarded: %s' % out)
    need(sh(api, 'git', 'rev-parse', '--verify', '-q', 'refs/heads/' + FEATURE) and not os.path.exists(os.path.join(api, 'feat.txt')), 'the branch is kept, the files of main are back')
    os.unlink(os.path.join(web, 'mine.txt'))
    code, out, err = fx.run('--return-originals', '--apply')
    need(code == 0 and 'acme-web: switched from %s to main' % FEATURE in out and 'acme-api: up to date' in out, 'the rest: %s %s' % (out, err))
    need(sh(web, 'git', 'rev-parse', '--verify', '-q', 'refs/heads/' + FEATURE), 'no branch deleted')
    unpushed = os.path.join(web, 'x.txt')
    sh(web, 'git', 'checkout', '-q', FEATURE)
    open(unpushed, 'w').write('x\n')
    sh(web, 'git', 'add', '-A')
    sh(web, 'git', 'commit', '-q', '-m', 'local only')
    code, out, _ = fx.run('--return-originals', '--apply')
    need(code == 1 and 'acme-web: skipped: on %s, not switched: 1 commit(s) of the current branch are not on origin' % FEATURE in out and sh(web, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == FEATURE,
         'a commit on no remote stops the switch: %s' % out)


@case
def return_originals_is_refused_in_a_legacy_plan_and_while_a_started_wave_is_at_the_root(fx):
    mig_ready(fx)
    orig = orig_state(fx)
    code, out, _ = fx.run('--return-originals', '--apply')
    need(code == 1 and 'Workspace main (acme-dev1)' in out and orig_state(fx) == orig, 'legacy plan: %s' % out)
    interrupted(fx, 'step_stamp', '--session', 'acme-dev1', '--migrate', '--apply')  # own, but W2 (🔄) still stamped at the root
    orig = orig_state(fx)
    code, out, _ = fx.run('--return-originals', '--apply')
    need(code == 1 and 'wave(s) W2 in progress are still stamped at the project root' in out and orig_state(fx) == orig, '🔄 at the root: %s' % out)
    code, out, _ = fx.run('--return-originals')
    need(code == 1 and 'W2' in out, 'the dry run refuses too: %s' % out)
    need(migrate(fx, '--apply')[0] == 0, 'finish the move')
    code, out, _ = fx.run('--return-originals')
    need(code == 0 and 'would switch' in out, 'after the move it plans: %s' % out)


@case
def the_0_28_project_goes_through_migrate_return_originals_and_the_planner_at_the_root(fx):
    """0.28: planner folder with code clones, Dev1 on main, Dev2 own. Renovated scripts (these) -> --migrate -> --return-originals -> planner at the root."""
    pcreated(fx)
    need(os.path.isdir(fx.ws('acme-planner', 'acme-api', '.git')), 'a 0.28 planner folder holds code clones')
    need(fx.run('--session', 'acme-dev2', '--create', '--apply')[0] == 0, 'Dev2 own folder')
    mig_ready(fx)
    plan = json.loads(sp(fx, '--json')[1])
    need(plan['planner']['cwd'].endswith('acme-planner') and 'folder' not in plan['planner'], 'before: planner in its folder (legacy): %r' % plan['planner'])
    code, out, err = migrate(fx, '--apply')
    need(code == 0, 'migrate: %s %s' % (out, err))
    code, out, err = fx.run('--return-originals', '--apply')
    need(code == 0, 'return-originals: %s %s' % (out, err))
    plan = json.loads(sp(fx, '--json')[1])
    need(plan['errors'] == [] and plan['planner']['cwd'] == fx.root and plan['planner']['folder'] == fx.ws('acme-planner'), 'after: planner at the root: %r %r' % (plan['errors'], plan['planner']))
    code, out, err = fx.run('--session', 'acme-planner', '--repair')
    need(code == 0 and 'acme-api' in out and 'safe to delete' in out and os.path.isdir(fx.ws('acme-planner', 'acme-api', '.git')), 'repair lists the old clones and deletes none: %s %s' % (out, err))
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need(code == 0 and 'ai-brain clone: synced' in out and 'acme-api: up to date' in out, 'refresh from the root: %s %s' % (out, err))
    need(dev1_row_text(open(os.path.join(pbrain_path(fx), 'execute.md'), encoding='utf-8').read()) == 'own', 'the planner\'s brain clone has the move')
    code, out, err = fx.run('--session', 'acme-planner', '--status')
    need(code == 0 and 'originals' in out and 'acme-api: branch main · clean' in out and ' ok' in out, 'status: %s %s' % (out, err))
    need(fx.run('--session', 'acme-planner', '--create', '--apply')[0] == 0, 'create (brain clone only) is idempotent')


@case
def an_old_local_only_branch_and_a_stash_never_stop_migrate_or_return_originals(fx):
    """Only the CURRENT branch has to be on a remote: an old squash-merged local branch stays (listed), --migrate and --return-originals go on."""
    mig_ready(fx)
    api = os.path.join(fx.projects, 'acme-api')
    sh(api, 'git', 'checkout', '-q', '-b', 'old-squashed', 'main')
    open(os.path.join(api, 'old.txt'), 'w').write('old\n')
    sh(api, 'git', 'add', '-A')
    sh(api, 'git', 'commit', '-q', '-m', 'old local work')
    old = sh(api, 'git', 'rev-parse', 'old-squashed')
    sh(api, 'git', 'checkout', '-q', FEATURE)
    code, out, _ = migrate(fx)
    need(code == 0 and 'acme-api: stays in the original: old-squashed (1 commits on no remote)' in out, 'dry run lists it: %s' % out)
    code, out, err = migrate(fx, '--apply')
    need(code == 0 and 'acme-api: stays in the original: old-squashed (1 commits on no remote)' in out.split('step 6/6')[1], 'final output lists it: %s %s' % (out, err))
    need(sh(api, 'git', 'rev-parse', 'old-squashed') == old, 'the branch is still there')
    open(os.path.join(fx.projects, 'acme-web', 'app.txt'), 'a').write('stashed\n')
    sh(os.path.join(fx.projects, 'acme-web'), 'git', 'stash', '-q')
    code, out, err = fx.run('--return-originals', '--apply')
    need(code == 0 and sh(api, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == 'main' and sh(api, 'git', 'rev-parse', 'old-squashed') == old, 'returned: %s %s' % (out, err))
    need('stays in the original: old-squashed (1 commits on no remote)' in out and 'a stash (1)' in out, 'information lines: %s' % out)


@case
def migrate_checks_the_originals_again_right_before_the_row_flips(fx):
    """Once the row says own the originals are protected: work added after an interruption stops a re-run before step 4."""
    mig_ready(fx)
    interrupted(fx, 'step_plan', '--session', 'acme-dev1', '--migrate', '--apply')  # after step 3
    open(os.path.join(fx.projects, 'acme-api', 'late.txt'), 'w').write('late work\n')
    code, out, _ = migrate(fx, '--apply')
    need(code == 1 and 'uncommitted change: late.txt' in out and dev1_row(fx, 'remote') == 'main', 're-run refuses: %s' % out)
    # the same check guards step 4 itself: the work appears between step 1 and step 4
    os.unlink(os.path.join(fx.projects, 'acme-api', 'late.txt'))
    src = open(fx.script, encoding='utf-8').read()
    need('stopped before step 4' in src, 'step 4 has its own re-check')
    env = {'PATH': os.environ.get('PATH', ''), 'HOME': fx.home, 'CLAUDE_CONFIG_DIR': fx.cfg, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
    drv = (DRIVER.split('def boom')[0] + 'real = m.step_verify\n'
           'def late(ctx, state):\n    open(sys.argv[2], "w").write("late work")\n    return real(ctx, state)\n'
           'm.step_verify = late\nsys.exit(m.main(sys.argv[3:]))\n')
    p = subprocess.run([sys.executable, '-B', '-c', drv, fx.script, os.path.join(fx.projects, 'acme-web', 'late2.txt'), '--brain', fx.brain,
                        '--session', 'acme-dev1', '--migrate', '--apply'], capture_output=True, text=True, env=env)
    need(p.returncode == 1 and 'stopped before step 4' in p.stdout and dev1_row(fx, 'remote') == 'main', 'the re-check before step 4: %s %s' % (p.stdout, p.stderr))



# ---------------------------------------------------------------- 0.29 audit: git-ignored files, re-runs, origin, odd originals
def clash_of(fx, name, ignore, target_files, disk_files):
    """ignored_clash of a scratch repo: `target` tracks target_files (force-added), the disk (on main) holds disk_files; (reason, repo path)."""
    d = os.path.join(fx.tmp, 'clash-' + name)
    os.makedirs(d)
    sh(d, 'git', 'init', '-q', '-b', 'main')
    sh(d, 'git', 'config', 'user.name', 'T')
    sh(d, 'git', 'config', 'user.email', 't@acme.example')
    open(os.path.join(d, '.gitignore'), 'w').write(ignore)
    sh(d, 'git', 'add', '-A')
    sh(d, 'git', 'commit', '-q', '-m', 'a')
    sh(d, 'git', 'switch', '-q', '-c', 'target')
    for p, c in target_files.items():
        os.makedirs(os.path.dirname(os.path.join(d, p)) or d, exist_ok=True)
        open(os.path.join(d, p), 'w').write(c)
        sh(d, 'git', 'add', '-f', p)
    sh(d, 'git', 'commit', '-q', '--allow-empty', '-m', 'target')
    sh(d, 'git', 'switch', '-q', 'main')
    for p, c in disk_files.items():
        os.makedirs(os.path.dirname(os.path.join(d, p)) or d, exist_ok=True)
        open(os.path.join(d, p), 'w').write(c)
    return load_module(fx).ignored_clash(d, 'target'), d


@case
def the_ignored_file_helper_tells_a_different_file_an_identical_one_a_directory_for_a_file_and_a_file_for_a_directory(fx):
    msg = 'would overwrite the git-ignored file %s: move or rename it first'
    need(clash_of(fx, 'same', 'ign/\n', {'ign/a.txt': 'x\n'}, {'ign/a.txt': 'x\n'})[0]
         == 'the git-ignored file ign/a.txt is in the way (same content as target): delete or move it first', 'identical content refuses too, with its own message')
    need(clash_of(fx, 'diff', 'ign/\n', {'ign/a.txt': 'x\n'}, {'ign/a.txt': 'mine\n'})[0] == msg % 'ign/a.txt', 'different content in a collapsed folder')
    need(clash_of(fx, 'fdiff', 'a.txt\n', {'a.txt': 'x\n'}, {'a.txt': 'mine\n'})[0] == msg % 'a.txt', 'different content, a single ignored file')
    need(clash_of(fx, 'other', 'ign/\n', {'ign/a.txt': 'x\n'}, {'ign/b.txt': 'mine\n'})[0] == '', 'a path the target lacks is no clash')
    need(clash_of(fx, 'none', 'ign/\n', {'z.txt': 'x\n'}, {})[0] == '', 'nothing ignored, nothing to compare')
    need(clash_of(fx, 'dirfile', 'a/\n', {'a': 'x\n'}, {'a/f.txt': 'mine\n'})[0] == msg % 'a', 'a directory on disk where the target has a file')
    need(clash_of(fx, 'filedir', 'd\n', {'d/x.txt': 'x\n'}, {'d': 'mine\n'})[0] == msg % 'd', 'a file on disk where the target has a directory')
    need(clash_of(fx, 'deep', 'ign/\n', {'ign/k': 'x\n'}, {'ign/k/f.txt': 'mine\n'})[0] == msg % 'ign/k', 'a nested directory where the target has a file')
    need(clash_of(fx, 'deep2', 'ign/\n', {'ign/k/f.txt': 'x\n'}, {'ign/k': 'mine\n'})[0] == msg % 'ign/k', 'a nested file where the target has a directory')
    need('cannot read the tree' in load_module(fx).ignored_clash(clash_of(fx, 'bad', 'q\n', {}, {'q': 'x\n'})[1], 'no-such-ref'), 'an unreadable target is a refusal')


def notes_on_feature(fx, repo='acme-api'):
    """main tracks notes/todo.md; the current branch (FEATURE) ignores notes/ and holds a hand-written notes/todo.md: git switch main would overwrite it."""
    d = os.path.join(fx.projects, repo)
    sh(d, 'git', 'checkout', '-q', 'main')
    os.makedirs(os.path.join(d, 'notes'), exist_ok=True)
    open(os.path.join(d, 'notes', 'todo.md'), 'w').write('main version\n')
    sh(d, 'git', 'add', '-A')
    sh(d, 'git', 'commit', '-q', '-m', 'notes')
    sh(d, 'git', 'push', '-q')
    sh(d, 'git', 'checkout', '-q', FEATURE)
    with open(os.path.join(d, '.gitignore'), 'a') as fh:
        fh.write('notes/\n')
    sh(d, 'git', 'add', '-A')
    sh(d, 'git', 'commit', '-q', '-m', 'ignore notes')
    sh(d, 'git', 'push', '-q')
    os.makedirs(os.path.join(d, 'notes'), exist_ok=True)
    open(os.path.join(d, 'notes', 'todo.md'), 'w').write('HAND WRITTEN, ONLY HERE\n')
    return d


@case
def return_originals_skips_an_original_whose_ignored_file_the_switch_would_overwrite_in_the_dry_run_and_the_apply(fx):
    mig_ready(fx)
    api = notes_on_feature(fx)
    need(migrate(fx, '--apply')[0] == 0, 'the move itself')
    before, snap = orig_state(fx), fx.snapshot()
    line = 'acme-api: skipped: on %s, not switched: would overwrite the git-ignored file notes/todo.md: move or rename it first' % FEATURE
    code, out, err = fx.run('--return-originals')
    need(code == 1 and line in out and 'acme-web: would switch from %s to main' % FEATURE in out, 'dry run: %s %s' % (out, err))
    need(orig_state(fx) == before and fx.snapshot() == snap, 'the dry run changed something')
    code, out, err = fx.run('--return-originals', '--apply')
    need(code == 1 and line in out and 'acme-web: switched from %s to main' % FEATURE in out, 'apply says the same: %s %s' % (out, err))
    need(sh(api, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == FEATURE and open(os.path.join(api, 'notes', 'todo.md')).read() == 'HAND WRITTEN, ONLY HERE\n',
         'nothing moved and the hand-written file is intact')
    mine = os.path.join(fx.tmp, 'todo.mine')
    shutil.move(os.path.join(api, 'notes', 'todo.md'), mine)
    code, out, err = fx.run('--return-originals', '--apply')
    need(code == 0 and 'acme-api: switched from %s to main' % FEATURE in out and open(mine).read() == 'HAND WRITTEN, ONLY HERE\n',
         'moved aside: it goes on: %s %s' % (out, err))


@case
def return_originals_refuses_an_identical_ignored_file_too_until_it_is_moved(fx):
    mig_ready(fx)
    api = notes_on_feature(fx)
    open(os.path.join(api, 'notes', 'todo.md'), 'w').write('main version\n')
    need(migrate(fx, '--apply')[0] == 0, 'the move itself')
    code, out, err = fx.run('--return-originals', '--apply')
    need(code == 1 and 'acme-api: skipped: on %s, not switched: the git-ignored file notes/todo.md is in the way (same content as main): delete or move it first' % FEATURE in out
         and sh(api, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == FEATURE and open(os.path.join(api, 'notes', 'todo.md')).read() == 'main version\n',
         'the same content refuses: %s %s' % (out, err))
    os.unlink(os.path.join(api, 'notes', 'todo.md'))
    code, out, err = fx.run('--return-originals', '--apply')
    need(code == 0 and sh(api, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == 'main', 'moved aside: it goes on: %s %s' % (out, err))


@case
def return_originals_checks_the_fast_forward_target_after_the_fetch(fx):
    """The tree the original ends on is origin's, known only after a fetch: the dry run fetches and says what the apply does."""
    mig_ready(fx)
    web = os.path.join(fx.projects, 'acme-web')
    need(migrate(fx, '--apply')[0] == 0, 'the move itself')
    sh(web, 'git', 'checkout', '-q', 'main')
    with open(os.path.join(web, '.git', 'info', 'exclude'), 'a') as fh:
        fh.write('later/\n')
    os.makedirs(os.path.join(web, 'later'))
    open(os.path.join(web, 'later', 'n.txt'), 'w').write('HAND\n')
    pusher = os.path.join(fx.tmp, 'pusher-acme-web')  # the remote gains a tracked file at the ignored path; the original has not fetched
    sh(fx.tmp, 'git', 'clone', '-q', remote_of(fx, 'acme-web'), pusher)
    sh(pusher, 'git', 'config', 'user.name', 'Other Dev')
    sh(pusher, 'git', 'config', 'user.email', 'other@acme.example')
    os.makedirs(os.path.join(pusher, 'later'))
    push_from(pusher, 'later/n.txt', 'upstream\n')
    sh(web, 'git', 'checkout', '-q', FEATURE)
    line = 'skipped: would overwrite the git-ignored file later/n.txt: move or rename it first'
    for extra in ((), ('--apply',)):
        code, out, err = fx.run('--return-originals', *extra)
        need(code == 1 and 'acme-web: ' + line in out.replace('on %s, not switched: ' % FEATURE, '') and open(os.path.join(web, 'later', 'n.txt')).read() == 'HAND\n',
             'after the fetch, %s: %s %s' % (extra or 'dry run', out, err))
    need(sh(web, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == FEATURE, 'the original did not move')


@case
def refresh_skips_an_original_and_the_brain_clone_whose_ignored_file_the_fast_forward_would_overwrite(fx):
    nm_created(fx)
    api = os.path.join(fx.projects, 'acme-api')
    with open(os.path.join(api, '.git', 'info', 'exclude'), 'a') as fh:
        fh.write('notes/\n')
    os.makedirs(os.path.join(api, 'notes'))
    open(os.path.join(api, 'notes', 'todo.md'), 'w').write('HAND\n')
    os.makedirs(os.path.join(fx.tmp, 'x'), exist_ok=True)
    d = os.path.join(fx.tmp, 'pusher-acme-api')
    sh(fx.tmp, 'git', 'clone', '-q', remote_of(fx, 'acme-api'), d)
    sh(d, 'git', 'config', 'user.name', 'O')
    sh(d, 'git', 'config', 'user.email', 'o@acme.example')
    os.makedirs(os.path.join(d, 'notes'))
    push_from(d, 'notes/todo.md', 'upstream\n')
    pb = pbrain_path(fx)
    with open(os.path.join(pb, '.git', 'info', 'exclude'), 'a') as fh:
        fh.write('scratch/\n')
    os.makedirs(os.path.join(pb, 'scratch'))
    open(os.path.join(pb, 'scratch', 'n.md'), 'w').write('HAND BRAIN\n')
    b = os.path.join(fx.tmp, 'pusher-brain')
    sh(fx.tmp, 'git', 'clone', '-q', remote_of(fx, 'brain'), b)
    sh(b, 'git', 'config', 'user.name', 'O')
    sh(b, 'git', 'config', 'user.email', 'o@acme.example')
    os.makedirs(os.path.join(b, 'scratch'))
    open(os.path.join(b, 'scratch', 'n.md'), 'w').write('upstream brain\n')
    sh(b, 'git', 'add', '-f', 'scratch/n.md')
    sh(b, 'git', 'commit', '-q', '-m', 'scratch')
    sh(b, 'git', 'push', '-q')
    head, bhead = sh(api, 'git', 'rev-parse', 'HEAD'), sh(pb, 'git', 'rev-parse', 'HEAD')
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need('acme-api: skipped: would overwrite the git-ignored file notes/todo.md: move or rename it first' in out, 'the original: %s %s' % (out, err))
    need('ai-brain clone: skipped: would overwrite the git-ignored file scratch/n.md: move or rename it first' in out and code == 1, 'the brain clone: %s %s' % (out, err))
    need(sh(api, 'git', 'rev-parse', 'HEAD') == head and sh(pb, 'git', 'rev-parse', 'HEAD') == bhead, 'nothing moved')
    need(open(os.path.join(api, 'notes', 'todo.md')).read() == 'HAND\n' and open(os.path.join(pb, 'scratch', 'n.md')).read() == 'HAND BRAIN\n', 'files intact')
    os.rename(os.path.join(api, 'notes', 'todo.md'), os.path.join(api, 'notes', 'mine.md'))
    code, out, err = fx.run('--session', 'acme-planner', '--refresh')
    need('acme-api: pulled 1 commit(s)' in out and 'ai-brain clone: skipped' in out, 'the moved one goes on: %s %s' % (out, err))


@case
def git_itself_refuses_to_overwrite_an_ignored_file_for_switch_and_merge(fx):
    """The second barrier: --no-overwrite-ignore on the git that is installed."""
    mod = load_module(fx)
    need(mod.no_overwrite('switch') == ['--no-overwrite-ignore'] and mod.no_overwrite('merge') == ['--no-overwrite-ignore'], 'this git knows the flag, and always on')
    mig_ready(fx)
    api = notes_on_feature(fx)
    sw = subprocess.run(['git', '-C', api, 'switch', '-q', '--no-overwrite-ignore', 'main'], capture_output=True, text=True)
    need(sw.returncode != 0 and open(os.path.join(api, 'notes', 'todo.md')).read() == 'HAND WRITTEN, ONLY HERE\n', 'switch refuses')
    src = open(fx.script, encoding='utf-8').read()
    need("no_overwrite('merge')" in src and "no_overwrite('switch')" in src and src.count("'--no-recurse-submodules'") == 2 and src.count("'submodule.recurse=false'") == 2,  # this git's merge ignores the config: the source is the check
         'the script passes it to merge and switch, and keeps them out of submodules')


# ---------------------------------------------------------------- 0.29.1: the barrier is always on, the lookup is on disk, one commit is checked and moved to
def scratch(fx, name, ignore='*.local\n'):
    """A bare origin, a seed clone to push from, and an original clone on main: (seed, original)."""
    d = os.path.join(fx.tmp, name)
    os.makedirs(d)
    bare, seed, orig = os.path.join(d, 'origin.git'), os.path.join(d, 'seed'), os.path.join(d, 'orig')
    sh(d, 'git', 'init', '-q', '--bare', '-b', 'main', bare)
    sh(d, 'git', 'clone', '-q', bare, seed)
    open(os.path.join(seed, '.gitignore'), 'w').write(ignore)
    open(os.path.join(seed, 'README'), 'w').write('r\n')
    sh(seed, 'git', 'add', '-A')
    for k, v in (('user.name', 'T'), ('user.email', 't@acme.example')):
        sh(seed, 'git', 'config', k, v)
    sh(seed, 'git', 'commit', '-q', '-m', 'init')
    sh(seed, 'git', 'push', '-q', '-u', 'origin', 'main')
    sh(d, 'git', 'clone', '-q', bare, orig)
    for k, v in (('user.name', 'T'), ('user.email', 't@acme.example')):
        sh(orig, 'git', 'config', k, v)
    return seed, orig


def scratch_push(seed, files, force=(), rm=()):
    for p, c in files.items():
        os.makedirs(os.path.dirname(os.path.join(seed, p)) or seed, exist_ok=True)
        open(os.path.join(seed, p), 'w').write(c)
    for p in rm:
        sh(seed, 'git', 'rm', '-q', '-r', p)
    sh(seed, 'git', 'add', '-A')
    for p in force:
        sh(seed, 'git', 'add', '-f', p)
    sh(seed, 'git', 'commit', '-q', '-m', 'upd')
    sh(seed, 'git', 'push', '-q')
    return sh(seed, 'git', 'rev-parse', 'HEAD')


def read(path):
    return open(path).read()


@case
def the_ignored_lookup_is_on_disk_and_needs_no_git_status_nor_exact_names(fx):
    import unicodedata
    mod = load_module(fx)
    seed, orig = scratch(fx, 'disk')
    open(os.path.join(orig, 'n.local'), 'w').write('MINE\n')
    nfc, nfd = unicodedata.normalize('NFC', 'café.cfg'), unicodedata.normalize('NFD', 'café.cfg')
    sh(orig, 'git', 'config', 'status.showUntrackedFiles', 'no')  # git status would list no ignored file at all
    sh(seed, 'git', 'config', 'core.precomposeunicode', 'false')
    blob = subprocess.run(['git', 'hash-object', '-w', '--stdin'], cwd=seed, input='theirs\n', capture_output=True, text=True, env=GIT_ENV).stdout.strip()
    sh(seed, 'git', 'update-index', '--add', '--cacheinfo', '100644,%s,%s' % (blob, nfd))
    open(os.path.join(seed, '.gitignore'), 'a').write('*.cfg\n')
    sh(seed, 'git', 'add', '.gitignore')
    sh(seed, 'git', 'commit', '-q', '-m', 'nfd')
    sh(seed, 'git', 'push', '-q')
    scratch_push(seed, {'n.local': 'theirs\n', 'config.local': 'theirs case\n'}, force=['n.local', 'config.local'])
    sh(orig, 'git', 'fetch', '-q')
    why = mod.ignored_clash(orig, 'origin/main')
    need('n.local' in why, 'an exact name is found although git status lists no ignored file: %r' % why)
    line, failed = mod.refresh_repo(orig, original=True)
    need(line.startswith('skipped: ') and read(os.path.join(orig, 'n.local')) == 'MINE\n', 'refresh skips: %s' % line)
    os.unlink(os.path.join(orig, 'n.local'))
    open(os.path.join(orig, 'Config.local'), 'w').write('MINE CASE\n')
    open(os.path.join(orig, nfc), 'w').write('MINE NFC\n')
    probe = os.path.join(orig, 'Probe.x')
    open(probe, 'w').close()
    insensitive, nfd_same = os.path.exists(os.path.join(orig, 'probe.x')), os.path.exists(os.path.join(orig, nfd))
    os.unlink(probe)
    if not (insensitive and nfd_same):
        raise Skip('this file system tells names apart by case or normalisation: the case-only and NFC/NFD names cannot meet')
    why = mod.ignored_clash(orig, 'origin/main')
    need('config.local' in why or nfd in why or nfc in why, 'a case-only or NFC/NFD name is found on disk: %r' % why)
    line, failed = mod.refresh_repo(orig, original=True)
    need(line.startswith('skipped: ') and read(os.path.join(orig, 'Config.local')) == 'MINE CASE\n' and read(os.path.join(orig, nfc)) == 'MINE NFC\n', 'nothing was overwritten: %s' % line)


@case
def a_healthy_fast_forward_is_not_refused_by_ignored_output_or_a_case_only_rename(fx):
    mod = load_module(fx)
    seed, orig = scratch(fx, 'healthy', 'node_modules/\n.env*\nbuild/\n*.local\n')
    scratch_push(seed, {'src/a.txt': 'a\n', 'src/b.txt': 'b\n', 'readme.txt': 'r1\n'})
    mod.refresh_repo(orig, original=True)
    for p, c in (('node_modules/pkg/index.js', 'N\n'), ('.env.dev', 'SECRET\n'), ('build/out.js', 'B\n'), ('x.local', 'L\n')):
        os.makedirs(os.path.dirname(os.path.join(orig, p)), exist_ok=True)
        open(os.path.join(orig, p), 'w').write(c)
    sh(seed, 'git', 'mv', 'readme.txt', 'tmp.txt')
    sh(seed, 'git', 'mv', 'tmp.txt', 'Readme.txt')  # a case-only rename of a tracked file
    scratch_push(seed, {'src/a.txt': 'a2\n', 'src/c.txt': 'c\n'}, rm=['src/b.txt'])  # adds, changes and deletes tracked files
    line, failed = mod.refresh_repo(orig, original=True)
    need(line == 'pulled 1 commit(s)' and not failed, 'the healthy fast-forward goes through: %s' % line)
    need(sorted(os.listdir(os.path.join(orig, 'src'))) == ['a.txt', 'c.txt'] and read(os.path.join(orig, 'src', 'a.txt')) == 'a2\n'
         and 'Readme.txt' in os.listdir(orig) and 'readme.txt' not in os.listdir(orig), 'tracked files added, changed, deleted, renamed')
    need(read(os.path.join(orig, 'node_modules', 'pkg', 'index.js')) == 'N\n' and read(os.path.join(orig, '.env.dev')) == 'SECRET\n'
         and read(os.path.join(orig, 'build', 'out.js')) == 'B\n' and read(os.path.join(orig, 'x.local')) == 'L\n', 'the ignored files are intact')


@case
def a_file_that_appears_after_the_check_is_stopped_by_git_and_the_commit_checked_is_the_one_merged(fx):
    mod = load_module(fx)
    real = mod.ignored_clash
    # a hand-written ignored file lands between the check and the merge: git's own barrier refuses it
    seed, orig = scratch(fx, 'late')
    scratch_push(seed, {'late.local': 'theirs\n'}, force=['late.local'])

    def late(dest, *t, **kw):
        r = real(dest, *t, **kw)
        open(os.path.join(dest, 'late.local'), 'w').write('MINE\n')
        return r
    mod.ignored_clash = late
    line, failed = mod.refresh_repo(orig, original=True)
    need(failed and line.startswith('pull failed') and read(os.path.join(orig, 'late.local')) == 'MINE\n', 'the barrier of git: %s' % line)
    # upstream moves again between the check and the merge: only the commit that was checked is merged
    seed, orig = scratch(fx, 'moved')
    checked = scratch_push(seed, {'a.txt': 'a\n'})

    def moved(dest, *t, **kw):
        r = real(dest, *t, **kw)
        open(os.path.join(dest, 'mine2.local'), 'w').write('MINE\n')
        scratch_push(seed, {'mine2.local': 'theirs\n'}, force=['mine2.local'])
        sh(dest, 'git', 'fetch', '-q')
        return r
    mod.ignored_clash = moved
    line, failed = mod.refresh_repo(orig, original=True)
    need(line == 'pulled 1 commit(s)' and sh(orig, 'git', 'rev-parse', 'HEAD') == checked and read(os.path.join(orig, 'mine2.local')) == 'MINE\n',
         'merged exactly the checked commit: %s' % line)


@case
def a_submodule_is_not_recursed_into_by_the_switch_nor_the_merge(fx):
    mod = load_module(fx)
    env = dict(GIT_ENV, GIT_ALLOW_PROTOCOL='file')
    mod.brain_lock.GIT_ENV['GIT_ALLOW_PROTOCOL'] = 'file'
    try:
        sseed, sorig = scratch(fx, 'subrepo', '*.cfg\n')
        seed, orig = scratch(fx, 'withsub', '')
        for d in (seed, orig):
            sh(d, 'git', 'config', 'protocol.file.allow', 'always')
        sh(seed, 'git', 'submodule', 'add', '-q', os.path.join(fx.tmp, 'subrepo', 'origin.git'), 'lib', env=env)
        sh(seed, 'git', 'commit', '-q', '-m', 'sub')
        sh(seed, 'git', 'push', '-q')
        sh(orig, 'git', 'pull', '-q')
        sh(orig, 'git', 'submodule', 'update', '--init', '-q', env=env)
        sh(orig, 'git', 'switch', '-qc', 'feat')
        sh(orig, 'git', 'push', '-qu', 'origin', 'feat')
        open(os.path.join(orig, 'lib', 'x.cfg'), 'w').write('MINE\n')
        scratch_push(sseed, {'x.cfg': 'theirs\n'}, force=['x.cfg'])
        sh(os.path.join(seed, 'lib'), 'git', 'pull', '-q', env=env)
        sh(seed, 'git', 'add', 'lib')
        sh(seed, 'git', 'commit', '-q', '-m', 'bump')
        sh(seed, 'git', 'push', '-q')
        sh(orig, 'git', 'fetch', '-q')
        sh(orig, 'git', 'branch', '-q', '-f', 'main', 'origin/main')
        sh(orig, 'git', 'config', 'submodule.recurse', 'true')
        line, failed = mod.return_original(orig, True)
        need(read(os.path.join(orig, 'lib', 'x.cfg')) == 'MINE\n', 'the ignored file inside the submodule is intact: %s' % line)
        sh(orig, 'git', 'switch', '-q', '--no-recurse-submodules', 'feat')
        sh(orig, 'git', 'branch', '-q', '-f', 'main', 'origin/main~1')
        sh(orig, 'git', 'switch', '-q', '--no-recurse-submodules', 'main')
        line, failed = mod.refresh_repo(orig, original=True)
        need(not failed and read(os.path.join(orig, 'lib', 'x.cfg')) == 'MINE\n', 'the merge keeps out of the submodule too: %s' % line)
    finally:
        mod.brain_lock.GIT_ENV.pop('GIT_ALLOW_PROTOCOL', None)


@case
def a_fetch_that_never_answers_stops_align_and_the_brain_check_at_the_time_limit(fx):
    import time
    mod = load_module(fx)
    seed, orig = scratch(fx, 'hang')
    sh(orig, 'git', 'remote', 'set-url', 'origin', 'ssh://hang.invalid/x.git')
    mod.LS_REMOTE_TIMEOUT = 2
    mod.brain_lock.GIT_ENV['GIT_SSH_COMMAND'] = "sh -c 'sleep 25'"
    try:
        t = time.time()
        why = mod.align_clone(orig, 'main', 'a' * 40)
        need(time.time() - t < 15 and 'fetch from origin failed' in why and 'timed out' in why, 'align_clone stops: %s' % why)
        t = time.time()
        why = mod.brain_clash(orig)
        need(time.time() - t < 15 and why.startswith('fetch failed') and 'timed out' in why, 'brain_clash skips with its reason: %r' % why)
    finally:
        mod.brain_lock.GIT_ENV.pop('GIT_SSH_COMMAND', None)


@case
def migrate_dry_run_on_a_re_run_stops_where_the_apply_stops(fx):
    mig_ready(fx)
    interrupted(fx, 'step_verify', '--session', 'acme-dev1', '--migrate', '--apply')
    web = fx.ws('acme-dev1', 'acme-web')
    with open(os.path.join(web, '.git', 'info', 'exclude'), 'a') as fh:
        fh.write('more.txt\n')
    open(os.path.join(web, 'more.txt'), 'w').write('HAND\n')
    move_on_original(fx)  # the original adds more.txt
    before = fx.snapshot()
    code, dry, err = migrate(fx)
    need(code == 1 and 'error: acme-web:' in dry and 'more.txt' in dry and 'stopped at step 2' in dry, 'the dry run announces the stop: %s %s' % (dry, err))
    need(fx.snapshot() == before and read(os.path.join(web, 'more.txt')) == 'HAND\n', 'the dry run changed nothing')
    code, out, err = migrate(fx, '--apply')
    need(code == 1 and 'stopped at step 2' in out and [l for l in dry.split('\n') if l.startswith('error: acme-web:')] == [l for l in out.split('\n') if l.startswith('error: acme-web:')]
         and read(os.path.join(web, 'more.txt')) == 'HAND\n', 'the apply stops at the same place: %s %s' % (out, err))
    os.unlink(os.path.join(web, 'more.txt'))
    sh(web, 'git', 'commit', '-q', '--allow-empty', '-m', 'own work')
    code, dry, err = migrate(fx)
    need(code == 1 and 'holds work of its own' in dry and 'stopped at step 2' in dry, 'own work is announced by the dry run too: %s %s' % (dry, err))


def own_with_a_prompt_to_stamp(fx):
    """Dev1 is own in the plan, its clones exist, W2 is ☐ and unstamped."""
    mig_ready(fx, claim=False)
    interrupted(fx, 'step_stamp', '--session', 'acme-dev1', '--migrate', '--apply')
    need(dev1_row(fx, 'remote') == 'own' and 'cwd %s ·' % fx.root in '\n'.join(fence_of(exec_text(fx, 'remote'), 'W2')), 'own, W2 unstamped')


@case
def an_own_dev_with_a_prompt_to_stamp_leaves_its_clone_alone_when_the_originals_are_already_back_on_main(fx):
    own_with_a_prompt_to_stamp(fx)
    code, out, err = fx.run('--return-originals', '--apply')
    need(code == 0, 'the originals go back: %s %s' % (out, err))
    clone = fx.ws('acme-dev1', 'acme-api')
    sh(clone, 'git', 'commit', '-q', '--allow-empty', '-m', 'unpushed work')
    mine = sh(clone, 'git', 'rev-parse', 'HEAD')
    code, out, err = migrate(fx, '--apply')
    need(code == 0 and 'stopped' not in out and 'nothing to move' not in out, 'it goes on to the prompts: %s %s' % (out, err))
    need(sh(clone, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == FEATURE and sh(clone, 'git', 'rev-parse', 'HEAD') == mine, 'the branch of the clone was not switched')
    need(fence_of(exec_text(fx, 'remote'), 'W2')[1].startswith('SESSION: acme-dev1 · cwd %s/acme-dev1 ·' % fx.projects), 'W2 stamped')


@case
def an_own_dev_follows_an_original_on_its_branch_by_fast_forward_and_a_clone_that_cannot_is_a_note(fx):
    own_with_a_prompt_to_stamp(fx)
    api, web = move_on_original(fx, 'acme-api'), move_on_original(fx, 'acme-web')
    sh(fx.ws('acme-dev1', 'acme-api'), 'git', 'commit', '-q', '--allow-empty', '-m', 'unpushed work')
    code, out, err = migrate(fx, '--apply')
    need(code == 0 and 'note:' in out and 'acme-api' in out and 'holds work of its own' in out, 'a clone that cannot follow is a note: %s %s' % (out, err))
    need(sh(fx.ws('acme-dev1', 'acme-web'), 'git', 'rev-parse', 'HEAD') == sh(web, 'git', 'rev-parse', 'HEAD'), 'the other clone follows')
    need(fence_of(exec_text(fx, 'remote'), 'W2')[1].startswith('SESSION: acme-dev1 · cwd %s/acme-dev1 ·' % fx.projects), 'W2 stamped')


def move_on_original(fx, repo='acme-web'):
    d = os.path.join(fx.projects, repo)
    push_from_branch(d, 'more.txt', 'more work\n')
    return d


@case
def migrate_rerun_after_an_interruption_follows_an_original_that_moved_on(fx):
    for step in ('step_verify', 'step_stamp'):
        sub = os.path.join(fx.tmp, step)
        os.makedirs(sub)
        fx2 = Fx(fx.script, sub, **MIGCFG)
        mig_ready(fx2)
        interrupted(fx2, step, '--session', 'acme-dev1', '--migrate', '--apply')
        d = move_on_original(fx2)
        code, out, err = migrate(fx2, '--apply')
        need(code == 0, '%s: the re-run goes on after the original moved: %s %s' % (step, out, err))
        need(sh(fx2.ws('acme-dev1', 'acme-web'), 'git', 'rev-parse', 'HEAD') == sh(d, 'git', 'rev-parse', 'HEAD') and 'more work' in sh(d, 'git', 'log', '-1', '--format=%s') + 'more work',
             '%s: the clone follows' % step)
        need(os.path.isfile(fx2.ws('acme-dev1', 'acme-web', 'more.txt')), '%s: the clone has the new file' % step)
        need(dev1_row(fx2, 'remote') == 'own', '%s: own at the end' % step)


@case
def migrate_never_resets_a_dev_clone_that_holds_work_and_says_whether_the_row_is_written(fx):
    mig_ready(fx)
    interrupted(fx, 'step_verify', '--session', 'acme-dev1', '--migrate', '--apply')
    clone = fx.ws('acme-dev1', 'acme-api')
    # own commits on the target branch, the clone left on another branch: nothing dirty, nothing on the current branch
    open(os.path.join(clone, 'mine.txt'), 'w').write('mine\n')
    sh(clone, 'git', 'add', '-A')
    sh(clone, 'git', 'commit', '-q', '-m', 'dev work')
    mine = sh(clone, 'git', 'rev-parse', 'HEAD')
    sh(clone, 'git', 'switch', '-q', '--detach', 'HEAD~1')
    move_on_original(fx, 'acme-api')
    code, out, err = migrate(fx, '--apply')
    need(code == 1 and 'holds work of its own' in out and 'the plan is untouched' in out and dev1_row(fx, 'remote') == 'main', 'row not written, said so: %s %s' % (out, err))
    need(sh(clone, 'git', 'rev-parse', 'refs/heads/' + FEATURE) == mine, 'the clone\'s branch was not reset')
    # a dirty clone is not moved either
    sh(clone, 'git', 'switch', '-q', FEATURE)
    sh(clone, 'git', 'reset', '-q', '--hard', 'HEAD~1')
    open(os.path.join(clone, 'dirty.txt'), 'w').write('dirty\n')
    code, out, err = migrate(fx, '--apply')
    need(code == 1 and 'holds work of its own' in out and 'dirty.txt' in out and os.path.isfile(os.path.join(clone, 'dirty.txt')), 'a dirty clone: %s %s' % (out, err))
    os.unlink(os.path.join(clone, 'dirty.txt'))
    # the same, once the row is written
    need(migrate(fx, '--apply')[0] == 0, 'clean again: it finishes')
    sh(clone, 'git', 'commit', '-q', '--allow-empty', '-m', 'work in the own folder')
    move_on_original(fx, 'acme-web')
    sh(fx.ws('acme-dev1', 'acme-web'), 'git', 'commit', '-q', '--allow-empty', '-m', 'work in the own folder')
    interrupted_state = migrate(fx, '--apply')
    need(interrupted_state[0] == 0 and 'already own' in interrupted_state[1], 'a finished move is left alone: %s' % interrupted_state[1])


@case
def migrate_says_the_row_is_already_written_when_it_stops_after_step_4(fx):
    mig_ready(fx)
    interrupted(fx, 'step_stamp', '--session', 'acme-dev1', '--migrate', '--apply')
    clone = fx.ws('acme-dev1', 'acme-api')
    open(os.path.join(clone, 'dirty.txt'), 'w').write('dirty\n')
    shutil.rmtree(fx.ws('acme-dev1', 'acme-web'))  # a clone is missing: the whole move runs again (a complete folder only follows)
    move_on_original(fx, 'acme-api')
    code, out, err = migrate(fx, '--apply')
    need(code == 1 and 'plan row of acme-dev1 is already written' in out and 'plan is untouched' not in out and dev1_row(fx, 'remote') == 'own', '%s %s' % (out, err))


@case
def migrate_on_an_own_dev_with_only_pending_waves_still_stamps_them(fx):
    mig_ready(fx, claim=False)
    interrupted(fx, 'step_stamp', '--session', 'acme-dev1', '--migrate', '--apply')  # own in the plan, nothing stamped
    need(dev1_row(fx, 'remote') == 'own' and 'cwd %s ·' % fx.root in '\n'.join(fence_of(exec_text(fx, 'remote'), 'W2')), 'own, W2 still unstamped (a ☐ wave)')
    code, out, err = migrate(fx)
    need(code == 0 and 'nothing to move' not in out and 'would change' in out, 'the dry run does not stop at the shortcut: %s %s' % (out, err))
    code, out, err = migrate(fx, '--apply')
    need(code == 0 and 'nothing to move' not in out, 're-run: %s %s' % (out, err))
    need(fence_of(exec_text(fx, 'remote'), 'W2')[1].startswith('SESSION: acme-dev1 · cwd %s/acme-dev1 ·' % fx.projects), 'W2 stamped')
    need(sp(fx, '--check')[0] == 0, 'the plan is valid')
    code, out, err = migrate(fx, '--apply')
    need(code == 0 and 'nothing to move' in out and 'no prompt is left to stamp' in out, 'now there is nothing to move: %s %s' % (out, err))


@case
def only_origin_counts_as_the_remote_of_the_current_branch(fx):
    mig_ready(fx)
    api = os.path.join(fx.projects, 'acme-api')
    bare = os.path.join(fx.tmp, 'remotes', 'other.git')
    sh(fx.tmp, 'git', 'init', '-q', '--bare', '-b', 'main', bare)
    sh(api, 'git', 'remote', 'add', 'other', bare)
    open(os.path.join(api, 'second.txt'), 'w').write('s\n')
    sh(api, 'git', 'add', '-A')
    sh(api, 'git', 'commit', '-q', '-m', 'only on the second remote')
    sh(api, 'git', 'push', '-q', 'other', 'HEAD:refs/heads/' + FEATURE)
    sh(api, 'git', 'fetch', '-q', 'other')
    before, snap = orig_state(fx), fx.snapshot()
    for extra in ((), ('--apply',)):
        code, out, err = migrate(fx, *extra)
        need(code == 1 and 'refused: acme-api: 1 commit(s) of the current branch are not on origin (push them: git push origin' in out, 'origin lacks it: %s %s' % (out, err))
    need(orig_state(fx) == before and fx.snapshot() == snap and not os.path.exists(fx.ws('acme-dev1')), 'nothing changed')
    sh(api, 'git', 'push', '-q', 'origin', 'HEAD')
    need(migrate(fx, '--apply')[0] == 0, 'pushed to origin: it goes on')
    web = os.path.join(fx.projects, 'acme-web')
    bare2 = os.path.join(fx.tmp, 'remotes', 'other-web.git')
    sh(fx.tmp, 'git', 'init', '-q', '--bare', '-b', 'main', bare2)
    sh(web, 'git', 'remote', 'add', 'other', bare2)
    open(os.path.join(web, 'second.txt'), 'w').write('s\n')
    sh(web, 'git', 'add', '-A')
    sh(web, 'git', 'commit', '-q', '-m', 'only on the second remote')
    sh(web, 'git', 'push', '-q', 'other', 'HEAD:refs/heads/' + FEATURE)
    code, out, err = fx.run('--return-originals')
    need(code == 1 and 'acme-web: skipped: on %s, not switched: 1 commit(s) of the current branch are not on origin' % FEATURE in out, 'return-originals: %s %s' % (out, err))


@case
def a_default_branch_that_is_not_main_is_where_originals_return_and_refresh_goes(fx):
    mig_ready(fx)
    api = os.path.join(fx.projects, 'acme-api')
    bare = remote_of(fx, 'acme-api')
    sh(api, 'git', 'push', '-q', 'origin', 'main:refs/heads/develop')
    sh(bare, 'git', 'symbolic-ref', 'HEAD', 'refs/heads/develop')
    sh(api, 'git', 'remote', 'set-head', 'origin', '-a')
    need(migrate(fx, '--apply')[0] == 0, 'the move itself')
    code, out, err = fx.run('--return-originals')
    need(code == 0 and 'acme-api: would switch from %s to develop' % FEATURE in out, 'dry run: %s %s' % (out, err))
    code, out, err = fx.run('--return-originals', '--apply')
    need(code == 0 and sh(api, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == 'develop' and 'acme-api: switched from %s to develop' % FEATURE in out, 'apply: %s %s' % (out, err))
    need(sh(api, 'git', 'rev-parse', '--abbrev-ref', '@{u}') == 'origin/develop', 'tracks origin/develop')
    code, out, err = fx.run('--return-originals', '--apply')
    need(code == 0 and 'acme-api: up to date' in out, 'second run: %s %s' % (out, err))


@case
def a_merge_or_a_rebase_in_progress_in_an_original_stops_migrate_and_return_originals(fx):
    mig_ready(fx)
    api, web = os.path.join(fx.projects, 'acme-api'), os.path.join(fx.projects, 'acme-web')
    sh(api, 'git', 'checkout', '-q', 'main')
    push_from(api, 'on-main.txt', 'm\n')  # main moves on, so merging it into the feature branch really starts a merge
    sh(api, 'git', 'checkout', '-q', FEATURE)
    sh(api, 'git', 'merge', '-q', '-s', 'ours', '--no-commit', '--no-ff', 'main')  # status stays clean, MERGE_HEAD exists
    need(sh(api, 'git', 'status', '--porcelain') == '', 'fixture: a clean status')
    before, snap = orig_state(fx), fx.snapshot()
    for extra in ((), ('--apply',)):
        code, out, err = migrate(fx, *extra)
        need(code == 1 and 'refused: acme-api: a merge is in progress' in out, 'migrate: %s %s' % (out, err))
    need(orig_state(fx) == before and fx.snapshot() == snap and not os.path.exists(fx.ws('acme-dev1')), 'nothing changed')
    sh(api, 'git', 'merge', '--abort')
    push_from_branch(web, 'second.txt', 'second\n')
    env = dict(GIT_ENV, GIT_SEQUENCE_EDITOR="sed -i.bak 's/^pick/edit/'")
    sh(web, 'git', 'rebase', '-q', '-i', 'HEAD~2', env=env)  # stops after the first commit, in the middle of a rebase
    need(os.path.isdir(os.path.join(web, '.git', 'rebase-merge')), 'fixture: a rebase in progress')
    code, out, err = migrate(fx, '--apply')
    need(code == 1 and 'refused: acme-web:' in out and 'rebase is in progress' in out, 'migrate, rebase: %s %s' % (out, err))
    sh(web, 'git', 'rebase', '--abort')
    need(migrate(fx, '--apply')[0] == 0, 'the move itself')
    sh(api, 'git', 'merge', '-q', '-s', 'ours', '--no-commit', '--no-ff', 'main')
    sh(web, 'git', 'rebase', '-q', '-i', 'HEAD~2', env=env)
    before = orig_state(fx)
    for extra in ((), ('--apply',)):
        code, out, err = fx.run('--return-originals', *extra)
        need(code == 1 and 'acme-api: skipped: on %s, not switched: a merge is in progress' % FEATURE in out and 'acme-web: skipped' in out
             and 'rebase is in progress' in out, 'return-originals %s: %s %s' % (extra or 'dry', out, err))
    need(orig_state(fx) == before and os.path.isdir(os.path.join(web, '.git', 'rebase-merge')), 'nothing moved, the rebase is still there')
    # refresh leaves a clean original with a merge in progress alone too


@case
def a_linked_worktree_that_holds_the_default_branch_skips_the_switch_in_the_dry_run_too(fx):
    mig_ready(fx)
    api = os.path.join(fx.projects, 'acme-api')
    wt = os.path.join(fx.tmp, 'wt-api')
    sh(api, 'git', 'worktree', 'add', '-q', wt, 'main')
    code, out, err = migrate(fx, '--apply')
    need(code == 0 and 'linked worktree(s) stay where they are' in out, 'migrate lists it: %s %s' % (out, err))
    before = original_hash(api)
    line = 'acme-api: skipped: on %s, not switched: branch main is checked out in the linked worktree' % FEATURE
    for extra in ((), ('--apply',)):
        code, out, err = fx.run('--return-originals', *extra)
        need(code == 1 and line in out, '%s: %s %s' % (extra or 'dry run', out, err))
    need(original_hash(api) == before and os.path.isdir(wt) and sh(api, 'git', 'rev-parse', '--abbrev-ref', 'HEAD') == FEATURE, 'the original did not move')


@case
def a_submodule_with_dirty_content_is_an_uncommitted_change_for_both_commands(fx):
    mig_ready(fx)
    api = os.path.join(fx.projects, 'acme-api')
    subbare, subseed = os.path.join(fx.tmp, 'remotes', 'sub.git'), os.path.join(fx.tmp, 'seed-sub')
    os.makedirs(subseed)
    open(os.path.join(subseed, 'lib.txt'), 'w').write('lib\n')
    fx.init_repo(subseed, subbare)
    sh(api, 'git', '-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', subbare, 'vendor/sub')
    sh(api, 'git', 'commit', '-q', '-m', 'submodule')
    sh(api, 'git', 'push', '-q')
    need(sh(api, 'git', 'status', '--porcelain') == '', 'fixture: clean')
    sub = os.path.join(api, 'vendor', 'sub')
    open(os.path.join(sub, 'lib.txt'), 'a').write('dirty content\n')
    before, snap = orig_state(fx), fx.snapshot()
    code, out, err = migrate(fx, '--apply')
    need(code == 1 and 'refused: acme-api: uncommitted change: vendor/sub' in out, 'migrate: %s %s' % (out, err))
    need(orig_state(fx) == before and fx.snapshot() == snap, 'nothing changed')
    sh(sub, 'git', 'checkout', '-q', '--', 'lib.txt')
    need(migrate(fx, '--apply')[0] == 0, 'clean: the move itself')
    open(os.path.join(sub, 'new.txt'), 'w').write('untracked in the submodule\n')
    before = original_hash(api)
    for extra in ((), ('--apply',)):
        code, out, err = fx.run('--return-originals', *extra)
        need(code == 1 and 'acme-api: skipped: on %s, not switched: uncommitted change: vendor/sub' % FEATURE in out, 'return-originals: %s %s' % (out, err))
    need(original_hash(api) == before, 'the original did not move')


MIG4_SESSIONS = [('acme-dev2', 'Quoter engine', 'acme-api, acme-web', 'own', 'acme-quoter'),
                 ('acme-dev1', 'Base', 'all', 'main', 'acme'),
                 ('acme-dev3', 'Docs lane', 'acme-docs', 'own', '—'), ('acme-dev4', 'Spare lane', 'acme-docs', 'own', '—'), PLANNER]
MIG4_WAVES = [('W1', '☐', 'acme-dev2', 'H1', '—', 1), ('W2', '🔄', 'acme-dev1', 'H1', '—', 1), ('W3', '☐', 'acme-dev3', 'H1', '—', 1),
              ('W4', '🔄', 'acme-dev1', 'H1', '—', 1), ('W5', '☐', 'acme-dev1', 'H1', '—', 1)]  # Dev4 has a session and shifts but no wave: Max sessions stays 3
MIG4_ENV = ENV_ROWS + [('acme-dev4', 4, 300, 3000, 'acme-dev4')]


def mig4_s7(projects):
    return ''.join(plan_st.prompt(w, 'a', 'Work in %s/acme-api/src and %s/acme-docs.\nOwn note for %s.' % (projects, projects, w), claim=True) for w, *_ in MIG4_WAVES)


MIG4CFG = {'sessions': MIG4_SESSIONS, 'env_rows': MIG4_ENV, 'brain_hook': True, 'waves': MIG4_WAVES, 's7': mig4_s7}


@case
def dev1_with_two_started_waves_and_one_pending_moves_next_to_three_devs_with_shifts_and_repos_all(fx):
    mig_ready(fx, claim=False)  # W2 and W4 are 🔄 in the plan, W5 is ☐
    hook = os.path.join(fx.projects, 'acme-docs', '.git', 'hooks', 'pre-push')  # Repos = all reaches acme-docs: it needs the hook the others have
    open(hook, 'w').write('#!/bin/sh\nexit 0\n')
    os.chmod(hook, 0o755)
    code, out, err = migrate(fx)
    need(code == 0 and 'migrate acme-dev1: 3 repo(s)' in out and 'would set Workspace main -> own, shifts 400/4000, project id acme-dev1' in out, 'dry run: %s %s' % (out, err))
    code, out, err = migrate(fx, '--apply')
    need(code == 0 and 'done: acme-dev1 now works in its own folder.' in out, 'apply: %s %s' % (out, err))
    new = exec_text(fx, 'remote')
    for w in ('W2', 'W4', 'W5'):
        need(fence_of(new, w)[1].startswith('SESSION: acme-dev1 · cwd %s/acme-dev1 ·' % fx.projects), '%s stamped' % w)
        old = exec_text(fx)
    for w in ('W1', 'W3'):
        need(fence_of(new, w) == fence_of(old, w), '%s of another dev is untouched' % w)
    rows = env_rows_of(new)
    need(len(rows) == 4, 'four environment rows: %s' % rows)
    need(sum('acme-dev1' in r and '400' in r and '4000' in r for r in rows) == 1, 'Dev1 got the next free pair: %s' % rows)
    for dev, a_, b_ in (('acme-dev2', '100', '1000'), ('acme-dev3', '200', '2000'), ('acme-dev4', '300', '3000')):
        need(sum(dev in r and ' %s ' % a_ in r and ' %s ' % b_ in r for r in rows) == 1, '%s keeps its shifts: %s' % (dev, rows))
    need(dev1_row(fx, 'remote') == 'own', 'own')
    for r in ('acme-api', 'acme-web', 'acme-docs'):
        need(os.path.isdir(fx.ws('acme-dev1', r, '.git')), 'clone of %s' % r)
    need(sp(fx, '--check')[0] == 0, 'the plan is valid')
    need(migrate(fx, '--apply')[1].count('nothing to move') == 1, 'a second run has nothing left')


def capital(name):
    '''The 0.31.0 spelling of a session name: acme-dev2 -> Acme-Dev2.'''
    return '-'.join(part.capitalize() for part in name.split('-'))


def capital_rows(rows, *cols):
    return [tuple(capital(v) if i in cols else v for i, v in enumerate(r)) for r in rows]


LEGACY_PCFG = {'sessions': capital_rows(PSESSIONS, 0), 'waves': capital_rows(WAVES, 2), 'brain_hook': True}
LEGACY_CFG = {'sessions': capital_rows(SESSIONS, 0), 'waves': capital_rows(WAVES, 2)}
LEGACY_HF_CFG = {'sessions': capital_rows(HF_SESSIONS, 0), 'waves': capital_rows(WAVES, 2), 'env_rows': capital_rows(HF_ENV_ROWS, 0)}


def legacy_line(fx, name):
    return ("warning: legacy session name '%s': rename it with session-workspace --brain %s --session %s --rename-lower"
            % (name, fx.brain, name))


def legacy_lane(fx, name):
    '''A lane of 0.31.0: its capitalised folder is already there, so --create completes it.'''
    os.makedirs(fx.ws(name, '.claude'), exist_ok=True)
    code, out, err = fx.run('--session', name, '--create', '--apply')
    need(code == 0, 'create on an existing legacy folder: %s %s %s' % (code, out, err))
    return out


def folders(fx):
    return sorted(n for n in os.listdir(fx.projects) if n.lower().startswith('acme-') and n not in REPOS)


def readme_rows(fx):
    text = open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read()
    return [l for l in text.split('\n') if l.lower().startswith('| projects/')]


@case
def a_legacy_lane_is_repaired_with_one_warning(fx):
    legacy_lane(fx, 'Acme-Dev2')
    os.unlink(root_settings_of(fx, 'Acme-Dev2'))
    code, out, err = fx.run('--session', 'Acme-Dev2', '--repair', '--apply')
    need(code == 0 and 'repair: 1 change(s)' in out, 'legacy repair: %s %s %s' % (code, out, err))
    need(out.split('\n').count(legacy_line(fx, 'Acme-Dev2')) == 1, 'one warning, exact text: %s' % out)
    need(os.path.isfile(root_settings_of(fx, 'Acme-Dev2')), 'link restored')


@case
def a_new_capitalised_lane_is_refused(fx):
    before = fx.snapshot()
    for extra in ((), ('--apply',)):
        code, out, _ = fx.run('--session', 'acme-dev2', '--create', *extra)
        need(code == 1 and 'new lanes must be lowercase: rename the row first with session-workspace --brain %s --session Acme-Dev2 '
             '--rename-lower' % fx.brain in out, 'refused: %s %s' % (code, out))
    need(fx.snapshot() == before and folders(fx) == [], 'nothing may be created')


@case
def a_lowercase_session_finds_the_legacy_row_and_folder(fx):
    legacy_lane(fx, 'Acme-Dev2')
    code, out, err = fx.run('--session', 'acme-dev2', '--status')
    need(code == 0 and 'session Acme-Dev2 -> %s' % fx.ws('Acme-Dev2') in out, 'table and disk spelling: %s %s' % (out, err))
    need(legacy_line(fx, 'Acme-Dev2') in out and 'spelled' not in out, 'warnings: %s' % out)
    code, out, _ = fx.run('--session', 'ACME-DEV2', '--create', '--apply')
    need(code == 0 and folders(fx) == ['Acme-Dev2'], 'no second folder: %s %s' % (folders(fx), out))


@case
def a_folder_spelled_otherwise_is_used_and_gets_no_second_readme_row(fx):
    created(fx)
    os.rename(fx.ws('acme-dev2'), fx.ws('Acme-Dev2'))
    code, out, err = fx.run('--session', 'acme-dev2', '--create', '--apply')
    need(code == 0, 'create: %s %s' % (out, err))
    need('warning: session acme-dev2: its folder on disk is spelled Acme-Dev2: using %s' % fx.ws('Acme-Dev2') in out, 'both names: %s' % out)
    need(legacy_line(fx, 'Acme-Dev2') in out, 'the folder name is legacy: %s' % out)
    need(folders(fx) == ['Acme-Dev2'], 'no second folder: %s' % folders(fx))
    need(readme_rows(fx) == ['| projects/Acme-Dev2/ | Session workspace (acme-api, acme-web) | per clone |'], 'one row: %s' % readme_rows(fx))
    code, out, _ = fx.run('--session', 'acme-dev2', '--remove', '--apply')
    need(code == 0 and folders(fx) == [] and readme_rows(fx) == [], 'folder and row gone: %s %s' % (readme_rows(fx), out))


@case
def remove_dry_run_names_the_folder_on_disk(fx):
    legacy_lane(fx, 'Acme-Dev1')
    os.rename(fx.ws('Acme-Dev1'), fx.ws('ACME-dev1'))
    before = fx.snapshot()
    code, out, err = fx.run('--session', 'acme-dev1', '--remove')
    need(code == 0 and 'would delete %s\n' % fx.ws('ACME-dev1') in out and 'nothing to delete' not in out, 'dry run: %s %s' % (out, err))
    need(fx.snapshot() == before, 'a dry run changed the tree')


@case
def repair_leaves_one_registry_entry_whatever_the_case(fx):
    legacy_lane(fx, 'Acme-Hotfix')
    path = os.path.join(fx.home, '.config', 'adcm-toolkits', 'hotfix-lanes.json')
    data = json.load(open(path))
    real = os.path.realpath(fx.ws('Acme-Hotfix'))
    need(list(data['lanes']) == [real] and data['lanes'][real]['session'] == 'Acme-Hotfix', 'registered: %s' % data)
    data['lanes'] = {os.path.join(os.path.dirname(real), 'acme-hotfix'): data['lanes'][real]}
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(data, fh)
    code, out, err = fx.run('--session', 'acme-hotfix', '--repair', '--apply')
    need(code == 0 and 'register the lane in' in out, 'repair: %s %s' % (out, err))
    lanes = json.load(open(path))['lanes']
    need(list(lanes) == [real] and lanes[real]['session'] == 'Acme-Hotfix', 'one entry, on-disk key: %s' % lanes)
    need('lane registry' not in fx.run('--session', 'acme-hotfix', '--status')[1], 'the entry matches')


def module_of(fx):
    spec = importlib.util.spec_from_file_location('sw_under_test', fx.script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@case
def an_empty_capitalised_folder_is_not_a_legacy_lane(fx):
    os.makedirs(fx.ws('Acme-Dev2'))
    before = fx.snapshot()
    for extra in ((), ('--apply',)):
        code, out, err = fx.run('--session', 'Acme-Dev2', '--create', *extra)
        need(code == 1 and 'new lanes must be lowercase: rename the row first' in out, 'empty folder: %s %s %s' % (code, out, err))
    need(fx.snapshot() == before and os.listdir(fx.ws('Acme-Dev2')) == [], 'a refusal wrote something')
    holds = module_of(fx).lane_exists
    for mark in ('.session-env', '.claude/', 'acme-api/.git/'):
        d = os.path.join(fx.tmp, 'mark-%s' % mark.strip('./').replace('/', '-'))
        os.makedirs(os.path.join(d, os.path.dirname(mark)))
        if not mark.endswith('/'):
            open(os.path.join(d, mark), 'w').close()
        need(holds(d), 'a folder with %s is a lane' % mark)


@case
def remove_keeps_the_entry_of_another_folder_that_differs_by_case(fx):
    stale = module_of(fx).stale_keys
    key, other = '/x/C/projects/acme-hotfix', '/x/c/projects/acme-hotfix'
    lanes = {key: {}, other: {}, '/x/c/projects/acme-dev2': {}}

    def run(there, same=False):
        return stale(lanes, key, exists=lambda p: p in there, samefile=lambda a, b: same)
    need(run({other}) == [], 'case-sensitive disk, after the delete: the other project keeps its entry')
    need(run({key, other}) == [], 'case-sensitive disk, before the delete: another directory')
    need(run({key, other}, same=True) == [other], 'one directory under two spellings: one entry')
    need(run(set()) == [other], 'a variant whose folder is gone goes')
    legacy_lane(fx, 'Acme-Hotfix')
    path = os.path.join(fx.home, '.config', 'adcm-toolkits', 'hotfix-lanes.json')
    data = json.load(open(path))
    real = os.path.realpath(fx.ws('Acme-Hotfix'))
    data['lanes'][os.path.join(os.path.dirname(real), 'acme-hotfix')] = data['lanes'][real]
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(data, fh)
    code, out, err = fx.run('--session', 'acme-hotfix', '--remove', '--apply')
    need(code == 0, 'remove: %s %s %s' % (code, out, err))
    need(json.load(open(path))['lanes'] == {}, 'both spellings of the removed folder are gone: %s' % open(path).read())


def root_settings_of(fx, name):
    return fx.ws(name, '.claude', 'settings.local.json')


# ---------------------------------------------------------------- --rename-lower (0.31.1)
def rn_s7(projects):
    def body(w):
        return ('Work in %s/acme-api/src and %s/acme-web/app.\nRelative: projects/acme-api/x.\nOwn note for %s.'
                % (projects, projects, w))
    return ''.join(plan_st.prompt(w, 'a', body(w), claim=True) for w, *_ in WAVES)


RN_ENV = capital_rows(ENV_ROWS, 0)
RN_CFG = {'sessions': capital_rows(SESSIONS, 0), 'waves': capital_rows(WAVES, 2), 'env_rows': RN_ENV, 's7': rn_s7}
RN_HF_CFG = dict(LEGACY_HF_CFG, s7=rn_s7)
AUDIT = 'PLAN-AUDIT: PASS · contradictions 0 · open 0\n\nAll good.\n'


def rn(fx, name, *extra, cwd=None):
    env = {'PATH': os.environ.get('PATH', ''), 'HOME': fx.home, 'CLAUDE_CONFIG_DIR': fx.cfg,
           'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
    p = subprocess.run([sys.executable, '-B', fx.script, '--brain', fx.brain, '--session', name, '--rename-lower'] + list(extra),
                       capture_output=True, text=True, env=env, cwd=cwd or fx.tmp)
    fx.output.append(p.stdout + p.stderr)
    return p.returncode, p.stdout, p.stderr


def renamed(fx, name, *extra):
    code, out, err = rn(fx, name, '--apply', *extra)
    need(code == 0 and 'rename-lower: done' in out, 'apply: %s %s %s' % (code, out, err))
    return out


def audit_tool(fx, *args):
    p = subprocess.run([sys.executable, '-B', os.path.join(HERE, 'plan_audit.py'), '--brain', fx.brain] + list(args),
                       capture_output=True, text=True, env=dict(GIT_ENV, HOME=fx.home))
    return p.returncode, p.stdout + p.stderr


def brain_file(fx, name):
    return open(os.path.join(fx.brain, name), encoding='utf-8').read()


def rn_ready(fx, lane='Acme-Dev2', claim=True, work=True):
    """A lane of 0.31.0 with stamped prompts, a sealed plan audit, W1 claimed and dirty plus unpushed work in one clone."""
    legacy_lane(fx, lane)
    code, out, err = sp(fx, '--stamp')
    need(code == 0, 'stamp: %s %s' % (out, err))
    os.makedirs(os.path.join(fx.brain, 'qa'), exist_ok=True)
    with open(os.path.join(fx.brain, 'qa', 'plan-audit.md'), 'w', encoding='utf-8') as fh:
        fh.write(AUDIT)
    code, out = audit_tool(fx, '--seal')
    need(code == 0, 'seal: ' + out)
    commit_brain(fx, 'stamp and seal')
    if claim:
        fp = re.search(r'PLAN: W1 · ([0-9a-f]{12})', exec_text(fx)).group(1)
        code, out, err = sp(fx, '--claim', 'W1', '--plan', fp, '--session', lane)
        need(code == 0 and 'claim ok' in out, 'claim: %s %s' % (out, err))
    if work:
        d = fx.ws(lane, 'acme-api')
        with open(os.path.join(d, 'new.txt'), 'w') as fh:
            fh.write('not pushed\n')
        sh(d, 'git', 'add', 'new.txt')
        sh(d, 'git', 'commit', '-q', '-m', 'local only')
        with open(os.path.join(d, 'app.txt'), 'a') as fh:
            fh.write('dirty\n')
        with open(os.path.join(d, 'untracked.txt'), 'w') as fh:
            fh.write('untracked\n')


def work_state(fx, lane):
    d = fx.ws(lane, 'acme-api')
    return (sh(d, 'git', 'rev-parse', 'HEAD'), sh(d, 'git', 'status', '--porcelain'),
            [open(os.path.join(d, n), 'rb').read() for n in ('app.txt', 'new.txt', 'untracked.txt')])


def check_lines(fx):
    code, out, err = sp(fx, '--check')
    need(code == 0, '--check: %s %s' % (out, err))
    return sorted(l for l in out.split('\n') if l.startswith(('warning:', 'error:')))


def assert_renamed(fx, old, new):
    """Folder, documents, README row and env files all carry the lowercase name."""
    need(folders(fx) == [new], 'folder on disk: %s' % folders(fx))
    need(not [n for n in os.listdir(fx.projects) if 'rename-lower' in n], 'temp name left')
    for n in ('task.md', 'execute.md'):
        text = brain_file(fx, n)
        need('| %s |' % old not in text and '/%s/' % old not in text and 'SESSION: %s ' % old not in text, '%s keeps %s' % (n, old))
    need('| %s |' % new in brain_file(fx, 'task.md'), 'wave cells')
    ex = brain_file(fx, 'execute.md')
    need('| %s |' % new in ex, 'tables')
    need('| projects/%s/ |' % old not in brain_file(fx, 'README.md') and '| projects/%s/ |' % new in brain_file(fx, 'README.md'), 'README row')
    need(sh(fx.brain, 'git', 'status', '--porcelain') == '', 'brain left dirty')
    need(sh(fx.brain, 'git', 'rev-parse', 'HEAD') == sh(remote_of(fx, 'brain'), 'git', 'rev-parse', 'HEAD'), 'brain not pushed')


def assert_nothing_left(fx, name):
    before = fx.snapshot()
    code, out, err = rn(fx, name, '--apply')
    need(code == 0 and 'nothing to rename' in out, 'second run: %s %s %s' % (code, out, err))
    need(fx.snapshot() == before, 'the second run changed the tree')


@case
def rename_dry_run_writes_nothing(fx):
    rn_ready(fx)
    before, state = fx.snapshot(), work_state(fx, 'Acme-Dev2')
    code, out, err = rn(fx, 'acme-dev2')
    need(code == 0 and 'would rename folder %s -> acme-dev2' % fx.ws('Acme-Dev2') in out and 'would update execute.md' in out
         and 'would commit and push' in out and 'nothing was written' in out, 'plan: %s %s %s' % (code, out, err))
    need(fx.snapshot() == before and work_state(fx, 'Acme-Dev2') == state and folders(fx) == ['Acme-Dev2'], 'a dry run wrote')


@case
def rename_dev_updates_everything_and_keeps_the_claim_and_the_work(fx):
    rn_ready(fx)
    state, lines = work_state(fx, 'Acme-Dev2'), check_lines(fx)
    need(any('Acme-Dev2' in l for l in lines), 'legacy warning before: %s' % lines)
    out = renamed(fx, 'ACME-dev2')
    need('next:' in out and 'trust' in out and 'prompts-regen' in out, 'next steps: %s' % out)
    assert_renamed(fx, 'Acme-Dev2', 'acme-dev2')
    ex = exec_text(fx, 'remote')
    need('| acme-dev2 | 2 | 100 | 1000 | acme-dev2 |' in ex, 'environment row')
    fence = fence_of(ex, 'W1')
    need(fence[1].startswith('SESSION: acme-dev2 · cwd %s/acme-dev2 ·' % fx.projects), 'SESSION line: %s' % fence)
    need(any(l.startswith('ENV: %s/acme-dev2/.session-env ·' % fx.projects) for l in fence), 'ENV line: %s' % fence)
    need(any('%s/acme-dev2/acme-api/src' % fx.projects in l for l in fence), 'repo paths: %s' % fence)
    env = open(fx.ws('acme-dev2', '.session-env'), encoding='utf-8').read()
    need('SESSION_NAME=acme-dev2\n' in env and 'SESSION_PROJECT_ID=acme-dev2\n' in env, env)
    need(work_state(fx, 'acme-dev2') == state, 'work changed: %s' % (work_state(fx, 'acme-dev2'),))
    need(re.search(r'\| 🔄 \| \*\*W1\*\*.*\| acme-dev2 \|', brain_file(fx, 'task.md')), 'W1 stays claimed by the renamed lane')
    after = check_lines(fx)
    need(after == [l for l in lines if "'Acme-Dev2'" not in l], 'check lines: %s -> %s' % (lines, after))
    fp = re.search(r'PLAN: W1 · ([0-9a-f]{12})', ex).group(1)
    code, out, err = sp(fx, '--claim', 'W1', '--plan', fp, '--session', 'acme-dev2')
    need(code == 0 and 'already claimed' in out, 'resume of the claim: %s %s' % (out, err))
    code, out = audit_tool(fx, '--check')
    need(code == 0, 'the plan audit seal stays current: ' + out)
    head = exec_text(fx)
    code, out, err = sp(fx, '--stamp')
    need(code == 0 and exec_text(fx) == head, 'a stamp after the rename changes nothing: %s %s' % (out, err))
    assert_nothing_left(fx, 'acme-dev2')


@case
def rename_keeps_a_stale_seal_stale_and_an_uncommitted_draft_out_of_the_commit(fx):
    rn_ready(fx, claim=False, work=False)
    with open(os.path.join(fx.brain, 'execute.md'), 'a', encoding='utf-8') as fh:
        fh.write('\nDRAFT-LINE\n')
    with open(os.path.join(fx.brain, 'qa', 'plan-audit.md'), encoding='utf-8') as fh:
        sealed = fh.read()
    bad = re.sub(r'(\| W2 \| \S+ \| )[0-9a-f]{64}', lambda m: m.group(1) + '0' * 64, sealed)
    need(bad != sealed, 'fixture: no W2 row')
    with open(os.path.join(fx.brain, 'qa', 'plan-audit.md'), 'w', encoding='utf-8') as fh:
        fh.write(bad)
    sh(fx.brain, 'git', 'commit', '-q', '-m', 'stale W2', '--', 'qa/plan-audit.md')
    sh(fx.brain, 'git', 'push', '-q')
    renamed(fx, 'acme-dev2')
    code, out = audit_tool(fx, '--check')
    need(code == 2 and 'W2' in out and 'W1' not in out, 'only the stale wave stays stale: %s %s' % (code, out))
    need('DRAFT-LINE' in exec_text(fx) and 'DRAFT-LINE' not in exec_text(fx, 'remote') and 'acme-dev2' in exec_text(fx, 'remote'), 'draft')


def rn_half(fx):
    rn_ready(fx)
    return work_state(fx, 'Acme-Dev2')


@case
def rename_finishes_a_leftover_temp_name(fx):
    state = rn_half(fx)
    os.rename(fx.ws('Acme-Dev2'), fx.ws('.acme-dev2.rename-lower-tmp'))
    out = renamed(fx, 'acme-dev2')
    need('finishing an interrupted run' in out, out)
    assert_renamed(fx, 'Acme-Dev2', 'acme-dev2')
    need(work_state(fx, 'acme-dev2') == state, 'work changed')
    assert_nothing_left(fx, 'acme-dev2')


@case
def rename_finishes_when_the_folder_moved_and_the_brain_did_not(fx):
    state = rn_half(fx)
    os.rename(fx.ws('Acme-Dev2'), fx.ws('.x'))
    os.rename(fx.ws('.x'), fx.ws('acme-dev2'))
    renamed(fx, 'Acme-Dev2')
    assert_renamed(fx, 'Acme-Dev2', 'acme-dev2')
    need('SESSION_NAME=acme-dev2\n' in open(fx.ws('acme-dev2', '.session-env'), encoding='utf-8').read(), '.session-env')
    need(work_state(fx, 'acme-dev2') == state, 'work changed')
    assert_nothing_left(fx, 'acme-dev2')


@case
def rename_finishes_when_the_brain_moved_and_the_folder_did_not(fx):
    state = rn_half(fx)
    renamed(fx, 'acme-dev2')
    os.rename(fx.ws('acme-dev2'), fx.ws('.x'))
    os.rename(fx.ws('.x'), fx.ws('Acme-Dev2'))
    out = renamed(fx, 'acme-dev2')
    need('update execute.md' not in out, 'the brain was done: %s' % out)
    assert_renamed(fx, 'Acme-Dev2', 'acme-dev2')
    need(work_state(fx, 'acme-dev2') == state, 'work changed')
    assert_nothing_left(fx, 'acme-dev2')


@case
def rename_pushes_a_commit_that_an_earlier_run_left_local(fx):
    rn_ready(fx)
    hook = os.path.join(fx.brain, '.git', 'hooks', 'pre-push')
    with open(hook, 'w') as fh:
        fh.write('#!/bin/sh\nexit 1\n')
    os.chmod(hook, 0o755)
    code, out, err = rn(fx, 'acme-dev2', '--apply')
    need(code != 0 and 'run the same command again' in out, 'push refused: %s %s %s' % (code, out, err))
    os.unlink(hook)
    renamed(fx, 'acme-dev2')
    assert_renamed(fx, 'Acme-Dev2', 'acme-dev2')
    assert_nothing_left(fx, 'acme-dev2')


@case
def rename_refuses_the_current_directory_inside_the_lane(fx):
    rn_ready(fx)
    before = fx.snapshot()
    for extra in ((), ('--apply',)):
        for cwd in (fx.ws('Acme-Dev2'), fx.ws('Acme-Dev2', 'acme-api')):
            code, out, err = rn(fx, 'acme-dev2', *extra, cwd=cwd)
            need(code == 1 and 'error: rename-lower: the current directory is inside' in out, 'cwd: %s %s %s' % (code, out, err))
    need(fx.snapshot() == before, 'a refusal changed the tree')


@case
def rename_refuses_unknown_names_links_clones_and_a_taken_temp_name(fx):
    def refused(name, text):
        before = fx.snapshot()
        for extra in ((), ('--apply',)):
            code, out, err = rn(fx, name, *extra)
            need(code == 1 and text in out + err and len((out + err).strip().split('\n')) <= 2, '%s: %s %s %s' % (text, code, out, err))
        need(fx.snapshot() == before, 'a refusal changed the tree: ' + text)
    refused('acme-nope', 'rename-lower: unknown session acme-nope (known: ')
    refused('acme-api', 'unknown session acme-api')  # an original repo is no lane
    os.makedirs(os.path.join(fx.tmp, 'elsewhere'))
    os.symlink(os.path.join(fx.tmp, 'elsewhere'), fx.ws('Acme-Dev2'))
    refused('acme-dev2', 'the original repos are never renamed')
    os.unlink(fx.ws('Acme-Dev2'))
    os.symlink('acme-api', fx.ws('Acme-Dev2'))
    refused('acme-dev2', 'is already a main clone folder')  # the plan itself refuses a link or a clone under a lane's name
    os.unlink(fx.ws('Acme-Dev2'))
    sh(fx.tmp, 'git', 'init', '-q', fx.ws('Acme-Dev2'))
    refused('acme-dev2', 'is already a main clone folder')  # the plan itself refuses a clone under a lane's name
    shutil.rmtree(fx.ws('Acme-Dev2'))
    os.makedirs(fx.ws('Acme-Dev2'))
    os.makedirs(fx.ws('.acme-dev2.rename-lower-tmp'))
    refused('acme-dev2', 'leftover .acme-dev2.rename-lower-tmp')


@case
def rename_refuses_two_entries_that_differ_by_case(fx):
    os.makedirs(fx.ws('Acme-Dev2'))
    try:
        os.mkdir(fx.ws('acme-dev2'))
    except FileExistsError:
        raise Skip('this disk ignores case: two such entries cannot exist')
    code, out, err = rn(fx, 'acme-dev2', '--apply')
    need(code == 1 and 'differ by case only' in out and folders(fx) == ['Acme-Dev2', 'acme-dev2'], '%s %s %s' % (code, out, err))


@case
def rename_refuses_rows_that_differ_by_case_and_a_name_with_no_lowercase_form(fx):
    code, out, err = rn(fx, 'acme-dev2', '--apply')
    need(code == 1 and 'rows that differ by case only' in out and len(out.strip().split('\n')) == 1, 'twins: %s %s %s' % (code, out, err))
    code, out, err = rn(fx, 'Acme-Dev-3', '--apply')
    need(code == 1 and 'is not a `<project>-<name>` name in lowercase either' in out, 'pattern: %s %s %s' % (code, out, err))


@case
def rename_of_a_dev_on_the_main_clones_touches_the_brain_only(fx):
    listing = sorted(os.listdir(fx.projects))
    renamed(fx, 'acme-dev1')
    need(sorted(os.listdir(fx.projects)) == listing and '| acme-dev1 |' in brain_file(fx, 'task.md')
         and 'Acme-Dev1' not in brain_file(fx, 'execute.md'), 'brain only')
    assert_nothing_left(fx, 'acme-dev1')


@case
def rename_planner_lane(fx):
    code, out, err = fx.run('--session', 'Acme-Planner', '--create', '--apply')
    need(code != 0, 'a new capitalised planner folder is refused: %s' % out)
    os.makedirs(fx.ws('Acme-Planner', '.claude'))
    code, out, err = fx.run('--session', 'Acme-Planner', '--create', '--apply')
    need(code == 0, 'create: %s %s' % (out, err))
    clone = fx.ws('Acme-Planner', 'ai-brain')
    code, out, err = fx.run('--brain', clone, '--session', 'acme-planner', '--rename-lower', '--apply')
    need(code == 1 and 'rename-lower: --brain is inside' in out, 'the planner clone as --brain: %s %s %s' % (code, out, err))
    with open(os.path.join(clone, 'draft.md'), 'w') as fh:
        fh.write('draft\n')
    renamed(fx, 'acme-planner')
    need('Acme-Planner' not in folders(fx) and 'acme-planner' in folders(fx), 'folder: %s' % folders(fx))
    need(open(fx.ws('acme-planner', 'ai-brain', 'draft.md')).read() == 'draft\n', 'the draft survives')
    need('| acme-planner |' in brain_file(fx, 'execute.md') and 'Acme-Planner' not in brain_file(fx, 'execute.md'), 'table')
    need(any(l.startswith('| projects/acme-planner/ |') for l in readme_rows(fx)), 'README: %s' % readme_rows(fx))
    code, out, _ = fx.run('--session', 'acme-planner', '--status')
    need(code == 0 and 'legacy' not in out, 'status: %s' % out)
    assert_nothing_left(fx, 'acme-planner')


@case
def rename_hotfix_lane_rekeys_the_registry(fx):
    rn_ready(fx, lane='Acme-Hotfix', claim=False, work=True)
    path = os.path.join(fx.home, '.config', 'adcm-toolkits', 'hotfix-lanes.json')
    old = os.path.realpath(fx.ws('Acme-Hotfix'))
    need(list(json.load(open(path))['lanes']) == [old], 'registered under the old name')
    state = work_state(fx, 'Acme-Hotfix')
    before = fx.snapshot()
    code, out, err = rn(fx, 'acme-hotfix')
    need(code == 0 and 'hotfix lane registry' in out and fx.snapshot() == before, 'dry run: %s %s' % (out, err))
    renamed(fx, 'acme-hotfix')
    need('acme-hotfix' in folders(fx) and 'Acme-Hotfix' not in folders(fx), 'folder: %s' % folders(fx))
    lanes = json.load(open(path))['lanes']
    new = os.path.join(os.path.dirname(old), 'acme-hotfix')
    need(list(lanes) == [new] and lanes[new]['session'] == 'acme-hotfix', 'registry: %s' % lanes)
    need('SESSION_NAME=acme-hotfix\n' in open(fx.ws('acme-hotfix', '.session-env'), encoding='utf-8').read(), '.session-env')
    need('| acme-hotfix |' in brain_file(fx, 'execute.md') and 'Acme-Hotfix' not in brain_file(fx, 'execute.md'), 'tables')
    need(work_state(fx, 'acme-hotfix') == state, 'work changed')
    need('lane registry' not in fx.run('--session', 'acme-hotfix', '--status')[1], 'the entry matches')
    assert_nothing_left(fx, 'acme-hotfix')


RN_028_CFG = dict(MIGCFG, sessions=capital_rows(MIG_SESSIONS, 0), waves=capital_rows(MIG_WAVES, 2), env_rows=capital_rows(ENV_ROWS, 0))


def brain_bytes(fx, name, data=None, add=b''):
    """The bytes of a brain file, after writing `data` or appending `add`."""
    path = os.path.join(fx.brain, name)
    if data is not None or add:
        with open(path, 'wb' if data is not None else 'ab') as fh:
            fh.write(data if data is not None else add)
    with open(path, 'rb') as fh:
        return fh.read()


def refused_untouched(fx, text):
    before = fx.snapshot()
    for extra in ((), ('--apply',)):
        code, out, err = rn(fx, 'acme-dev2', *extra)
        need(code == 1 and text in out and 'Traceback' not in err, 'refusal %r: %s %s %s' % (text, code, out, err))
    need(fx.snapshot() == before and folders(fx) == ['Acme-Dev2'], 'a refusal changed the tree: ' + text)


@case
def rename_refuses_a_committed_document_that_is_not_utf8(fx):
    rn_ready(fx)
    brain_bytes(fx, 'timeframe-plan.md', add=b'\nsesi\xf3n\n')
    commit_brain(fx, 'latin-1')
    refused_untouched(fx, 'error: rename-lower: timeframe-plan.md is not UTF-8: convert it (and git add it if it is staged) first')


@case
def rename_refuses_a_draft_that_is_not_utf8(fx):
    rn_ready(fx)
    data = brain_bytes(fx, 'README.md', add=b'\nborrador: sesi\xf3n\n')
    refused_untouched(fx, 'error: rename-lower: README.md is not UTF-8: convert it (and git add it if it is staged) first')
    need(brain_bytes(fx, 'README.md') == data, 'the draft was rewritten')
    brain_bytes(fx, 'README.md', data=data.replace(b'\xf3', b'o'))  # HEAD not UTF-8, the working copy fine
    brain_bytes(fx, 'task.md', add=b'\nsesi\xf3n\n')
    sh(fx.brain, 'git', 'commit', '-q', '-m', 'latin-1', '--', 'task.md')
    sh(fx.brain, 'git', 'push', '-q')
    brain_bytes(fx, 'task.md', data=brain_bytes(fx, 'task.md').replace(b'\xf3', b'o'))
    refused_untouched(fx, 'error: rename-lower: task.md is not UTF-8: convert it (and git add it if it is staged) first')


@case
def rename_refuses_a_staged_draft_that_is_not_utf8(fx):
    rn_ready(fx)
    data = brain_bytes(fx, 'task.md', add=b'\nborrador: sesi\xf3n\n')
    sh(fx.brain, 'git', 'add', 'task.md')
    brain_bytes(fx, 'task.md', data=data.replace(b'\xf3', b'o'))  # HEAD and the working copy fine, the index not
    index = sh(fx.brain, 'git', 'ls-files', '-s')
    refused_untouched(fx, 'error: rename-lower: task.md is not UTF-8: convert it (and git add it if it is staged) first')
    need(sh(fx.brain, 'git', 'ls-files', '-s') == index, 'the index changed')
    sh(fx.brain, 'git', 'add', 'task.md')
    renamed(fx, 'acme-dev2')
    added = [l for l in sh(fx.brain, 'git', 'diff', '--cached').split('\n') if l.startswith('+')]
    need(added and not [l for l in added if 'Acme-Dev2' in l], 'the rename is staged back: %s' % added)


@case
def rename_refuses_a_brain_behind_its_upstream(fx):
    rn_ready(fx)
    other = os.path.join(fx.tmp, 'other')
    sh(fx.tmp, 'git', 'clone', '-q', remote_of(fx, 'brain'), other)
    with open(os.path.join(other, 'execute.md'), encoding='utf-8') as fh:
        text = fh.read()
    need('| Quoter engine |' in text, 'fixture: the row of the lane')
    with open(os.path.join(other, 'execute.md'), 'w', encoding='utf-8') as fh:
        fh.write(text.replace('| Quoter engine |', '| Quoter focus edited |'))
    sh(other, 'git', '-c', 'user.name=o', '-c', 'user.email=o@x', 'commit', '-qam', 'focus edited')
    sh(other, 'git', 'push', '-q')
    data = brain_bytes(fx, 'execute.md', add=b'\nlocal draft\n')
    code, out, err = rn(fx, 'acme-dev2', '--apply')
    need(code == 1 and 'error: rename-lower: the brain is behind its upstream: commit or drop the draft in execute.md first; '
         'nothing was renamed' in out and 'Traceback' not in err, 'refusal: %s %s %s' % (code, out, err))
    need(folders(fx) == ['Acme-Dev2'] and brain_bytes(fx, 'execute.md') == data, 'folder or draft changed: %s' % folders(fx))
    sh(fx.brain, 'git', 'commit', '-q', '-m', 'draft', '--', 'execute.md')
    renamed(fx, 'acme-dev2')
    need(folders(fx) == ['acme-dev2'] and 'local draft' in brain_file(fx, 'execute.md')
         and 'Quoter focus edited' in brain_file(fx, 'execute.md'), 'after the commit: %s' % folders(fx))


@case
def rename_brain_writes_nothing_when_its_sync_brings_non_utf8(fx):
    rn_ready(fx, claim=False, work=False)
    sys.path.insert(0, os.path.dirname(os.path.abspath(fx.script)))
    spec_ = importlib.util.spec_from_file_location('sw_under_test', fx.script)
    sw = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(sw)
    names = ('task.md', 'execute.md', 'timeframe-plan.md', 'README.md')
    after = {}

    def sync(brain, *rest):  # the byte arrives from upstream, between run_rename's sync and this one
        brain_bytes(fx, 'task.md', add=b'\nsesi\xf3n\n')
        after.update((n, brain_bytes(fx, n)) for n in names)
        return 0
    real, sw.brain_lock.do_sync = sw.brain_lock.do_sync, sync
    head, out = sh(fx.brain, 'git', 'rev-parse', 'HEAD'), io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            code = sw.rename_brain(fx.brain, None, None, 'acme-dev2', 'docs: rename session acme-dev2 to lowercase')
    finally:
        sw.brain_lock.do_sync = real
        sys.path.pop(0)
    fx.output.append(out.getvalue())
    need(code == 1 and 'error: rename-lower: task.md is not UTF-8: convert it (and git add it if it is staged) first' in out.getvalue(),
         'refusal: %s %s' % (code, out.getvalue()))
    need(after and {n: brain_bytes(fx, n) for n in names} == after and sh(fx.brain, 'git', 'rev-parse', 'HEAD') == head, 'the brain was written')


@case
def rename_reads_cells_past_a_pipe_in_a_code_span(fx):
    rn_ready(fx, claim=False, work=False)
    for n in ('task.md', 'execute.md'):
        text = brain_bytes(fx, n).decode('utf-8')
        need('| T-W1-1 |' in text, 'fixture: ' + n)
        brain_bytes(fx, n, data=text.replace('| T-W1-1 |', '| T-W1-1 `a|Acme-Dev2|b` |').encode('utf-8'))
    commit_brain(fx, 'pipes')
    renamed(fx, 'acme-dev2')
    for n in ('task.md', 'execute.md'):
        rows = [l for l in brain_file(fx, n).split('\n') if 'a|Acme-Dev2|b' in l]
        need(rows and all('| acme-dev2 |' in l for l in rows), '%s: the span stays, the Session cell is renamed: %s' % (n, rows))
    assert_nothing_left(fx, 'acme-dev2')


@case
def rename_keeps_each_line_ending_of_a_mixed_file(fx):
    rn_ready(fx, claim=False, work=False)
    for n in ('task.md', 'execute.md'):
        brain_bytes(fx, n, add=b'\r\nwindows line\r\n')
    commit_brain(fx, 'mixed')
    before = {n: brain_bytes(fx, n).split(b'\n') for n in ('task.md', 'execute.md')}
    renamed(fx, 'acme-dev2')
    for n, old in before.items():
        new = brain_bytes(fx, n).split(b'\n')
        need(len(new) == len(old), 'lines: ' + n)
        for a, b in zip(old, new):
            if a != b and not b.startswith(b'PLAN: '):
                need(b'acme-dev2' in b.lower() and a.lower() == b.lower(), '%s changed more than the name: %r -> %r' % (n, a, b))
            need(a.endswith(b'\r') == b.endswith(b'\r'), '%s: a line ending changed: %r -> %r' % (n, a, b))


@case
def rename_leaves_remote_specs_alone(fx):
    rn_ready(fx, claim=False, work=False)
    spec = 'git@h.example:projects/Acme-Dev2/repo.git'
    brain_bytes(fx, 'task.md', add=('\nRemote %s and projects/Acme-Dev2/x.\n' % spec).encode())
    commit_brain(fx, 'spec')
    renamed(fx, 'acme-dev2')
    need('Remote %s and projects/acme-dev2/x.' % spec in brain_file(fx, 'task.md'), brain_file(fx, 'task.md')[-200:])


@case
def rename_refuses_a_row_the_sync_removed_before_the_folder_moves(fx):
    rn_ready(fx, claim=False)
    other = os.path.join(fx.tmp, 'other')
    sh(fx.tmp, 'git', 'clone', '-q', remote_of(fx, 'brain'), other)
    for n in ('execute.md', 'task.md', 'timeframe-plan.md'):
        with open(os.path.join(other, n), encoding='utf-8') as fh:
            lines = [l for l in fh.read().split('\n') if not l.startswith('| Acme-Dev2 |')]
        with open(os.path.join(other, n), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(lines).replace('| Acme-Dev2 |', '| Acme-Dev1 |'))
    sh(other, 'git', '-c', 'user.name=o', '-c', 'user.email=o@x', 'commit', '-qam', 'drop dev2')
    sh(other, 'git', 'push', '-q')
    state = work_state(fx, 'Acme-Dev2')
    code, out, err = rn(fx, 'acme-dev2', '--apply')
    need(code == 1 and 'Traceback' not in err and 'error: rename-lower: ' in out and 'nothing was renamed' in out, '%s %s %s' % (code, out, err))
    need(folders(fx) == ['Acme-Dev2'] and work_state(fx, 'Acme-Dev2') == state, 'the folder moved: %s' % folders(fx))


@case
def rename_refuses_a_brain_path_through_a_link_inside_the_lane(fx):
    rn_ready(fx, claim=False, work=False)
    link = fx.ws('Acme-Dev2', 'acme-api', 'ai-brain')
    if not os.path.islink(link):
        os.symlink(fx.brain, link)
    before = fx.snapshot()
    for extra in ((), ('--apply',)):
        code, out, err = fx.run('--brain', link, '--session', 'acme-dev2', '--rename-lower', *extra)
        need(code == 1 and 'error: rename-lower: --brain is inside' in out, 'link: %s %s %s' % (code, out, err))
    need(fx.snapshot() == before and folders(fx) == ['Acme-Dev2'], 'a refusal changed the tree')


@case
def rename_commands_in_messages_carry_the_module(fx):
    mod = os.path.join(fx.brain, 'ma')
    os.makedirs(mod)
    for n in ('task.md', 'execute.md', 'timeframe-plan.md'):
        if os.path.isfile(os.path.join(fx.brain, n)):
            shutil.move(os.path.join(fx.brain, n), os.path.join(mod, n))
    commit_brain(fx, 'module')
    tail = 'session-workspace --brain %s --session Acme-Dev2 --rename-lower --module ma' % fx.brain
    code, out, err = fx.run('--session', 'acme-dev2', '--create', '--module', 'ma')
    need(code == 1 and 'rename the row first with ' + tail in out, 'refusal: %s %s %s' % (code, out, err))
    need("warning: legacy session name 'Acme-Dev2': rename it with " + tail in out.split('\n'), 'warning: ' + out)
    code, out, err = fx.run('--session', 'Acme-Dev2', '--rename-lower', '--module', 'ma')
    need(code == 0 and 'would update' in out, 'the command runs: %s %s %s' % (code, out, err))


@case
def rename_of_a_main_dev_with_its_folder_says_to_finish_migrate(fx):
    mig_ready(fx)
    os.makedirs(fx.ws('Acme-Dev1', '.claude'))
    note = ('folder %s exists, but the row is still Workspace main: only the brain is renamed; finish --migrate, then run this command '
            'again for the folder' % fx.ws('Acme-Dev1'))
    out = renamed(fx, 'Acme-Dev1')
    need(note in out and 'no lane folder' not in out, 'note: ' + out)
    need('Acme-Dev1' in folders(fx) and '| acme-dev1 |' in brain_file(fx, 'execute.md'), 'brain only: %s' % folders(fx))
    code, out, err = fx.run('--session', 'acme-dev1', '--migrate', '--apply')
    need(code == 0, 'migrate: %s %s' % (out, err))
    renamed(fx, 'acme-dev1')
    need('acme-dev1' in folders(fx) and 'Acme-Dev1' not in folders(fx), 'folder: %s' % folders(fx))




@case
def rename_of_a_028_dev_without_a_folder_unblocks_migrate(fx):
    mig_ready(fx)
    refusal = ('error: new lanes must be lowercase: rename the row first with session-workspace --brain %s --session Acme-Dev1 '
               '--rename-lower' % fx.brain)
    before = fx.snapshot()
    for extra in ((), ('--apply',)):
        code, out, err = fx.run('--session', 'acme-dev1', '--migrate', *extra)
        need(code == 1 and refusal in out and 'step 1/6' not in out and 'would ' not in out, 'legacy row: %s %s %s' % (code, out, err))
    need(fx.snapshot() == before, 'a refused migrate changed the tree')
    listing = sorted(os.listdir(fx.projects))
    out = renamed(fx, 'Acme-Dev1')
    need('the folder, lane-local files and registry steps are skipped' in out, 'skip line: %s' % out)
    need(sorted(os.listdir(fx.projects)) == listing, 'no folder may be made or renamed')
    need('Acme-Dev1' not in brain_file(fx, 'task.md') and 'Acme-Dev1' not in brain_file(fx, 'execute.md'), 'brain')
    code, out, err = fx.run('--session', 'acme-dev1', '--migrate')
    need(code == 0 and all('step %d/6' % n in out for n in range(1, 7)), 'dry run: %s %s %s' % (code, out, err))
    code, out, err = fx.run('--session', 'acme-dev1', '--migrate', '--apply')
    need(code == 0 and 'done: acme-dev1 now works in its own folder.' in out and 'acme-dev1' in folders(fx), 'apply: %s %s %s' % (code, out, err))


CONFIG = {
    'rename_of_a_028_dev_without_a_folder_unblocks_migrate': RN_028_CFG,
    'rename_of_a_main_dev_with_its_folder_says_to_finish_migrate': RN_028_CFG,
    'rename_refuses_a_committed_document_that_is_not_utf8': RN_CFG, 'rename_refuses_a_draft_that_is_not_utf8': RN_CFG,
    'rename_refuses_a_staged_draft_that_is_not_utf8': RN_CFG, 'rename_refuses_a_brain_behind_its_upstream': RN_CFG,
    'rename_brain_writes_nothing_when_its_sync_brings_non_utf8': RN_CFG,
    'rename_reads_cells_past_a_pipe_in_a_code_span': RN_CFG, 'rename_keeps_each_line_ending_of_a_mixed_file': RN_CFG,
    'rename_leaves_remote_specs_alone': RN_CFG, 'rename_refuses_a_row_the_sync_removed_before_the_folder_moves': RN_CFG,
    'rename_refuses_a_brain_path_through_a_link_inside_the_lane': RN_CFG, 'rename_commands_in_messages_carry_the_module': RN_CFG,
    'rename_dry_run_writes_nothing': RN_CFG, 'rename_dev_updates_everything_and_keeps_the_claim_and_the_work': RN_CFG,
    'rename_keeps_a_stale_seal_stale_and_an_uncommitted_draft_out_of_the_commit': RN_CFG,
    'rename_finishes_a_leftover_temp_name': RN_CFG, 'rename_finishes_when_the_folder_moved_and_the_brain_did_not': RN_CFG,
    'rename_finishes_when_the_brain_moved_and_the_folder_did_not': RN_CFG,
    'rename_pushes_a_commit_that_an_earlier_run_left_local': RN_CFG,
    'rename_refuses_the_current_directory_inside_the_lane': RN_CFG,
    'rename_refuses_unknown_names_links_clones_and_a_taken_temp_name': RN_CFG,
    'rename_refuses_two_entries_that_differ_by_case': RN_CFG,
    'rename_refuses_rows_that_differ_by_case_and_a_name_with_no_lowercase_form': {
        'sessions': capital_rows(SESSIONS, 0) + [SESSIONS[0], ('Acme-Dev-3', 'x', '—', 'own', '—')], 'waves': capital_rows(WAVES, 2)},
    'rename_of_a_dev_on_the_main_clones_touches_the_brain_only': LEGACY_CFG,
    'rename_planner_lane': LEGACY_PCFG, 'rename_hotfix_lane_rekeys_the_registry': RN_HF_CFG,
    'return_originals_skips_an_original_whose_ignored_file_the_switch_would_overwrite_in_the_dry_run_and_the_apply': MIGCFG,
    'return_originals_refuses_an_identical_ignored_file_too_until_it_is_moved': MIGCFG,
    'return_originals_checks_the_fast_forward_target_after_the_fetch': MIGCFG,
    'migrate_dry_run_on_a_re_run_stops_where_the_apply_stops': MIGCFG,
    'an_own_dev_with_a_prompt_to_stamp_leaves_its_clone_alone_when_the_originals_are_already_back_on_main': MIGCFG,
    'an_own_dev_follows_an_original_on_its_branch_by_fast_forward_and_a_clone_that_cannot_is_a_note': MIGCFG,
    'refresh_skips_an_original_and_the_brain_clone_whose_ignored_file_the_fast_forward_would_overwrite': NMCFG,
    'git_itself_refuses_to_overwrite_an_ignored_file_for_switch_and_merge': MIGCFG,
    'migrate_rerun_after_an_interruption_follows_an_original_that_moved_on': {},
    'migrate_never_resets_a_dev_clone_that_holds_work_and_says_whether_the_row_is_written': MIGCFG,
    'migrate_says_the_row_is_already_written_when_it_stops_after_step_4': MIGCFG,
    'migrate_on_an_own_dev_with_only_pending_waves_still_stamps_them': MIGCFG,
    'only_origin_counts_as_the_remote_of_the_current_branch': MIGCFG,
    'a_default_branch_that_is_not_main_is_where_originals_return_and_refresh_goes': MIGCFG,
    'a_merge_or_a_rebase_in_progress_in_an_original_stops_migrate_and_return_originals': MIGCFG,
    'a_linked_worktree_that_holds_the_default_branch_skips_the_switch_in_the_dry_run_too': MIGCFG,
    'a_submodule_with_dirty_content_is_an_uncommitted_change_for_both_commands': MIGCFG,
    'dev1_with_two_started_waves_and_one_pending_moves_next_to_three_devs_with_shifts_and_repos_all': MIG4CFG,
    'migrate_with_a_planner_draft_on_the_dev_row_conflicts_at_the_planners_sync_and_loses_nothing': MIGCFG,
    'an_old_local_only_branch_and_a_stash_never_stop_migrate_or_return_originals': MIGCFG,
    'migrate_checks_the_originals_again_right_before_the_row_flips': MIGCFG,
    'migrate_refuses_each_missing_piece_before_changing_anything': MIGCFG,
    'migrate_dry_run_writes_nothing_and_lists_the_stamp_lines': MIGCFG,
    'migrate_moves_the_dev_stamps_its_waves_and_leaves_the_originals_alone': MIGCFG,
    'migrate_prints_where_to_open_what_stays_behind_and_the_empty_database': MIGCFG,
    'migrate_on_an_own_dev_says_so_and_changes_nothing': MIGCFG,
    'migrate_interrupted_after_step_2_3_or_4_finishes_on_the_next_run': MIGCFG,
    'migrate_stops_before_the_plan_when_a_clone_differs_from_its_original': MIGCFG,
    'migrate_leaves_an_unpublished_planner_draft_in_the_working_tree_and_out_of_the_commit': MIGCFG,
    'migrate_with_a_planner_draft_commit_unpushed_merges_when_it_is_away_from_the_row': MIGCFG,
    'return_originals_puts_each_original_back_and_skips_what_it_must': MIGCFG,
    'return_originals_is_refused_in_a_legacy_plan_and_while_a_started_wave_is_at_the_root': MIGCFG,
    'the_0_28_project_goes_through_migrate_return_originals_and_the_planner_at_the_root': MIGCFG,
    'planner_dry_run_prints_the_plan_and_writes_nothing': PCFG, 'planner_create_builds_clean_clones_and_an_own_brain_clone': PCFG,
    'planner_create_refuses_without_a_brain_remote_or_hook': PCFG, 'planner_create_refuses_until_the_planner_row_is_pushed': PCFG, 'planner_create_refuses_a_brain_without_pre_push': PCFG,
    'planner_refresh_pulls_clean_skips_dirty_and_other_branch_and_syncs_the_brain': PCFG,
    'refresh_is_refused_for_a_dev_and_a_missing_workspace_or_planner_errors': PCFG, 'no_planner_declared_is_an_error': {},
    'planner_status_lists_the_brain_clone': PCFG, 'planner_remove_refuses_an_unpushed_brain_commit_then_removes': PCFG,
    'planner_repair_fixes_a_broken_symlink_and_the_brain_identity': PCFG,
    'planner_repair_drops_an_env_key_from_a_clone_and_a_dev_keeps_it': PCFG,
    'planner_repair_reclones_a_missing_brain_clone_and_refuses_a_foreign_path': PCFG,
    'refresh_asks_the_remote_for_the_default_branch_when_origin_head_is_missing': PCFG,
    'refresh_does_not_hang_on_a_remote_that_never_answers_the_default_branch_question': PCFG,
    'refresh_leaves_no_transport_helper_behind_when_the_remote_stays_silent': PCFG,
    'planner_repair_that_refuses_the_brain_clone_changes_nothing': PCFG,
    'planner_repair_reports_a_failing_brain_clone_as_one_error_line': PCFG,
    'planner_repair_reclone_with_a_different_identity_exits_1': PCFG,
    'planner_repair_never_writes_through_a_link_into_the_main_clone': PCFG,
    'session_model_planner_works_in_its_folder_and_never_at_the_project_root': NMCFG,
    'nm_create_clones_only_the_brain_clone_with_its_checks': NMCFG, 'nm_create_refuses_without_remote_hook_or_pushed_row': NMCFG,
    'nm_refresh_fast_forwards_only_clean_originals_on_their_default_branch': NMCFG,
    'nm_refresh_exits_0_and_syncs_the_brain_when_nothing_fails': NMCFG,
    'nm_refresh_stops_at_a_silent_remote_and_goes_on_with_the_others': NMCFG,
    'nm_status_one_line_per_original_and_ok_only_when_default_clean_and_equal': NMCFG,
    'nm_repair_restores_the_brain_clone_and_lists_old_code_clones_without_deleting': NMCFG,
    'nm_remove_refuses_unpushed_or_dirty_old_clones_and_never_touches_an_original': NMCFG,
    'nm_repair_names_the_refusal_of_a_whole_folder_on_every_leftover': NMCFG,
    'nm_leftover_whose_commit_is_held_only_by_a_local_tag_is_not_safe_to_delete': NMCFG,
    'nm_leftover_with_git_ignored_content_names_it_on_the_same_line': NMCFG,
    'nm_leftover_with_a_stash_or_an_unpushed_branch_is_not_safe_to_delete': NMCFG,
    'nm_leftover_that_is_clean_and_pushed_is_safe_to_delete': NMCFG,
    'nm_a_symlink_into_a_session_folder_is_not_an_original': NMCFG,
    'nm_leftover_with_regenerable_output_is_safe_and_with_real_ignored_content_is_not_and_repair_and_remove_agree': NMCFG,
    'nm_leftover_whose_commit_is_held_only_by_a_custom_ref_is_not_safe_but_a_reflog_only_commit_is': NMCFG,
    'nm_the_remote_is_asked_for_tags_once_per_clone': NMCFG, 'nm_a_symlink_into_a_folder_of_no_session_is_not_an_original_either': NMCFG,
    'nm_refresh_only_fast_forwards_even_when_the_clone_asks_for_a_merge_commit': NMCFG,
    'legacy_planner_output_equals_0_28_4': {},
    'a_legacy_lane_is_repaired_with_one_warning': LEGACY_CFG, 'a_new_capitalised_lane_is_refused': LEGACY_CFG,
    'a_lowercase_session_finds_the_legacy_row_and_folder': LEGACY_CFG,
    'remove_dry_run_names_the_folder_on_disk': {'sessions': [('Acme-Dev1', 'Base', 'acme-api', 'own', 'acme')], 'waves': [('W1', '☐', 'Acme-Dev1', 'H1', '—', 1)]},
    'repair_leaves_one_registry_entry_whatever_the_case': LEGACY_HF_CFG,
    'an_empty_capitalised_folder_is_not_a_legacy_lane': LEGACY_CFG,
    'remove_keeps_the_entry_of_another_folder_that_differs_by_case': LEGACY_HF_CFG,
    'planner_settings_lose_the_env_block': PCFG, 'planner_create_and_repair_store_the_roots_in_the_brain_clone': PCFG,
    'the_planner_clone_resolves_its_root_with_only_brain': PCFG,
    'a_brain_that_is_a_folder_of_its_repo_gets_a_whole_repo_clone': dict(PCFG, sub_repo=True),
    'create_writes_the_session_env': {'env_rows': ENV_ROWS},
    'hotfix_create': HF_CFG, 'hotfix_create_dry': HF_CFG, 'hotfix_status_remove_repair_refresh': HF_CFG,
    'hotfix_unknown_session_lists_hotfix': HF_CFG,
    'hotfix_migrate_refused': HF_CFG, 'hotfix_no_env_row': {'sessions': HF_SESSIONS, 'env_rows': ENV_ROWS},
    'unsafe_project_id_or_preview_refuses_and_writes_no_env': {'env_rows': ENV_ROWS},
    'create_clones_every_project_repo_by_default': {'sessions': [('acme-dev2', 'Quoter engine', 'all', 'own', 'acme-quoter')]
                                                    + SESSIONS[1:]},
    'default_memory_source_is_the_brains_parent_in_the_flat_layout': {'flat': True},
    'identity_from_an_include_that_misses_the_clone_is_an_error': {},
    'ignored_hooks_folder_leaves_the_clone_unprotected': {}, 'tilde_hookspath_is_a_hook_git_runs': {},
    'remote_tag_on_an_off_branch_commit_does_not_refuse_remove': {},
    'copied_settings_are_ignored_without_a_memory_link': {'make_cfg': False, 'settings': '{}'},
    'path_cell_is_refused_and_nothing_written': {}, 'remove_lists_ignored_content_and_removes': {},
    'spanish_readme_header_gets_a_spanish_row': {'readme': README.replace('| Folder |', '| Carpeta |')},
    'english_readme_header_gets_an_english_row': {}, 'status_hook_missing_when_hookspath_holds_no_pre_push': {},
    'create_dest_that_is_a_file_is_reported': {}, 'remove_refuses_work_that_is_on_no_remote': {}, 'global_hookspath_counts_as_the_hook': {},
    'uncommitted_refusal_shows_the_full_path': {}, 'hook_must_be_the_one_git_runs_and_executable': {}, 'exclude_closes_its_file_handle': {},
    'dry_run_changes_nothing': {}, 'create_builds_the_workspace': {}, 'second_create_is_idempotent': {},
    'status_reports_each_repo': {}, 'remove_guards_then_removes': {},
    'main_session_creates_nothing_and_a_dash_repos_cell_means_every_repo': {},
    'unknown_and_implicit_sessions_fail': {}, 'implicit_plan_fails': {'brain_fixture': False},
    'missing_hook_refuses_before_creating': {'hook': False}, 'dry_run_prints_the_full_plan_and_marks_a_missing_hook': {'hook': False},
    'memory_link_degrades_with_a_warning': {'make_cfg': False},
    'empty_memory_warns_and_writes_no_key': {'empty_memory': True},
    'a_key_copied_from_the_main_clone_is_removed_from_the_clones': {},
    'the_source_projects_own_key_is_the_target': {}, 'memory_from_replaces_and_without_it_the_root_key_is_kept': {},
    'repair_fixes_an_old_workspace_once': {}, 'repair_without_a_workspace_exits_1_and_skips_missing_clones': {},
    'status_flags_a_legacy_link_and_remove_allows_the_root_claude': {},
    'invalid_settings_json_warns_without_echo': {'settings': '{ %s,' % SECRET},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--script', default=os.path.join(HERE, 'session_workspace.py'))
    ap.add_argument('--only')
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--mutation', action='store_true')
    args = ap.parse_args()
    passed = total = skipped = 0
    outputs = []
    for fn in CASES:
        if args.only and args.only not in fn.__name__:
            continue
        total += 1
        tmp = os.path.realpath(tempfile.mkdtemp(prefix='sw-selftest-'))
        try:
            kw = dict(CONFIG.get(fn.__name__, {}))
            if fn.__name__ == 'a_key_copied_from_the_main_clone_is_removed_from_the_clones':
                kw['settings'] = json.dumps({'env': {'TOKEN': SECRET}, 'autoMemoryDirectory': os.path.join(tmp, 'cfg', 'elsewhere', 'memory')})
            fx = Fx(args.script, tmp, **kw)
            try:
                fn(fx)
            finally:
                outputs += fx.output
            print('PASS ' + fn.__name__)
            passed += 1
        except Skip as why:
            print('SKIP %s: %s' % (fn.__name__, why))
            skipped += 1
        except Exception as exc:  # noqa: BLE001
            print('FAIL %s: %s' % (fn.__name__, exc))
        finally:
            if not args.keep:
                shutil.rmtree(tmp, ignore_errors=True)
    leaks = [o for o in outputs if SECRET in o]
    total += 1
    if leaks:
        print('FAIL no_secret_in_output: sentinel reached stdout or stderr')
    else:
        print('PASS no_secret_in_output')
        passed += 1
    print('%d/%d passed%s' % (passed, total, ' · %d SKIP' % skipped if skipped else ''))
    return 0 if passed + skipped == total else 1


if __name__ == '__main__':
    sys.exit(main())
