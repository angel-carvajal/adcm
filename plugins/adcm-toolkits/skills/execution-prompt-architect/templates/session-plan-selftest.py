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

    def run(self, brain, *args):
        p = subprocess.run([sys.executable, '-B', self.script, '--brain', brain] + list(args), capture_output=True,
                           text=True, env={'PATH': os.environ.get('PATH', ''), 'HOME': os.environ.get('HOME', '')})
        return p.returncode, p.stdout, p.stderr

    def plan(self, brain):
        code, out, err = self.run(brain, '--json')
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
    need(p['max_sessions'] == 3 and p['total'] == 5, 'max/total %r %r' % (p['max_sessions'], p['total']))
    need([s['id'] for s in p['sessions']] == ['Acme-Base', 'Acme-Quoter', 'Acme-Docs'], 'sessions order')
    need([s['lane'] for s in p['sessions']] == [0, 1, 2], 'lanes')
    ms = {m['id']: m for m in p['milestones']}
    need((ms['H1']['start'], ms['H1']['end']) == (0, 2) and (ms['H2']['start'], ms['H2']['end']) == (2, 4)
         and (ms['H3']['start'], ms['H3']['end']) == (4, 5), 'milestone bounds %r' % ms)
    need(ms['H1']['reached'] is False and ms['H1']['waves'] == ['W1', 'W2'], 'H1 reached/waves')
    w = {x['id']: x for x in p['waves']}
    need((w['W1']['start'], w['W1']['end']) == (0, 2) and (w['W2']['start'], w['W2']['end']) == (0, 1), 'H1 waves')
    need((w['W3']['start'], w['W3']['end']) == (2, 4) and (w['W4']['start'], w['W4']['end']) == (2, 3), 'H2 waves')
    need((w['W6']['start'], w['W6']['end']) == (4, 5), 'H3 wave')
    need(w['W3']['waits'] == ['W1', 'W2'] and w['W6']['waits'] == ['W3', 'W4'] and w['W2']['waits'] == [], 'waits %r' % w['W3']['waits'])
    need([w[i]['ready'] for i in ('W1', 'W2', 'W3', 'W4', 'W5', 'W6')] == [False, True, False, True, True, False], 'ready')
    root = p['root']
    need(w['W3']['cwd'] == '%s/Acme-Quoter/acme-api' % root, 'own cwd %s' % w['W3']['cwd'])
    need(w['W4']['cwd'] == '%s/acme-api' % root, 'main cwd %s' % w['W4']['cwd'])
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
    need(all(x['duration'] == 1 for x in p['waves']) and p['total'] == 3, 'default duration 1, total %s' % p['total'])


@case
def t_implicit(env):
    brain = make(env.root, task_columns=False, sessions=None, milestones=None, max_sessions=None)
    # execute.md section 5 keeps its Session column in make(); drop it to get a truly implicit brain
    ex = os.path.join(brain, 'execute.md')
    txt = open(ex, encoding='utf-8').read().replace('| Session | Milestone ', '').replace('|---|---|---|---|---|---|---|---|', '|---|---|---|---|---|---|')
    import re
    txt = re.sub(r'(\| \*\*W\d\*\* \|[^\n]*?\| main \|) [^|]+\| [^|]+(\|[^\n]*\|)', r'\1\2', txt)
    open(ex, 'w', encoding='utf-8').write(txt)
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
    has_error(env, brain, 'Acme_Base', '<Project>-<Goal>')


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
    need(env.errors(make(env.root, waves=waves, max_sessions=2)) == [], 'a done lane is not active')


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
    need(w2[0].startswith('Start a clean session') and w2[1] == 'SESSION: Acme-Quoter · cwd %s/Acme-Quoter/acme-api · waits —' % root, 'W2 %r' % w2[:2])
    need('cd %s/Acme-Quoter/acme-api' % root in w2 and 'work in %s/Acme-Quoter/acme-web/src' % root not in w2
         and 'work in %s/acme-web/src' % root in w2, 'W2 path rewrite (acme-web is not a repo of Acme-Quoter): %r' % w2)
    need(w3[1] == 'SESSION: Acme-Quoter · cwd %s/Acme-Quoter/acme-api · waits W1, W2' % root, 'W3 line %r' % w3[1])
    need('cd %s/Acme-Quoter/acme-api/src' % root in w3, 'W3 subpath rewrite %r' % w3)
    need('old %s/Acme-Quoter/acme-api stays' % root in '\n'.join(w3), 'a path of another session moves to the wave session')
    need(w4[1] == 'SESSION: Acme-Base · cwd %s/acme-api · waits W1' % root and 'cd %s/acme-api' % root in w4,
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
def t_wave_cwd_follows_its_prompts_second_repo(env):
    sess = [SESSIONS[0], ('Acme-Quoter', 'Quoter engine', 'acme-api, acme-web', 'own', 'acme-quoter'), SESSIONS[2]]
    r = os.path.join(env.root, 'projects')
    s7 = (prompt('W2', 'a', 'cd %s/Acme-Quoter/acme-web\nSESSION line is stamped output' % r)
          + '\n' + prompt('W3', 'a', 'cd %s/acme-api\nthen %s/Acme-Quoter/acme-web' % (r, r))
          + '\n' + prompt('W4', 'a', 'cd %s/acme-web' % r)
          + '\n' + prompt('W6', 'a', 'no repo path here'))
    brain = make(env.root, sessions=sess, s7=s7)
    w = {x['id']: x['cwd'] for x in env.plan(brain)[1]['waves']}
    need(w['W2'] == '%s/Acme-Quoter/acme-web' % r, 'W2 names the second repo: %r' % w['W2'])
    need(w['W3'] == '%s/Acme-Quoter/acme-api' % r, 'W3 names both: the first session repo wins: %r' % w['W3'])
    need(w['W4'] == '%s/acme-web' % r, 'main session clone of the second repo: %r' % w['W4'])
    need(w['W6'] == '%s/acme-api' % r and w['W5'] == brain, 'fallbacks: first repo, brain-only: %r' % w)
    ex = os.path.join(brain, 'execute.md')
    need(env.run(brain, '--stamp')[0] == 0, 'stamp')
    first = open(ex, encoding='utf-8').read()
    need('SESSION: Acme-Quoter \u00b7 cwd %s/Acme-Quoter/acme-web \u00b7 waits' % r in first, 'W2 SESSION line carries the second repo')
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
