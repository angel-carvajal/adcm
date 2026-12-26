#!/usr/bin/env python3
"""hotfix-log-selftest - behavioural tests for hotfix_log.py (stdlib only).

Usage: python3 hotfix-log-selftest.py [--script PATH] [--only SUBSTR] [--keep] [--mutation]

One temp container per case (`projects/` with two clones, `ai/ai-brain` as a git repo with a bare remote and a second
clone of it); the script runs as a subprocess with a fake `gh` and `glab` first in PATH. Prints `PASS|FAIL|SKIP <case>`,
then `N/N passed`; exit 1 on any FAIL. --keep leaves the temp containers; --mutation is accepted and skipped.
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TODAY = '2026-12-19'
LOG = 'hotfixes.md'
ID_ENV = {'GIT_AUTHOR_NAME': 'Acme Test', 'GIT_AUTHOR_EMAIL': 'test@example.invalid',
          'GIT_COMMITTER_NAME': 'Acme Test', 'GIT_COMMITTER_EMAIL': 'test@example.invalid'}
ROW_KEYS = ['branch', 'by', 'date', 'finding', 'id', 'mrs', 'note', 'repos', 'state', 'wave']
STATE_KEYS = ['closed', 'discarded', 'in_progress', 'in_review', 'pending', 'planner']
WAVES = [('W1', 'acme-dev1', '—'), ('W2', 'acme-dev2', '—'), ('W3', 'acme-dev1', 'W1')]
DEVS = [('acme-dev1', 'Integration', 'all', 'own', 'acme-dev1'), ('acme-dev2', 'Quoter engine', 'acme-api', 'own', 'acme-dev2')]
PLANNER = ('acme-planner', 'Planning', '—', 'planner', '—')
HOTFIX = ('acme-hotfix', '', 'all', 'hotfix', 'acme-hotfix')
ENV_ROWS = [('acme-dev1', '1', '100', '1000', 'acme-dev1'), ('acme-dev2', '2', '200', '2000', 'acme-dev2')]
HOTFIX_ENV = ('acme-hotfix', '9', '900', '9000', 'acme-hotfix')

FAKE_GLAB = """#!/bin/sh
d=${FORGE_DIR:-/nonexistent}
if [ -f "$d/down" ]; then echo "dial tcp: lookup gitlab.example.invalid: no such host" >&2; exit 1; fi
if [ "$1 $2" = "mr view" ]; then
  s=$(cat "$d/$3" 2>/dev/null) || { echo "404 not found" >&2; exit 1; }
  printf '{"iid":%s,"state":"%s"}\\n' "$3" "$s"
else echo '[]'; fi
"""
FAKE_GH = """#!/bin/sh
d=${FORGE_DIR:-/nonexistent}
if [ -f "$d/down" ]; then echo "dial tcp: lookup api.github.example.invalid: no such host" >&2; exit 1; fi
if [ "$1 $2" = "pr view" ]; then
  s=$(cat "$d/$3" 2>/dev/null) || { echo "404 not found" >&2; exit 1; }
  s=$(printf '%s' "$s" | tr 'a-z' 'A-Z')
  printf '{"number":%s,"state":"%s"}\\n' "$3" "$s"
else echo '[]'; fi
"""

CASES = []


def case(fn):
    CASES.append((fn.__name__[2:].replace('_', '-'), fn))
    return fn


def need(cond, msg):
    if not cond:
        raise AssertionError(msg)


def git(cwd, *args, check=True):
    p = subprocess.run(['git', '-C', cwd] + list(args), capture_output=True, text=True, env=dict(os.environ, **ID_ENV))
    if check and p.returncode:
        raise AssertionError('git %s failed: %s' % (' '.join(args), p.stderr))
    return p.stdout.strip()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as fh:
        fh.write(text)


def read(path):
    with open(path, encoding='utf-8', newline='') as fh:
        return fh.read()


class C:
    """One container: projects/, ai/ai-brain (git, upstream = remote.git), other (second clone), fakebin and the forge state."""

    def __init__(self, env, tag, lane=True, planner=True, spell=str):
        self.env = env
        self.root = os.path.join(env.root, tag)
        self.projects = os.path.join(self.root, 'projects')
        self.brain = os.path.join(self.root, 'ai', 'ai-brain')
        self.remote = os.path.join(self.root, 'remote.git')
        self.other = os.path.join(self.root, 'other')
        self.forge = os.path.join(self.root, 'forge')
        self.fakebin = os.path.join(self.root, 'fakebin')
        for c in ('acme-api', 'acme-web'):
            os.makedirs(os.path.join(self.projects, c, '.git'))
        os.makedirs(self.forge)
        write(os.path.join(self.fakebin, 'glab'), FAKE_GLAB)
        write(os.path.join(self.fakebin, 'gh'), FAKE_GH)
        for n in ('glab', 'gh'):
            os.chmod(os.path.join(self.fakebin, n), 0o755)
        self.spell = spell  # how the plan's tables write the session names
        sessions = [(spell(s[0]), *s[1:]) for s in DEVS + ([PLANNER] if planner else []) + ([HOTFIX] if lane else [])]
        env_rows = [(spell(e[0]), *e[1:]) for e in ENV_ROWS + ([HOTFIX_ENV] if lane else [])]
        self.make_brain(sessions, env_rows)
        git(self.brain, 'init', '-q', '-b', 'main')
        git(self.brain, 'add', '-A')
        git(self.brain, 'commit', '-q', '-m', 'init')
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', self.remote], check=True)
        git(self.brain, 'remote', 'add', 'origin', self.remote)
        git(self.brain, 'push', '-q', '-u', 'origin', 'main')
        subprocess.run(['git', 'clone', '-q', self.remote, self.other], check=True, capture_output=True, env=dict(os.environ, **ID_ENV))

    def make_brain(self, sessions, env_rows):
        os.makedirs(self.brain)
        head = '| Status | Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |\n|---|---|---|---|---|---|---|---|---|\n'
        waves = [(w, self.spell(s), d) for w, s, d in WAVES]
        rows = ''.join('| ☐ | **%s** | T-%s-1 | — | acme-ctx | main | %s | M1 | %s |\n' % (w, w, s, d) for w, s, d in waves)
        write(os.path.join(self.brain, 'task.md'), '# Acme — Task tracker\n\n## Wave map\n\n' + head + rows + '\n## Logbook\n')
        erows = ''.join('| **%s** | T-%s-1 | — | acme-ctx | main | %s | M1 | %s |\n' % (w, w, s, d) for w, s, d in waves)
        sec5 = ('## 5. Wave map (identity)\n\n| Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |\n'
                '|---|---|---|---|---|---|---|---|\n' + erows + '\n> **Max sessions:** 3\n')
        sec5 += '\n### Sessions\n\n| Session | Goal | Repos | Workspace | Preview |\n|---|---|---|---|---|\n' + ''.join(
            '| %s | %s | %s | %s | %s |\n' % s for s in sessions)
        sec5 += '\n### Session environment\n\n| Session | Dev | Dev shift | Stack shift | Project id |\n|---|---|---|---|---|\n' + ''.join(
            '| %s | %s | %s | %s | %s |\n' % e for e in env_rows)
        sec5 += '\n### Milestones\n\n| Milestone | Title | Exit |\n|---|---|---|\n| M1 | Base | W1, W2, W3 merged |\n'
        write(os.path.join(self.brain, 'execute.md'),
              '# Acme — Execution protocol\n\n' + sec5 + '\n## 6. Attack checklists\n\n- none\n\n## 7. Phase prompts\n\n')

    def cwd_of(self, who):
        if who in ('hotfix', 'dev2', 'dev1'):
            d = os.path.join(self.projects, {'hotfix': 'acme-hotfix', 'dev2': 'acme-dev2', 'dev1': 'acme-dev1'}[who])
            os.makedirs(d, exist_ok=True)
            return d
        return self.root if who == 'planner' else self.projects

    def run(self, who, *args, brain=None, extra=None, cwd=None, session=None):
        """(code, out, err): hotfix-log from the folder of `who` (hotfix | planner | dev2 | none)."""
        env = {'PATH': self.fakebin + os.pathsep + os.environ.get('PATH', ''), 'HOME': self.env.root, 'FORGE_DIR': self.forge,
               'HOTFIX_LOG_TODAY': TODAY, 'STATUS_DIGEST_MR_TIMEOUT': '5'}
        env.update(ID_ENV)
        env.update(extra or {})
        p = subprocess.run([sys.executable, '-B', self.env.script, '--brain', brain or self.brain, '--root', self.projects]
                          + (['--session', session] if session else []) + list(args),
                           capture_output=True, text=True, env=env, cwd=cwd or self.cwd_of(who))
        return p.returncode, p.stdout, p.stderr

    def ok(self, who, *args, **kw):
        code, out, err = self.run(who, *args, **kw)
        need(code == 0, '%s exited %d: %s %s' % (' '.join(args)[:60], code, out, err))
        return out

    def init(self):
        return self.ok('hotfix', 'init')

    def add(self, finding='Total leaves out VAT', who='hotfix', *more, **kw):
        return self.ok(who, 'add', '--finding', finding, *more, **kw).strip().splitlines()[-1]

    def listing(self, who='hotfix', brain=None):
        return json.loads(self.ok(who, 'list', '--json', brain=brain))

    def row(self, hid, brain=None):
        return next(r for r in self.listing(brain=brain)['rows'] if r['id'] == hid)

    def text(self, brain=None):
        return read(os.path.join(brain or self.brain, LOG))

    def head(self, brain=None):
        return git(brain or self.brain, 'rev-parse', 'HEAD')

    def head_text(self, brain=None):
        return subprocess.run(['git', '-C', brain or self.brain, 'show', 'HEAD:' + LOG], capture_output=True, text=True).stdout

    def clean(self, brain=None):
        st = git(brain or self.brain, 'status', '--porcelain')
        need(st == '', 'tree not clean: %r' % st)

    def table_lines(self):
        return [x for x in self.text().split('\n') if x.startswith('| H-')]

    def hotfix_clone(self, repo, url):
        d = os.path.join(self.projects, 'acme-hotfix', repo)
        os.makedirs(d, exist_ok=True)
        git(d, 'init', '-q')
        git(d, 'remote', 'add', 'origin', url)

    def forge_setup(self):
        self.hotfix_clone('acme-web', 'git@gitlab.example.invalid:acme/acme-web.git')
        self.hotfix_clone('acme-api', 'https://github.example.invalid/acme/acme-api.git')

    def state(self, number, value):
        write(os.path.join(self.forge, str(number)), value)

    def in_review(self, repos='acme-web', *mrs):
        self.init()
        hid = self.add()
        self.ok('hotfix', 'take', hid, '--repos', repos)
        self.ok('hotfix', 'review', hid, *[x for m in (mrs or ('acme-web!87',)) for x in ('--mr', m)])
        self.forge_setup()
        return hid


# ---------------------------------------------------------------- normal path
@case
def t_init_creates(c):
    c.init()
    need(os.path.isfile(os.path.join(c.brain, LOG)), 'hotfixes.md exists')
    need(c.text().startswith('# Hotfix log\n> Written only by `hotfix-log`. Last ID: H-000\n'), 'header: %r' % c.text()[:90])
    need(c.head_text() == c.text(), 'the log is committed')
    c.clean()
    need(git(c.brain, 'rev-list', '--count', 'origin/main..HEAD') == '0', 'pushed')
    need(c.listing() == {'last_id': 0, 'rows': [], 'counts': {k: 0 for k in STATE_KEYS}}, 'empty listing: %r' % c.listing())


@case
def t_init_twice_noop(c):
    c.init()
    before = c.head()
    code, out, err = c.run('hotfix', 'init')
    need(code == 0 and c.head() == before, 'second init: exit 0 and no new commit (%d)' % code)
    c.ok('planner', 'init')
    need(c.head() == before, 'the planner may init: still a no-op')


@case
def t_add_prints_id(c):
    c.init()
    out = c.ok('hotfix', 'add', '--finding', 'Total leaves out VAT')
    need(out == 'H-001\n', 'stdout is the ID alone: %r' % out)
    need(c.add('Save button does nothing', who='planner') == 'H-002', 'second ID, from the planner')
    r = c.row('H-001')
    need(r == {'id': 'H-001', 'finding': 'Total leaves out VAT', 'by': 'owner', 'date': TODAY, 'repos': [], 'branch': '', 'mrs': [],
               'state': 'pending', 'note': '', 'wave': ''}, 'row: %r' % r)
    c.add('x', 'hotfix', '--by', 'client')
    need(c.row('H-003')['by'] == 'client', '--by')


@case
def t_add_with_detail(c):
    c.init()
    c.add('Export fails', 'hotfix', '--detail', 'Steps:\n1. open report\n2. press export\n### H-999\n```\nscreenshot: ~/x.png')
    t = c.text()
    need('## Details\n' in t and '### H-001\n' in t, 'details block: %r' % t)
    need('1. open report\n2. press export\n### H-999\n```\nscreenshot: ~/x.png' in t, 'the detail is kept as typed')
    f = os.path.join(c.root, 'detail.txt')
    write(f, 'from a file\nline 2')
    c.add('Another', 'hotfix', '--detail-file', f)
    need('from a file\nline 2' in c.text() and '### H-002' in c.text(), 'detail from a file')
    need(len(c.table_lines()) == 2, 'one row each: %r' % c.table_lines())
    code, _, err = c.run('hotfix', 'list')
    need(code == 0, 'the details block does not confuse the reader')


@case
def t_take_sets_branch(c):
    c.init()
    c.add()
    c.ok('hotfix', 'take', 'H-001', '--repos', 'acme-web')
    r = c.row('H-001')
    need(r['state'] == 'in_progress' and r['repos'] == ['acme-web'] and r['branch'] == 'hotfix/H-001-total-leaves-out-vat', 'row %r' % r)


@case
def t_review_one_mr(c):
    c.init()
    c.add()
    c.ok('hotfix', 'take', 'H-001', '--repos', 'acme-web')
    c.ok('hotfix', 'review', 'H-001', '--mr', 'acme-web!87')
    r = c.row('H-001')
    need(r['state'] == 'in_review' and r['mrs'] == ['acme-web!87'], 'row %r' % r)


@case
def t_review_two_repos(c):
    c.init()
    c.add()
    c.ok('hotfix', 'take', 'H-001', '--repos', 'acme-api,acme-web')
    c.ok('hotfix', 'review', 'H-001', '--mr', 'acme-api#12', '--mr', 'acme-web!87')
    r = c.row('H-001')
    need(r['repos'] == ['acme-api', 'acme-web'] and r['mrs'] == ['acme-api#12', 'acme-web!87'] and r['state'] == 'in_review', 'row %r' % r)


@case
def t_close_dates_note(c):
    c.in_review()
    c.ok('hotfix', 'close', 'H-001')
    r = c.row('H-001')
    need(r['state'] == 'closed' and r['note'] == 'closed ' + TODAY, 'row %r' % r)


@case
def t_to_planner_then_wave(c):
    c.init()
    c.add()
    c.ok('hotfix', 'to-planner', 'H-001', '--note', 'needs a design decision')
    r = c.row('H-001')
    need(r['state'] == 'planner' and r['note'] == 'needs a design decision', 'row %r' % r)
    c.ok('planner', 'wave', 'H-001', 'W2')
    r = c.row('H-001')
    need(r['state'] == 'planner' and r['wave'] == 'W2' and r['note'].startswith('→ W2'), 'row %r' % r)


@case
def t_discard_reason(c):
    c.init()
    c.add()
    c.ok('hotfix', 'discard', 'H-001', '--reason', 'cannot reproduce')
    r = c.row('H-001')
    need(r['state'] == 'discarded' and 'cannot reproduce' in r['note'], 'row %r' % r)
    code, _, err = c.run('hotfix', 'discard', 'H-001')
    need(code == 64, 'a reason is required: %d' % code)


@case
def t_reopen_from_review(c):
    c.in_review()
    c.ok('hotfix', 'reopen', 'H-001', '--note', 'the MR was rejected')
    r = c.row('H-001')
    need(r['state'] == 'pending' and r['mrs'] == [] and r['repos'] == [] and r['branch'] == '' and 'the MR was rejected' in r['note'], 'row %r' % r)


@case
def t_list_json_shape(c):
    c.init()
    c.add()
    c.add('Second', 'hotfix')
    c.ok('hotfix', 'discard', 'H-002', '--reason', 'dup')
    d = c.listing()
    need(sorted(d) == ['counts', 'last_id', 'rows'] and d['last_id'] == 2, 'keys %r' % sorted(d))
    need(sorted(d['rows'][0]) == ROW_KEYS and sorted(d['counts']) == STATE_KEYS, 'row keys %r' % sorted(d['rows'][0]))
    need(d['counts']['pending'] == 1 and d['counts']['discarded'] == 1, 'counts %r' % d['counts'])
    only = json.loads(c.ok('hotfix', 'list', '--json', '--state', 'discarded'))
    need([r['id'] for r in only['rows']] == ['H-002'], '--state filter')
    need('H-001' in c.ok('hotfix', 'list'), 'human listing')


# ---------------------------------------------------------------- commit
@case
def t_commit_only_hotfix_log(c):
    c.init()
    c.add()
    foreign_task = read(os.path.join(c.brain, 'task.md')) + '\nforeign task note\n'
    write(os.path.join(c.brain, 'task.md'), foreign_task)
    write(os.path.join(c.brain, LOG), c.text() + '\n<!-- foreign hunk -->\n')
    c.ok('hotfix', 'take', 'H-001', '--repos', 'acme-web')
    files = git(c.brain, 'show', '--name-only', '--format=', 'HEAD').split()
    need(files == [LOG], 'the commit holds only the log: %r' % files)
    need('foreign hunk' not in c.head_text() and '🔄' in c.head_text(), 'the commit has our edit and not the foreign hunk')
    need(read(os.path.join(c.brain, 'task.md')) == foreign_task, 'task.md untouched byte for byte')
    t = c.text()
    need('<!-- foreign hunk -->' in t and '🔄' in t, 'the working copy keeps the foreign hunk plus our edit')


@case
def t_commit_message(c):
    c.init()
    c.add()
    c.ok('hotfix', 'take', 'H-001', '--repos', 'acme-web')
    need(git(c.brain, 'log', '-1', '--format=%s') == 'hotfix(H-001): take', 'subject %r' % git(c.brain, 'log', '-1', '--format=%s'))
    need(git(c.brain, 'log', '-2', '--format=%s').split('\n')[1] == 'hotfix(H-001): add', 'add subject')
    need(git(c.brain, 'log', '--format=%s', '--', LOG).split('\n')[-1] == 'hotfix: init', 'init subject')


@case
def t_tree_clean_after_write(c):
    c.init()
    c.add()
    c.clean()
    c.ok('hotfix', 'take', 'H-001', '--repos', 'acme-api')
    c.clean()
    need(git(c.brain, 'status', '-sb').split('\n')[0] == '## main...origin/main', 'in step with the remote')


# ---------------------------------------------------------------- permissions
@case
def t_dev_session_refused(c):
    c.init()
    before = c.head()
    code, out, err = c.run('dev2', 'add', '--finding', 'x')
    need(code == 6, 'exit 6, got %d' % code)
    need('acme-dev2 is a dev session: findings are written by the hotfix session or the planner; put it in your handoff' in err, 'message: %r' % err)
    need(c.head() == before and len(c.table_lines()) == 0, 'nothing written')


def names_in_another_case(c, table, other):
    """The plan writes the names as `table`; the folders and --session write them as `other`."""
    k = C(c.env, 'case', spell=table)
    folder = {n: os.path.join(k.projects, other('acme-' + n)) for n in ('hotfix', 'dev2')}
    for d in folder.values():
        os.makedirs(d)
    k.ok('hotfix', 'init', cwd=folder['hotfix'])
    need(k.add(cwd=folder['hotfix']) == 'H-001', 'the hotfix folder in the other case')
    k.ok('none', 'add', '--finding', 'two', session=other('acme-hotfix'))
    k.ok('none', 'add', '--finding', 'three', session=other('acme-planner'))
    for session in (None, other('acme-hotfix')):
        code, _, err = k.run('dev2', 'add', '--finding', 'x', cwd=folder['dev2'], session=session)
        need(code == 6 and '%s is a dev session' % table('acme-dev2') in err, 'dev refused, table spelling: %d %r' % (code, err))
    code, _, err = k.run('none', 'add', '--finding', 'x', session=other('acme-dev1'))
    need(code == 6 and '%s is a dev session' % table('acme-dev1') in err, '--session of a dev: %d %r' % (code, err))
    need(len(k.table_lines()) == 3, 'three rows: %r' % k.table_lines())


@case
def t_lowercase_resolves_legacy_table_names(c):
    names_in_another_case(c, str.title, str.lower)


@case
def t_legacy_spelling_resolves_lowercase_table_names(c):
    names_in_another_case(c, str.lower, str.title)


@case
def t_planner_may_add_not_take(c):
    c.init()
    need(c.add(who='planner') == 'H-001', 'the planner adds')
    code, _, err = c.run('planner', 'take', 'H-001', '--repos', 'acme-web')
    need(code == 6 and 'planner' in err, 'take from the planner: %d %s' % (code, err))
    need(c.row('H-001')['state'] == 'pending', 'unchanged')
    c.ok('planner', 'init')
    code, _, _ = c.run('hotfix', 'add', '--finding', 'y', session='acme-planner', cwd=c.projects)
    need(code == 0, '--session names the planner')


@case
def t_hotfix_may_not_wave(c):
    c.init()
    c.add()
    c.ok('hotfix', 'to-planner', 'H-001', '--note', 'big')
    code, _, err = c.run('hotfix', 'wave', 'H-001', 'W2')
    need(code == 6, 'wave from the hotfix session: %d' % code)
    need(c.row('H-001')['wave'] == '', 'unchanged')


@case
def t_no_lane_in_plan(c):
    k = C(c.env, 'nolane', lane=False)
    code, out, err = k.run('planner', 'add', '--finding', 'x')
    need(code == 6 and 'no hotfix session in the plan: the planner opens the lane first' in err, 'got %d %r' % (code, err))
    code, _, err = k.run('planner', 'init')
    need(code == 6, 'init needs the lane too')
    need(not os.path.exists(os.path.join(k.brain, LOG)), 'no file')


@case
def t_list_from_dev_allowed(c):
    c.init()
    c.add()
    code, out, err = c.run('dev2', 'list', '--json')
    need(code == 0 and json.loads(out)['rows'][0]['id'] == 'H-001', 'list from a dev folder: %d %s' % (code, err))


# ---------------------------------------------------------------- states
@case
def t_invalid_transition(c):
    c.init()
    c.add()
    before, text = c.head(), c.text()
    code, out, err = c.run('hotfix', 'close', 'H-001')
    need(code == 6 and 'H-001' in err, 'closing a pending row: %d %s' % (code, err))
    need(c.head() == before and c.text() == text, 'nothing changed')
    need(c.run('hotfix', 'review', 'H-001', '--mr', 'acme-web!1')[0] == 6, 'review of a pending row')
    need(c.run('hotfix', 'reopen', 'H-001', '--note', 'x')[0] == 6, 'reopen of a pending row')


@case
def t_unknown_id(c):
    c.init()
    c.add()
    code, _, err = c.run('hotfix', 'take', 'H-099', '--repos', 'acme-web')
    need(code == 6 and 'H-099' in err, 'unknown id: %d %s' % (code, err))
    need(c.run('hotfix', 'take', 'banana', '--repos', 'acme-web')[0] == 6, 'not an id')


@case
def t_review_mr_repo_not_in_row(c):
    c.init()
    c.add()
    c.ok('hotfix', 'take', 'H-001', '--repos', 'acme-web')
    code, _, err = c.run('hotfix', 'review', 'H-001', '--mr', 'acme-api!3')
    need(code == 6 and 'acme-api' in err, 'repo not in the row: %d %s' % (code, err))
    need(c.row('H-001')['state'] == 'in_progress', 'unchanged')
    need(c.run('hotfix', 'take', 'H-001', '--repos', 'nope')[0] == 6, 'take of a repo outside the session')


@case
def t_wave_unknown(c):
    c.init()
    c.add()
    c.ok('hotfix', 'to-planner', 'H-001', '--note', 'big')
    code, _, err = c.run('planner', 'wave', 'H-001', 'W99')
    need(code == 6 and 'W99' in err, 'unknown wave: %d %s' % (code, err))
    c.add('pending one')
    need(c.run('planner', 'wave', 'H-002', 'W2')[0] == 6, 'wave of a row that is not for the planner')


@case
def t_review_bad_ref(c):
    c.init()
    c.add()
    c.ok('hotfix', 'take', 'H-001', '--repos', 'acme-web')
    for ref in ('acme-web87', 'acme-web!', '!87', 'acme-web!8x', 'a;rm -rf x!1'):
        code, _, err = c.run('hotfix', 'review', 'H-001', '--mr', ref)
        need(code == 6, '%r: %d' % (ref, code))
    need(c.row('H-001')['state'] == 'in_progress', 'unchanged')


# ---------------------------------------------------------------- focus 1: free text
def one_row(c, finding, *more):
    c.init()
    c.add(finding, 'hotfix', *more)
    need(len(c.table_lines()) == 1, 'one table row: %r' % c.table_lines())
    return c.row('H-001')


@case
def t_finding_with_pipe(c):
    r = one_row(c, 'total | tax | rounding \\| odd\\')
    need(r['finding'] == 'total | tax | rounding \\| odd\\', 'finding back as typed: %r' % r['finding'])
    c.ok('hotfix', 'take', 'H-001', '--repos', 'acme-web')
    need(c.row('H-001')['finding'] == r['finding'] and c.row('H-001')['state'] == 'in_progress', 'rewrites keep it')


@case
def t_finding_multiline(c):
    r = one_row(c, 'first line\nsecond line\r\nthird')
    need(r['finding'] == 'first line second line third', 'one line: %r' % r['finding'])
    need('first line\nsecond line\r\nthird' in c.text(), 'the details keep the original')


@case
def t_finding_backticks(c):
    f = 'run `make | tee` then ```y``` ok'
    r = one_row(c, f, '--detail', 'code: ```` inner ``` ````')
    need(r['finding'] == f, 'backticks kept: %r' % r['finding'])
    need('code: ```` inner ``` ````' in c.text(), 'detail kept')
    need(c.listing()['last_id'] == 1, 'file still reads')


@case
def t_finding_2000_chars(c):
    f = ' '.join('word%d' % i for i in range(400))[:2000]
    r = one_row(c, f)
    need(len(f) == 2000 and r['finding'] == f, 'long finding kept: %d' % len(r['finding']))


@case
def t_finding_leading_dash(c):
    c.init()
    need(c.add('-rf is not a flag') == 'H-001', 'separate value')
    out = c.ok('hotfix', 'add', '--finding=--version breaks').strip()
    need(out == 'H-002', '=-joined value')
    need(c.row('H-001')['finding'] == '-rf is not a flag' and c.row('H-002')['finding'] == '--version breaks', 'both kept')
    need(len(c.table_lines()) == 2, 'two rows')
    c.ok('hotfix', 'to-planner', 'H-001', '--note', '-too big')
    need(c.row('H-001')['note'] == '-too big', 'a note that starts with a dash')


@case
def t_slug_is_safe(c):
    c.init()
    c.add('"; rm -rf ~ #"')
    c.add('🔥🔥🔥')
    c.add('Ünïcode  total — with   a very long description that goes on and on and on past forty characters')
    for hid in ('H-001', 'H-002', 'H-003'):
        c.ok('hotfix', 'take', hid, '--repos', 'acme-web')
    need(c.row('H-001')['branch'] == 'hotfix/H-001-rm-rf', 'branch %r' % c.row('H-001')['branch'])
    need(c.row('H-002')['branch'] == 'hotfix/H-002-fix', 'emoji only: %r' % c.row('H-002')['branch'])
    b = c.row('H-003')['branch']
    need(b.startswith('hotfix/H-003-unicode-total') and len(b) <= len('hotfix/H-003-') + 40 and not b.endswith('-')
         and all(ch in 'abcdefghijklmnopqrstuvwxyz0123456789-/H' for ch in b), 'long slug: %r' % b)


# ---------------------------------------------------------------- focus 2: two writers
@case
def t_two_writers_distinct_ids(c):
    c.init()
    git(c.other, 'pull', '-q')
    a = c.add('written in clone A')
    b = c.add('written in clone B', brain=c.other)
    need((a, b) == ('H-001', 'H-002'), 'sequential, stale base: %s %s' % (a, b))
    procs = []
    for brain, name in ((c.brain, 'parallel A'), (c.other, 'parallel B')):
        env = dict(os.environ, PATH=c.fakebin + os.pathsep + os.environ.get('PATH', ''), HOME=c.env.root, HOTFIX_LOG_TODAY=TODAY, **ID_ENV)
        procs.append(subprocess.Popen([sys.executable, '-B', c.env.script, '--brain', brain, '--root', c.projects, 'add', '--finding', name],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=c.cwd_of('hotfix')))
    res = [(p.wait(), p.stdout.read(), p.stderr.read()) for p in procs]
    need(all(r[0] == 0 for r in res), 'both writers exit 0: %r' % res)
    ids = sorted(r[1].strip() for r in res)
    need(ids == ['H-003', 'H-004'], 'distinct ids: %r' % ids)
    git(c.brain, 'pull', '-q')
    need(sorted(r['id'] for r in c.listing()['rows']) == ['H-001', 'H-002', 'H-003', 'H-004'], 'all four rows present')


@case
def t_add_while_take(c):
    c.init()
    c.add('first')
    git(c.other, 'pull', '-q')
    c.ok('hotfix', 'take', 'H-001', '--repos', 'acme-web')
    need(c.add('second', brain=c.other) == 'H-002', 'the stale clone adds after the other one took')
    git(c.brain, 'pull', '-q')
    rows = {r['id']: r for r in c.listing()['rows']}
    need(rows['H-001']['state'] == 'in_progress' and 'H-002' in rows, 'both changes stay: %r' % rows)
    git(c.other, 'pull', '-q')
    ps = []
    for brain, args in ((c.brain, ['review', 'H-001', '--mr', 'acme-web!5']), (c.other, ['add', '--finding', 'third'])):
        env = dict(os.environ, PATH=c.fakebin + os.pathsep + os.environ.get('PATH', ''), HOME=c.env.root, HOTFIX_LOG_TODAY=TODAY, **ID_ENV)
        ps.append(subprocess.Popen([sys.executable, '-B', c.env.script, '--brain', brain, '--root', c.projects] + args, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, env=env, cwd=c.cwd_of('hotfix')))
    res = [(p.wait(), p.stdout.read(), p.stderr.read()) for p in ps]
    need(all(r[0] == 0 for r in res), 'concurrent take-side and add both land: %r' % res)
    git(c.brain, 'pull', '-q')
    rows = {r['id']: r for r in c.listing()['rows']}
    need(rows['H-001']['state'] == 'in_review' and 'H-003' in rows, 'review and add both kept: %r' % rows)


@case
def t_conflict_gives_up_cleanly(c):
    c.init()
    git(c.other, 'pull', '-q')
    gone = c.remote + '.gone'
    os.rename(c.remote, gone)
    code, _, _ = c.run('hotfix', 'add', '--finding', 'written offline in A')
    need(code == 1, 'offline add: exit 1, got %d' % code)
    os.rename(gone, c.remote)
    need(c.add('written in B', brain=c.other) == 'H-001', 'B pushes its own H-001 first')
    before = c.head()
    code, out, err = c.run('hotfix', 'add', '--finding', 'second try in A')
    need(code == 3, 'a conflict that one retry does not solve: exit 3, got %d (%s)' % (code, err))
    c.clean()
    need(c.text() == c.head_text(), 'hotfixes.md equals HEAD')
    need(c.head() == before, 'HEAD unchanged')


# ---------------------------------------------------------------- focus 3: offline and forge
@case
def t_offline_write(c):
    c.init()
    gone = c.remote + '.gone'
    os.rename(c.remote, gone)
    code, out, err = c.run('hotfix', 'add', '--finding', 'offline one')
    need(code == 1, 'remote unreachable: exit 1, got %d' % code)
    need(git(c.brain, 'log', '-1', '--format=%s') == 'hotfix(H-001): add', 'the commit stays local')
    c.clean()
    need('H-001' in err or 'local' in err or 'not pushed' in err, 'the message says what happened: %r' % err)
    code, out, err = c.run('hotfix', 'add', '--finding', 'offline two')
    need(code == 1 and out.strip().endswith('H-002'), 'a second offline add still works: %d %r' % (code, out))
    os.rename(gone, c.remote)
    need(c.add('back online') == 'H-003', 'the next write goes through')
    need(git(c.brain, 'rev-list', '--count', 'origin/main..HEAD') == '0', 'all pushed')
    git(c.other, 'pull', '-q')
    need([r['id'] for r in c.listing(brain=c.other)['rows']] == ['H-001', 'H-002', 'H-003'], 'the remote has the three rows')


@case
def t_sync_forge_down(c):
    hid = c.in_review()
    write(os.path.join(c.forge, 'down'), '')
    before, text = c.head(), c.text()
    code, out, err = c.run('hotfix', 'sync')
    need(code == 0, 'forge down: exit 0, got %d' % code)
    need('not checked' in err or 'not checked' in out, 'a warning: %r %r' % (out, err))
    need(c.head() == before and c.text() == text and c.row(hid)['state'] == 'in_review', 'row intact')


@case
def t_sync_merged_closes(c):
    hid = c.in_review()
    c.state(87, 'merged')
    c.ok('hotfix', 'sync')
    r = c.row(hid)
    need(r['state'] == 'closed' and r['note'] == 'closed ' + TODAY, 'row %r' % r)
    need(git(c.brain, 'log', '-1', '--format=%s').startswith('hotfix: sync'), 'subject %r' % git(c.brain, 'log', '-1', '--format=%s'))
    c.clean()
    before = c.head()
    c.ok('hotfix', 'sync')
    need(c.head() == before, 'a second sync changes nothing')


@case
def t_sync_folder_spelled_another_way(c):
    """A hotfix folder spelled in another case than the Sessions table: sync asks the forge in the clone, under the on-disk spelling."""
    hid = c.in_review()
    os.rename(os.path.join(c.projects, 'acme-hotfix'), os.path.join(c.projects, 'Acme-Hotfix'))
    c.state(87, 'merged')
    spec = importlib.util.spec_from_file_location('hotfix_log_spelling', c.env.script)
    hl = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.dirname(os.path.abspath(c.env.script)))
    asked, real = [], None
    try:
        spec.loader.exec_module(hl)
        real, hl.sd.mr_lookup = hl.sd.mr_lookup, lambda path, *a: asked.append(path) or ('ok', (87, 'merged'))
        got = hl.mr_state({'root': c.projects, 'hotfix': {'id': 'acme-hotfix'}}, 'acme-web', 'b', 'acme-web!87')
    finally:
        if real:
            hl.sd.mr_lookup = real
        sys.path.pop(0)
    need(got == ('merged', None) and len(asked) == 1, 'mr_state: %r %r' % (got, asked))
    folder = os.path.basename(os.path.dirname(asked[0]))
    need(folder in os.listdir(c.projects) and folder == 'Acme-Hotfix', 'not the on-disk spelling: %s' % asked[0])
    c.ok('none', 'sync', session='acme-hotfix', cwd=c.projects)
    need('acme-hotfix' not in os.listdir(c.projects), 'a second folder appeared')  # before c.row, which makes the lane's cwd
    need(c.row(hid)['state'] == 'closed', 'the merged row did not close: %s' % c.row(hid))


@case
def t_sync_partial_stays(c):
    hid = c.in_review('acme-api,acme-web', 'acme-web!87', 'acme-api#12')
    c.state(87, 'merged')
    c.state(12, 'open')
    before = c.head()
    c.ok('hotfix', 'sync')
    need(c.row(hid)['state'] == 'in_review' and c.head() == before, 'one of two merged: still in review')
    c.state(12, 'merged')
    c.ok('hotfix', 'sync')
    need(c.row(hid)['state'] == 'closed', 'both merged: closed')


@case
def t_sync_closed_unmerged_reopens(c):
    hid = c.in_review()
    c.state(87, 'closed')
    c.ok('hotfix', 'sync')
    r = c.row(hid)
    need(r['state'] == 'pending' and r['note'].startswith('MR acme-web!87 closed without merge') and r['mrs'] == [], 'row %r' % r)
    need('(was hotfix/%s-' % hid in r['note'] and 'acme-web!87)' in r['note'], 'the note keeps the old refs: %r' % r['note'])


@case
def t_sync_dry_run_writes_nothing(c):
    hid = c.in_review()
    c.state(87, 'merged')
    before, text = c.head(), c.text()
    code, out, err = c.run('hotfix', 'sync', '--dry-run')
    need(code == 0 and hid in out, 'dry run names the row: %d %r' % (code, out))
    need(c.head() == before and c.text() == text, 'nothing written')
    c.clean()


# ---------------------------------------------------------------- focus 4: hand edits
def hand_edit(c, fn):
    c.init()
    c.add('first')
    c.add('second')
    c.add('third')
    write(os.path.join(c.brain, LOG), fn(c.text()))
    return c.text()


def refused_at_line(c, text, word):
    before = c.head()
    code, out, err = c.run('hotfix', 'take', 'H-002', '--repos', 'acme-web')
    need(code == 6, '%s: exit 6, got %d (%s)' % (word, code, err))
    need('hotfixes.md:' in err, 'the message names the line: %r' % err)
    need(c.text() == text and c.head() == before, 'file untouched')
    return err


@case
def t_hand_edit_duplicate_id(c):
    def dup(t):
        lines = t.split('\n')
        i = next(k for k, x in enumerate(lines) if x.startswith('| H-001'))
        lines.insert(i + 1, lines[i])
        return '\n'.join(lines)
    text = hand_edit(c, dup)
    err = refused_at_line(c, text, 'duplicate')
    need('duplicate' in err and 'H-001' in err, 'says which: %r' % err)


@case
def t_hand_edit_missing_column(c):
    def cut(t):
        lines = t.split('\n')
        i = next(k for k, x in enumerate(lines) if x.startswith('| H-002'))
        cells = lines[i].split(' | ')
        del cells[3]
        lines[i] = ' | '.join(cells)
        return '\n'.join(lines)
    refused_at_line(c, hand_edit(c, cut), 'missing column')


@case
def t_hand_edit_unknown_glyph(c):
    text = hand_edit(c, lambda t: t.replace('☐ pending', '?? maybe', 1))
    err = refused_at_line(c, text, 'glyph')
    need('state' in err.lower(), 'says it is the state: %r' % err)


@case
def t_deleted_top_row_id_not_reused(c):
    c.init()
    for f in ('one', 'two', 'three'):
        c.add(f)
    lines = [x for x in c.text().split('\n') if not x.startswith('| H-003')]
    write(os.path.join(c.brain, LOG), '\n'.join(lines))
    git(c.brain, 'commit', '-qam', 'hand edit: drop H-003')
    git(c.brain, 'push', '-q')
    need(c.add('four') == 'H-004', 'the deleted ID is not reused')
    need('Last ID: H-004' in c.text(), 'header follows')


@case
def t_hand_edit_reordered_rows_ok(c):
    c.init()
    for f in ('one', 'two', 'three'):
        c.add(f)
    lines = c.text().split('\n')
    i = next(k for k, x in enumerate(lines) if x.startswith('| H-001'))
    lines[i], lines[i + 2] = lines[i + 2], lines[i]
    write(os.path.join(c.brain, LOG), '\n'.join(lines))
    git(c.brain, 'commit', '-qam', 'hand edit: reorder')
    git(c.brain, 'push', '-q')
    need([r['id'] for r in c.listing()['rows']] == ['H-003', 'H-002', 'H-001'], 'order as written')
    c.ok('hotfix', 'take', 'H-002', '--repos', 'acme-web')
    need(c.add('four') == 'H-004' and c.row('H-002')['state'] == 'in_progress', 'writes still work')


# ---------------------------------------------------------------- extras (audit A)
@case
def t_planner_clone_not_diverged(c):
    c.init()
    pb = os.path.join(c.projects, 'acme-planner', 'ai-brain')
    os.makedirs(os.path.dirname(pb))
    subprocess.run(['git', 'clone', '-q', c.remote, pb], check=True, capture_output=True, env=dict(os.environ, **ID_ENV))
    git(pb, 'config', 'adcm.root', c.projects)
    git(pb, 'config', 'adcm.projectRoot', c.root)
    need(c.add('hotfix side') == 'H-001', 'the remote moves ahead with a commit on hotfixes.md')
    out = c.ok('planner', 'add', '--finding', 'planner side', session='acme-planner', brain=pb).strip()
    need(out == 'H-002', 'the planner clone integrates the remote change first: %r' % out)
    c.clean(pb)
    need(git(pb, 'status', '-sb').split('\n')[0] == '## main...origin/main', 'neither ahead nor behind: %r' % git(pb, 'status', '-sb'))
    need(sorted(r['id'] for r in c.listing(brain=pb)['rows']) == ['H-001', 'H-002'], 'both rows')


@case
def t_failed_write_leaves_no_dirt(c):
    hook = os.path.join(c.brain, '.git', 'hooks', 'pre-commit')
    write(hook, '#!/bin/sh\necho "rejected by test hook" >&2\nexit 1\n')
    os.chmod(hook, 0o755)
    code, _, err = c.run('hotfix', 'init')
    need(code != 0, 'init fails with the hook')
    need(not os.path.exists(os.path.join(c.brain, LOG)), 'a failed init leaves no file')
    c.clean()
    os.remove(hook)
    c.init()
    c.add()
    write(hook, '#!/bin/sh\necho "rejected by test hook" >&2\nexit 1\n')
    os.chmod(hook, 0o755)
    before = c.head()
    for args in (['add', '--finding', 'x'], ['take', 'H-001', '--repos', 'acme-web']):
        code, _, err = c.run('hotfix', *args)
        need(code != 0, '%s fails with the hook' % args[0])
        need(c.text() == c.head_text(), 'hotfixes.md is byte-identical to HEAD after a failed %s' % args[0])
        need(c.head() == before, 'HEAD unchanged')
        c.clean()


# ---------------------------------------------------------------- 0.30.0 audit B
import signal
import time

sys.path.insert(0, HERE)


def module_docs(c):
    """<root>/docs: a git repo (upstream = docs-remote.git) with two modules under modules/, each with the brain's task.md and execute.md."""
    docs = os.path.join(c.root, 'docs')
    for m in ('mod-a', 'mod-b'):
        for f in ('task.md', 'execute.md'):
            write(os.path.join(docs, 'modules', m, f), read(os.path.join(c.brain, f)))
    git(docs, 'init', '-q', '-b', 'main')
    git(docs, 'add', '-A')
    git(docs, 'commit', '-q', '-m', 'init')
    remote = os.path.join(c.root, 'docs-remote.git')
    subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', remote], check=True)
    git(docs, 'remote', 'add', 'origin', remote)
    git(docs, 'push', '-q', '-u', 'origin', 'main')
    return docs


@case
def t_module_brain_log_at_root(c):
    docs = module_docs(c)
    c.ok('hotfix', '--module', 'modules/mod-a', 'init', brain=docs)
    need(os.path.isfile(os.path.join(docs, LOG)) and not os.path.exists(os.path.join(docs, 'modules', 'mod-a', LOG)), 'one log, at the documents root')
    need(c.ok('hotfix', '--module', 'modules/mod-b', 'add', '--finding', 'from b', brain=docs).strip() == 'H-001', 'second module, same log')
    need(c.ok('hotfix', '--module', 'modules/mod-a', 'add', '--finding', 'from a', brain=docs).strip() == 'H-002', 'IDs continue across modules')
    need([r['id'] for r in c.listing(brain=docs)['rows']] == ['H-001', 'H-002'], 'list at the root')
    need(logs_in(docs) == [LOG], 'no per-module log: %r' % logs_in(docs))
    c.clean(docs)


@case
def t_module_brain_needs_module_flag(c):
    docs = module_docs(c)
    before = c.head(docs)
    code, out, err = c.run('hotfix', 'init', brain=docs)
    need(code == 6, 'exit 6, got %d (%s)' % (code, err))
    need('several modules (modules/mod-a, modules/mod-b)' in err and '--brain %s --module modules/mod-a' % docs in err
         and 'cannot tell your session' not in err, 'message: %r' % err)
    need(c.head(docs) == before and not os.path.exists(os.path.join(docs, LOG)), 'nothing written')
    code, out, err = c.run('hotfix', '--module', 'modules/nope', 'init', brain=docs)
    need(code == 6 and 'nope' in err, 'unknown module: exit 6, got %d (%s)' % (code, err))


@case
def t_brain_pointed_at_module(c):
    docs = module_docs(c)
    mod = os.path.join(docs, 'modules', 'mod-a')
    c.ok('hotfix', 'init', brain=mod)
    need(logs_in(docs) == [LOG], 'the log is at the documents root: %r' % logs_in(docs))
    need(c.ok('hotfix', 'add', '--finding', 'x', brain=mod).strip() == 'H-001', 'add from the module brain')
    need(c.ok('hotfix', 'list', '--json', brain=mod) == c.ok('hotfix', '--module', 'modules/mod-a', 'list', '--json', brain=docs), 'same log both ways')
    c.clean(docs)


@case
def t_uncommitted_foreign_row_refused(c):
    c.init()
    c.add('first')
    t = c.text()
    lines = t.split('\n')
    i = max(n for n, ln in enumerate(lines) if ln.startswith('| H-')) + 1
    lines.insert(i, lines[i - 1].replace('H-001', 'H-006'))
    forged = '\n'.join(lines)
    write(os.path.join(c.brain, LOG), forged)
    before = c.head()
    code, out, err = c.run('hotfix', 'add', '--finding', 'x')
    need(code == 6 and out == '', 'exit 6 and no ID, got %d %r' % (code, out))
    need('hotfixes.md:%d: row H-006 is not committed (hand edit or an interrupted write): the line is still in the file, copy it if you need '
         'it, then restore the file with `git -C %s checkout -- hotfixes.md` (or remove the line) and run the command again'
         % (i + 1, os.path.realpath(c.brain)) in err, 'message: %r' % err)
    need(c.text() == forged and c.head() == before, 'file byte-identical, HEAD unchanged')
    code, _, err = c.run('hotfix', 'take', 'H-001', '--repos', 'acme-web')
    need(code == 6 and c.text() == forged, 'every write refuses the same way')
    write(os.path.join(c.brain, LOG), t)
    need(c.add('after the cleanup') == 'H-002', 'removing the line recovers')


@case
def t_interrupted_write_recovers(c):
    c.init()
    c.add('first')
    good = c.head_text()
    # what a kill between the working-copy write and the commit leaves: the new row in the file, not in HEAD
    write(os.path.join(c.brain, LOG), good.replace('Last ID: H-001', 'Last ID: H-002').replace(
        '\n\n## Details', '\n| H-002 | killed one | owner | %s | — | — | — | ☐ pending | |\n\n## Details' % TODAY, 1))
    stuck = c.text()
    code, _, err = c.run('hotfix', 'add', '--finding', 'second')
    need(code == 6 and 'row H-002 is not committed' in err and c.text() == stuck, 'refused, file untouched: %d %r' % (code, err))
    need('the line is still in the file' in err and 'git -C %s checkout -- hotfixes.md' % os.path.realpath(c.brain) in err, 'recovery hint: %r' % err)
    write(os.path.join(c.brain, LOG), good)
    need(c.add('second') == 'H-002', 'restoring the file recovers; the killed ID is free again')
    c.clean()
    need(c.text() == c.head_text(), 'file equals HEAD')


def ignore_case(c, rule_file, rule, expect):
    write(os.path.join(c.brain, rule_file), rule + '\n')
    code, out, err = c.run('hotfix', 'init')
    need(code == 6, 'init: exit 6, got %d (%s)' % (code, err))
    need(expect in err, 'names the rule %r: %r' % (expect, err))
    need(not os.path.exists(os.path.join(c.brain, LOG)), 'no file created')
    code, out, err = c.run('hotfix', 'add', '--finding', 'x')
    need(code == 6 and not os.path.exists(os.path.join(c.brain, LOG)), 'add refuses too: %d %r' % (code, err))
    need('as it was' not in err, 'no misleading message')


@case
def t_ignored_by_gitignore(c):
    ignore_case(c, '.gitignore', 'hotfixes.md', '.gitignore:1: hotfixes.md')


@case
def t_ignored_by_info_exclude(c):
    ignore_case(c, os.path.join('.git', 'info', 'exclude'), 'hot*.md', 'exclude:1: hot*.md')


@case
def t_wave_not_forged_by_note(c):
    c.in_review()
    c.ok('hotfix', 'reopen', 'H-001', '--note', '→ W99 · x')
    need(c.row('H-001')['wave'] == '', 'a reopened row has no wave: %r' % c.row('H-001'))
    need('"wave": "W99"' not in c.ok('hotfix', 'list', '--json'), 'list --json shows no wave')


@case
def t_session_flag_cannot_escape_dev_folder(c):
    c.init()
    before = c.head()
    code, out, err = c.run('dev2', 'add', '--finding', 'x', session='acme-hotfix')
    need(code == 6 and 'acme-dev2 is a dev session' in err, 'exit 6, dev message: %d %r' % (code, err))
    need(c.head() == before and len(c.table_lines()) == 0, 'nothing written')
    need(c.run('none', 'add', '--finding', 'from the projects root', session='acme-hotfix')[0] == 0, '--session still works outside a dev folder')


@case
def t_reopen_keeps_old_refs(c):
    hid = c.in_review('acme-web,acme-api', 'acme-web!87', 'acme-api#45')
    c.ok('hotfix', 'reopen', hid, '--note', 'rejected')
    r = c.row(hid)
    need(r['state'] == 'pending' and r['repos'] == [] and r['branch'] == '' and r['mrs'] == [], 'cleared: %r' % r)
    need(r['note'] == 'reopened: rejected (was hotfix/H-001-total-leaves-out-vat · acme-web!87, acme-api#45)', 'note: %r' % r['note'])
    c.state(87, 'closed')
    c.state(45, 'closed')
    hid2 = c.add('second')
    c.ok('hotfix', 'take', hid2, '--repos', 'acme-web')
    c.ok('hotfix', 'review', hid2, '--mr', 'acme-web!88')
    c.state(88, 'closed')
    c.ok('hotfix', 'sync')
    need('(was hotfix/H-002-second · acme-web!88)' in c.row(hid2)['note'], 'sync reopen keeps them too: %r' % c.row(hid2)['note'])


@case
def t_retake_gets_new_branch(c):
    hid = c.in_review()
    base = 'hotfix/H-001-total-leaves-out-vat'
    for n, want in ((2, base + '-2'), (3, base + '-3')):
        c.ok('hotfix', 'reopen', hid, '--note', 'again %d' % n)
        c.ok('hotfix', 'take', hid, '--repos', 'acme-web')
        need(c.row(hid)['branch'] == want, 'retake %d: %r' % (n, c.row(hid)['branch']))
        c.ok('hotfix', 'review', hid, '--mr', 'acme-web!%d' % (80 + n))
    c.ok('hotfix', 'reopen', hid, '--note', 'last')
    need(c.row(hid)['note'].count('(was ') == 3, 'every round keeps its refs: %r' % c.row(hid)['note'])


class Holder:
    """A writer stopped inside its commit by a pre-commit hook that touches a marker and sleeps: it holds the brain lock."""

    def __init__(self, c, args):
        self.c, self.marker = c, os.path.join(c.root, 'hook-ready')
        hook = os.path.join(c.brain, '.git', 'hooks', 'pre-commit')
        write(hook, '#!/bin/sh\ntouch "%s"\nsleep 60\n' % self.marker)
        os.chmod(hook, 0o755)
        self.hook = hook
        env = dict(os.environ, PATH=c.fakebin + os.pathsep + os.environ.get('PATH', ''), HOME=c.env.root, HOTFIX_LOG_TODAY=TODAY, **ID_ENV)
        self.p = subprocess.Popen([sys.executable, '-B', c.env.script, '--brain', c.brain, '--root', c.projects] + args,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=c.cwd_of('hotfix'),
                                  start_new_session=True)
        end = time.monotonic() + 30
        while not os.path.exists(self.marker) and time.monotonic() < end:
            time.sleep(0.05)
        need(os.path.exists(self.marker), 'the writer reached its commit')

    def kill(self):
        os.killpg(self.p.pid, signal.SIGKILL)
        self.p.wait()
        os.remove(self.hook)


@case
def t_orphan_lock_after_kill(c):
    c.init()
    c.add('first')
    h = Holder(c, ['add', '--finding', 'killed mid-write'])
    h.kill()
    need(git(c.brain, 'diff', '--cached', '--name-only') == '', 'nothing staged after the kill')
    need(not os.path.exists(os.path.join(c.brain, '.git', 'index.lock')), 'no index.lock left behind')
    stuck = c.text()
    code, out, err = c.run('hotfix', 'add', '--finding', 'next', extra={'HOTFIX_LOG_LOCK_TIMEOUT': '5'})
    need(code != 75, 'the dead writer\'s lock is not held (no timeout): %d %r' % (code, err))
    need(code == 6 and 'row H-002 is not committed' in err and c.text() == stuck, 'the next write refuses clearly: %d %r' % (code, err))
    write(os.path.join(c.brain, LOG), c.head_text())
    need(c.add('next') == 'H-002', 'after restoring the file the write succeeds')
    c.clean()
    need(git(c.brain, 'diff', '--cached', '--name-only') == '', 'nothing staged')


@case
def t_live_lock_waiter(c):
    c.init()
    c.add('first')
    h = Holder(c, ['add', '--finding', 'holder'])
    before = c.head()
    t0 = time.monotonic()
    code, out, err = c.run('hotfix', 'add', '--finding', 'waiter', extra={'HOTFIX_LOG_LOCK_TIMEOUT': '1'})
    waited = time.monotonic() - t0
    need(code == 75, 'a live lock: exit 75, got %d (%s)' % (code, err))
    need(err.startswith('hotfix-log: brain lock busy after 1.0s') and out == '', 'message and no ID: %r %r' % (err, out))
    need(waited < 20, 'the case takes seconds (%.1fs)' % waited)
    need(c.head() == before and 'waiter' not in c.text(), 'the waiter wrote nothing')
    h.kill()
    write(os.path.join(c.brain, LOG), c.head_text())
    need(c.add('after the holder died') == 'H-002', 'the lock is free again')
    c.clean()



# ---------------------------------------------------------------- 0.30.0 audit C
def docs_tree(c, rels, name='docs'):
    """<root>/<name>: a git repo (upstream = <name>-remote.git); every rel in `rels` ('' = the root) gets the brain's task.md + execute.md."""
    docs = os.path.join(c.root, name)
    for rel in rels:
        for f in ('task.md', 'execute.md'):
            write(os.path.join(docs, rel, f), read(os.path.join(c.brain, f)))
    git(docs, 'init', '-q', '-b', 'main')
    git(docs, 'add', '-A')
    git(docs, 'commit', '-q', '-m', 'init')
    remote = os.path.join(c.root, name + '-remote.git')
    subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', remote], check=True)
    git(docs, 'remote', 'add', 'origin', remote)
    git(docs, 'push', '-q', '-u', 'origin', 'main')
    return docs


def logs_in(top):
    return sorted(os.path.relpath(os.path.join(d, f), top) for d, _, fs in os.walk(top) if '.git' not in d.split(os.sep)
                  for f in fs if f == LOG)


def one_log(c, top, calls, want=LOG):
    """Every call (brain, args) succeeds and the repo ends with exactly one log, `want`; IDs run on in that one file."""
    for i, (brain, args) in enumerate(calls):
        code, out, err = c.run('hotfix', *args, brain=brain)
        need(code == 0, '%s %s: exit %d (%s)' % (os.path.relpath(brain, c.root), ' '.join(args), code, err))
    need(logs_in(top) == [want], 'one log: %r' % logs_in(top))
    ids = [c.ok('hotfix', 'add', '--finding', 'n%d' % i, brain=b).strip() for i, (b, _) in enumerate(calls)]
    need(ids == ['H-%03d' % (i + 1) for i in range(len(calls))], 'one numbering: %r' % ids)
    need(logs_in(top) == [want], 'still one log: %r' % logs_in(top))


@case
def t_one_log_single_folder(c):
    repo = docs_tree(c, ['docs'], 'repo')
    docs = os.path.join(repo, 'docs')
    one_log(c, repo, [(docs, ['init']), (docs, ['init'])], want='docs/' + LOG)
    code, out, err = c.run('hotfix', 'init', brain=repo)
    need(code == 6 and 'is not a documents folder' in err and 'pass the folder you give session-plan as --brain' in err, 'the repo root: %d %r' % (code, err))
    need(logs_in(repo) == ['docs/' + LOG], 'still one log: %r' % logs_in(repo))


@case
def t_one_log_one_module(c):
    docs = docs_tree(c, ['', 'modules/mod-a'])
    one_log(c, docs, [(os.path.join(docs, 'modules', 'mod-a'), ['init']), (docs, ['init']), (os.path.join(docs, 'modules'), ['--module', 'modules/mod-a', 'init'])])


@case
def t_one_log_two_modules(c):
    docs = docs_tree(c, ['', 'modules/mod-a', 'modules/mod-b'])
    one_log(c, docs, [(os.path.join(docs, 'modules', 'mod-a'), ['init']), (os.path.join(docs, 'modules'), ['--module', 'modules/mod-b', 'init']),
                      (docs, ['--module', 'modules/mod-a', 'init']), (os.path.join(docs, 'modules', 'mod-b'), ['list'])])
    bare = docs_tree(c, ['modules/mod-a', 'modules/mod-b'], 'bare')
    code, out, err = c.run('hotfix', 'init', brain=bare)
    need(code == 6 and '--brain %s --module modules/mod-a' % bare in err, 'exact invocation: %d %r' % (code, err))
    code, out, err = c.run('hotfix', '--module', 'modules/mod-a', 'init', brain=bare)
    need(code == 0 and logs_in(bare) == [LOG], 'the named invocation works: %d %r %r' % (code, err, logs_in(bare)))


@case
def t_one_log_session_link(c):
    docs = docs_tree(c, ['', 'modules/mod-a', 'modules/mod-b'])
    link = os.path.join(c.root, 'ai-brain-link')
    os.symlink(os.path.join(docs, 'modules', 'mod-a'), link)
    top = os.path.realpath(docs)
    one_log(c, top, [(link, ['init']), (docs, ['init']), (link, ['list'])])
    need(c.ok('hotfix', 'list', '--json', brain=link) == c.ok('hotfix', 'list', '--json', brain=docs), 'the link reads the same log')


@case
def t_one_log_brain_is_modules_dir(c):
    docs = docs_tree(c, ['', 'modules/mod-a'])
    one_log(c, docs, [(os.path.join(docs, 'modules'), ['init']), (docs, ['init'])])
    bare = docs_tree(c, ['modules/mod-a'], 'bare')
    one_log(c, bare, [(os.path.join(bare, 'modules'), ['init'])])
    two = docs_tree(c, ['modules/mod-a', 'modules/mod-b'], 'two')
    code, out, err = c.run('hotfix', 'init', brain=os.path.join(two, 'modules'))
    need(code == 6 and '--brain %s --module modules/mod-a' % two in err and not logs_in(two), 'several modules: %d %r' % (code, err))


@case
def t_one_log_backstop_ancestor(c):
    repo = docs_tree(c, ['docs'], 'repo')
    docs = os.path.join(repo, 'docs')
    write(os.path.join(repo, LOG), 'stray\n')
    before = c.head(docs)
    code, out, err = c.run('hotfix', 'init', brain=docs)
    need(code == 6 and os.path.join(repo, LOG) in err, 'names the ancestor log: %d %r' % (code, err))
    need(not os.path.exists(os.path.join(docs, LOG)) and c.head(docs) == before, 'nothing created')


@case
def t_one_log_backstop_below(c):
    docs = docs_tree(c, ['', 'modules/mod-a'])
    write(os.path.join(docs, 'modules', 'mod-a', LOG), 'stray\n')
    before = c.head(docs)
    code, out, err = c.run('hotfix', 'init', brain=docs)
    need(code == 6 and 'modules/mod-a/hotfixes.md' in err, 'names the other log: %d %r' % (code, err))
    need(not os.path.exists(os.path.join(docs, LOG)) and c.head(docs) == before, 'nothing created')
    git(docs, 'add', '-A')
    git(docs, 'commit', '-q', '-m', 'tracked stray')
    code, out, err = c.run('hotfix', 'init', brain=docs)
    need(code == 6 and 'modules/mod-a/hotfixes.md' in err, 'a tracked one too: %d %r' % (code, err))


@case
def t_one_log_sibling_project_allowed(c):
    repo = docs_tree(c, ['proj-a', 'proj-b'], 'repo')
    write(os.path.join(repo, 'proj-b', LOG), 'another project\n')
    code, out, err = c.run('hotfix', 'init', brain=os.path.join(repo, 'proj-a'))
    need(code == 0, 'a sibling tree log is not ours: %d %r' % (code, err))
    need(logs_in(repo) == ['proj-a/' + LOG, 'proj-b/' + LOG], 'each its own: %r' % logs_in(repo))
    need(read(os.path.join(repo, 'proj-b', LOG)) == 'another project\n', 'the sibling log untouched')


@case
def t_module_flag_disagrees(c):
    docs = docs_tree(c, ['', 'modules/mod-a', 'modules/mod-b'])
    before = c.head(docs)
    code, out, err = c.run('hotfix', '--module', 'modules/mod-b', 'init', brain=os.path.join(docs, 'modules', 'mod-a'))
    need(code == 6 and 'disagrees' in err and 'modules/mod-a' in err, 'exit 6: %d %r' % (code, err))
    need(logs_in(docs) == [] and c.head(docs) == before, 'nothing written')
    code, out, err = c.run('hotfix', '--module', 'modules/mod-a', 'init', brain=os.path.join(docs, 'modules', 'mod-a'))
    need(code == 0, 'the same module agrees: %d %r' % (code, err))


@case
def t_not_a_documents_folder(c):
    repo = docs_tree(c, ['docs'], 'repo')
    os.makedirs(os.path.join(repo, 'docs', 'handoffs'))
    empty = os.path.join(c.root, 'empty')
    os.makedirs(empty)
    for brain in (repo, os.path.join(repo, 'docs', 'handoffs'), empty):
        for args in (['init'], ['list']):
            code, out, err = c.run('hotfix', *args, brain=brain)
            need(code == 6 and '%s is not a documents folder (no task.md, execute.md or modules/)' % os.path.realpath(brain) in err,
                 '%s %s: %d %r' % (brain, args[0], code, err))
    need(logs_in(repo) == [], 'nothing written')


def stuck_take(c):
    """HEAD has H-001 (and H-002) pending; the working copy has H-001 as a killed `take` leaves it."""
    c.init()
    c.add('first')
    c.add('second')
    good = c.head_text()
    row = next(x for x in good.split('\n') if x.startswith('| H-001'))
    taken = row.replace('| — | — | — | ☐ pending |', '| acme-web | hotfix/H-001-first | — | 🔄 in progress |')
    need(taken != row, 'fixture')
    write(os.path.join(c.brain, LOG), good.replace(row, taken))
    return good, c.text()


@case
def t_interrupted_take_refused(c):
    good, stuck = stuck_take(c)
    before = c.head()
    for args in (['take', 'H-001', '--repos', 'acme-web'], ['review', 'H-001', '--mr', 'acme-web!1'], ['discard', 'H-001', '--reason', 'r'],
                 ['to-planner', 'H-001', '--note', 'n']):
        code, out, err = c.run('hotfix', *args)
        need(code == 6 and out == '', '%s: exit 6, got %d %r' % (args[0], code, out))
        need('H-001' in err and 'differs from the committed copy' in err and 'still in the file' in err, '%s message: %r' % (args[0], err))
        need('git -C %s checkout -- hotfixes.md' % os.path.realpath(c.brain) in err, 'restore command: %r' % err)
        need('is ☐ pending' not in err and 'in progress' not in err, 'no misleading state message: %r' % err)
        need(c.text() == stuck and c.head() == before, '%s: file byte-identical, HEAD unchanged' % args[0])
    write(os.path.join(c.brain, LOG), good)
    c.ok('hotfix', 'take', 'H-001', '--repos', 'acme-web')
    need(c.row('H-001')['state'] == 'in_progress', 'restoring the file recovers')


@case
def t_stale_cells_other_row_preserved(c):
    good, stuck = stuck_take(c)
    c.ok('hotfix', 'take', 'H-002', '--repos', 'acme-api')
    need(c.row('H-002')['state'] == 'in_progress', 'the other row moved')
    need(next(x for x in c.head_text().split('\n') if x.startswith('| H-001')) == next(x for x in good.split('\n') if x.startswith('| H-001')),
         'H-001 in HEAD is as it was')
    need('hotfix/H-001-first' in c.text(), 'the stale line is still in the file')
    need(c.add('third') == 'H-003', 'add still works')
    st = git(c.brain, 'status', '--porcelain')
    need(st == 'M hotfixes.md' or st == ' M hotfixes.md', 'only the foreign edit stays uncommitted: %r' % st)


@case
def t_was_marker_not_forged(c):
    hid = c.in_review()
    base = 'hotfix/H-001-total-leaves-out-vat'
    c.ok('hotfix', 'reopen', hid, '--note', 'fake (was %s-2 · acme-web!1) and (was x | y) end' % base)
    note = c.row(hid)['note']
    need(note.count('(was ') == 1, 'only the real history is a marker: %r' % note)
    need('[was %s-2 · acme-web!1]' % base in note and '[was x | y]' in note and '(was x' not in note, 'a typed marker keeps its brackets balanced: %r' % note)
    need('%s-2' % base in note and 'acme-web!1' in note and 'x | y' in note and 'end' in note, 'the words are kept: %r' % note)
    c.ok('hotfix', 'take', hid, '--repos', 'acme-web')
    need(c.row(hid)['branch'] == base + '-2', 'numbering follows the real history: %r' % c.row(hid)['branch'])
    c.ok('hotfix', 'review', hid, '--mr', 'acme-web!5')
    c.ok('hotfix', 'discard', hid, '--reason', 'dup (was %s · acme-web!9)' % base)
    need(c.row(hid)['note'].count('(was ') == 0, 'discard text is neutral too: %r' % c.row(hid)['note'])
    c.ok('hotfix', 'reopen', hid, '--note', 'back')
    need(c.row(hid)['note'].count('(was ') == 1, 'history: %r' % c.row(hid)['note'])


@case
def t_module_path_refused(c):
    docs = docs_tree(c, ['modules/mod-a', 'modules/mod-b'])
    before = c.head(docs)
    for bad in ('../x', 'modules/mod-a/../mod-b', os.path.join(docs, 'modules', 'mod-a'), '..'):
        code, out, err = c.run('hotfix', '--module', bad, 'init', brain=docs)
        need(code == 6 and '--module' in err and 'must be' in err, '%r: exit 6, got %d %r' % (bad, code, err))
        need(not os.path.exists(os.path.join(docs, LOG)) and c.head(docs) == before, '%r: nothing written' % bad)
    code, out, err = c.run('hotfix', '--module', 'modules/mod-a', 'init', brain=docs)
    need(code == 0, 'a plain module name still works: %d %r' % (code, err))


# ---------------------------------------------------------------- 0.30.0 fourth round: resolver rule, empty commits, cells, races
import threading


def real_names(top):
    return sorted(os.listdir(top))


@case
def t_resolver_case_insensitive_modules(c):
    docs = docs_tree(c, ['', 'modules/mod-a'])
    up = os.path.join(docs, 'Modules', 'mod-a')
    if not os.path.isdir(up):
        return  # a case-sensitive disk has no second spelling to test
    need('modules' in real_names(docs) and 'Modules' not in real_names(docs), 'fixture: the folder is `modules` on disk')
    code, out, err = c.run('hotfix', 'init', brain=up)
    need(code == 0 and 'created' in err + out, 'init through the other spelling: %d %r' % (code, err))
    need(logs_in(docs) == [LOG], 'the log is at the documents root, not in the module: %r' % logs_in(docs))
    need(git(docs, 'status', '--porcelain', '--untracked-files=all') == '', 'tree clean: %r' % git(docs, 'status', '--porcelain'))
    need(git(docs, 'ls-files') .count(LOG) == 1 and git(docs, 'ls-files', '--', LOG) == LOG, 'one tracked log')
    need(c.ok('hotfix', 'add', '--finding', 'via Modules', brain=up).strip() == 'H-001', 'add through it')
    need(c.ok('hotfix', 'add', '--finding', 'via docs', brain=docs).strip() == 'H-002', 'the canonical spelling shares the log')
    need(c.ok('hotfix', 'list', '--json', brain=up) == c.ok('hotfix', 'list', '--json', brain=docs), 'same log both ways')
    c.clean(docs)
    docs2 = docs_tree(c, ['', 'modules/mod-a'], 'docs2')
    c.ok('hotfix', 'init', brain=docs2)
    need(c.ok('hotfix', 'add', '--finding', 'x', brain=os.path.join(docs2, 'Modules', 'mod-a')).strip() == 'H-001', 'canonical first, other spelling later')
    need(logs_in(docs2) == [LOG], 'still one log: %r' % logs_in(docs2))


def git_shim(c, hide):
    """A `git` first in PATH that answers `diff --cached --quiet` with 0 (nothing staged): the empty commit a stubborn index produces."""
    real = shutil.which('git')
    d = os.path.join(c.root, 'shim')
    write(os.path.join(d, 'git'), '#!/bin/sh\ncase " $* " in *"%s"*) exit 0;; esac\nexec %s "$@"\n' % (hide, real))
    os.chmod(os.path.join(d, 'git'), 0o755)
    return {'PATH': d + os.pathsep + c.fakebin + os.pathsep + os.environ.get('PATH', '')}


@case
def t_init_empty_commit_cleans_up(c):
    before = c.head()
    code, out, err = c.run('hotfix', 'init', extra=git_shim(c, ' diff --cached --quiet'))
    need(code != 0, 'an init whose commit is empty must not exit 0: %d %r %r' % (code, out, err))
    need('nothing was committed' in err and 'created' not in err + out, 'says so, never claims it created the log: %r' % err)
    need(not os.path.exists(os.path.join(c.brain, LOG)), 'the file it created is gone')
    need(git(c.brain, 'status', '--porcelain', '--untracked-files=all') == '' and git(c.brain, 'diff', '--cached', '--name-only') == '', 'nothing staged, tree clean')
    need(c.head() == before, 'HEAD unchanged')
    c.init()
    need(c.add() == 'H-001', 'a normal init and add afterwards')


@case
def t_resolver_unrelated_modules_folder(c):
    for outer in (False, True):
        top = os.path.join(c.root, 'x%d' % outer)
        docs = os.path.join(top, 'modules', 'proj', 'docs')
        for f in ('task.md', 'execute.md'):
            write(os.path.join(docs, f), read(os.path.join(c.brain, f)))
        git(docs, 'init', '-q', '-b', 'main')
        git(docs, 'add', '-A')
        git(docs, 'commit', '-q', '-m', 'init')
        if outer:
            write(os.path.join(top, 'README'), 'outer\n')
            git(top, 'init', '-q', '-b', 'main')
            git(top, 'add', 'README')
            git(top, 'commit', '-q', '-m', 'outer')
        need(c.ok('hotfix', 'init', brain=docs) is not None and c.ok('hotfix', 'add', '--finding', 'k', brain=docs).strip() == 'H-001', 'init and add outer=%s' % outer)
        need(logs_in(top) == ['modules/proj/docs/' + LOG], 'the log stays in the docs folder, outer=%s: %r' % (outer, logs_in(top)))
        need(git(docs, 'status', '--porcelain') == '', 'docs clean')
        if outer:
            need(git(top, 'log', '--oneline').count('\n') == 0 and not os.path.exists(os.path.join(top, LOG)), 'the outer repo was not touched')


@case
def t_resolver_module_without_plan(c):
    docs = docs_tree(c, ['', 'modules/a'])
    write(os.path.join(docs, 'modules', 'c', 'notes.md'), 'no plan\n')
    before = c.head(docs)
    for args in (['init'], ['add', '--finding', 'z'], ['list']):
        code, out, err = c.run('hotfix', *args, brain=os.path.join(docs, 'modules', 'c'))
        need(code == 6 and 'is not a documents folder' in err and 'cannot tell your session' not in err, '%s: %d %r' % (args[0], code, err))
    need(logs_in(docs) == [] and c.head(docs) == before, 'nothing written')


@case
def t_resolver_nested_modules_outermost(c):
    docs = docs_tree(c, ['', 'modules/a', 'modules/a/modules/b'])
    b = os.path.join(docs, 'modules', 'a', 'modules', 'b')
    c.ok('hotfix', 'init', brain=b)
    need(logs_in(docs) == [LOG], 'from the inner module the root is the outermost docs folder: %r' % logs_in(docs))
    need(c.ok('hotfix', 'add', '--finding', 'q', brain=os.path.join(docs, 'modules', 'a')).strip() == 'H-001', 'the outer module shares it')
    need(c.ok('hotfix', 'list', '--json', brain=b) == c.ok('hotfix', 'list', '--json', brain=docs), 'same log from b and from docs')
    c.clean(docs)


def hand_row(c, hid, finding, state='☐ pending'):
    """Commit (and push) a row typed by hand, bytes and all, as a person or another tool could."""
    t = c.text().replace('Last ID: H-%03d' % (int(hid[2:]) - 1), 'Last ID: ' + hid)
    row = '| %s | %s | o | 2026-12-19 | — | — | — | %s | |' % (hid, finding, state)
    write(os.path.join(c.brain, LOG), t.replace('\n\n## Details', '\n' + row + '\n\n## Details', 1))
    git(c.brain, 'commit', '-qam', 'hand ' + hid)
    git(c.brain, 'push', '-q')


@case
def t_list_strips_control_bytes(c):
    c.init()
    bad = 'f\x1b]0;PWNED\x07x\x1b[2J‮evil⁦ \x9b31m cr\rX'
    hand_row(c, 'H-001', bad)
    out = c.ok('hotfix', 'list')
    need(not any(ch in out for ch in '\x1b\x07\r\x9b‮⁦'), 'no control byte or direction mark reaches the terminal: %r' % out)
    need('H-001' in out and 'PWNED' in out and 'evil' in out, 'the words stay: %r' % out)
    js = json.loads(c.ok('hotfix', 'list', '--json'))
    need(js['rows'][0]['id'] == 'H-001', '--json stays valid JSON: %r' % js['rows'])


@case
def t_add_strips_bidi_from_cells(c):
    c.init()
    f = 'a‮b⁦c‏d‬'
    c.ok('hotfix', 'add', '--finding', f, '--by', 'x‪y⁩')
    line = c.table_lines()[0]
    need(not any(ch in line for ch in '‪‬‮⁦⁩‏'), 'no direction mark in the cells: %r' % line)
    need(c.row('H-001')['finding'] == 'abcd' and c.row('H-001')['by'] == 'xy', 'the words stay: %r' % c.row('H-001'))
    need(f in c.text().split('## Details')[1], 'the Details block keeps the dictated text')
    c.ok('hotfix', 'to-planner', 'H-001', '--note', 'n‮ote')
    need(c.row('H-001')['note'] == 'note', 'notes too: %r' % c.row('H-001')['note'])


@case
def t_sync_with_one_stale_row(c):
    c.init()
    for i in (1, 2, 3):
        c.add('row %d' % i)
        c.ok('hotfix', 'take', 'H-%03d' % i, '--repos', 'acme-web')
        c.ok('hotfix', 'review', 'H-%03d' % i, '--mr', 'acme-web!%d' % (80 + i))
        c.state(80 + i, 'merged')
    c.forge_setup()
    good = c.text()
    stale = good.replace('| row 2 |', '| row 2 EDITED by hand |')
    need(stale != good, 'fixture')
    write(os.path.join(c.brain, LOG), stale)
    before = c.head()
    code, out, err = c.run('hotfix', 'sync')
    need(code == 6 and 'H-002' in err and 'differs from the committed copy' in err, 'one stale row: the whole sync is refused, naming it: %d %r' % (code, err))
    need(c.text() == stale and c.head() == before, 'nothing half-written: the file is byte-identical, HEAD unchanged')
    need([r['state'] for r in c.listing()['rows']] == ['in_review'] * 3, 'no row closed')
    write(os.path.join(c.brain, LOG), good)
    c.ok('hotfix', 'sync')
    need([r['state'] for r in c.listing()['rows']] == ['closed'] * 3, 'after the restore all three close')
    c.clean()


def planner_clone(c):
    pb = os.path.join(c.projects, 'acme-planner', 'ai-brain')
    os.makedirs(os.path.dirname(pb))
    subprocess.run(['git', 'clone', '-q', c.remote, pb], check=True, capture_output=True, env=dict(os.environ, **ID_ENV))
    git(pb, 'config', 'adcm.root', c.projects)
    git(pb, 'config', 'adcm.projectRoot', c.root)
    return pb


@case
def t_planner_clone_stale_row_remote_ahead(c):
    c.init()
    pb = planner_clone(c)
    need(c.add('hotfix side') == 'H-001', 'the remote moves ahead')
    good = read(os.path.join(pb, LOG))
    stale = good.replace('Last ID: H-000', 'Last ID: H-002').replace('\n\n## Details', '\n| H-002 | typed by hand | o | %s | — | — | — | ☐ pending | |\n\n## Details' % TODAY, 1)
    write(os.path.join(pb, LOG), stale)
    before = c.head(pb)
    code, out, err = c.run('planner', 'add', '--finding', 'planner side', session='acme-planner', brain=pb)
    need(code == 6 and 'row H-002 is not committed' in err, 'the stale row refuses the write: %d %r' % (code, err))
    need(read(os.path.join(pb, LOG)) == stale and c.head(pb) == before, 'file byte-identical, no commit')
    write(os.path.join(pb, LOG), good)
    need(c.ok('planner', 'add', '--finding', 'planner side', session='acme-planner', brain=pb).strip() == 'H-002', 'after restoring, the retry integrates the remote and adds')
    c.clean(pb)
    need(git(pb, 'status', '-sb').split('\n')[0] == '## main...origin/main', 'not diverged: %r' % git(pb, 'status', '-sb'))
    need(sorted(r['id'] for r in c.listing(brain=pb)['rows']) == ['H-001', 'H-002'], 'both rows, no stale one')


@case
def t_offline_then_stale_second_write(c):
    c.init()
    gone = c.remote + '.gone'
    os.rename(c.remote, gone)
    code, out, err = c.run('hotfix', 'add', '--finding', 'offline one')
    need(code == 1 and out.strip() == 'H-001', 'offline: kept locally: %d %r' % (code, out))
    good = c.text()
    stale = good.replace('Last ID: H-001', 'Last ID: H-002').replace('\n\n## Details', '\n| H-002 | typed by hand | o | %s | — | — | — | ☐ pending | |\n\n## Details' % TODAY, 1)
    write(os.path.join(c.brain, LOG), stale)
    before = c.head()
    code, out, err = c.run('hotfix', 'add', '--finding', 'second')
    need(code == 6 and out == '' and 'row H-002 is not committed' in err, 'a stale row, still offline: exit 6: %d %r' % (code, err))
    need(c.text() == stale and c.head() == before, 'untouched')
    os.rename(gone, c.remote)
    write(os.path.join(c.brain, LOG), good)
    need(c.add('clean write') == 'H-002', 'a clean write goes through')
    need(git(c.brain, 'rev-list', '--count', 'origin/main..HEAD') == '0', 'it pushed the offline commit too')
    git(c.other, 'pull', '-q')
    need([r['id'] for r in c.listing(brain=c.other)['rows']] == ['H-001', 'H-002'], 'the remote has both')


@case
def t_three_writers_race(c):
    c.init()
    third = os.path.join(c.root, 'third')
    subprocess.run(['git', 'clone', '-q', c.remote, third], check=True, capture_output=True, env=dict(os.environ, **ID_ENV))
    git(c.other, 'pull', '-q')
    clones = [c.brain, c.other, third]
    results, lock = [], threading.Lock()

    def worker(brain):
        mine = []
        for step in range(7):
            if step in (2, 4, 6) and mine:
                hid, kind = mine.pop(), 'take'
                code, out, err = c.run('hotfix', 'take', hid, '--repos', 'acme-web', brain=brain)
            else:
                code, out, err = c.run('hotfix', 'add', '--finding', 'w%s-%d' % (os.path.basename(brain), step), brain=brain)
                kind, hid = 'add', out.strip().splitlines()[-1] if out.strip() else None
                if code == 0:
                    mine.append(hid)
            with lock:
                results.append((brain, kind, hid, code, err))
    ts = [threading.Thread(target=worker, args=(b,)) for b in clones]
    [t.start() for t in ts]
    [t.join() for t in ts]
    need(len(results) == 21, '21 writes ran: %d' % len(results))
    need(all(r[3] in (0, 3) for r in results), 'every exit is 0 or 3: %r' % [r[3:] for r in results if r[3] not in (0, 3)])
    for b in clones:
        git(b, 'pull', '-q')
    rows = {r['id']: r for r in c.listing()['rows']}
    adds = sorted(r[2] for r in results if r[1] == 'add' and r[3] == 0)
    need(adds == sorted(set(adds)), 'every ID handed out is distinct: %r' % adds)
    need(all(h in rows for h in adds), 'every exit-0 add is in the remote: %r vs %r' % (adds, sorted(rows)))
    need(sorted(rows) == ['H-%03d' % (i + 1) for i in range(len(rows))] and len(rows) == len(adds), 'IDs are consecutive and nothing extra landed: %r' % sorted(rows))
    for brain, kind, hid, code, err in results:
        if kind == 'take' and code == 0:
            need(rows[hid]['state'] == 'in_progress', 'an exit-0 take is in the remote: %s' % hid)
    for b in clones:
        need(git(b, 'status', '--porcelain') == '' and read(os.path.join(b, LOG)) == c.head_text(b), 'clone clean and equal to HEAD: %s' % b)
        need(git(b, 'rev-list', '--count', 'origin/main..HEAD') == '0', 'nothing left unpushed: %s' % b)


# ---------------------------------------------------------------- 0.30.0 audit: the five Minor findings
@case
def t_restore_hint_survives_spaces(c):
    c2 = C(c.env, 'dir with space')
    c2.init()
    c2.add('first')
    good = c2.text()
    lines = good.split('\n')
    i = max(n for n, ln in enumerate(lines) if ln.startswith('| H-')) + 1
    lines.insert(i, lines[i - 1].replace('H-001', 'H-006'))
    write(os.path.join(c2.brain, LOG), '\n'.join(lines))
    code, out, err = c2.run('hotfix', 'add', '--finding', 'x')
    need(code == 6 and 'row H-006 is not committed' in err, 'refused: %d %r' % (code, err))
    m = re.search(r'with `([^`]*)`', err)
    need(bool(m), 'the message carries a command: %r' % err)
    p = subprocess.run(['sh', '-c', m.group(1)], capture_output=True, text=True, env=dict(os.environ, **ID_ENV))
    need(p.returncode == 0, 'the printed command runs in a shell: %r %r' % (m.group(1), p.stderr))
    need(c2.text() == good, 'the file is restored')
    need(c2.add('after') == 'H-002', 'the retried command works')
    stuck = c2.head_text()
    taken = stuck.replace('| ☐ pending |', '| 🔄 in progress |', 1)
    write(os.path.join(c2.brain, LOG), taken)
    code, out, err = c2.run('hotfix', 'take', 'H-001', '--repos', 'acme-web')
    m = re.search(r'with `([^`]*)`', err)
    need(code == 6 and 'differs from the committed copy' in err and bool(m), 'the second refusal: %d %r' % (code, err))
    p = subprocess.run(['sh', '-c', m.group(1)], capture_output=True, text=True, env=dict(os.environ, **ID_ENV))
    need(p.returncode == 0 and c2.text() == stuck, 'the second command restores too: %r' % p.stderr)


@case
def t_stale_session_plan_refused(c):
    rel = subprocess.run(['git', '-C', HERE, 'rev-parse', '--show-prefix'], capture_output=True, text=True).stdout.strip()
    old = subprocess.run(['git', '-C', HERE, 'show', '194bc7a:' + rel + 'session_plan.py'], capture_output=True)
    if old.returncode:
        print('SKIP stale-session-plan-refused: 0.29.0 (194bc7a) is not in this checkout')
        return
    d = os.path.join(c.root, 'stale scripts')
    os.makedirs(d)
    for f in os.listdir(HERE):
        if f.endswith('.py'):
            shutil.copy(os.path.join(HERE, f), d)
    with open(os.path.join(d, 'session_plan.py'), 'wb') as fh:
        fh.write(old.stdout)
    script = c.env.script
    shutil.copy(script, os.path.join(d, 'hotfix_log.py'))  # the script under test, with a stale sibling
    c.env.script = os.path.join(d, 'hotfix_log.py')
    try:
        for args in (['init'], ['add', '--finding', 'x'], ['take', 'H-001', '--repos', 'acme-web'], ['sync'], ['sync', '--dry-run'],
                     ['list'], ['list', '--json'], ['wave', 'H-001', 'W1'], ['--help']):
            code, out, err = c.run('hotfix', *args)
            need(code == 6 and out == '', '%s: exit 6, no stdout: %d %r' % (args[0], code, out))
            need('Traceback' not in err and 'AttributeError' not in err and len(err.strip().splitlines()) == 1, '%s: one line, no traceback: %r' % (args[0], err))
            need('session_plan.py' in err and 'predates 0.30.0' in err and 'renovate' in err, '%s: names the stale copy: %r' % (args[0], err))
    finally:
        c.env.script = script
    need(not os.path.exists(os.path.join(c.brain, LOG)), 'nothing was written')


@case
def t_hand_edit_row_outside_table(c):
    def stray(t):
        lines = t.split('\n')
        i = next(k for k, x in enumerate(lines) if x == '## Details')
        row = next(x for x in lines if x.startswith('| H-001')).replace('H-001', 'H-009')
        lines.insert(i, row)
        lines.insert(i, '')
        return '\n'.join(lines)
    text = hand_edit(c, stray)
    n = next(k for k, x in enumerate(text.split('\n')) if x.startswith('| H-009')) + 1
    err = refused_at_line(c, text, 'row outside the table')
    need('hotfixes.md:%d:' % n in err and 'blank' in err, 'names the line and the rule: %r' % err)
    before = c.head()
    code, out, err = c.run('hotfix', 'list')
    need(code == 6 and 'hotfixes.md:%d:' % n in err, 'list refuses too: %d %r' % (code, err))
    code, _, err = c.run('hotfix', 'add', '--finding', 'x')
    need(code == 6 and c.text() == text and c.head() == before, 'a write refuses and leaves the file as it was')
    write(os.path.join(c.brain, LOG), '\n'.join(x for x in text.split('\n') if not x.startswith('| H-009')))
    need(c.add('after the cleanup') == 'H-004', 'removing the line recovers')


@case
def t_details_may_contain_row_shaped_text(c):
    c.init()
    c.add('first', 'hotfix', '--detail', 'Log excerpt:\n```\n| H-009 | not a row | x | 2026-12-19 | — | — | — | ☐ pending | |\n```')
    c.add('second')
    t = c.text()
    need('| H-009 | not a row' in t.split('## Details')[1], 'the row-shaped text sits in Details')
    need([r['id'] for r in c.listing()['rows']] == ['H-001', 'H-002'], 'list ignores it')
    c.ok('hotfix', 'take', 'H-002', '--repos', 'acme-web')
    need(c.add('third') == 'H-003', 'writes keep working')
    c.clean()


# ---------------------------------------------------------------- prompt
def page_prompt(c, brain, module=None):
    """`hotfix` of the blob of a page the sibling prompts-regen.py renders for `brain` (as session-plan reads it, HOME = the case's)."""
    tools = os.path.dirname(os.path.abspath(c.env.script))
    out = os.path.join(c.root, 'prompts.html')
    if os.path.isfile(out):
        os.remove(out)
    p = subprocess.run([sys.executable, '-B', os.path.join(tools, 'prompts-regen.py'), 'W1', out, '--brain', brain, '--init', '--project', 'Acme']
                      + (['--module', module] if module else []), capture_output=True, text=True, cwd=c.projects,
                       env=dict(os.environ, HOME=os.path.realpath(c.env.root), **ID_ENV))
    need(p.returncode == 0, 'prompts-regen: %s %s' % (p.stdout, p.stderr))
    return json.loads(re.search(r'<script type="application/json" id="prompts-data">(.*?)</script>', read(out), re.S).group(1))['hotfix']


def home(c):
    return {'HOME': os.path.realpath(c.env.root)}  # the temp folder sits behind a link on macOS: tilde needs the real one


def same_as_page(c, brain, module=None, cwd=None):
    args = (['--module', module] if module else []) + ['prompt']
    data = json.loads(c.ok('none', *args, '--json', brain=brain, cwd=cwd, extra=home(c)))
    page = page_prompt(c, brain, module)
    need(sorted(data) == ['brain', 'cwd', 'launch', 'log', 'module', 'name', 'prompt', 'repos'], 'keys: %r' % sorted(data))
    need({k: data[k] for k in ('name', 'launch', 'prompt')} == page, 'not the page\'s bytes: %r / %r' % (data['prompt'][:200], page['prompt'][:200]))
    plain = c.ok('none', *args, brain=brain, cwd=cwd, extra=home(c))
    need(plain == 'LAUNCH: %s\n\n```text\n%s\n```\n' % (page['launch'], page['prompt']), 'plain output: %r' % plain[:300])
    need('SESSION: acme-hotfix · cwd %s ' % data['cwd'] in data['prompt'] and 'BRAIN: %s\n' % data['brain'] in data['prompt'], 'cwd and brain')
    return data


@case
def t_prompt_equals_page(c):
    c.init()
    head = c.head()
    data = same_as_page(c, c.brain, cwd=c.root)
    need(data['cwd'].endswith('/projects/acme-hotfix') and data['brain'] == '~/c/ai/ai-brain', 'resolved: %r' % data)
    need(data['module'] is None and data['log'] is True, 'module and log: %r' % data)
    need(data['repos'] == ['acme-api', 'acme-web'] and '(%s)' % ', '.join(data['repos']) in data['prompt'], 'repos: %r' % data['repos'])
    need(same_as_page(c, c.brain, cwd=c.cwd_of('dev1'))['prompt'] == data['prompt'], 'any cwd, a dev folder too')
    need(c.head() == head, 'nothing committed')
    c.clean()


@case
def t_prompt_equals_page_module(c):
    docs = module_docs(c)
    data = same_as_page(c, docs, 'modules/mod-a')
    need(data['module'] == 'modules/mod-a' and data['log'] is False, 'module: %r' % data)
    need('hotfix-log --brain %s --module modules/mod-a' % data['brain'] in data['prompt'], 'the module in the commands')
    pointed = json.loads(c.ok('none', 'prompt', '--json', brain=os.path.join(docs, 'modules', 'mod-a'), extra=home(c)))
    need(pointed == data, 'a module folder as --brain: %r' % pointed)
    code, out, err = c.run('none', 'prompt', brain=docs)
    need(code == 6 and '--module modules/mod-a' in err and not out, 'two modules and no --module: %d %r' % (code, err))


@case
def t_prompt_no_lane(c):
    k = C(c.env, 'nolane', lane=False)
    code, out, err = k.run('none', 'prompt')
    need(code == 6 and not out and err == 'hotfix-log: no hotfix session in the plan\n', 'plain: %d %r %r' % (code, out, err))
    code, out, err = k.run('none', 'prompt', '--json')
    need(code == 0 and out == 'null\n' and not err, 'json: %d %r %r' % (code, out, err))


@case
def t_prompt_without_log(c):
    code, out, err = c.run('none', 'prompt')
    need(code == 0 and out.startswith('LAUNCH: /model fable') and 'SESSION: acme-hotfix' in out, 'printed: %d %r %r' % (code, out[:200], err))
    need(err == 'hotfix-log: no hotfixes.md yet (run `hotfix-log init`)\n', 'the init line: %r' % err)
    need(json.loads(c.ok('none', 'prompt', '--json'))['log'] is False, 'log false')
    need(not os.path.exists(os.path.join(c.brain, LOG)), 'nothing written')
    c.clean()


@case
def t_prompt_plan_errors(c):
    path = os.path.join(c.brain, 'task.md')
    write(path, read(path).replace('| acme-dev2 |', '| acme-hotfix |'))
    for args in (('prompt',), ('prompt', '--json')):
        code, out, err = c.run('none', *args)
        need(code == 6 and not out and 'the plan has errors (run session-plan --check)' in err and 'Traceback' not in err,
             'refused: %d %r %r' % (code, out[:100], err))


@case
def t_prompt_missing_sibling(c):
    tools = os.path.join(c.root, 'tools')
    shutil.copytree(os.path.dirname(os.path.abspath(c.env.script)), tools, ignore=shutil.ignore_patterns('__pycache__'))
    c.env.script = os.path.join(tools, 'hotfix_log.py')
    for name in ('hotfix-prompt.tmpl', 'prompts-regen.py'):
        os.remove(os.path.join(tools, name))
        code, out, err = c.run('none', 'prompt')
        need(code == 1 and not out and name in err and 'renovate-check --copy-scripts' in err and len(err.strip().splitlines()) == 1,
             '%s: %d %r' % (name, code, err))


# ---------------------------------------------------------------- runner
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--script', default=os.path.join(HERE, 'hotfix_log.py'))
    ap.add_argument('--only')
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--mutation', action='store_true')
    a = ap.parse_args()
    if a.mutation:
        print('SKIP mutation: not applicable')
        print('0/0 passed')
        return 0
    selected = [(n, f) for n, f in CASES if not a.only or a.only in n]
    passed = 0
    top = tempfile.mkdtemp(prefix='hotfix-log-selftest-')
    for name, fn in selected:
        class E:
            pass
        e = E()
        e.root, e.script = os.path.join(top, name), a.script
        os.makedirs(e.root)
        try:
            if not os.path.isfile(a.script):
                raise AssertionError('script not found: %s' % a.script)
            fn(C(e, 'c'))
            passed += 1
            print('PASS ' + name)
        except Exception as exc:  # noqa: BLE001
            print('FAIL %s: %s: %s' % (name, type(exc).__name__, str(exc)[:600]))
    if not a.keep:
        shutil.rmtree(top, ignore_errors=True)
    print('%d/%d passed' % (passed, len(selected)))
    return 0 if passed == len(selected) else 1


if __name__ == '__main__':
    sys.exit(main())
