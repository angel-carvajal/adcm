#!/usr/bin/env python3
"""plan-audit-selftest - behavioural tests for plan_audit.py (stdlib only).

Usage: python3 plan-audit-selftest.py [--script PATH] [--only SUBSTR] [--mutation]

One temp brain per case (task.md wave map, detailed-plan.md, execute.md, qa/plan-audit.md); the script runs
as a subprocess with a clean env. Prints `PASS <case>` / `FAIL <case>: why`, then `N/N passed`; exit 1 on any
failure. --mutation copies the script, neutralises ONE line marked `# MUTATION-KEY: <name>`, re-runs the
suite against the mutant and requires it to FAIL (`KILLED <name>`); exit 1 if a mutant survives.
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
PASS_LINE = 'PLAN-AUDIT: PASS · contradictions 0 · open 0\n'
MUTANTS = {
    'verdict': ("!= 'PASS'", "== 'NEVER'"),
    'open': ('> 0', '> 10 ** 9'),
    'fingerprint': ('!= fps[w]', '== None'),
}

TASK = """# Acme — Task tracker

## Wave map

| Status | Wave | Tasks | Gate | Depends on |
|---|---|---|---|---|
| ☐ | **W1** | T-W1-1 | — | — |
| ☐ | **W2** | T-W2-1 | ⚠ | W1 |
| ☐ | **W10** | T-W10-1 | — | W2 |
| ☐ | **W3** | T-W3-1 | — | W2 |

## Logbook
"""
PLAN = """# Acme — Detailed plan

## Wave W1 — Intake
### ☐ T-W1-1 — Build intake
- [ ] step one
- [ ] step two

## Wave W2 — Export ⚠GATE
### ☐ T-W2-1 — Build export
- [ ] export rows

## Wave W10 — Reports
### ☐ T-W10-1 — Build reports
- [ ] report rows
"""
EXEC = """# Acme — Execution protocol

## 6. Attack checklists

### W2 — ⚠gate
- try to export a deleted row

## 7. Wave prompts

### Wave W1 — Intake — ☐ pending

```text
# GOAL — Wave W1: intake
## Notes
do the intake
```

### W2 · a — Export — ☐ pending

```text
export prompt
```
"""


class Brain:
    def __init__(self, script, root):
        self.script, self.root = script, root
        self.env = {'PATH': os.environ.get('PATH', ''), 'PYTHONDONTWRITEBYTECODE': '1', 'HOME': root,
                    'PYTHONIOENCODING': 'utf-8'}
        for rel, body in (('task.md', TASK), ('detailed-plan.md', PLAN), ('execute.md', EXEC)):
            self.put(rel, body)

    def p(self, rel):
        return os.path.join(self.root, *rel.split('/'))

    def put(self, rel, body):
        os.makedirs(os.path.dirname(self.p(rel)), exist_ok=True)
        with open(self.p(rel), 'w', encoding='utf-8') as fh:
            fh.write(body)

    def get(self, rel):
        with open(self.p(rel), encoding='utf-8') as fh:
            return fh.read()

    def sub(self, rel, old, new):
        s = self.get(rel)
        assert old in s, old
        self.put(rel, s.replace(old, new, 1))

    def report(self, first=PASS_LINE, body='| id | A | B |\n'):
        self.put('qa/plan-audit.md', first + body)

    def run(self, *args, brain=True):
        cmd = [sys.executable, self.script] + (['--brain', self.root] if brain else []) + list(args)
        r = subprocess.run(cmd, env=self.env, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr

    def sealed(self):
        self.report()
        rc, out = self.run('--seal')
        assert rc == 0, out


def eq(got, want, what):
    if got != want:
        raise AssertionError('%s: got %r, want %r' % (what, got, want))


def has(text, needle):
    if needle not in text:
        raise AssertionError('missing %r in %r' % (needle, text[:200]))


def c_missing_report(b):
    rc, out = b.run('--check')
    eq(rc, 1, 'exit')
    has(out, 'no report')


def c_fail_verdict(b):
    b.report('PLAN-AUDIT: FAIL · contradictions 2 · open 0\n')
    rc, out = b.run('--check')
    eq(rc, 1, 'exit')
    has(out, 'FAIL')
    rc, out = b.run('--seal')
    eq(rc, 1, 'seal refuses FAIL')


def c_open_gt_zero(b):
    b.report('PLAN-AUDIT: PASS · contradictions 1 · open 1\n')
    rc, out = b.run('--check')
    eq(rc, 1, 'exit')
    has(out, 'open')
    eq(b.run('--seal')[0], 1, 'seal refuses open > 0')


def c_malformed_first_line(b):
    b.report('Some intro\n' + PASS_LINE)
    eq(b.run('--check')[0], 1, 'verdict must be the FIRST line')


def c_unsealed(b):
    b.report()
    rc, out = b.run('--check')
    eq(rc, 1, 'exit')
    has(out, 'not sealed')


def c_sealed_ok(b):
    b.sealed()
    rc, out = b.run('--check')
    eq(rc, 0, 'exit ' + out)
    s = b.get('qa/plan-audit.md')
    has(s, '<!-- plan-audit:seal:start -->')
    eq(len(re.findall(r'^\| W\d+ \|', s, re.M)), 4, 'one row per wave')


def c_plan_line_is_not_a_change(b):
    """0.28.0: the PLAN line --stamp writes is stamp output, never evidence: a seal written without it stays valid."""
    b.sealed()
    b.sub('execute.md', '```text\nexport prompt\n```', '```text\nexport prompt\nPLAN: W2 · 0123456789ab\n```')
    rc, out = b.run('--check')
    eq(rc, 0, 'PLAN line added after the seal ' + out)
    b.sub('execute.md', 'PLAN: W2 · 0123456789ab', 'PLAN: W2 · ba9876543210')
    eq(b.run('--check')[0], 0, 'PLAN fp rewritten')
    b.sub('execute.md', 'export prompt\n', 'export prompt and purge\n')
    eq(b.run('--check')[0], 2, 'a real text change is still stale')


def c_seal_rows_carry_their_own_time(b):
    """0.28.0: no line is shared by every seal (two sessions sealing different waves rebase without a conflict); the
    block of 0.27.x (one `sealed:` line, three columns) stays readable."""
    b.sealed()
    first = {m.group(1): m.group(2) for m in re.finditer(r'^\| (W\d+) \|.*\| (\d{4}-[\d:T-]+Z) \|$', b.get('qa/plan-audit.md'), re.M)}
    eq(len(first), 4, 'every row carries a time')
    eq('sealed:' in b.get('qa/plan-audit.md'), False, 'no shared sealed line')
    time.sleep(1.1)
    b.sub('detailed-plan.md', '- [ ] export rows', '- [ ] export rows and purge')
    os.utime(b.p('qa/plan-audit.md'), None)  # the report is newer than the edited document, its seal block stays
    rc, out = b.run('--seal')
    eq(rc, 0, out)
    again = {m.group(1): m.group(2) for m in re.finditer(r'^\| (W\d+) \|.*\| (\d{4}-[\d:T-]+Z) \|$', b.get('qa/plan-audit.md'), re.M)}
    eq([w for w in first if first[w] != again[w]], ['W2'], 'only the changed wave gets a new time')
    d = json.loads(b.run('--check', '--json')[1])
    eq(d['sealed_at'], max(again.values()), 'sealed_at = latest row time')
    old = re.sub(r' (\d{4}-[\d:T-]+Z) \|$', '', b.get('qa/plan-audit.md'), flags=re.M)
    old = re.sub(r'\| Wave \| Detailed plan \| execute.md \| Sealed \|\n\|---\|---\|---\|---\|', 'sealed: 2026-01-02T03:04:05Z\n| Wave | Detailed plan | execute.md |\n|---|---|---|', old)
    b.put('qa/plan-audit.md', old)
    rc, out = b.run('--check', '--json')
    eq((rc, json.loads(out)['sealed_at']), (0, '2026-01-02T03:04:05Z'), 'a 0.27.x block reads: ' + out)


def c_tick_only_ok(b):
    b.sealed()
    b.sub('detailed-plan.md', '- [ ] step one', '- [x] step one')
    b.sub('detailed-plan.md', '### ☐ T-W1-1', '### ✅ T-W1-1')
    eq(b.run('--check')[0], 0, 'tick + glyph')


def c_status_flip_and_date_ok(b):
    b.sealed()
    b.sub('execute.md', '### Wave W1 — Intake — ☐ pending', '### Wave W1 — Intake — ✅ DONE (2026-11-14)')
    b.sub('execute.md', '### W2 · a — Export — ☐ pending', '### W2 · a — Export — 🔄 IN PROGRESS (2026-11-15T10:00Z)  ')
    rc, out = b.run('--check')
    eq(rc, 0, 'header status flip ' + out)


def c_text_change_one_wave(b):
    b.sealed()
    b.sub('detailed-plan.md', '- [ ] export rows', '- [ ] export rows and purge')
    rc, out = b.run('--check', '--json')
    eq(rc, 2, 'exit')
    eq(json.loads(out)['stale_waves'], ['W2'], 'only W2 is stale')
    eq(b.run('--check', '--wave', 'W1')[0], 0, 'W1 unaffected')
    eq(b.run('--check', '--wave', 'W2')[0], 2, 'W2 stale')


def c_change_in_other_wave(b):
    b.sealed()
    b.sub('execute.md', 'do the intake', 'do the intake twice')
    rc, out = b.run('--check', '--json')
    eq(rc, 2, 'exit')
    eq(json.loads(out)['stale_waves'], ['W1'], 'fence content counts, only W1')
    eq(b.run('--check', '--wave', 'W10')[0], 0, 'W10 is not W1')


def c_wave_without_blocks(b):
    b.sealed()
    has(b.get('qa/plan-audit.md'), '| W3 | - | - |')
    eq(b.run('--check')[0], 0, 'empty wave is ok')
    b.put('detailed-plan.md', b.get('detailed-plan.md') + '\n## Wave W3 — Late\n- [ ] new\n')
    rc, out = b.run('--check', '--json')
    eq(rc, 2, 'blocks appeared')
    eq(json.loads(out)['stale_waves'], ['W3'], 'W3 only')


def c_prefix_id_not_confused(b):
    b.sealed()
    b.sub('detailed-plan.md', '- [ ] report rows', '- [ ] report rows plus')
    eq(json.loads(b.run('--check', '--json')[1])['stale_waves'], ['W10'], 'W10 change must not stale W1')


def c_seal_idempotent(b):
    b.sealed()
    first = b.get('qa/plan-audit.md')
    rc, out = b.run('--seal')
    eq(rc, 0, 'second seal')
    eq(b.get('qa/plan-audit.md'), first, 'byte-identical')
    b.sub('detailed-plan.md', '- [ ] export rows', '- [ ] export rows!')
    touch(b, 'qa/plan-audit.md', 10)  # the audit ran again after the edit
    eq(b.run('--seal')[0], 0, 'reseal after change')
    eq(b.run('--check')[0], 0, 'fresh again')
    eq(b.get('qa/plan-audit.md').count('plan-audit:seal:start'), 1, 'one block')


def touch(b, rel, delta):
    """Set a file's mtime to now + delta seconds."""
    t = time.time() + delta
    os.utime(b.p(rel), (t, t))


def c_seal_refuses_old_report(b):
    b.report()
    touch(b, 'qa/plan-audit.md', -100)
    rc, out = b.run('--seal')
    eq(rc, 1, 'report older than the plan: ' + out)
    has(out, 'run the plan audit again')
    has(out, 'detailed-plan.md')
    eq('plan-audit:seal:start' in b.get('qa/plan-audit.md'), False, 'nothing sealed')
    touch(b, 'qa/plan-audit.md', 100)
    eq(b.run('--seal')[0], 0, 'a report newer than the documents seals')


def c_exempt_closed_waves(b):
    b.sealed()
    b.sub('task.md', '| ☐ | **W1** |', '| 🔀 | **W1** |')
    b.sub('task.md', '| ☐ | **W2** | T-W2-1 | ⚠ |', '| ⛔ Superseded by W3 | **W2** | T-W2-1 | ⚠ |')
    b.sub('detailed-plan.md', '- [ ] step one', '- [ ] step one changed')
    b.sub('detailed-plan.md', '- [ ] export rows', '- [ ] export rows changed')
    b.sub('detailed-plan.md', '- [ ] report rows', '- [ ] report rows changed')
    rc, out = b.run('--check', '--json')
    eq((rc, json.loads(out)['stale_waves']), (2, ['W10']), 'merged and superseded are exempt, an open wave is not: ' + out)
    b.sub('task.md', '| ⛔ Superseded by W3 |', '| ⛔ blocked |')
    eq(json.loads(b.run('--check', '--json')[1])['stale_waves'], ['W2', 'W10'], 'a plain blocked wave is not closed')


def c_started_and_merged_after_stamp(b):
    b.sealed()
    b.sub('task.md', '| ☐ | **W1** |', '| 🔀 | **W1** |')
    handoff(b, 'W2', '01', 'b', 'done')
    b.sub('detailed-plan.md', '- [ ] step one', '- [ ] step one restamped')
    b.sub('detailed-plan.md', '- [ ] export rows', '- [ ] export rows restamped')
    b.sub('execute.md', 'export prompt', 'export prompt restamped')
    rc, out = b.run('--check', '--json')
    eq((rc, json.loads(out)['stale_waves']), (0, []), 'started and merged waves are not listed: ' + out)


def c_json_shape(b):
    rc, out = b.run('--check', '--json')
    d = json.loads(out)
    eq(sorted(d), ['reasons', 'sealed_at', 'stale_waves', 'started_waves', 'status'], 'keys')
    eq(d['status'], 'fail', 'status')
    b.sealed()
    d = json.loads(b.run('--check', '--json')[1])
    eq((d['status'], d['reasons'], d['stale_waves']), ('ok', [], []), 'ok shape')
    assert re.match(r'\d{4}-\d\d-\d\dT', d['sealed_at'] or ''), d


def c_module(b):
    b.report()
    os.makedirs(b.p('modules/m'))
    for f in ('task.md', 'detailed-plan.md', 'execute.md'):
        shutil.move(b.p(f), b.p('modules/m/' + f))
    shutil.move(b.p('qa'), b.p('modules/m/qa'))
    eq(b.run('--module', 'modules/m', '--seal')[0], 0, 'seal in module')
    eq(b.run('--module', 'modules/m', '--check')[0], 0, 'check in module')


def c_real_templates(b):
    for rel, tmpl in (('task.md', 'task.md.tmpl'), ('detailed-plan.md', 'detailed-plan.md.tmpl'),
                      ('execute.md', 'execute.md.tmpl')):
        with open(os.path.join(HERE, tmpl), encoding='utf-8') as fh:
            b.put(rel, fh.read())
    b.sealed()
    rows = re.findall(r'^\| (W\d+) \|', b.get('qa/plan-audit.md'), re.M)
    eq(rows, ['W1', 'W2'], 'waves of the template wave map')
    eq(b.run('--check')[0], 0, 'fresh seal on the real templates')
    b.sub('execute.md', '### W2 · b — Gate ☐', '### W2 · b — Gate ✅ DONE (2026-11-14)')
    b.sub('execute.md', '### W1 · a — Implement + DoD ☐', '### W1 · a — Implement + DoD 🔄 IN PROGRESS')
    rc, out = b.run('--check')
    eq(rc, 0, 'glyph flip on phase headings stays ok: ' + out)
    b.sub('execute.md', '### W2 · b — Gate ✅ DONE (2026-11-14)\n\n```text\n{{...}}', '### W2 · b — Gate ✅ DONE (2026-11-14)\n\n```text\nedited')
    rc, out = b.run('--check', '--json')
    eq(rc, 2, 'phase prompt edit is stale')
    eq(json.loads(out)['stale_waves'], ['W2'], 'only W2')


def handoff(b, wave, nn, phase, result):
    b.put('handoffs/%s-%s-%s.md' % (wave, nn, phase),
          '# H\n\n- **Wave:** %s\n- **Phase closed:** %s\n- **Result:** %s\n' % (wave, phase, result))


def c_exempt_done_wave(b):
    b.sealed()
    b.sub('task.md', '| ☐ | **W1** |', '| ✅ | **W1** |')
    b.sub('detailed-plan.md', '- [ ] step one', '- [ ] step one changed')
    eq(b.run('--check')[0], 0, 'done wave edited')
    eq(b.run('--check', '--wave', 'W1')[0], 0, '--wave on a done wave')


def c_exempt_started_wave(b):
    b.sealed()
    handoff(b, 'W2', '01', 'a', 'done')
    b.sub('detailed-plan.md', '- [ ] export rows', '- [ ] export rows edited by doc-sync')
    rc, out = b.run('--check', '--json')
    eq(rc, 0, 'started wave edited ' + out)
    eq(json.loads(out)['started_waves'], ['W2'], 'started_waves')
    eq(b.run('--check', '--wave', 'W2')[0], 0, '--wave on a started wave')
    handoff(b, 'W10', '01', 'a', 'partial')
    eq(json.loads(b.run('--check', '--json')[1])['started_waves'], ['W10', 'W2'], 'partial counts')


def c_failed_phase_a_not_started(b):
    b.sealed()
    handoff(b, 'W2', '01', 'a', 'fail')
    b.sub('detailed-plan.md', '- [ ] export rows', '- [ ] export rows edited')
    rc, out = b.run('--check', '--json')
    eq(rc, 2, 'failed phase a is not started')
    eq(json.loads(out)['stale_waves'], ['W2'], 'W2 stale')
    handoff(b, 'W2', '02', 'b', 'fail')
    eq(b.run('--check')[0], 0, 'a closed gate phase counts as started')


def c_not_started_later_wave_stale(b):
    b.sealed()
    handoff(b, 'W1', '01', 'd', 'done')
    b.sub('detailed-plan.md', '- [ ] report rows', '- [ ] report rows edited')
    rc, out = b.run('--check', '--json')
    eq(rc, 2, 'later wave edited')
    d = json.loads(out)
    eq((d['stale_waves'], d['started_waves']), (['W10'], ['W1']), 'only the not-started wave')
    b.report()
    eq(b.run('--check')[0], 1, 'unsealed still blocks started waves')


def c_usage_64(b):
    eq(b.run(brain=False, *['--check'])[0], 64, 'no --brain')
    eq(b.run('--seal', '--check')[0], 64, 'both modes')
    eq(b.run()[0], 64, 'no mode')
    eq(b.run('--check', '--wave', 'W99')[0], 64, 'unknown wave')
    eq(b.run('--check', '--module', '../x')[0], 64, 'dotdot module')
    eq(b.run('--seal', '--wave', 'W1')[0], 64, '--wave with --seal')
    eq(subprocess.run([sys.executable, b.script, '--brain', b.p('nope'), '--check'], capture_output=True,
                      env=b.env).returncode, 64, 'missing dir')


def no_fcntl_env(b):
    shim = os.path.join(b.root, '_shim')
    os.makedirs(shim, exist_ok=True)
    with open(os.path.join(shim, 'fcntl.py'), 'w') as fh:
        fh.write('raise ImportError("fcntl hidden by the selftest")\n')
    return dict(b.env, PYTHONPATH=shim)


def real_templates(b):
    for rel, tmpl in (('task.md', 'task.md.tmpl'), ('detailed-plan.md', 'detailed-plan.md.tmpl'),
                      ('execute.md', 'execute.md.tmpl')):
        with open(os.path.join(HERE, tmpl), encoding='utf-8') as fh:
            b.put(rel, fh.read())
    b.report()
    subprocess.run(['git', 'init', '-q', b.root], check=True, env=b.env)  # the lock lives in the git dir, as in a real brain


def c_lock_waits(b):
    sys.path.insert(0, HERE)
    import brain_lock
    real_templates(b)
    with brain_lock.held(b.root):
        proc = subprocess.Popen([sys.executable, b.script, '--brain', b.root, '--seal'], env=b.env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(0.8)
        if proc.poll() is not None:
            raise AssertionError('the seal did not wait for the held lock')
        if 'plan-audit:seal:start' in b.get('qa/plan-audit.md'):
            raise AssertionError('the report was sealed while the lock was held')
    out, err = proc.communicate(timeout=20)
    eq(proc.returncode, 0, 'seal after release: ' + out + err)
    has(out, 'PLAN-AUDIT: sealed: 2 waves')
    has(b.get('qa/plan-audit.md'), 'plan-audit:seal:start')


def c_lock_reentrant_run(b):
    real_templates(b)
    lock = os.path.join(HERE, 'brain_lock.py')
    r = subprocess.run([sys.executable, lock, '--brain', b.root, '--timeout', '5', 'run', '--', sys.executable, b.script,
                        '--brain', b.root, '--seal'], env=b.env, capture_output=True, text=True, timeout=30)
    eq(r.returncode, 0, 'seal under brain-lock run (no deadlock): ' + r.stdout + r.stderr)
    has(r.stdout, 'PLAN-AUDIT: sealed: 2 waves')
    eq(b.run('--check')[0], 0, 'check after the wrapped seal')


def c_lock_without_fcntl(b):
    real_templates(b)
    r = subprocess.run([sys.executable, b.script, '--brain', b.root, '--seal'], env=no_fcntl_env(b), capture_output=True,
                       text=True, timeout=30)
    eq(r.returncode, 0, 'seal without fcntl: ' + r.stdout + r.stderr)
    eq(r.stderr.count('fcntl not available'), 1, 'one warning')
    has(b.get('qa/plan-audit.md'), 'plan-audit:seal:start')


def c_seal_unaffected_by_hotfix_log(b):
    """0.30.0: hotfixes.md is written by hotfix-log, never a plan document: a commit that only touches it leaves the seal current."""
    b.sealed()
    git_env = dict(b.env, GIT_AUTHOR_NAME='Acme', GIT_AUTHOR_EMAIL='a@example.invalid', GIT_COMMITTER_NAME='Acme',
                   GIT_COMMITTER_EMAIL='a@example.invalid')
    run = lambda *a: subprocess.run(['git', '-C', b.root] + list(a), env=git_env, capture_output=True, text=True, check=True)  # noqa: E731
    run('init', '-q', '-b', 'main')
    run('add', '-A')
    run('commit', '-q', '-m', 'init')
    eq(b.run('--check')[0], 0, 'sealed before the log')
    b.put('hotfixes.md', '# Hotfix log\n> Written only by `hotfix-log`. Last ID: H-001\n\n| ID | Finding |\n|---|---|\n| H-001 | x |\n')
    run('add', 'hotfixes.md')
    run('commit', '-q', '-m', 'log: H-001')
    rc, out = b.run('--check')
    eq(rc, 0, 'a commit that only touches hotfixes.md keeps the seal ' + out)
    b.put('hotfixes.md', b.get('hotfixes.md') + '| H-002 | y |\n')
    eq(b.run('--check')[0], 0, 'an uncommitted edit of the log keeps it too')


CASES = [(n[2:], f) for n, f in sorted(globals().items(), key=lambda kv: kv[0]) if n.startswith('c_')]
ORDER = ['missing_report', 'fail_verdict', 'open_gt_zero', 'malformed_first_line', 'unsealed', 'sealed_ok',
         'plan_line_is_not_a_change', 'seal_rows_carry_their_own_time', 'tick_only_ok', 'status_flip_and_date_ok', 'text_change_one_wave', 'change_in_other_wave',
         'wave_without_blocks', 'prefix_id_not_confused', 'seal_idempotent', 'seal_refuses_old_report', 'exempt_closed_waves', 'started_and_merged_after_stamp', 'json_shape', 'module', 'real_templates', 'exempt_done_wave', 'exempt_started_wave',
         'failed_phase_a_not_started', 'not_started_later_wave_stale', 'usage_64',
         'lock_waits', 'lock_reentrant_run', 'lock_without_fcntl', 'seal_unaffected_by_hotfix_log']
CASES.sort(key=lambda c: ORDER.index(c[0]))
CASES = [(n.replace('_', '-') if 'hotfix_log' in n else n, f) for n, f in CASES]  # 0.30.0 case names are hyphenated


def run_suite(script, only=None, quiet=False):
    ok = total = 0
    for name, fn in CASES:
        if only and only not in name:
            continue
        total += 1
        root = os.path.realpath(tempfile.mkdtemp(prefix='plan-audit-selftest-'))
        try:
            fn(Brain(script, root))
            ok += 1
            if not quiet:
                print('PASS ' + name)
        except Exception as exc:  # a failing assertion or a crashing script is a failed case
            if not quiet:
                print('FAIL %s: %s' % (name, str(exc)[:200]))
        finally:
            shutil.rmtree(root, ignore_errors=True)
    return ok, total


def mutation(script):
    with open(script, encoding='utf-8') as fh:
        lines = fh.read().split('\n')
    survived = 0
    for key, (old, new) in MUTANTS.items():
        idx = [i for i, l in enumerate(lines) if '# MUTATION-KEY: ' + key in l]
        if len(idx) != 1 or old not in lines[idx[0]]:
            print('FAIL mutant %s: marker line missing or %r not on it' % (key, old))
            survived += 1
            continue
        mut = list(lines)
        mut[idx[0]] = mut[idx[0]].replace(old, new, 1)
        tmp = tempfile.mkdtemp(prefix='plan-audit-mutant-')
        path = os.path.join(tmp, 'plan_audit.py')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(mut))
        ok, total = run_suite(path, quiet=True)
        shutil.rmtree(tmp, ignore_errors=True)
        if ok == total:
            print('SURVIVED %s' % key)
            survived += 1
        else:
            print('KILLED %s (%d/%d cases failed)' % (key, total - ok, total))
    print('%d/%d mutants killed' % (len(MUTANTS) - survived, len(MUTANTS)))
    return 1 if survived else 0


def main():
    ap = argparse.ArgumentParser(description='Behavioural tests for plan_audit.py')
    ap.add_argument('--script', default=os.path.join(HERE, 'plan_audit.py'))
    ap.add_argument('--only')
    ap.add_argument('--mutation', action='store_true')
    args = ap.parse_args()
    script = os.path.abspath(args.script)
    if args.mutation:
        return mutation(script)
    ok, total = run_suite(script, args.only)
    print('%d/%d passed' % (ok, total))
    return 0 if ok == total and total else 1


if __name__ == '__main__':
    sys.exit(main())
