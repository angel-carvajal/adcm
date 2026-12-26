#!/usr/bin/env python3
"""session-lane-env-selftest - what session_workspace.py leaves in a hotfix lane folder (stdlib only).

Usage: python3 session-lane-env-selftest.py [--script PATH] [--only SUBSTR] [--keep]

Reuses the container fixture of session-workspace-selftest.py (loaded as a module; its cases are not run). The cases that compare with
0.30.0 take that release's scripts from git (commit OLD) and are SKIP where the commit cannot be read. Every run of a script has HOME
inside the fixture; the suite fails when the real lane registry was created or modified while it ran. Prints `PASS|FAIL|SKIP <case>`,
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
REGISTRY = os.path.join('.config', 'adcm-toolkits', 'hotfix-lanes.json')
CASES = []


def case(prefix='sw-lane-', **kw):
    def add(fn):
        CASES.append((fn, prefix, kw or dict(ws.HF_CFG)))
        return fn
    return add


def capital(name):
    """The 0.30.0 spelling of a fixture session (acme-dev2 -> Acme-Dev2): the only names that release reads."""
    return '-'.join(x.capitalize() for x in name.split('-')) if name.startswith('acme-') else name


def legacy_cfg(cfg):
    """A fixture config with every session name capitalised, for the cases that start from the 0.30.0 scripts."""
    out = dict(cfg, sessions=[(capital(s[0]),) + s[1:] for s in cfg['sessions']],
               waves=[(w, g, capital(s)) + tuple(rest) for w, g, s, *rest in ws.WAVES])
    if cfg.get('env_rows'):
        out['env_rows'] = [(capital(r[0]),) + r[1:] for r in cfg['env_rows']]
    return out


def lower_names(fx):
    """Rename every capitalised session of the fixture brain to lowercase, and commit it."""
    for n in ('task.md', 'execute.md'):
        p = os.path.join(fx.brain, n)
        text = read(p).decode()
        for s in list(ws.HF_SESSIONS):
            text = text.replace(capital(s[0]), s[0])
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write(text)
    sh(fx.brain, 'git', 'commit', '-q', '-am', 'lowercase sessions')
    sh(fx.brain, 'git', 'push', '-q')


def hf_of(fx):
    return getattr(fx, 'hf', HF)


def read(path):
    with open(path, 'rb') as fh:
        return fh.read()


def lane(fx, *p):
    return fx.ws(hf_of(fx), *p)


def run(fx, *args, session=None, ok=True):
    code, out, err = fx.run('--session', session or hf_of(fx), *args)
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


def registry(fx):
    return os.path.join(fx.home, REGISTRY)


def lanes(fx):
    return json.loads(read(registry(fx)))['lanes']


def put_registry(fx, text):
    """The fixture's registry with this text (a dict: its lanes), as a 0600 regular file."""
    path = registry(fx)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.lexists(path):
        os.remove(path)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps({'version': 1, 'lanes': text}) if isinstance(text, dict) else text)
    os.chmod(path, 0o600)


def real_registry():
    """What the REAL home holds at the registry's path: the suites take it before and after and require it unchanged."""
    path = os.path.join(os.path.expanduser('~'), REGISTRY)
    if not os.path.lexists(path):
        return 'absent'
    st = os.lstat(path)
    return (st.st_mode, st.st_ino, st.st_size, st.st_mtime_ns, read(path) if os.path.isfile(path) else None)


# ---------------------------------------------------------------- the lane registry
def entry(fx):
    return {'session': hf_of(fx), 'brain': fx.brain, 'module': None}


@case()
def create_registers_the_lane_and_the_dry_run_writes_nothing(fx):
    out = run(fx, '--create')
    need('would register the lane in %s' % registry(fx) in out and not os.path.lexists(registry(fx)), 'dry create: %s' % out)
    run(fx, '--create', '--apply')
    need(lanes(fx) == {lane(fx): entry(fx)} and json.loads(read(registry(fx)))['version'] == 1, 'entry: %s' % read(registry(fx)))
    need(os.stat(registry(fx)).st_mode & 0o777 == 0o600, 'file mode')
    need(os.stat(os.path.dirname(registry(fx))).st_mode & 0o777 == 0o700, 'folder mode')
    need(os.listdir(os.path.dirname(registry(fx))) == ['hotfix-lanes.json'], 'a temp file was left')
    need('lane registry' not in run(fx, '--status'), 'status of a registered lane')
    need(run(fx, '--repair', '--apply').rstrip().endswith('repair: nothing to change'), 'repair of a registered lane')


@case()
def repair_adds_or_updates_the_entry_and_keeps_the_others(fx):
    run(fx, '--create', '--apply')
    other = {'/elsewhere/acme-hotfix': {'session': HF, 'brain': '/elsewhere/brain', 'module': 'modules/x'}}
    for have, why in (({}, 'the lane is not registered'),
                      ({lane(fx): dict(entry(fx), brain='/elsewhere/brain')}, 'the entry of the lane differs'),
                      ({lane(fx): dict(entry(fx), session='acme-other')}, 'the entry of the lane differs'),
                      ({lane(fx): dict(entry(fx), module='modules/x')}, 'the entry of the lane differs')):
        put_registry(fx, dict(other, **have))
        need('lane registry: %s (run --repair --apply)' % why in run(fx, '--status'), 'status: %s' % why)
        before = read(registry(fx))
        out = run(fx, '--repair')
        need('would register the lane in' in out and read(registry(fx)) == before, 'dry repair: %s' % out)
        run(fx, '--repair', '--apply')
        need(lanes(fx) == dict(other, **{lane(fx): entry(fx)}), '%s: %s' % (why, lanes(fx)))


@case()
def remove_unregisters_the_lane_only(fx):
    other = {'/elsewhere/acme-hotfix': {'session': HF, 'brain': '/elsewhere/brain', 'module': None}}
    put_registry(fx, other)
    run(fx, '--create', '--apply')
    before = read(registry(fx))
    out = run(fx, '--remove')
    need('would unregister the lane from %s' % registry(fx) in out and read(registry(fx)) == before, 'dry remove: %s' % out)
    run(fx, '--remove', '--apply')
    need(not os.path.exists(lane(fx)) and lanes(fx) == other, 'after remove: %s' % lanes(fx))
    run(fx, '--create', '--apply')
    shutil.rmtree(lane(fx))  # deleted by hand: --remove still drops the entry
    run(fx, '--remove', '--apply')
    need(lanes(fx) == other, 'a folder deleted by hand: %s' % lanes(fx))


@case()
def a_refused_remove_keeps_the_entry(fx):
    run(fx, '--create', '--apply')
    with open(lane(fx, 'mine.txt'), 'w', encoding='utf-8') as fh:
        fh.write('x\n')
    code = fx.run('--session', HF, '--remove', '--apply')[0]
    need(code == 1 and lanes(fx) == {lane(fx): entry(fx)}, 'refused: %s %s' % (code, lanes(fx)))


@case()
def a_registry_that_cannot_be_trusted_is_not_overwritten(fx):
    run(fx, '--create', '--apply')
    target = os.path.join(fx.tmp, 'target.json')

    def symlink():
        put_registry(fx, {})
        os.replace(registry(fx), target)
        os.symlink(target, registry(fx))

    def group_writable():
        put_registry(fx, {})
        os.chmod(registry(fx), 0o620)

    for spoil in (lambda: put_registry(fx, 'not json'), lambda: put_registry(fx, '{"version": 2, "lanes": {}}'),
                  lambda: put_registry(fx, '{"version": 1}'), lambda: put_registry(fx, '[]'), symlink, group_writable):
        spoil()
        before = (read(registry(fx)), os.lstat(registry(fx)).st_mode)
        for mode in (('--repair', '--apply'), ('--remove',)):
            code, out, err = fx.run('--session', HF, *mode)
            need(code == 1 and 'warning: lane registry %s left untouched' % registry(fx) in out and 'Traceback' not in err,
                 '%s %s: %s %s %s' % (mode, before, code, out, err))
            need((read(registry(fx)), os.lstat(registry(fx)).st_mode) == before, 'overwritten: %s' % (before,))
        need('cannot be used' in run(fx, '--status'), 'status')


@case()
def a_dev_folder_never_touches_the_registry(fx):
    for mode in (('--create', '--apply'), ('--repair', '--apply'), ('--status',), ('--remove', '--apply')):
        out = run(fx, *mode, session='acme-dev2')
        need('registr' not in out and not os.path.lexists(registry(fx)), '%s: %s' % (mode, out))


@case(**ws.PCFG)
def a_planner_folder_never_touches_the_registry(fx):
    for mode in (('--create', '--apply'), ('--repair', '--apply'), ('--status',), ('--remove', '--apply')):
        out = run(fx, *mode, session=ws.PLANNER[0])
        need('registr' not in out and not os.path.lexists(registry(fx)), '%s: %s' % (mode, out))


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
    d = os.path.join(fx.projects, 'acme-planner', 'ai-brain')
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
    """A folder 0.30.0 made under a legacy name: the current script finds nothing to repair and leaves its files as they are, and its
    own --create into that folder, emptied, writes the same bytes."""
    new, fx.script = fx.script, old_scripts(fx)
    run(fx, '--create', '--apply', session=session)
    before = files(fx.ws(session))
    fx.script = new
    need(run(fx, '--repair', '--apply', session=session).rstrip().endswith('repair: nothing to change'), 'repair must find nothing')
    need(before and files(fx.ws(session)) == before, 'the %s folder differs from 0.30.0: %s / %s' % (session, before, files(fx.ws(session))))
    run(fx, '--remove', '--apply', session=session)
    os.makedirs(os.path.join(fx.ws(session), '.claude'))  # an existing folder may keep its legacy name
    run(fx, '--create', '--apply', session=session)
    need(files(fx.ws(session)) == before, 'a new %s folder differs from 0.30.0: %s / %s' % (session, before, files(fx.ws(session))))


@case(**legacy_cfg(ws.HF_CFG))
def a_dev_folder_is_byte_identical_to_0_30_0(fx):
    same_as_old(fx, 'Acme-Dev2')


@case(**legacy_cfg(ws.PCFG))
def a_planner_folder_is_byte_identical_to_0_30_0(fx):
    same_as_old(fx, capital(ws.PLANNER[0]))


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
@case(**legacy_cfg(ws.HF_CFG))
def a_0_30_0_lane_repaired_equals_a_new_one_and_can_be_removed(fx):
    fx.hf = capital(HF)
    new, fx.script = fx.script, old_scripts(fx)
    run(fx, '--create', '--apply')
    need('SESSION_KIND' not in read(lane(fx, '.session-env')).decode() and 'model' not in settings(fx), 'not a 0.30.0 lane')
    fx.script = new
    need('env: .session-env differs from the plan' in run(fx, '--status'), 'status must ask for the repair')
    need(not os.path.lexists(registry(fx)), '0.30.0 registers nothing')
    before = fx.snapshot()
    out = run(fx, '--repair')
    need('would register the lane in' in out, 'dry repair must list the registration: %s' % out)
    need('would write %s/.session-env' % hf_of(fx) in out and 'would set model fable' in out and fx.snapshot() == before, 'dry repair: %s' % out)
    run(fx, '--repair', '--apply')
    repaired, registered = files(lane(fx)), lanes(fx)
    need(registered == {lane(fx): entry(fx)}, 'repaired lane not registered: %s' % registered)
    need('env: .session-env ok' in run(fx, '--status'), 'status after the repair')
    run(fx, '--remove', '--apply')
    need(not os.path.exists(lane(fx)), 'a repaired lane was not removed')
    lower_names(fx)  # a new lane is lowercase only: the same plan with the table renamed
    fx.hf = HF
    run(fx, '--create', '--apply')
    fresh = {n: v.lower() for n, v in files(lane(fx)).items()}
    repaired = {n: v.lower() for n, v in repaired.items()}
    need({k.lower(): dict(v, session=v['session'].lower(), brain=v['brain']) for k, v in registered.items()}
         == {k.lower(): v for k, v in lanes(fx).items()}, 'the entry of a new lane differs: %s / %s' % (registered, lanes(fx)))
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
    home = real_registry()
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
    untouched = real_registry() == home
    if not untouched:
        print('FAIL the real lane registry was created or modified by this run')
    print('%d/%d passed%s' % (passed, total, ' · %d SKIP' % skipped if skipped else ''))
    return 0 if passed + skipped == total and untouched else 1


if __name__ == '__main__':
    sys.exit(main())
