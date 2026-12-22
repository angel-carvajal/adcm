#!/usr/bin/env python3
"""session-lane-env-selftest - what session_workspace.py leaves in a hotfix lane folder (stdlib only).

Usage: python3 session-lane-env-selftest.py [--script PATH] [--only SUBSTR] [--keep]

Reuses the container fixture of session-workspace-selftest.py (loaded as a module; its cases are not run). The cases that compare with
0.30.0 take that release's scripts from git (commit OLD) and are SKIP where the commit cannot be read. Prints `PASS|FAIL|SKIP <case>`,
then `N/N passed`; exit 1 on any FAIL.
"""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('ws_selftest', os.path.join(HERE, 'session-workspace-selftest.py'))
ws = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ws)
Fx, need, sh, Skip, HF, REPOS = ws.Fx, ws.need, ws.sh, ws.Skip, ws.HF, ws.REPOS

OLD = 'ea0ea56'  # 0.30.0
SETTINGS = os.path.join('.claude', 'settings.local.json')
LANE_KEYS = {'model': 'fable', 'effortLevel': 'high'}
CASES = []


def case(prefix='sw-lane-', **kw):
    def add(fn):
        CASES.append((fn, prefix, kw or dict(ws.HF_CFG)))
        return fn
    return add


def read(path):
    with open(path, 'rb') as fh:
        return fh.read()


def lane(fx, *p):
    return fx.ws(HF, *p)


def run(fx, *args, session=HF, ok=True):
    code, out, err = fx.run('--session', session, *args)
    need(not ok or code == 0, '%s exit %s: %s %s' % (' '.join(args), code, out, err))
    return out + err if not ok else out


def env_lines(fx):
    return read(lane(fx, '.session-env')).decode().rstrip('\n').split('\n')


def sourced(fx, name):
    p = subprocess.run(['sh', '-c', '. ./.session-env; printf %s "$' + name + '"'], cwd=lane(fx), capture_output=True, text=True)
    need(p.returncode == 0, 'sourcing .session-env failed: %s' % p.stderr)
    return p.stdout


def settings(fx):
    return json.loads(read(lane(fx, SETTINGS)))


def put_settings(fx, text):
    with open(lane(fx, SETTINGS), 'w', encoding='utf-8') as fh:
        fh.write(text)


def files(folder):
    """{relative path: bytes} of the files session-workspace itself writes: the folder's own and every clone's settings, never `.git`."""
    out = {}
    for n in ['.session-env', 'SESSION-ENV.md', SETTINGS] + [os.path.join(r, SETTINGS) for r in REPOS]:
        if os.path.isfile(os.path.join(folder, n)):
            out[n] = read(os.path.join(folder, n))
    return out


def old_scripts(fx):
    """The session_workspace.py of 0.30.0 beside the siblings of that release, in a temp folder."""
    ls = subprocess.run(['git', '-C', HERE, 'ls-tree', '--name-only', OLD, '--', '.'], capture_output=True, text=True)
    names = [n for n in ls.stdout.split() if not n.endswith('-selftest.py') and n.endswith(('.py', '.tmpl'))]
    if 'session_workspace.py' not in names:
        raise Skip('commit %s is not readable here' % OLD)
    d = os.path.join(fx.tmp, 'old-scripts')
    os.makedirs(d)
    for n in names:
        with open(os.path.join(d, n), 'wb') as fh:
            fh.write(subprocess.run(['git', '-C', HERE, 'show', '%s:./%s' % (OLD, n)], capture_output=True, check=True).stdout)
    return os.path.join(d, 'session_workspace.py')


# ---------------------------------------------------------------- the env file
@case()
def lane_env_names_the_kind_and_the_shared_brain(fx):
    run(fx, '--create', '--apply')
    need(env_lines(fx)[-2:] == ['SESSION_KIND=hotfix', "SESSION_BRAIN='%s'" % fx.brain], 'tail: %s' % env_lines(fx))
    need(env_lines(fx)[-3].startswith('SESSION_PREVIEW='), 'the new keys come after the existing ones')
    need(sourced(fx, 'SESSION_BRAIN') == fx.brain and sourced(fx, 'SESSION_KIND') == 'hotfix', 'sourced values')
    need(os.path.samefile(fx.brain, lane(fx, REPOS[0], 'ai-brain')), 'it is the brain the clones link to')
    doc = read(lane(fx, 'SESSION-ENV.md')).decode()
    need('| SESSION_KIND | hotfix (' in doc and '| SESSION_BRAIN | %s (' % fx.brain in doc and 'SESSION_MODULE' not in doc, doc)
    need('env: .session-env ok' in run(fx, '--status'), 'status')


@case(prefix='sw lane ')
def a_space_in_the_path_survives_the_shell(fx):
    run(fx, '--create', '--apply')
    need(' ' in fx.brain and sourced(fx, 'SESSION_BRAIN') == fx.brain, 'sourced: %r' % sourced(fx, 'SESSION_BRAIN'))


@case(prefix="sw-o'lane-")
def a_quote_in_the_path_is_refused_and_nothing_is_created(fx):
    for mode in (('--create',), ('--create', '--apply')):
        code, out, err = fx.run('--session', HF, *mode)
        need(code == 1 and 'session-workspace: SESSION_BRAIN value' in err and 'single quote' in err, '%s %s %s' % (code, out, err))
        need('Traceback' not in err and not os.path.exists(lane(fx)), 'traceback or a folder: %s' % err)


@case()
def a_module_brain_gives_the_documents_root_and_the_module(fx):
    docs, mod = fx.brain, 'modules/billing'
    os.makedirs(os.path.join(docs, mod))
    for n in ('task.md', 'execute.md', 'timeframe-plan.md'):
        sh(docs, 'git', 'mv', n, os.path.join(mod, n))
    sh(docs, 'git', 'commit', '-q', '-m', 'module layout')
    sh(docs, 'git', 'push', '-q')
    for r in REPOS:
        lnk = os.path.join(fx.projects, r, 'ai-brain')
        os.unlink(lnk)
        os.symlink('../../ai/ai-brain/' + mod, lnk)
    run(fx, '--module', mod, '--create', '--apply')
    tail = ["SESSION_BRAIN='%s'" % docs, "SESSION_MODULE='%s'" % mod]
    need(env_lines(fx)[-2:] == tail and sourced(fx, 'SESSION_MODULE') == mod, 'tail: %s' % env_lines(fx))
    need('| SESSION_MODULE | %s (' % mod in read(lane(fx, 'SESSION-ENV.md')).decode(), 'SESSION-ENV.md')
    fx.brain = os.path.join(docs, mod)  # the module folder as --brain, no --module: the same two values
    need(run(fx, '--repair').rstrip().endswith('repair: nothing to change'), 'repair from the module folder')


def planner_clone(fx):
    d = os.path.join(fx.projects, 'Acme-Planner', 'ai-brain')
    sh(fx.tmp, 'git', 'clone', '-q', os.path.join(fx.tmp, 'remotes', 'brain.git'), d)
    for k, v in (('user.name', 'Acme Dev'), ('user.email', 'dev@acme.example'), ('adcm.root', fx.projects), ('adcm.projectRoot', fx.proj)):
        sh(d, 'git', 'config', k, v)
    return d


@case()
def a_run_with_the_planner_clone_still_names_the_shared_brain(fx):
    shared, fx.brain = fx.brain, planner_clone(fx)
    run(fx, '--create', '--apply')
    need(env_lines(fx)[-1] == "SESSION_BRAIN='%s'" % shared, 'tail: %s' % env_lines(fx))


@case()
def a_planner_clone_with_no_link_to_the_shared_brain_is_refused(fx):
    fx.brain = planner_clone(fx)
    for r in REPOS:
        os.unlink(os.path.join(fx.projects, r, 'ai-brain'))
    code, out, err = fx.run('--session', HF, '--create', '--apply')
    need(code == 1 and "is the planner's clone" in err and 'Traceback' not in err and not os.path.exists(lane(fx)), '%s %s %s' % (code, out, err))


def brain_copy(fx, name, repos):
    """A copy of the brain beside it, with the `ai-brain` link of `repos` re-pointed at it."""
    d = os.path.join(os.path.dirname(fx.brain), name)  # beside it: the project root stays where the plan looks for it
    shutil.copytree(fx.brain, d, symlinks=True)
    for r in repos:
        lnk = os.path.join(fx.projects, r, 'ai-brain')
        os.unlink(lnk)
        os.symlink(d, lnk)
    return d


@case()
def links_at_different_brains_are_refused(fx):
    other = brain_copy(fx, 'other-brain', REPOS[1:2])
    code, out, err = fx.run('--session', HF, '--create', '--apply')
    need(code == 1 and 'point at different brains' in err and other in err and fx.brain in err, '%s %s %s' % (code, out, err))
    need('Traceback' not in err and not os.path.exists(lane(fx)), 'traceback or a folder: %s' % err)


@case()
def a_newline_or_control_character_in_the_brain_path_is_refused(fx):
    base = fx.brain
    for name in ('br\nain', 'br\x01ain'):
        fx.brain = base
        fx.brain = brain_copy(fx, name, REPOS)
        code, out, err = fx.run('--session', HF, '--create', '--apply')
        need(code == 1 and 'session-workspace: SESSION_BRAIN value' in err and 'control character' in err, '%r: %s %s %s' % (name, code, out, err))
        need('Traceback' not in err and not os.path.exists(lane(fx)), 'traceback or a folder: %s' % err)


# ---------------------------------------------------------------- dev and planner folders do not change
def same_as_old(fx, session):
    new, fx.script = fx.script, old_scripts(fx)
    run(fx, '--create', '--apply', session=session)
    before = files(fx.ws(session))
    run(fx, '--remove', '--apply', session=session)
    fx.script = new
    run(fx, '--create', '--apply', session=session)
    need(before and files(fx.ws(session)) == before, 'the %s folder differs from 0.30.0: %s / %s' % (session, before, files(fx.ws(session))))
    need(run(fx, '--repair', session=session).rstrip().endswith('repair: nothing to change'), 'repair must find nothing')


@case()
def a_dev_folder_is_byte_identical_to_0_30_0(fx):
    same_as_old(fx, 'Acme-Dev2')


@case(**ws.PCFG)
def a_planner_folder_is_byte_identical_to_0_30_0(fx):
    same_as_old(fx, ws.PLANNER[0])


# ---------------------------------------------------------------- model and effort
@case()
def settings_carry_model_and_effort_and_keep_what_is_there(fx):
    out = run(fx, '--create')
    need('would set model fable, effortLevel high in %s' % os.path.join(HF, SETTINGS) in out, 'the dry run must list it: %s' % out)
    run(fx, '--create', '--apply')
    need(settings(fx) == dict(LANE_KEYS, autoMemoryDirectory=fx.memory_dir(fx.proj)), 'settings: %s' % settings(fx))
    put_settings(fx, json.dumps({'model': 'opus', 'other': 1}))
    out = run(fx, '--repair')
    need('would set effortLevel high' in out and settings(fx) == {'model': 'opus', 'other': 1}, 'dry repair: %s' % out)
    run(fx, '--repair', '--apply')
    need(settings(fx) == {'model': 'opus', 'other': 1, 'effortLevel': 'high', 'autoMemoryDirectory': fx.memory_dir(fx.proj)}, settings(fx))
    put_settings(fx, json.dumps(dict(settings(fx), effortLevel='low')))
    need(run(fx, '--repair', '--apply').rstrip().endswith('repair: nothing to change') and settings(fx)['effortLevel'] == 'low', 'overwritten')
    put_settings(fx, 'not json')
    out = run(fx, '--repair', '--apply')
    need('model and effort left out' in out and read(lane(fx, SETTINGS)) == b'not json', 'invalid settings: %s' % out)


@case(empty_memory=True, **ws.HF_CFG)
def settings_are_written_without_a_memory_target(fx):
    out = run(fx, '--create', '--apply')
    need('memory link left out' in out and settings(fx) == LANE_KEYS, '%s %s' % (out, settings(fx)))
    os.remove(lane(fx, SETTINGS))
    run(fx, '--repair', '--apply')
    need(settings(fx) == LANE_KEYS, 'repair: %s' % settings(fx))


@case(empty_memory=True, **ws.HF_CFG)
def the_template_decides_the_keys(fx):
    d = os.path.join(fx.tmp, 'scripts')
    shutil.copytree(os.path.dirname(fx.script), d, ignore=shutil.ignore_patterns('__pycache__', '*-selftest.py'))
    fx.script = os.path.join(d, os.path.basename(fx.script))
    tmpl = os.path.join(d, 'hotfix-prompt.tmpl')
    for first, want in (('LAUNCH: /model opus · /effort max\n', {'model': 'opus'}), ('no launch line\n', None), (None, None)):
        if first is None:
            os.remove(tmpl)
        else:
            with open(tmpl, 'w', encoding='utf-8') as fh:
                fh.write(first)
        out = run(fx, '--create', '--apply')
        if want:
            need(settings(fx) == want, '%r: %s' % (first, settings(fx)))
        else:
            need('model and effort left out' in out and not os.path.exists(lane(fx, SETTINGS)), '%r: %s' % (first, out))
        run(fx, '--remove', '--apply')


# ---------------------------------------------------------------- migration
@case()
def a_0_30_0_lane_repaired_equals_a_new_one_and_can_be_removed(fx):
    new, fx.script = fx.script, old_scripts(fx)
    run(fx, '--create', '--apply')
    need('SESSION_KIND' not in read(lane(fx, '.session-env')).decode() and 'model' not in settings(fx), 'not a 0.30.0 lane')
    fx.script = new
    need('env: .session-env differs from the plan' in run(fx, '--status'), 'status must ask for the repair')
    before = fx.snapshot()
    out = run(fx, '--repair')
    need('would write %s/.session-env' % HF in out and 'would set model fable' in out and fx.snapshot() == before, 'dry repair: %s' % out)
    run(fx, '--repair', '--apply')
    repaired = files(lane(fx))
    need('env: .session-env ok' in run(fx, '--status'), 'status after the repair')
    run(fx, '--remove', '--apply')
    need(not os.path.exists(lane(fx)), 'a repaired lane was not removed')
    run(fx, '--create', '--apply')
    fresh = files(lane(fx))
    for n in ('.session-env', 'SESSION-ENV.md'):
        need(repaired[n] == fresh[n], '%s differs: %s / %s' % (n, repaired[n], fresh[n]))
    need(json.loads(repaired[SETTINGS]) == json.loads(fresh[SETTINGS]), 'settings differ: %s / %s' % (repaired[SETTINGS], fresh[SETTINGS]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--script', default=os.path.join(HERE, 'session_workspace.py'))
    ap.add_argument('--only')
    ap.add_argument('--keep', action='store_true')
    args = ap.parse_args()
    passed = total = skipped = 0
    for fn, prefix, kw in CASES:
        if args.only and args.only not in fn.__name__:
            continue
        total += 1
        tmp = os.path.realpath(tempfile.mkdtemp(prefix=prefix))
        try:
            fn(Fx(os.path.abspath(args.script), tmp, **kw))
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
    print('%d/%d passed%s' % (passed, total, ' · %d SKIP' % skipped if skipped else ''))
    return 0 if passed + skipped == total else 1


if __name__ == '__main__':
    sys.exit(main())
