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
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

SESSIONS = [('Acme-Base', 'Boilerplate', 'acme-api, acme-web', 'main', 'acme'),
            ('Acme-Quoter', 'Quoter engine', 'acme-api', 'own', 'acme-quoter'),
            ('Acme-Docs', 'Docs lane', '—', '—', '—')]
MILESTONES = [('H1', 'Stable base', 'W1, W2 merged'), ('H2', 'Integrated', 'W3-W5 merged'), ('H3', 'Release', 'W6 merged')]
# id, glyph, session, milestone, deps, duration
WAVES = [('W1', '✅', 'Acme-Base', 'H1', '—', 2), ('W2', '☐', 'Acme-Quoter', 'H1', '—', 1),
         ('W3', '☐', 'Acme-Quoter', 'H2', 'W1', 2), ('W4', '☐', 'Acme-Base', 'H2', 'W1', 1),
         ('W5', '☐', 'Acme-Docs', 'H2', '—', 1), ('W6', '☐', 'Acme-Base', 'H3', 'W3, W4', 1)]


def prompt(wid, phase, body):
    return '### %s · %s — Title — ☐ pending\n\n```text\nStart a clean session in EXECUTION mode — Acme · Wave %s · PHASE %s (x)\n%s\n```\n' % (
        wid, phase, wid, phase, body)


def make(root, waves=WAVES, sessions=SESSIONS, milestones=MILESTONES, max_sessions=3, exec_session=None,
         task_columns=True, s7=None, clones=('acme-api', 'acme-web'), durations=True, extra_dirs=()):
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
    need([s['id'] for s in p['sessions']] == ['Acme-Base', 'Acme-Quoter', 'Acme-Docs'], 'sessions order')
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
    need(w['W3']['cwd'] == '%s/Acme-Quoter' % root, 'own cwd = the session root %s' % w['W3']['cwd'])
    need(w['W4']['cwd'] == proj, 'main cwd = the project root (container) %s' % w['W4']['cwd'])
    need([s['cwd'] for s in p['sessions'][:2]] == [proj, '%s/Acme-Quoter' % root], 'session cwd = session root, project root for main')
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
    sess = [('Acme_Base', 'x', 'acme-api', 'main', 'acme')] + SESSIONS[1:]
    brain = make(env.root, sessions=sess, waves=[(w, g, 'Acme_Base' if s == 'Acme-Base' else s, m, d, n) for w, g, s, m, d, n in WAVES])
    has_error(env, brain, 'Acme_Base', '<Project>-<Name>, default <Project>-Dev<N>')
    need(not any('Goal' in e for e in env.errors(brain)), 'the name error never says Goal')


@case
def t_err_duplicate_name(env):
    has_error(env, make(env.root, sessions=SESSIONS + [SESSIONS[1]]), 'Acme-Quoter', 'duplicated')


@case
def t_err_name_is_clone_folder(env):
    brain = make(env.root, extra_dirs=('Acme-Quoter',))
    os.makedirs(os.path.join(env.root, 'projects', 'Acme-Quoter', '.git'))
    has_error(env, brain, 'Acme-Quoter', 'main clone folder')


@case
def t_workspace_folder_is_not_a_clash(env):
    brain = make(env.root, extra_dirs=('Acme-Quoter/acme-api',))
    os.makedirs(os.path.join(env.root, 'projects', 'Acme-Quoter', 'acme-api', '.git'))
    need(env.errors(brain) == [], 'a created workspace folder must not be an error: %r' % env.errors(brain))


@case
def t_err_session_not_in_table(env):
    has_error(env, make(env.root, sessions=SESSIONS[:2]), 'W5', 'Acme-Docs', 'Sessions table')


@case
def t_err_milestone_not_in_table(env):
    has_error(env, make(env.root, milestones=MILESTONES[:2]), 'W6', 'H3', 'Milestones table')


@case
def t_err_section5_differs_from_task(env):
    has_error(env, make(env.root, exec_session={'W4': 'Acme-Docs'}), 'W4', 'Acme-Docs', 'differs')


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
    has_error(env, make(env.root, sessions=sess), 'Preview acme', 'Acme-Base', 'Acme-Quoter')


@case
def t_err_two_main(env):
    sess = [SESSIONS[0], SESSIONS[1][:3] + ('main', 'acme-quoter'), SESSIONS[2]]
    has_error(env, make(env.root, sessions=sess), 'more than one', 'main')


@case
def t_err_repos_cell_is_a_path(env):
    for cell in ('../acme-web', '/abs/acme-web', '.', '..', 'sub/acme-web'):
        sess = [('Acme-Base', 'Boilerplate', 'acme-api, ' + cell, 'main', 'acme')] + SESSIONS[1:]
        has_error(env, make(env.root, sessions=sess, clones=()), 'Acme-Base', 'bare folder name')
        shutil.rmtree(os.path.join(env.root, 'ai'))


@case
def t_dash_or_empty_repos_cell_is_fine(env):
    for cell in ('—', ''):
        sess = SESSIONS[:2] + [('Acme-Docs', 'Docs lane', cell, '—', '—')]
        need(env.errors(make(env.root, sessions=sess, clones=())) == [], 'cell %r must be valid' % cell)
        shutil.rmtree(os.path.join(env.root, 'ai'))


@case
def t_warn_repo_without_clone(env):
    brain = make(env.root, clones=('acme-api',))
    code, p = env.plan(brain)
    need(code == 0 and any('acme-web' in w and 'no main clone' in w for w in p['warnings']), 'warnings %r' % p['warnings'])


@case
def t_warn_in_progress_on_own_session(env):
    brain = make(env.root, waves=edit(WAVES, 'W2', glyph='🔄'))
    code, p = env.plan(brain)
    need(code == 0 and any('W2' in w and 'Acme-Quoter' in w for w in p['warnings']), 'warnings %r' % p['warnings'])
    need(not any('W4' in w for w in p['warnings']), 'main session must not warn')


@case
def t_check_prints_errors_and_exits_1(env):
    brain = make(env.root, waves=edit(WAVES, 'W4', deps='W9'))
    code, out, err = env.run(brain, '--check')
    need(code == 1 and 'error: wave W4 depends on unknown wave W9' in out, '%s %s' % (code, out))


def s7_text(root):
    r = os.path.join(root, 'projects')
    return (prompt('W1', 'a', 'cd %s/acme-api\ndone wave, never touched' % r).replace('☐ pending', '✅ done')
            + '\n' + prompt('W2', 'a', 'cd %s/acme-api\nwork in %s/acme-web/src' % (r, r))
            + '\n' + prompt('W3', 'a', 'cd %s/acme-api/src\nold %s/Acme-Docs/acme-api stays' % (r, r))
            + '\n' + prompt('W4', 'a', 'cd %s/Acme-Quoter/acme-api\nbase work' % r)
            + '\n' + prompt('W5', 'a', 'brain only %s/acme-api untouched' % r)
            + '\n' + prompt('W6', 'a', 'see %s/mystery/file' % r))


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
    need(w2[0].startswith('Start a clean session') and w2[1] == 'SESSION: Acme-Quoter · cwd %s/Acme-Quoter · waits —' % root, 'W2 %r' % w2[:2])
    need('cd %s/Acme-Quoter/acme-api' % root in w2 and 'work in %s/Acme-Quoter/acme-web/src' % root not in w2
         and 'work in %s/acme-web/src' % root in w2, 'W2 path rewrite (acme-web is not a repo of Acme-Quoter): %r' % w2)
    need(w3[1] == 'SESSION: Acme-Quoter · cwd %s/Acme-Quoter · waits W1, W2' % root, 'W3 line %r' % w3[1])
    need('cd %s/Acme-Quoter/acme-api/src' % root in w3, 'W3 subpath rewrite %r' % w3)
    need('old %s/Acme-Quoter/acme-api stays' % root in '\n'.join(w3), 'a path of another session moves to the wave session')
    need(w4[1] == 'SESSION: Acme-Base · cwd %s · waits W1' % env.root and 'cd %s/acme-api' % root in w4,
         'main session goes back to the main clone: %r' % w4)
    need(w5[1] == 'SESSION: Acme-Docs · cwd %s · waits —' % brain and 'brain only %s/acme-api untouched' % root in w5, 'brain-only %r' % w5)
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
    need(first.count('SESSION: Acme-Quoter') == 2 and first.count('SESSION:') == 5, 'SESSION lines: %d' % first.count('SESSION:'))


@case
def t_check_flags_a_stale_per_repo_cwd_and_stamp_rewrites_it(env):
    """A pending fence still stamped with a 0.26.x per-repo cwd is reported by --check; --stamp rewrites it."""
    brain = make(env.root, s7=s7_text(env.root))
    ex = os.path.join(brain, 'execute.md')
    root = os.path.join(env.root, 'projects')
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    fresh = open(ex, encoding='utf-8').read()
    need('stamped with cwd' not in env.run(brain, '--check')[1], 'a fresh stamp is not reported')
    old = 'SESSION: Acme-Quoter \u00b7 cwd %s/Acme-Quoter \u00b7 waits \u2014' % root
    need(old in fresh, 'fixture')
    open(ex, 'w', encoding='utf-8').write(fresh.replace(old, old.replace('Acme-Quoter \u00b7 waits', 'Acme-Quoter/acme-api \u00b7 waits')))
    code, out, _ = env.run(brain, '--check')
    need(code == 0 and 'wave W2: the SESSION line is stamped with cwd %s/Acme-Quoter/acme-api' % root in out and 'run --stamp' in out,
         'stale cwd warning: %s' % out)
    need(env.run(brain, '--stamp')[0] == 0 and open(ex, encoding='utf-8').read() == fresh, 'stamp restores the session root')
    need('stamped with cwd' not in env.run(brain, '--check')[1], 'clean again')


@case
def t_stamp_follows_a_replan(env):
    brain = make(env.root, s7=s7_text(env.root))
    ex = os.path.join(brain, 'execute.md')
    env.run(brain, '--stamp')
    txt = open(ex, encoding='utf-8').read().replace('| Acme-Quoter | Quoter engine | acme-api | own |', '| Acme-Quoter | Quoter engine | acme-api | — |')
    open(ex, 'w', encoding='utf-8').write(txt)
    code, out, err = env.run(brain, '--stamp')
    need(code == 0, 'restamp %s %s' % (out, err))
    w2 = fence_lines(open(ex, encoding='utf-8').read(), 'W2')
    need('cd %s/Acme-Quoter/acme-api' % os.path.join(env.root, 'projects') in w2, 'workspace own is the default: %r' % w2)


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
    solo = [w[:2] + ('Acme-Base',) + w[3:] for w in WAVES]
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
    s7 = s7.replace(old, 'PHASE a (x)\nSESSION: Acme-Dev9 · cwd ~/x · waits W9\nENV: ~/x/.session-env · dev 9 · dev shift 900 · stack shift 9000\n' + REBASE + '\ncd %s/acme-api\ndone wave' % root)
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
    sess = [SESSIONS[0], ('Acme-Quoter', 'Quoter engine', 'acme-api, acme-web', 'own', 'acme-quoter'), SESSIONS[2]]
    # one cwd per session: the prompts naming a repo (one or two) never move it off the session root
    r = os.path.join(env.root, 'projects')
    s7 = (prompt('W2', 'a', 'cd %s/Acme-Quoter/acme-web\nSESSION line is stamped output' % r)
          + '\n' + prompt('W3', 'a', 'cd %s/acme-api\nthen %s/Acme-Quoter/acme-web' % (r, r))
          + '\n' + prompt('W4', 'a', 'cd %s/acme-web' % r)
          + '\n' + prompt('W6', 'a', 'no repo path here'))
    brain = make(env.root, sessions=sess, s7=s7)
    w = {x['id']: x['cwd'] for x in env.plan(brain)[1]['waves']}
    proj = env.root
    need(w['W2'] == w['W3'] == '%s/Acme-Quoter' % r, 'own session: its root whatever repos the prompts name: %r' % w)
    need(w['W4'] == w['W6'] == proj and w['W5'] == brain, 'main: the project root, brain without repos: %r' % w)
    ex = os.path.join(brain, 'execute.md')
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    first = open(ex, encoding='utf-8').read()
    need('SESSION: Acme-Quoter \u00b7 cwd %s/Acme-Quoter \u00b7 waits' % r in first, 'W2 SESSION line carries the session root')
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
          + '\n' + prompt('W4', 'a', 'cd %s/Acme-Quoter/acme-api\nbase work' % r))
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
    need('Work in %s/Acme-Quoter/acme-api.' % r in w2 and 'and %s/Acme-Quoter/acme-api/src, too' % r in w2, 'rewrite: %r' % w2)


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
        txt = open(ex, encoding='utf-8').read().replace('| Acme-Quoter | Quoter engine | acme-api | own |',
                                                        '| Acme-Quoter | Quoter engine | acme-api | main |')
        txt = txt.replace('| Acme-Base | Boilerplate | acme-api, acme-web | main |', '| Acme-Base | Boilerplate | acme-api, acme-web | — |')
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
DEV_SESSIONS = [('Acme-Dev1', 'Integration', 'all', 'main', 'acme'), ('Acme-Dev2', 'Quoter', 'all', 'own', 'acme-dev2'),
                ('Acme-Dev3', 'Billing', '—', 'own', 'acme-dev3')]
DEV_ENV = [('Acme-Dev1', '1', '0', '0', '—'), ('Acme-Dev2', '2', '10', '100', 'acme-dev2'),
           ('Acme-Dev3', '3', '20', '200', 'acme-dev3')]
# id, status cell, session, milestone, deps
DEV_WAVES = [('W1', '✅', '—', '—', '—'), ('W2', '☐', 'Acme-Dev1', 'H1', '—'), ('W3', '☐', 'Acme-Dev2', 'H2', 'W2'),
             ('W4', '☐', 'Acme-Dev3', 'H2', 'W2')]
DEV_META = ('> **Root:** ../dev', '> **Env census:** 12 hits · 4 files · stack supabase · 2026-12-01', '> **Env wave:** W2')


def make_dev(top, waves=DEV_WAVES, sessions=DEV_SESSIONS, env=DEV_ENV, meta=DEV_META, s7='', task_rows=None):
    """`<top>/acme/dev/{acme-api,acme-web}` git clones (no `projects/` anywhere) + brain `<top>/acme/ai-brain`."""
    root = os.path.join(top, 'acme', 'dev')
    for c in ('acme-api', 'acme-web'):
        os.makedirs(os.path.join(root, c, '.git'))
    os.makedirs(os.path.join(root, 'notes'))  # not a clone
    os.makedirs(os.path.join(root, 'Acme-Dev2', 'acme-api', '.git'))  # a session folder is never a repo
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
    sess = [DEV_SESSIONS[0], ('Acme-Dev2', 'Quoter', 'acme-api', 'own', 'acme-dev2'), DEV_SESSIONS[2]]
    p = env.plan(make_dev(env.root, sessions=sess))[1]
    need(p['errors'] == [] and p['sessions'][1]['repos'] == ['acme-api'], 'explicit list %r' % p['sessions'][1])


@case
def t_done_wave_exempt_from_session_and_milestone(env):
    waves = [('W1', '✅', 'Acme-Gone', 'H9', '—')] + DEV_WAVES[1:]
    code, p = env.plan(make_dev(env.root, waves=waves))
    need(code == 0 and p['errors'] == [], 'a done wave with any columns is exempt: %r' % p['errors'])
    w1 = p['waves'][0]
    need((w1['milestone'], w1['start'], w1['end']) == ('H0', 0, 0), 'done wave in H0, width 0: %r' % w1)
    need(p['milestones'][0]['start'] == 0 and p['milestones'][0]['end'] == 1 and p['total'] == 2, 'layout %r' % p['milestones'])
    code, p = env.plan(make_dev(os.path.join(env.root, 'b')))
    need(code == 0 and p['waves'][0]['milestone'] == 'H0', 'done wave with dash cells: %r' % p['errors'])


@case
def t_merged_and_superseded_count_as_closed(env):
    waves = [('W1', '✅', '—', '—', '—'), ('W2', '🔀', 'Acme-Dev1', 'H1', '—'), ('W5', '⛔ superseded', 'Acme-Dev2', 'H1', '—'),
             ('W3', '☐', 'Acme-Dev2', 'H2', 'W2, W5'), ('W6', '⛔ blocked', 'Acme-Dev3', 'H2', 'W2'), ('W4', '☐', 'Acme-Dev3', 'H2', 'W6')]
    code, p = env.plan(make_dev(env.root, waves=waves))
    need(code == 0, 'errors %r' % p['errors'])
    w = {x['id']: x for x in p['waves']}
    need(w['W2']['closed'] and w['W5']['closed'] and not w['W6']['closed'], 'closed flags')
    need(w['W3']['ready'] is True and w['W4']['ready'] is False, 'dependents of 🔀 / ⛔ superseded are ready, of ⛔ blocked not')
    need(p['milestones'][0]['reached'] is True and p['milestones'][1]['reached'] is False, 'H1 reached by closed waves')


@case
def t_malformed_row_names_its_line(env):
    rows = ('| ☐ | **W2** | T-W2-1 | — | acme-ctx | main | Acme-Dev1 | H1 | — |\n'
            '| ☐ | **W3** | T-W3-1 \\| T-W3-2 | — | acme-ctx | main | Acme-Dev2 | H2 | W2 |\n'
            '| ☐ | **W4** | T-W4-1 | — | acme-ctx | Acme-Dev3 | H2 | W2 |\n')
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
    has_error(env, brain, 'Acme-Dev3', 'main clone folder')


@case
def t_env_legacy_brain_only_warns(env):
    code, p = env.plan(make(env.root))
    need(code == 0 and p['errors'] == [], 'a brain planned before the env release has no env errors: %r' % p['errors'])
    need(any('no Session environment table' in w for w in p['warnings'])
         and any('no Env census line' in w for w in p['warnings']), 'warnings %r' % p['warnings'])
    need(all(s['env'] is None for s in p['sessions']) and p['env_census'] is None and p['env_wave'] is None, 'nulls')


@case
def t_env_table_rules(env):
    has_error(env, make_dev(env.root, env=DEV_ENV[:2]), 'own session Acme-Dev3 has no row')
    bad = [DEV_ENV[0], DEV_ENV[1], ('Acme-Dev3', '3', '10', '200', 'x')]
    has_error(env, make_dev(os.path.join(env.root, 'b'), env=bad), 'Dev shift 10 is shared by Acme-Dev2, Acme-Dev3')
    bad = [DEV_ENV[0], ('Acme-Dev2', '2', '10', '0', 'x'), DEV_ENV[2]]
    has_error(env, make_dev(os.path.join(env.root, 'c'), env=bad), 'Stack shift 0 is shared by Acme-Dev1, Acme-Dev2')
    bad = [('Acme-Dev1', '1', '5', '0', '—'), ('Acme-Dev2', '2', '0', '100', 'x'), DEV_ENV[2]]
    brain = make_dev(os.path.join(env.root, 'd'), env=bad)
    has_error(env, brain, 'main session Acme-Dev1 must have dev shift 0 and stack shift 0')
    has_error(env, brain, 'own session Acme-Dev2 needs non-zero shifts')
    has_error(env, make_dev(os.path.join(env.root, 'e'), env=DEV_ENV[:2] + [('Acme-Dev3', 'two', '20', '200', 'x')]),
              'Acme-Dev3', 'Dev is not an integer')
    has_error(env, make_dev(os.path.join(env.root, 'f'), env=DEV_ENV + [('Acme-Nope', '3', '30', '300', 'x')]),
              'Acme-Nope is not in the Sessions table')
    has_warning(env, make_dev(os.path.join(env.root, 'g'), env=None), 'no Session environment table', 'Acme-Dev2, Acme-Dev3')


@case
def t_env_values_must_be_plain_identifiers(env):
    for i, bad in enumerate(('x; touch pwned', '$(id)', 'a b', "a'b", '-rf')):
        envr = [DEV_ENV[0], ('Acme-Dev2', '2', '10', '100', bad), DEV_ENV[2]]
        has_error(env, make_dev(os.path.join(env.root, 'pid%d' % i), env=envr), 'session Acme-Dev2',
                  'Project id', repr(bad), 'not a plain identifier')
    sess = [DEV_SESSIONS[0], DEV_SESSIONS[1][:4] + ('x; touch pwned',), DEV_SESSIONS[2]]
    has_error(env, make_dev(os.path.join(env.root, 'pv'), sessions=sess), 'session Acme-Dev2', 'Preview',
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
    has_error(env, make_dev(os.path.join(env.root, 'g'), meta=own), 'Env wave W3 must belong to the main session Acme-Dev1 (it is in Acme-Dev2)')
    late = [DEV_WAVES[0], ('W2', '☐', 'Acme-Dev1', 'H2', '—'), ('W3', '☐', 'Acme-Dev2', 'H1', '—'), ('W4', '☐', 'Acme-Dev3', 'H2', 'W2')]
    has_error(env, make_dev(os.path.join(env.root, 'h'), waves=late), 'Env wave W2 must sit in H1, the first milestone with pending waves (it is in H2)')
    done = [DEV_WAVES[0], ('W2', '✅', 'Acme-Dev1', 'H1', '—')] + DEV_WAVES[2:]
    need(env.errors(make_dev(os.path.join(env.root, 'i'), waves=done)) == [], 'a done Env wave passes')
    early_done = [DEV_WAVES[0], ('W5', '✅', 'Acme-Dev2', 'H1', '—'), ('W2', '☐', 'Acme-Dev1', 'H2', '—'),
                  ('W3', '☐', 'Acme-Dev2', 'H2', '—'), ('W4', '☐', 'Acme-Dev3', 'H2', '—')]
    need(env.errors(make_dev(os.path.join(env.root, 'j'), waves=early_done)) == [], 'H1 fully done: H2 is the first pending milestone')


@case
def t_env_migration_without_path_warns(env):
    s7 = (prompt('W3', 'a', 'cd dev/acme-api\nnpx prisma migrate dev')
          + '\n' + prompt('W4', 'a', 'cd dev/acme-web\nsupabase db reset'))
    waves = DEV_WAVES[:3] + [('W4', '☐', 'Acme-Dev3', 'H2', '—')]
    code, p = env.plan(make_dev(env.root, waves=waves, s7=s7))
    need(code == 0, 'warnings never fail: %r' % p['errors'])
    need(any('wave W4 migrates or resets a database in own session Acme-Dev3' in w and 'Env wave W2' in w for w in p['warnings']),
         'W4 warning %r' % p['warnings'])
    need(not any('wave W3 migrates' in w for w in p['warnings']), 'W3 depends on the Env wave: no warning')


def dev_s7(top):
    r = os.path.join(top, 'acme', 'dev')
    return (prompt('W2', 'a', 'cd dev/Acme-Dev2/acme-api\nmain work')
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
    need(w2[1] == 'SESSION: Acme-Dev1 · cwd %s · waits —' % os.path.join(env.root, 'acme') and not w2[2].startswith('ENV:'), 'main: the project root, no ENV: %r' % w2[:3])
    need('cd dev/acme-api' in w2, 'relative path back to the main clone: %r' % w2)
    need(w3[1] == 'SESSION: Acme-Dev2 · cwd %s/Acme-Dev2 · waits W2' % r, 'one repo named: still the session root: %r' % w3[1])
    need(w3[2] == 'ENV: %s/Acme-Dev2/.session-env · dev 2 · dev shift 10 · stack shift 100' % r, 'ENV line %r' % w3[2])
    need('see dev/Acme-Dev2/acme-api/src/x.ts' in w3 and 'cd %s/Acme-Dev2/acme-api' % r in w3, 'rewrites %r' % w3)
    need(w4[1] == 'SESSION: Acme-Dev3 · cwd %s/Acme-Dev3 · waits W2' % r, 'two repos named: the session root: %r' % w4[1])
    need(w4[2].startswith('ENV: %s/Acme-Dev3/.session-env · dev 3' % r), 'ENV %r' % w4[2])
    need('cd dev/Acme-Dev3/acme-web' in w4 and 'keep dev/notes/a.md' in w4 and 'notes' not in out, 'relative unknown stays quiet: %r %s' % (w4, out))
    code, out, err = env.run(brain, '--stamp')
    need(code == 0 and 'unchanged' in out and open(ex, encoding='utf-8').read() == txt, 'idempotent: %s %s' % (out, err))
    need(txt.count('ENV:') == 2, 'one ENV line per own-session fence')
    open(ex, 'w', encoding='utf-8').write(txt.replace('| Acme-Dev2 | 2 | 10 | 100 |', '| Acme-Dev2 | 2 | 11 | 101 |'))
    need(env.run(brain, '--stamp')[0] == 0, 'restamp')
    txt2 = open(ex, encoding='utf-8').read()
    need(fence_lines(txt2, 'W3')[2].endswith('dev shift 11 · stack shift 101') and txt2.count('ENV:') == 2, 'ENV line updated in place')
    sw = txt2.replace('| Acme-Dev1 | Integration | all | main |', '| Acme-Dev1 | Integration | all | own |').replace(
        '| Acme-Dev2 | Quoter | all | own |', '| Acme-Dev2 | Quoter | all | main |').replace(
        '| Acme-Dev1 | 1 | 0 | 0 |', '| Acme-Dev1 | 1 | 30 | 300 |').replace('| Acme-Dev2 | 2 | 11 | 101 |', '| Acme-Dev2 | 2 | 0 | 0 |')
    sw = sw.replace('> **Env wave:** W2', '> **Env wave:** —').replace('stack supabase', 'stack none')
    open(ex, 'w', encoding='utf-8').write(sw)
    code, out, err = env.run(brain, '--stamp')
    need(code == 0, 'swap main: %s %s' % (out, err))
    w3 = fence_lines(open(ex, encoding='utf-8').read(), 'W3')
    need(not w3[2].startswith('ENV:') and w3[1] == 'SESSION: Acme-Dev2 · cwd %s · waits W2' % os.path.join(env.root, 'acme'), 'a main session loses its ENV line: %r' % w3[:3])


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
    waves = [('W1', '✅', '—', '—', '—'), ('W2', '☐', 'Acme-Dev1', 'H1', '—'), ('W5', '⛔ superada', '—', '—', '—'),
             ('W6', '🔀 fusionada', '—', '—', '—'), ('W7', '🔀 merged', '—', '—', '—'), ('W8', '⛔ reemplazada por W2', '—', '—', '—'),
             ('W10', '⛔ sustituida', '—', '—', '—'), ('W9', '⛔ blocked', 'Acme-Dev3', 'H2', 'W2'),
             ('W3', '☐', 'Acme-Dev2', 'H2', 'W5, W6, W7, W8, W10'), ('W4', '☐', 'Acme-Dev3', 'H2', 'W9')]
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
    waves = [DEV_WAVES[0], ('W2', '⛔ superada', 'Acme-Dev2', 'H2', '—'), ('W3', '☐', 'Acme-Dev2', 'H1', '—'),
             ('W4', '☐', 'Acme-Dev3', 'H2', 'W2')]
    errs = env.errors(make_dev(env.root, waves=waves))
    need(errs == [], 'no "must sit in" / "must belong" error for a closed Env wave: %r' % errs)


LEGACY = 'Repos — and Workspace — is the old brain-only session (no repos, cwd = the brain); brain-only sessions ended: re-plan the brain with "planifica sesiones"'


@case
def t_legacy_brain_only_row(env):
    """Item 5: Repos — AND Workspace — keeps the old meaning and warns; a dash in Repos with own still means all repos."""
    sess = DEV_SESSIONS[:2] + [('Acme-Dev3', 'Billing', '—', '—', '—')]
    brain = make_dev(env.root, sessions=sess, env=DEV_ENV[:2])
    code, p = env.plan(brain)
    need(code == 0 and p['errors'] == [], 'a legacy row is valid (no env row needed): %r' % p['errors'])
    need(any(w == 'session Acme-Dev3: ' + LEGACY for w in p['warnings']), 'warning %r' % p['warnings'])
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
    waves = DEV_WAVES[:2] + [('W5', '🔄', 'Acme-Dev1', 'H1', '—'), ('W6', '🔄', 'Acme-Dev1', 'H1', 'W1')] + DEV_WAVES[2:]
    w = {x['id']: x for x in env.plan(make_dev(env.root, waves=waves))[1]['waves']}
    need(w['W5']['waits'] == [] and w['W6']['waits'] == ['W1'], 'started waves: deps only %r %r' % (w['W5']['waits'], w['W6']['waits']))
    waves = DEV_WAVES[:2] + [('W5', '☐', 'Acme-Dev1', 'H1', '—')] + DEV_WAVES[2:]
    w = {x['id']: x for x in env.plan(make_dev(os.path.join(env.root, 'b'), waves=waves))[1]['waves']}
    need(w['W5']['waits'] == ['W2'], 'a pending wave still waits for its session: %r' % w['W5']['waits'])


@case
def t_malformed_closed_row_only_warns(env):
    """Item 8: a malformed row (cell count or no closing pipe) is an error for an open wave, a warning for a closed one."""
    rows = ('| ✅ | **W1** | T-W1-1 | — | acme-ctx | — | — | — |\n'
            '| ⛔ superada | **W5** | T-W5-1 | — | acme-ctx | main | — | — | —\n'
            '| ☐ | **W2** | T-W2-1 | — | acme-ctx | main | Acme-Dev1 | H1 | —\n'
            '| ☐ | **W3** | T-W3-1 | — | acme-ctx | main | Acme-Dev2 | H2 | W2 |\n'
            '| ☐ | **W4** | T-W4-1 | — | acme-ctx | main | Acme-Dev3 | H2 | W2 |\n')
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
    has_error(env, make_dev(os.path.join(env.root, 'pid'), env=DEV_ENV[:2] + [('Acme-Dev3', '3', '20', '200', 'acme-dev2')]),
              'Session environment: Project id acme-dev2 is shared by Acme-Dev2, Acme-Dev3')
    brain = make(os.path.join(env.root, 'miss'))
    ex = os.path.join(brain, 'execute.md')
    txt = open(ex, encoding='utf-8').read().split('\n')
    open(ex, 'w', encoding='utf-8').write('\n'.join(l for l in txt if not l.startswith(('| **W5** |', '| **W1** |'))))
    ws = env.plan(brain)[1]['warnings']
    need('wave W5 is open in task.md but missing from the execute.md section 5 wave map' in ws
         and not any('wave W1 is open' in w for w in ws), 'missing-row warning %r' % ws)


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
