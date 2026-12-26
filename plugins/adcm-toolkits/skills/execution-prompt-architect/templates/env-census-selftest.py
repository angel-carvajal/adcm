#!/usr/bin/env python3
"""env-census-selftest - behavioural tests for env_census.py (stdlib only).

Usage: python3 env-census-selftest.py [--script PATH] [--only SUBSTR] [--keep] [--mutation]

One temp container per case: `ai/ai-brain` (the session-plan fixture, three sessions, two milestones) and
`projects/` with git repos built per case. Every subprocess runs with HOME pointed at a temp dir. Prints
`PASS|FAIL <case>`, then `N/N passed`; exit 1 on any FAIL. --keep leaves the temp dirs; --mutation is accepted and skipped.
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
SESSIONS = [('acme-dev1', 'Base', 'acme-api, acme-web', 'main', 'acme'),
            ('acme-dev2', 'Quoter', 'acme-api, acme-web', 'own', 'acme-quoter'),
            ('acme-dev3', 'Search', 'acme-api, acme-web', 'own', 'acme-search')]
MILESTONES = [('H1', 'Base', 'W1 merged'), ('H2', 'Modules', 'W2, W3 merged')]
WAVES = [('W1', '✅', 'acme-dev1', 'H1', '—', 1), ('W2', '☐', 'acme-dev2', 'H2', 'W1', 1),
         ('W3', '☐', 'acme-dev3', 'H2', 'W1', 1)]
IGNORE_LINE = '> **Env census ignore:** `acme-web/legacy/**`\n'

API = {
    'supabase/config.toml': '# Local stack\nproject_id = "acme"\n\n[api]\nport = 54321\n\n[db]\nport = 54322\n'
                            'shadow_port = 54320\n\n[studio]\nport = 54323\n',
    'scripts/db-reset.sh': '#!/bin/sh\n# old address: http://localhost:54321\n'
                           "psql postgresql://postgres:postgres@127.0.0.1:54322/postgres -c 'select 1'\n"
                           'docker exec supabase_db_acme pg_dump > dump.sql\n'
                           'DB_PORT=${SESSION_DB_PORT:-54322}\n'
                           'supabase start --port 54321 # session-env: base\n',
    'src/client.ts': "export const url = 'https://acme.supabase.co'\nexport const ref = 'acme'\n",
    'src/base.ts': "// session-env: base\nexport const local = 'http://localhost:54321'\n",
    'README.md': 'Open http://localhost:54321 to start.\n',
    '.env.example': 'SUPABASE_URL=http://localhost:54321\n',
    'fixtures/data.json': '{"url": "http://localhost:54321"}\n',
    'package-lock.json': '{"resolved": "http://localhost:54321/x"}\n',
    'node_modules/x/index.js': "module.exports = 'http://localhost:54321'\n",
    'docs/setup.sh': 'curl http://localhost:54321\n',
    'config/prod.env': 'URL=http://localhost:54321\n',
}
WEB = {
    'e2e/login.spec.ts': "test('login', async ({ page }) => {\n  await page.goto('http://localhost:3000/login')\n})\n",
    'playwright.config.ts': "export default { webServer: { command: 'npm run dev', url: 'http://127.0.0.1:3000' } }\n",
    'docker-compose.yml': 'services:\n  redis:\n    image: redis:7\n    container_name: acme-redis\n    ports:\n      - "6379:6379"\n',
    'scripts/redis.sh': 'docker exec acme-redis redis-cli -p 6379 ping\n',
    'tests/api.test.ts': "const timeout = 6379\nfetch('https://acme-redis.example.com')\n",
    'legacy/old.sh': 'curl http://localhost:3000\n',
    'package.json': '{\n  "scripts": {\n    "dev": "next dev --port 3000",\n    "e2e": "wait-on http://localhost:3000 && playwright test"\n  }\n}\n',
}
EXPECTED = {'acme-api/supabase/config.toml': (5, 'stack'), 'acme-api/scripts/db-reset.sh': (2, 'script'),
            'acme-web/docker-compose.yml': (2, 'stack'), 'acme-web/e2e/login.spec.ts': (1, 'e2e'),
            'acme-web/package.json': (2, 'script'), 'acme-web/playwright.config.ts': (1, 'e2e'),
            'acme-web/scripts/redis.sh': (1, 'script')}
LINE_RX = r'> \*\*Env census:\*\* %d hits · %d files · stack %s · \d{4}-\d\d-\d\d'

spec = importlib.util.spec_from_file_location('plan_selftest', os.path.join(HERE, 'session-plan-selftest.py'))
plan_st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan_st)
GIT_ENV = {'PATH': os.environ.get('PATH', ''), 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1', 'LC_ALL': 'C'}


def sh(cwd, *args):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=GIT_ENV)
    if p.returncode:
        raise RuntimeError('%s failed: %s' % (' '.join(args), p.stderr.strip()))
    return p.stdout.strip()


def need(cond, msg):
    if not cond:
        raise AssertionError(msg)


def write(base, files):
    for rel, text in files.items():
        p = os.path.join(base, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as fh:
            fh.write(text)


class Fx:
    def __init__(self, script, tmp, repos):
        self.script, self.tmp = script, tmp
        self.root = os.path.join(tmp, 'c')
        self.home = os.path.join(tmp, 'home')
        self.projects = os.path.join(self.root, 'projects')
        os.makedirs(self.home)
        self.brain = plan_st.make(self.root, waves=WAVES, sessions=SESSIONS, milestones=MILESTONES, clones=())
        ex = os.path.join(self.brain, 'execute.md')
        text = open(ex, encoding='utf-8').read()
        with open(ex, 'w', encoding='utf-8') as fh:
            fh.write(re.sub(r'(> \*\*Max sessions:\*\* \d+\n)', lambda m: m.group(1) + IGNORE_LINE, text, count=1))
        for name, files in repos.items():
            self.repo(name, files)

    def repo(self, name, files):
        path = os.path.join(self.projects, name)
        os.makedirs(path)
        write(path, files)
        sh(path, 'git', 'init', '-q', '-b', 'main')
        sh(path, 'git', 'config', 'user.name', 'Acme Dev')
        sh(path, 'git', 'config', 'user.email', 'dev@acme.example')
        sh(path, 'git', 'add', '-A')
        sh(path, 'git', 'commit', '-q', '-m', 'seed')
        return path

    def run(self, *args):
        env = {'PATH': os.environ.get('PATH', ''), 'HOME': self.home, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
        p = subprocess.run([sys.executable, '-B', self.script, '--brain', self.brain] + list(args), capture_output=True,
                           text=True, env=env)
        return p.returncode, p.stdout, p.stderr

    def census(self, *args):
        code, out, err = self.run('--json', *args)
        need(code == 0, 'census exit %s: %s' % (code, err))
        return json.loads(out)

    def snapshot(self):
        out = {}
        for d, dirs, files in os.walk(self.tmp):
            for n in files:
                p = os.path.join(d, n)
                out[p] = hashlib.sha256(open(p, 'rb').read()).hexdigest()
        return out


CASES, CONFIG = [], {}


def case(repos):
    def deco(fn):
        CASES.append(fn)
        CONFIG[fn.__name__] = repos
        return fn
    return deco


STACK = {'acme-api': API, 'acme-web': WEB}
NO_STACK = {'acme-web': {'e2e/home.spec.ts': "await page.goto('http://localhost:3000/')\n", 'README.md': 'x\n'}}


@case(STACK)
def stack_fixture_gives_expected_hits(fx):
    c = fx.census()
    got = {f['file']: (f['hits'], f['kind']) for f in c['files']}
    need(got == EXPECTED, 'files: %s' % got)
    need(c['stack'] == 'supabase' and c['base_id'] == 'acme', 'stack %s base %s' % (c['stack'], c['base_id']))
    need(c['declared']['ports'] == ['3000', '6379', '54320', '54321', '54322', '54323'], 'ports %s' % c['declared']['ports'])
    need(c['declared']['container_names'] == ['acme-redis'], 'container names %s' % c['declared']['container_names'])
    vals = {f['file']: f['values'] for f in c['files']}
    need(vals['acme-api/scripts/db-reset.sh'] == ['127.0.0.1:54322', 'supabase_db_acme'], 'db-reset values %s' % vals)
    need(vals['acme-web/scripts/redis.sh'] == ['6379', 'acme-redis'] or vals['acme-web/scripts/redis.sh'] == ['acme-redis', '6379'],
         'redis values %s' % vals['acme-web/scripts/redis.sh'])
    need('project_id acme' in vals['acme-api/supabase/config.toml'], 'project_id not reported')
    need(re.fullmatch(LINE_RX % (14, 7, 'supabase'), c['line']), 'line %r' % c['line'])
    code, out, _ = fx.run()
    need(code == 0 and '| File | Hits | Values | Kind |' in out, 'text table missing: %s' % out)
    need('| acme-web/e2e/login.spec.ts | 1 | localhost:3000 | e2e |' in out, 'e2e row missing: %s' % out)
    need(re.search(LINE_RX % (14, 7, 'supabase'), out.strip().split('\n')[-1]), 'last line must be the census line')


@case(STACK)
def fallback_marker_and_comment_lines_are_not_counted(fx):
    c = fx.census()
    need(c['exempt'] == {'session_var': 1, 'marker_lines': 1, 'marker_files': 1, 'ignored_files': 1}, 'exempt %s' % c['exempt'])
    need([(x['file'], x['line']) for x in c['comments']] == [('acme-api/scripts/db-reset.sh', 2)], 'comments %s' % c['comments'])
    files = {f['file'] for f in c['files']}
    for f in ('acme-api/src/client.ts', 'acme-api/src/base.ts', 'acme-web/tests/api.test.ts', 'acme-web/legacy/old.sh'):
        need(f not in files, '%s must not be counted' % f)
    code, out, _ = fx.run()
    need('comment-only lines (not counted): 1' in out and 'not counted: 1 SESSION_' in out, 'apart report: %s' % out)


@case(STACK)
def skipped_and_untracked_files_never_count(fx):
    write(os.path.join(fx.projects, 'acme-api'), {'scripts/local.sh': 'curl http://localhost:54321\n'})
    c = fx.census()
    files = {f['file'] for f in c['files']}
    for f in ('README.md', '.env.example', 'fixtures/data.json', 'package-lock.json', 'node_modules/x/index.js',
              'docs/setup.sh', 'scripts/local.sh', 'config/prod.env'):
        need('acme-api/' + f not in files, '%s counted' % f)
    need(c['hits'] == 14, 'hits %s' % c['hits'])


@case(STACK)
def env_files_are_never_opened(fx):
    spec_ = importlib.util.spec_from_file_location('env_census_probe', fx.script)
    mod = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(mod)
    opened = []

    def probe(path, *a, **k):
        opened.append(os.path.basename(str(path)))
        return open(path, *a, **k)
    mod.open = probe
    c = mod.census(fx.brain, None, None)
    need(c['hits'] == 14 and opened, 'probe census: %s hits, %d opened' % (c['hits'], len(opened)))
    need(not [n for n in opened if n.startswith('.env') or n.endswith('.env')], 'an .env file was opened: %s' % opened)


@case(STACK)
def expect_zero_fails_with_hits(fx):
    code, out, _ = fx.run('--expect-zero')
    need(code == 1 and '14 hits' in out, 'expect-zero with hits: %s %s' % (code, out))
    code, _, _ = fx.run()
    need(code == 0, 'plain census must exit 0')


@case(NO_STACK)
def zero_hits_pass_expect_zero(fx):
    web = os.path.join(fx.projects, 'acme-web')
    write(web, {'e2e/home.spec.ts': "await page.goto(process.env.SESSION_BASE_URL ?? 'http://localhost:3000/')\n"})
    sh(web, 'git', 'commit', '-q', '-am', 'session env')
    code, out, _ = fx.run('--expect-zero')
    need(code == 0 and re.search(LINE_RX % (0, 0, 'none'), out), 'zero hits: %s %s' % (code, out))


@case(NO_STACK)
def no_stack_gives_stack_none_and_no_wave(fx):
    c = fx.census()
    need(c['stack'] == 'none' and c['hits'] == 1 and c['wave'] is None, 'no stack: %s' % c)
    need(re.fullmatch(LINE_RX % (1, 1, 'none'), c['line']), 'line %r' % c['line'])
    code, out, _ = fx.run('--wave')
    need(code == 0 and 'no environment wave needed' in out and 'Env wave' not in out, 'wave: %s' % out)


@case(STACK)
def wave_is_ready_with_a_stack_and_hits(fx):
    code, out, _ = fx.run('--wave')
    need(code == 0, 'wave exit %s' % code)
    need('| ☐ | **WENV-1** | T-WENV1-1 | — | — | main | acme-dev1 | H2 | — |' in out, 'task.md row: %s' % out)
    need('\n| **WENV-1** | T-WENV1-1 | — | — | main | acme-dev1 | H2 | — |\n' in out, 'execute.md row: %s' % out)
    need('| **WENV-1 — environment per session** | 2 |' not in out and '| **WENV-1 — environment per session** | 1 | 1 | — | acme-dev1 | H2 | — |' in out,
         'timeframe row: %s' % out)
    labels = [l for l in out.split('\n') if re.match(r'\[\d\] ', l)]
    need(len(labels) == 5 and 'task.md' in labels[0] and 'execute.md section 5' in labels[1] and 'timeframe-plan.md' in labels[2],
         'labels: %s' % labels)
    for f in EXPECTED:
        need('- `%s`' % f in out, 'scope misses %s' % f)
    need('GOAL:' in out and 'TASKS:' in out and 'SCOPE manifest' in out and 'DoD:' in out, 'section 7 content: %s' % out)
    need('env-census --brain <docs_dir> --expect-zero' in out and 'two local stacks run at the same time' in out, 'DoD: %s' % out)
    need('> **Env wave:** WENV-1' in out and re.search(LINE_RX % (14, 7, 'supabase'), out), 'lines: %s' % out)
    need(fx.census()['wave']['scope'] == sorted(EXPECTED), 'json scope')


@case(STACK)
def wave_id_is_first_free_wenv_and_id_overrides(fx):
    out = fx.run('--wave', '--id', 'W9')[1]
    need('**W9**' in out and 'T-W9-1' in out and '> **Env wave:** W9' in out, 'override: %s' % out)
    tk = os.path.join(fx.brain, 'task.md')
    text = open(tk, encoding='utf-8').read().replace('\n## Logbook', '| ☐ | **WENV-1** | T-WENV1-1 | — | — | main | acme-dev1 | H2 | — |\n\n## Logbook', 1)
    open(tk, 'w', encoding='utf-8').write(text)
    out = fx.run('--wave')[1]
    need('**WENV-2**' in out and 'T-WENV2-1' in out and '**WENV-1**' not in out, 'first free: %s' % out)
    ex = os.path.join(fx.brain, 'execute.md')
    text = open(ex, encoding='utf-8').read().replace('> **Max sessions:** 3\n', '> **Max sessions:** 3\n> **Env wave:** WENV-1\n', 1)
    open(ex, 'w', encoding='utf-8').write(text)
    code, out, _ = fx.run('--wave')
    need(code == 0 and 'already declared: WENV-1' in out and '| ☐ |' not in out and fx.census()['wave'] is None, 'declared: %s' % out)


FILEREFS = {'acme-api': {
    'docker-compose.yml': 'services:\n  web:\n    ports:\n      - "443:443"\n      - "80:80"\n      - "5432:5432"\n      - "3000:3000"\n',
    'src/a.ts': "log('at useThing.ts:443-452 and x.sql:80')\n",
    'src/b.py': 'report_limit = 3000\nsupportMax = 5432\n',
    'src/c.py': 'DB_PORT = 5432\ndbPort: 3000\n'}}


@case(FILEREFS)
def file_references_and_port_lookalikes_are_not_hits(fx):
    c = fx.census()
    got = {f['file']: f['values'] for f in c['files']}
    need(sorted(got) == ['acme-api/docker-compose.yml', 'acme-api/src/c.py'], 'files: %s' % got)
    need(sorted(got['acme-api/src/c.py']) == ['3000', '5432'], 'real port keys still hit: %s' % got)


NOT_LOCAL = {'acme-api': {
    'docker-compose.yml': 'services:\n  r:\n    container_name: acme-redis\n    ports:\n      - "6379:6379"\n'
                          '  p:\n    container_name: acme-prod-redis\n',
    'docker-compose.prod.yml': 'services:\n  r:\n    container_name: acme-redis\n    ports:\n      - "7000:7000"\n',
    'compose.staging.yml': 'services:\n  r:\n    ports:\n      - "7100:7100"\n',
    'docker-compose.monitoring.yml': 'services:\n  g:\n    ports:\n      - "9090:9090"\n',
    'scripts/x.sh': 'redis-cli -p 7000\nredis-cli --port 7100\nPORT=9090\nredis-cli -p 6379\n'}}


@case(NOT_LOCAL)
def prod_staging_deploy_compose_and_monitoring_are_not_local(fx):
    c = fx.census()
    got = {f['file'] for f in c['files']}
    need('acme-api/docker-compose.prod.yml' not in got and 'acme-api/compose.staging.yml' not in got
         and 'acme-api/docker-compose.monitoring.yml' not in got, 'not-local file counted: %s' % got)
    need(c['declared']['ports'] == ['6379'] and c['declared']['container_names'] == ['acme-redis'], 'declared: %s' % c['declared'])
    names = ' '.join(c['not_local'])
    need('docker-compose.prod.yml' in names and 'compose.staging.yml' in names and 'acme-prod-redis' in names, 'not_local: %s' % c['not_local'])
    need([v for f in c['files'] if f['file'].endswith('x.sh') for v in f['values']] == ['6379'], 'x.sh values: %s' % c['files'])
    need('not local' in fx.run()[1], 'text output must list "not local"')


DEV_PORTS = {'acme-web': {
    'vite.config.ts': 'export default { server: { port: 5173 } }\n',
    'package.json': '{\n  "scripts": {\n    "dev": "vite --port 5174",\n    "api": "PORT=4100 node x.js",\n    "srv": "serve -p 4200"\n  }\n}\n',
    'e2e/a.spec.ts': "await page.goto(':5173/x')\n",
    'scripts/w.sh': 'wait-on :4100\n',
    'src/app.ts': "const p = ':5173'\n"}}


@case(DEV_PORTS)
def dev_server_ports_count_as_declared_and_bare_ports_hit(fx):
    c = fx.census()
    need(c['declared']['ports'] == ['4100', '4200', '5173', '5174'], 'ports: %s' % c['declared']['ports'])
    got = {f['file']: f['hits'] for f in c['files']}
    need(got == {'acme-web/vite.config.ts': 1, 'acme-web/package.json': 3, 'acme-web/e2e/a.spec.ts': 1, 'acme-web/scripts/w.sh': 1}, 'hits: %s' % got)


@case(STACK)
def env_files_by_extension_are_skipped(fx):
    need(not [f for f in fx.census()['files'] if f['file'].endswith('.env')], 'a *.env file was counted')


@case(STACK)
def default_output_says_how_to_ignore_repos(fx):
    out = fx.run()[1]
    need('> **Env census ignore:**' in out.split('\n')[1], 'header line: %s' % out[:300])


@case(STACK)
def table_follows_the_default_rule(fx):
    code, out, _ = fx.run('--table')
    need(code == 0, 'table exit %s' % code)
    for row in ('| Session | Dev | Dev shift | Stack shift | Project id |', '| acme-dev1 | 1 | 0 | 0 | acme |',
                '| acme-dev2 | 2 | 100 | 1000 | acme-dev2 |', '| acme-dev3 | 3 | 200 | 2000 | acme-dev3 |'):
        need(row in out, '%r missing: %s' % (row, out))
    need(out.startswith('### Session environment'), 'heading')


@case(STACK)
def table_skips_the_planner_row(fx):
    p = os.path.join(fx.brain, 'execute.md')
    text = open(p, encoding='utf-8').read()
    need('\n### Milestones' in text, 'fixture has a Milestones table')
    with open(p, 'w', encoding='utf-8') as fh:
        fh.write(text.replace('\n### Milestones', '| acme-planner | Planning | — | planner | — |\n\n### Milestones', 1))
    need(fh.closed and 'acme-planner' in open(p, encoding='utf-8').read(), 'planner row written')
    code, out, err = fx.run('--table')
    need(code == 0 and 'acme-planner' not in out, 'no planner row in the table: %s %s' % (out, err))
    for row in ('| acme-dev1 | 1 | 0 | 0 | acme |', '| acme-dev2 | 2 | 100 | 1000 | acme-dev2 |', '| acme-dev3 | 3 | 200 | 2000 | acme-dev3 |'):
        need(row in out, '%r missing: %s' % (row, out))
    need(fx.census()['hits'] > 0 and fx.run('--json', '--prompts')[0] in (0, 1), 'census and prompts still run')


@case(STACK)
def table_dev_number_falls_back_to_the_table_position(fx):
    for name in ('task.md', 'execute.md'):
        p = os.path.join(fx.brain, name)
        text = open(p, encoding='utf-8').read().replace('acme-dev3', 'acme-docs').replace('acme-dev2', 'acme-quoter')
        open(p, 'w', encoding='utf-8').write(text)
    out = fx.run('--table')[1]
    for row in ('| acme-dev1 | 1 | 0 | 0 | acme |', '| acme-quoter | 2 | 100 | 1000 | acme-dev2 |',
                '| acme-docs | 3 | 200 | 2000 | acme-dev3 |'):
        need(row in out, '%r missing: %s' % (row, out))


@case(STACK)
def table_unsuffixed_session_takes_the_next_free_dev_number(fx):
    for name in ('task.md', 'execute.md'):
        p = os.path.join(fx.brain, name)
        text = open(p, encoding='utf-8').read().replace('acme-dev2', 'acme-quoter')
        open(p, 'w', encoding='utf-8').write(text)
    out = fx.run('--table')[1]
    for row in ('| acme-dev1 | 1 | 0 | 0 | acme |', '| acme-quoter | 4 | 100 | 1000 | acme-dev4 |', '| acme-dev3 | 3 | 200 | 2000 | acme-dev3 |'):
        need(row in out, '%r missing: %s' % (row, out))


@case(STACK)
def table_dev_number_already_taken_takes_the_next_free_one(fx):
    for name in ('task.md', 'execute.md'):
        p = os.path.join(fx.brain, name)
        text = open(p, encoding='utf-8').read().replace('acme-dev2', 'acme-webdev1')
        open(p, 'w', encoding='utf-8').write(text)
    out = fx.run('--table')[1]
    for row in ('| acme-dev1 | 1 | 0 | 0 | acme |', '| acme-webdev1 | 4 | 100 | 1000 | acme-dev4 |', '| acme-dev3 | 3 | 200 | 2000 | acme-dev3 |'):
        need(row in out, '%r missing: %s' % (row, out))


@case(STACK)
def table_lowercase_dev_suffix_keeps_its_number(fx):
    for name in ('task.md', 'execute.md'):
        p = os.path.join(fx.brain, name)
        text = open(p, encoding='utf-8').read().replace('acme-dev2', 'acme-dev2')
        open(p, 'w', encoding='utf-8').write(text)
    out = fx.run('--table')[1]
    need('| acme-dev2 | 2 | ' in out, 'the legacy-model table keeps Dev 2: %s' % out)
    session_model(fx)
    out = fx.run('--table')[1]
    need('| acme-dev2 | 2 | 200 | 2000 | acme-dev2 |' in out, 'the session-model table keeps Dev 2: %s' % out)


@case(STACK)
def table_legacy_dev_suffix_keeps_its_number(fx):
    for name in ('task.md', 'execute.md'):
        p = os.path.join(fx.brain, name)
        text = open(p, encoding='utf-8').read().replace('acme-dev2', 'Acme-Dev2')
        open(p, 'w', encoding='utf-8').write(text)
    out = fx.run('--table')[1]
    need('| Acme-Dev2 | 2 | ' in out, 'the legacy-model table keeps Dev 2: %s' % out)
    session_model(fx)
    out = fx.run('--table')[1]
    need('| Acme-Dev2 | 2 | 200 | 2000 | acme-dev2 |' in out, 'the session-model table keeps Dev 2: %s' % out)


def session_model(fx, env_rows=None):
    """0.29.0 session model: Dev1 leaves Workspace main (no dev is main), optionally with a Session environment table."""
    p = os.path.join(fx.brain, 'execute.md')
    text = open(p, encoding='utf-8').read().replace('| acme-dev1 | Base | acme-api, acme-web | main | acme |',
                                                    '| acme-dev1 | Base | acme-api, acme-web | own | acme-dev1 |', 1)
    if env_rows:
        table = ('\n### Session environment\n\n| Session | Dev | Dev shift | Stack shift | Project id |\n|---|---|---|---|---|\n'
                 + ''.join('| %s | %s | %s | %s | %s |\n' % r for r in env_rows))
        text = text.replace('\n### Milestones', table + '\n### Milestones', 1)
    open(p, 'w', encoding='utf-8').write(text)


@case(STACK)
def session_model_table_gives_dev1_the_first_free_shift(fx):
    session_model(fx)
    out = fx.run('--table')[1]
    for row in ('| acme-dev1 | 1 | 100 | 1000 | acme-dev1 |', '| acme-dev2 | 2 | 200 | 2000 | acme-dev2 |', '| acme-dev3 | 3 | 300 | 3000 | acme-dev3 |'):
        need(row in out, '%r missing: %s' % (row, out))
    need('| 0 | 0 |' not in out, 'no session holds the base values: they belong to the original clones')


@case(STACK)
def session_model_table_keeps_the_rows_that_exist_and_never_renumbers(fx):
    session_model(fx, [('acme-dev2', '2', '100', '1000', 'acme-quoter'), ('acme-dev3', '3', '400', '4000', 'acme-search')])
    out = fx.run('--table')[1]
    for row in ('| acme-dev2 | 2 | 100 | 1000 | acme-quoter |', '| acme-dev3 | 3 | 400 | 4000 | acme-search |',
                '| acme-dev1 | 1 | 200 | 2000 | acme-dev1 |'):
        need(row in out, '%r missing: %s' % (row, out))
    need(out.index('acme-dev1') < out.index('acme-dev2'), 'rows follow the Sessions table order')
    need(fx.run('--table')[1] == out, 'deterministic')


@case(STACK)
def legacy_table_is_unchanged_by_the_session_model_rules(fx):
    out = fx.run('--table')[1]
    need('| acme-dev1 | 1 | 0 | 0 | acme |' in out and '| acme-dev2 | 2 | 100 | 1000 | acme-dev2 |' in out, 'main keeps the base values: %s' % out)


@case(STACK)
def session_model_wave_goes_to_a_dev_and_measures_its_folder(fx):
    session_model(fx, [('acme-dev1', '1', '100', '1000', 'acme-dev1'), ('acme-dev2', '2', '200', '2000', 'acme-dev2'),
                       ('acme-dev3', '3', '300', '3000', 'acme-dev3')])
    w = fx.census()['wave']
    need(w and w['session'] == 'acme-dev1' and not any('no Workspace main' in n for n in w['notes']), 'the wave goes to the first dev: %s' % w)
    dod = w['dod'][0]
    need(dod == 'env-census --brain <docs_dir> --expect-zero --root %s' % os.path.join(fx.projects, 'acme-dev1'), 'DoD measures the dev folder: %s' % dod)
    need(dod in fx.run('--wave')[1], 'the pasted text carries it')
    # the dev folder: clones of the originals; --root must scan THEIR working tree, never the originals
    for r in ('acme-api', 'acme-web'):
        sh(fx.projects, 'git', 'clone', '-q', os.path.join(fx.projects, r), os.path.join(fx.projects, 'acme-dev1', r))
    dev = os.path.join(fx.projects, 'acme-dev1')
    base = fx.census()
    here = fx.census('--root', dev)
    need(here['repos'] == ['acme-api', 'acme-web'] and here['root'] == dev, 'the dev folder is the root: %s %s' % (here['repos'], here['root']))
    need(here['hits'] == base['hits'] and [f['file'] for f in here['files']] == [f['file'] for f in base['files']], 'same content, same census')
    login = os.path.join(dev, 'acme-web', 'e2e', 'login.spec.ts')  # an uncommitted edit in the dev's working tree only
    open(login, 'w', encoding='utf-8').write("test('login', async ({ page }) => {\n  await page.goto(`http://localhost:${process.env.SESSION_WEB_PORT}/login`)\n})\n")
    after = fx.census('--root', dev)
    need(after['hits'] == base['hits'] - 1 and 'acme-web/e2e/login.spec.ts' not in [f['file'] for f in after['files']],
         'the dev working tree is what is measured: %s vs %s' % (after['hits'], base['hits']))
    need(fx.census()['hits'] == base['hits'] and fx.run('--expect-zero')[0] == 1, 'the originals are untouched and still count')
    code, out, err = fx.run('--expect-zero', '--root', dev)
    need(code == 1, 'the DoD command fails while hits remain in the dev folder: %s %s' % (code, err))


@case(STACK)
def session_model_a_row_with_a_zero_shift_is_not_kept_and_no_other_row_moves(fx):
    session_model(fx, [('acme-dev2', '2', '0', '0', 'acme-quoter'), ('acme-dev3', '3', '400', '4000', 'acme-search')])
    out = fx.run('--table')[1]
    for row in ('| acme-dev1 | 1 | 100 | 1000 | acme-dev1 |', '| acme-dev2 | 2 | 200 | 2000 | acme-quoter |', '| acme-dev3 | 3 | 400 | 4000 | acme-search |'):
        need(row in out, '%r missing: %s' % (row, out))
    need('| 0 | 0 |' not in out, 'no session holds the base values: %s' % out)
    session_model(fx, [('acme-dev2', '2', '100', '0', 'acme-quoter')])
    out = fx.run('--table')[1]
    need('| acme-dev2 | 2 | 100 | 0 |' not in out and '| 0 |' not in out.replace('| 0 | 0 |', ''), 'a 0 stack shift is not kept either: %s' % out)


@case(STACK)
def session_model_a_zero_shift_row_with_the_base_id_gets_its_own_project_id(fx):
    """Re-shifting a 0/0 row must not leave it on the base project id (it would share containers and volumes with the originals)."""
    session_model(fx, [('acme-dev1', '1', '0', '0', 'acme'), ('acme-dev2', '2', '0', '0', 'ACME'), ('acme-dev3', '3', '0', '0', 'acme-search')])
    out = fx.run('--table')[1]
    for row in ('| acme-dev1 | 1 | 100 | 1000 | acme-dev1 |', '| acme-dev2 | 2 | 200 | 2000 | acme-dev2 |', '| acme-dev3 | 3 | 300 | 3000 | acme-search |'):
        need(row in out, '%r missing: %s' % (row, out))


@case(STACK)
def session_model_wave_skips_a_dev_with_no_repos(fx):
    session_model(fx)
    p = os.path.join(fx.brain, 'execute.md')
    text = open(p, encoding='utf-8').read().replace('| acme-dev1 | Base | acme-api, acme-web | own | acme-dev1 |', '| acme-dev1 | Base | — | — | — |', 1)
    open(p, 'w', encoding='utf-8').write(text)
    w = fx.census()['wave']
    need(w and w['session'] == 'acme-dev2', 'the wave goes to the first dev that has repos: %s' % (w and w['session']))


@case(STACK)
def session_model_a_new_row_skips_a_shift_pair_that_any_row_holds(fx):
    """A held dev shift or a held stack shift each push the new row to the next free pair (the stack one alone too)."""
    session_model(fx, [('acme-dev2', '2', '200', '1000', 'acme-quoter'), ('acme-dev3', '3', '500', '5000', 'acme-search')])
    out = fx.run('--table')[1]
    need('| acme-dev1 | 1 | 300 | 3000 | acme-dev1 |' in out, 'stack 1000 is held by another row, dev shift 200 too: %s' % out)
    session_model(fx, [('acme-dev2', '2', '100', '2000', 'acme-quoter'), ('acme-dev3', '3', '500', '5000', 'acme-search')])
    need('| acme-dev1 | 1 | 300 | 3000 | acme-dev1 |' in fx.run('--table')[1], 'dev shift 100 and stack 2000 are held')


CLEAN = {'acme-api': {'src/a.ts': 'export const a = 1\n'}, 'acme-web': {'src/b.ts': 'export const b = 2\n'}}


def dev_folder(fx, session, repos):
    d = os.path.join(fx.projects, session)
    for r in repos:
        sh(fx.projects, 'git', 'clone', '-q', os.path.join(fx.projects, r), os.path.join(d, r))
    os.makedirs(d, exist_ok=True)
    return d


@case(CLEAN)
def expect_zero_fails_when_the_root_is_missing_or_holds_no_repo(fx):
    for root in (os.path.join(fx.tmp, 'nowhere', 'projects'), os.path.join(fx.tmp, 'empty')):
        os.makedirs(os.path.join(root, 'x'), exist_ok=True) if root.endswith('empty') else None
        code, out, err = fx.run('--root', root, '--expect-zero')
        lines = [l for l in (out + err).split('\n') if l.strip()]
        need(code == 1 and any('expect-zero' in l and ('no repo' in l or 'not found' in l) for l in lines), '%s: exit %s %r' % (root, code, lines))
        need(len([l for l in err.split('\n') if l.strip()]) == 1, 'one clear line on stderr: %r' % err)
    need(fx.run('--root', os.path.join(fx.tmp, 'empty'))[0] == 0, 'without --expect-zero the census still prints')
    need(fx.run('--root', os.path.join(fx.tmp, 'empty'), '--prompts', '--expect-zero')[0] == 1, '--prompts --expect-zero too')
    need(fx.run('--expect-zero')[0] == 0, 'the originals with no hit pass')


@case(CLEAN)
def expect_zero_in_a_session_folder_needs_every_repo_of_that_session(fx):
    session_model(fx)
    dev = dev_folder(fx, 'acme-dev2', ['acme-api'])
    code, out, err = fx.run('--root', dev, '--expect-zero')
    need(code == 1 and 'acme-web' in err and 'acme-dev2' in err and 'acme-web' in err.split('Repos')[0], 'names the missing clone: %s %r' % (code, err))
    dev_folder(fx, 'acme-dev2', ['acme-web'])
    code, out, err = fx.run('--root', dev, '--expect-zero')
    need(code == 0 and err.strip() == '', 'every repo of the session is there: %s %r' % (code, err))
    need(fx.run('--root', dev)[0] == 0, 'without --expect-zero the partial folder is only measured')
    dev3 = dev_folder(fx, 'acme-dev3', ['acme-api'])
    sess = os.path.join(fx.brain, 'execute.md')
    text = open(sess, encoding='utf-8').read()
    open(sess, 'w', encoding='utf-8').write(text.replace('| acme-dev3 | Search | acme-api, acme-web |', '| acme-dev3 | Search | all |'))
    code, out, err = fx.run('--root', dev3, '--expect-zero')
    need(code == 1 and 'acme-web' in err, 'a Repos cell `all` means every original clone: %s %r' % (code, err))


HOTFIX = ('acme-hotfix', '', 'all', 'hotfix', 'acme-hotfix')
HOTFIX_ENV = ('acme-hotfix', '9', '900', '9000', 'acme-hotfix')


def hotfix_model(fx, first=False, devs=True):
    """0.30.0: the session model plus a `Workspace hotfix` row (Dev 9, shifts 900/9000), before the Devs when `first`; `devs=False`
    leaves the planner and the hotfix session only."""
    session_model(fx, [('acme-dev1', '1', '100', '1000', 'acme-dev1'), ('acme-dev2', '2', '200', '2000', 'acme-quoter'),
                       ('acme-dev3', '3', '300', '3000', 'acme-search'), HOTFIX_ENV] if devs else [HOTFIX_ENV])
    p = os.path.join(fx.brain, 'execute.md')
    text = open(p, encoding='utf-8').read()
    head, body = text.split('### Sessions\n\n', 1)
    lines = body.split('\n')
    n = next(i for i, l in enumerate(lines) if not l.startswith('|'))
    table = lines[:n]
    if not devs:
        table = [l for l in table if not l.startswith('| acme-dev')]
    row = '| acme-hotfix | Hotfixes | all | hotfix | acme-hotfix |'
    table = table[:2] + [row] + table[2:] if first else table + [row]
    open(p, 'w', encoding='utf-8').write(head + '### Sessions\n\n' + '\n'.join(table + lines[n:]))


def named(name):
    def deco(fn):
        fn.__name__ = name
        return fn
    return deco


@case(CLEAN)
@named('first-dev-skips-hotfix')
def first_dev_skips_hotfix(fx):
    hotfix_model(fx, first=True)
    rows = [l for l in open(os.path.join(fx.brain, 'execute.md'), encoding='utf-8') if l.startswith('| acme-')]
    need(rows[0].startswith('| acme-hotfix'), 'fixture: the hotfix row sits before the Devs: %r' % rows[:2])
    w = fx.census()['wave']
    need(w is None or w['session'] == 'acme-dev1', 'the environment wave is measured in Dev1, not in the hotfix session: %r' % (w and w['session']))
    for first in (True, False):
        hotfix_model(fx, first=first)
        need(fx.run('--table')[0] == 0 and fx.run()[0] == 0, 'census runs with the hotfix row (first=%s)' % first)


@case(CLEAN)
@named('expect-zero-in-hotfix-folder')
def expect_zero_in_hotfix_folder(fx):
    hotfix_model(fx)
    folder = os.path.join(fx.projects, 'acme-hotfix')
    os.makedirs(folder)
    code, out, err = fx.run('--root', folder, '--expect-zero')
    need(code == 1 and err.strip(), 'a hotfix folder with no clones exits 1: %s %r' % (code, err))
    dev_folder(fx, 'acme-hotfix', ['acme-api'])
    code, out, err = fx.run('--root', folder, '--expect-zero')
    need(code == 1 and 'acme-web' in err and 'acme-hotfix' in err, 'names the clone it lacks: %s %r' % (code, err))
    dev_folder(fx, 'acme-hotfix', ['acme-web'])
    code, out, err = fx.run('--root', folder, '--expect-zero')
    need(code == 0 and err.strip() == '', 'its clones are there and clean: %s %r' % (code, err))


@case(STACK)
@named('table-keeps-hotfix-row')
def table_keeps_hotfix_row(fx):
    hotfix_model(fx, first=True)
    out = fx.run('--table')[1]
    rows = [l for l in out.split('\n') if l.startswith('| acme-')]
    need(rows[-1] == '| acme-hotfix | 9 | 900 | 9000 | acme-hotfix |' and len(rows) == 4, 'the hotfix row closes the table: %s' % out)
    need(all('| 9 |' not in r for r in rows[:-1]), 'no Dev takes the hotfix number: %s' % out)
    p = os.path.join(fx.brain, 'execute.md')
    text = open(p, encoding='utf-8').read()
    start = text.index('### Session environment')
    end = text.index('\n### Milestones')
    open(p, 'w', encoding='utf-8').write(text[:start] + out.rstrip('\n') + '\n' + text[end:])
    sp = os.path.join(os.path.dirname(fx.script), 'session_plan.py')
    q = subprocess.run([sys.executable, '-B', sp, '--brain', fx.brain, '--check'], capture_output=True, text=True, env={'PATH': os.environ.get('PATH', ''), 'HOME': fx.home})
    need(q.returncode == 0 and 'no row in the Session environment table' not in q.stdout + q.stderr, 'session-plan --check: %s %s%s' % (q.returncode, q.stdout[-300:], q.stderr[-300:]))


def paste_and_check(fx, out):
    """Pastes the `--table` output over the Session environment table and returns session-plan --check's (code, text)."""
    p = os.path.join(fx.brain, 'execute.md')
    text = open(p, encoding='utf-8').read()
    start = text.index('### Session environment') if '### Session environment' in text else text.index('\n### Milestones') + 1
    end = text.index('\n### Milestones')
    open(p, 'w', encoding='utf-8').write(text[:start] + out.rstrip('\n') + '\n' + text[end:])
    sp = os.path.join(os.path.dirname(fx.script), 'session_plan.py')
    q = subprocess.run([sys.executable, '-B', sp, '--brain', fx.brain, '--check'], capture_output=True, text=True, env={'PATH': os.environ.get('PATH', ''), 'HOME': fx.home})
    return q.returncode, q.stdout + q.stderr


def add_devs(fx, numbers):
    p = os.path.join(fx.brain, 'execute.md')
    text = open(p, encoding='utf-8').read()
    row = '| acme-dev3 | Search | acme-api, acme-web | own | acme-search |\n'
    new = ''.join('| acme-dev%d | Extra | acme-api, acme-web | own | acme-extra%d |\n' % (n, n) for n in numbers)
    open(p, 'w', encoding='utf-8').write(text.replace(row, row + new, 1))


@case(STACK)
@named('table-legacy-keeps-hotfix-numbers')
def table_legacy_keeps_hotfix_numbers(fx):
    hotfix_model(fx)
    p = os.path.join(fx.brain, 'execute.md')
    text = open(p, encoding='utf-8').read().replace('| acme-dev1 | Base | acme-api, acme-web | own | acme-dev1 |', '| acme-dev1 | Base | acme-api, acme-web | main | acme |', 1)
    open(p, 'w', encoding='utf-8').write(text)
    add_devs(fx, range(4, 11))
    out = fx.run('--table')[1]
    rows = [l for l in out.split('\n') if l.startswith('| acme-')]
    need(rows[-1] == '| acme-hotfix | 9 | 900 | 9000 | acme-hotfix |', 'the hotfix row closes the table: %s' % out)
    need(sum(' | 9 | ' in r for r in rows) == 1 and not any('| 900 |' in r or '| 9000 |' in r for r in rows[:-1]), 'no Dev takes its number or shifts: %s' % out)
    code, msg = paste_and_check(fx, out)
    need(code == 0, 'session-plan --check after pasting: %s %s' % (code, msg[-400:]))


@case(STACK)
@named('table-proposes-hotfix-default')
def table_proposes_hotfix_default(fx):
    hotfix_model(fx)
    p = os.path.join(fx.brain, 'execute.md')
    text = open(p, encoding='utf-8').read()
    start = text.index('### Session environment')
    open(p, 'w', encoding='utf-8').write(text[:start] + text[text.index('### Milestones'):])  # a hotfix row but no environment row
    out = fx.run('--table')[1]
    need('| acme-hotfix | 9 | 900 | 9000 | acme-hotfix |' in out, 'the default row is proposed: %s' % out)
    code, msg = paste_and_check(fx, out)
    need(code == 0, 'session-plan --check after pasting: %s %s' % (code, msg[-400:]))


@case(STACK)
@named('table-proposes-hotfix-next-free')
def table_proposes_hotfix_next_free(fx):
    hotfix_model(fx)
    p = os.path.join(fx.brain, 'execute.md')
    text = open(p, encoding='utf-8').read()
    start = text.index('### Session environment')
    open(p, 'w', encoding='utf-8').write(text[:start] + text[text.index('### Milestones'):])
    add_devs(fx, range(4, 10))  # Dev9 takes number 9 (and shifts 900/9000 in the table)
    out = fx.run('--table')[1]
    need('| acme-dev9 | 9 | 900 | 9000 | acme-dev9 |' in out, 'fixture: Dev9 holds 9: %s' % out)
    need('| acme-hotfix | 10 | 1000 | 10000 | acme-hotfix |' in out, 'the next free Dev number upward: %s' % out)
    code, msg = paste_and_check(fx, out)
    need(code == 0, 'session-plan --check after pasting: %s %s' % (code, msg[-400:]))


@case(CLEAN)
@named('no-devs-only-hotfix')
def no_devs_only_hotfix(fx):
    hotfix_model(fx, devs=False)
    for args in ((), ('--json',), ('--table',), ('--expect-zero',), ('--prompts',)):
        code, out, err = fx.run(*args)
        need('Traceback' not in err and 'Traceback' not in out, '%s: no traceback: %r' % (args, err[-300:]))


@case(STACK)
def root_comes_from_session_plan(fx):
    other = os.path.join(fx.tmp, 'elsewhere', 'projects')
    os.makedirs(other)
    c = fx.census('--root', os.path.dirname(other))
    need(c['repos'] == [] and c['stack'] == 'none' and c['root'].endswith('elsewhere/projects'), 'root override: %s' % c['root'])
    need(fx.census()['repos'] == ['acme-api', 'acme-web'], 'default root')


@case(STACK)
def census_is_read_only(fx):
    before = fx.snapshot()
    for args in ((), ('--json',), ('--table',), ('--wave',), ('--expect-zero',)):
        fx.run(*args)
    need(fx.snapshot() == before, 'a run changed the tree')


@case(STACK)
def usage_errors_exit_64(fx):
    code, _, _ = fx.run('--table', '--wave')
    need(code == 64, 'table+wave must be a usage error')
    p = subprocess.run([sys.executable, '-B', fx.script], capture_output=True, text=True)
    need(p.returncode == 64, 'missing --brain must be a usage error')


def with_prompts(fx):
    """execute.md section 7 with fixed values in two open own-session waves and one done wave."""
    r = fx.projects
    w2 = ('cd %s/acme-api\ncd %s/acme-dev2/acme-web\ncurl http://localhost:54321/health --retry 127.0.0.1:3000\n'
          'docker exec acme-redis redis-cli ping\nDB_PORT=${SESSION_DB_PORT:-54322}\n'
          'SESSION: acme-dev2 · cwd %s/acme-dev2 · waits W1\n%s\n' % (r, r, r, plan_st.REBASE))
    s7 = (plan_st.prompt('W1', 'a', 'curl http://localhost:54321').replace('☐ pending', '✅ done') + '\n'
          + plan_st.prompt('W2', 'b', w2) + '\n' + plan_st.prompt('W3', 'a', 'cd %s/acme-web' % r))
    with open(os.path.join(fx.brain, 'execute.md'), 'a', encoding='utf-8') as fh:
        fh.write(s7)


@case(STACK)
def prompts_list_fixed_main_clone_values_of_open_own_waves(fx):
    with_prompts(fx)
    code, out, err = fx.run('--prompts')
    rows = [[c.strip() for c in l.strip('|').split('|')] for l in out.split('\n') if re.match(r'\| W\d', l)]
    got = sorted((r[0], r[1], r[3]) for r in rows)
    want = sorted([('W2', 'b', '%s/acme-api' % fx.projects), ('W2', 'b', 'localhost:54321'), ('W2', 'b', '127.0.0.1:3000'),
                   ('W2', 'b', 'acme-redis'), ('W3', 'a', '%s/acme-web' % fx.projects)])
    need(code == 0 and got == want, 'prompts rows: %s' % got)
    need(out.rstrip().endswith('ENV PROMPTS: 5 fixed values in 2 waves'), 'last line: %r' % out[-80:])
    need(all(r[2].isdigit() for r in rows), 'line numbers: %s' % rows)
    j = json.loads(fx.run('--prompts', '--json')[1])
    need(j['count'] == 5 and j['waves'] == 2 and len(j['prompts']) == 5, 'json: %s' % j['line'])
    need(fx.run('--prompts', '--expect-zero')[0] == 1, '--prompts --expect-zero must fail with values')


@case(STACK)
def prompts_clean_passes_expect_zero(fx):
    plan_st_clean = plan_st.prompt('W2', 'a', 'cd %s/acme-dev2/acme-api\nDB_PORT=${SESSION_DB_PORT:-54322}' % fx.projects)
    with open(os.path.join(fx.brain, 'execute.md'), 'a', encoding='utf-8') as fh:
        fh.write(plan_st_clean)
    code, out, _ = fx.run('--prompts', '--expect-zero')
    need(code == 0 and out.rstrip().endswith('ENV PROMPTS: 0 fixed values in 0 waves'), 'clean: %s %r' % (code, out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--script', default=os.path.join(HERE, 'env_census.py'))
    ap.add_argument('--only')
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--mutation', action='store_true')
    args = ap.parse_args()
    passed = total = 0
    for fn in CASES:
        if args.only and args.only not in fn.__name__:
            continue
        total += 1
        tmp = os.path.realpath(tempfile.mkdtemp(prefix='ec-selftest-'))
        try:
            fn(Fx(args.script, tmp, CONFIG[fn.__name__]))
            print('PASS ' + fn.__name__)
            passed += 1
        except Exception as exc:  # noqa: BLE001
            print('FAIL %s: %s' % (fn.__name__, exc))
        finally:
            if not args.keep:
                shutil.rmtree(tmp, ignore_errors=True)
    print('%d/%d passed' % (passed, total))
    return 0 if passed == total else 1


if __name__ == '__main__':
    sys.exit(main())
