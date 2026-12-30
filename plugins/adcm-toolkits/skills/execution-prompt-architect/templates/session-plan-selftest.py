#!/usr/bin/env python3
"""session-plan-selftest - behavioural tests for session_plan.py (stdlib only).

Usage: python3 session-plan-selftest.py [--script PATH] [--only SUBSTR] [--keep] [--mutation]

One temp container per case (`projects/` with two main clones + `ai/ai-brain` with task.md, execute.md and
timeframe-plan.md); the script runs as a subprocess. Prints `PASS|FAIL|SKIP <case>`, then `N/N passed`;
exit 1 on any FAIL. --keep leaves the temp containers; --mutation is accepted and skipped.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))

SESSIONS = [('acme-base', 'Boilerplate', 'acme-api, acme-web', 'main', 'acme'),
            ('acme-quoter', 'Quoter engine', 'acme-api', 'own', 'acme-quoter'),
            ('acme-docs', 'Docs lane', '—', '—', '—')]
MILESTONES = [('H1', 'Stable base', 'W1, W2 merged'), ('H2', 'Integrated', 'W3-W5 merged'), ('H3', 'Release', 'W6 merged')]
# id, glyph, session, milestone, deps, duration
WAVES = [('W1', '✅', 'acme-base', 'H1', '—', 2), ('W2', '☐', 'acme-quoter', 'H1', '—', 1),
         ('W3', '☐', 'acme-quoter', 'H2', 'W1', 2), ('W4', '☐', 'acme-base', 'H2', 'W1', 1),
         ('W5', '☐', 'acme-docs', 'H2', '—', 1), ('W6', '☐', 'acme-base', 'H3', 'W3, W4', 1)]


def prompt(wid, phase, body, claim=False):
    if claim:  # the 0.28.0 phase-a CLAIM step
        body += '\nCLAIM: session-plan --brain /acme/ai-brain --claim %s --plan <fp>' % wid
    return '### %s · %s — Title — ☐ pending\n\n```text\nStart a clean session in EXECUTION mode — Acme · Wave %s · PHASE %s (x)\n%s\n```\n' % (
        wid, phase, wid, phase, body)


def make(root, waves=WAVES, sessions=SESSIONS, milestones=MILESTONES, max_sessions=3, exec_session=None,
         task_columns=True, s7=None, clones=('acme-api', 'acme-web'), durations=True, extra_dirs=(), env_rows=None):
    """Create the container under `root`; returns the brain path."""
    projects = os.path.join(root, 'projects')
    os.makedirs(projects, exist_ok=True)
    for c in clones:
        os.makedirs(os.path.join(projects, c))
    for d in extra_dirs:
        os.makedirs(os.path.join(projects, d))
    brain = os.path.join(root, 'ai', 'ai-brain')
    os.makedirs(brain)
    head = '| Status | Wave | Tasks | Gate | Skills to load | Base branch | %sDepends on |\n|---|---|---|---|---|---|%s---|\n' % (
        'Session | Milestone | ' if task_columns else '', '---|---|' if task_columns else '')
    rows = ''.join('| %s | **%s** | T-%s-1 | — | acme-ctx | main | %s%s |\n' % (
        g, w, w, ('%s | %s | ' % (s, m)) if task_columns else '', d) for w, g, s, m, d, _ in waves)
    with open(os.path.join(brain, 'task.md'), 'w', encoding='utf-8') as fh:
        fh.write('# Acme — Task tracker\n\n## Wave map\n\n' + head + rows + '\n## Logbook\n')
    erows = ''.join('| **%s** | T-%s-1 | — | acme-ctx | main | %s | %s | %s |\n' % (
        w, w, (exec_session or {}).get(w, s), m, d) for w, g, s, m, d, _ in waves)
    sec5 = '## 5. Wave map (identity)\n\n| Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |\n|---|---|---|---|---|---|---|---|\n' + erows
    if sessions is not None:
        sec5 += '\n> **Max sessions:** %s\n' % max_sessions if max_sessions is not None else '\n'
        sec5 += '\n### Sessions\n\n| Session | Goal | Repos | Workspace | Preview |\n|---|---|---|---|---|\n' + ''.join(
            '| %s | %s | %s | %s | %s |\n' % s for s in sessions)
        if env_rows is not None:  # the Session environment table (0.30.0 fixtures)
            sec5 += '\n### Session environment\n\n| Session | Dev | Dev shift | Stack shift | Project id |\n|---|---|---|---|---|\n' + ''.join(
                '| %s | %s | %s | %s | %s |\n' % e for e in env_rows)
    if milestones is not None:
        sec5 += '\n### Milestones\n\n| Milestone | Title | Exit |\n|---|---|---|\n' + ''.join('| %s | %s | %s |\n' % m for m in milestones)
    if s7 is None:
        s7 = ''
    with open(os.path.join(brain, 'execute.md'), 'w', encoding='utf-8') as fh:
        fh.write('# Acme — Execution protocol\n\n' + sec5 + '\n## 6. Attack checklists\n\n- none\n\n## 7. Phase prompts\n\n' + s7)
    if durations:
        with open(os.path.join(brain, 'timeframe-plan.md'), 'w', encoding='utf-8') as fh:
            fh.write('# Acme — Timeframe\n\n## 1. Schedule per wave\n\n| Wave | Duration (sessions) | Duration (days) | Depends on | Session | Milestone | Estimated week |\n|---|---|---|---|---|---|---|\n'
                     + ''.join('| **%s — Title** | %d | 1 | — | %s | %s | 1 |\n' % (w, n, s, m) for w, g, s, m, d, n in waves))
    return brain


class Env:
    def __init__(self, script, root):
        self.script, self.root = script, root
        self.home = os.environ.get('HOME', '')

    def run(self, brain, *args):
        p = subprocess.run([sys.executable, '-B', self.script, '--brain', brain] + list(args), capture_output=True,
                           text=True, env={'PATH': os.environ.get('PATH', ''), 'HOME': self.home})
        return p.returncode, p.stdout, p.stderr

    def plan(self, brain):
        code, out, err = self.run(brain, '--json')
        return code, json.loads(out)

    def plan_args(self, brain, *args):
        code, out, err = self.run(brain, '--json', *args)
        return code, json.loads(out)

    def errors(self, brain):
        return self.plan(brain)[1]['errors']


def need(cond, msg):
    if not cond:
        raise AssertionError(msg)


def has_error(env, brain, *needles):
    errs = env.errors(brain)
    need(any(all(n in e for n in needles) for e in errs), 'no error with %r in %r' % (needles, errs))


def edit(waves, wid, **kw):
    keys = ('id', 'glyph', 'session', 'milestone', 'deps', 'dur')
    out = []
    for w in waves:
        d = dict(zip(keys, w))
        if d['id'] == wid:
            d.update(kw)
        out.append(tuple(d[k] for k in keys))
    return out


CASES = []


def case(fn):
    CASES.append((fn.__name__[2:], fn))
    return fn


def flat_brain(base):
    """A flat layout: <base>/ai-brain next to <base>/projects."""
    b = make(base)  # container fixture first, then move the brain up
    flat = os.path.join(base, 'ai-brain')
    shutil.move(b, flat)
    return flat


@case
def t_project_root_container_layout(env):
    brain = make(env.root)
    p = env.plan(brain)[1]
    need(p['project_root'] == env.root, 'container layout: the project root is the container %r' % p['project_root'])


@case
def t_project_root_flat_layout(env):
    brain = flat_brain(env.root)
    p = env.plan(brain)[1]
    need(p['project_root'] == env.root, 'flat layout: the brain parent is the container %r' % p['project_root'])
    need(p['waves'][3]['cwd'] == env.root, 'main cwd in the flat layout %r' % p['waves'][3]['cwd'])


@case
def t_project_root_with_explicit_root(env):
    brain = make(env.root)
    other = os.path.join(env.root, 'work', 'projects')
    os.makedirs(other)
    p = env.plan_args(brain, '--root', other)[1]
    need(p['project_root'] == env.root and p['waves'][3]['cwd'] == env.root, '--root under the container: %r' % p['project_root'])


@case
def t_project_root_falls_back_to_the_brain_parent(env):
    brain = make(env.root)
    parent = os.path.dirname(brain)
    p = env.plan_args(brain, '--root', '/opt/acme-projects')[1]
    need(p['project_root'] == parent, 'common folder is / : the brain parent %r' % p['project_root'])
    env.home = env.root
    try:
        p = env.plan(brain)[1]
    finally:
        env.home = os.environ.get('HOME', '')
    need(p['project_root'] == '~' + parent[len(env.root):], 'common folder is the home directory: the brain parent, tilde-shortened %r' % p['project_root'])
    p = env.plan_args(brain, '--root', os.path.join(parent, 'projects'))[1]
    need(p['project_root'] == parent, 'root inside the brain parent only: the brain parent %r' % p['project_root'])
    p = env.plan_args(brain, '--root', brain)[1]
    need(p['project_root'] == parent, 'root equal to the brain: the brain parent %r' % p['project_root'])


@case
def t_project_root_carries_no_absolute_home_path(env):
    brain = make(env.root)
    env.home = env.root
    try:
        code, out, _ = env.run(brain, '--json')
    finally:
        env.home = os.environ.get('HOME', '')
    p = json.loads(out)
    need(p['project_root'].startswith('~') and env.root not in out, 'the plan JSON must not carry the absolute home path: %r' % p['project_root'])


@case
def t_project_root_falls_back_when_the_common_folder_is_above_the_home(env):
    brain = make(env.root)
    parent = os.path.dirname(brain)
    env.home = os.path.join(env.root, 'h')
    try:
        p = env.plan(brain)[1]
    finally:
        env.home = os.environ.get('HOME', '')
    need(p['project_root'] == parent, 'common folder above the home directory: the brain parent %r' % p['project_root'])


@case
def t_project_root_resolves_a_symlinked_brain(env):
    brain = make(env.root)
    clone = os.path.join(env.root, 'projects', 'acme-api')
    os.makedirs(clone, exist_ok=True)
    link = os.path.join(clone, 'ai-brain')
    os.symlink(brain, link)
    p = env.plan(link)[1]
    need(p['project_root'] == env.root, 'a brain given through a clone symlink: the container, not the clone %r' % p['project_root'])


@case
def t_clean_check(env):
    brain = make(env.root)
    code, out, err = env.run(brain, '--check')
    need(code == 0 and 'ok' in out and 'explicit' in out, 'check: %s %s %s' % (code, out, err))


@case
def t_layout_three_sessions(env):
    brain = make(env.root)
    code, p = env.plan(brain)
    need(code == 0 and p['errors'] == [] and not p['implicit'], 'errors %r' % p['errors'])
    need(p['max_sessions'] == 3 and p['total'] == 4, 'max/total %r %r' % (p['max_sessions'], p['total']))
    need([s['id'] for s in p['sessions']] == ['acme-base', 'acme-quoter', 'acme-docs'], 'sessions order')
    need([s['lane'] for s in p['sessions']] == [0, 1, 2], 'lanes')
    ms = {m['id']: m for m in p['milestones']}
    need((ms['H1']['start'], ms['H1']['end']) == (0, 1) and (ms['H2']['start'], ms['H2']['end']) == (1, 3)
         and (ms['H3']['start'], ms['H3']['end']) == (3, 4), 'milestone bounds %r' % ms)
    need(ms['H1']['reached'] is False and ms['H1']['waves'] == ['W2'], 'H1 reached/waves: the done W1 is in H0')
    w = {x['id']: x for x in p['waves']}
    need((w['W1']['start'], w['W1']['end'], w['W1']['milestone']) == (0, 0, 'H0'), 'done wave: H0, width 0 %r' % w['W1'])
    need((w['W2']['start'], w['W2']['end']) == (0, 1), 'H1 waves')
    need((w['W3']['start'], w['W3']['end']) == (1, 3) and (w['W4']['start'], w['W4']['end']) == (1, 2), 'H2 waves')
    need((w['W6']['start'], w['W6']['end']) == (3, 4), 'H3 wave')
    need(w['W3']['waits'] == ['W1', 'W2'] and w['W6']['waits'] == ['W3', 'W4'] and w['W2']['waits'] == [], 'waits %r' % w['W3']['waits'])
    need([w[i]['ready'] for i in ('W1', 'W2', 'W3', 'W4', 'W5', 'W6')] == [False, True, False, True, True, False], 'ready')
    root = p['root']
    proj = env.root
    need(w['W3']['cwd'] == '%s/acme-quoter' % root, 'own cwd = the session root %s' % w['W3']['cwd'])
    need(w['W4']['cwd'] == proj, 'main cwd = the project root (container) %s' % w['W4']['cwd'])
    need([s['cwd'] for s in p['sessions'][:2]] == [proj, '%s/acme-quoter' % root], 'session cwd = session root, project root for main')
    need(w['W5']['cwd'].endswith('/ai/ai-brain') and p['sessions'][2]['repos'] == [], 'brain-only cwd %s' % w['W5']['cwd'])
    need(p['sessions'][1]['preview'] == 'acme-quoter' and p['sessions'][2]['preview'] is None, 'preview')
    need(p['edges'] == [['W1', 'W3'], ['W1', 'W4'], ['W3', 'W6'], ['W4', 'W6']], 'edges %r' % p['edges'])
    need(w['W1']['status'] == '✅' and w['W1']['duration'] == 2 and w['W5']['duration'] == 1, 'status/duration')


@case
def t_json_deterministic(env):
    brain = make(env.root)
    a, b = env.run(brain, '--json'), env.run(brain, '--json')
    need(a == b and a[1].count('\n') == 1, 'two runs differ or multi-line')
    d = json.loads(a[1])
    need(list(d) == sorted(d), 'top-level keys not sorted')


@case
def t_milestone_reached_and_default_duration(env):
    waves = [(w, '✅' if m == 'H1' else g, s, m, d, n) for w, g, s, m, d, n in WAVES]
    brain = make(env.root, waves=waves, durations=False)
    p = env.plan(brain)[1]
    need(p['milestones'][0]['reached'] is True and p['milestones'][1]['reached'] is False, 'reached')
    need(all(x['duration'] == 1 for x in p['waves']) and p['total'] == 2, 'default duration 1, done H1 is width 0, total %s' % p['total'])


def make_implicit(root, **kw):
    brain = make(root, task_columns=False, sessions=None, milestones=None, max_sessions=None, **kw)
    # execute.md section 5 keeps its Session column in make(); drop it to get a truly implicit brain
    ex = os.path.join(brain, 'execute.md')
    txt = open(ex, encoding='utf-8').read().replace('| Session | Milestone ', '').replace('|---|---|---|---|---|---|---|---|', '|---|---|---|---|---|---|')
    import re
    txt = re.sub(r'(\| \*\*W\d\*\* \|[^\n]*?\| main \|) [^|]+\| [^|]+\|( [^\n]*\|)', r'\1\2', txt)
    open(ex, 'w', encoding='utf-8').write(txt)
    return brain


@case
def t_implicit(env):
    brain = make_implicit(env.root)
    code, p = env.plan(brain)
    need(code == 0 and p['implicit'] and p['errors'] == [] and p['milestones'] == [] and p['max_sessions'] is None, 'implicit %r' % p)
    need(len(p['sessions']) == 1 and p['sessions'][0]['id'] == 'Acme', 'one session named after the project: %r' % p['sessions'])
    need(p['total'] == 8 and [w['start'] for w in p['waves']] == [0, 2, 3, 5, 6, 7], 'serial layout %r' % [w['start'] for w in p['waves']])
    w = {x['id']: x for x in p['waves']}
    need(w['W3']['waits'] == ['W1', 'W2'] and w['W2']['waits'] == ['W1'] and w['W1']['waits'] == [], 'implicit waits %r' % w['W3']['waits'])
    need(w['W2']['ready'] is True and w['W3']['ready'] is False, 'implicit ready')
    code, out, err = env.run(brain, '--stamp')
    need(code == 1 and 'implicit' in err, 'stamp must refuse implicit: %s %s' % (code, err))


@case
def t_err_unknown_dep(env):
    has_error(env, make(env.root, waves=edit(WAVES, 'W4', deps='W1, W9')), 'W4', 'unknown wave W9')


@case
def t_err_cycle(env):
    brain = make(env.root, waves=edit(edit(WAVES, 'W1', deps='W6'), 'W6', deps='W3'))
    has_error(env, brain, 'cycle', 'W1')


@case
def t_err_cross_session_same_stage(env):
    has_error(env, make(env.root, waves=edit(WAVES, 'W5', deps='W4')), 'W5', 'W4', 'earlier milestone')


@case
def t_err_dep_later_stage(env):
    has_error(env, make(env.root, waves=edit(WAVES, 'W4', deps='W6')), 'W4', 'W6', 'later milestone')


@case
def t_err_bad_name(env):
    sess = [('acme_base', 'x', 'acme-api', 'main', 'acme')] + SESSIONS[1:]
    brain = make(env.root, sessions=sess, waves=[(w, g, 'acme_base' if s == 'acme-base' else s, m, d, n) for w, g, s, m, d, n in WAVES])
    has_error(env, brain, 'acme_base', '<project>-<name>, default <project>-dev<N>')
    need(not any('Goal' in e for e in env.errors(brain)), 'the name error never says Goal')


@case
def t_err_duplicate_name(env):
    has_error(env, make(env.root, sessions=SESSIONS + [SESSIONS[1]]), 'acme-quoter', 'duplicated')


@case
def t_err_name_is_clone_folder(env):
    brain = make(env.root, extra_dirs=('acme-quoter',))
    os.makedirs(os.path.join(env.root, 'projects', 'acme-quoter', '.git'))
    has_error(env, brain, 'acme-quoter', 'main clone folder')


@case
def t_workspace_folder_is_not_a_clash(env):
    brain = make(env.root, extra_dirs=('acme-quoter/acme-api',))
    os.makedirs(os.path.join(env.root, 'projects', 'acme-quoter', 'acme-api', '.git'))
    need(env.errors(brain) == [], 'a created workspace folder must not be an error: %r' % env.errors(brain))


@case
def t_err_session_not_in_table(env):
    has_error(env, make(env.root, sessions=SESSIONS[:2]), 'W5', 'acme-docs', 'Sessions table')


@case
def t_err_milestone_not_in_table(env):
    has_error(env, make(env.root, milestones=MILESTONES[:2]), 'W6', 'H3', 'Milestones table')


@case
def t_err_section5_differs_from_task(env):
    has_error(env, make(env.root, exec_session={'W4': 'acme-docs'}), 'W4', 'acme-docs', 'differs')


@case
def t_err_max_sessions(env):
    has_error(env, make(env.root, max_sessions=2), 'H2', '3 active sessions', 'Max sessions 2')
    need(env.errors(make(os.path.join(env.root, 'again'), max_sessions=3)) == [], 'three allowed')


@case
def t_done_waves_do_not_count_as_active(env):
    waves = edit(WAVES, 'W5', glyph='✅')
    need(env.errors(make(env.root, waves=waves, max_sessions=2)) == [], 'a done session is not active')


@case
def t_err_preview_repeated(env):
    sess = [SESSIONS[0], SESSIONS[1][:4] + ('acme',), SESSIONS[2]]
    has_error(env, make(env.root, sessions=sess), 'Preview acme', 'acme-base', 'acme-quoter')


@case
def t_err_two_main(env):
    sess = [SESSIONS[0], SESSIONS[1][:3] + ('main', 'acme-quoter'), SESSIONS[2]]
    has_error(env, make(env.root, sessions=sess), 'more than one', 'main')


@case
def t_err_repos_cell_is_a_path(env):
    for cell in ('../acme-web', '/abs/acme-web', '.', '..', 'sub/acme-web'):
        sess = [('acme-base', 'Boilerplate', 'acme-api, ' + cell, 'main', 'acme')] + SESSIONS[1:]
        has_error(env, make(env.root, sessions=sess, clones=()), 'acme-base', 'bare folder name')
        shutil.rmtree(os.path.join(env.root, 'ai'))


@case
def t_dash_or_empty_repos_cell_is_fine(env):
    for cell in ('—', ''):
        sess = SESSIONS[:2] + [('acme-docs', 'Docs lane', cell, '—', '—')]
        need(env.errors(make(env.root, sessions=sess, clones=())) == [], 'cell %r must be valid' % cell)
        shutil.rmtree(os.path.join(env.root, 'ai'))


@case
def t_warn_repo_without_clone(env):
    brain = make(env.root, clones=('acme-api',))
    code, p = env.plan(brain)
    need(code == 0 and any('acme-web' in w and 'no main clone' in w for w in p['warnings']), 'warnings %r' % p['warnings'])


@case
def t_no_warning_for_a_claimed_wave_on_an_own_session(env):
    brain = make(env.root, waves=edit(WAVES, 'W2', glyph='🔄'))
    code, p = env.plan(brain)
    need(code == 0 and not any('in progress' in w or 'started clone' in w for w in p['warnings']),
         'a claimed wave on an own session is the normal case, no warning: %r' % p['warnings'])


@case
def t_check_prints_errors_and_exits_1(env):
    brain = make(env.root, waves=edit(WAVES, 'W4', deps='W9'))
    code, out, err = env.run(brain, '--check')
    need(code == 1 and 'error: wave W4 depends on unknown wave W9' in out, '%s %s' % (code, out))


def s7_text(root, claim=False):
    r = os.path.join(root, 'projects')
    return (prompt('W1', 'a', 'cd %s/acme-api\ndone wave, never touched' % r).replace('☐ pending', '✅ done')
            + '\n' + prompt('W2', 'a', 'cd %s/acme-api\nwork in %s/acme-web/src' % (r, r), claim)
            + '\n' + prompt('W3', 'a', 'cd %s/acme-api/src\nold %s/acme-docs/acme-api stays' % (r, r), claim)
            + '\n' + prompt('W4', 'a', 'cd %s/acme-quoter/acme-api\nbase work' % r, claim)
            + '\n' + prompt('W5', 'a', 'brain only %s/acme-api untouched' % r, claim)
            + '\n' + prompt('W6', 'a', 'see %s/mystery/file' % r, claim))


def fence_lines(text, wid):
    """Content lines of the first fence under `### <wid> ·`."""
    lines = text.split('\n')
    i = next(k for k, l in enumerate(lines) if l.startswith('### %s ·' % wid))
    o = next(k for k in range(i, len(lines)) if lines[k] == '```text')
    c = next(k for k in range(o + 1, len(lines)) if lines[k] == '```')
    return lines[o + 1:c]


@case
def t_stamp_writes_lines_and_rewrites_paths(env):
    brain = make(env.root, s7=s7_text(env.root))
    root = os.path.join(env.root, 'projects')
    code, out, err = env.run(brain, '--stamp')
    need(code == 0, 'stamp failed: %s %s' % (out, err))
    txt = open(os.path.join(brain, 'execute.md'), encoding='utf-8').read()
    w1, w2, w3, w4, w5 = (fence_lines(txt, w) for w in ('W1', 'W2', 'W3', 'W4', 'W5'))
    need(not any(l.startswith('SESSION:') for l in w1) and w1[1].startswith('cd %s/acme-api' % root), 'done wave touched: %r' % w1)
    need(w2[0].startswith('Start a clean session') and w2[1] == 'SESSION: acme-quoter · cwd %s/acme-quoter · waits —' % root, 'W2 %r' % w2[:2])
    need('cd %s/acme-quoter/acme-api' % root in w2 and 'work in %s/acme-quoter/acme-web/src' % root not in w2
         and 'work in %s/acme-web/src' % root in w2, 'W2 path rewrite (acme-web is not a repo of acme-quoter): %r' % w2)
    need(w3[1] == 'SESSION: acme-quoter · cwd %s/acme-quoter · waits W1, W2' % root, 'W3 line %r' % w3[1])
    need('cd %s/acme-quoter/acme-api/src' % root in w3, 'W3 subpath rewrite %r' % w3)
    need('old %s/acme-quoter/acme-api stays' % root in '\n'.join(w3), 'a path of another session moves to the wave session')
    need(w4[1] == 'SESSION: acme-base · cwd %s · waits W1' % env.root and 'cd %s/acme-api' % root in w4,
         'main session goes back to the main clone: %r' % w4)
    need(w5[1] == 'SESSION: acme-docs · cwd %s · waits —' % brain and 'brain only %s/acme-api untouched' % root in w5, 'brain-only %r' % w5)
    need('stamp written' in out and 'mystery' in out and 'W6' in out, 'unrecognised path must warn: %s' % out)


@case
def t_stamp_idempotent(env):
    brain = make(env.root, s7=s7_text(env.root))
    ex = os.path.join(brain, 'execute.md')
    need(env.run(brain, '--stamp')[0] == 0, 'first stamp')
    first = open(ex, encoding='utf-8').read()
    code, out, err = env.run(brain, '--stamp')
    need(code == 0 and 'unchanged' in out, 'second stamp: %s %s' % (out, err))
    need(open(ex, encoding='utf-8').read() == first, 'second stamp changed the file')
    need(first.count('SESSION: acme-quoter') == 2 and first.count('SESSION:') == 5, 'SESSION lines: %d' % first.count('SESSION:'))


@case
def t_check_flags_a_stale_per_repo_cwd_and_stamp_rewrites_it(env):
    """A pending fence still stamped with a 0.26.x per-repo cwd is reported by --check; --stamp rewrites it."""
    brain = make(env.root, s7=s7_text(env.root))
    ex = os.path.join(brain, 'execute.md')
    root = os.path.join(env.root, 'projects')
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    fresh = open(ex, encoding='utf-8').read()
    need('stamped with cwd' not in env.run(brain, '--check')[1], 'a fresh stamp is not reported')
    old = 'SESSION: acme-quoter \u00b7 cwd %s/acme-quoter \u00b7 waits \u2014' % root
    need(old in fresh, 'fixture')
    open(ex, 'w', encoding='utf-8').write(fresh.replace(old, old.replace('acme-quoter \u00b7 waits', 'acme-quoter/acme-api \u00b7 waits')))
    code, out, _ = env.run(brain, '--check')
    need(code == 0 and 'wave W2: the SESSION line is stamped with cwd %s/acme-quoter/acme-api' % root in out and 'run --stamp' in out,
         'stale cwd warning: %s' % out)
    need(env.run(brain, '--stamp')[0] == 0 and open(ex, encoding='utf-8').read() == fresh, 'stamp restores the session root')
    need('stamped with cwd' not in env.run(brain, '--check')[1], 'clean again')


@case
def t_stamp_follows_a_replan(env):
    brain = make(env.root, s7=s7_text(env.root))
    ex = os.path.join(brain, 'execute.md')
    env.run(brain, '--stamp')
    txt = open(ex, encoding='utf-8').read().replace('| acme-quoter | Quoter engine | acme-api | own |', '| acme-quoter | Quoter engine | acme-api | — |')
    open(ex, 'w', encoding='utf-8').write(txt)
    code, out, err = env.run(brain, '--stamp')
    need(code == 0, 'restamp %s %s' % (out, err))
    w2 = fence_lines(open(ex, encoding='utf-8').read(), 'W2')
    need('cd %s/acme-quoter/acme-api' % os.path.join(env.root, 'projects') in w2, 'workspace own is the default: %r' % w2)


REBASE = ("REBASE: fetch and rebase onto origin/main when another session's MR merges, at phase start and before "
          "opening or updating the MR; then repeat the DoD (execute.md section 5)")


@case
def t_stamp_rebase_line_two_sessions_idempotent_and_removed(env):
    brain = make(env.root, s7=s7_text(env.root))
    ex = os.path.join(brain, 'execute.md')
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    txt = open(ex, encoding='utf-8').read()
    w2, w4, w1 = fence_lines(txt, 'W2'), fence_lines(txt, 'W4'), fence_lines(txt, 'W1')
    need(w2[1].startswith('SESSION:') and w2[2] == REBASE, 'own session: REBASE right after SESSION %r' % w2[:4])
    need(w4[1].startswith('SESSION:') and w4[2] == REBASE, 'main session too %r' % w4[:4])
    need(not any(l == REBASE for l in w1), 'a done wave is never stamped')
    need(txt.count(REBASE) == 5, 'one REBASE per pending fence: %d' % txt.count(REBASE))
    code, out, _ = env.run(brain, '--stamp')
    need(code == 0 and 'unchanged' in out and open(ex, encoding='utf-8').read() == txt, 'idempotent re-stamp: %s' % out)
    # the plan drops to one session: the line goes away
    solo = [w[:2] + ('acme-base',) + w[3:] for w in WAVES]
    shutil.rmtree(os.path.join(env.root, 'ai'))
    s7 = txt.split('## 7. Phase prompts\n\n', 1)[1]
    brain3 = make(env.root, waves=solo, sessions=[SESSIONS[0]], s7=s7, clones=())
    need(env.run(brain3, '--stamp')[0] == 0, 'solo stamp')
    need(REBASE not in open(os.path.join(brain3, 'execute.md'), encoding='utf-8').read(), 'REBASE removed with one session')


@case
def t_stamp_cleans_the_fences_of_closed_waves(env):
    """A closed wave keeps no SESSION, ENV or REBASE line; the summary counts those fences; idempotent."""
    root = os.path.join(env.root, 'projects')
    s7 = s7_text(env.root)
    old = 'PHASE a (x)\ncd %s/acme-api\ndone wave' % root
    need(s7.count(old) == 1, 'fixture')
    s7 = s7.replace(old, 'PHASE a (x)\nSESSION: acme-dev9 · cwd ~/x · waits W9\nENV: ~/x/.session-env · dev 9 · dev shift 900 · stack shift 9000\n' + REBASE + '\ncd %s/acme-api\ndone wave' % root)
    brain = make(env.root, s7=s7)
    ex = os.path.join(brain, 'execute.md')
    code, out, err = env.run(brain, '--stamp')
    need(code == 0 and '1 closed fences cleaned' in out, 'summary counts the closed fence: %s %s' % (out, err))
    txt = open(ex, encoding='utf-8').read()
    w1 = fence_lines(txt, 'W1')
    need(not any(l.startswith(('SESSION:', 'ENV:', 'REBASE:')) for l in w1) and w1[1].startswith('cd '), 'closed fence stripped: %r' % w1[:4])
    code, out, _ = env.run(brain, '--stamp')
    need(code == 0 and 'unchanged' in out and '0 closed fences cleaned' in out and open(ex, encoding='utf-8').read() == txt, 'idempotent: %s' % out)


@case
def t_missing_task_md_with_exec_session_column_does_not_crash(env):
    brain = make(env.root)
    os.remove(os.path.join(brain, 'task.md'))
    code, out, err = env.run(brain, '--check')
    need('TypeError' not in err and 'Traceback' not in err, 'no traceback: %s %s' % (out, err))


@case
def t_stamp_rebase_never_in_implicit_mode(env):
    brain = make(env.root, task_columns=False, sessions=None, milestones=None, s7=s7_text(env.root))
    code, out, err = env.run(brain, '--stamp')
    need(code == 1 and REBASE not in open(os.path.join(brain, 'execute.md'), encoding='utf-8').read(), 'implicit: %s %s' % (out, err))


@case
def t_err_root_missing_names_the_fix(env):
    brain = make(env.root)
    shutil.rmtree(os.path.join(env.root, 'projects'))
    has_error(env, brain, 'root folder', 'not found', '`> **Root:**', 'execute.md section 5', '--root')


def titles(env, brain):
    return {w['id']: w['title'] for w in env.plan(brain)[1]['waves']}


@case
def t_title_from_detailed_plan_heading(env):
    brain = make(env.root)
    with open(os.path.join(brain, 'detailed-plan.md'), 'w', encoding='utf-8') as fh:
        fh.write('# Acme\n\n## Wave W1 \u2014 Real scaffolding\n\n## Wave W3 \u2014 Pricing engine \u26a0\n\n## Wave W4: Quote screens\n')
    t = titles(env, brain)
    need(t['W1'] == 'Real scaffolding' and t['W3'] == 'Pricing engine' and t['W4'] == 'Quote screens', 'headings %r' % t)
    need(t['W2'] == 'Title', 'wave without a heading falls back to the timeframe cell: %r' % t)
    need(not any(v.startswith('T-W') for v in t.values()), 'a Tasks cell leaked into a title: %r' % t)
    os.remove(os.path.join(brain, 'detailed-plan.md'))
    with open(os.path.join(brain, 'plan-detallado.md'), 'w', encoding='utf-8') as fh:
        fh.write('## Ola W1 \u2014 Andamiaje \u26a0\n')
    need(titles(env, brain)['W1'] == 'Andamiaje', 'ES file and Ola heading')


@case
def t_title_timeframe_fallback_then_empty_never_tasks(env):
    brain = make(env.root)
    t = titles(env, brain)
    need(all(v == 'Title' for v in t.values()), 'timeframe first-cell fallback: %r' % t)
    os.remove(os.path.join(brain, 'timeframe-plan.md'))
    t = titles(env, brain)
    need(all(v == '' for v in t.values()), 'no source: empty string, never the Tasks cell: %r' % t)


@case
def t_wave_cwd_is_the_session_root_whatever_repos_the_prompts_name(env):
    sess = [SESSIONS[0], ('acme-quoter', 'Quoter engine', 'acme-api, acme-web', 'own', 'acme-quoter'), SESSIONS[2]]
    # one cwd per session: the prompts naming a repo (one or two) never move it off the session root
    r = os.path.join(env.root, 'projects')
    s7 = (prompt('W2', 'a', 'cd %s/acme-quoter/acme-web\nSESSION line is stamped output' % r)
          + '\n' + prompt('W3', 'a', 'cd %s/acme-api\nthen %s/acme-quoter/acme-web' % (r, r))
          + '\n' + prompt('W4', 'a', 'cd %s/acme-web' % r)
          + '\n' + prompt('W6', 'a', 'no repo path here'))
    brain = make(env.root, sessions=sess, s7=s7)
    w = {x['id']: x['cwd'] for x in env.plan(brain)[1]['waves']}
    proj = env.root
    need(w['W2'] == w['W3'] == '%s/acme-quoter' % r, 'own session: its root whatever repos the prompts name: %r' % w)
    need(w['W4'] == w['W6'] == proj and w['W5'] == brain, 'main: the project root, brain without repos: %r' % w)
    ex = os.path.join(brain, 'execute.md')
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    first = open(ex, encoding='utf-8').read()
    need('SESSION: acme-quoter \u00b7 cwd %s/acme-quoter \u00b7 waits' % r in first, 'W2 SESSION line carries the session root')
    code, out, err = env.run(brain, '--stamp')
    need(code == 0 and 'unchanged' in out and open(ex, encoding='utf-8').read() == first, 'stamp idempotent: %s %s' % (out, err))
    w2 = {x['id']: x['cwd'] for x in env.plan(brain)[1]['waves']}
    need(w2 == w, 'cwd stable after stamping: %r' % w2)


@case
def t_stamp_refuses_on_errors(env):
    brain = make(env.root, waves=edit(WAVES, 'W4', deps='W9'), s7=s7_text(env.root))
    before = open(os.path.join(brain, 'execute.md'), encoding='utf-8').read()
    code, out, err = env.run(brain, '--stamp')
    need(code == 1 and 'errors' in err, 'refuse: %s %s' % (code, err))
    need(open(os.path.join(brain, 'execute.md'), encoding='utf-8').read() == before, 'file changed despite refusal')


@case
def t_stamp_serialised_by_brain_lock(env):
    brain = make(env.root, s7=s7_text(env.root))
    subprocess.run(['git', 'init', '-q', brain], check=True)  # the lock lives in <git-common-dir>, as in a real brain
    sys.path.insert(0, HERE)
    import brain_lock
    import threading
    res = {}

    def stamp():
        res['r'] = env.run(brain, '--stamp')
    with brain_lock.held(brain):
        th = threading.Thread(target=stamp)
        th.start()
        th.join(0.8)
        need(th.is_alive(), 'stamp ran while the brain lock was held')
    th.join(20)
    need(res['r'][0] == 0, 'stamp after release: %r' % (res['r'],))


@case
def t_stamp_unclosed_fence_refuses(env):
    r = os.path.join(env.root, 'projects')
    s7 = (prompt('W2', 'a', 'cd %s/acme-api' % r).replace('\n```\n', '\n', 1)  # W2's closing fence is missing
          + '\n' + prompt('W4', 'a', 'cd %s/acme-quoter/acme-api\nbase work' % r))
    brain = make(env.root, s7=s7)
    ex = os.path.join(brain, 'execute.md')
    before = open(ex, 'rb').read()
    code, out, err = env.run(brain, '--stamp')
    need(code == 1 and 'unclosed' in err and 'line' in err, 'refuse: %s %s %s' % (code, out, err))
    need(open(ex, 'rb').read() == before, 'execute.md changed despite the unclosed fence')


def refuses_unclosed(env, s7):
    brain = make(env.root, s7=s7)
    ex = os.path.join(brain, 'execute.md')
    before = open(ex, 'rb').read()
    code, out, err = env.run(brain, '--stamp')
    need(code == 1 and 'unclosed' in err and 'line' in err, 'refuse: %s %s %s' % (code, out, err))
    need(open(ex, 'rb').read() == before, 'execute.md changed despite the unclosed fence')


@case
def t_stamp_unclosed_last_fence_before_an_appendix(env):
    r = os.path.join(env.root, 'projects')
    refuses_unclosed(env, prompt('W2', 'a', 'cd %s/acme-api' % r).replace('\n```\n', '\n', 1)
                     + '\n## Appendix\n\n```text\ncd %s/acme-api\n```\n' % r)


@case
def t_stamp_legacy_wave_without_closing_fence_swallows_its_delivery(env):
    r = os.path.join(env.root, 'projects')
    refuses_unclosed(env, prompt('W2', 'a', 'cd %s/acme-api' % r).replace('### W2 · a', '### Wave W2', 1)
                     .replace('\n```\n', '\n', 1) + '\n## Delivery\n\n```text\nreport\n```\n')


@case
def t_stamp_heading_lines_inside_a_fence_body(env):
    r = os.path.join(env.root, 'projects')
    brain = make(env.root, s7=prompt('W2', 'a', 'cd %s/acme-api\n\n## Executor brief\n### inner\nmore' % r)
                 + '\n' + prompt('W4', 'a', 'cd %s/acme-web' % r))
    code, out, err = env.run(brain, '--stamp')
    need(code == 0 and '2/2 prompt fences updated' in out, 'bodies with `## ` lines still stamp: %s %s' % (out, err))


@case
def t_stamp_path_before_trailing_dot(env):
    r = os.path.join(env.root, 'projects')
    brain = make(env.root, s7=prompt('W2', 'a', 'Work in %s/acme-api.\nand %s/acme-api/src, too' % (r, r)))
    code, out, err = env.run(brain, '--stamp')
    need(code == 0 and 'acme-api.' not in out, 'no warning for the sentence dot: %s %s' % (out, err))
    w2 = fence_lines(open(os.path.join(brain, 'execute.md'), encoding='utf-8').read(), 'W2')
    need('Work in %s/acme-quoter/acme-api.' % r in w2 and 'and %s/acme-quoter/acme-api/src, too' % r in w2, 'rewrite: %r' % w2)


@case
def t_missing_status_digest_sibling(env):
    brain = make(env.root)
    lone = os.path.join(env.root, 'lone')
    os.makedirs(lone)
    shutil.copy(env.script, lone)
    p = subprocess.run([sys.executable, '-B', os.path.join(lone, 'session_plan.py'), '--brain', brain, '--check'],
                       capture_output=True, text=True)
    need(p.returncode == 1 and 'status_digest.py missing next to session_plan.py: renovate the brain' in p.stderr
         and 'Traceback' not in p.stderr, 'message: %s %r' % (p.returncode, p.stderr))


@case
def t_stamp_plan_read_inside_the_lock(env):
    brain = make(env.root, s7=prompt('W2', 'a', 'cd %s/projects/acme-api' % env.root))
    subprocess.run(['git', 'init', '-q', brain], check=True)
    sys.path.insert(0, HERE)
    import brain_lock
    import threading
    res = {}
    ex = os.path.join(brain, 'execute.md')
    with brain_lock.held(brain):
        th = threading.Thread(target=lambda: res.update(r=env.run(brain, '--stamp')))
        th.start()
        th.join(0.8)
        txt = open(ex, encoding='utf-8').read().replace('| acme-quoter | Quoter engine | acme-api | own |',
                                                        '| acme-quoter | Quoter engine | — | own |')
        txt = txt.replace('| acme-base | Boilerplate | acme-api, acme-web | main |', '| acme-base | Boilerplate | acme-api, acme-web | — |')
        open(ex, 'w', encoding='utf-8').write(txt)  # a replan lands while the stamp waits for the lock
    th.join(20)
    need(res['r'][0] == 0, 'stamp: %r' % (res['r'],))
    w2 = fence_lines(open(ex, encoding='utf-8').read(), 'W2')
    need('cd %s/acme-api' % os.path.join(env.root, 'projects') in w2, 'stamped with the plan of the waiting-time execute.md: %r' % w2)


@case
def t_module(env):
    brain = make(env.root)
    mod = os.path.join(brain, 'mod-a')
    os.makedirs(mod)
    for f in ('task.md', 'execute.md', 'timeframe-plan.md'):
        shutil.move(os.path.join(brain, f), os.path.join(mod, f))
    code, p = env.plan(brain)
    need(code == 1 and any('no wave map' in e for e in p['errors']), 'no map at the brain root')
    code, out, err = env.run(brain, '--module', 'mod-a', '--check')
    need(code == 0, '--module: %s %s' % (out, err))


@case
def t_usage_64(env):
    brain = make(env.root)
    for args in ([], ['--brain', brain], ['--brain', brain, '--check', '--json'], ['--brain', env.root + '/nope', '--check']):
        p = subprocess.run([sys.executable, '-B', env.script] + args, capture_output=True, text=True)
        need(p.returncode == 64, 'exit %d for %r' % (p.returncode, args))


# ---------------------------------------------------------------- one developer per session (Root line, env)
DEV_SESSIONS = [('acme-dev1', 'Integration', 'all', 'main', 'acme'), ('acme-dev2', 'Quoter', 'all', 'own', 'acme-dev2'),
                ('acme-dev3', 'Billing', '—', 'own', 'acme-dev3')]
DEV_ENV = [('acme-dev1', '1', '0', '0', '—'), ('acme-dev2', '2', '10', '100', 'acme-dev2'),
           ('acme-dev3', '3', '20', '200', 'acme-dev3')]
# id, status cell, session, milestone, deps
DEV_WAVES = [('W1', '✅', '—', '—', '—'), ('W2', '☐', 'acme-dev1', 'H1', '—'), ('W3', '☐', 'acme-dev2', 'H2', 'W2'),
             ('W4', '☐', 'acme-dev3', 'H2', 'W2')]
DEV_META = ('> **Root:** ../dev', '> **Env census:** 12 hits · 4 files · stack supabase · 2026-12-01', '> **Env wave:** W2')


def make_dev(top, waves=DEV_WAVES, sessions=DEV_SESSIONS, env=DEV_ENV, meta=DEV_META, s7='', task_rows=None):
    """`<top>/acme/dev/{acme-api,acme-web}` git clones (no `projects/` anywhere) + brain `<top>/acme/ai-brain`."""
    root = os.path.join(top, 'acme', 'dev')
    for c in ('acme-api', 'acme-web'):
        os.makedirs(os.path.join(root, c, '.git'))
    os.makedirs(os.path.join(root, 'notes'))  # not a clone
    os.makedirs(os.path.join(root, 'acme-dev2', 'acme-api', '.git'))  # a session folder is never a repo
    brain = os.path.join(top, 'acme', 'ai-brain')
    os.makedirs(brain)
    hdr = '| Status | Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |\n' + '|---' * 9 + '|\n'
    rows = task_rows or ''.join('| %s | **%s** | T-%s-1 | — | acme-ctx | main | %s | %s | %s |\n' % (g, w, w, s, m, d)
                                for w, g, s, m, d in waves)
    with open(os.path.join(brain, 'task.md'), 'w', encoding='utf-8') as fh:
        fh.write('# Acme — Task tracker\n\n## Wave map\n\n' + hdr + rows + '\n## Logbook\n')
    sec5 = ('## 5. Wave map (identity)\n\n| Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |\n'
            + '|---' * 8 + '|\n' + ''.join('| **%s** | T-%s-1 | — | acme-ctx | main | %s | %s | %s |\n' % (w, w, s, m, d)
                                           for w, g, s, m, d in waves))
    sec5 += '\n> **Max sessions:** 3\n' + ''.join(x + '\n' for x in meta)
    sec5 += '\n### Sessions\n\n| Session | Goal | Repos | Workspace | Preview |\n|---|---|---|---|---|\n' + ''.join(
        '| %s | %s | %s | %s | %s |\n' % s for s in sessions)
    if env is not None:
        sec5 += '\n### Session environment\n\n| Session | Dev | Dev shift | Stack shift | Project id |\n|---|---|---|---|---|\n' + ''.join(
            '| %s | %s | %s | %s | %s |\n' % e for e in env)
    sec5 += '\n### Milestones\n\n| Milestone | Title | Exit |\n|---|---|---|\n| H1 | Base | W2 merged |\n| H2 | Lanes | W3, W4 merged |\n'
    with open(os.path.join(brain, 'execute.md'), 'w', encoding='utf-8') as fh:
        fh.write('# Acme — Execution protocol\n\n' + sec5 + '\n## 6. Attack checklists\n\n- none\n\n## 7. Phase prompts\n\n' + s7)
    return brain


def has_warning(env, brain, *needles):
    ws = env.plan(brain)[1]['warnings']
    need(any(all(n in w for n in needles) for w in ws), 'no warning with %r in %r' % (needles, ws))


@case
def t_root_line_sibling_folder_and_repos_all(env):
    brain = make_dev(env.root)
    code, p = env.plan(brain)
    root = os.path.join(env.root, 'acme', 'dev')
    need(code == 0 and p['errors'] == [], 'errors %r' % p['errors'])
    need(p['root'] == root, 'Root line (relative to the brain) resolves a sibling folder: %r' % p['root'])
    need([s['repos'] for s in p['sessions']] == [['acme-api', 'acme-web']] * 3,
         'all / — = every clone under the root, no session folder, no plain folder: %r' % [s['repos'] for s in p['sessions']])
    need([s['env'] for s in p['sessions']] == [
        {'dev': 1, 'dev_shift': 0, 'stack_shift': 0, 'project_id': None},
        {'dev': 2, 'dev_shift': 10, 'stack_shift': 100, 'project_id': 'acme-dev2'},
        {'dev': 3, 'dev_shift': 20, 'stack_shift': 200, 'project_id': 'acme-dev3'}], 'env %r' % [s['env'] for s in p['sessions']])
    need(p['env_census'] == {'hits': 12, 'files': 4, 'stack': 'supabase', 'date': '2026-12-01'} and p['env_wave'] == 'W2',
         'env lines %r %r' % (p['env_census'], p['env_wave']))
    other = os.path.join(env.root, 'elsewhere')
    os.makedirs(os.path.join(other, 'acme-api', '.git'))
    code, out, err = env.run(brain, '--root', other, '--json')
    need(json.loads(out)['root'] == other, '--root beats the Root line')
    ex = os.path.join(brain, 'execute.md')
    txt = open(ex, encoding='utf-8').read().replace('> **Root:** ../dev', '> **Root:** %s' % root)
    open(ex, 'w', encoding='utf-8').write(txt)
    need(env.plan(brain)[1]['root'] == root, 'absolute Root line')


@case
def t_explicit_repos_list_stays_valid(env):
    sess = [DEV_SESSIONS[0], ('acme-dev2', 'Quoter', 'acme-api', 'own', 'acme-dev2'), DEV_SESSIONS[2]]
    p = env.plan(make_dev(env.root, sessions=sess))[1]
    need(p['errors'] == [] and p['sessions'][1]['repos'] == ['acme-api'], 'explicit list %r' % p['sessions'][1])


@case
def t_done_wave_exempt_from_session_and_milestone(env):
    waves = [('W1', '✅', 'acme-gone', 'H9', '—')] + DEV_WAVES[1:]
    code, p = env.plan(make_dev(env.root, waves=waves))
    need(code == 0 and p['errors'] == [], 'a done wave with any columns is exempt: %r' % p['errors'])
    w1 = p['waves'][0]
    need((w1['milestone'], w1['start'], w1['end']) == ('H0', 0, 0), 'done wave in H0, width 0: %r' % w1)
    need(p['milestones'][0]['start'] == 0 and p['milestones'][0]['end'] == 1 and p['total'] == 2, 'layout %r' % p['milestones'])
    code, p = env.plan(make_dev(os.path.join(env.root, 'b')))
    need(code == 0 and p['waves'][0]['milestone'] == 'H0', 'done wave with dash cells: %r' % p['errors'])


@case
def t_merged_and_superseded_count_as_closed(env):
    waves = [('W1', '✅', '—', '—', '—'), ('W2', '🔀', 'acme-dev1', 'H1', '—'), ('W5', '⛔ superseded', 'acme-dev2', 'H1', '—'),
             ('W3', '☐', 'acme-dev2', 'H2', 'W2, W5'), ('W6', '⛔ blocked', 'acme-dev3', 'H2', 'W2'), ('W4', '☐', 'acme-dev3', 'H2', 'W6')]
    code, p = env.plan(make_dev(env.root, waves=waves))
    need(code == 0, 'errors %r' % p['errors'])
    w = {x['id']: x for x in p['waves']}
    need(w['W2']['closed'] and w['W5']['closed'] and not w['W6']['closed'], 'closed flags')
    need(w['W3']['ready'] is True and w['W4']['ready'] is False, 'dependents of 🔀 / ⛔ superseded are ready, of ⛔ blocked not')
    need(p['milestones'][0]['reached'] is True and p['milestones'][1]['reached'] is False, 'H1 reached by closed waves')


@case
def t_malformed_row_names_its_line(env):
    rows = ('| ☐ | **W2** | T-W2-1 | — | acme-ctx | main | acme-dev1 | H1 | — |\n'
            '| ☐ | **W3** | T-W3-1 \\| T-W3-2 | — | acme-ctx | main | acme-dev2 | H2 | W2 |\n'
            '| ☐ | **W4** | T-W4-1 | — | acme-ctx | acme-dev3 | H2 | W2 |\n')
    brain = make_dev(env.root, waves=DEV_WAVES[1:], task_rows=rows)
    lines = open(os.path.join(brain, 'task.md'), encoding='utf-8').read().split('\n')
    n = next(i for i, l in enumerate(lines) if '**W4**' in l) + 1
    errs = env.errors(brain)
    need('task.md line %d: malformed row: 8 cells, expected 9 (wave W4)' % n in errs, 'malformed: %r' % errs)
    need(not any('has no Session' in e for e in errs), 'no later has-no-Session error: %r' % errs)
    need(not any('W3' in e for e in errs), 'an escaped pipe inside a cell does not count: %r' % errs)


@case
def t_clash_is_case_insensitive(env):
    brain = make_dev(env.root)
    os.makedirs(os.path.join(env.root, 'acme', 'dev', 'acme-dev3', '.git'))
    has_error(env, brain, 'acme-dev3', 'main clone folder')


@case
def t_env_legacy_brain_only_warns(env):
    code, p = env.plan(make(env.root))
    need(code == 0 and p['errors'] == [], 'a brain planned before the env release has no env errors: %r' % p['errors'])
    need(any('no Session environment table' in w for w in p['warnings'])
         and any('no Env census line' in w for w in p['warnings']), 'warnings %r' % p['warnings'])
    need(all(s['env'] is None for s in p['sessions']) and p['env_census'] is None and p['env_wave'] is None, 'nulls')


@case
def t_env_table_rules(env):
    has_error(env, make_dev(env.root, env=DEV_ENV[:2]), 'own session acme-dev3 has no row')
    bad = [DEV_ENV[0], DEV_ENV[1], ('acme-dev3', '3', '10', '200', 'x')]
    has_error(env, make_dev(os.path.join(env.root, 'b'), env=bad), 'Dev shift 10 is shared by acme-dev2, acme-dev3')
    bad = [DEV_ENV[0], ('acme-dev2', '2', '10', '0', 'x'), DEV_ENV[2]]
    has_error(env, make_dev(os.path.join(env.root, 'c'), env=bad), 'Stack shift 0 is shared by acme-dev1, acme-dev2')
    bad = [('acme-dev1', '1', '5', '0', '—'), ('acme-dev2', '2', '0', '100', 'x'), DEV_ENV[2]]
    brain = make_dev(os.path.join(env.root, 'd'), env=bad)
    has_error(env, brain, 'main session acme-dev1 must have dev shift 0 and stack shift 0')
    has_error(env, brain, 'own session acme-dev2 needs non-zero shifts')
    has_error(env, make_dev(os.path.join(env.root, 'e'), env=DEV_ENV[:2] + [('acme-dev3', 'two', '20', '200', 'x')]),
              'acme-dev3', 'Dev is not an integer')
    has_error(env, make_dev(os.path.join(env.root, 'f'), env=DEV_ENV + [('acme-nope', '3', '30', '300', 'x')]),
              'acme-nope is not in the Sessions table')
    has_warning(env, make_dev(os.path.join(env.root, 'g'), env=None), 'no Session environment table', 'acme-dev2, acme-dev3')


@case
def t_env_values_must_be_plain_identifiers(env):
    for i, bad in enumerate(('x; touch pwned', '$(id)', 'a b', "a'b", '-rf')):
        envr = [DEV_ENV[0], ('acme-dev2', '2', '10', '100', bad), DEV_ENV[2]]
        has_error(env, make_dev(os.path.join(env.root, 'pid%d' % i), env=envr), 'session acme-dev2',
                  'Project id', repr(bad), 'not a plain identifier')
    sess = [DEV_SESSIONS[0], DEV_SESSIONS[1][:4] + ('x; touch pwned',), DEV_SESSIONS[2]]
    has_error(env, make_dev(os.path.join(env.root, 'pv'), sessions=sess), 'session acme-dev2', 'Preview',
              "'x; touch pwned'", 'not a plain identifier')
    good = [DEV_SESSIONS[0], DEV_SESSIONS[1][:4] + ('acme.dev_2-x',), DEV_SESSIONS[2]]
    code, p = env.plan(make_dev(os.path.join(env.root, 'ok'), sessions=good))
    need(code == 0 and not any('plain identifier' in e for e in p['errors']), 'plain values must pass: %r' % p['errors'])


@case
def t_env_census_and_env_wave_rules(env):
    meta = DEV_META[:2]
    has_error(env, make_dev(env.root, meta=meta), 'Env census reports 12 hits and stack supabase', 'no Env wave')
    none = (DEV_META[0], '> **Env census:** 12 hits · 4 files · stack none · 2026-12-01')
    need(env.errors(make_dev(os.path.join(env.root, 'b'), meta=none)) == [], 'stack none needs no Env wave')
    zero = (DEV_META[0], '> **Env census:** 0 hits · 0 files · stack compose · 2026-12-01')
    need(env.errors(make_dev(os.path.join(env.root, 'c'), meta=zero)) == [], '0 hits needs no Env wave')
    has_error(env, make_dev(os.path.join(env.root, 'd'), meta=(DEV_META[0], '> **Env census:** lots')), 'Env census line does not read')
    has_warning(env, make_dev(os.path.join(env.root, 'e'), meta=DEV_META[:1]), 'no Env census line')
    has_error(env, make_dev(os.path.join(env.root, 'f'), meta=DEV_META[:2] + ('> **Env wave:** W9',)), 'Env wave W9 is not in the wave map')
    own = DEV_META[:2] + ('> **Env wave:** W3',)
    has_error(env, make_dev(os.path.join(env.root, 'g'), meta=own), 'Env wave W3 must belong to the main session acme-dev1 (it is in acme-dev2)')
    late = [DEV_WAVES[0], ('W2', '☐', 'acme-dev1', 'H2', '—'), ('W3', '☐', 'acme-dev2', 'H1', '—'), ('W4', '☐', 'acme-dev3', 'H2', 'W2')]
    has_error(env, make_dev(os.path.join(env.root, 'h'), waves=late), 'Env wave W2 must sit in H1, the first milestone with pending waves (it is in H2)')
    done = [DEV_WAVES[0], ('W2', '✅', 'acme-dev1', 'H1', '—')] + DEV_WAVES[2:]
    need(env.errors(make_dev(os.path.join(env.root, 'i'), waves=done)) == [], 'a done Env wave passes')
    early_done = [DEV_WAVES[0], ('W5', '✅', 'acme-dev2', 'H1', '—'), ('W2', '☐', 'acme-dev1', 'H2', '—'),
                  ('W3', '☐', 'acme-dev2', 'H2', '—'), ('W4', '☐', 'acme-dev3', 'H2', '—')]
    need(env.errors(make_dev(os.path.join(env.root, 'j'), waves=early_done)) == [], 'H1 fully done: H2 is the first pending milestone')


@case
def t_env_migration_without_path_warns(env):
    s7 = (prompt('W3', 'a', 'cd dev/acme-api\nnpx prisma migrate dev')
          + '\n' + prompt('W4', 'a', 'cd dev/acme-web\nsupabase db reset'))
    waves = DEV_WAVES[:3] + [('W4', '☐', 'acme-dev3', 'H2', '—')]
    code, p = env.plan(make_dev(env.root, waves=waves, s7=s7))
    need(code == 0, 'warnings never fail: %r' % p['errors'])
    need(any('wave W4 migrates or resets a database in own session acme-dev3' in w and 'Env wave W2' in w for w in p['warnings']),
         'W4 warning %r' % p['warnings'])
    need(not any('wave W3 migrates' in w for w in p['warnings']), 'W3 depends on the Env wave: no warning')


def dev_s7(top):
    r = os.path.join(top, 'acme', 'dev')
    return (prompt('W2', 'a', 'cd dev/acme-dev2/acme-api\nmain work')
            + '\n' + prompt('W3', 'a', 'cd %s/acme-api\nsee dev/acme-api/src/x.ts' % r)
            + '\n' + prompt('W4', 'a', 'cd dev/acme-web\nand %s/acme-api/src\nkeep dev/notes/a.md' % r))


@case
def t_stamp_cwd_relative_paths_and_env_line(env):
    brain = make_dev(env.root, s7=dev_s7(env.root))
    r = os.path.join(env.root, 'acme', 'dev')
    ex = os.path.join(brain, 'execute.md')
    code, out, err = env.run(brain, '--stamp')
    need(code == 0, 'stamp %s %s' % (out, err))
    txt = open(ex, encoding='utf-8').read()
    w2, w3, w4 = (fence_lines(txt, w) for w in ('W2', 'W3', 'W4'))
    need(w2[1] == 'SESSION: acme-dev1 · cwd %s · waits —' % os.path.join(env.root, 'acme') and not w2[2].startswith('ENV:'), 'main: the project root, no ENV: %r' % w2[:3])
    need('cd dev/acme-api' in w2, 'relative path back to the main clone: %r' % w2)
    need(w3[1] == 'SESSION: acme-dev2 · cwd %s/acme-dev2 · waits W2' % r, 'one repo named: still the session root: %r' % w3[1])
    need(w3[2] == 'ENV: %s/acme-dev2/.session-env · dev 2 · dev shift 10 · stack shift 100' % r, 'ENV line %r' % w3[2])
    need('see dev/acme-dev2/acme-api/src/x.ts' in w3 and 'cd %s/acme-dev2/acme-api' % r in w3, 'rewrites %r' % w3)
    need(w4[1] == 'SESSION: acme-dev3 · cwd %s/acme-dev3 · waits W2' % r, 'two repos named: the session root: %r' % w4[1])
    need(w4[2].startswith('ENV: %s/acme-dev3/.session-env · dev 3' % r), 'ENV %r' % w4[2])
    need('cd dev/acme-dev3/acme-web' in w4 and 'keep dev/notes/a.md' in w4 and 'notes' not in out, 'relative unknown stays quiet: %r %s' % (w4, out))
    code, out, err = env.run(brain, '--stamp')
    need(code == 0 and 'unchanged' in out and open(ex, encoding='utf-8').read() == txt, 'idempotent: %s %s' % (out, err))
    need(txt.count('ENV:') == 2, 'one ENV line per own-session fence')
    open(ex, 'w', encoding='utf-8').write(txt.replace('| acme-dev2 | 2 | 10 | 100 |', '| acme-dev2 | 2 | 11 | 101 |'))
    need(env.run(brain, '--stamp')[0] == 0, 'restamp')
    txt2 = open(ex, encoding='utf-8').read()
    need(fence_lines(txt2, 'W3')[2].endswith('dev shift 11 · stack shift 101') and txt2.count('ENV:') == 2, 'ENV line updated in place')
    sw = txt2.replace('| acme-dev1 | Integration | all | main |', '| acme-dev1 | Integration | all | own |').replace(
        '| acme-dev2 | Quoter | all | own |', '| acme-dev2 | Quoter | all | main |').replace(
        '| acme-dev1 | 1 | 0 | 0 |', '| acme-dev1 | 1 | 30 | 300 |').replace('| acme-dev2 | 2 | 11 | 101 |', '| acme-dev2 | 2 | 0 | 0 |')
    sw = sw.replace('> **Env wave:** W2', '> **Env wave:** —').replace('stack supabase', 'stack none')
    open(ex, 'w', encoding='utf-8').write(sw)
    code, out, err = env.run(brain, '--stamp')
    need(code == 0, 'swap main: %s %s' % (out, err))
    w3 = fence_lines(open(ex, encoding='utf-8').read(), 'W3')
    need(not w3[2].startswith('ENV:') and w3[1] == 'SESSION: acme-dev2 · cwd %s · waits W2' % os.path.join(env.root, 'acme'), 'a main session loses its ENV line: %r' % w3[:3])


# ---------------------------------------------------------------- fix round: closed rule, legacy rows, add-columns
def rewrite(path, *pairs):
    txt = open(path, encoding='utf-8').read()
    for a, b in pairs:
        need(a in txt, 'fixture text %r missing' % a)
        txt = txt.replace(a, b)
    open(path, 'w', encoding='utf-8').write(txt)


@case
def t_closed_rule_tags(env):
    """Item 1: ✅, 🔀 with any tag and ⛔ with a supersed/superad/sustitu/reemplaz tag are closed; ⛔ blocked is open."""
    waves = [('W1', '✅', '—', '—', '—'), ('W2', '☐', 'acme-dev1', 'H1', '—'), ('W5', '⛔ superada', '—', '—', '—'),
             ('W6', '🔀 fusionada', '—', '—', '—'), ('W7', '🔀 merged', '—', '—', '—'), ('W8', '⛔ reemplazada por W2', '—', '—', '—'),
             ('W10', '⛔ sustituida', '—', '—', '—'), ('W9', '⛔ blocked', 'acme-dev3', 'H2', 'W2'),
             ('W3', '☐', 'acme-dev2', 'H2', 'W5, W6, W7, W8, W10'), ('W4', '☐', 'acme-dev3', 'H2', 'W9')]
    code, p = env.plan(make_dev(env.root, waves=waves))
    need(code == 0 and p['errors'] == [], 'errors %r' % p['errors'])
    w = {x['id']: x for x in p['waves']}
    need([w[i]['closed'] for i in ('W5', 'W6', 'W7', 'W8', 'W10', 'W9')] == [True] * 5 + [False], 'closed flags %r' % w)
    need(w['W3']['ready'] is True and w['W4']['ready'] is False, 'closed deps never block, a blocked one does')


@case
def t_closed_waves_exempt_like_done(env):
    """Item 2: a superseded or merged wave needs no Session/Milestone, sits in H0 with width 0, takes no place in its
    session, blocks nobody and is never stamped."""
    waves = edit(edit(edit(WAVES, 'W4', glyph='⛔ superseded by W6', dur=5), 'W5', deps='W4'), 'W2', glyph='🔀', session='—', milestone='—')
    r = os.path.join(env.root, 'projects')
    s7 = prompt('W4', 'a', 'cd %s/acme-api\nsuperseded, never stamped' % r) + '\n' + prompt('W6', 'a', 'cd %s/acme-api' % r)
    brain = make(env.root, waves=waves, s7=s7)
    code, p = env.plan(brain)
    need(code == 0 and p['errors'] == [], 'no Session/Milestone duty, no milestone or cross-session dep error: %r' % p['errors'])
    w = {x['id']: x for x in p['waves']}
    need((w['W4']['milestone'], w['W4']['start'], w['W4']['end']) == ('H0', 0, 0), 'superseded in H0, width 0: %r' % w['W4'])
    need((w['W2']['milestone'], w['W2']['start'], w['W2']['end']) == ('H0', 0, 0), 'merged in H0, width 0: %r' % w['W2'])
    ms = {m['id']: m for m in p['milestones']}
    need((ms['H2']['start'], ms['H2']['end']) == (0, 2) and 'W4' not in ms['H2']['waves'], 'H2 ignores the 5-wide W4: %r' % ms['H2'])
    need(w['W6']['waits'] == ['W3', 'W4'] and w['W5']['ready'] is True, 'a dependent of a closed wave is not waiting: %r' % w['W5'])
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    txt = open(os.path.join(brain, 'execute.md'), encoding='utf-8').read()
    need(not any(l.startswith('SESSION:') for l in fence_lines(txt, 'W4')) and fence_lines(txt, 'W6')[1].startswith('SESSION:'),
         'the superseded wave is never stamped')


@case
def t_env_wave_closed_skips_placement(env):
    """Item 4: a superseded Env wave is not checked for its session or milestone."""
    waves = [DEV_WAVES[0], ('W2', '⛔ superada', 'acme-dev2', 'H2', '—'), ('W3', '☐', 'acme-dev2', 'H1', '—'),
             ('W4', '☐', 'acme-dev3', 'H2', 'W2')]
    errs = env.errors(make_dev(env.root, waves=waves))
    need(errs == [], 'no "must sit in" / "must belong" error for a closed Env wave: %r' % errs)


LEGACY = 'Repos — and Workspace — is the old brain-only session (no repos, cwd = the brain); brain-only sessions ended: re-plan the brain with "planifica sesiones"'


@case
def t_legacy_brain_only_row(env):
    """Item 5: Repos — AND Workspace — keeps the old meaning and warns; a dash in Repos with own still means all repos."""
    sess = DEV_SESSIONS[:2] + [('acme-dev3', 'Billing', '—', '—', '—')]
    brain = make_dev(env.root, sessions=sess, env=DEV_ENV[:2])
    code, p = env.plan(brain)
    need(code == 0 and p['errors'] == [], 'a legacy row is valid (no env row needed): %r' % p['errors'])
    need(any(w == 'session acme-dev3: ' + LEGACY for w in p['warnings']), 'warning %r' % p['warnings'])
    s3 = p['sessions'][2]
    need(s3['repos'] == [] and s3['cwd'] == brain and p['waves'][3]['cwd'] == brain, 'no repos, cwd = the brain: %r' % s3)
    p2 = env.plan(make_dev(os.path.join(env.root, 'b')))[1]
    need(p2['sessions'][2]['repos'] == ['acme-api', 'acme-web'] and not any('brain-only' in w for w in p2['warnings']),
         'Repos — with Workspace own = every clone: %r' % p2['sessions'][2])


@case
def t_stamp_rebase_follows_base_branch(env):
    """Item 6: the REBASE line names origin/<base> from the wave's Base branch cell (default main); usage mentions it."""
    brain = make(env.root, s7=s7_text(env.root))
    rewrite(os.path.join(brain, 'task.md'), ('| **W2** | T-W2-1 | — | acme-ctx | main |', '| **W2** | T-W2-1 | — | acme-ctx | `develop` |'),
            ('| **W3** | T-W3-1 | — | acme-ctx | main |', '| **W3** | T-W3-1 | — | acme-ctx | — |'))
    ex = os.path.join(brain, 'execute.md')
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    txt = open(ex, encoding='utf-8').read()
    need(fence_lines(txt, 'W2')[2] == REBASE.replace('origin/main', 'origin/develop'), 'W2 rebases onto develop: %r' % fence_lines(txt, 'W2')[2])
    need(fence_lines(txt, 'W3')[2] == REBASE and fence_lines(txt, 'W4')[2] == REBASE, 'dash / main cell = main')
    rewrite(os.path.join(brain, 'task.md'), ('`develop`', 'release/2.0'))
    need(env.run(brain, '--stamp')[0] == 0, 'restamp')
    txt = open(ex, encoding='utf-8').read()
    need(fence_lines(txt, 'W2')[2] == REBASE.replace('origin/main', 'origin/release/2.0') and txt.count('REBASE:') == 5,
         'the line is replaced in place: %r' % fence_lines(txt, 'W2')[:4])
    code, out, _ = env.run(brain, '--stamp')
    need(code == 0 and 'unchanged' in out, 'idempotent')
    src = open(env.script, encoding='utf-8').read().split('import argparse', 1)[0]
    need('REBASE: fetch and rebase onto origin/<base>' in src, 'usage text mentions the REBASE line')


@case
def t_started_wave_waits_only_for_deps(env):
    """Item 7: a 🔄 wave never waits for the previous wave of its session (the Env wave), only for its deps."""
    waves = DEV_WAVES[:2] + [('W5', '🔄', 'acme-dev1', 'H1', '—'), ('W6', '🔄', 'acme-dev1', 'H1', 'W1')] + DEV_WAVES[2:]
    w = {x['id']: x for x in env.plan(make_dev(env.root, waves=waves))[1]['waves']}
    need(w['W5']['waits'] == [] and w['W6']['waits'] == ['W1'], 'started waves: deps only %r %r' % (w['W5']['waits'], w['W6']['waits']))
    waves = DEV_WAVES[:2] + [('W5', '☐', 'acme-dev1', 'H1', '—')] + DEV_WAVES[2:]
    w = {x['id']: x for x in env.plan(make_dev(os.path.join(env.root, 'b'), waves=waves))[1]['waves']}
    need(w['W5']['waits'] == ['W2'], 'a pending wave still waits for its session: %r' % w['W5']['waits'])


@case
def t_malformed_closed_row_only_warns(env):
    """Item 8: a malformed row (cell count or no closing pipe) is an error for an open wave, a warning for a closed one."""
    rows = ('| ✅ | **W1** | T-W1-1 | — | acme-ctx | — | — | — |\n'
            '| ⛔ superada | **W5** | T-W5-1 | — | acme-ctx | main | — | — | —\n'
            '| ☐ | **W2** | T-W2-1 | — | acme-ctx | main | acme-dev1 | H1 | —\n'
            '| ☐ | **W3** | T-W3-1 | — | acme-ctx | main | acme-dev2 | H2 | W2 |\n'
            '| ☐ | **W4** | T-W4-1 | — | acme-ctx | main | acme-dev3 | H2 | W2 |\n')
    brain = make_dev(env.root, task_rows=rows)
    lines = open(os.path.join(brain, 'task.md'), encoding='utf-8').read().split('\n')
    n = {w: next(i for i, l in enumerate(lines) if '**%s**' % w in l) + 1 for w in ('W1', 'W5', 'W2')}
    p = env.plan(brain)[1]
    w1 = 'task.md line %d: malformed row: 8 cells, expected 9 (wave W1)' % n['W1']
    w5 = 'task.md line %d: malformed row: no closing pipe (wave W5)' % n['W5']
    e2 = 'task.md line %d: malformed row: no closing pipe (wave W2)' % n['W2']
    need(w1 in p['warnings'] and w5 in p['warnings'] and w1 not in p['errors'] and w5 not in p['errors'], 'closed: warnings %r' % p['warnings'])
    need(p['errors'] == [e2], 'open: one error, same text: %r' % p['errors'])


@case
def t_add_columns(env):
    """Item 9: --add-columns inserts Session and Milestone before Depends on, pads rows, skips malformed rows, keeps
    code-span pipes, is idempotent and runs under the brain lock."""
    brain = make_implicit(env.root)
    tk, ex = os.path.join(brain, 'task.md'), os.path.join(brain, 'execute.md')
    rewrite(tk, ('| T-W3-1 |', '| `a|b` T-W3-1 \\| x |'),
            ('| ☐ | **W6** |', '| ✅ | **W0** | T-W0-1 | main | — |\n| ☐ | **W6** |'))
    lines = open(tk, encoding='utf-8').read().split('\n')
    bad = next(i for i, l in enumerate(lines) if '**W0**' in l) + 1
    subprocess.run(['git', 'init', '-q', brain], check=True)
    sys.path.insert(0, HERE)
    import brain_lock
    import threading
    res = {}
    with brain_lock.held(brain):
        th = threading.Thread(target=lambda: res.update(r=env.run(brain, '--add-columns')))
        th.start()
        th.join(0.8)
        need(th.is_alive(), '--add-columns ran while the brain lock was held')
    th.join(20)
    code, out, err = res['r']
    need(code == 0 and 'add-columns written' in out, 'add: %s %s' % (out, err))
    need('warning: task.md line %d: malformed row skipped by --add-columns: 5 cells, expected 7' % bad in out, 'malformed warning: %s' % out)
    t = open(tk, encoding='utf-8').read()
    need('| Base branch | Session | Milestone | Depends on |\n|---|---|---|---|---|---|---|---|---|\n' in t, 'task header %r' % t[:400])
    need('| `a|b` T-W3-1 \\| x | — | acme-ctx | main | — | — | W1 |' in t, 'code span and escaped pipe kept, row padded: %r' % t)
    need('| ✅ | **W0** | T-W0-1 | main | — |\n' in t, 'malformed row untouched')
    e = open(ex, encoding='utf-8').read()
    need('| Base branch | Session | Milestone | Depends on |\n|---|---|---|---|---|---|---|---|\n' in e
         and '| **W4** | T-W4-1 | — | acme-ctx | main | — | — | W1 |' in e, 'execute.md section 5: %r' % e[:600])
    p = env.plan(brain)[1]
    need(p['implicit'] is False and any('wave W2 has no Session' in x for x in p['errors']), 'explicit now, dashes to fill: %r' % p['errors'])
    code, out, err = env.run(brain, '--add-columns')
    need(code == 0 and 'unchanged' in out and open(tk, encoding='utf-8').read() == t and open(ex, encoding='utf-8').read() == e,
         'idempotent: %s %s' % (out, err))


@case
def t_durations_sessions_header_and_missing_warning(env):
    """Item 10: a `Sesiones` / `Sessions` timeframe column is the duration; open waves without one warn once with the count."""
    brain = make(env.root, durations=False)
    p = env.plan(brain)[1]
    need(p['warnings'].count('5 open wave(s) have no duration in the timeframe plan: each counts as 1 session') == 1, 'count %r' % p['warnings'])
    for head in ('Sesiones', 'Sessions'):
        with open(os.path.join(brain, 'plan-timeframe.md'), 'w', encoding='utf-8') as fh:
            fh.write('# Acme\n\n| Ola | %s | Semana |\n|---|---|---|\n| **W2 — X** | 3 | 1 |\n| **W3 — Y** | 2,5 | 1 |\n' % head)
        p = env.plan(brain)[1]
        w = {x['id']: x for x in p['waves']}
        need((w['W2']['duration'], w['W3']['duration']) == (3, 3), '%s column: %r' % (head, (w['W2']['duration'], w['W3']['duration'])))
        need('3 open wave(s) have no duration in the timeframe plan: each counts as 1 session' in p['warnings'], 'count %r' % p['warnings'])


@case
def t_small_rules(env):
    """Item 11: Root N/A is none · no `lane` in help/usage · a repeated Project id · an open wave missing from section 5."""
    for k, v in enumerate(('N/A', 'n/a')):
        top = os.path.join(env.root, 'r%d' % k)
        p = env.plan(make_dev(top, meta=('> **Root:** %s' % v,) + DEV_META[1:]))[1]
        need(not p['root'].endswith('/' + v) and p['root'].endswith('/projects'), 'Root %s falls back to the walk: %r' % (v, p['root']))
    h = subprocess.run([sys.executable, '-B', env.script, '--help'], capture_output=True, text=True)
    src = open(env.script, encoding='utf-8').read().split('import argparse', 1)[0]
    need(h.returncode == 0 and 'lane' not in h.stdout.lower() and 'lane' not in src.lower(), 'lane in help/usage')
    has_error(env, make_dev(os.path.join(env.root, 'pid'), env=DEV_ENV[:2] + [('acme-dev3', '3', '20', '200', 'acme-dev2')]),
              'Session environment: Project id acme-dev2 is shared by acme-dev2, acme-dev3')
    brain = make(os.path.join(env.root, 'miss'))
    ex = os.path.join(brain, 'execute.md')
    txt = open(ex, encoding='utf-8').read().split('\n')
    open(ex, 'w', encoding='utf-8').write('\n'.join(l for l in txt if not l.startswith(('| **W5** |', '| **W1** |'))))
    ws = env.plan(brain)[1]['warnings']
    need('wave W5 is open in task.md but missing from the execute.md section 5 wave map' in ws
         and not any('wave W1 is open' in w for w in ws), 'missing-row warning %r' % ws)


# ---------------------------------------------------------------- 0.28.0: PLAN line and --claim
GIT_ID = {'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'}
PLAN_RX = re.compile(r'^PLAN: (\S+) · ([0-9a-f]{12})$')
EXIT_STALE, EXIT_REFUSED = 5, 6


def git(cwd, *args, check=True):
    p = subprocess.run(['git', '-C', cwd] + list(args), capture_output=True, text=True, env=dict(os.environ, **GIT_ID))
    need(p.returncode == 0 or not check, 'git %s: %s' % (' '.join(args), p.stderr))
    return p.stdout.strip()


def gitify(env, brain):
    """Commit the brain, give it a bare remote (`origin`) and a second clone of that remote (`other`); returns (remote, other)."""
    remote, other = os.path.join(env.root, 'remote.git'), os.path.join(env.root, 'other')
    git(brain, 'init', '-q', '-b', 'main')
    git(brain, 'add', '-A')
    git(brain, 'commit', '-q', '-m', 'init')
    subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', remote], check=True)
    git(brain, 'remote', 'add', 'origin', remote)
    git(brain, 'push', '-q', '-u', 'origin', 'main')
    subprocess.run(['git', 'clone', '-q', remote, other], check=True, capture_output=True, env=dict(os.environ, **GIT_ID))
    return remote, other


def claim(env, brain, *args, cwd=None, path=None, extra=None):
    run_env = {'PATH': path or os.environ.get('PATH', ''), 'HOME': env.home}
    run_env.update(GIT_ID)
    run_env.update(extra or {})
    p = subprocess.run([sys.executable, '-B', env.script, '--brain', brain] + list(args), capture_output=True, text=True,
                       env=run_env, cwd=cwd)
    return p.returncode, p.stdout, p.stderr


def read_text(brain, name):
    with open(os.path.join(brain, name), encoding='utf-8') as fh:
        return fh.read()


def edit_text(brain, name, old, new):
    txt = read_text(brain, name)
    need(old in txt, 'fixture: %r not in %s' % (old, name))
    with open(os.path.join(brain, name), 'w', encoding='utf-8') as fh:
        fh.write(txt.replace(old, new, 1))


def plan_of(brain, wid):
    """(fp on the PLAN line of the wave's first fence, fence lines)."""
    lines = fence_lines(read_text(brain, 'execute.md'), wid)
    got = [PLAN_RX.match(l) for l in lines if l.startswith('PLAN:')]
    need(len(got) == 1 and got[0] and got[0].group(1) == wid, 'one PLAN line for %s in %r' % (wid, lines[:6]))
    return got[0].group(2), lines


def stamped_brain(env, **kw):
    kw.setdefault('s7', s7_text(env.root))
    brain = make(env.root, **kw)
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    return brain


def glyph_of_wave(brain, wid, name='task.md'):
    row = next(l for l in read_text(brain, name).split('\n') if '**%s**' % wid in l)
    return row.split('|')[1].strip()


@case
def t_plan_line_stamp_writes_and_is_idempotent(env):
    brain = stamped_brain(env)
    txt = read_text(brain, 'execute.md')
    fp, w2 = plan_of(brain, 'W2')
    need(max(i for i, l in enumerate(w2) if l.startswith(('SESSION:', 'ENV:', 'REBASE:'))) < w2.index('PLAN: W2 · ' + fp),
         'PLAN comes after SESSION, ENV and REBASE: %r' % w2[:5])
    need(not any(l.startswith('PLAN:') for l in fence_lines(txt, 'W1')), 'the closed wave W1 carries no PLAN line')
    need(txt.count('\nPLAN: ') == 5, 'one PLAN line per pending wave: %d' % txt.count('\nPLAN: '))
    code, out, _ = env.run(brain, '--stamp')
    need(code == 0 and 'unchanged' in out and read_text(brain, 'execute.md') == txt, 're-stamp is a no-op')


@case
def t_plan_fp_stable_across_restamp_and_session_line(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W3')[0]
    txt = read_text(brain, 'execute.md')
    line = next(l for l in txt.split('\n') if l.startswith('SESSION: acme-quoter') and 'W1, W2' in l)
    edit_text(brain, 'execute.md', line, 'SESSION: acme-old · cwd /x · waits W9')
    need(env.run(brain, '--stamp')[0] == 0 and plan_of(brain, 'W3')[0] == fp and read_text(brain, 'execute.md') == txt,
         'a changed SESSION line neither moves the fp nor survives a re-stamp')


@case
def t_plan_fp_changes_with_the_fence_text(env):
    brain = stamped_brain(env)
    fp2, fp3 = plan_of(brain, 'W2')[0], plan_of(brain, 'W3')[0]
    edit_text(brain, 'execute.md', 'base work', 'base work and a new step')  # W4
    need(env.run(brain, '--stamp')[0] == 0, 're-stamp')
    need(plan_of(brain, 'W2')[0] == fp2 and plan_of(brain, 'W3')[0] == fp3, 'other waves keep their fp')
    edit_text(brain, 'execute.md', 'work in %s/acme-web/src' % os.path.join(env.root, 'projects'), 'work elsewhere')
    need(env.run(brain, '--stamp')[0] == 0 and plan_of(brain, 'W2')[0] != fp2, 'the fence text moved the fp of W2')


@case
def t_plan_line_removed_when_the_wave_closes(env):
    brain = stamped_brain(env)
    edit_text(brain, 'task.md', '| ☐ | **W5**', '| ✅ | **W5**')
    need(env.run(brain, '--stamp')[0] == 0, 're-stamp')
    need(not any(l.startswith(('PLAN:', 'SESSION:')) for l in fence_lines(read_text(brain, 'execute.md'), 'W5')), 'closed wave lost its stamp lines')


def body_of(lines):
    return [l for l in lines if not l.startswith(('SESSION:', 'ENV:', 'REBASE:', 'PLAN:'))]


@case
def t_stamp_keeps_the_body_of_an_in_progress_wave_with_a_current_plan_line(env):
    """A new repo of the session makes `--stamp` rewrite paths; a wave already in progress whose PLAN line is current keeps its text
    (its fp, so the planner's --publish is not refused for it), one with no or an old PLAN line is stamped as before."""
    brain = stamped_brain(env)
    root = os.path.join(env.root, 'projects')
    fp, before = plan_of(brain, 'W2')
    edit_text(brain, 'task.md', '| ☐ | **W2**', '| 🔄 | **W2**')
    edit_text(brain, 'execute.md', '| acme-quoter | Quoter engine | acme-api | own |', '| acme-quoter | Quoter engine | acme-api, acme-web | own |')
    kept = read_text(brain, 'execute.md')
    code, out, err = env.run(brain, '--stamp')
    need(code == 0, 'stamp: %s %s' % (out, err))
    fp2, after = plan_of(brain, 'W2')
    need(fp2 == fp and body_of(after) == body_of(before) and 'work in %s/acme-web/src' % root in after, 'W2 text moved: %r' % after)
    need('PLAN line out of date' not in env.run(brain, '--check')[1], 'check warns about what stamp left')
    edit_text(brain, 'execute.md', 'PLAN: W2 · ' + fp, 'PLAN: W2 · ' + '0' * 12)  # an out-of-date PLAN line: stamped as today
    need(env.run(brain, '--stamp')[0] == 0, 'stamp 2')
    need('work in %s/acme-quoter/acme-web/src' % root in plan_of(brain, 'W2')[1], 'an old PLAN line is rewritten: %r' % plan_of(brain, 'W2')[1])
    edit_text(brain, 'execute.md', 'PLAN: W3 · ' + plan_of(brain, 'W3')[0] + '\n', '')
    edit_text(brain, 'task.md', '| ☐ | **W3**', '| 🔄 | **W3**')
    edit_text(brain, 'execute.md', 'old %s/acme-quoter/acme-api stays' % root, 'old %s/acme-web stays' % root)
    need(env.run(brain, '--stamp')[0] == 0 and 'old %s/acme-quoter/acme-web stays' % root in fence_lines(read_text(brain, 'execute.md'), 'W3'),
         'no PLAN line: stamped as today')


@case
def t_publish_after_a_second_session_is_added_keeps_an_in_progress_wave(env):
    """Adding a session puts a REBASE line into every fence: in the planner's clone an in-progress wave keeps its fence, so
    the publish is not refused (exit 7) for a wave nobody re-planned."""
    solo = [w[:2] + ('acme-base',) + w[3:] for w in WAVES]
    brain, other, pb, root = planner_setup(env, sessions=[SESSIONS[0], PLANNER_ROW], waves=solo)
    for w in ('W2', 'W3'):  # the earlier waves of the session merge, then the dev claims W4 (no stamp after the claim)
        edit_text(brain, 'task.md', '| ☐ | **%s**' % w, '| ✅ | **%s**' % w)
    git(brain, 'commit', '-qam', 'W2, W3 merged')
    git(brain, 'push', '-q')
    code, out, err = claim(env, brain, '--claim', 'W4', '--plan', plan_of(brain, 'W4')[0], '--session', 'acme-base')
    need(code == 0 and 'claim ok' in out, 'the dev claims W4: %d %s %s' % (code, out, err))
    git(pb, 'pull', '-q')
    before = fence_lines(read_text(pb, 'execute.md'), 'W4')
    need(not any(l.startswith('REBASE:') for l in before), 'fixture: one session, no REBASE line')
    edit_text(pb, 'execute.md', W_PLAN, '| acme-docs | Docs lane | — | — | — |\n' + W_PLAN)
    restamp_planner(env, pb, root)
    after = fence_lines(read_text(pb, 'execute.md'), 'W4')
    need(not any(l.startswith('REBASE:') for l in after) and any(l.startswith('REBASE:') for l in fence_lines(read_text(pb, 'execute.md'), 'W6')),
         'the planner clone keeps the in-progress fence as it is, the pending ones get the line: %r' % after[:4])
    code, out, err = pub(env, pb, root, '--publish', '-m', 'second session', '--', AUDIT, 'execute.md')
    need(code == 0, 'publish: %d %s %s' % (code, out, err))
    # in the shared brain the line is stamped as today
    need(claim(env, brain, '--stamp')[0] == 0, 'stamp in the shared brain')


ENV_TABLE = ('\n### Session environment\n\n| Session | Dev | Dev shift | Stack shift | Project id |\n|---|---|---|---|---|\n'
             '| acme-base | 1 | 0 | 0 | — |\n| acme-quoter | 2 | 10 | 100 | acme-quoter |\n| acme-docs | 3 | 20 | 200 | acme-docs |\n')


def claimed_wave_setup(env, with_env=False, **kw):
    """Planner setup where W3 (acme-quoter, deps W1) follows W2 of its session, which is stamped as pending and then closes; a dev
    claims W3 with a plain --claim (no stamp after it) and the planner clone pulls. Returns (brain, pb, root, W3's fence)."""
    brain, other, pb, root = planner_setup(env, **kw)
    edit_text(brain, 'task.md', '| ☐ | **W2**', '| ✅ | **W2**')
    if with_env:  # the session environment rows (and what they need) arrive with the plan, as ENV lines in the fences
        edit_text(brain, 'execute.md', '\n### Milestones', ENV_TABLE + '\n### Milestones')
        edit_text(brain, 'execute.md', '\n> **Max sessions:**', '\n> **Env census:** 12 hits · 4 files · stack none · 2026-12-01\n> **Max sessions:**')
        c = claim(env, brain, '--root', root, '--stamp')
        need(c[0] == 0, 'stamp with the env rows: %s %s' % c[1:])
    git(brain, 'commit', '-qam', 'W2 merged')
    git(brain, 'push', '-q')
    cwd = os.path.join(root, 'acme-quoter')
    os.makedirs(cwd)
    code, out, err = claim(env, brain, '--claim', 'W3', '--plan', plan_of(brain, 'W3')[0], cwd=cwd)
    need(code == 0 and 'claim ok' in out, 'the dev claims W3: %d %s %s' % (code, out, err))
    git(pb, 'pull', '-q')
    return brain, pb, root, fence_lines(read_text(pb, 'execute.md'), 'W3')


@case
def t_publish_after_a_plain_claim_keeps_the_session_line_of_the_wave(env):
    """A claim drops the previous wave of the session from the waits (the stamp writes the line of a ☐ wave): the planner's --stamp
    must not move that SESSION line, the publish of another wave is not refused (exit 7)."""
    brain, pb, root, before = claimed_wave_setup(env)
    need(any(l.startswith('SESSION:') and l.endswith('waits W1, W2') for l in before), 'fixture: the line is the one written for a ☐ wave: %r' % before[:3])
    edit_text(pb, 'execute.md', 'brain only %s/acme-docs/acme-api untouched' % root, 'brain only %s/acme-docs/acme-api untouched, more' % root)  # W5
    restamp_planner(env, pb, root)
    need(fence_lines(read_text(pb, 'execute.md'), 'W3') == before, 'W3 fence moved: %r' % fence_lines(read_text(pb, 'execute.md'), 'W3'))
    code, out, err = pub(env, pb, root, '--publish', '-m', 'replan W5', '--', AUDIT, 'execute.md')
    need(code == 0 and 'published ~W5' in out, 'publish: %d %s %s' % (code, out, err))


def add_wave_in_session(pb, root, wid, ses, ms, deps, before=None):
    """The planner adds a ☐ wave of session `ses` (+ a phase-a fence) to both maps: last, or just above wave `before`."""
    row_t = '| ☐ | **%s** | T-%s-1 | — | acme-ctx | main | %s | %s | %s |\n' % (wid, wid, ses, ms, deps)
    row_e = '| **%s** | T-%s-1 | — | acme-ctx | main | %s | %s | %s |\n' % (wid, wid, ses, ms, deps)
    t, e = read_text(pb, 'task.md'), read_text(pb, 'execute.md')
    if before:
        i = t.rindex('\n', 0, t.index('| **%s** |' % before)) + 1
        t = t[:i] + row_t + t[i:]
        j = e.index('| **%s** |' % before)
        e = e[:j] + row_e + e[j:]
    else:
        i = t.index('\n## Logbook')
        t = t[:i].rstrip('\n') + '\n' + row_t.rstrip('\n') + t[i:]
        j = e.index('\n\n### Sessions')
        e = e[:j].rstrip('\n') + '\n' + row_e.rstrip('\n') + e[j:]
    e += '\n' + prompt(wid, 'a', 'cd %s/acme-api\nnew work' % root, claim=True)
    open(os.path.join(pb, 'task.md'), 'w', encoding='utf-8').write(t)
    open(os.path.join(pb, 'execute.md'), 'w', encoding='utf-8').write(e)


def publish_keeps_w3(env, pb, root, before, paths=('execute.md',)):
    restamp_planner(env, pb, root)
    need(fence_lines(read_text(pb, 'execute.md'), 'W3') == before, 'W3 fence moved: %r' % fence_lines(read_text(pb, 'execute.md'), 'W3'))
    code, out, err = pub(env, pb, root, '--publish', '-m', 'replan', '--', AUDIT, *paths)
    need(code == 0, 'publish: %d %s %s' % (code, out, err))


@case
def t_publish_keeps_the_session_line_when_map_order_differs_from_milestone_order(env):
    """W3 sits above W2 in the map but W2 (H1) is scheduled before W3 (H2): the kept line is not rebuilt from either order."""
    waves = [WAVES[0], WAVES[2], WAVES[1]] + WAVES[3:]
    brain, pb, root, before = claimed_wave_setup(env, waves=waves)
    need(any(l.startswith('SESSION:') and l.endswith('waits W1, W2') for l in before), 'fixture: %r' % before[:3])
    edit_text(pb, 'execute.md', 'brain only %s/acme-docs/acme-api untouched' % root, 'brain only %s/acme-docs/acme-api untouched, more' % root)
    publish_keeps_w3(env, pb, root, before)


@case
def t_publish_keeps_the_session_line_when_a_wave_is_added_before_the_claimed_one(env):
    brain, pb, root, before = claimed_wave_setup(env)
    add_wave_in_session(pb, root, 'W7', 'acme-quoter', 'H2', '—', before='W3')
    publish_keeps_w3(env, pb, root, before, paths=('task.md', 'execute.md'))


def move_row_above(pb, name, wid, above):
    """The planner moves the map row of wave `wid` just above the row of wave `above` (task.md or execute.md)."""
    ls = read_text(pb, name).split('\n')
    row = ls.pop(next(k for k, l in enumerate(ls) if l.startswith('|') and '**%s**' % wid in l))
    ls.insert(next(k for k, l in enumerate(ls) if l.startswith('|') and '**%s**' % above in l), row)
    open(os.path.join(pb, name), 'w', encoding='utf-8').write('\n'.join(ls))


@case
def t_publish_keeps_the_session_line_when_the_row_of_a_closed_dep_moves(env):
    """W3 depends on W1, W4 (both closed); the planner moves W4's row above W1's: the deps change order, not content, so the kept
    line stays. A really different dep list is refused (t_publish_refuses_new_deps_of_a_claimed_wave)."""
    waves = [WAVES[0], WAVES[1], ('W3', '☐', 'acme-quoter', 'H2', 'W1, W4', 2), ('W4', '✅', 'acme-base', 'H2', 'W1', 1)] + WAVES[4:]
    brain, pb, root, before = claimed_wave_setup(env, waves=waves)
    need(any(l.startswith('SESSION:') and l.endswith('waits W1, W4, W2') for l in before), 'fixture: the line is the one the claim left: %r' % before[:3])
    move_row_above(pb, 'task.md', 'W4', 'W1')
    move_row_above(pb, 'execute.md', 'W4', 'W1')
    edit_text(pb, 'execute.md', 'brain only %s/acme-docs/acme-api untouched' % root, 'brain only %s/acme-docs/acme-api untouched, more' % root)
    publish_keeps_w3(env, pb, root, before, paths=('task.md', 'execute.md'))


@case
def t_stamp_refreshes_the_session_line_when_the_extra_wait_is_of_another_session(env):
    """Only one more wave of the wave's own session after its deps is the leftover of the ☐ stamp: W4 is acme-base's."""
    brain, pb, root, before = claimed_wave_setup(env)
    edit_text(pb, 'execute.md', 'waits W1, W2', 'waits W1, W4')
    restamp_planner(env, pb, root)
    line = [l for l in fence_lines(read_text(pb, 'execute.md'), 'W3') if l.startswith('SESSION:')][0]
    need(line.endswith('waits W1'), 'the line is refreshed to the deps: %r' % line)


PLAIN_S7 = s7_text


def s7_with_web(root, claim=False):
    r = os.path.join(root, 'projects')
    return PLAIN_S7(root, claim).replace('old %s/acme-docs/acme-api stays' % r, 'old %s/acme-docs/acme-api stays\nalso %s/acme-web/x' % (r, r))


@case
def t_stamp_says_a_held_wave_keeps_old_paths_only_when_they_would_change(env):
    globals()['s7_text'] = s7_with_web
    try:
        brain, pb, root, before = claimed_wave_setup(env)
    finally:
        globals()['s7_text'] = PLAIN_S7
    code, out, err = claim(env, pb, '--root', root, '--stamp')
    need(code == 0 and 'in progress' not in out, 'nothing would change, no note: %d %s %s' % (code, out, err))
    edit_text(pb, 'execute.md', '| acme-quoter | Quoter engine | acme-api | own |', '| acme-quoter | Quoter engine | acme-api, acme-web | own |')
    code, out, err = claim(env, pb, '--root', root, '--stamp')
    notes = [l for l in out.split('\n') if 'in progress' in l]
    need(code == 0 and len(notes) == 1 and 'W3' in notes[0] and 'until it closes' in notes[0], 'one note for W3: %d %s %s' % (code, out, err))
    web = lambda ls: [l for l in ls if 'acme-web/x' in l]
    need(web(fence_lines(read_text(pb, 'execute.md'), 'W3')) == web(before), 'the held body keeps its old paths')


@case
def t_publish_after_a_plain_claim_in_a_module_brain(env):
    """The same flow as the plain-claim publish, the plan living in <brain>/mod-a: every command carries --module."""
    brain = make(env.root, sessions=PLANNER_SESSIONS, s7=s7_text(env.root, True))
    mod = os.path.join(brain, 'mod-a')
    os.makedirs(os.path.join(mod, 'qa'))
    for f in ('task.md', 'execute.md', 'timeframe-plan.md'):
        shutil.move(os.path.join(brain, f), os.path.join(mod, f))
    edit_text(mod, 'task.md', '| ☐ | **W2**', '| ✅ | **W2**')
    need(claim(env, brain, '--module', 'mod-a', '--stamp')[0] == 0, 'stamp')
    open(os.path.join(mod, AUDIT), 'w', encoding='utf-8').write('PLAN-AUDIT: PASS · contradictions 0 · open 0\n\n| id | A | B |\n')
    remote, other = gitify(env, brain)
    root = os.path.join(env.root, 'projects')
    pb = os.path.join(root, 'acme-planner', 'ai-brain')
    os.makedirs(os.path.dirname(pb))
    subprocess.run(['git', 'clone', '-q', remote, pb], check=True, capture_output=True, env=dict(os.environ, **GIT_ID))
    git_config_root(pb, root, env.root)
    pm = os.path.join(pb, 'mod-a')
    cwd = os.path.join(root, 'acme-quoter')
    os.makedirs(cwd)
    code, out, err = claim(env, brain, '--module', 'mod-a', '--claim', 'W3', '--plan', plan_of(mod, 'W3')[0], cwd=cwd)
    need(code == 0 and 'claim ok' in out, 'the dev claims W3: %d %s %s' % (code, out, err))
    git(pb, 'pull', '-q')
    before = fence_lines(read_text(pm, 'execute.md'), 'W3')
    edit_text(pm, 'execute.md', 'brain only %s/acme-docs/acme-api untouched' % root, 'brain only %s/acme-docs/acme-api untouched, more' % root)
    need(claim(env, pb, '--module', 'mod-a', '--root', root, '--stamp')[0] == 0, 'planner stamp')
    need(fence_lines(read_text(pm, 'execute.md'), 'W3') == before, 'W3 fence moved')
    seal_dir(env, pm)
    code, out, err = claim(env, pb, '--module', 'mod-a', '--root', root, '--publish', '-m', 'replan W5', '--', 'mod-a/' + AUDIT,
                           'mod-a/execute.md')
    need(code == 0 and 'published ~W5' in out, 'publish: %d %s %s' % (code, out, err))


def refused_change(env, what):
    """A real change of the claimed wave W3 (not the claim's own SESSION line) still ends in exit 7."""
    brain, pb, root, before = claimed_wave_setup(env, with_env=what == 'env')
    if what == 'env':
        need(any(l.startswith('ENV:') for l in before), 'fixture: the fence has an ENV line: %r' % before[:4])
    edit = {'cwd': None,
            'deps': ('| **W3** | T-W3-1 | — | acme-ctx | main | acme-quoter | H2 | W1 |', '| **W3** | T-W3-1 | — | acme-ctx | main | acme-quoter | H2 | W1, W4 |'),
            'env': ('| acme-quoter | 2 | 10 | 100 | acme-quoter |', '| acme-quoter | 2 | 11 | 100 | acme-quoter |')}[what]
    if what == 'cwd':  # the wave moves to a session with another folder
        edit_text(pb, 'task.md', '| main | acme-quoter | H2 | W1 |', '| main | acme-docs | H2 | W1 |')
        edit_text(pb, 'execute.md', '| main | acme-quoter | H2 | W1 |', '| main | acme-docs | H2 | W1 |')
    else:
        edit_text(pb, 'execute.md', *edit)
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'change ' + what, '--', AUDIT, 'execute.md')
    need(code == 7 and 'wave W3 is 🔄' in err, '%s: expected exit 7, got %d %s %s' % (what, code, out, err))


@case
def t_publish_refuses_a_new_cwd_of_a_claimed_wave(env):
    refused_change(env, 'cwd')


@case
def t_publish_refuses_new_deps_of_a_claimed_wave(env):
    refused_change(env, 'deps')


@case
def t_publish_refuses_a_new_environment_of_a_claimed_wave(env):
    refused_change(env, 'env')


@case
def t_claim_that_commits_a_hand_flipped_row_says_claim_ok(env):
    """The row was flipped to 🔄 by hand while HEAD still has ☐: the claim commits the flip, so it is a claim ok, not `already claimed`."""
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    remote, other = gitify(env, brain)
    edit_text(brain, 'task.md', '| ☐ | **W2**', '| 🔄 | **W2**')
    cwd = os.path.join(env.root, 'projects', 'acme-quoter')
    os.makedirs(cwd)
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, cwd=cwd)
    need(code == 0 and 'claim ok: wave W2' in out and 'already claimed' not in out, 'hand flip: %d %s %s' % (code, out, err))
    git(other, 'pull', '-q')
    need(glyph_of_wave(other, 'W2') == '🔄', 'our commit is on the remote')
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, cwd=cwd)
    need(code == 0 and 'already claimed' in out, 'a second run commits nothing: %d %s %s' % (code, out, err))


@case
def t_claim_with_a_remote_but_no_tracking_branch_says_how_to_push(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    gitify(env, brain)
    git(brain, 'branch', '--unset-upstream')
    cwd = os.path.join(env.root, 'projects', 'acme-quoter')
    os.makedirs(cwd)
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, cwd=cwd)
    need(code == 0 and glyph_of_wave(brain, 'W2') == '🔄' and 'no upstream' in out + err, 'local claim: %d %s %s' % (code, out, err))
    need('other clones cannot see this claim: git -C %s push -u origin main' % brain in err, 'the push line: %r' % err)


def no_upstream_claim(env, remotes, detach=False):
    """A stamped brain with `remotes` ({name: url}, replacing origin) and no tracking branch, W2 claimed: (code, out, err)."""
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    remote, other = gitify(env, brain)
    git(brain, 'branch', '--unset-upstream')
    git(brain, 'remote', 'remove', 'origin')
    for name in remotes:
        git(brain, 'remote', 'add', name, remote)
    if detach:
        git(brain, 'checkout', '-q', '--detach')
    cwd = os.path.join(env.root, 'projects', 'acme-quoter')
    os.makedirs(cwd)
    return brain, claim(env, brain, '--claim', 'W2', '--plan', fp, cwd=cwd)


@case
def t_no_tracking_hint_names_origin_among_several_remotes(env):
    brain, (code, out, err) = no_upstream_claim(env, ['aaa', 'origin'])
    need(code == 0 and 'push -u origin main' in err, 'origin wins over the alphabetical first: %d %s' % (code, err))


@case
def t_no_tracking_hint_names_the_only_remote(env):
    brain, (code, out, err) = no_upstream_claim(env, ['upstream'])
    need(code == 0 and 'push -u upstream main' in err, 'the only remote: %d %s' % (code, err))


@case
def t_no_tracking_hint_leaves_a_placeholder_for_several_remotes_without_origin(env):
    brain, (code, out, err) = no_upstream_claim(env, ['aaa', 'bbb'])
    need(code == 0 and 'push -u <remote> main' in err, 'placeholder: %d %s' % (code, err))


@case
def t_no_tracking_hint_on_a_detached_head_says_to_check_out_the_branch(env):
    brain, (code, out, err) = no_upstream_claim(env, ['origin'], detach=True)
    lines = [l for l in err.split('\n') if 'other clones cannot see this claim' in l]
    need(code == 0 and len(lines) == 1 and 'HEAD is detached' in lines[0] and 'check out' in lines[0] and 'same --claim' in lines[0]
         and 'push -u' not in err, 'detached HEAD: %d %s' % (code, err))


@case
def t_git_calls_never_see_the_pathspec_variables(env):
    """Every git call of --claim and --publish runs without GIT_*_PATHSPECS, the brain's hooks see stock pathspec rules."""
    log = os.path.join(env.root, 'git-env.log')
    shim = os.path.join(env.root, 'bin')
    os.makedirs(shim)
    real = shutil.which('git')
    with open(os.path.join(shim, 'git'), 'w', encoding='utf-8') as fh:
        fh.write('#!/bin/sh\n[ -n "$GIT_ICASE_PATHSPECS$GIT_GLOB_PATHSPECS$GIT_LITERAL_PATHSPECS$GIT_NOGLOB_PATHSPECS" ] && echo "$*" >> "%s"\nexec "%s" "$@"\n' % (log, real))
    os.chmod(os.path.join(shim, 'git'), 0o755)
    path = shim + os.pathsep + os.environ.get('PATH', '')
    extra = {'GIT_ICASE_PATHSPECS': '1', 'GIT_GLOB_PATHSPECS': '1'}
    brain, other, pb, root = planner_setup(env)
    fp = plan_of(brain, 'W2')[0]
    cwd = os.path.join(root, 'acme-quoter')
    os.makedirs(cwd)
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, cwd=cwd, path=path, extra=extra)
    need(code == 0, 'claim: %d %s %s' % (code, out, err))
    git(pb, 'pull', '-q')
    edit_text(pb, 'execute.md', 'brain only %s/acme-docs/acme-api untouched' % root, 'brain only %s/acme-docs/acme-api untouched, more' % root)  # W5
    restamp_planner(env, pb, root)
    code, out, err = claim(env, pb, '--root', root, '--publish', '-m', 'replan W5', '--', AUDIT, 'execute.md', path=path, extra=extra)
    need(code == 0 and 'published ~W5' in out, 'publish: %d %s %s' % (code, out, err))
    edit_text(pb, 'execute.md', 'untouched, more', 'untouched, more still')
    restamp_planner(env, pb, root)
    code, out, err = claim(env, pb, '--root', root, '--publish', '-m', 'replan W5 again', '--', AUDIT, 'execute.md', path=path,
                           extra={'GIT_NOGLOB_PATHSPECS': '1'})  # one variable alone
    need(code == 0 and 'published ~W5' in out, 'publish under NOGLOB alone: %d %s %s' % (code, out, err))
    git(brain, 'branch', '--unset-upstream')  # a claim with no tracking branch asks git for the remotes and the branch too
    code, out, err = claim(env, brain, '--claim', 'W4', '--plan', plan_of(brain, 'W4')[0], '--session', 'acme-base', path=path, extra=extra)
    need(code == 0 and 'no upstream' in out and 'push -u' in err, 'no-upstream claim: %d %s %s' % (code, out, err))
    seen = open(log, encoding='utf-8').read() if os.path.exists(log) else ''
    need(not seen, 'git calls that saw a pathspec variable: %s' % seen[:400])


@case
def t_claim_happy_path_flips_and_pushes(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    remote, other = gitify(env, brain)
    cwd = os.path.join(env.root, 'projects', 'acme-quoter')
    os.makedirs(cwd)
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, cwd=cwd)  # session inferred from the cwd
    need(code == 0, 'claim: %s %s' % (out, err))
    need(out.count('brain-lock: committed') == 1 and out.count('claim ok') == 1, 'a winning claim says committed once and claim ok once: %s' % out)
    need(glyph_of_wave(brain, 'W2') == '🔄', 'task.md flipped')
    git(other, 'pull', '-q')
    need(glyph_of_wave(other, 'W2') == '🔄' and glyph_of_wave(other, 'W3') == '☐', 'the flip is on the remote, only W2')
    need(git(brain, 'status', '--porcelain') == '', 'nothing left dirty')
    code, out, _ = env.run(brain, '--json')
    w2 = next(w for w in json.loads(out)['waves'] if w['id'] == 'W2')
    need(w2['status'] == '🔄' and not w2['ready'], 'W2 in progress, not ready')


@case
def t_claim_session_inferred_at_the_main_sessions_stamped_cwd(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W4')[0]
    gitify(env, brain)
    plan = env.plan(brain)[1]
    cwd = os.path.expanduser(next(s for s in plan['sessions'] if s['id'] == 'acme-base')['cwd'])
    need(os.path.realpath(cwd) == os.path.realpath(env.root), 'the main session cwd is the project root: %s' % cwd)
    code, out, err = claim(env, brain, '--claim', 'W4', '--plan', fp, cwd=cwd)  # no --session: inferred from the cwd
    need(code == 0 and 'acme-base' in out, 'main cwd claim: %d %s %s' % (code, out, err))
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', plan_of(brain, 'W2')[0], cwd=os.path.dirname(env.root))
    need(code == EXIT_REFUSED and 'cannot tell your session' in err, 'a cwd outside every session stays ambiguous: %d %s' % (code, err))


@case
def t_claim_flips_the_execute_md_map_too(env):
    brain = make(env.root, s7=s7_text(env.root))
    txt = read_text(brain, 'execute.md')
    txt = txt.replace('| Wave | Tasks | Gate |', '| Status | Wave | Tasks | Gate |').replace('|---|---|---|---|---|---|---|---|\n| **W1**', '|---|---|---|---|---|---|---|---|---|\n| **W1**')
    for w, g in (('W1', '✅'), ('W2', '☐'), ('W3', '☐'), ('W4', '☐'), ('W5', '☐'), ('W6', '☐')):
        txt = txt.replace('| **%s** | T-%s-1' % (w, w), '| %s | **%s** | T-%s-1' % (g, w, w), 1)
    with open(os.path.join(brain, 'execute.md'), 'w', encoding='utf-8') as fh:
        fh.write(txt)
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    fp = plan_of(brain, 'W2')[0]
    gitify(env, brain)
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    need(code == 0, 'claim: %s %s' % (out, err))
    need(glyph_of_wave(brain, 'W2') == '🔄' and glyph_of_wave(brain, 'W2', 'execute.md') == '🔄', 'both maps flipped')
    need(glyph_of_wave(brain, 'W3', 'execute.md') == '☐', 'only the claimed wave')


@case
def t_claim_stale_fp_is_refused_and_nothing_flips(env):
    brain = stamped_brain(env)
    gitify(env, brain)
    before = read_text(brain, 'task.md')
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', '000000000000', '--session', 'acme-quoter')
    need(code == EXIT_STALE, 'exit %d: %s %s' % (code, out, err))
    msg = (out + err).strip().split('\n')
    need(len(msg) == 1 and 'stale' in msg[0] and 'status-digest' in msg[0] and '--prompt' in msg[0], 'one line naming the fix: %r' % msg)
    need(read_text(brain, 'task.md') == before and git(brain, 'status', '--porcelain') == '', 'nothing flipped')
    code, _, err = claim(env, brain, '--claim', 'W2', '--session', 'acme-quoter')
    need(code != 0 and 'plan' in err, 'an explicit brain requires --plan: %r' % err)


@case
def t_claim_refuses_not_yours_not_ready_not_pending(env):
    brain = stamped_brain(env)
    gitify(env, brain)
    before = read_text(brain, 'task.md')
    cases = [('W2', 'acme-base', 'acme-quoter'),   # another session's wave
             ('W3', 'acme-quoter', 'W2'),          # waits still open
             ('W1', 'acme-base', 'not pending'),   # done
             ('W9', 'acme-base', 'W9')]            # unknown
    for wid, ses, needle in cases:
        fp = plan_of(brain, wid)[0] if wid not in ('W1', 'W9') else '0' * 12
        code, out, err = claim(env, brain, '--claim', wid, '--plan', fp, '--session', ses)
        msg = (out + err).strip().split('\n')
        need(code == EXIT_REFUSED and len(msg) == 1 and needle in msg[0], '%s as %s: exit %d %r' % (wid, ses, code, msg))
        need(read_text(brain, 'task.md') == before and git(brain, 'status', '--porcelain') == '', '%s: nothing flipped' % wid)
    need(len({EXIT_STALE, EXIT_REFUSED, 3, 4}) == 4, 'distinct codes')


@case
def t_claim_is_idempotent_for_the_owner(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    gitify(env, brain)
    args = ('--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    need(claim(env, brain, *args)[0] == 0, 'first claim')
    head = git(brain, 'rev-parse', 'HEAD')
    code, out, err = claim(env, brain, *args)
    need(code == 0 and 'already claimed' in out + err and git(brain, 'rev-parse', 'HEAD') == head, 'second claim: %s %s' % (out, err))
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-base')
    need(code == EXIT_REFUSED, 'another session never takes a claimed wave: %d %s' % (code, err))


SHIM = """#!/bin/sh
# git shim: before the 2nd `fetch` of the claim, another session pushes a re-plan of W2
if [ "$1" = "-C" ] && [ "$3" = "fetch" ] || [ "$1" = "fetch" ]; then
  n=$(cat "$SHIM_DIR/n" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "$SHIM_DIR/n"
  if [ "$n" = "2" ]; then
    "$REAL_GIT" -C "$SHIM_OTHER" pull -q
    "$REAL_GIT" -C "$SHIM_OTHER" apply "$SHIM_DIR/replan.patch" && "$REAL_GIT" -C "$SHIM_OTHER" commit -q -am replan && "$REAL_GIT" -C "$SHIM_OTHER" push -q
  fi
fi
exec "$REAL_GIT" "$@"
"""


@case
def t_claim_race_replan_between_sync_and_push(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    remote, other = gitify(env, brain)
    # another session's uncommitted hunk in the same file the claim flips
    tk = os.path.join(brain, 'task.md')
    open(tk, 'a', encoding='utf-8').write('- other session: uncommitted note\n')
    dirty = read_text(brain, 'task.md')
    # the remote re-plans W2 (its fence text) after the claim's own first sync
    new_ex = read_text(other, 'execute.md').replace('work in %s/acme-web/src' % os.path.join(env.root, 'projects'), 'work elsewhere')
    shim = os.path.join(env.root, 'shim')
    os.makedirs(shim)
    with open(os.path.join(other, 'execute.md'), 'w', encoding='utf-8') as fh:
        fh.write(new_ex)
    need(env.run(other, '--stamp', '--root', os.path.join(env.root, 'projects'))[0] == 0, 'the re-plan is stamped')
    open(os.path.join(shim, 'replan.patch'), 'w', encoding='utf-8').write(git(other, 'diff') + '\n')
    git(other, 'checkout', '--', 'execute.md')
    real = shutil.which('git')
    open(os.path.join(shim, 'git'), 'w', encoding='utf-8').write(SHIM)
    os.chmod(os.path.join(shim, 'git'), 0o755)
    run_env = {'PATH': shim + os.pathsep + os.environ.get('PATH', ''), 'HOME': env.home, 'REAL_GIT': real, 'SHIM_DIR': shim,
               'SHIM_OTHER': other}
    run_env.update(GIT_ID)
    p = subprocess.run([sys.executable, '-B', env.script, '--brain', brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter'],
                       capture_output=True, text=True, env=run_env)
    need(p.returncode == 4 and 'stale prompt for wave W2' in p.stderr, 'verify fails on the synced tree: exit %d: %s %s' % (p.returncode, p.stdout, p.stderr))
    need(read_text(brain, 'task.md') == dirty, 'flip undone by the inverse edit, the other hunk byte for byte: %r' % read_text(brain, 'task.md')[-200:])
    need('ahead' not in git(brain, 'status', '-sb'), 'no own commit left')
    git(other, 'pull', '-q')
    need(glyph_of_wave(other, 'W2') == '☐', 'nothing pushed')


@case
def t_claim_implicit_brain_without_plan(env):
    brain = os.path.join(env.root, 'ai', 'ai-brain')
    os.makedirs(brain)
    rows = ''.join('| %s | **W%d** | T-W%d-1 | — | %s |\n' % (g, k, k, d) for k, g, d in ((1, '✅', '—'), (2, '☐', 'W1'), (3, '☐', 'W2'), (4, '☐', 'W3')))
    with open(os.path.join(brain, 'task.md'), 'w', encoding='utf-8') as fh:
        fh.write('# Acme\n\n## Wave map\n\n| Status | Wave | Tasks | Gate | Depends on |\n|---|---|---|---|---|\n' + rows + '\n## Logbook\n')
    need(env.plan(brain)[1]['implicit'] is True, 'fixture is implicit')
    gitify(env, brain)
    code, out, err = claim(env, brain, '--claim', 'W2')
    need(code == 0, 'implicit claim: %s %s' % (out, err))
    need(glyph_of_wave(brain, 'W2') == '🔄' and git(brain, 'status', '--porcelain') == '', 'flipped and pushed')
    code, out, err = claim(env, brain, '--claim', 'W4')
    need(code == EXIT_REFUSED and 'W3' in err + out, 'wave N+1 waits for wave N: %d %s' % (code, err))


@case
def t_claim_skips_an_untracked_execute_md_that_does_not_name_the_wave(env):
    brain = os.path.join(env.root, 'ai', 'ai-brain')
    os.makedirs(brain)
    rows = ''.join('| %s | **W%d** | T-W%d-1 | — | %s |\n' % (g, k, k, d) for k, g, d in ((1, '✅', '—'), (2, '☐', 'W1')))
    with open(os.path.join(brain, 'task.md'), 'w', encoding='utf-8') as fh:
        fh.write('# Acme\n\n## Wave map\n\n| Status | Wave | Tasks | Gate | Depends on |\n|---|---|---|---|---|\n' + rows + '\n## Logbook\n')
    gitify(env, brain)
    scratch = os.path.join(brain, 'execute.md')
    with open(scratch, 'w', encoding='utf-8') as fh:
        fh.write('# scratch notes, not committed\n')
    code, out, err = claim(env, brain, '--claim', 'W2')
    need(code == 0, 'claim ignores the scratch file: %s %s' % (out, err))
    need(glyph_of_wave(brain, 'W2') == '🔄', 'flipped')
    need(git(brain, 'status', '--porcelain') == '?? execute.md', 'scratch file still untracked: %r' % git(brain, 'status', '--porcelain'))
    need(open(scratch, encoding='utf-8').read() == '# scratch notes, not committed\n','scratch text unchanged')
    need('execute.md' not in git(brain, 'ls-tree', '--name-only', '@{u}').split(), 'scratch file not pushed')



# ---------------------------------------------------------------- the planner session
PLANNER_ROW = ('acme-planner', 'Planning', '—', 'planner', '—')
W_PLAN = '| acme-planner | Planning | — | planner | — |\n'


def planner_brain(env, sessions=None, **kw):
    return make(env.root, sessions=SESSIONS + [PLANNER_ROW] if sessions is None else sessions, **kw)


@case
def t_planner_row_is_valid_and_leaves_the_dev_lists_alone(env):
    brain = planner_brain(env, s7=s7_text(os.path.join(env.root)))
    code, p = env.plan(brain)
    need(code == 0 and p['errors'] == [], 'planner row is valid: %r' % p['errors'])
    root = os.path.join(env.root, 'projects')
    need(p['planner'] == {'name': 'acme-planner', 'cwd': os.path.join(root, 'acme-planner'),
                          'brain': os.path.join(root, 'acme-planner', 'ai-brain'),
                          'brain_repo': os.path.join(root, 'acme-planner', 'ai-brain')}, 'planner block %r' % p['planner'])
    need([s['id'] for s in p['sessions']] == ['acme-base', 'acme-quoter', 'acme-docs'], 'sessions stay dev-only')
    need(all(w['session'] != 'acme-planner' for w in p['waves']), 'no wave of the planner')
    need(p['max_sessions'] == 3, 'Max sessions untouched (3 devs + planner, no error)')
    need(env.plan(make_without(env))[1]['planner'] is None, 'no planner row, planner null')


def make_without(env):
    shutil.rmtree(os.path.join(env.root, 'ai'), ignore_errors=True)
    shutil.rmtree(os.path.join(env.root, 'projects'), ignore_errors=True)
    return make(env.root)


@case
def t_planner_needs_no_env_row_and_is_never_in_the_environment(env):
    top = os.path.join(env.root, 'top')
    brain = make_dev(top, sessions=DEV_SESSIONS + [('acme-planner', 'Planning', '—', 'planner', '—')])
    code, p = env.plan(brain)
    need(code == 0 and p['errors'] == [], 'env table without a planner row is fine: %r' % p['errors'])
    need([s['id'] for s in p['sessions']] == ['acme-dev1', 'acme-dev2', 'acme-dev3'], 'dev lists only')
    brain2 = make_dev(os.path.join(env.root, 'top2'), sessions=DEV_SESSIONS + [('acme-planner', 'Planning', '—', 'planner', '—')],
                      env=DEV_ENV + [('acme-planner', '4', '30', '300', 'acme-planner')])
    has_error(env, brain2, 'planner acme-planner', 'environment')


@case
def t_planner_errors(env):
    brain = planner_brain(env, sessions=SESSIONS + [PLANNER_ROW, ('acme-review', 'x', '—', 'planner', '—')])
    has_error(env, brain, 'more than one planner session', 'acme-planner', 'acme-review')
    shutil.rmtree(env.root)
    os.makedirs(env.root)
    brain = planner_brain(env, waves=edit(WAVES, 'W5', session='acme-planner'))
    has_error(env, brain, 'planner acme-planner owns wave W5')
    shutil.rmtree(env.root)
    os.makedirs(env.root)
    brain = planner_brain(env, sessions=SESSIONS + [('acme-dev4', 'x', '—', 'planner', '—')])
    has_error(env, brain, 'acme-dev4', 'ends in dev<N>')
    shutil.rmtree(env.root)
    os.makedirs(env.root)
    brain = planner_brain(env, sessions=SESSIONS + [('acme-planner', 'x', '—', 'planner', 'acme-prev')])
    has_error(env, brain, 'acme-planner', 'no Preview')
    shutil.rmtree(env.root)
    os.makedirs(env.root)
    brain = planner_brain(env, sessions=[PLANNER_ROW], waves=[(w, g, 'acme-planner', m, d, n) for w, g, s, m, d, n in WAVES])
    has_error(env, brain, 'needs at least one dev session')


@case
def t_planner_in_an_implicit_brain_is_an_error(env):
    brain = make_implicit(env.root)
    ex = os.path.join(brain, 'execute.md')
    txt = read_text(brain, 'execute.md')
    open(ex, 'w', encoding='utf-8').write(txt.replace('\n## 6.', '\n### Sessions\n\n| Session | Goal | Repos | Workspace | Preview |\n|---|---|---|---|---|\n' + W_PLAN + '\n## 6.', 1))
    has_error(env, brain, 'needs explicit sessions')


@case
def t_planner_prompt_is_deterministic_and_shaped(env):
    brain = planner_brain(env)
    c1, o1, e1 = env.run(brain, '--planner-prompt')
    c2, o2, _ = env.run(brain, '--planner-prompt')
    need(c1 == 0 and o1 == o2 and o1.startswith('LAUNCH: /model fable · /effort max\n\n```text\nSESSION: acme-planner · cwd '),
         'deterministic, launch line outside the block: %r %r' % (o1[:120], e1))
    body = o1.split('```text\n')[1].split('\n```')[0].split('\n')
    root = os.path.join(env.root, 'projects')
    need(body[0] == 'SESSION: acme-planner · cwd %s · waits —' % os.path.join(root, 'acme-planner'), body[0])
    need(body[1] == 'BRAIN: %s' % os.path.join(root, 'acme-planner', 'ai-brain'), body[1])
    steps = [l[:2] for l in body if re.match(r'^\d\. ', l)]
    need(steps == ['0.', '1.', '2.', '3.', '4.', '5.', '6.', '7.', '8.'], 'steps 0-8 %r' % steps)
    need('session-workspace --brain %s --session acme-planner --refresh' % brain in o1 and 'status-digest --brain' in o1
         and '--publish' in o1 and 'NEW follow-up wave' in o1, 'the named commands and rules')
    need('--root' not in o1 and '--module' not in o1 and 'Every command below' not in o1 and 'qa/plan-audit.md' in o1, 'commands take --brain only; PATHS names the seal')
    need('courier-preflight %s --block-only --account auto --only prompts.html' % brain in o1, 'the prompts line')
    shutil.rmtree(env.root)
    os.makedirs(env.root)
    c3, _, e3 = env.run(make(env.root), '--planner-prompt')
    need(c3 == 1 and 'no planner declared' in e3, 'no planner, no prompt: %d %s' % (c3, e3))


@case
def t_planner_prompt_of_a_module_brain_carries_the_module(env):
    brain = planner_brain(env, s7=s7_text(env.root))
    mod = os.path.join(brain, 'mod-a')
    os.makedirs(mod)
    for f in ('task.md', 'execute.md', 'timeframe-plan.md'):
        shutil.move(os.path.join(brain, f), os.path.join(mod, f))
    code, out, err = env.run(brain, '--module', 'mod-a', '--planner-prompt')
    need(code == 0, 'module planner prompt: %d %s' % (code, err))
    cmds = re.findall(r'(?:session-workspace|status-digest|session-plan|plan-audit) --brain \S+[^`\n]*', out)
    need(len(cmds) >= 5 and all('--module mod-a' in c for c in cmds), 'every command carries --module: %r' % cmds)
    need('--only mod-a/prompts.html' in out, 'the module prompts page')


PLANNER_SESSIONS = SESSIONS[:2] + [('acme-docs', 'Docs lane', 'acme-api', 'own', 'acme-docs'), PLANNER_ROW]


AUDIT = 'qa/plan-audit.md'


def seal_dir(env, d):
    """Touch the audit report of `d` (it must be newer than the documents) and seal it with plan_audit."""
    os.utime(os.path.join(d, AUDIT), None)
    p = subprocess.run([sys.executable, '-B', os.path.join(HERE, 'plan_audit.py'), '--brain', d, '--seal'], capture_output=True, text=True,
                       env={'PATH': os.environ.get('PATH', ''), 'HOME': env.home})
    need(p.returncode == 0, 'seal: %s %s' % (p.stdout, p.stderr))


def git_config_root(pb, root, project):
    """What `session-workspace --create` stores in the planner's clone of the brain."""
    git(pb, 'config', 'adcm.root', root)
    git(pb, 'config', 'adcm.projectRoot', project)


def planner_setup(env, sessions=None, claim=True, sealed=True, root_line=None, configured=True, **kw):
    """Stamped brain with a planner row, a CLAIM step in every pending prompt and a sealed audit report, its remote, `other` (a
    second clone standing for the shared brain) and the planner's own clone under `<root>/acme-planner/ai-brain`; returns
    (main brain, other, planner clone, projects root)."""
    brain = stamped_brain(env, sessions=PLANNER_SESSIONS if sessions is None else sessions, s7=s7_text(env.root, claim), **kw)
    if root_line:
        edit_text(brain, 'execute.md', '\n> **Max sessions:**', '\n' + root_line + '\n> **Max sessions:**')
    if sealed:
        os.makedirs(os.path.join(brain, 'qa'))
        open(os.path.join(brain, AUDIT), 'w', encoding='utf-8').write('PLAN-AUDIT: PASS · contradictions 0 · open 0\n\n| id | A | B |\n')
        seal_dir(env, brain)
    remote, other = gitify(env, brain)
    root = os.path.join(env.root, 'projects')
    pb = os.path.join(root, 'acme-planner', 'ai-brain')
    os.makedirs(os.path.dirname(pb))
    subprocess.run(['git', 'clone', '-q', remote, pb], check=True, capture_output=True, env=dict(os.environ, **GIT_ID))
    if configured:
        git_config_root(pb, root, env.root)
    return brain, other, pb, root


def pub(env, pb, root, *args):
    return claim(env, pb, '--root', root, *args)


def add_wave_text(pb, root, wid='W7', deps='W6', fence=True):
    """The planner's edit: a new wave in both maps (+ a prompt), stamped."""
    row_t = '| ☐ | **%s** | T-%s-1 | — | acme-ctx | main | acme-base | H3 | %s |\n' % (wid, wid, deps)
    row_e = '| **%s** | T-%s-1 | — | acme-ctx | main | acme-base | H3 | %s |\n' % (wid, wid, deps)
    t = read_text(pb, 'task.md')
    i = t.index('\n## Logbook')
    open(os.path.join(pb, 'task.md'), 'w', encoding='utf-8').write(t[:i].rstrip('\n') + '\n' + row_t + t[i:])
    e = read_text(pb, 'execute.md')
    j = e.index('\n\n### Sessions')
    open(os.path.join(pb, 'execute.md'), 'w', encoding='utf-8').write(e[:j].rstrip('\n') + '\n' + row_e.rstrip('\n') + e[j:])
    if fence:
        with open(os.path.join(pb, 'execute.md'), 'a', encoding='utf-8') as fh:
            fh.write('\n' + prompt(wid, 'a', 'cd %s/acme-api\nnew work' % root, claim=True))


def restamp_planner(env, pb, root):
    need(claim(env, pb, '--root', root, '--stamp')[0] == 0, 'stamp')
    if os.path.isfile(os.path.join(pb, AUDIT)):
        seal_dir(env, pb)


def last_change(pb):
    return [l for l in read_text(pb, 'plan-changes.md').split('\n') if l.startswith('| 20')]


@case
def t_publish_adds_waves(env):
    brain, other, pb, root = planner_setup(env)
    add_wave_text(pb, root, 'W7')
    add_wave_text(pb, root, 'W8', deps='W7')
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--check')
    need(code == 0, 'check clean: %s' % out)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7 and W8', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0 and 'published +W7 +W8' in out, 'publish: %d %s %s' % (code, out, err))
    need(git(pb, 'status', '--porcelain') == '' and git(pb, 'rev-parse', 'HEAD') == git(pb, 'rev-parse', 'origin/main'), 'pushed, clean')
    git(other, 'pull', '-q')
    need(read_text(other, 'task.md').count('**W7**') == 1 and 'PLAN: W7' in read_text(other, 'execute.md'), 'the remote has the waves')
    rows = last_change(other)
    need(len(rows) == 1 and re.match(r'^\| \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ \| acme-planner \| \+W7 \+W8 \| add W7 and W8 \|$', rows[0]), 'row %r' % rows)
    need(read_text(other, 'plan-changes.md').startswith('# Plan changes\n') and '| Time | Planner | Waves | Message |' in read_text(other, 'plan-changes.md'),
         'header created')
    # a second publish appends one more row
    add_wave_text(pb, root, 'W9', deps='W8')
    restamp_planner(env, pb, root)
    need(pub(env, pb, root, '--publish', '-m', 'add W9', '--', AUDIT, 'task.md', 'execute.md')[0] == 0, 'second publish')
    need(len(last_change(pb)) == 2 and last_change(pb)[1].split(' | ')[2] == '+W9', 'two rows %r' % last_change(pb))


@case
def t_publish_replans_a_pending_wave(env):
    brain, other, pb, root = planner_setup(env)
    edit_text(pb, 'execute.md', 'work in %s/acme-web/src' % root, 'work elsewhere')
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'replan W2', '--', AUDIT, 'execute.md')
    need(code == 0 and 'published ~W2' in out, 'replan: %d %s %s' % (code, out, err))
    need(last_change(pb)[0].split(' | ')[2] == '~W2', 'row %r' % last_change(pb))
    # removing a pending wave
    t = read_text(pb, 'task.md')
    open(os.path.join(pb, 'task.md'), 'w', encoding='utf-8').write(''.join(l + '\n' for l in t.split('\n') if '**W5**' not in l).rstrip('\n') + '\n')
    e = read_text(pb, 'execute.md')
    open(os.path.join(pb, 'execute.md'), 'w', encoding='utf-8').write(''.join(l + '\n' for l in e.split('\n') if '**W5**' not in l).rstrip('\n') + '\n')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'drop W5', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0 and 'published -W5' in out, 'remove: %d %s %s' % (code, out, err))


@case
def t_publish_row_leaves_out_waves_that_end_as_upstream_has_them(env):
    """An earlier unpushed commit changed W2, a new edit puts it back: the row names only what differs from the upstream."""
    brain, other, pb, root = planner_setup(env)
    text, tasks = read_text(pb, 'execute.md'), read_text(pb, 'task.md')
    edit_text(pb, 'execute.md', 'work in %s/acme-web/src' % root, 'work elsewhere')
    add_wave_text(pb, root, 'W8')  # added and removed again: no `+W8`, no `-W8`
    restamp_planner(env, pb, root)
    git(pb, 'add', '-A')
    git(pb, 'commit', '-q', '-m', 'wip: W2 changed, not pushed')
    open(os.path.join(pb, 'execute.md'), 'w', encoding='utf-8').write(text)  # back to the upstream text
    open(os.path.join(pb, 'task.md'), 'w', encoding='utf-8').write(tasks)
    add_wave_text(pb, root, 'W7')
    restamp_planner(env, pb, root)
    need(fence_lines(read_text(pb, 'execute.md'), 'W2') == fence_lines(text, 'W2'), 'fixture: W2 is back to the upstream text')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0 and 'published +W7 ·' in out, 'publish: %d %s %s' % (code, out, err))
    need(last_change(pb)[0].split(' | ')[2] == '+W7', 'row %r' % last_change(pb))


@case
def t_publish_refuses_early_on_a_started_wave(env):
    brain, other, pb, root = planner_setup(env)
    for name in ('task.md', 'execute.md'):  # a dev claimed W2 and the planner has pulled it
        txt = read_text(other, name)
        row = next(l for l in txt.split('\n') if '**W2**' in l)
        open(os.path.join(other, name), 'w', encoding='utf-8').write(txt.replace(row, row.replace('☐', '🔄', 1) if name == 'task.md' else row))
    git(other, 'commit', '-q', '-am', 'claim W2')
    git(other, 'push', '-q')
    git(pb, 'pull', '-q')
    edit_text(pb, 'execute.md', 'work in %s/acme-web/src' % root, 'work elsewhere')
    restamp_planner(env, pb, root)
    edited = read_text(pb, 'execute.md')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'replan W2', '--', AUDIT, 'execute.md')
    need(code == 7 and 'wave W2 is 🔄 (acme-quoter)' in err and 'NEW follow-up wave' in err, 'early refusal 7: %d %s' % (code, err))
    need(read_text(pb, 'execute.md') == edited and not os.path.exists(os.path.join(pb, 'plan-changes.md')), 'nothing touched')
    need(git(pb, 'rev-parse', 'HEAD') == git(pb, 'rev-parse', 'origin/main'), 'nothing committed')


@case
def t_publish_with_nothing_to_publish_exits_0_without_a_row(env):
    brain, other, pb, root = planner_setup(env)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'nothing', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0 and 'nothing to publish' in out, 'no change: %d %s %s' % (code, out, err))
    need(not os.path.exists(os.path.join(pb, 'plan-changes.md')) and git(pb, 'rev-parse', 'HEAD') == git(pb, 'rev-parse', 'origin/main'),
         'no row, no commit')


@case
def t_publish_of_files_with_no_wave_change_adds_no_row(env):
    brain, other, pb, root = planner_setup(env)
    with open(os.path.join(pb, 'task.md'), 'a', encoding='utf-8') as fh:
        fh.write('\nA note for the owner.\n')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'note', '--', AUDIT, 'task.md')
    need(code == 0 and 'published' in out, 'files only: %d %s %s' % (code, out, err))
    need(not os.path.exists(os.path.join(pb, 'plan-changes.md')), 'no — row in plan-changes.md')
    git(other, 'pull', '-q')
    need('A note for the owner.' in read_text(other, 'task.md') and git(pb, 'rev-parse', 'HEAD') == git(pb, 'rev-parse', 'origin/main'), 'pushed')


@case
def t_publish_refuses_a_prompt_that_names_the_planner_clone(env):
    brain, other, pb, root = planner_setup(env)
    add_wave_text(pb, root, 'W7')
    edit_text(pb, 'execute.md', 'new work', 'new work: read %s/qa/plan-audit.md' % pb)
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 1 and 'W7' in err and 'planner clone' in err and "devs' brain path" in err, 'refused naming the wave: %d %s' % (code, err))
    need(git(pb, 'rev-parse', 'HEAD') == git(pb, 'rev-parse', 'origin/main') and not os.path.exists(os.path.join(pb, 'plan-changes.md')), 'nothing written')
    edit_text(pb, 'execute.md', 'read %s/qa/plan-audit.md' % pb, 'read %s/qa/plan-audit.md' % brain)
    restamp_planner(env, pb, root)
    need(pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')[0] == 0, 'the devs brain path publishes')


@case
def t_publish_refuses_other_callers_and_broken_plans(env):
    brain, other, pb, root = planner_setup(env)
    add_wave_text(pb, root, 'W7')
    restamp_planner(env, pb, root)
    code, out, err = claim(env, brain, '--publish', '-m', 'x', '--', AUDIT, 'task.md')
    need(code == EXIT_REFUSED and 'only the planner publishes' in err, 'a dev brain: %d %s' % (code, err))
    plain = os.path.join(env.root, 'plain')
    os.makedirs(plain)
    code, out, err = claim(env, make(plain), '--publish', '-m', 'x', '--', AUDIT, 'task.md')
    need(code == EXIT_REFUSED and 'declares no planner' in err, 'no planner row: %d %s' % (code, err))
    code, out, err = pub(env, pb, root, '--publish', '--', AUDIT, 'task.md')
    need(code == 64, 'a message is required: %d' % code)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'x')
    need(code == 64, 'paths are required: %d' % code)
    edit_text(pb, 'task.md', '| acme-base | H3 | W6 |', '| acme-base | H9 | W6 |')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'x', '--', AUDIT, 'task.md')
    need(code == 1 and 'refusing to publish' in err, '--check errors refuse: %d %s' % (code, err))
    edit_text(pb, 'task.md', '| acme-base | H9 | W6 |', '| acme-base | H3 | W6 |')
    edit_text(pb, 'execute.md', 'new work', 'newer work')  # no re-stamp: the PLAN line is out of date
    code, out, err = pub(env, pb, root, '--publish', '-m', 'x', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 1 and 'PLAN line out of date: W7' in err, 'stale PLAN refuses: %d %s' % (code, err))


RACE_SHIM = """#!/bin/sh
# git shim: before the first `push` of the publish, another session pushes its commit (the working copy `other`)
if [ "$1" = "-C" ] && [ "$3" = "push" ]; then
  if [ ! -f "$SHIM_DIR/done" ]; then
    : > "$SHIM_DIR/done"
    "$REAL_GIT" -C "$SHIM_OTHER" pull -q
    "$REAL_GIT" -C "$SHIM_OTHER" apply "$SHIM_DIR/other.patch" && "$REAL_GIT" -C "$SHIM_OTHER" commit -q -am other && "$REAL_GIT" -C "$SHIM_OTHER" push -q
  fi
fi
exec "$REAL_GIT" "$@"
"""


def with_race(env, other, patch):
    shim = os.path.join(env.root, 'shim')
    os.makedirs(shim)
    open(os.path.join(shim, 'other.patch'), 'w', encoding='utf-8').write(patch + '\n')
    open(os.path.join(shim, 'git'), 'w', encoding='utf-8').write(RACE_SHIM)
    os.chmod(os.path.join(shim, 'git'), 0o755)
    return {'PATH': shim + os.pathsep + os.environ.get('PATH', ''), 'REAL_GIT': shutil.which('git'), 'SHIM_DIR': shim, 'SHIM_OTHER': other}


def run_with(env, pb, root, extra, *args):
    run_env = {'HOME': env.home}
    run_env.update(GIT_ID)
    run_env.update(extra)
    p = subprocess.run([sys.executable, '-B', env.script, '--brain', pb, '--root', root] + list(args), capture_output=True, text=True, env=run_env)
    return p.returncode, p.stdout, p.stderr


def claim_patch(other, wid):
    """The diff of a dev claiming `wid` (☐ → 🔄 in both wave maps), applied then undone in `other`."""
    for name in ('task.md', 'execute.md'):
        flip = read_text(other, name)
        row = next(l for l in flip.split('\n') if '**%s**' % wid in l)
        if name == 'task.md':
            open(os.path.join(other, name), 'w', encoding='utf-8').write(flip.replace(row, row.replace('☐', '🔄', 1), 1))
    patch = git(other, 'diff')
    git(other, 'checkout', '--', '.')
    return patch


@case
def t_publish_race_a_dev_claims_the_replanned_wave(env):
    brain, other, pb, root = planner_setup(env)
    edit_text(pb, 'execute.md', '\nold ', '\nolder ' )
    restamp_planner(env, pb, root)
    edited = {n: read_text(pb, n) for n in ('task.md', 'execute.md')}
    extra = with_race(env, other, claim_patch(other, 'W3'))
    code, out, err = run_with(env, pb, root, extra, '--publish', '-m', 'replan W3', '--', AUDIT, 'execute.md')
    need(code == 4 and 'wave W3 was claimed or closed upstream' in err and 'acme-quoter' in err, 'exit 4 naming wave and owner: %d %s' % (code, err))
    need(len([l for l in err.split('\n') if l.startswith('session-plan: publish refused')]) == 1 and 'sync --discard' in err
         and 're-apply every hunk except the named waves' in err and 'plan-audit --seal → --publish' in err
         and '--stamp → the plan auditor → plan-audit --seal' in err, 'one recovery line, with the audit step: %s' % err)
    need(not os.path.exists(os.path.join(pb, 'plan-changes.md')), 'the plan-changes row is gone (file it created too)')
    need(read_text(pb, 'execute.md') == edited['execute.md'] and read_text(pb, 'task.md') == edited['task.md'], 'working edits intact')
    need('ahead' not in git(pb, 'status', '-sb'), 'no own commit left')
    git(other, 'pull', '-q')
    need(glyph_of_wave(other, 'W3') == '🔄' and 'goes' not in read_text(other, 'execute.md'), 'only the claim reached the remote')


@case
def t_publish_textual_conflict_exits_3(env):
    brain, other, pb, root = planner_setup(env)
    edit_text(pb, 'execute.md', '\nold ', '\nolder ' )
    restamp_planner(env, pb, root)
    edited = read_text(pb, 'execute.md')
    edit_text(other, 'execute.md', '\nold ', '\noldest ')
    git(other, 'commit', '-q', '-am', 'someone else edits the same line')
    git(other, 'push', '-q')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'replan W3', '--', AUDIT, 'execute.md')
    need(code == 3 and 'publish refused (exit 3' in err and 'sync --discard' in err, 'exit 3: %d %s' % (code, err))
    need(read_text(pb, 'execute.md') == edited and not os.path.exists(os.path.join(pb, 'plan-changes.md')), 'edits intact, no row')


# ---- merge-friendliness (item 5): sessions that touch different waves rebase without a textual conflict
def second_clone(env, remote, name):
    path = os.path.join(env.root, name)
    subprocess.run(['git', 'clone', '-q', remote, path], check=True, capture_output=True, env=dict(os.environ, **GIT_ID))
    return path


def rebase_clean(clone, remote_branch='origin/main'):
    git(clone, 'fetch', '-q')
    p = subprocess.run(['git', '-C', clone, 'rebase', remote_branch], capture_output=True, text=True, env=dict(os.environ, **GIT_ID))
    return p.returncode == 0, p.stdout + p.stderr


@case
def t_a_dev_claim_and_the_planners_new_waves_rebase_clean(env):
    brain, other, pb, root = planner_setup(env)
    dev = other
    for name in ('task.md', 'execute.md'):  # the dev claims W3 (not the last row of the maps)
        txt = read_text(dev, name)
        row = next(l for l in txt.split('\n') if '**W3**' in l)
        if name == 'task.md':
            open(os.path.join(dev, name), 'w', encoding='utf-8').write(txt.replace(row, row.replace('☐', '🔄', 1), 1))
    git(dev, 'commit', '-q', '-am', 'claim W3')
    git(dev, 'push', '-q')
    add_wave_text(pb, root, 'W7')
    add_wave_text(pb, root, 'W8', deps='W7')
    restamp_planner(env, pb, root)
    git(pb, 'add', '-A')
    git(pb, 'commit', '-q', '-m', 'plan')
    ok, msg = rebase_clean(pb)
    need(ok, 'claim of a middle row + new waves at the end: %s' % msg)
    need(glyph_of_wave(pb, 'W3') == '🔄' and read_text(pb, 'task.md').count('**W7**') == 1, 'both landed')


def seal_setup(env):
    """Two clones of one brain with a sealed plan-audit report (the report is static, the waves differ)."""
    brain = stamped_brain(env)
    os.makedirs(os.path.join(brain, 'qa'))
    open(os.path.join(brain, 'qa', 'plan-audit.md'), 'w', encoding='utf-8').write('PLAN-AUDIT: PASS · contradictions 0 · open 0\n\n| id | A | B |\n')
    time.sleep(1.1)
    open(os.path.join(brain, 'execute.md'), 'a', encoding='utf-8').write('')
    audit = os.path.join(HERE, 'plan_audit.py')
    return brain, audit


def seal(env, brain, audit):
    os.utime(os.path.join(brain, 'qa', 'plan-audit.md'), None)
    p = subprocess.run([sys.executable, '-B', audit, '--brain', brain, '--seal'], capture_output=True, text=True, env={'PATH': os.environ.get('PATH', ''), 'HOME': env.home})
    need(p.returncode == 0, 'seal: %s %s' % (p.stdout, p.stderr))


@case
def t_a_dev_seal_and_the_planners_seal_of_other_waves_rebase_clean(env):
    brain, audit = seal_setup(env)
    seal(env, brain, audit)
    remote, dev = gitify(env, brain)
    planner = second_clone(env, remote, 'planner')
    time.sleep(1.1)  # the two seals carry different times
    # the dev re-plans W2 and seals; the planner re-plans W5 and seals (rows two apart: W2 .. W5)
    edit_text(dev, 'execute.md', 'work in %s/acme-web/src' % os.path.join(env.root, 'projects'), 'work elsewhere')
    seal(env, dev, audit)
    git(dev, 'commit', '-q', '-am', 'dev seal')
    git(dev, 'push', '-q')
    edit_text(planner, 'execute.md', 'brain only %s/acme-api untouched' % os.path.join(env.root, 'projects'), 'brain only, planned again')
    time.sleep(1.1)
    seal(env, planner, audit)
    git(planner, 'commit', '-q', '-am', 'planner seal')
    ok, msg = rebase_clean(planner)
    need(ok, 'seals of different waves rebase without a textual conflict: %s' % msg)
    audit_txt = read_text(planner, 'qa/plan-audit.md')
    need(audit_txt.count('plan-audit:seal:start') == 1 and 'sealed:' not in audit_txt, 'one block, no shared line')
    code = subprocess.run([sys.executable, '-B', audit, '--brain', planner, '--check'], capture_output=True, text=True,
                          env={'PATH': os.environ.get('PATH', '')}).returncode
    need(code == 0, 'the merged seal checks ok (both waves sealed): exit %d' % code)


@case
def t_the_plan_line_warning_and_the_claim_refusal(env):
    brain = stamped_brain(env)
    need('PLAN line out of date' not in ''.join(env.plan(brain)[1]['warnings']), 'a fresh stamp is not out of date')
    fp = plan_of(brain, 'W2')[0]
    edit_text(brain, 'execute.md', 'brain only', 'brain only (edited)')
    edit_text(brain, 'execute.md', 'work in', 'work now in')
    code, out, err = env.run(brain, '--check')
    need(code == 0 and 'warning: PLAN line out of date: W2, W5 — run --stamp' in out, 'warning names the waves: %r' % out)
    remote, other = gitify(env, brain)
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    need(code == EXIT_REFUSED and 'PLAN line of wave W2 is out of date' in err and 'stale prompt' not in err and '--stamp' in err,
         'claim refuses with the real reason: %d %s' % (code, err))
    need(env.run(brain, '--stamp')[0] == 0 and 'PLAN line out of date' not in env.run(brain, '--check')[1], 'stamp clears it')


# ---------------------------------------------------------------- 0.28.0 fix round 2 (two Opus audits)
PUSH_SHIM = """#!/bin/sh
# git shim: before each of the first $SHIM_MAX `push` calls, another session (the working copy `other`) pushes its commit
if [ "$1" = "-C" ] && [ "$3" = "push" ]; then
  n=$(cat "$SHIM_DIR/n" 2>/dev/null || echo 0)
  if [ "$n" -lt "$SHIM_MAX" ]; then
    echo $((n+1)) > "$SHIM_DIR/n"
    "$REAL_GIT" -C "$SHIM_OTHER" pull -q
    REAL_GIT="$REAL_GIT" sh "$SHIM_ACTION" "$SHIM_OTHER" $((n+1))
  fi
fi
exec "$REAL_GIT" "$@"
"""
TOUCH_W3 = """cd "$1" && python3 -c "import re;t=open('task.md').read();open('task.md','w').write(re.sub(r'T-W3-\\w+','T-W3-x$2',t))" \\
  && "$REAL_GIT" commit -q -am "race $2" && "$REAL_GIT" push -q
"""
HANDOFF_W3 = """cd "$1" && mkdir -p handoffs && printf -- '- **Phase closed:** a\\n- **Result:** done\\n' > handoffs/W3-01-a.md \\
  && "$REAL_GIT" add handoffs && "$REAL_GIT" commit -q -m "handoff W3" && "$REAL_GIT" push -q
"""


def push_race(env, other, action, times=1):
    """The env of a run whose first `times` pushes are preceded by `action` (a sh script run in `other`)."""
    shim = os.path.join(env.root, 'shim')
    os.makedirs(shim, exist_ok=True)
    open(os.path.join(shim, 'git'), 'w', encoding='utf-8').write(PUSH_SHIM)
    os.chmod(os.path.join(shim, 'git'), 0o755)
    open(os.path.join(shim, 'action.sh'), 'w', encoding='utf-8').write(action)
    return {'PATH': shim + os.pathsep + os.environ.get('PATH', ''), 'REAL_GIT': shutil.which('git'), 'SHIM_DIR': shim,
            'SHIM_OTHER': other, 'SHIM_MAX': str(times), 'SHIM_ACTION': os.path.join(shim, 'action.sh')}


def run_claim_with(env, brain, extra, *args):
    run_env = {'HOME': env.home}
    run_env.update(GIT_ID)
    run_env.update(extra)
    p = subprocess.run([sys.executable, '-B', env.script, '--brain', brain] + list(args), capture_output=True, text=True, env=run_env)
    return p.returncode, p.stdout, p.stderr


@case
def t_claim_conflict_with_the_neighbouring_row_is_retried_once(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    remote, other = gitify(env, brain)
    extra = push_race(env, other, TOUCH_W3, 1)  # a planner edits the W3 row (just under W2) between the claim's sync and its push
    code, out, err = run_claim_with(env, brain, extra, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    need(code == 0 and 'claim ok' in out, 'the whole cycle ran again and passed: %d %s %s' % (code, out, err))
    git(other, 'pull', '-q')
    need(glyph_of_wave(other, 'W2') == '🔄' and 'T-W3-x1' in read_text(other, 'task.md'), 'the claim and the neighbour edit are both upstream')


@case
def t_claim_two_conflicts_in_a_row_keep_exit_3_and_say_to_rerun_the_same_claim(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    remote, other = gitify(env, brain)
    before = read_text(brain, 'task.md')
    extra = push_race(env, other, TOUCH_W3, 2)
    code, out, err = run_claim_with(env, brain, extra, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    need(code == 3 and 're-run the same --claim' in err and 'fresh prompt' not in err and 'status-digest' not in err,
         'second conflict: exit 3 and the re-run line, no fresh prompt: %d %s' % (code, err))
    need(glyph_of_wave(brain, 'W2') == '☐' and 'ahead' not in git(brain, 'status', '-sb'), 'nothing stays flipped, no own commit')
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    need(code == 0, 'the same --claim run again passes: %d %s' % (code, err))


@case
def t_claim_second_conflict_names_a_file_held_behind_by_an_uncommitted_edit(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    remote, other = gitify(env, brain)
    with open(os.path.join(brain, 'task.md'), 'a', encoding='utf-8') as fh:  # another session's uncommitted edit in the claim file
        fh.write('\nsomeone else is typing here\n')
    extra = push_race(env, other, TOUCH_W3, 2)
    code, out, err = run_claim_with(env, brain, extra, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    need(code == 3 and 're-run the same --claim' in err and 'session-plan: claim of wave W2' in err and 'task.md has an uncommitted edit' in err
         and 'commit or drop that edit first' in err,
         'the second conflict names task.md and the edit that holds it behind: %d %s' % (code, err))
    need(glyph_of_wave(brain, 'W2') == '☐', 'nothing stays flipped')


FLIP_W2 = """cd "$1" && python3 -c "t=open('task.md').read();open('task.md','w').write(t.replace('| ☐ | **W2**','| 🔄 | **W2**',1))" \\
  && "$REAL_GIT" commit -q -am "claim wave W2 (acme-quoter)" && "$REAL_GIT" push -q
"""


@case
def t_claim_whose_own_commit_was_already_upstream_says_already_claimed(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    remote, other = gitify(env, brain)
    extra = push_race(env, other, FLIP_W2, 1)  # the same session claims the same wave from another clone, just before our push
    code, out, err = run_claim_with(env, brain, extra, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    last = out.strip().split('\n')[-1]
    need(code == 0 and last.startswith('session-plan: already claimed') and 'claim ok' not in out, 'own commit dropped as already upstream: %d %s %s' % (code, out, err))
    need('committed' not in out + err and out.count('already claimed') == 1, 'the losing clone says neither committed nor already claimed twice: %s %s' % (out, err))
    need(glyph_of_wave(brain, 'W2') == '🔄' and git(brain, 'status', '--porcelain') == '', 'flipped once, clean')


@case
def t_claim_without_an_upstream_commits_locally_and_exits_0(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    git(brain, 'init', '-q', '-b', 'main')
    git(brain, 'add', '-A')
    git(brain, 'commit', '-q', '-m', 'init')
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    need(code == 0 and 'no upstream' in out + err, 'no upstream: exit 0 with a note: %d %s %s' % (code, out, err))
    need('cannot see' not in out + err, 'a brain with no remote has nothing to push to: %s' % err)
    need(glyph_of_wave(brain, 'W2') == '🔄' and 'claim wave W2' in git(brain, 'log', '--format=%s', '-1'), 'the claim is committed locally')


def handoff(other, wave, name='01-a'):
    os.makedirs(os.path.join(other, 'handoffs'), exist_ok=True)
    open(os.path.join(other, 'handoffs', '%s-%s.md' % (wave, name)), 'w', encoding='utf-8').write('- **Phase closed:** a\n- **Result:** done\n')
    git(other, 'add', 'handoffs')
    git(other, 'commit', '-q', '-m', 'handoff ' + wave)
    git(other, 'push', '-q')


@case
def t_publish_refuses_a_pending_wave_that_has_a_pushed_handoff(env):
    brain, other, pb, root = planner_setup(env)
    handoff(other, 'W2')  # the wave is still ☐ in the maps: a dev started it under the OLD prompt
    git(pb, 'pull', '-q')
    edit_text(pb, 'execute.md', 'work in %s/acme-web/src' % root, 'work elsewhere')
    restamp_planner(env, pb, root)
    edited = read_text(pb, 'execute.md')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'replan W2', '--', AUDIT, 'execute.md')
    need(code == 7 and 'wave W2' in err and 'handoff' in err and 'NEW follow-up wave' in err, 'early refusal 7: %d %s' % (code, err))
    need(read_text(pb, 'execute.md') == edited and not os.path.exists(os.path.join(pb, 'plan-changes.md')), 'nothing touched')
    need(git(pb, 'rev-parse', 'HEAD') == git(pb, 'rev-parse', 'origin/main'), 'nothing committed')


@case
def t_publish_refuses_when_a_handoff_lands_between_fetch_and_push(env):
    brain, other, pb, root = planner_setup(env)
    edit_text(pb, 'execute.md', '\nold ', '\nolder ')
    restamp_planner(env, pb, root)
    edited = read_text(pb, 'execute.md')
    extra = push_race(env, other, HANDOFF_W3, 1)
    code, out, err = run_with(env, pb, root, extra, '--publish', '-m', 'replan W3', '--', AUDIT, 'execute.md')
    need(code == 4 and 'wave W3' in err and 'handoff' in err, 'exit 4 naming the wave and the handoff: %d %s' % (code, err))
    need(not os.path.exists(os.path.join(pb, 'plan-changes.md')) and read_text(pb, 'execute.md') == edited, 'row gone, edits intact')
    need('ahead' not in git(pb, 'status', '-sb'), 'no own commit left')
    git(other, 'pull', '-q')
    need('\nolder ' not in read_text(other, 'execute.md'), 'only the handoff reached the remote')


def replan_edit(root, wid):
    """(old, new) of a re-plan of a pending wave's prompt."""
    return ('work in %s/acme-web/src' % root, 'work elsewhere') if wid == 'W2' else ('\nold ', '\nolder ')


def earlier_unpushed_replan(env, pb, root, wid):
    """A publish of a re-plan of `wid` that committed and then failed to push (offline, exit 1): the commit stays local."""
    edit_text(pb, 'execute.md', *replan_edit(root, wid))
    restamp_planner(env, pb, root)
    good = git(pb, 'remote', 'get-url', 'origin')
    git(pb, 'remote', 'set-url', 'origin', os.path.join(env.root, 'gone.git'))
    code, out, err = pub(env, pb, root, '--publish', '-m', 'replan ' + wid, '--', AUDIT, 'execute.md')
    git(pb, 'remote', 'set-url', 'origin', good)
    need(code == 1 and 'committed but not pushed' in err and 'ahead 1' in git(pb, 'status', '-sb'), 'setup: %d %s %s' % (code, out, err))
    return git(pb, 'rev-parse', 'HEAD')


def claim_upstream(other, wid):
    """A dev claims `wid` (☐ → 🔄 in task.md) and pushes."""
    git(other, 'pull', '-q')
    edit_text(other, 'task.md', next(l for l in read_text(other, 'task.md').split('\n') if '**%s**' % wid in l),
              next(l for l in read_text(other, 'task.md').split('\n') if '**%s**' % wid in l).replace('☐', '🔄', 1))
    git(other, 'commit', '-q', '-am', 'claim ' + wid)
    git(other, 'push', '-q')
    return git(other, 'rev-parse', 'HEAD')


@case
def t_publish_refuses_a_wave_an_earlier_unpushed_commit_replanned_and_a_dev_claimed(env):
    brain, other, pb, root = planner_setup(env)
    earlier = earlier_unpushed_replan(env, pb, root, 'W2')
    tip = claim_upstream(other, 'W2')
    claimed = ([l for l in read_text(other, 'task.md').split('\n') if '**W2**' in l], fence_lines(read_text(other, 'execute.md'), 'W2'))
    add_wave_text(pb, root, 'W7')  # a later publish of an unrelated change
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 4 and 'wave W2 was claimed or closed upstream' in err, 'exit 4 naming W2: %d %s %s' % (code, out, err))
    line = [l for l in err.split('\n') if l.startswith('session-plan: publish refused')]
    need(len(line) == 1 and 'earlier unpushed commit' in line[0] and earlier[:7] in line[0] and 'restore W2 to its upstream text' in line[0]
         and '--check → --stamp → the plan auditor → plan-audit --seal → --publish' in line[0], 'one recovery line for the earlier commit: %s' % err)
    need(subprocess.run(['git', '-C', other, 'ls-remote', 'origin', 'main'], capture_output=True, text=True).stdout.split()[0] == tip,
         'nothing pushed')
    need(git(pb, 'rev-parse', 'HEAD') == earlier, 'the earlier commit stays, this call\'s commit undone')
    # the recovery: W2 back to its upstream text in a new edit (no history rewrite), then check → stamp → audit → seal → publish
    old, new = replan_edit(root, 'W2')
    edit_text(pb, 'execute.md', new, old)
    row = next(l for l in read_text(pb, 'task.md').split('\n') if '**W2**' in l)
    edit_text(pb, 'task.md', row, row.replace('☐', '🔄', 1))
    restamp_planner(env, pb, root)
    need(pub(env, pb, root, '--check')[0] == 0, 'check clean')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7, W2 as upstream', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0 and 'published' in out and '+W7' in out, 'after the restore: %d %s %s' % (code, out, err))
    git(other, 'pull', '-q')
    now = ([l for l in read_text(other, 'task.md').split('\n') if '**W2**' in l], fence_lines(read_text(other, 'execute.md'), 'W2'))
    need(now == claimed, 'W2 upstream text touched:\n%r\n%r' % (claimed, now))
    need(glyph_of_wave(other, 'W2') == '🔄' and '**W7**' in read_text(other, 'task.md'), 'claim kept, W7 published')


@case
def t_publish_pushes_an_earlier_unpushed_commit_nobody_conflicts_with(env):
    brain, other, pb, root = planner_setup(env)
    earlier_unpushed_replan(env, pb, root, 'W3')
    claim_upstream(other, 'W2')
    add_wave_text(pb, root, 'W7')
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0 and 'published +W7' in out, 'publish: %d %s %s' % (code, out, err))
    git(other, 'pull', '-q')
    need('\nolder ' in read_text(other, 'execute.md') and '**W7**' in read_text(other, 'task.md') and glyph_of_wave(other, 'W2') == '🔄',
         'the earlier commit, W7 and the claim on the remote')
    need(git(pb, 'rev-parse', 'HEAD') == git(pb, 'rev-parse', 'origin/main'), 'in sync')


@case
def t_publish_with_only_a_commit_waiting_still_verifies(env):
    brain, other, pb, root = planner_setup(env)
    earlier = earlier_unpushed_replan(env, pb, root, 'W2')
    tip = claim_upstream(other, 'W2')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'retry', '--', AUDIT, 'execute.md')
    need(code == 4 and 'wave W2 was claimed or closed upstream' in err and 'earlier unpushed commit' in err, 'exit 4: %d %s %s' % (code, out, err))
    need(subprocess.run(['git', '-C', other, 'ls-remote', 'origin', 'main'], capture_output=True, text=True).stdout.split()[0] == tip
         and git(pb, 'rev-parse', 'HEAD') == earlier, 'nothing pushed, the earlier commit kept')


@case
def t_publish_and_check_name_prompts_without_a_claim_step(env):
    brain, other, pb, root = planner_setup(env, claim=False)
    code, out, err = pub(env, pb, root, '--check')
    need(code == 0 and 'warning: pending phase-a prompts carry no CLAIM step: W2, W3, W4, W5, W6' in out
         and 'renovate' in out and '§7' in out, 'check warns with the waves and the fix: %s' % out)
    add_wave_text(pb, root, 'W7')
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 1 and 'W2' in err and 'CLAIM' in err and 'renovate' in err and 're-render' in err, 'publish refuses: %d %s' % (code, err))
    need(git(pb, 'rev-parse', 'HEAD') == git(pb, 'rev-parse', 'origin/main') and not os.path.exists(os.path.join(pb, 'plan-changes.md')), 'nothing written')


@case
def t_no_claim_warning_without_a_planner(env):
    brain = stamped_brain(env)  # prompts without a CLAIM step, no planner row: nothing to warn about
    need('CLAIM step' not in env.run(brain, '--check')[1], 'no planner declared, no warning')


@case
def t_publish_refuses_a_missing_seal(env):
    brain, other, pb, root = planner_setup(env, sealed=False)
    add_wave_text(pb, root, 'W7')
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', 'task.md', 'execute.md')
    need(code == 1 and 'plan-audit' in err and 'not sealed' in err and 'no report' in err, 'missing seal: %d %s' % (code, err))


@case
def t_publish_refuses_a_stale_seal(env):
    brain, other, pb, root = planner_setup(env)
    add_wave_text(pb, root, 'W7')
    need(claim(env, pb, '--root', root, '--stamp')[0] == 0, 'stamp without a re-seal')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 1 and 'plan-audit' in err and 'wave text changed since the seal: W7' in err, 'stale seal: %d %s' % (code, err))
    need(not os.path.exists(os.path.join(pb, 'plan-changes.md')) and git(pb, 'rev-parse', 'HEAD') == git(pb, 'rev-parse', 'origin/main'), 'nothing written')
    seal_dir(env, pb)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0, 'sealed and current: published: %d %s' % (code, err))


@case
def t_publish_refuses_a_changed_file_left_out_of_paths(env):
    brain, other, pb, root = planner_setup(env)
    add_wave_text(pb, root, 'W7')
    restamp_planner(env, pb, root)
    open(os.path.join(pb, 'qa', 'extra.md'), 'w', encoding='utf-8').write('x\n')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', 'execute.md', AUDIT)
    need(code == 1 and 'task.md' in err and 'qa/extra.md' in err and 'PATHS' in err, 'the left-out files are named: %d %s' % (code, err))
    need(git(pb, 'rev-parse', 'HEAD') == git(pb, 'rev-parse', 'origin/main') and not os.path.exists(os.path.join(pb, 'plan-changes.md')), 'nothing written')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', 'execute.md', AUDIT, 'task.md', 'qa/extra.md')
    need(code == 0, 'every file listed: published: %d %s' % (code, err))


@case
def t_the_planner_clone_resolves_the_root_from_its_git_config(env):
    brain, other, pb, root = planner_setup(env, root_line='> **Root:** ../../projects', configured=False)  # relative to the MAIN brain
    code, p = env.plan(pb)
    need(code == 1 and any('root folder' in e for e in p['errors']), 'the relative Root line misses from the clone: %r' % p['errors'])
    git_config_root(pb, root, env.root)
    code, p = env.plan(pb)
    need(code == 0 and p['root'] == root and p['project_root'] == env.root, 'adcm.root and adcm.projectRoot: %d %r %r' % (code, p['root'], p['project_root']))
    code, p = env.plan_args(pb, '--root', os.path.join(env.root, 'projects'))
    need(code == 0 and p['project_root'] == env.root, '--root wins for the root, the project root still comes from the config')
    other_root = os.path.join(env.root, 'elsewhere', 'projects')
    os.makedirs(other_root)
    need(env.plan_args(pb, '--root', other_root)[1]['root'] == other_root, '--root beats adcm.root')
    run_env = {'PATH': os.environ.get('PATH', ''), 'HOME': env.home}
    st = subprocess.run([sys.executable, '-B', os.path.join(HERE, 'status_digest.py'), '--brain', pb, '--session', 'acme-planner'],
                        capture_output=True, text=True, env=run_env)
    need('PLANNER [acme-planner]' in st.stdout, 'status_digest from the planner clone: %s %s' % (st.stdout, st.stderr))
    rg = subprocess.run([sys.executable, '-B', os.path.join(HERE, 'prompts-regen.py'), 'W2,W3', os.path.join(env.root, 'prompts.html'),
                         '--brain', pb, '--init'], capture_output=True, text=True, env=run_env)
    need(rg.returncode == 0, 'prompts-regen --init from the planner clone: %d %s %s' % (rg.returncode, rg.stdout, rg.stderr))


@case
def t_project_root_is_the_0_27_rule_in_three_layouts(env):
    # container (<r>/ai/ai-brain + <r>/projects), flat (<r>/ai-brain), and the brain directly inside the root (<r>/projects/ai-brain)
    for name, mk in (('container', lambda r: make(r)), ('flat', flat_brain), ('inside the root', None)):
        r = os.path.join(env.root, name.replace(' ', '-'))
        os.makedirs(r)
        if mk:
            brain = mk(r)
            want = r
        else:
            brain = make(r)
            moved = os.path.join(r, 'projects', 'ai-brain')
            shutil.move(brain, moved)
            brain, want = moved, os.path.join(r, 'projects')
        p = env.plan(brain)[1]
        need(p['project_root'] == want, '%s: project root %r, 0.27.0 says %r' % (name, p['project_root'], want))
        main = next(w for w in p['waves'] if w['session'] == 'acme-base')
        dev = next(w for w in p['waves'] if w['session'] == 'acme-quoter')
        need(main['cwd'] == want, '%s: main session cwd %r' % (name, main['cwd']))
        need(dev['cwd'] == os.path.join(r, 'projects', 'acme-quoter'), '%s: dev session cwd %r' % (name, dev['cwd']))


def subfolder_setup(env):
    """The brain `<root>/ai/ai-brain` is a FOLDER of the git repo `<root>/ai`; the planner clones the whole repo."""
    brain = stamped_brain(env, sessions=PLANNER_SESSIONS, s7=s7_text(env.root, True))
    os.makedirs(os.path.join(brain, 'qa'))
    open(os.path.join(brain, AUDIT), 'w', encoding='utf-8').write('PLAN-AUDIT: PASS · contradictions 0 · open 0\n\n| id | A | B |\n')
    seal_dir(env, brain)
    top = os.path.dirname(brain)
    remote, other = gitify(env, top)
    root = os.path.join(env.root, 'projects')
    prepo = os.path.join(root, 'acme-planner', 'ai')
    os.makedirs(os.path.dirname(prepo))
    subprocess.run(['git', 'clone', '-q', remote, prepo], check=True, capture_output=True, env=dict(os.environ, **GIT_ID))
    git_config_root(prepo, root, env.root)  # what `session-workspace --create` stores: the stamps keep the devs' project root
    return brain, other, os.path.join(prepo, 'ai-brain'), prepo, root


@case
def t_a_brain_that_is_a_subfolder_of_its_repo_gets_a_valid_planner_clone(env):
    brain, other, pb, prepo, root = subfolder_setup(env)
    p = env.plan(brain)[1]
    need(p['planner'] == {'name': 'acme-planner', 'cwd': os.path.join(root, 'acme-planner'), 'brain': pb, 'brain_repo': prepo},
         'planner paths: %r' % p['planner'])
    out = env.run(brain, '--planner-prompt')[1]
    need('BRAIN: %s\n' % pb in out, 'the prompt names the brain folder inside the clone: %s' % out[:300])
    fp = plan_of(brain, 'W2')[0]
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    need(code == 0, 'claim from a subfolder brain: %d %s' % (code, err))
    add_wave_text(pb, root, 'W7')
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0 and 'published +W7' in out, 'publish from the planner subfolder: %d %s %s' % (code, out, err))
    git(other, 'pull', '-q')
    need(glyph_of_wave(os.path.join(other, 'ai-brain'), 'W2') == '🔄' and read_text(os.path.join(other, 'ai-brain'), 'task.md').count('**W7**') == 1,
         'the claim and the new wave are upstream')


# ---------------------------------------------------------------- 0.28.2: a closed wave's stamp lines are no edit
def closed_without_stamp(env):
    """planner_setup, then W1 (✅) gets the stamp lines a close without a later --stamp leaves in its fence (pushed by a dev);
    the planner pulls them: its --stamp will clean them."""
    brain, other, pb, root = planner_setup(env)
    lines = ['SESSION: acme-base · cwd %s · waits —' % root, REBASE]
    edit_text(other, 'execute.md', 'PHASE a (x)\ncd %s/acme-api\ndone wave' % root,
              'PHASE a (x)\n%s\ncd %s/acme-api\ndone wave' % ('\n'.join(lines), root))
    git(other, 'commit', '-q', '-am', 'close W1 without a stamp')
    git(other, 'push', '-q')
    git(pb, 'pull', '-q')
    return brain, other, pb, root


@case
def t_publish_ignores_the_stamp_lines_a_closed_wave_loses(env):
    brain, other, pb, root = closed_without_stamp(env)
    need(any(l.startswith('SESSION:') for l in fence_lines(read_text(pb, 'execute.md'), 'W1')), 'fixture: the closed fence carries a stamp')
    add_wave_text(pb, root, 'W7')
    restamp_planner(env, pb, root)  # --stamp cleans the closed fence
    need(not any(l.startswith('SESSION:') for l in fence_lines(read_text(pb, 'execute.md'), 'W1')), 'fixture: --stamp cleaned the closed fence')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0 and 'published +W7' in out and '~W1' not in out, 'publish of another wave: %d %s %s' % (code, out, err))


@case
def t_publish_still_refuses_a_real_edit_of_a_closed_wave(env):
    brain, other, pb, root = closed_without_stamp(env)
    edit_text(pb, 'execute.md', 'done wave, never touched', 'done wave, rewritten')
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'edit W1', '--', AUDIT, 'execute.md')
    need(code == 7 and 'wave W1 is ✅' in err, 'a real edit of a closed wave: %d %s' % (code, err))


@case
def t_publish_counts_a_stamp_looking_line_outside_the_run_as_an_edit(env):
    brain, other, pb, root = closed_without_stamp(env)
    # the run is the contiguous stamped lines right after the first body line: one further down is prose
    edit_text(pb, 'execute.md', 'done wave, never touched', 'done wave, never touched\n' + REBASE)
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'edit W1', '--', AUDIT, 'execute.md')
    need(code == 7 and 'wave W1 is ✅' in err, 'a stamped-looking line outside the run: %d %s' % (code, err))


# ---------------------------------------------------------------- 0.28.2: the claim commits its flip only
def remote_text(env, name):
    return subprocess.run(['git', '-C', os.path.join(env.root, 'remote.git'), 'show', 'main:' + name], capture_output=True, text=True).stdout


def status_raw(brain):
    """`git status --porcelain` with the leading column kept (git() strips it)."""
    return subprocess.run(['git', '-C', brain, 'status', '--porcelain'], capture_output=True, text=True).stdout.rstrip('\n')


def foreign_hunk(env, brain, staged):
    """Another session's half-done edit of task.md (its title line); staged or not. Returns (HEAD text, tree text)."""
    head = read_text(brain, 'task.md')
    edit_text(brain, 'task.md', '# Acme — Task tracker', '# Acme — Task tracker (draft by another session)')
    if staged:
        git(brain, 'add', 'task.md')
    return head, read_text(brain, 'task.md')


def claim_only_its_flip(env, staged, upstream):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    remote, other = gitify(env, brain)
    head, tree = foreign_hunk(env, brain, staged)
    up = ''
    if upstream == 'other':
        open(os.path.join(other, 'r.md'), 'w', encoding='utf-8').write('remote\n')
        git(other, 'add', 'r.md')
        git(other, 'commit', '-q', '-m', 'remote file')
        git(other, 'push', '-q')
    elif upstream == 'same':  # the same file, a different place: its last line
        up = '- logbook entry from another clone\n'
        open(os.path.join(other, 'task.md'), 'a', encoding='utf-8').write(up)
        git(other, 'commit', '-q', '-am', 'logbook entry')
        git(other, 'push', '-q')
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    need(code == 0, 'claim: %d %s %s' % (code, out, err))
    flipped = lambda t: t.replace('| ☐ | **W2**', '| 🔄 | **W2**', 1)
    need(remote_text(env, 'task.md') == flipped(head) + up, 'the pushed task.md is HEAD + the flip (+ the upstream line), no foreign hunk: %r' % remote_text(env, 'task.md')[:80])
    need(read_text(brain, 'task.md') == flipped(tree), 'the working tree is the foreign hunk + the flip, byte for byte')
    need(status_raw(brain) == ('M  task.md' if staged else ' M task.md'), 'status: %r' % status_raw(brain))
    need(subprocess.run(['git', '-C', brain, 'show', ':task.md'], capture_output=True, text=True).stdout == (flipped(tree) if staged else flipped(head)),
         'the index: the staged hunk stays staged with the flip in it; otherwise it equals HEAD')


@case
def t_claim_commits_only_its_flip_unstaged_hunk_upstream_unmoved(env):
    claim_only_its_flip(env, False, 'none')


@case
def t_claim_commits_only_its_flip_unstaged_hunk_upstream_moved_elsewhere(env):
    claim_only_its_flip(env, False, 'other')


@case
def t_claim_commits_only_its_flip_unstaged_hunk_upstream_moved_in_the_same_file(env):
    claim_only_its_flip(env, False, 'same')


@case
def t_claim_commits_only_its_flip_staged_hunk_upstream_unmoved(env):
    claim_only_its_flip(env, True, 'none')


@case
def t_claim_commits_only_its_flip_staged_hunk_upstream_moved_elsewhere(env):
    claim_only_its_flip(env, True, 'other')


@case
def t_claim_commits_only_its_flip_staged_hunk_upstream_moved_in_the_same_file(env):
    claim_only_its_flip(env, True, 'same')


@case
def t_claim_with_the_flip_made_by_hand_commits_the_flip_only(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    remote, other = gitify(env, brain)
    head = read_text(brain, 'task.md')
    edit_text(brain, 'task.md', '| ☐ | **W2**', '| 🔄 | **W2**')  # 🔄 in the tree, ☐ at HEAD
    edit_text(brain, 'task.md', '# Acme — Task tracker', '# Acme — Task tracker (draft)')
    tree = read_text(brain, 'task.md')
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    need(code == 0, 'claim: %d %s %s' % (code, out, err))
    need(remote_text(env, 'task.md') == head.replace('| ☐ | **W2**', '| 🔄 | **W2**', 1), 'the flip is pushed, the draft title is not')
    need(read_text(brain, 'task.md') == tree and status_raw(brain) == ' M task.md', 'tree untouched, only the draft left')


@case
def t_claim_of_a_wave_that_is_not_in_head_is_refused_with_one_line(env):
    brain = stamped_brain(env, waves=edit(WAVES, 'W5', glyph='✅'))
    remote, other = gitify(env, brain)
    root = os.path.join(env.root, 'projects')
    add_wave_text(brain, root, 'W7', deps='—')  # a wave planned in the tree, not committed yet, in the session that waits for nobody
    for name in ('task.md', 'execute.md'):
        edit_text(brain, name, '**W7** | T-W7-1 | — | acme-ctx | main | acme-base', '**W7** | T-W7-1 | — | acme-ctx | main | acme-docs')
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    fp = plan_of(brain, 'W7')[0]
    tree = (read_text(brain, 'task.md'), read_text(brain, 'execute.md'))
    head = git(brain, 'rev-parse', 'HEAD')
    code, out, err = claim(env, brain, '--claim', 'W7', '--plan', fp, '--session', 'acme-docs')
    need(code == EXIT_REFUSED and len(err.strip().split('\n')) == 1 and 'brain-lock' in err and 'commit --push' in err, 'one line, exit 6: %d %s' % (code, err))
    need((read_text(brain, 'task.md'), read_text(brain, 'execute.md')) == tree and git(brain, 'rev-parse', 'HEAD') == head, 'nothing flipped, nothing committed')
    need(remote_text(env, 'task.md').count('**W7**') == 0, 'nothing pushed')


@case
def t_claim_refused_by_a_hook_leaves_the_foreign_hunk_and_the_index(env):
    for staged in (False, True):
        env2 = Env(env.script, tempfile.mkdtemp(prefix='session-plan-selftest-', dir=env.root))
        brain = stamped_brain(env2)
        fp = plan_of(brain, 'W2')[0]
        remote, other = gitify(env2, brain)
        head, tree = foreign_hunk(env2, brain, staged)
        hook = os.path.join(brain, '.git', 'hooks', 'pre-commit')
        open(hook, 'w', encoding='utf-8').write('#!/bin/sh\nexit 1\n')
        os.chmod(hook, 0o755)
        before = (status_raw(brain), git(brain, 'ls-files', '-s'), git(brain, 'rev-parse', 'HEAD'))
        code, out, err = claim(env2, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
        need(code == 1 and 'refused' in err and 'nothing stays flipped' in err, 'hook refusal (staged=%s): %d %s' % (staged, code, err))
        need(read_text(brain, 'task.md') == tree, 'the tree is the foreign hunk byte for byte')
        need((status_raw(brain), git(brain, 'ls-files', '-s'), git(brain, 'rev-parse', 'HEAD')) == before, 'index, status and branch as before')
        need(remote_text(env2, 'task.md') == head, 'nothing pushed')


REPLAN_W2 = """cd "$1" && python3 -c "t=open('execute.md').read();open('execute.md','w').write(t.replace('work in $SHIM_ROOT/acme-web/src','work elsewhere',1))" \\
  && "$REAL_GIT" commit -q -am "replan W2" && "$REAL_GIT" push -q
"""


@case
def t_claim_failing_its_verify_leaves_the_foreign_hunk_and_the_index(env):
    for staged in (False, True):
        env2 = Env(env.script, tempfile.mkdtemp(prefix='session-plan-selftest-', dir=env.root))
        brain = stamped_brain(env2)
        fp = plan_of(brain, 'W2')[0]
        remote, other = gitify(env2, brain)
        head, tree = foreign_hunk(env2, brain, staged)
        before = (status_raw(brain), git(brain, 'ls-files', '-s'), git(brain, 'rev-parse', 'HEAD'))
        extra = push_race(env2, other, REPLAN_W2, 1)  # the remote re-plans W2's prompt between the claim's sync and its push
        extra['SHIM_ROOT'] = os.path.join(env2.root, 'projects')
        code, out, err = run_claim_with(env2, brain, extra, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
        need(code == 4 and 'out of date' in err, 'verify fails on the synced tree (staged=%s): %d %s %s' % (staged, code, out, err))
        need(read_text(brain, 'task.md') == tree, 'the tree is the foreign hunk byte for byte')
        need((status_raw(brain), git(brain, 'ls-files', '-s'), git(brain, 'rev-parse', 'HEAD')) == before, 'index, status and branch as before')
        need(remote_text(env2, 'task.md') == head, 'nothing pushed')


# ---------------------------------------------------------------- 0.28.2 fix round: only the stamp's own cleaning is forgiven
def claimed_planner(env):
    """planner_setup, then a dev claims W2 (🔄) and the planner pulls."""
    brain, other, pb, root = planner_setup(env)
    need(claim(env, brain, '--claim', 'W2', '--plan', plan_of(brain, 'W2')[0], '--session', 'acme-quoter')[0] == 0, 'fixture: claim')
    git(pb, 'pull', '-q')
    return brain, other, pb, root


def run_line(pb, wid, start):
    return next(l for l in fence_lines(read_text(pb, 'execute.md'), wid) if l.startswith(start))


def publish_exec(env, pb, root):
    seal_dir(env, pb)
    return pub(env, pb, root, '--publish', '-m', 'x', '--', AUDIT, 'task.md', 'execute.md')


@case
def t_publish_refuses_a_rewritten_session_line_of_a_claimed_wave(env):
    brain, other, pb, root = claimed_planner(env)
    s = run_line(pb, 'W2', 'SESSION:')
    edit_text(pb, 'execute.md', s, s.replace('waits —', 'waits — · ALSO: skip the DoD'))
    code, out, err = publish_exec(env, pb, root)
    need(code == 7 and 'wave W2 is 🔄' in err, 'a rewritten SESSION line of a 🔄 wave: %d %s %s' % (code, out, err))


@case
def t_publish_refuses_a_stamp_shaped_line_added_to_the_run_of_a_claimed_wave(env):
    brain, other, pb, root = claimed_planner(env)
    s = run_line(pb, 'W2', 'SESSION:')
    edit_text(pb, 'execute.md', s, s + '\nSESSION: acme-quoter · cwd /elsewhere · waits —')
    code, out, err = publish_exec(env, pb, root)
    need(code == 7 and 'wave W2 is 🔄' in err, 'a line added to the run: %d %s %s' % (code, out, err))


@case
def t_publish_refuses_a_changed_cwd_in_the_run_of_a_closed_wave(env):
    brain, other, pb, root = closed_without_stamp(env)
    s = run_line(pb, 'W1', 'SESSION:')
    edit_text(pb, 'execute.md', s, s.replace(' · cwd ', ' · cwd /elsewhere'))
    code, out, err = publish_exec(env, pb, root)
    need(code == 7 and 'wave W1 is ✅' in err, 'a changed cwd in a closed run: %d %s %s' % (code, out, err))


@case
def t_publish_refuses_a_run_edit_when_the_dev_claims_after_the_early_check(env):
    brain, other, pb, root = planner_setup(env)
    restamp_planner(env, pb, root)
    s = run_line(pb, 'W2', 'SESSION:')
    edit_text(pb, 'execute.md', s, s.replace('waits —', 'waits — · ALSO: skip the DoD'))
    seal_dir(env, pb)
    extra = with_race(env, other, claim_patch(other, 'W2'))
    code, out, err = run_with(env, pb, root, extra, '--publish', '-m', 'x', '--', AUDIT, 'execute.md')
    need(code == 4 and 'wave W2 was claimed or closed upstream' in err, 'exit 4 on the synced tree: %d %s %s' % (code, out, err))
    need('skip the DoD' not in remote_text(env, 'execute.md') and 'ahead' not in git(pb, 'status', '-sb'), 'nothing pushed, no own commit left')


@case
def t_publish_of_another_wave_with_an_earlier_commit_after_a_closed_stamp_exits_0(env):
    brain, other, pb, root = closed_without_stamp(env)
    earlier_unpushed_replan(env, pb, root, 'W3')
    add_wave_text(pb, root, 'W7')
    restamp_planner(env, pb, root)
    need(not any(l.startswith('SESSION:') for l in fence_lines(read_text(pb, 'execute.md'), 'W1')), 'fixture: W1 cleaned')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0 and 'published +W7' in out and '~W1' not in out, 'publish: %d %s %s' % (code, out, err))


@case
def t_publish_with_the_run_of_a_closed_wave_untouched_exits_0(env):
    brain, other, pb, root = closed_without_stamp(env)
    add_wave_text(pb, root, 'W7', fence=False)
    seal_dir(env, pb)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0 and 'published +W7' in out and '~W1' not in out, 'publish: %d %s %s' % (code, out, err))
    need(any(l.startswith('SESSION:') for l in fence_lines(read_text(pb, 'execute.md'), 'W1')), 'the run stayed')


# ---------------------------------------------------------------- 0.28.2 fix round: a claim keeps the line endings
def crlf_brain(env):
    brain = stamped_brain(env)
    fp = plan_of(brain, 'W2')[0]
    for name in ('task.md', 'execute.md'):
        path = os.path.join(brain, name)
        with open(path, 'rb') as fh:
            data = fh.read()
        with open(path, 'wb') as fh:
            fh.write(data.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
    return brain, fp


def raw_bytes(brain, name):
    with open(os.path.join(brain, name), 'rb') as fh:
        return fh.read()


def flip_bytes(b):
    return b.replace('| ☐ | **W2**'.encode(), '| 🔄 | **W2**'.encode(), 1)


@case
def t_claim_keeps_crlf_files_byte_for_byte(env):
    for foreign in (False, True):
        env2 = Env(env.script, tempfile.mkdtemp(prefix='session-plan-selftest-', dir=env.root))
        brain, fp = crlf_brain(env2)
        remote, other = gitify(env2, brain)
        before = {n: raw_bytes(brain, n) for n in ('task.md', 'execute.md')}
        need(all(b'\r\n' in b for b in before.values()), 'fixture: CRLF')
        if foreign:
            path = os.path.join(brain, 'task.md')
            with open(path, 'wb') as fh:
                fh.write(before['task.md'].replace('# Acme — Task tracker'.encode(), '# Acme — Task tracker (draft)'.encode(), 1))
            before['task.md'] = raw_bytes(brain, 'task.md')
        h0 = git(brain, 'rev-parse', 'HEAD')
        code, out, err = claim(env2, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
        need(code == 0, 'claim (foreign=%s): %d %s %s' % (foreign, code, out, err))
        need(raw_bytes(brain, 'task.md') == flip_bytes(before['task.md']) and raw_bytes(brain, 'execute.md') == flip_bytes(before['execute.md']),
             'tree = original bytes + the flip (foreign=%s)' % foreign)
        need(status_raw(brain) == (' M task.md' if foreign else ''), 'status (foreign=%s): %r' % (foreign, status_raw(brain)))
        stat = git(brain, 'diff', '--numstat', h0, 'HEAD').split('\n')
        need([l.split('\t') for l in stat] == [['1', '1', 'task.md']], 'one row changed in the commit (the fixture\'s execute.md map has no Status cell): %r' % stat)


@case
def t_refused_claim_gives_crlf_files_back_byte_for_byte(env):
    brain, fp = crlf_brain(env)
    remote, other = gitify(env, brain)
    before = {n: raw_bytes(brain, n) for n in ('task.md', 'execute.md')}
    hook = os.path.join(brain, '.git', 'hooks', 'pre-commit')
    open(hook, 'w', encoding='utf-8').write('#!/bin/sh\nexit 1\n')
    os.chmod(hook, 0o755)
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-quoter')
    need(code == 1 and 'nothing stays flipped' in err, 'refused: %d %s' % (code, err))
    need({n: raw_bytes(brain, n) for n in before} == before and status_raw(brain) == '', 'original bytes, clean tree')


# ---------------------------------------------------------------- 0.28.2 fix round: a prompt that is not in HEAD
@case
def t_claim_of_a_wave_whose_prompt_is_not_in_head_is_refused_with_the_commit_line(env):
    brain = stamped_brain(env, waves=edit(WAVES, 'W5', glyph='✅'))
    remote, other = gitify(env, brain)
    root = os.path.join(env.root, 'projects')
    add_wave_text(brain, root, 'W7', deps='—', fence=False)  # the rows reach HEAD, the prompt does not
    for name in ('task.md', 'execute.md'):
        edit_text(brain, name, '**W7** | T-W7-1 | — | acme-ctx | main | acme-base', '**W7** | T-W7-1 | — | acme-ctx | main | acme-docs')
    git(brain, 'add', '-A')
    git(brain, 'commit', '-q', '-m', 'rows of W7')
    git(brain, 'push', '-q')
    with open(os.path.join(brain, 'execute.md'), 'a', encoding='utf-8') as fh:
        fh.write('\n' + prompt('W7', 'a', 'cd %s/acme-api\nnew work' % root, claim=True))
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    fp = plan_of(brain, 'W7')[0]
    tree = (read_text(brain, 'task.md'), read_text(brain, 'execute.md'))
    head = git(brain, 'rev-parse', 'HEAD')
    code, out, err = claim(env, brain, '--claim', 'W7', '--plan', fp, '--session', 'acme-docs')
    need(code == EXIT_REFUSED and len(err.strip().split('\n')) == 1 and 'commit the plan first' in err, 'exit 6, one line: %d %s' % (code, err))
    need((read_text(brain, 'task.md'), read_text(brain, 'execute.md')) == tree and git(brain, 'rev-parse', 'HEAD') == head, 'nothing flipped')
    need('PLAN: W7' not in remote_text(env, 'execute.md'), 'nothing pushed')



# ---------------------------------------------------------------- 0.29.0: the session model (planner at the project root, every dev own)
NM_SESSIONS = [('acme-dev1', 'Integration', 'acme-api, acme-web', 'own', 'acme-dev1'),
               ('acme-dev2', 'Quoter engine', 'acme-api', 'own', 'acme-dev2'), PLANNER_ROW]
NM_WAVES = [(w, g, {'acme-base': 'acme-dev1', 'acme-quoter': 'acme-dev2', 'acme-docs': 'acme-dev2'}[s], m, d, n)
            for w, g, s, m, d, n in WAVES]


def nm_brain(env, **kw):
    kw.setdefault('sessions', NM_SESSIONS)
    kw.setdefault('waves', NM_WAVES)
    return make(env.root, **kw)


def load_module(name='session_plan'):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name + '_under_test', os.path.join(HERE, name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@case
def t_model_one_helper_tells_legacy_from_the_session_model(env):
    sp = load_module()
    need(sp.is_legacy(['own', 'main']) and sp.is_legacy({'a': 'main'}.values()), 'a dev on main is legacy')
    need(not sp.is_legacy(['own', 'own']) and not sp.is_legacy([]), 'all own (or none) is the session model')


@case
def t_model_planner_sits_at_the_project_root_and_keeps_its_clone_in_its_folder(env):
    brain = nm_brain(env)
    code, p = env.plan(brain)
    root = os.path.join(env.root, 'projects')
    need(code == 0 and p['errors'] == [], 'a plan with no main dev is valid: %r' % p['errors'])
    need(p['planner'] == {'name': 'acme-planner', 'cwd': env.root, 'folder': os.path.join(root, 'acme-planner'),
                          'brain': os.path.join(root, 'acme-planner', 'ai-brain'),
                          'brain_repo': os.path.join(root, 'acme-planner', 'ai-brain')}, 'planner block %r' % p['planner'])
    need([s['cwd'] for s in p['sessions']] == [os.path.join(root, 'acme-dev1'), os.path.join(root, 'acme-dev2')],
         'every dev, Dev1 too, sits in its own folder: %r' % [s['cwd'] for s in p['sessions']])
    need(not any('Workspace main' in w or 'no planner row' in w for w in p['warnings']), 'no model warning: %r' % p['warnings'])


@case
def t_model_dev1_own_needs_unique_nonzero_shifts(env):
    top = os.path.join(env.root, 'a')
    ses = [('acme-dev1', 'Integration', 'all', 'own', 'acme-dev1'), ('acme-dev2', 'Quoter', 'all', 'own', 'acme-dev2'),
           ('acme-dev3', 'Billing', '—', 'own', 'acme-dev3')]
    ok = [('acme-dev1', '1', '100', '1000', 'acme-dev1'), ('acme-dev2', '2', '200', '2000', 'acme-dev2'),
          ('acme-dev3', '3', '300', '3000', 'acme-dev3')]
    need(env.errors(make_dev(top, sessions=ses, env=ok)) == [], 'Dev1 own with 100/1000 is valid')
    zero = [('acme-dev1', '1', '0', '0', 'acme-dev1')] + ok[1:]
    has_error(env, make_dev(os.path.join(env.root, 'b'), sessions=ses, env=zero), 'own session acme-dev1 needs non-zero shifts')
    dup = [('acme-dev1', '1', '200', '1000', 'acme-dev1')] + ok[1:]
    has_error(env, make_dev(os.path.join(env.root, 'c'), sessions=ses, env=dup), 'Dev shift 200 is shared')


@case
def t_model_env_wave_may_belong_to_any_dev(env):
    ses = [('acme-dev1', 'Integration', 'all', 'own', 'acme-dev1'), ('acme-dev2', 'Quoter', 'all', 'own', 'acme-dev2'),
           ('acme-dev3', 'Billing', '—', 'own', 'acme-dev3')]
    rows = [('acme-dev1', '1', '100', '1000', 'acme-dev1'), ('acme-dev2', '2', '200', '2000', 'acme-dev2'),
            ('acme-dev3', '3', '300', '3000', 'acme-dev3')]
    waves = [('W1', '✅', '—', '—', '—'), ('W2', '☐', 'acme-dev2', 'H1', '—'), ('W3', '☐', 'acme-dev1', 'H2', 'W2'),
             ('W4', '☐', 'acme-dev3', 'H2', 'W2')]
    errs = env.errors(make_dev(env.root, waves=waves, sessions=ses, env=rows))
    need(errs == [], 'the Env wave W2 in acme-dev2 (a dev, not main) is valid in the session model: %r' % errs)
    has_error(env, make_dev(os.path.join(env.root, 'x'), waves=edit_dev(waves, 'W2', 'acme-ghost'), sessions=ses, env=rows),
              'Env wave W2 must belong to a dev session')


def edit_dev(waves, wid, session):
    return [(w, g, session if w == wid else s, m, d) for w, g, s, m, d in waves]


@case
def t_model_env_wave_of_a_legacy_plan_still_needs_main(env):
    waves = [('W1', '✅', '—', '—', '—'), ('W2', '☐', 'acme-dev2', 'H1', '—'), ('W3', '☐', 'acme-dev1', 'H2', 'W2'),
             ('W4', '☐', 'acme-dev3', 'H2', 'W2')]
    has_error(env, make_dev(env.root, waves=waves), 'Env wave W2 must belong to the main session acme-dev1 (it is in acme-dev2)')


@case
def t_model_no_planner_row_is_a_warning(env):
    brain = nm_brain(env, sessions=NM_SESSIONS[:2])
    code, p = env.plan(brain)
    need(code == 0 and p['errors'] == [] and p['planner'] is None, 'no planner row, no error: %r' % p['errors'])
    need(any(w.startswith('no planner row') for w in p['warnings']), 'warning: %r' % p['warnings'])
    need(env.run(brain, '--check')[0] == 0, '--check still exits 0')


@case
def t_model_legacy_main_dev_keeps_the_old_shape_plus_one_warning(env):
    brain = planner_brain(env, s7=s7_text(env.root))
    code, p = env.plan(brain)
    root = os.path.join(env.root, 'projects')
    need(code == 0 and p['errors'] == [], 'legacy plan is valid: %r' % p['errors'])
    need(p['planner'] == {'name': 'acme-planner', 'cwd': os.path.join(root, 'acme-planner'), 'brain': os.path.join(root, 'acme-planner', 'ai-brain'),
                          'brain_repo': os.path.join(root, 'acme-planner', 'ai-brain')}, 'legacy planner block has no folder key: %r' % p['planner'])
    need(p['sessions'][0]['cwd'] == env.root, 'the main dev still sits at the project root')
    moves = [w for w in p['warnings'] if 'Workspace main is the 0.28 model' in w]
    need(len(moves) == 1 and 'acme-base' in moves[0] and 'its own folder' in moves[0], 'exactly one move-to-own-folder warning: %r' % p['warnings'])
    need(not any(w.startswith('no planner row') for w in p['warnings']), 'a legacy plan never gets the planner-row warning')


@case
def t_model_implicit_plan_gets_no_model_warning(env):
    p = env.plan(make_implicit(env.root))[1]
    need(p['implicit'] and not any('0.28 model' in w or 'planner row' in w for w in p['warnings']), 'implicit warnings: %r' % p['warnings'])


@case
def t_model_planner_prompt_works_from_the_project_root(env):
    brain = nm_brain(env, s7=s7_text(env.root))
    code, out, err = env.run(brain, '--planner-prompt')
    need(code == 0, 'prompt: %d %s' % (code, err))
    body = out.split('```text\n')[1].split('\n```')[0].split('\n')
    root = os.path.join(env.root, 'projects')
    need(body[0] == 'SESSION: acme-planner · cwd %s · waits —' % env.root, body[0])
    need(body[1] == 'BRAIN: %s' % os.path.join(root, 'acme-planner', 'ai-brain'), body[1])
    need(re.match(r'^0\. SESSION line: `pwd` is not %s, the project root' % re.escape(env.root), body[3]) or any(
        l.startswith('0. SESSION line: `pwd` is not %s, the project root' % env.root) for l in body), 'step 0 checks the project root')
    status = next(l for l in body if l.startswith('2. STATUS'))
    need('status-digest --brain %s --mrs' % brain in status and os.path.join('acme-planner', 'ai-brain') not in status,
         'it reads state from the shared brain: %s' % status)
    check = next(l for l in body if l.startswith('5. CHECK'))
    pub_line = next(l for l in body if l.startswith('6. PUBLISH'))
    need(os.path.join(root, 'acme-planner', 'ai-brain') in check and os.path.join(root, 'acme-planner', 'ai-brain') in pub_line,
         'it checks, stamps and publishes from its clone')
    need('fast-forwards the original clones under the project root' in out and 'syncs the brain clone at' in out, 'refresh acts on the originals')
    code2, out2, _ = env.run(brain, '--planner-prompt')
    need(out2 == out, 'deterministic')


@case
def t_model_planner_prompt_of_a_legacy_plan_is_the_old_one(env):
    brain = planner_brain(env)
    out = env.run(brain, '--planner-prompt')[1]
    root = os.path.join(env.root, 'projects')
    need('SESSION: acme-planner · cwd %s · waits' % os.path.join(root, 'acme-planner') in out and 'it works only in this folder' in out
         and 'the project root' not in out, 'legacy prompt text')


def nm_setup(env, **kw):
    return planner_setup(env, sessions=NM_SESSIONS, waves=NM_WAVES, **kw)


@case
def t_model_publish_still_identifies_the_planner_by_its_clone(env):
    brain, other, pb, root = nm_setup(env)
    p = json.loads(claim(env, pb, '--root', root, '--json')[1])
    need(p['planner']['cwd'] == env.root and p['planner']['brain'] == pb, 'planner block from the clone: %r' % p['planner'])
    add_wave_text(pb, root, 'W7')
    for f in ('task.md', 'execute.md'):
        txt = read_text(pb, f).replace('| acme-base | H3 | W6 |', '| acme-dev1 | H3 | W6 |')
        open(os.path.join(pb, f), 'w', encoding='utf-8').write(txt)
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0 and 'published +W7' in out, 'publish from the clone: %d %s %s' % (code, out, err))
    code, out, err = claim(env, other, '--root', root, '--publish', '-m', 'x', '--', 'task.md')
    need(code == 6, 'from the shared brain: not the planner (exit 6): %d %s' % (code, err))



# ---------------------------------------------------------------- 0.29.0 audit round: a wave still in the original clones, the claim at the root, the Env wave DoD
def at_root_wave(env, brain, wid, extra_env=True):
    """The wave `wid` as a dev started it in the ORIGINAL clones (a 0.28 stamp): SESSION line at the project root, its original body,
    a current PLAN line. Returns the fence lines it leaves there."""
    sp = load_module()
    txt = read_text(brain, 'execute.md').split('\n')
    i = next(k for k, l in enumerate(txt) if l.startswith('### %s ·' % wid))
    o = next(k for k in range(i, len(txt)) if txt[k] == '```text')
    c = next(k for k in range(o + 1, len(txt)) if txt[k] == '```')
    body = [l for l in txt[o + 1:c] if not sp.stamped(l)]
    root = os.path.join(env.root, 'projects')
    body = [l.replace('%s/acme-dev2/' % root, '%s/' % root) for l in body]
    ses = next(l for l in txt[o + 1:c] if l.startswith('SESSION:')).split(' · ')
    stamp = ['SESSION: %s · cwd %s · %s' % (ses[0][len('SESSION: '):], env.root, ses[2])]
    if extra_env:
        stamp.append('ENV: %s · dev 2 · dev shift 200 · stack shift 2000' % os.path.join(root, 'acme-dev2', '.session-env'))
    new = [body[0]] + stamp + body[1:] + ['PLAN: %s · %s' % (wid, sp.fence_fp([body]))]
    new = new[:1 + len(stamp)] + [new[-1]] + new[1 + len(stamp):-1]
    txt[o + 1:c] = new
    open(os.path.join(brain, 'execute.md'), 'w', encoding='utf-8').write('\n'.join(txt))
    return new


@case
def t_model_a_wave_in_progress_at_the_project_root_is_left_alone_by_stamp(env):
    waves = edit(NM_WAVES, 'W2', glyph='🔄')
    brain = nm_brain(env, waves=waves, s7=s7_text(env.root, claim=True))
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    before = at_root_wave(env, brain, 'W2')
    need(fence_lines(read_text(brain, 'execute.md'), 'W2') == before, 'fixture')
    fp = plan_of(brain, 'W2')[0]
    code, out, err = env.run(brain, '--check')
    msgs = [l for l in out.split('\n') if 'W2' in l and 'original clones' in l]
    need(code == 0 and len(msgs) == 1 and 'until its dev is moved' in msgs[0], 'one line says W2 stays in the original clones: %s %s' % (out, err))
    need(not any('W2' in l and '--stamp' in l for l in out.split('\n')), 'no line tells anyone to run --stamp for W2: %s' % out)
    code, out, err = env.run(brain, '--stamp')
    need(code == 0, 'stamp: %s %s' % (out, err))
    need(fence_lines(read_text(brain, 'execute.md'), 'W2') == before, 'the fence of W2 moved: %r' % fence_lines(read_text(brain, 'execute.md'), 'W2'))
    need(plan_of(brain, 'W2')[0] == fp, 'the PLAN fp of W2 is the same')
    w3 = fence_lines(read_text(brain, 'execute.md'), 'W3')
    need(any(l.startswith('SESSION: acme-dev2 · cwd %s ·' % os.path.join(env.root, 'projects', 'acme-dev2')) for l in w3),
         'the pending waves of that dev are stamped with its own folder: %r' % w3[:3])
    code, out, err = env.run(brain, '--check')
    need(not any('PLAN line out of date' in l for l in out.split('\n')), 'the PLAN line stays valid: %s' % out)


@case
def t_model_a_started_wave_in_its_own_folder_still_says_run_stamp_when_the_cwd_is_stale(env):
    """The old warning stays for any other stale cwd: only a cwd that is the project root is the original clones."""
    waves = edit(NM_WAVES, 'W2', glyph='🔄')
    brain = nm_brain(env, waves=waves, s7=s7_text(env.root, claim=True))
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    edit_text(brain, 'execute.md', 'cwd %s ·' % os.path.join(env.root, 'projects', 'acme-dev2'), 'cwd %s ·' % os.path.join(env.root, 'projects', 'Elsewhere'))
    out = env.run(brain, '--check')[1]
    need(any('the SESSION line is stamped with cwd' in l and 'run --stamp' in l for l in out.split('\n')), 'old warning: %s' % out)


def one_dev_brain(env):
    waves = [(w, g, 'acme-dev1', m, d, n) for w, g, s, m, d, n in WAVES]
    sessions = [('acme-dev1', 'Everything', 'all', 'own', 'acme-dev1'), PLANNER_ROW]
    brain = stamped_brain(env, sessions=sessions, waves=waves, s7=s7_text(env.root, claim=True).replace('acme-quoter', 'acme-dev1'))
    gitify(env, brain)
    return brain


@case
def t_model_claim_from_the_project_root_never_infers_the_dev(env):
    brain = one_dev_brain(env)
    fp = plan_of(brain, 'W2')[0]
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, cwd=env.root)
    need(code == EXIT_REFUSED and len(err.strip().split('\n')) == 1 and '--session' in err and 'acme-dev1' in err, 'asks for --session: %d %s' % (code, err))
    need(glyph_of_wave(brain, 'W2') == '☐', 'nothing flipped')
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-dev1', cwd=env.root)
    need(code == 0 and 'claim ok' in out, 'with --session it claims: %d %s %s' % (code, out, err))


@case
def t_model_claim_inside_the_dev_folder_still_infers_it(env):
    brain = one_dev_brain(env)
    cwd = os.path.join(env.root, 'projects', 'acme-dev1')
    os.makedirs(cwd)
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', plan_of(brain, 'W2')[0], cwd=cwd)
    need(code == 0 and 'claim ok' in out, 'from its own folder: %d %s %s' % (code, out, err))


ENV_DOD_SESSIONS = [('acme-dev1', 'Integration', 'all', 'own', 'acme-dev1'), ('acme-dev2', 'Quoter', 'all', 'own', 'acme-dev2'),
                    ('acme-dev3', 'Billing', '—', 'own', 'acme-dev3')]
ENV_DOD_ROWS = [('acme-dev1', '1', '100', '1000', 'acme-dev1'), ('acme-dev2', '2', '200', '2000', 'acme-dev2'),
                ('acme-dev3', '3', '300', '3000', 'acme-dev3')]


def env_wave_brain(top, dod):
    waves = [('W1', '✅', '—', '—', '—'), ('W2', '☐', 'acme-dev2', 'H1', '—'), ('W3', '☐', 'acme-dev1', 'H2', 'W2'),
             ('W4', '☐', 'acme-dev3', 'H2', 'W2')]
    return make_dev(top, waves=waves, sessions=ENV_DOD_SESSIONS, env=ENV_DOD_ROWS, s7=prompt('W2', 'a', dod))


@case
def t_model_env_wave_dod_must_measure_its_own_session_folder(env):
    root = os.path.join(env.root, 'a', 'acme', 'dev')
    good = env_wave_brain(os.path.join(env.root, 'a'), 'DoD: `env-census --brain B --root %s/acme-dev2 --expect-zero` exits 0' % root)
    p = env.plan(good)[1]
    need(not any('expect-zero' in w for w in p['warnings']), 'the right root: no warning: %r' % p['warnings'])
    for tag, line in (('b', 'DoD: `env-census --brain B --expect-zero` exits 0'),
                      ('c', 'DoD: `env-census --brain B --root %s --expect-zero` exits 0' % root),
                      ('d', 'DoD: `env-census --brain B --root %s/acme-dev3 --expect-zero` exits 0' % root)):
        top = os.path.join(env.root, tag)
        brain = env_wave_brain(top, line)
        p = env.plan(brain)[1]
        w = [x for x in p['warnings'] if 'expect-zero' in x]
        need(len(w) == 1 and 'W2' in w[0] and 'acme-dev2' in w[0] and p['errors'] == [], '%s: one warning naming the wave and the folder: %r' % (tag, p['warnings']))
    legacy = make_dev(os.path.join(env.root, 'e'), s7=prompt('W2', 'a', 'DoD: `env-census --brain B --expect-zero` exits 0'))
    need(not any('expect-zero' in w for w in env.plan(legacy)[1]['warnings']), 'the legacy model keeps its output')



@case
def t_model_claim_infers_a_dev_only_inside_its_own_folder(env):
    brain = one_dev_brain(env)
    fp = plan_of(brain, 'W2')[0]
    root = os.path.join(env.root, 'projects')
    for sub in ('projects', 'projects/acme-api', 'ai', 'projects/acme-planner', 'projects/acme-dev1x'):
        cwd = os.path.join(env.root, sub)
        os.makedirs(cwd, exist_ok=True)
        code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, cwd=cwd)
        need(code == EXIT_REFUSED and len(err.strip().split('\n')) == 1 and '--session' in err and 'acme-dev1' in err,
             '%s asks for --session: %d %s' % (sub, code, err))
        need(glyph_of_wave(brain, 'W2') == '☐', '%s: nothing flipped' % sub)
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, '--session', 'acme-dev1', cwd=os.path.join(root, 'acme-api'))
    need(code == 0 and 'claim ok' in out, 'with --session it claims from anywhere: %d %s %s' % (code, out, err))
    cwd = os.path.join(root, 'acme-dev1', 'acme-api')
    os.makedirs(cwd)
    code, out, err = claim(env, brain, '--claim', 'W2', '--plan', fp, cwd=cwd)
    need(code == 0, 'a clone inside the dev folder still names the dev: %d %s' % (code, err))


@case
def t_model_stamp_reads_an_aliased_project_root_as_the_project_root(env):
    brain = nm_brain(env, waves=edit(NM_WAVES, 'W2', glyph='🔄'), s7=s7_text(env.root, claim=True))
    need(env.run(brain, '--stamp')[0] == 0, 'first stamp')
    at_root_wave(env, brain, 'W2')  # the SESSION line at the project root, as a dev who started it in the original clones left it
    alias = env.root + '-alias'
    os.symlink(env.root, alias)
    path = os.path.join(brain, 'execute.md')
    txt = read_text(brain, 'execute.md').replace('cwd %s \u00b7' % env.root, 'cwd %s \u00b7' % alias, 1)
    need(alias in txt, 'fixture: the SESSION line spells the root through the alias')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(txt)
    before = fence_lines(txt, 'W2')
    need(env.run(brain, '--stamp')[0] == 0, 'second stamp')
    need(fence_lines(read_text(brain, 'execute.md'), 'W2') == before, 'a started wave stamped through an alias of the root keeps its fence')


@case
def t_model_env_wave_dod_is_judged_per_command_not_per_line(env):
    def warns(tag, dod):
        root = os.path.join(env.root, tag, 'acme', 'dev')
        p = env.plan(env_wave_brain(os.path.join(env.root, tag), dod % {'r': root}))[1]
        return [x for x in p['warnings'] if 'expect-zero' in x]
    good = 'env-census --brain B --root %(r)s/acme-dev2 --expect-zero'
    other = 'env-census --brain B --expect-zero --prompts'
    need(len(warns('a', 'DoD: `%s && %s`' % (good, other))) == 1, 'a --root in the first command does not cover the second')
    need(len(warns('b', 'DoD: `%s; %s`' % (other, good))) == 1, 'nor the other way round')
    need(len(warns('c', 'DoD: `%s | tee out`' % other)) == 1, 'a pipe is a command boundary too')
    need(not warns('d', 'DoD: `%s && %s`' % (good, good.replace('--expect-zero', '--expect-zero --prompts'))), 'every command carries its root: no warning')
    need(not warns('e', 'DoD: `env-census --brain B \\\n  --root %(r)s/acme-dev2 --expect-zero` exits 0'), 'a backslash-continued command is one command')


# ---------------------------------------------------------------- 0.30.0: the hotfix session (third session kind)
HF_ROW = ('acme-hotfix', '', 'all', 'hotfix', 'acme-hotfix')
HF_DEVS = [('acme-dev1', 'Integration', 'all', 'own', 'acme-dev1'), ('acme-dev2', 'Quoter engine', 'acme-api', 'own', 'acme-dev2')]
HF_ENV = [('acme-dev1', '1', '100', '1000', 'acme-dev1'), ('acme-dev2', '2', '200', '2000', 'acme-dev2'),
          ('acme-hotfix', '9', '900', '9000', 'acme-hotfix')]
HF_PUB_ENV = [('acme-base', '1', '0', '0', '—'), ('acme-quoter', '2', '10', '100', 'acme-quoter'),
              ('acme-docs', '3', '20', '200', 'acme-docs'), ('acme-hotfix', '9', '900', '9000', 'acme-hotfix')]
HF_KEYS = ['edges', 'env_census', 'env_wave', 'errors', 'hotfix', 'implicit', 'max_sessions', 'milestones', 'planner', 'project_root',
           'root', 'sessions', 'total', 'warnings', 'waves']


def hcase(name):
    def deco(fn):
        CASES.append((name, fn))
        return fn
    return deco


def hf_brain(env, tag='a', sessions=None, env_rows=HF_ENV, waves=NM_WAVES, **kw):
    top = os.path.join(env.root, tag)
    brain = make(top, waves=waves, sessions=HF_DEVS + [HF_ROW] if sessions is None else sessions, env_rows=env_rows, **kw)
    for c in ('acme-api', 'acme-web'):  # real clones: `all` reads them
        os.makedirs(os.path.join(top, 'projects', c, '.git'))
    return brain


def hf_errors(env, tag, **kw):
    return env.plan(hf_brain(env, tag, **kw))[1]['errors']


def hf_has(env, tag, text, **kw):
    errs = hf_errors(env, tag, **kw)
    need(text in errs, 'no error %r in %r' % (text, errs))


@hcase('hotfix-row-parses')
def t_hotfix_row_parses(env):
    brain = hf_brain(env)
    code, p = env.plan(brain)
    need(code == 0 and p['errors'] == [], 'a plan with a hotfix row is valid: %r' % p['errors'])
    h = p['hotfix']
    need(h and h['id'] == 'acme-hotfix' and h['all'] is True and h['preview'] == 'acme-hotfix', 'hotfix block %r' % h)
    need(h['repos'] == ['acme-api', 'acme-web'], 'all = every clone under the root: %r' % h['repos'])
    need(h['env'] == {'dev': 9, 'dev_shift': 900, 'stack_shift': 9000, 'project_id': 'acme-hotfix'}, 'env row %r' % h['env'])
    need(sorted(h) == ['all', 'env', 'id', 'preview', 'repos'], 'hotfix keys %r' % sorted(h))
    need([s['id'] for s in p['sessions']] == ['acme-dev1', 'acme-dev2'] and [s['lane'] for s in p['sessions']] == [0, 1],
         'sessions (and lanes) stay dev-only: %r' % p['sessions'])
    need(not any('acme-hotfix' in json.dumps(x) for x in (p['sessions'], p['milestones'], p['waves'])), 'the hotfix is in no list')
    need(env.run(brain, '--check')[0] == 0, '--check exits 0')


@hcase('hotfix-no-row-json-null')
def t_hotfix_no_row_json_null(env):
    code, p = env.plan(make(env.root))
    need(code == 0 and 'hotfix' in p and p['hotfix'] is None, 'null without the row: %r' % p.get('hotfix', 'missing'))
    need(sorted(p) == HF_KEYS, 'the only new key is hotfix: %r' % sorted(p))
    need([s['id'] for s in p['sessions']] == ['acme-base', 'acme-quoter', 'acme-docs'], 'devs untouched')


@hcase('hotfix-two-rows')
def t_hotfix_two_rows(env):
    hf_has(env, 'a', 'more than one hotfix session: acme-hotfix, acme-fixes',
           sessions=HF_DEVS + [HF_ROW, ('acme-fixes', '', 'all', 'hotfix', 'acme-fixes')])


@hcase('hotfix-takes-no-waves')
def t_hotfix_takes_no_waves(env):
    msg = 'wave W3 is assigned to the hotfix session acme-hotfix: a hotfix session takes no waves'
    hf_has(env, 'a', msg, waves=edit(NM_WAVES, 'W3', session='acme-hotfix'))
    brain, other, pb, root = planner_setup(env, sessions=PLANNER_SESSIONS + [HF_ROW], env_rows=HF_PUB_ENV)
    need(env.plan(pb)[0] == 0, 'fixture: the planner clone is valid')
    for name in ('task.md', 'execute.md'):
        edit_text(pb, name, '**W5** | T-W5-1 | — | acme-ctx | main | acme-docs', '**W5** | T-W5-1 | — | acme-ctx | main | acme-hotfix')
    before = git(pb, 'rev-parse', 'HEAD')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'give W5 to the hotfix', '--', AUDIT, 'task.md', 'execute.md')
    need(code != 0 and msg.replace('W3', 'W5') in out + err, '--publish refuses: %d %s %s' % (code, out, err))
    need(git(pb, 'rev-parse', 'HEAD') == before, 'no commit')


# runs session_plan.py with isdir / exists exact-case under argv[1]: a case-sensitive disk, on any disk
CASE_SENSITIVE = ('import os, runpy, sys\n'
                  'top, script = sys.argv[1], sys.argv[2]\n'
                  'def exact(real):\n'
                  '    def f(p):\n'
                  '        d = top\n'
                  '        if os.fspath(p).startswith(top + os.sep):\n'
                  '            for part in os.fspath(p)[len(top) + 1:].split(os.sep):\n'
                  '                if part not in ("", ".", "..") and not (os.path.lexists(d) and part in os.listdir(d)):\n'
                  '                    return False\n'
                  '                d = os.path.join(d, part)\n'
                  '        return real(p)\n'
                  '    return f\n'
                  'os.path.isdir, os.path.exists = exact(os.path.isdir), exact(os.path.exists)\n'
                  'sys.argv = sys.argv[2:]\n'
                  'sys.path.insert(0, os.path.dirname(script))\n'
                  'runpy.run_path(script, run_name="__main__")\n')


def refused_over_a_clone(env, top, brain, clone, needle):
    """`needle` is an error both on this disk and on a case-sensitive one, with the git clone `clone` under <top>/projects."""
    os.makedirs(os.path.join(top, 'projects', clone, '.git'))
    has_error(env, brain, needle)
    p = subprocess.run([sys.executable, '-B', '-c', CASE_SENSITIVE, top, env.script, '--brain', brain, '--json'],
                       capture_output=True, text=True, env={'PATH': os.environ.get('PATH', ''), 'HOME': env.home})
    errs = json.loads(p.stdout)['errors']
    need(any(needle in e for e in errs), 'clone %s, case-sensitive disk: no %r in %r' % (clone, needle, errs))


@case
def t_planner_name_over_a_clone_in_another_case(env):
    for tag, row, clone in (('a', 'Acme-Planner', 'acme-planner'), ('b', 'acme-planner', 'Acme-Planner')):
        top = os.path.join(env.root, tag)
        brain = make(top, sessions=SESSIONS + [(row,) + PLANNER_ROW[1:]])
        refused_over_a_clone(env, top, brain, clone, 'planner name %s is already a main clone folder' % row)


@hcase('hotfix-name-over-a-clone-in-another-case')
def t_hotfix_name_over_a_clone_in_another_case(env):
    for tag, row, clone in (('a', 'Acme-Hotfix', 'acme-hotfix'), ('b', 'acme-hotfix', 'Acme-Hotfix')):
        brain = hf_brain(env, tag, sessions=HF_DEVS + [(row,) + HF_ROW[1:]], env_rows=HF_ENV[:2] + [(row,) + HF_ENV[2][1:]])
        refused_over_a_clone(env, os.path.join(env.root, tag), brain, clone, 'hotfix name %s is already a main clone folder' % row)


@hcase('hotfix-name-rules')
def t_hotfix_name_rules(env):
    bad = ('Acme-hotfix', '', 'all', 'hotfix', 'acme-hotfix')
    errs = hf_errors(env, 'a', sessions=HF_DEVS + [bad], env_rows=HF_ENV[:2] + [('Acme-hotfix',) + HF_ENV[2][1:]])
    need(any('hotfix name Acme-hotfix does not match' in e for e in errs), 'NAME_RX: %r' % errs)
    dev = ('acme-dev7', '', 'all', 'hotfix', 'acme-hotfix')
    errs = hf_errors(env, 'b', sessions=HF_DEVS + [dev], env_rows=HF_ENV[:2] + [('acme-dev7',) + HF_ENV[2][1:]])
    need(any('hotfix name acme-dev7 ends in dev<N>' in e for e in errs), 'Dev<N>: %r' % errs)


@hcase('hotfix-no-repos')
def t_hotfix_no_repos(env):
    hf_has(env, 'a', 'hotfix session acme-hotfix has no repos', sessions=HF_DEVS + [('acme-hotfix', '', '—', 'hotfix', 'acme-hotfix')])


@hcase('hotfix-env-required')
def t_hotfix_env_required(env):
    msg = 'hotfix session acme-hotfix has no row in the Session environment table'
    hf_has(env, 'a', msg, env_rows=HF_ENV[:2])
    hf_has(env, 'b', msg, env_rows=None)
    hf_has(env, 'c', 'Session environment: hotfix session acme-hotfix needs non-zero shifts',
           env_rows=HF_ENV[:2] + [('acme-hotfix', '9', '0', '9000', 'acme-hotfix')])
    hf_has(env, 'd', 'Session environment: hotfix session acme-hotfix needs non-zero shifts',
           env_rows=HF_ENV[:2] + [('acme-hotfix', '9', '900', '0', 'acme-hotfix')])
    need(not any('acme-hotfix' in e for e in hf_errors(env, 'e')), 'the complete row is valid')


@hcase('hotfix-env-distinct')
def t_hotfix_env_distinct(env):
    hf_has(env, 'a', 'Session environment: Dev 2 is shared by acme-dev2, acme-hotfix',
           env_rows=HF_ENV[:2] + [('acme-hotfix', '2', '900', '9000', 'acme-hotfix')])
    hf_has(env, 'b', 'Session environment: Dev shift 200 is shared by acme-dev2, acme-hotfix',
           env_rows=HF_ENV[:2] + [('acme-hotfix', '9', '200', '9000', 'acme-hotfix')])
    hf_has(env, 'c', 'Session environment: Stack shift 1000 is shared by acme-dev1, acme-hotfix',
           env_rows=HF_ENV[:2] + [('acme-hotfix', '9', '900', '1000', 'acme-hotfix')])
    hf_has(env, 'd', 'Session environment: Project id acme-dev1 is shared by acme-dev1, acme-hotfix',
           env_rows=HF_ENV[:2] + [('acme-hotfix', '9', '900', '9000', 'acme-dev1')])


@hcase('hotfix-counts-as-code-session')
def t_hotfix_counts_as_code_session(env):
    done = [('W1', '✅', '—', '—', '—', 1)]
    brain = make(env.root, waves=done, sessions=[PLANNER_ROW, HF_ROW], env_rows=HF_ENV[2:])
    code, out, err = env.run(brain, '--check')
    need(code == 0 and 'needs at least one' not in out, 'planner + hotfix, no dev: %d %s' % (code, out))
    brain = make(os.path.join(env.root, 'b'), waves=done, sessions=[PLANNER_ROW])
    has_error(env, brain, 'needs at least one dev session')


@hcase('hotfix-repo-without-main-clone')
def t_hotfix_repo_without_main_clone(env):
    brain = hf_brain(env, sessions=HF_DEVS + [('acme-hotfix', 'Hotfixes', 'acme-nope', 'hotfix', 'acme-hotfix')])
    code, out, err = env.run(brain, '--check')
    msg = 'session acme-hotfix: repo acme-nope has no main clone in'
    need(code == 0 and msg in out + err, 'no warning for a hotfix repo without a main clone: %d %s %s' % (code, out, err))


@hcase('hotfix-not-in-max-sessions')
def t_hotfix_not_in_max_sessions(env):
    brain = hf_brain(env, max_sessions=2)
    code, p = env.plan(brain)
    need(code == 0 and p['errors'] == [] and p['max_sessions'] == 2, 'Max sessions 2 with two devs and a hotfix: %r' % p['errors'])
    need(len(p['sessions']) == 2 and not any('acme-hotfix' in json.dumps(m) for m in p['milestones']), 'not counted in milestones')


@hcase('publish-ignores-hotfix-log')
def t_publish_ignores_hotfix_log(env):
    brain, other, pb, root = planner_setup(env, sessions=PLANNER_SESSIONS + [HF_ROW], env_rows=HF_PUB_ENV)
    log = os.path.join(pb, 'hotfixes.md')
    open(log, 'w', encoding='utf-8').write('# Hotfix log\n')  # untracked
    add_wave_text(pb, root, 'W7')
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0, 'untracked log: %d %s %s' % (code, out, err))
    need('hotfixes.md' not in git(pb, 'show', '--name-only', '--format=', 'HEAD'), 'the commit does not hold the log')
    need(git(pb, 'status', '--porcelain') == '?? hotfixes.md', 'the log stays untracked: %r' % git(pb, 'status', '--porcelain'))
    git(pb, 'add', 'hotfixes.md')
    git(pb, 'commit', '-q', '-m', 'log')
    git(pb, 'push', '-q')
    open(log, 'a', encoding='utf-8').write('| H-001 | x |\n')  # tracked and modified
    add_wave_text(pb, root, 'W8', deps='W7')
    restamp_planner(env, pb, root)
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W8', '--', AUDIT, 'task.md', 'execute.md')
    need(code == 0, 'modified log: %d %s %s' % (code, out, err))
    need('hotfixes.md' not in git(pb, 'show', '--name-only', '--format=', 'HEAD'), 'the commit does not hold the log')


@hcase('publish-refuses-hotfix-log-in-paths')
def t_publish_refuses_hotfix_log_in_paths(env):
    brain, other, pb, root = planner_setup(env, sessions=PLANNER_SESSIONS + [HF_ROW], env_rows=HF_PUB_ENV)
    open(os.path.join(pb, 'hotfixes.md'), 'w', encoding='utf-8').write('# Hotfix log\n')
    add_wave_text(pb, root, 'W7')
    restamp_planner(env, pb, root)
    before = git(pb, 'rev-parse', 'HEAD')
    code, out, err = pub(env, pb, root, '--publish', '-m', 'add W7', '--', AUDIT, 'task.md', 'execute.md', 'hotfixes.md')
    need(code != 0 and 'hotfixes.md is written only by hotfix-log' in err, 'refused: %d %s %s' % (code, out, err))
    need(git(pb, 'rev-parse', 'HEAD') == before, 'no commit')


@hcase('claim-unaffected-by-hotfix-log')
def t_claim_unaffected_by_hotfix_log(env):
    brain, other, pb, root = planner_setup(env, sessions=PLANNER_SESSIONS + [HF_ROW], env_rows=HF_PUB_ENV)
    fp = plan_of(brain, 'W4')[0]
    open(os.path.join(brain, 'hotfixes.md'), 'w', encoding='utf-8').write('# Hotfix log\n| H-001 | x |\n')
    git(brain, 'add', 'hotfixes.md')
    git(brain, 'commit', '-q', '-m', 'log')
    git(brain, 'push', '-q')
    need(plan_of(brain, 'W4')[0] == fp, 'the PLAN line does not move')
    code, out, err = claim(env, brain, '--claim', 'W4', '--plan', fp, '--session', 'acme-base')
    need(code == 0 and 'claim ok' in out, 'the fp taken before the log commit is still accepted: %d %s %s' % (code, out, err))


# ---------------------------------------------------------------- lowercase names, legacy capitalised ones still valid (0.31.1)
def capital(name):
    """The 0.31.0 spelling of a fixture session: acme-dev2 -> Acme-Dev2; any other cell as it is."""
    return '-'.join(x.capitalize() for x in name.split('-')) if name.startswith('acme-') else name


LEGACY_SESSIONS = [(capital(s[0]),) + s[1:] for s in SESSIONS]
LEGACY_WAVES = [(w, g, capital(s), m, d, n) for w, g, s, m, d, n in WAVES]


def legacy_warning(brain, name):
    return ("legacy session name '%s': rename it with session-workspace --brain %s --session %s --rename-lower"
            % (name, brain, name))


@case
def t_names_legacy_ones_stay_valid_with_one_warning_each(env):
    brain = make(env.root, sessions=LEGACY_SESSIONS, waves=LEGACY_WAVES)
    p = env.plan(brain)[1]
    need(p['errors'] == [], 'errors %r' % p['errors'])
    got = [w for w in p['warnings'] if w.startswith('legacy session name')]
    need(got == [legacy_warning(brain, s[0]) for s in LEGACY_SESSIONS], 'one warning per legacy name: %r' % got)
    code, out, err = env.run(brain, '--check')
    need(code == 0 and 'warning: ' + legacy_warning(brain, 'Acme-Base') in out, 'check: %d %s %s' % (code, out, err))
    lower = env.plan(make(os.path.join(env.root, 'low')))[1]
    need(not any('legacy session name' in w for w in lower['warnings']), 'lowercase names warn nothing: %r' % lower['warnings'])


@case
def t_names_legacy_planner_and_hotfix_warn_too(env):
    brain = make_dev(env.root, sessions=DEV_SESSIONS + [('Acme-Planner', 'Planning', '—', 'planner', '—'),
                                                        ('Acme-Hotfix', '', 'all', 'hotfix', 'acme-hotfix')],
                     env=DEV_ENV + [('Acme-Hotfix', '9', '900', '9000', 'acme-hotfix')])
    p = env.plan(brain)[1]
    need(p['errors'] == [], 'errors %r' % p['errors'])
    got = [w for w in p['warnings'] if w.startswith('legacy session name')]
    need(got == [legacy_warning(brain, 'Acme-Planner'), legacy_warning(brain, 'Acme-Hotfix')], 'warnings %r' % got)


@case
def t_names_legacy_warning_carries_the_module(env):
    brain = make(env.root, sessions=LEGACY_SESSIONS, waves=LEGACY_WAVES)
    os.makedirs(os.path.join(brain, 'ma'))
    for n in os.listdir(brain):
        if n.endswith('.md'):
            os.rename(os.path.join(brain, n), os.path.join(brain, 'ma', n))
    code, out, err = env.run(brain, '--check', '--module', 'ma')
    want = 'warning: ' + legacy_warning(brain, 'Acme-Base') + ' --module ma'
    need(code == 0 and want in out.split('\n'), 'check: %d %s %s' % (code, out, err))


@case
def t_names_a_mixed_plan_is_valid(env):
    brain = make(env.root, sessions=[LEGACY_SESSIONS[0]] + SESSIONS[1:], waves=edit(edit(edit(
        WAVES, 'W1', session='Acme-Base'), 'W4', session='Acme-Base'), 'W6', session='Acme-Base'))
    p = env.plan(brain)[1]
    need(p['errors'] == [] and [s['id'] for s in p['sessions']] == ['Acme-Base', 'acme-quoter', 'acme-docs'], 'mixed %r' % p)
    need([w for w in p['warnings'] if w.startswith('legacy')] == [legacy_warning(brain, 'Acme-Base')], 'warnings %r' % p['warnings'])


@case
def t_names_that_differ_only_by_case_are_an_error(env):
    has_error(env, make(env.root, sessions=SESSIONS + [LEGACY_SESSIONS[1]]),
              "session names differ only by case: 'acme-quoter' / 'Acme-Quoter'")
    has_error(env, make(os.path.join(env.root, 'p'), sessions=SESSIONS + [('Acme-Base', 'Planning', '—', 'planner', '—')]),
              "session names differ only by case: 'acme-base' / 'Acme-Base'")


@case
def t_names_of_neither_spelling_are_rejected(env):
    for k, bad in enumerate(('Acme-dev1', 'acme-Dev1', 'acme_dev1')):
        brain = make(os.path.join(env.root, str(k)), sessions=SESSIONS + [(bad, 'x', 'acme-api', 'own', '—')])
        has_error(env, brain, 'session name %s does not match <project>-<name>, default <project>-dev<N>' % bad)
        need(not any(bad in w and 'legacy' in w for w in env.plan(brain)[1]['warnings']), 'no legacy warning for %s' % bad)


@case
def t_names_in_other_tables_match_any_case_and_read_as_the_sessions_table(env):
    brain = make_dev(env.root, waves=edit_dev(DEV_WAVES, 'W3', 'Acme-Dev2'),
                     env=[DEV_ENV[0], ('Acme-Dev2',) + DEV_ENV[1][1:], ('ACME-DEV3',) + DEV_ENV[2][1:]])
    edit_text(brain, 'execute.md', 'main | Acme-Dev2 | H2', 'main | acme-dev2 | H2')  # task.md and section 5 disagree only in case
    p = env.plan(brain)[1]
    need(p['errors'] == [], 'errors %r' % p['errors'])
    need(next(w for w in p['waves'] if w['id'] == 'W3')['session'] == 'acme-dev2', 'wave cell spelled by the Sessions table')
    need([s['env']['dev'] for s in p['sessions']] == [1, 2, 3], 'env rows found: %r' % p['sessions'])


@case
def t_names_stamp_writes_the_tables_spelling_over_paths_of_another_case(env):
    brain = stamped_brain(env, sessions=LEGACY_SESSIONS, waves=LEGACY_WAVES)
    root = os.path.join(env.root, 'projects')
    w3 = plan_of(brain, 'W3')[1]
    need(w3[1].startswith('SESSION: Acme-Quoter · cwd %s/Acme-Quoter ·' % root) and 'cd %s/Acme-Quoter/acme-api/src' % root in w3
         and 'old %s/Acme-Quoter/acme-api stays' % root in w3, 'W3 %r' % w3)
    need('cd %s/acme-api' % root in plan_of(brain, 'W4')[1], "a lowercase session folder of the text is read as that session's")


def claim_across_case(env, sessions, waves, session, folder):
    brain = stamped_brain(env, sessions=sessions, waves=waves)
    fp = plan_of(brain, 'W2')[0]
    gitify(env, brain)
    cwd = os.path.join(env.root, 'projects', folder) if folder else None
    if cwd:
        os.makedirs(cwd, exist_ok=True)
    args = ['--claim', 'W2', '--plan', fp] + (['--session', session] if session else [])
    code, out, err = claim(env, brain, *args, cwd=cwd)
    need(code == 0 and 'claim ok' in out and glyph_of_wave(brain, 'W2') == '🔄', 'claim: %d %s %s' % (code, out, err))


@case
def t_names_claim_lowercase_session_argument_on_a_legacy_table(env):
    claim_across_case(env, LEGACY_SESSIONS, LEGACY_WAVES, 'acme-quoter', None)


@case
def t_names_claim_capitalised_session_argument_on_a_lowercase_table(env):
    claim_across_case(env, SESSIONS, WAVES, 'Acme-Quoter', None)


@case
def t_names_claim_lowercase_cwd_on_a_legacy_table(env):
    claim_across_case(env, LEGACY_SESSIONS, LEGACY_WAVES, None, 'acme-quoter')


@case
def t_names_claim_capitalised_cwd_on_a_lowercase_table(env):
    claim_across_case(env, SESSIONS, WAVES, None, 'Acme-Quoter')


def run_suite(script, only=None, keep=False):
    ok = total = 0
    for name, fn in CASES:
        if only and only not in name:
            continue
        total += 1
        root = os.path.realpath(tempfile.mkdtemp(prefix='session-plan-selftest-'))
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
    ap = argparse.ArgumentParser(description='Behavioural tests for session_plan.py')
    ap.add_argument('--script', default=os.path.join(HERE, 'session_plan.py'))
    ap.add_argument('--only')
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--mutation', action='store_true')
    args = ap.parse_args()
    if args.mutation:
        print('SKIP mutation: no mutation keys in session_plan.py')
        return 0
    ok, total = run_suite(os.path.abspath(args.script), args.only, args.keep)
    print('%d/%d passed' % (ok, total))
    return 0 if ok == total and total else 1


if __name__ == '__main__':
    sys.exit(main())
