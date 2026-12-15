#!/usr/bin/env python3
"""session-workspace-selftest - behavioural tests for session_workspace.py (stdlib only).

Usage: python3 session-workspace-selftest.py [--script PATH] [--only SUBSTR] [--keep] [--mutation]

One temp container per case (`projects/` with two main clones of local bare remotes, `ai/ai-brain` as a git repo with a
bare remote); every subprocess runs with HOME and CLAUDE_CONFIG_DIR pointed at temp dirs. Prints `PASS|FAIL <case>`,
then `N/N passed`; exit 1 on any FAIL. --keep leaves the temp dirs; --mutation is accepted and skipped.
"""
import argparse
import hashlib
import importlib.util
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
SESSIONS = [('Acme-Dev2', 'Quoter engine', 'acme-api, acme-web', 'own', 'acme-quoter'),
            ('Acme-Dev1', 'Base', 'acme-api', 'main', 'acme'),
            ('Acme-Dev3', 'Docs lane', '—', 'own', '—')]
MILESTONES = [('H1', 'Stable', 'W1, W2, W3 merged')]
WAVES = [('W1', '☐', 'Acme-Dev2', 'H1', '—', 1), ('W2', '☐', 'Acme-Dev1', 'H1', '—', 1), ('W3', '☐', 'Acme-Dev3', 'H1', '—', 1)]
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


class Fx:
    """A container: projects/<clones>, ai/ai-brain (git, with a bare remote), cfg and home dirs."""

    def __init__(self, script, tmp, brain_fixture=True, hook=True, settings=None, make_cfg=True, env_content=None, sessions=None, readme=None,
                 env_rows=None, empty_memory=False, flat=False, brain_hook=False, sub_repo=False):
        self.script, self.tmp = script, tmp
        self.root = os.path.join(tmp, 'c')
        self.home, self.cfg = os.path.join(tmp, 'home'), os.path.join(tmp, 'cfg')
        self.projects = os.path.join(self.root, 'projects')
        self.output = []
        os.makedirs(self.home)
        os.makedirs(self.cfg)
        self.brain = plan_st.make(self.root, waves=WAVES, sessions=sessions or SESSIONS, milestones=MILESTONES, clones=()) if brain_fixture \
            else plan_st.make(self.root, waves=[('W1', '☐', 'Acme-Dev2', 'H1', '—', 1)], sessions=None, milestones=None,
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

    def ws(self, s='Acme-Dev2', *p):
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
    code, out, err = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(code == 0, 'create exit %s: %s %s' % (code, out, err))
    return out


CASES = []


def root_settings(fx):
    return fx.ws('Acme-Dev2', '.claude', 'settings.local.json')


def root_key(fx):
    p = root_settings(fx)
    return json.load(open(p)).get('autoMemoryDirectory') if os.path.isfile(p) else None


def clone_settings(fx, r):
    return fx.ws('Acme-Dev2', r, '.claude', 'settings.local.json')


def tree_stats(fx):
    """bytes and mtime of every file under the session folder, outside the clones' .git."""
    out = {}
    for d, dirs, files in os.walk(fx.ws('Acme-Dev2')):
        dirs[:] = [x for x in dirs if x != '.git']
        for n in files:
            p = os.path.join(d, n)
            out[p] = (hashlib.sha256(open(p, 'rb').read()).hexdigest(), os.stat(p).st_mtime_ns)
    return out


def make_old(fx):
    """A workspace as 0.26 made it: the key in each clone next to another key, no root .claude."""
    created(fx)
    shutil.rmtree(fx.ws('Acme-Dev2', '.claude'))
    for r in REPOS:
        with open(clone_settings(fx, r), 'w') as fh:
            json.dump({'env': {'TOKEN': SECRET}, 'autoMemoryDirectory': '/old/%s/memory' % r}, fh)


def case(fn):
    CASES.append(fn)
    return fn


@case
def dry_run_changes_nothing(fx):
    before = fx.snapshot()
    code, out, err = fx.run('--session', 'Acme-Dev2', '--create')
    need(code == 0 and 'would clone' in out and 'plan only' in out, 'dry run output: %s %s' % (out, err))
    need(os.path.expanduser(fx.cfg) in out and 'trust' in out.lower(), 'plan must name the config dir and the trust step')
    need(fx.snapshot() == before, 'a dry run changed the tree')
    for mode in (('--status',), ('--remove',)):
        fx.run('--session', 'Acme-Dev2', *mode)
    need(fx.snapshot() == before, 'status/remove without --apply changed the tree')


@case
def create_builds_the_workspace(fx):
    out = created(fx)
    need('trust' in out.lower() and fx.cfg in out, 'result must carry the trust line and config dir')
    for r in REPOS:
        main, d = os.path.join(fx.projects, r), fx.ws('Acme-Dev2', r)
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
    row = '| projects/Acme-Dev2/ | Session workspace (acme-api, acme-web) | per clone |'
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
    os.unlink(fx.ws('Acme-Dev2', 'acme-web', '.env.local'))
    created(fx)
    need(os.path.isfile(fx.ws('Acme-Dev2', 'acme-web', '.env.local')), 'missing .env.local not restored')


@case
def status_reports_each_repo(fx):
    created(fx)
    code, out, err = fx.run('--session', 'Acme-Dev2', '--status')
    need(code == 0, 'status exit %s' % code)
    for r in REPOS:
        line = next((l for l in out.split('\n') if l.startswith(r + ':')), '')
        for piece in ('branch main', 'clean', 'ahead 0 behind 0', 'hook ok', 'identity ok', 'symlink ok'):
            need(piece in line, '%s: %r missing in %r' % (r, piece, line))
        need('legacy' not in line, 'a clean workspace has no legacy link: %r' % line)
    need('memory: %s · 1 file(s)' % fx.memory_dir(fx.proj) in out, 'root memory line: %s' % out)
    open(fx.ws('Acme-Dev2', 'acme-api', 'x.txt'), 'w').write('x')
    need('dirty' in fx.run('--session', 'Acme-Dev2', '--status')[1], 'dirty not reported')


@case
def remove_guards_then_removes(fx):
    created(fx)
    api = fx.ws('Acme-Dev2', 'acme-api')
    stray = os.path.join(api, 'x.txt')
    open(stray, 'w').write('x')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 1 and 'refused' in out and 'uncommitted' in out and os.path.isdir(api), 'dirty must refuse: %s' % out)
    sh(api, 'git', 'add', 'x.txt')
    sh(api, 'git', 'commit', '-q', '-m', 'local')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 1 and 'unpushed' in out and os.path.isdir(api), 'unpushed must refuse: %s' % out)
    sh(api, 'git', 'push', '-q')
    sh(api, 'git', 'checkout', '-q', '-b', 'feature')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 1 and 'no upstream' in out and os.path.isdir(api), 'no upstream must refuse: %s' % out)
    sh(api, 'git', 'checkout', '-q', 'main')
    sh(api, 'git', 'branch', '-q', '-D', 'feature')
    os.makedirs(os.path.join(fx.ws('Acme-Dev2'), 'notes'))
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 1 and 'not created' in out, 'foreign content must refuse: %s' % out)
    os.rmdir(os.path.join(fx.ws('Acme-Dev2'), 'notes'))
    os.makedirs(os.path.join(api, 'node_modules'))
    open(os.path.join(api, 'node_modules', 'a.js'), 'w').write('1')
    open(os.path.join(api, '.git', 'info', 'exclude'), 'a').write('node_modules\n')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove')
    need(code == 0 and 'refused' not in out and 'node_modules' in out and os.path.isdir(api), 'ignored content must be listed, not refuse: %s' % out)
    shutil.rmtree(os.path.join(api, 'node_modules'))
    before = fx.snapshot()
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove')
    need(code == 0 and 'plan only' in out and fx.snapshot() == before, 'remove without --apply must change nothing')
    code, out, err = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('Acme-Dev2')), 'remove failed: %s %s' % (out, err))
    need(os.path.isdir(os.path.join(fx.projects, 'acme-api')) and os.path.isdir(os.path.join(fx.projects, 'acme-web', '.git')), 'main clones touched')
    need('projects/Acme-Dev2/' not in open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read(), 'README row left')
    remote = os.path.join(fx.tmp, 'remotes', 'brain.git')
    need('projects/Acme-Dev2/' not in sh(remote, 'git', 'show', 'HEAD:README.md'), 'row removal not pushed')


@case
def main_session_creates_nothing_and_a_dash_repos_cell_means_every_repo(fx):
    before = fx.snapshot()
    code, out, _ = fx.run('--session', 'Acme-Dev1', '--create', '--apply')
    need(code == 0 and 'main clones' in out, 'main session: %s' % out)
    code, out, _ = fx.run('--session', 'Acme-Dev3', '--create')
    need(code == 0 and '2 repo(s)' in out and 'plan only' in out, 'Repos — must mean every repo: %s' % out)
    need(fx.snapshot() == before, 'nothing may be created')


@case
def unknown_and_implicit_sessions_fail(fx):
    code, out, _ = fx.run('--session', 'Acme-Nope', '--create')
    need(code == 1 and 'unknown session' in out, 'unknown session: %s' % out)
    code, _, _ = fx.run('--session', 'Acme-Dev2')
    need(code == 64, 'missing mode must be a usage error')


@case
def implicit_plan_fails(fx):
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create')
    need(code == 1 and 'implicit' in out, 'implicit plan: %s' % out)


@case
def missing_hook_refuses_before_creating(fx):
    before = fx.snapshot()
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(code == 1 and 'pre-push' in out and fx.snapshot() == before, 'missing hook: %s' % out)


@case
def dry_run_prints_the_full_plan_and_marks_a_missing_hook(fx):
    before = fx.snapshot()
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create')
    need(code == 1 and 'would clone' in out and 'plan only' in out and 'Trust:' in out, 'plan must appear: %s' % out)
    need(out.count('would refuse') == len(REPOS) and out.count('no pre-push hook') == len(REPOS), 'each problem once: %s' % out)
    need(out.rindex('would refuse') < out.index('Trust:'), 'order: %s' % out)
    need(fx.snapshot() == before, 'a dry run changed the tree')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(code == 1 and out.count('no pre-push hook') == len(REPOS) and 'would clone' not in out, 'apply refuses once each: %s' % out)


@case
def memory_link_degrades_with_a_warning(fx):
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(code == 0 and 'warning: memory link left out' in out, 'missing projects dir must warn: %s' % out)
    data = json.load(open(fx.ws('Acme-Dev2', 'acme-api', '.claude', 'settings.local.json')))
    need('autoMemoryDirectory' not in data and data['env']['TOKEN'] == SECRET, 'no key expected, content kept')
    need(root_key(fx) is None and not os.path.exists(root_settings(fx)), 'no key at the root either')
    for piece in (fx.cfg, '--memory-from', 'CLAUDE_CONFIG_DIR', os.path.join(fx.cfg, 'projects')):
        need(piece in out, 'warning must carry %r: %s' % (piece, out))
    need('memory: not set' in fx.run('--session', 'Acme-Dev2', '--status')[1], 'status must say not set')


@case
def invalid_settings_json_warns_without_echo(fx):
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(code == 0 and 'not valid JSON' in out, 'invalid JSON must warn: %s' % out)
    need(open(fx.ws('Acme-Dev2', 'acme-api', '.claude', 'settings.local.json')).read() == '{ %s,' % SECRET, 'file must be copied untouched')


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
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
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
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply', '--memory-from', other_proj)
    need(code == 0 and root_key(fx) == other and first + ' -> ' + other in out, 'replace with old -> new: %s' % out)
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(code == 0 and root_key(fx) == other and 'memory link kept' in out and 'kept memory folder' not in out, 'sticky key: %s' % out)
    os.unlink(os.path.join(other, 'MEMORY.md'))
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(root_key(fx) == other and 'warning: the kept memory folder %s is missing or empty' % other in out, 'a kept key with an empty folder must warn: %s' % out)
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply', '--memory-from', fx.proj)
    need(root_key(fx) == first and 'already set' not in out, 'back to the project: %s' % out)
    need('already set' in fx.run('--session', 'Acme-Dev2', '--create', '--apply', '--memory-from', fx.proj)[1], 'equal key: already set')


@case
def repair_fixes_an_old_workspace_once(fx):
    make_old(fx)
    before, stats = fx.snapshot(), tree_stats(fx)
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--repair')
    need(code == 0 and out.rstrip().split('\n')[-1] == 'repair: 3 change(s) pending (add --apply)', 'dry run summary: %s' % out)
    need(fx.snapshot() == before, 'repair dry run wrote something')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--repair', '--apply')
    need(code == 0 and out.rstrip().split('\n')[-1] == 'repair: 3 change(s)', 'apply summary: %s' % out)
    for r in REPOS:
        need(json.load(open(clone_settings(fx, r))) == {'env': {'TOKEN': SECRET}}, 'key removed, other key intact in ' + r)
        need('/old/%s/memory' % r in out, 'removed value printed')
    need(root_key(fx) == fx.memory_dir(fx.proj), 'root link written')
    after, stats = fx.snapshot(), tree_stats(fx)
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--repair', '--apply')
    need(code == 0 and out.rstrip().split('\n')[-1] == 'repair: nothing to change', 'second run: %s' % out)
    need(fx.snapshot() == after and tree_stats(fx) == stats, 'second repair changed a byte or an mtime')
    need('Trust:' in out and fx.ws('Acme-Dev2') in out, 'trust line with the real path: %s' % out)


@case
def repair_without_a_workspace_exits_1_and_skips_missing_clones(fx):
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--repair', '--apply')
    need(code == 1 and 'run --create' in out and not os.path.exists(fx.ws('Acme-Dev2')), 'missing workspace: %s' % out)
    make_old(fx)
    shutil.rmtree(fx.ws('Acme-Dev2', 'acme-web'))
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--repair', '--apply')
    need(code == 0 and 'warning' in out and 'acme-web' in out and not os.path.exists(fx.ws('Acme-Dev2', 'acme-web')), 'skip: %s' % out)
    need('autoMemoryDirectory' not in open(clone_settings(fx, 'acme-api')).read(), 'the present clone is repaired')


@case
def status_flags_a_legacy_link_and_remove_allows_the_root_claude(fx):
    make_old(fx)
    out = fx.run('--session', 'Acme-Dev2', '--status')[1]
    need(out.count('legacy memory link (run --repair)') == len(REPOS) and 'memory: not set' in out, 'legacy status: %s' % out)
    fx.run('--session', 'Acme-Dev2', '--repair', '--apply')
    need('legacy' not in fx.run('--session', 'Acme-Dev2', '--status')[1], 'legacy flag must clear')
    need(os.path.isdir(fx.ws('Acme-Dev2', '.claude')), 'root .claude expected')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove')
    need(code == 0 and '.claude' in out and 'refused' not in out, 'dry remove lists .claude: %s' % out)
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('Acme-Dev2')), 'remove with root .claude: %s' % out)
    created(fx)
    open(fx.ws('Acme-Dev2', 'stray.txt'), 'w').write('x')
    need('refused: stray.txt' in fx.run('--session', 'Acme-Dev2', '--remove', '--apply')[1], 'other entries still refuse')


@case
def remove_refuses_a_root_claude_that_holds_more_than_the_memory_link(fx):
    created(fx)
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove')
    need(code == 0 and '.claude/settings.local.json' in out and 'refused' not in out, 'settings only: listed, not refused: %s' % out)
    open(fx.ws('Acme-Dev2', '.claude', 'notes.md'), 'w').write('keep me')
    for flag in ((), ('--apply',)):
        code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', *flag)
        need(code == 1 and 'refused: .claude/notes.md: not created by session-workspace' in out, 'extra entry must refuse: %s' % out)
    need(os.path.isfile(fx.ws('Acme-Dev2', '.claude', 'notes.md')), 'nothing may be deleted')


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
    os.makedirs(fx.ws('Acme-Dev2', '.claude'))
    os.symlink(outside, root_settings(fx))
    os.unlink(clone_settings(fx, 'acme-api'))
    os.symlink(outside, clone_settings(fx, 'acme-api'))
    os.unlink(clone_settings(fx, 'acme-web'))
    os.symlink(ghost, clone_settings(fx, 'acme-web'))
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--repair', '--apply')
    need(open(outside).read() == '{"keep": 1}\n', 'symlink target changed: %s' % out)
    need(not os.path.lexists(ghost) and 'warning' in out and 'symlink' in out, 'dangling target created or no warning: %s' % out)
    os.unlink(root_settings(fx))
    os.symlink(ghost, root_settings(fx))
    fx.run('--session', 'Acme-Dev2', '--repair', '--apply')
    need(not os.path.lexists(ghost), 'dangling root symlink was written through')


@case
def a_read_only_settings_file_warns_and_repair_carries_on(fx):
    if hasattr(os, 'geteuid') and os.geteuid() == 0:
        return
    make_old(fx)
    os.makedirs(fx.ws('Acme-Dev2', '.claude'))
    json.dump({'other': 1}, open(root_settings(fx), 'w'))
    os.chmod(root_settings(fx), 0o444)
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--repair', '--apply')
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
    env_path = fx.ws('Acme-Dev2', 'acme-web', '.env.local')
    os.unlink(env_path)
    os.symlink(ghost_env, env_path)
    fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(not os.path.lexists(ghost) and not os.path.lexists(ghost_env), 'copy was written through a dangling link')
    need(os.path.islink(clone_settings(fx, 'acme-api')) and os.path.islink(env_path), 'the links must stay links')


@case
def a_settings_directory_in_the_root_claude_is_refused_and_an_empty_one_is_worded(fx):
    created(fx)
    os.unlink(root_settings(fx))
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove')
    need(code == 0 and '.claude/ (empty) goes with the folder' in out and 'memory link' not in out, 'empty wording: %s' % out)
    os.mkdir(root_settings(fx))
    for flag in ((), ('--apply',)):
        code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', *flag)
        need(code == 1 and 'refused: .claude/settings.local.json: not created by session-workspace' in out, 'directory must refuse: %s' % out)
    need(os.path.isdir(root_settings(fx)), 'nothing may be deleted')


@case
def remove_lists_ignored_content_and_removes(fx):
    created(fx)
    api = fx.ws('Acme-Dev2', 'acme-api')
    os.makedirs(os.path.join(api, 'node_modules'))
    open(os.path.join(api, 'node_modules', 'a.js'), 'w').write('1')
    open(os.path.join(api, '.git', 'info', 'exclude'), 'a').write('node_modules\n')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove')
    need(code == 0 and 'acme-api' in out and 'node_modules' in out and 'refused' not in out, 'plan must list it: %s' % out)
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 0 and 'node_modules' in out and not os.path.exists(fx.ws('Acme-Dev2')), 'apply must list and remove: %s' % out)
    open(os.path.join(fx.projects, 'acme-api', 'x.txt'), 'w').write('x')


@case
def path_cell_is_refused_and_nothing_written(fx):
    for n, cell in enumerate(('../acme-web', '.', '..', 'sub/acme-web', '/tmp/acme-web')):
        d = os.path.join(fx.tmp, 'p%d' % n)
        os.makedirs(d)
        f = Fx(fx.script, d, sessions=[('Acme-Dev2', 'Q', 'acme-api, ' + cell, 'own', 'acme-quoter')] + SESSIONS[1:])
        before = f.snapshot()
        code, out, _ = f.run('--session', 'Acme-Dev2', '--create', '--apply')
        need(code == 1 and 'bare folder name' in out and 'session-plan' not in out, 'cell %r: %s' % (cell, out))
        need(f.snapshot() == before, 'nothing may be written for %r' % cell)
        need(not os.path.exists(f.ws('Acme-Dev2')), 'workspace created for %r' % cell)


@case
def spanish_readme_header_gets_a_spanish_row(fx):
    created(fx)
    text = open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read()
    need('| projects/Acme-Dev2/ | Workspace de sesión (acme-api, acme-web) | por clone |' in text, 'row: %s' % text)
    need(sh(fx.brain, 'git', 'log', '-1', '--format=%s').startswith('docs: workspace row'), 'no commit')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 0 and 'projects/Acme-Dev2/' not in open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read(), 'row not removed: %s' % out)


@case
def english_readme_header_gets_an_english_row(fx):
    created(fx)
    text = open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read()
    need('| projects/Acme-Dev2/ | Session workspace (acme-api, acme-web) | per clone |' in text, 'row: %s' % text)


@case
def status_hook_missing_when_hookspath_holds_no_pre_push(fx):
    created(fx)
    api = fx.ws('Acme-Dev2', 'acme-api')
    os.makedirs(os.path.join(api, 'emptyhooks'))
    sh(api, 'git', 'config', '--local', 'core.hooksPath', 'emptyhooks')
    os.remove(os.path.join(api, '.git', 'hooks', 'pre-push'))
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--status')
    need('acme-api' in out and 'hook missing' in out.split('acme-web')[0], 'hooksPath without pre-push must say missing: %s' % out)


@case
def remove_refuses_work_that_is_on_no_remote(fx):
    created(fx)
    api = fx.ws('Acme-Dev2', 'acme-api')
    sh(api, 'git', 'checkout', '-q', '--detach')
    sh(api, 'git', 'commit', '-q', '--allow-empty', '-m', 'w')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 1 and '1 commits are on no remote' in out and os.path.isdir(api), 'detached commit must refuse: %s' % out)
    sh(api, 'git', 'checkout', '-q', 'main')
    sh(api, 'git', 'reflog', 'expire', '--expire=now', '--all')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove')
    need(code == 0 and 'refused' not in out, 'everything pushed must not refuse: %s' % out)
    open(os.path.join(api, 'README.md'), 'a').write('more\n')
    sh(api, 'git', 'stash', '-q', '-u')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 1 and 'acme-api: 1 stashes' in out and 'on no remote' not in out and os.path.isdir(api), 'stash must refuse: %s' % out)
    sh(api, 'git', 'stash', 'drop', '-q')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('Acme-Dev2')), 'pushed control must remove: %s' % out)


@case
def uncommitted_refusal_shows_the_full_path(fx):
    created(fx)
    api = fx.ws('Acme-Dev2', 'acme-api')
    os.makedirs(os.path.join(api, 'pkg', 'sub'))
    f = os.path.join(api, 'pkg', 'sub', 'a.txt')
    open(f, 'w').write('1\n')
    sh(api, 'git', 'add', 'pkg')
    sh(api, 'git', 'commit', '-q', '-m', 'sub')
    sh(api, 'git', 'push', '-q')
    open(f, 'a').write('2\n')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove')
    need(code == 1 and 'uncommitted change: pkg/sub/a.txt' in out, 'first entry must keep its full path: %s' % out)


@case
def hook_must_be_the_one_git_runs_and_executable(fx):
    created(fx)
    api = fx.ws('Acme-Dev2', 'acme-api')
    hook = os.path.join(api, '.git', 'hooks', 'pre-push')
    os.makedirs(os.path.join(api, 'emptyhooks'))
    sh(api, 'git', 'config', '--local', 'core.hooksPath', 'emptyhooks')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--status')
    need('hook missing' in out.split('acme-web')[0], 'hooksPath must hide .git/hooks: %s' % out)
    sh(api, 'git', 'config', '--local', '--unset', 'core.hooksPath')
    os.chmod(hook, 0o644)
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--status')
    need('hook missing' in out.split('acme-web')[0], 'non-executable hook must say missing: %s' % out)
    main_hook = os.path.join(fx.projects, 'acme-web', '.git', 'hooks', 'pre-push')
    shutil.rmtree(fx.ws('Acme-Dev2'))
    os.chmod(main_hook, 0o644)
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(code == 1 and 'no pre-push hook' in out and not os.path.exists(fx.ws('Acme-Dev2')), 'non-executable main hook: %s' % out)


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
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--status')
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
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    dest = fx.ws('Acme-Dev2', 'acme-api')
    need(code == 1 and 'error: %s: the clone is unprotected' % dest in out, 'create must exit 1 naming the clone: %s' % out)
    need(os.path.isdir(fx.ws('Acme-Dev2', 'acme-web', '.git')), 'every repo must still be processed')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--status')
    need('hook missing' in out.split('acme-web')[0], 'status must say hook missing: %s' % out)
    os.makedirs(os.path.join(dest, '.husky', '_'))
    shutil.copy(os.path.join(hk, 'pre-push'), os.path.join(dest, '.husky', '_', 'pre-push'))
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(code == 0 and 'unprotected' not in out, 'second create must exit 0 once the folder is there: %s' % out)


@case
def tilde_hookspath_is_a_hook_git_runs(fx):
    os.makedirs(os.path.join(fx.home, 'hk'))
    hook = os.path.join(fx.home, 'hk', 'pre-push')
    open(hook, 'w').write('#!/bin/sh\nexit 0\n')
    os.chmod(hook, 0o755)
    sh(os.path.join(fx.projects, 'acme-api'), 'git', 'config', '--local', 'core.hooksPath', '~/hk')
    out = created(fx)
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--status')
    need(code == 0 and 'hook missing' not in out, 'tilde hooksPath must count: %s' % out)


@case
def remote_tag_on_an_off_branch_commit_does_not_refuse_remove(fx):
    created(fx)
    api = fx.ws('Acme-Dev2', 'acme-api')
    sh(api, 'git', 'checkout', '-q', '--detach')
    sh(api, 'git', 'commit', '-q', '--allow-empty', '-m', 'tagged')
    sh(api, 'git', 'tag', 'v1')
    sh(api, 'git', 'push', '-q', 'origin', 'v1')
    sh(api, 'git', 'checkout', '-q', 'main')
    sh(api, 'git', 'reflog', 'expire', '--expire=now', '--all')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 0 and 'refused' not in out and not os.path.exists(fx.ws('Acme-Dev2')), 'a remote tag must not refuse: %s' % out)


@case
def copied_settings_are_ignored_without_a_memory_link(fx):
    out = created(fx)
    need('memory link left out' in out, 'memory link must be left out: %s' % out)
    api = fx.ws('Acme-Dev2', 'acme-api')
    need(os.path.isfile(os.path.join(api, '.claude', 'settings.local.json')), 'settings must be copied')
    need(sh(api, 'git', 'status', '--porcelain') == '', 'settings must not show as untracked')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('Acme-Dev2')), 'remove must not refuse on .claude/: %s' % out)


@case
def identity_from_an_include_that_misses_the_clone_is_an_error(fx):
    main = os.path.join(fx.projects, 'acme-api')
    for k in ('user.name', 'user.email'):
        sh(main, 'git', 'config', '--local', '--unset', k)
    inc = os.path.join(fx.tmp, 'identity.inc')
    open(inc, 'w').write('[user]\n\tname = Acme Dev\n\temail = dev@acme.example\n')
    fx.gconfig = os.path.join(fx.tmp, 'gitconfig')
    open(fx.gconfig, 'w').write('[includeIf "gitdir:%s/"]\n\tpath = %s\n' % (main, inc))
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    dest = fx.ws('Acme-Dev2', 'acme-api')
    need(code == 1 and 'error: %s: its identity differs' % dest in out, 'create must exit 1: %s' % out)
    need(os.path.isdir(fx.ws('Acme-Dev2', 'acme-web', '.git')), 'every repo must still be processed')
    sh(dest, 'git', 'config', '--local', 'user.name', 'Acme Dev')
    sh(dest, 'git', 'config', '--local', 'user.email', 'dev@acme.example')
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(code == 0 and 'identity differs' not in out, 'second create must exit 0: %s' % out)


@case
def create_dest_that_is_a_file_is_reported(fx):
    os.makedirs(fx.ws('Acme-Dev2'))
    open(fx.ws('Acme-Dev2', 'acme-api'), 'w').write('x')
    code, out, err = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(code == 1 and 'exists and is not a clone' in out and 'Traceback' not in err, 'file dest: %s %s' % (out, err))
    need(os.path.isfile(fx.ws('Acme-Dev2', 'acme-api')) and not os.path.exists(fx.ws('Acme-Dev2', 'acme-web')), 'nothing may be written')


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


ENV_ROWS = [('Acme-Dev1', 1, 0, 0, 'acme'), ('Acme-Dev2', 2, 100, 1000, 'acme-dev2'), ('Acme-Dev3', 3, 200, 2000, 'acme-dev3')]


@case
def create_writes_the_session_env(fx):
    created(fx)
    env = open(fx.ws('Acme-Dev2', '.session-env'), encoding='utf-8').read().split('\n')
    for kv in ('SESSION_NAME=Acme-Dev2', 'SESSION_DEV=2', 'SESSION_DEV_SHIFT=100', 'SESSION_STACK_SHIFT=1000',
               'SESSION_PROJECT_ID=acme-dev2', 'SESSION_PREVIEW=acme-quoter'):
        need(kv in env, '%s missing in .session-env: %s' % (kv, env))
    doc = open(fx.ws('Acme-Dev2', 'SESSION-ENV.md'), encoding='utf-8').read()
    need('. ../.session-env' in doc and 'acme-dev2' in doc and 'never starts containers' in doc, 'SESSION-ENV.md: %s' % doc)
    for form in ('$((<base port> + SESSION_DEV_SHIFT))', '$((<base port> + SESSION_STACK_SHIFT))', '${SESSION_PROJECT_ID}'):
        need(form in doc, 'standard form %s missing in SESSION-ENV.md' % form)
    for r in REPOS:
        need(sh(fx.ws('Acme-Dev2', r), 'git', 'status', '--porcelain') == '', 'a versioned tree changed in ' + r)
    code, out, _ = fx.run('--session', 'Acme-Dev2', '--status')
    need(code == 0 and 'env: .session-env ok · dev 2 · dev shift 100 · stack shift 1000 · project acme-dev2' in out, 'status: %s' % out)
    before = fx.snapshot()
    created(fx)
    need(fx.snapshot() == before, 'second create rewrote the env files')
    with open(fx.ws('Acme-Dev2', '.session-env'), 'a', encoding='utf-8') as fh:
        fh.write('SESSION_DEV=9\n')
    need('differs from the plan' in fx.run('--session', 'Acme-Dev2', '--status')[1], 'a changed env file must be reported')
    created(fx)
    need(fx.snapshot() == before, 'create must restore the env file')
    code, out, err = fx.run('--session', 'Acme-Dev2', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('Acme-Dev2')), 'remove with env files: %s %s' % (out, err))


# a backtick form: the cell parser drops the backticks of a pure `id` cell (markdown code span), so the injected one keeps a `;`
BAD_ENV_VALUES = ('x; touch pwned', '$(id)', 'x;`id`', 'a b', 'x\nid', '-rf', '.hidden', "a'b", 'a&b')


@case
def unsafe_project_id_or_preview_refuses_and_writes_no_env(fx):
    ex = os.path.join(fx.brain, 'execute.md')
    orig = open(ex, encoding='utf-8').read()
    table_row = '| Acme-Dev2 | 2 | 100 | 1000 | acme-dev2 |'
    need(table_row in orig, 'fixture env row not found')
    pwned = os.path.join(fx.ws('Acme-Dev2'), 'pwned')
    for col, good in (('project_id', 'acme-dev2'), ('preview', 'acme-quoter')):
        for bad in BAD_ENV_VALUES:
            if '\n' in bad:
                continue  # a table cell cannot hold a newline; the regex refuses it (\Z) and the plan parser never yields one
            text = orig.replace(table_row, table_row.replace(good, bad)) if col == 'project_id' \
                else orig.replace('| acme-quoter |', '| %s |' % bad, 1)
            need(text != orig, 'could not inject %r into %s' % (bad, col))
            with open(ex, 'w', encoding='utf-8') as fh:
                fh.write(text)
            sh(fx.brain, 'git', 'commit', '-q', '-am', 'bad value')
            code, out, err = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
            need(code != 0 and 'not a plain identifier' in out + err,
                 '%s=%r: exit %s, output %r' % (col, bad, code, out + err))
            need(not os.path.exists(fx.ws('Acme-Dev2', '.session-env')) and not os.path.exists(pwned),
                 '%s=%r left a .session-env or ran the value' % (col, bad))
    with open(ex, 'w', encoding='utf-8') as fh:
        fh.write(orig)
    sh(fx.brain, 'git', 'commit', '-q', '-am', 'good value')
    for good in ('acme.dev_2-x', 'A1'):
        with open(ex, 'w', encoding='utf-8') as fh:
            fh.write(orig.replace('| acme-dev2 |', '| %s |' % good, 1))
        sh(fx.brain, 'git', 'commit', '-q', '-am', 'plain value')
        created(fx)
        need(('SESSION_PROJECT_ID=%s' % good) in open(fx.ws('Acme-Dev2', '.session-env'), encoding='utf-8').read().split('\n'),
             'plain value %s not written' % good)
        fx.run('--session', 'Acme-Dev2', '--remove', '--apply')


@case
def no_env_row_warns_and_writes_no_file(fx):
    out = created(fx)
    need('no environment row' in out and not os.path.exists(fx.ws('Acme-Dev2', '.session-env'))
         and not os.path.exists(fx.ws('Acme-Dev2', 'SESSION-ENV.md')), 'no row: %s' % out)
    need('env: no environment row' in fx.run('--session', 'Acme-Dev2', '--status')[1], 'status must say no row')


@case
def create_clones_every_project_repo_by_default(fx):
    created(fx)
    for r in REPOS:
        need(os.path.isfile(fx.ws('Acme-Dev2', r, 'app.txt')), r + ' not cloned for a session with Repos all')


PLANNER = ('Acme-Planner', 'Planning', '—', 'planner', '—')
PSESSIONS = SESSIONS + [PLANNER]
PCFG = {'sessions': PSESSIONS, 'brain_hook': True}


def pcreated(fx, *extra):
    code, out, err = fx.run('--session', 'Acme-Planner', '--create', '--apply', *extra)
    need(code == 0, 'planner create exit %s: %s %s' % (code, out, err))
    return out


def pbrain(fx):
    return fx.ws('Acme-Planner', 'ai')


def pbrain_path(fx):
    return os.path.join(fx.ws('Acme-Planner'), os.path.basename(fx.brain))


def push_from(path, name, text):
    with open(os.path.join(path, name), 'w') as fh:
        fh.write(text)
    sh(path, 'git', 'add', '-A')
    sh(path, 'git', 'commit', '-q', '-m', 'add ' + name)
    sh(path, 'git', 'push', '-q')


@case
def planner_dry_run_prints_the_plan_and_writes_nothing(fx):
    before = fx.snapshot()
    code, out, err = fx.run('--session', 'Acme-Planner', '--create')
    need(code == 0 and 'would clone' in out and 'plan only' in out and 'ai-brain clone' in out, 'planner dry run: %s %s' % (out, err))
    need('.env' not in out.replace('.env* files', '').replace('drop any', ''), 'a planner plan must not mention .env files: %s' % out)
    need(fx.snapshot() == before and not os.path.exists(fx.ws('Acme-Planner')), 'dry run wrote something')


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
        d = fx.ws('Acme-Planner', r)
        need(os.path.isfile(os.path.join(d, 'app.txt')) and os.access(os.path.join(d, '.git', 'hooks', 'pre-push'), os.X_OK), r)
        lnk = os.path.join(d, 'ai-brain')
        need(os.path.realpath(lnk) == os.path.realpath(b), 'ai-brain must resolve to the planner brain clone: %s' % os.readlink(lnk))
        need(not os.path.lexists(os.path.join(d, '.env.local')), 'a planner gets no .env files')
        need(os.path.isfile(os.path.join(d, '.claude', 'settings.local.json')), 'settings copied')
    need(not os.path.lexists(fx.ws('Acme-Planner', '.session-env')) and not os.path.lexists(fx.ws('Acme-Planner', 'SESSION-ENV.md')), 'no env files')
    key = json.load(open(fx.ws('Acme-Planner', '.claude', 'settings.local.json'))).get('autoMemoryDirectory')
    need(key == fx.memory_dir(fx.proj), 'memory link: %s' % key)
    need('| projects/Acme-Planner/ |' in sh(os.path.join(fx.tmp, 'remotes', 'brain.git'), 'git', 'show', 'HEAD:README.md'), 'README row committed')
    before = fx.snapshot()
    pcreated(fx)
    need(fx.snapshot() == before, 'second create changed the tree')


@case
def planner_create_refuses_without_a_brain_remote_or_hook(fx):
    sh(fx.brain, 'git', 'remote', 'remove', 'origin')
    code, out, err = fx.run('--session', 'Acme-Planner', '--create', '--apply')
    need(code == 1 and 'no remote origin' in out and not os.path.exists(fx.ws('Acme-Planner')), 'no remote: %s %s' % (out, err))


@case
def planner_create_refuses_until_the_planner_row_is_pushed(fx):
    ex = os.path.join(fx.brain, 'execute.md')
    row = [l for l in open(ex, encoding='utf-8').read().split('\n') if l.startswith('| Acme-Planner |')][0]
    text = open(ex, encoding='utf-8').read()
    open(ex, 'w', encoding='utf-8').write(text.replace(row + '\n', ''))
    sh(fx.brain, 'git', 'commit', '-q', '-am', 'drop the planner row')
    sh(fx.brain, 'git', 'push', '-q')
    open(ex, 'w', encoding='utf-8').write(text)  # the row is back in the working tree, not committed
    code, out, err = fx.run('--session', 'Acme-Planner', '--create')
    need(code == 1 and 'would refuse' in out and 'planner row' in out and 'brain-lock' in out and '--push' in out, 'dry run: %s %s %s' % (code, out, err))
    sh(fx.brain, 'git', 'commit', '-q', '-am', 'planner row')
    code, out, err = fx.run('--session', 'Acme-Planner', '--create', '--apply')
    need(code == 1 and 'planner row' in out and not os.path.exists(fx.ws('Acme-Planner')), 'committed but not pushed still refuses: %s %s' % (out, err))
    sh(fx.brain, 'git', 'push', '-q')
    code, out, err = fx.run('--session', 'Acme-Planner', '--create', '--apply')
    need(code == 0 and os.path.isdir(fx.ws('Acme-Planner')), 'created once the row is upstream: %s %s' % (out, err))


@case
def planner_create_refuses_a_brain_without_pre_push(fx):
    os.unlink(os.path.join(fx.brain, '.git', 'hooks', 'pre-push'))
    code, out, err = fx.run('--session', 'Acme-Planner', '--create', '--apply')
    need(code == 1 and 'no pre-push' in out and not os.path.exists(fx.ws('Acme-Planner')), 'no hook: %s %s' % (out, err))


@case
def planner_refresh_pulls_clean_skips_dirty_and_other_branch_and_syncs_the_brain(fx):
    pcreated(fx)
    for r in REPOS:  # a new upstream commit for each repo, through the main clone
        push_from(os.path.join(fx.projects, r), 'new.txt', 'n\n')
    push_from(fx.brain, 'extra.md', 'x\n')
    with open(fx.ws('Acme-Planner', 'acme-web', 'app.txt'), 'a') as fh:
        fh.write('local edit\n')
    code, out, err = fx.run('--session', 'Acme-Planner', '--refresh')
    need(code == 0, 'refresh exit %s: %s %s' % (code, out, err))
    need(os.path.isfile(fx.ws('Acme-Planner', 'acme-api', 'new.txt')) and 'acme-api: pulled 1 commit(s)' in out, 'clean pulled: %s' % out)
    need(not os.path.exists(fx.ws('Acme-Planner', 'acme-web', 'new.txt')) and 'acme-web: skipped: dirty' in out, 'dirty skipped: %s' % out)
    need(os.path.isfile(os.path.join(pbrain_path(fx), 'extra.md')) and 'ai-brain clone: synced' in out, 'brain synced: %s' % out)
    sh(fx.ws('Acme-Planner', 'acme-api'), 'git', 'checkout', '-q', '-b', 'feature')
    push_from(os.path.join(fx.projects, 'acme-api'), 'more.txt', 'm\n')
    out = fx.run('--session', 'Acme-Planner', '--refresh')[1]
    need('acme-api: skipped: on branch feature' in out, 'other branch skipped: %s' % out)
    need(not os.path.exists(fx.ws('Acme-Planner', 'acme-api', 'more.txt')), 'a skipped repo must not move')


@case
def refresh_is_refused_for_a_dev_and_a_missing_workspace_or_planner_errors(fx):
    code, out, err = fx.run('--session', 'Acme-Dev2', '--refresh')
    need(code == 1 and 'REBASE' in out, 'dev refresh: %s %s' % (code, out))
    code, out, err = fx.run('--session', 'Acme-Planner', '--refresh')
    need(code == 1 and 'does not exist' in out, 'missing workspace: %s' % out)


@case
def no_planner_declared_is_an_error(fx):
    code, out, err = fx.run('--session', 'Acme-Planner', '--create')
    need(code == 1 and 'no planner declared' in out, 'no planner: %s %s' % (code, out))


@case
def planner_status_lists_the_brain_clone(fx):
    pcreated(fx)
    code, out, err = fx.run('--session', 'Acme-Planner', '--status')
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
    code, out, err = fx.run('--session', 'Acme-Planner', '--remove', '--apply')
    need(code == 1 and 'ai-brain clone' in out and 'refused' in out and os.path.isdir(b), 'unpushed brain commit refused: %s' % out)
    sh(b, 'git', 'pull', '-q', '--rebase')
    sh(b, 'git', 'push', '-q')
    code, out, err = fx.run('--session', 'Acme-Planner', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('Acme-Planner')), 'remove: %s %s' % (out, err))
    need('| projects/Acme-Planner/ |' not in open(os.path.join(fx.brain, 'README.md'), encoding='utf-8').read(), 'row dropped')


@case
def planner_repair_fixes_a_broken_symlink_and_the_brain_identity(fx):
    pcreated(fx)
    lnk = fx.ws('Acme-Planner', 'acme-api', 'ai-brain')
    os.unlink(lnk)
    os.symlink('../../../nowhere', lnk)
    sh(pbrain_path(fx), 'git', 'config', '--unset', 'user.email')
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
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
        data = json.load(open(fx.ws('Acme-Planner', r, '.claude', 'settings.local.json')))
        need('env' not in data, 'a planner never runs the stack: its settings carry no env block (%s)' % data)
    need(json.load(open(os.path.join(fx.projects, 'acme-api', '.claude', 'settings.local.json')))['env']['TOKEN'] == SECRET, 'the main clone keeps its own')
    code, out, err = fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    need(json.load(open(fx.ws('Acme-Dev2', 'acme-api', '.claude', 'settings.local.json')))['env']['TOKEN'] == SECRET, 'a dev keeps the env block')


@case
def planner_create_and_repair_store_the_roots_in_the_brain_clone(fx):
    code, out, err = fx.run('--session', 'Acme-Planner', '--create')
    need(code == 0 and 'adcm.root' in out and not os.path.exists(fx.ws('Acme-Planner')), 'the dry run names the keys and writes nothing: %s' % out)
    pcreated(fx)
    b = pbrain_path(fx)
    need(stored(b, 'adcm.root') == fx.projects and stored(b, 'adcm.projectRoot') == fx.proj,
         'absolute root and project root, from the main brain: %s %s' % (stored(b, 'adcm.root'), stored(b, 'adcm.projectRoot')))
    before = fx.snapshot()
    out = pcreated(fx)
    need(fx.snapshot() == before and 'would' not in out, 'second create changes nothing')
    sh(b, 'git', 'config', '--unset', 'adcm.root')
    sh(b, 'git', 'config', 'adcm.projectRoot', '/wrong')
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair')
    need(code == 0 and stored(b, 'adcm.root') is None, 'the repair dry run writes nothing: %s' % out)
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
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
    p = run('status_digest.py', '--session', 'Acme-Planner')
    need('PLANNER [Acme-Planner]' in p.stdout, 'status-digest prints the PLANNER line: %s %s' % (p.stdout, p.stderr))
    out = os.path.join(fx.tmp, 'prompts.html')
    p = subprocess.run([sys.executable, '-B', os.path.join(HERE, 'prompts-regen.py'), 'W1', out, '--brain', b, '--init'],
                       capture_output=True, text=True, env=env)
    need(p.returncode == 0 and os.path.isfile(out), 'prompts-regen --init from the clone: %d %s %s' % (p.returncode, p.stdout, p.stderr))
    sh(b, 'git', 'config', '--unset', 'adcm.root')
    need(run('session_plan.py', '--json').returncode == 1, 'without the key the relative Root line misses from the clone (the bug the key fixes)')


@case
def a_brain_that_is_a_folder_of_its_repo_gets_a_whole_repo_clone(fx):
    code, out, err = fx.run('--session', 'Acme-Planner', '--create')
    need(code == 0 and os.path.join('Acme-Planner', 'ai') in out, 'the dry run plans the repo clone: %s %s' % (out, err))
    pcreated(fx)
    repo = fx.ws('Acme-Planner', 'ai')
    b = os.path.join(repo, 'ai-brain')
    need(os.path.isdir(os.path.join(repo, '.git')) and os.path.isfile(os.path.join(b, 'task.md')) and not os.path.exists(fx.ws('Acme-Planner', 'ai-brain')),
         'a clone of the whole repo, the brain is the folder inside it')
    need(sh(repo, 'git', 'remote', 'get-url', 'origin') == os.path.join(fx.tmp, 'remotes', 'brain.git'), 'origin is the main brain remote')
    need(stored(repo, 'adcm.root') == fx.projects, 'the keys sit in the repo clone')
    for r in REPOS:
        lnk = fx.ws('Acme-Planner', r, 'ai-brain')
        need(os.path.realpath(lnk) == os.path.realpath(b), 'ai-brain resolves to the brain folder inside the clone: %s' % os.readlink(lnk))
    code, out, err = fx.run('--session', 'Acme-Planner', '--status')
    need(code == 0 and 'ai-brain clone: branch main · clean' in out and out.count('symlink ok') == 2, 'status: %s %s' % (out, err))
    push_from(fx.top, 'extra.md', 'x\n')
    code, out, err = fx.run('--session', 'Acme-Planner', '--refresh')
    need(code == 0 and 'ai-brain clone: synced' in out and os.path.isfile(os.path.join(repo, 'extra.md')), 'refresh: %s %s' % (out, err))
    need(fx.run('--session', 'Acme-Planner', '--create', '--apply')[0] == 0, 'second create passes')
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
    need(code == 0, 'repair: %s %s' % (out, err))
    code, out, err = fx.run('--session', 'Acme-Planner', '--remove', '--apply')
    need(code == 0 and not os.path.exists(fx.ws('Acme-Planner')), 'remove: %s %s' % (out, err))


@case
def planner_repair_drops_an_env_key_from_a_clone_and_a_dev_keeps_it(fx):
    pcreated(fx)
    path = fx.ws('Acme-Planner', 'acme-api', '.claude', 'settings.local.json')
    with open(path, 'w') as fh:
        json.dump({'env': {'TOKEN': SECRET}, 'permissions': {'allow': ['x']}}, fh)
    before = fx.snapshot()
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair')
    need(code == 0 and 'remove env' in out and out.rstrip().split('\n')[-1] == 'repair: 1 change(s) pending (add --apply)', 'dry run: %s' % out)
    need(fx.snapshot() == before, 'the dry run wrote something')
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
    data = json.load(open(path))
    need(code == 0 and data == {'permissions': {'allow': ['x']}}, 'env gone, other keys stay: %s %s' % (data, out))
    need(out.rstrip().split('\n')[-1] == 'repair: 1 change(s)', 'apply summary: %s' % out)
    after = fx.snapshot()
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
    need(code == 0 and out.rstrip().split('\n')[-1] == 'repair: nothing to change' and fx.snapshot() == after, 'second run: %s' % out)
    fx.run('--session', 'Acme-Dev2', '--create', '--apply')
    fx.run('--session', 'Acme-Dev2', '--repair', '--apply')
    need(json.load(open(fx.ws('Acme-Dev2', 'acme-api', '.claude', 'settings.local.json')))['env']['TOKEN'] == SECRET, 'a dev keeps env')


@case
def planner_repair_reclones_a_missing_brain_clone_and_refuses_a_foreign_path(fx):
    pcreated(fx)
    b = pbrain_path(fx)
    shutil.rmtree(b)
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair')
    need(code == 0 and 'clone' in out and not os.path.exists(b), 'the dry run announces the clone and writes nothing: %s' % out)
    need('pending' in out.rstrip().split('\n')[-1], 'dry run summary: %s' % out)
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
    need(code == 0 and os.path.isdir(os.path.join(b, '.git')), 'the clone is back: %s %s' % (out, err))
    need(sh(b, 'git', 'config', 'user.email') == 'dev@acme.example' and os.access(os.path.join(b, '.git', 'hooks', 'pre-push'), os.X_OK), 'identity and hook')
    need(stored(b, 'adcm.root') == fx.projects and stored(b, 'adcm.projectRoot') == fx.proj, 'roots stored')
    need(fx.run('--session', 'Acme-Planner', '--repair', '--apply')[1].rstrip().split('\n')[-1] == 'repair: nothing to change', 'second run')
    shutil.rmtree(b)
    os.makedirs(b)
    with open(os.path.join(b, 'mine.txt'), 'w') as fh:
        fh.write('keep\n')
    path = fx.ws('Acme-Planner', 'acme-api', '.claude', 'settings.local.json')
    with open(path, 'w') as fh:
        json.dump({'env': {'TOKEN': SECRET}, 'permissions': {}}, fh)
    before = open(path, 'rb').read()
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
    need(code == 1 and 'exists and is not a clone' in out and os.path.isfile(os.path.join(b, 'mine.txt')), 'a foreign path is never touched: %s' % out)
    need(open(path, 'rb').read() == before, 'the refusal came before any clone was changed: the code clone settings are byte-identical')
    shutil.rmtree(b)
    os.remove(os.path.join(fx.brain, '.git', 'hooks', 'pre-push'))
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
    need(code == 1 and 'the main brain has no pre-push hook' in out and not os.path.exists(b), 'create\'s refusal: %s' % out)


@case
def refresh_asks_the_remote_for_the_default_branch_when_origin_head_is_missing(fx):
    pcreated(fx)
    main = os.path.join(fx.projects, 'acme-api')
    sh(main, 'git', 'push', '-q', 'origin', 'main:trunk')
    sh(fx.tmp, 'git', '--git-dir', os.path.join(fx.tmp, 'remotes', 'acme-api.git'), 'symbolic-ref', 'HEAD', 'refs/heads/trunk')
    cl = fx.ws('Acme-Planner', 'acme-api')
    sh(cl, 'git', 'fetch', '-q', 'origin')
    sh(cl, 'git', 'checkout', '-q', '-b', 'trunk', 'origin/trunk')
    sh(cl, 'git', 'remote', 'set-head', 'origin', '-d')
    with open(os.path.join(main, 'new.txt'), 'w') as fh:
        fh.write('n\n')
    sh(main, 'git', 'add', '-A')
    sh(main, 'git', 'commit', '-q', '-m', 'new')
    sh(main, 'git', 'push', '-q', 'origin', 'HEAD:trunk')
    web = fx.ws('Acme-Planner', 'acme-web')
    sh(web, 'git', 'remote', 'set-url', 'origin', os.path.join(fx.tmp, 'nowhere.git'))
    sh(web, 'git', 'remote', 'set-head', 'origin', '-d')
    code, out, err = fx.run('--session', 'Acme-Planner', '--refresh')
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
    cl = fx.ws('Acme-Planner', 'acme-api')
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
    cl = fx.ws('Acme-Planner', 'acme-api')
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
    path = fx.ws('Acme-Planner', 'acme-api', '.claude', 'settings.local.json')
    with open(path, 'w') as fh:
        json.dump({'env': {'TOKEN': SECRET}}, fh)
    shutil.rmtree(pbrain_path(fx))
    os.remove(os.path.join(fx.brain, '.git', 'hooks', 'pre-push'))
    before = fx.snapshot()
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
    need(code == 1 and 'the main brain has no pre-push hook' in out, 'refusal: %s' % out)
    need('repair:' not in out.split('error:')[-1] and json.load(open(path)) == {'env': {'TOKEN': SECRET}} and fx.snapshot() == before,
         'a refusal changes nothing: %s' % out)


@case
def planner_repair_reports_a_failing_brain_clone_as_one_error_line(fx):
    pcreated(fx)
    shutil.rmtree(pbrain_path(fx))
    folder = fx.ws('Acme-Planner')
    os.chmod(folder, 0o555)
    try:
        code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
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
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
    need(code == 1 and 'its identity differs' in out, 'the mismatch exits 1: %s %s' % (code, out))


@case
def planner_repair_never_writes_through_a_link_into_the_main_clone(fx):
    pcreated(fx)
    main_file = os.path.join(fx.projects, 'acme-api', '.claude', 'settings.local.json')
    with open(main_file, 'w') as fh:
        json.dump({'env': {'TOKEN': SECRET}, 'autoMemoryDirectory': '/x/memory'}, fh)
    want = open(main_file, 'rb').read()
    cl = fx.ws('Acme-Planner', 'acme-api')
    shutil.rmtree(os.path.join(cl, '.claude'))
    os.symlink(os.path.join(fx.projects, 'acme-api', '.claude'), os.path.join(cl, '.claude'))
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
    need(open(main_file, 'rb').read() == want, 'a linked .claude folder: the main file changed')
    need(os.path.join(cl, '.claude') in out and SECRET not in out + err, 'a warning names the path, never a value: %s' % out)
    os.unlink(os.path.join(cl, '.claude'))
    os.makedirs(os.path.join(cl, '.claude'))
    os.link(main_file, os.path.join(cl, '.claude', 'settings.local.json'))
    code, out, err = fx.run('--session', 'Acme-Planner', '--repair', '--apply')
    need(open(main_file, 'rb').read() == want, 'a hard-linked file: the main file changed')
    need(SECRET not in out + err, 'no value in the output')


CONFIG = {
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
    'planner_settings_lose_the_env_block': PCFG, 'planner_create_and_repair_store_the_roots_in_the_brain_clone': PCFG,
    'the_planner_clone_resolves_its_root_with_only_brain': PCFG,
    'a_brain_that_is_a_folder_of_its_repo_gets_a_whole_repo_clone': dict(PCFG, sub_repo=True),
    'create_writes_the_session_env': {'env_rows': ENV_ROWS},
    'unsafe_project_id_or_preview_refuses_and_writes_no_env': {'env_rows': ENV_ROWS},
    'create_clones_every_project_repo_by_default': {'sessions': [('Acme-Dev2', 'Quoter engine', 'all', 'own', 'acme-quoter')]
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
    passed = total = 0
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
    print('%d/%d passed' % (passed, total))
    return 0 if passed == total else 1


if __name__ == '__main__':
    sys.exit(main())
