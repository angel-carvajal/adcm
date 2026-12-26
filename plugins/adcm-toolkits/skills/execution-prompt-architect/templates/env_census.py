#!/usr/bin/env python3
"""env-census - fixed local-environment values in the project's repos (stdlib only, read-only).

Usage:
  env_census.py --brain DIR [--module M] [--root DIR] [--json] [--expect-zero] [--prompts] [--table | --wave [--id X]]

The root (the folder of the main clones) comes from session_plan, never from this script. Every git repo directly
under it (session folders skipped, as session_plan lists them) is
scanned over its git-tracked files only. The local stack is what the repos declare:
  supabase  `supabase/config.toml`: project_id and every `*port` key;
  compose   `docker-compose*.y(a)ml` / `compose*.y(a)ml`: `container_name`, published host ports and the top-level `name`.
Dev-server ports declared in the repos count as declared ports: `port: N` in a `*.config.*` file and `--port N`, `-p N` or
`PORT=N` in package.json scripts. Compose files and values whose name says prod, production, staging or deploy are not
stack declarations and not hits (listed apart as "not local"); monitoring and backup compose files declare nothing.
A HIT is one line of a scanned file that holds a declared stack value, a declared port in a port context
(`host:PORT`, `<key>port*: PORT` where "port" starts the word, `*PORT=PORT`, `${*PORT:-PORT}`, `-p PORT`, `--port PORT`; a bare
`:PORT` with no host in scripts, tests and e2e; a `name.ext:NN` or `name.ext:NN-MM` file reference is never a port), a container name built from the project id
(`supabase_<svc>_<id>`, a declared container_name, `<compose name>-<svc>-<n>`) or a `localhost:PORT` /
`127.0.0.1:PORT` address. A bare project name (as in a remote URL) is never a hit.
Not scanned: docs (*.md, *.mdx, *.rst, *.adoc, *.txt, docs/, doc/), lockfiles, JSON and tabular data (package.json
and deno.json are scanned), images, fonts, archives, binaries, files over 1 MB, vendored and build folders, and
`.env*` and `*.env` files, which are never opened. Not counted: comment-only lines (reported apart), a line that reads a
`SESSION_` variable (its literal is the fallback), a line carrying `session-env: base`, a file carrying that marker
in its first 5 lines, and the globs of the `> **Env census ignore:**` line of execute.md section 5 (matched against
`<repo>/<path>`, comma or space separated).

  (default)      table `File · Hits · Values · Kind`, then the `> **Env census:**` line
  --json         the census as JSON (also carries `table` and `wave`)
  --expect-zero  exit 1 when hits remain, and with one `error:` line on stderr when the root is missing or no repo was scanned; when
                 --root is a session folder (`<root>/<Session>`) also when a repo of that session's `Repos` cell is missing from it
                 (`all` or empty = every original clone), naming the missing ones: a census that scanned nothing proves nothing
  --prompts      the fixed values of the main clone (localhost ports, declared ports and container names, `<root>/<repo>`
                 paths) in the execute.md section 7 fences of the open waves of own sessions: table
                 `Wave · Phase · Line · Value`, last line `ENV PROMPTS: N fixed values in M waves` (SESSION_ lines and the
                 SESSION/ENV/REBASE stamp lines are not counted); with --json the rows; --expect-zero exits 1 on any
  --table        the default `### Session environment` table for the sessions of section 5; with no Workspace main dev (session model)
                 a row that exists is kept as it is and a new dev takes the next free shift pair (100/1000, 200/2000, ...): the base
                 values belong to the original clones, never to a dev, and nothing is renumbered; a row with a 0 shift is not kept (it takes
                 the next free pair and keeps its Dev number and Project id)
  --wave         the "environment per session" infrastructure wave (id `WENV-<n>`, first free n; `--id X` overrides), only
                 when a stack exists, hits > 0 and section 5 declares no `Env wave` yet: the task.md and execute.md section 5
                 map rows, the timeframe row, the section 5 lines and the content of its section 7 prompt, each with a
                 label that says where to paste it; in the session model the wave goes to the first dev and its DoD command carries
                 `--root <root>/<Session>` (the scan reads that folder's working tree, never the original clones)
Exit codes: 0 · 1 only with --expect-zero and hits or a census that scanned nothing · 64 usage.
"""
import argparse
import datetime
import fnmatch
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import session_plan  # noqa: E402
except ImportError as exc:
    print('env-census: sibling module missing (%s): renovate or reinstall the plugin' % exc, file=sys.stderr)
    sys.exit(1)

sd = session_plan.sd
MARKER = 'session-env: base'
MAX_BYTES = 1 << 20
SKIP_DIRS = {'node_modules', 'vendor', 'vendors', 'third_party', 'dist', 'build', 'out', '.next', '.nuxt', '.output',
             '.svelte-kit', '.turbo', '.vercel', '.cache', 'coverage', 'target', '__pycache__', '.venv', 'venv', 'docs',
             'doc', '.git'}
SKIP_EXT = {'.md', '.mdx', '.rst', '.adoc', '.txt', '.lock', '.lockb', '.json', '.jsonc', '.json5', '.ndjson',
            '.geojson', '.csv', '.tsv', '.parquet', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.ico', '.bmp',
            '.tif', '.tiff', '.avif', '.pdf', '.mp3', '.mp4', '.mov', '.webm', '.wav', '.woff', '.woff2', '.ttf',
            '.otf', '.eot', '.zip', '.gz', '.tgz', '.bz2', '.xz', '.7z', '.jar', '.wasm', '.map', '.snap', '.pyc'}
SCANNED_JSON = {'package.json', 'deno.json', 'deno.jsonc'}
LOCKFILES = {'package-lock.json', 'npm-shrinkwrap.json', 'yarn.lock', 'pnpm-lock.yaml', 'bun.lockb', 'bun.lock',
             'cargo.lock', 'poetry.lock', 'pipfile.lock', 'gemfile.lock', 'composer.lock', 'go.sum', 'uv.lock'}
NOT_LOCAL_RX = re.compile(r'(?<![a-z0-9])(?:prod|production|staging|deploy)(?![a-z0-9])')
WEAK_COMPOSE_RX = re.compile(r'(?<![a-z0-9])(?:monitor|monitoring|backup|backups|prometheus|grafana)(?![a-z0-9])')
FILEREF_RX = re.compile(r'[\w./@-]*\.(?:ts|tsx|js|jsx|mjs|cjs|mts|cts|py|sql|sh|bash|go|rs|java|kt|rb|php|vue|svelte|css|scss|'
                        r'sass|less|html|htm|yml|yaml|toml|xml|c|cc|cpp|h|hpp|cs|swift|dart|lua|ex|exs|json|md|mdx|txt|tf|proto|'
                        r'graphql|gql|ini|cfg|conf)(?::\d+(?:-\d+)?)+(?![\w])')
PORT_KEY = r'(?:(?<![A-Za-z0-9])[Pp][Oo][Rr][Tt]|(?<=[a-z0-9])Port)'
DEV_PORT_RXS = (re.compile(r'--port[=\s]\s*(\d{2,5})(?!\d)'), re.compile(r'(?:^|[\s"\'])-p[=\s]\s*(\d{2,5})(?!\d)'),
                re.compile(r'(?<![A-Za-z0-9_])PORT=(\d{2,5})(?!\d)'))
CONFIG_PORT_RX = re.compile(PORT_KEY + r'\s*:\s*(\d{2,5})(?!\d)')
COMPOSE_RX = re.compile(r'^(?:docker-)?compose(?:[.-][\w.-]+)?\.ya?ml$')
COMMENT_RX = re.compile(r'^\s*(?:#|//|--(?:\s|$)|/\*|\*|<!--|;|rem\s)', re.I)
LOCAL_RX = re.compile(r'(?<![\w.-])(localhost|127\.0\.0\.1):(\d{2,5})(?!\d)')
SESSION_RX = re.compile(r'\bSESSION_[A-Z0-9_]+')
DOD_HUMAN = 'two local stacks run at the same time without touching each other'


class Parser(argparse.ArgumentParser):
    def error(self, message):
        print('usage error: ' + message, file=sys.stderr)
        sys.exit(64)


def git_files(repo):
    p = subprocess.run(['git', '-C', repo, 'ls-files', '-z'], capture_output=True)
    return sorted(f for f in p.stdout.decode('utf-8', 'replace').split('\0') if f) if p.returncode == 0 else []


def skipped(path):
    """True for a path the census never opens or never counts."""
    parts = path.split('/')
    name = parts[-1].lower()
    if name.startswith('.env') or name.endswith('.env') or any(p.lower() in SKIP_DIRS for p in parts[:-1]) or name in LOCKFILES:
        return True
    if name.endswith('.min.js') or name.endswith('.min.css'):
        return True
    ext = os.path.splitext(name)[1]
    return ext in SKIP_EXT and name not in SCANNED_JSON


def read_text(path):
    try:
        if os.path.getsize(path) > MAX_BYTES:
            return None
        with open(path, 'rb') as fh:
            data = fh.read()
    except OSError:
        return None
    if b'\0' in data[:8192]:
        return None
    return data.decode('utf-8', 'replace')


def is_supabase(path):
    return path == 'supabase/config.toml' or path.endswith('/supabase/config.toml')


def is_compose(path):
    return bool(COMPOSE_RX.match(path.split('/')[-1].lower()))


# ---------------------------------------------------------------- declarations
def parse_supabase(text):
    """(project_id, {lineno: value}, ports) of a supabase config.toml."""
    pid, decl, ports = None, {}, set()
    for i, ln in enumerate(text.split('\n'), 1):
        s = ln.split('#', 1)[0].strip()
        m = re.match(r'^project_id\s*=\s*["\']([^"\']+)["\']', s)
        if m:
            pid = m.group(1)
            decl[i] = 'project_id ' + pid
            continue
        m = re.match(r'^(?:[a-z0-9]+_)*port\s*=\s*(\d{2,5})\s*$', s)
        if m:
            ports.add(m.group(1))
            decl[i] = m.group(1)
    return pid, decl, ports


def parse_compose(text):
    """(compose name, {lineno: value}, ports, container names) of a compose file."""
    name, decl, ports, cnames = None, {}, set(), set()
    in_ports = None
    for i, ln in enumerate(text.split('\n'), 1):
        s = ln.split(' #', 1)[0].rstrip()
        if not s.strip() or s.strip().startswith('#'):
            continue
        ind = len(s) - len(s.lstrip())
        m = re.match(r'^name:\s*["\']?([\w.-]+)', s)
        if m and ind == 0:
            name = m.group(1)
        m = re.match(r'^\s*container_name:\s*["\']?([\w.-]+)', s)
        if m:
            cnames.add(m.group(1))
            decl[i] = m.group(1)
        if re.match(r'^\s*ports:\s*$', s):
            in_ports = ind
            continue
        if in_ports is not None and ind <= in_ports and not s.lstrip().startswith('-'):
            in_ports = None
        if in_ports is None:
            continue
        item = s.strip().lstrip('-').strip().strip('"\'')
        m = re.match(r'^(?:published:\s*["\']?(\d{2,5})|(?:[\d.]+:|\[[^\]]*\]:)?(\d{2,5}):\d+(?:-\d+)?(?:/\w+)?)$', item)
        if m:
            port = m.group(1) or m.group(2)
            ports.add(port)
            decl[i] = port
    return name, decl, ports, cnames


def parse_dev_ports(path, text):
    """Dev-server ports of a `*.config.*` file (`port: N`) or a package.json (`--port N`, `-p N`, `PORT=N`)."""
    name, ports = path.split('/')[-1].lower(), set()
    for ln in text.split('\n'):
        if COMMENT_RX.match(ln):
            continue
        if name == 'package.json':
            for rx in DEV_PORT_RXS:
                ports.update(rx.findall(ln))
        elif re.search(r'\.config\.\w+$', name):
            ports.update(CONFIG_PORT_RX.findall(ln))
    return ports


def not_local(name):
    return bool(NOT_LOCAL_RX.search(name.lower()))


def find_stack(root, repos, tracked):
    """Declarations over every repo: {'kind', 'base_id', 'project_ids', 'compose_names', 'ports', 'cnames', 'decl',
    'files', 'not_local'}; decl = {(repo, path): {lineno: value}}; not_local = [repo/path or repo/path: value]."""
    st = {'project_ids': [], 'compose_names': [], 'ports': set(), 'cnames': set(), 'decl': {}, 'files': [],
          'supabase': False, 'compose': False, 'not_local': [], 'not_local_files': set()}
    for r in repos:
        for f in tracked[r]:
            sup, com = is_supabase(f), is_compose(f)
            base = f.split('/')[-1]
            if not (sup or com):
                if (base == 'package.json' or re.search(r'\.config\.\w+$', base.lower())) and not skipped(f):
                    text = read_text(os.path.join(root, r, f))
                    if text is not None:
                        st['ports'] |= parse_dev_ports(f, text)
                continue
            if com and not_local(base):
                st['not_local'].append('%s/%s' % (r, f))
                st['not_local_files'].add((r, f))
                continue
            text = read_text(os.path.join(root, r, f))
            if text is None:
                continue
            if sup:
                pid, decl, ports = parse_supabase(text)
                if pid and pid not in st['project_ids']:
                    st['project_ids'].append(pid)
                st['supabase'] = st['supabase'] or bool(pid or ports)
            else:
                if WEAK_COMPOSE_RX.search(base.lower()):  # monitoring and backup: counted only for values declared elsewhere
                    continue
                name, decl, ports, cnames = parse_compose(text)
                if name and not_local(name):
                    st['not_local'].append('%s/%s: name %s' % (r, f, name))
                    name = None
                for cn in sorted(c for c in cnames if not_local(c)):
                    st['not_local'].append('%s/%s: container_name %s' % (r, f, cn))
                    cnames.discard(cn)
                    decl = {k: v for k, v in decl.items() if v != cn}
                if name and name not in st['compose_names']:
                    st['compose_names'].append(name)
                st['cnames'] |= cnames
                st['compose'] = st['compose'] or bool(ports or cnames)
            st['ports'] |= ports
            if decl:
                st['decl'][(r, f)] = decl
                st['files'].append('%s/%s' % (r, f))
    st['kind'] = 'supabase' if st['supabase'] else 'compose' if st['compose'] else 'none'
    st['base_id'] = (st['project_ids'] or st['compose_names'] or [None])[0]
    return st


# ---------------------------------------------------------------- scan
def patterns(st):
    """[(compiled regex, group index of the value)] derived from what the stack declares."""
    out = [(LOCAL_RX, 0)]
    if st['ports']:
        alt = '|'.join(sorted(st['ports'], key=len, reverse=True))
        out.append((re.compile(r'(?:[\w\]]:|%s\w*["\']?\s*(?::-|[:=])\s*["\']?|(?:^|\s)(?:-p|--port)[=\s]\s*)(%s)(?!\d)'
                               % (PORT_KEY, alt)), 1))
    for pid in st['project_ids']:
        out.append((re.compile(r'(?<![\w.-])supabase_[a-z0-9_]*?_%s(?![\w-])' % re.escape(pid)), 0))
    for c in sorted(st['cnames']):
        out.append((re.compile(r'(?<![\w./-])%s(?![\w-])(?!\.\w)' % re.escape(c)), 0))
    for n in st['compose_names']:
        out.append((re.compile(r'(?<![\w./-])%s[-_][a-z0-9][a-z0-9_.-]*?[-_]\d+(?![\w-])' % re.escape(n)), 0))
    return out


def bare_pattern(st):
    """The `:PORT` with no host, for scripts, tests and e2e files only."""
    if not st['ports']:
        return None
    alt = '|'.join(sorted(st['ports'], key=len, reverse=True))
    return re.compile(r'(?<![\w\]:.)-]):(%s)(?!\d)' % alt)


def line_values(ln, pats, bare=None):
    ln = FILEREF_RX.sub(' ', ln)
    vals = []
    for rx, g in pats + ([(bare, 1)] if bare else []):
        for m in rx.finditer(ln):
            v = m.group(g)
            if v not in vals:
                vals.append(v)
    covered = {v.split(':', 1)[1] for v in vals if ':' in v}
    return [v for v in vals if v not in covered]


def kind_of(path, is_decl):
    p = path.lower()
    name = p.split('/')[-1]
    parts = p.split('/')[:-1]
    if is_decl:
        return 'stack'
    if 'e2e' in parts or '.e2e.' in name or name.startswith(('playwright.', 'cypress.')) or 'cypress' in parts:
        return 'e2e'
    if (set(parts) & {'test', 'tests', '__tests__', 'spec', 'specs'} or re.search(r'[._](test|spec)\.\w+$', name)
            or name.startswith('test_') or name == 'conftest.py'):
        return 'test'
    if (set(parts) & {'scripts', 'script', 'bin', 'tools'} or os.path.splitext(name)[1] in ('.sh', '.bash', '.zsh', '.ps1')
            or name in ('makefile', 'justfile', 'taskfile.yml', 'package.json', 'procfile')):
        return 'script'
    if (os.path.splitext(name)[1] in ('.toml', '.yaml', '.yml', '.ini', '.cfg', '.conf', '.properties')
            or re.search(r'\.config\.\w+$', name) or name.startswith('dockerfile') or '.github' in parts):
        return 'config'
    return 'source'


def read_ignore(brain, module):
    text = session_plan.read(os.path.join(session_plan.module_dir(brain, module), 'execute.md')) or ''
    for ln in session_plan.section5(text):
        m = re.match(r'^\s*>\s*\*\*Env census ignore:\*\*\s*(.*)$', ln)
        if m:
            return [g for g in re.split(r'[\s,·]+', m.group(1).replace('`', '')) if g]
    return []


def census(brain, module, root_override):
    plan, workspace = session_plan.build(brain, module, root_override)
    root = os.path.expanduser(plan['root'])
    repos = session_plan.clones_under(root, [s['id'] for s in plan['sessions']])
    tracked = {r: git_files(os.path.join(root, r)) for r in repos}
    st = find_stack(root, repos, tracked)
    pats, bare_rx = patterns(st), bare_pattern(st)
    ignore = read_ignore(brain, module)
    files, comments, exempt = [], [], {'session_var': 0, 'marker_lines': 0, 'marker_files': 0, 'ignored_files': 0}
    for r in repos:
        for f in tracked[r]:
            rel = '%s/%s' % (r, f)
            if skipped(f) or (r, f) in st['not_local_files']:
                continue
            if any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(f, g) for g in ignore):
                exempt['ignored_files'] += 1
                continue
            text = read_text(os.path.join(root, r, f))
            if text is None:
                continue
            lines = text.split('\n')
            if any(MARKER in ln for ln in lines[:5]):
                exempt['marker_files'] += 1
                continue
            decl = st['decl'].get((r, f), {})
            hits, values = [], []
            kind = kind_of(f, bool(decl))
            bare = bare_rx if kind in ('script', 'test', 'e2e') else None
            for i, ln in enumerate(lines, 1):
                vals = line_values(ln, pats, bare)
                if i in decl and decl[i] not in vals:
                    vals.insert(0, decl[i])
                if not vals:
                    continue
                if SESSION_RX.search(ln):
                    exempt['session_var'] += 1
                elif MARKER in ln:
                    exempt['marker_lines'] += 1
                elif COMMENT_RX.match(ln):
                    comments.append({'file': rel, 'line': i, 'values': vals})
                else:
                    hits.append(i)
                    values += [v for v in vals if v not in values]
            if hits:
                files.append({'file': rel, 'hits': len(hits), 'lines': hits, 'values': values, 'kind': kind})
    total = sum(x['hits'] for x in files)
    line = '> **Env census:** %d hits · %d files · stack %s · %s' % (total, len(files), st['kind'],
                                                                      datetime.date.today().isoformat())
    return {'root': plan['root'], 'repos': repos, 'stack': st['kind'], 'base_id': st['base_id'],
            'declared': {'files': st['files'], 'project_ids': st['project_ids'], 'compose_names': st['compose_names'],
                         'ports': sorted(st['ports'], key=int), 'container_names': sorted(st['cnames'])},
            'not_local': st['not_local'], 'ignore': ignore, 'files': files, 'hits': total, 'comments': comments, 'exempt': exempt, 'line': line,
            '_plan': plan, '_workspace': workspace, '_pats': pats, '_brain': brain, '_module': module}


# ---------------------------------------------------------------- table and wave
def main_session(plan, workspace):
    """The Workspace main session, else the first session whose environment row has both shifts 0, else None."""
    m = next((s['id'] for s in plan['sessions'] if workspace.get(s['id']) == 'main'), None)
    return m or next((s['id'] for s in plan['sessions'] if (s.get('env') or {}).get('dev_shift') == 0
                      and (s.get('env') or {}).get('stack_shift') == 0), None)


def first_dev(plan):
    """The dev the environment wave goes to in the session model (no Workspace main): the first one of the Sessions table that has
    repos (a dev folder with no clones has nothing to census), else the first one, else None."""
    return next((s['id'] for s in plan['sessions'] if s['repos']), plan['sessions'][0]['id'] if plan['sessions'] else None)


def hotfix_env(plan):
    """The hotfix session's whole environment row ({session, dev, dev_shift, stack_shift, project_id}), or None when there is no
    hotfix session or its row is missing or incomplete (session-plan --check reports that)."""
    h = plan.get('hotfix')
    e = h and h.get('env')
    if not e or None in (e['dev'], e['dev_shift'], e['stack_shift']) or not e['project_id']:
        return None
    return {'session': h['id'], 'dev': e['dev'], 'dev_shift': e['dev_shift'], 'stack_shift': e['stack_shift'], 'project_id': e['project_id']}


def hotfix_default(plan, rows, base):
    """R5's default row for a hotfix session with no usable environment row: Dev 9, shifts 900/9000, project id `<base>-hotfix`; when
    a Dev holds 9, the next free Dev number upward with shifts of that number (x100 / x1000, skipping any pair a row holds)."""
    if not plan.get('hotfix'):
        return None
    devs, shifts, stacks = {r['dev'] for r in rows}, {r['dev_shift'] for r in rows}, {r['stack_shift'] for r in rows}
    dev = 9
    while dev in devs:
        dev += 1
    n = dev
    while 100 * n in shifts or 1000 * n in stacks:
        n += 1
    return {'session': plan['hotfix']['id'], 'dev': dev, 'dev_shift': 100 * n, 'stack_shift': 1000 * n, 'project_id': '%s-hotfix' % base}


def session_table(plan, base):
    """The session model's default table: a session whose row already exists keeps it as it is (never renumbered); a new one
    takes the smallest free shift pair (Dev 100/1000, 200/2000, ...) and the next free Dev number. The base values stay with the
    original clones, so no session has shift 0."""
    rows, have, zero = [], {}, {}
    for s in plan['sessions']:
        e = s.get('env')
        whole = e if e and None not in (e['dev'], e['dev_shift'], e['stack_shift']) and e['project_id'] else None
        if whole and 0 in (whole['dev_shift'], whole['stack_shift']):  # a 0 shift is the base values: the original clones' (not kept)
            zero[s['id']], whole = whole, None
        have[s['id']] = whole
    hot = hotfix_env(plan)
    kept = [e for e in have.values() if e] + ([hot] if hot else [])  # the hotfix session's numbers are taken too
    devs, shifts, stacks = {e['dev'] for e in kept + list(zero.values())}, {e['dev_shift'] for e in kept}, {e['stack_shift'] for e in kept}
    free = max(devs | {int(m.group(1)) for m in (re.search(r'dev(\d+)$', s['id'], re.I) for s in plan['sessions']) if m} | {0})
    for s in plan['sessions']:
        e = have[s['id']]
        if e:
            rows.append({'session': s['id'], 'dev': e['dev'], 'dev_shift': e['dev_shift'], 'stack_shift': e['stack_shift'],
                         'project_id': e['project_id']})
            continue
        m = re.search(r'dev(\d+)$', s['id'], re.I)
        z = zero.get(s['id'])
        if z:  # its Dev number and Project id stay, only the shift pair is new
            dev = z['dev']
        elif m and int(m.group(1)) not in devs:
            dev = int(m.group(1))
        else:
            free += 1
            dev = free
        n = 1
        while 100 * n in shifts or 1000 * n in stacks:
            n += 1
        devs.add(dev), shifts.add(100 * n), stacks.add(1000 * n)
        rows.append({'session': s['id'], 'dev': dev, 'dev_shift': 100 * n, 'stack_shift': 1000 * n,
                     'project_id': z['project_id'] if z and z['project_id'].lower() != base.lower() else '%s-dev%d' % (base, dev)})
    hot = hot or hotfix_default(plan, rows, base)
    return rows + ([hot] if hot else [])


def env_table(c):
    """[{session, dev, dev_shift, stack_shift, project_id}] by the default rule, or [] in implicit mode."""
    plan, ws = c['_plan'], c['_workspace']
    if plan['implicit']:
        return []
    base = c['base_id'] or session_plan.project_name(session_plan.module_dir(c['_brain'], c['_module']), c['_brain']).lower()
    if not session_plan.is_legacy(ws.values()):
        return session_table(plan, base)
    main = main_session(plan, ws)
    rows, n = [], 0
    devs = [int(m.group(1)) for m in (re.search(r'dev(\d+)$', s['id'], re.I) for s in plan['sessions']) if m]
    hot = hotfix_env(plan)  # the hotfix session's numbers and shifts are taken too
    free, taken = max(devs + ([hot['dev']] if hot else []) or [0]), ({hot['dev']} if hot else set())
    for s in plan['sessions']:
        m = re.search(r'dev(\d+)$', s['id'], re.I)  # the dev's own number, else the next free one after the highest Dev
        if m and int(m.group(1)) not in taken:  # a number an earlier row already holds (api-dev1, web-dev1) is not reused
            dev = int(m.group(1))
        else:
            free += 1
            dev = free
        taken.add(dev)
        if s['id'] == main:
            rows.append({'session': s['id'], 'dev': dev, 'dev_shift': 0, 'stack_shift': 0, 'project_id': base})
        else:
            n += 1
            while hot and (100 * n == hot['dev_shift'] or 1000 * n == hot['stack_shift']):
                n += 1
            rows.append({'session': s['id'], 'dev_shift': 100 * n, 'dev': dev, 'stack_shift': 1000 * n,
                         'project_id': '%s-dev%d' % (base, dev)})
    hot = hot or hotfix_default(plan, rows, base)
    return rows + ([hot] if hot else [])


def table_text(rows):
    out = ['### Session environment', '', '| Session | Dev | Dev shift | Stack shift | Project id |', '|---|---|---|---|---|']
    out += ['| %(session)s | %(dev)d | %(dev_shift)d | %(stack_shift)d | %(project_id)s |' % r for r in rows]
    return '\n'.join(out)


def free_wave_id(ids):
    n = 1
    while 'WENV-%d' % n in ids:
        n += 1
    return 'WENV-%d' % n


def header_cells(text, wanted):
    """Cells of the first table header of the text that `wanted(normalised cells)` accepts, else None."""
    for ln in sd.strip_comments(text or ''):
        if ln.lstrip().startswith('|'):
            cells = sd.cells(ln)
            if not sd.is_sep(cells) and wanted(session_plan.norm_header(cells)):
                return cells
    return None


DEFAULT_HEADERS = {
    'task': '| Status | Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |',
    'exec': '| Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |',
    'time': '| Wave | Duration (sessions) | Duration (days) | Depends on | Session | Milestone | Estimated week |'}


def row_for(header, wid, title, tid, ses, ms, timeframe=False):
    """One table row built from the header of the table it goes into; a column it does not know holds a dash."""
    out = []
    for h in session_plan.norm_header(header):
        if re.match(r'(?:status|estado)', h):
            out.append('☐')
        elif re.search(r'\b(?:wave|ola)\b', h):
            out.append('**%s — %s**' % (wid, title) if timeframe else '**%s**' % wid)
        elif re.match(r'(?:tasks|tareas)', h):
            out.append(tid)
        elif re.match(r'(?:session|sesion)', h):
            out.append(ses or '—')
        elif re.match(r'(?:milestone|hito)', h):
            out.append(ms or '—')
        elif re.match(r'base branch', h):
            out.append('main')
        elif re.match(r'(?:duration|duracion)', h) and re.search(r'(?:sessions|sesiones|days|dias)', h):
            out.append('1')
        else:
            out.append('—')
    return '| ' + ' | '.join(out) + ' |'


def env_wave(c, wid=None):
    """{'wave': the wave dict, 'reason': None}, or {'wave': None, 'reason': why no environment wave is needed}."""
    plan = c['_plan']
    if plan['env_wave']:
        return {'wave': None, 'reason': 'already declared: %s' % plan['env_wave']}
    if c['stack'] == 'none':
        return {'wave': None, 'reason': 'no local stack declared (stack none): no environment wave needed'}
    if not c['hits']:
        return {'wave': None, 'reason': '0 hits: every local value is already per session, no environment wave needed'}
    wid = wid or free_wave_id({w['id'] for w in plan['waves']})
    tid = 'T-%s-1' % wid.replace('-', '')
    title = 'environment per session'
    ms = next((m['id'] for m in plan['milestones'] if m['waves'] and not m['reached']), None)
    legacy = session_plan.is_legacy(c['_workspace'].values())
    ses = main_session(plan, c['_workspace']) if legacy or plan['implicit'] else first_dev(plan)
    notes = []
    if not plan['implicit'] and not ses:
        notes.append('no Workspace main session: set the Session cell by hand' if legacy else 'no dev session: set the Session cell by hand')
    if not plan['implicit'] and not ms:
        notes.append('every milestone is reached: add a milestone and set the Milestone cell')
    base = session_plan.module_dir(c['_brain'], c['_module'])
    task_h = header_cells(session_plan.read(os.path.join(base, 'task.md')), lambda h: bool(h) and any(re.match(r'(?:status|estado)', x) for x in h)
                          and any(re.search(r'\b(?:wave|ola)\b', x) for x in h))
    exec_h = header_cells(session_plan.read(os.path.join(base, 'execute.md')), lambda h: any(re.search(r'\b(?:wave|ola)\b', x) for x in h)
                          and any(re.match(r'(?:tasks|tareas)', x) for x in h) and not any(re.match(r'(?:status|estado)', x) for x in h))
    tf_file, time_h = None, None
    for name in session_plan.TIMEFRAMES:
        h = header_cells(session_plan.read(os.path.join(base, name)), lambda h: any(re.search(r'(?:duration|duracion)\s*\((?:sessions|sesiones)\)', x) for x in h))
        if h:
            tf_file, time_h = name, h
            break
    if not task_h:
        notes.append('task.md has no wave map header: the default columns are used')
    if not exec_h:
        notes.append('execute.md section 5 has no wave map header: the default columns are used')
    if not time_h:
        notes.append('no timeframe plan with a `Duration (sessions)` column: the default columns are used')
    dh = {k: sd.cells(v) for k, v in DEFAULT_HEADERS.items()}
    task_h, exec_h, time_h = task_h or dh['task'], exec_h or dh['exec'], time_h or dh['time']
    return {'wave': {'id': wid, 'title': title, 'session': ses, 'milestone': ms, 'depends': [], 'tasks': [tid],
                     'row': row_for(task_h, wid, title, tid, ses, ms), 'row_execute': row_for(exec_h, wid, title, tid, ses, ms),
                     'row_timeframe': row_for(time_h, wid, title, tid, ses, ms, True), 'timeframe_file': tf_file,
                     'goal': GOAL, 'task_lines': TASK_LINES % tid, 'scope': [f['file'] for f in c['files']],
                     'dod': ['env-census --brain <docs_dir> --expect-zero' + (' --root %s/%s' % (plan['root'], ses) if ses and not legacy and not plan['implicit'] else ''), DOD_HUMAN],
                     'line': '> **Env wave:** %s' % wid, 'notes': notes}, 'reason': None}


GOAL = ('every fixed local value of the repos (port, container name, stack project id) becomes the base value plus the session\'s '
        'shift, so two developers\' local stacks run at the same time without touching each other.')
TASK_LINES = ('%s: in each SCOPE file replace the fixed value by the standard form, base value kept for the main clone: '
              'dev-server port `$((<base port> + SESSION_DEV_SHIFT))`, local stack port `$((<base port> + SESSION_STACK_SHIFT))`, '
              'project id and container names `${SESSION_PROJECT_ID}`; mark a value that must stay fixed with `%s`.' % ('%s', MARKER))


def wave_text(c, w):
    if w['wave'] is None:
        return w['reason']
    x = w['wave']
    out = ['## %s — %s (infrastructure)' % (x['id'], x['title']), '',
           '[1] Paste under the wave map table of task.md (new row):', x['row'], '',
           '[2] Paste under the wave map table of execute.md section 5 (new row):', x['row_execute'], '',
           '[3] Paste under the schedule table of %s (new row, duration 1 session):' % (x['timeframe_file'] or 'the timeframe plan'),
           x['row_timeframe'], '',
           '[4] Paste into execute.md section 5, replacing any older `Env census` line (no `Env wave` line is declared yet):',
           c['line'], x['line'], '',
           '[5] Content for the section 7 prompt of %s (the planner renders it into the prompt):' % x['id'],
           'GOAL: ' + x['goal'], 'TASKS:', '- ' + x['task_lines'], 'SCOPE manifest (the census files):']
    out += ['- `%s`' % f for f in x['scope']]
    out += ['DoD:', '- `%s` exits 0' % x['dod'][0],
            '- %s (the main stack and one dev stack up together, distinct ports and containers)' % x['dod'][1]]
    if x['notes']:
        out += [''] + ['note: ' + n for n in x['notes']]
    return '\n'.join(out)


def census_text(c):
    out = ['env census · root %s · %d repo(s) · stack %s%s' % (
        c['root'], len(c['repos']), c['stack'], (' (%s)' % ', '.join(c['declared']['files'])) if c['declared']['files'] else ''),
        'exclude archived or legacy repos: add `> **Env census ignore:** <glob>, <glob>` to execute.md section 5 '
        '(globs match <repo>/<path>, for example `old-repo/**`)']
    if c['files']:
        out += ['', '| File | Hits | Values | Kind |', '|---|---|---|---|']
        out += ['| %s | %d | %s | %s |' % (f['file'], f['hits'], ', '.join(f['values']), f['kind']) for f in c['files']]
    else:
        out.append('no hits')
    if c['comments']:
        out += ['', 'comment-only lines (not counted): %d' % len(c['comments'])]
        out += ['- %s:%d %s' % (x['file'], x['line'], ', '.join(x['values'])) for x in c['comments']]
    if c['not_local']:
        out += ['', 'not local (compose files and values named prod, production, staging or deploy; not counted): %d' % len(c['not_local'])]
        out += ['- ' + x for x in c['not_local']]
    e = c['exempt']
    if any(e.values()):
        out += ['', 'not counted: %d SESSION_ fallback line(s) · %d marked line(s) · %d marked file(s) · %d ignored file(s)'
                % (e['session_var'], e['marker_lines'], e['marker_files'], e['ignored_files'])]
    out += ['', c['line']]
    return '\n'.join(out)


def prompt_values(c):
    """[{wave, phase, line, value}] of the fixed main-clone values in the section-7 fences of the open waves of own
    sessions: localhost URLs, declared ports and container names (the census patterns) and `<root>/<repo>` paths.
    SESSION_ lines and the SESSION/ENV/REBASE stamp lines are not counted."""
    plan, ws = c['_plan'], c['_workspace']
    if plan['implicit']:
        return []
    root = os.path.expanduser(plan['root'])
    path = os.path.join(session_plan.module_dir(c['_brain'], c['_module']), 'execute.md')
    blocks = session_plan.s7_blocks(session_plan.read(path), numbered=True)
    own = {s['id'] for s in plan['sessions'] if ws.get(s['id']) != 'main'}
    sessions = {s['id'].casefold() for s in plan['sessions']}
    pats, path_rx = c['_pats'], session_plan.repo_path_rx(root)
    rows = []
    for w in plan['waves']:
        if w['closed'] or w['session'] not in own:
            continue
        fence, phase = None, '-'
        for n, ln in blocks.get(w['id'], []):
            h = session_plan.S7_HEAD.match(ln)
            if not fence and h:
                phase = h.group(2) or '-'
            if ln.startswith('```'):
                fence = session_plan.track_fence(fence, ln)
                continue
            if not fence or SESSION_RX.search(ln) or session_plan.stamped(ln):
                continue
            vals = line_values(ln, pats)
            for m in path_rx.finditer(ln):
                v = '%s/%s' % (m.group(1), m.group(2))
                if m.group(2).casefold() not in sessions and m.group(2) in c['repos'] and v not in vals:
                    vals.append(v)
            rows += [{'wave': w['id'], 'phase': phase, 'line': n, 'value': v} for v in vals]
    return rows


def prompts_text(rows):
    out = ['| Wave | Phase | Line | Value |', '|---|---|---|---|'] if rows else ['no fixed values']
    out += ['| %(wave)s | %(phase)s | %(line)d | %(value)s |' % r for r in rows]
    return '\n'.join(out + ['', prompts_line(rows)])


def prompts_line(rows):
    return 'ENV PROMPTS: %d fixed values in %d waves' % (len(rows), len({r['wave'] for r in rows}))


def expect_zero_problem(c, module):
    """Why a zero-hit answer would be false, or None: the root is missing, no repo was scanned, or the root is a session folder
    that lacks a repo of its session (`Repos` of the Sessions table; `all` or empty = every original clone under the project root)."""
    root = os.path.abspath(os.path.expanduser(c['root']))
    if not os.path.isdir(root):
        return 'root folder not found: %s' % c['root']
    if not c['repos']:
        return 'no repo was scanned under %s' % c['root']
    path = os.path.join(session_plan.module_dir(c['_brain'], module), 'execute.md')
    rows = session_plan.parse_sessions(session_plan.section5(session_plan.read(path) or ''))
    ses = next((r for r in rows if r['id'].lower() == os.path.basename(root).lower() and r['workspace'] in ('own', 'hotfix')), None)
    if not ses:
        return None
    ids = [r['id'] for r in rows]
    want = session_plan.clones_under(os.path.dirname(root), ids) if ses['all'] else [r for r in ses['repos'] if r]
    lost = [r for r in want if r not in c['repos']]
    if lost:
        return 'session folder %s lacks %s (Repos of %s: %s): its clones are not all there, run session-workspace --create --apply' % (
            c['root'], ', '.join(lost), ses['id'], ', '.join(want))
    return None


def main(argv=None):
    ap = Parser(description='Census of fixed local-environment values (ports, stack ids, localhost URLs) in the repos.')
    ap.add_argument('--brain', required=True)
    ap.add_argument('--module')
    ap.add_argument('--root')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--expect-zero', action='store_true')
    ap.add_argument('--prompts', action='store_true',
                    help='list the fixed main-clone values in the section-7 prompts of the open own-session waves')
    ap.add_argument('--id', help='with --wave: the wave id to use instead of the first free WENV-<n>')
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--table', action='store_true')
    mode.add_argument('--wave', action='store_true')
    args = ap.parse_args(argv)
    if args.id and not args.wave:
        ap.error('--id goes with --wave')
    brain = os.path.abspath(os.path.expanduser(args.brain))
    if not os.path.isdir(brain):
        ap.error('brain dir not found: %s' % brain)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    c = census(brain, args.module, args.root)
    if args.expect_zero:  # a census that scanned nothing proves nothing
        bad = expect_zero_problem(c, args.module)
        if bad:
            print('error: --expect-zero: ' + bad, file=sys.stderr)
            return 1
    elif not os.path.isdir(os.path.expanduser(c['root'])):
        print('warning: root folder not found: %s' % c['root'], file=sys.stderr)
    if args.prompts:
        pr = prompt_values(c)
        if args.json:
            print(json.dumps({'prompts': pr, 'count': len(pr), 'waves': len({r['wave'] for r in pr}), 'line': prompts_line(pr)},
                             indent=2, sort_keys=True, ensure_ascii=False))
        else:
            print(prompts_text(pr))
        return 1 if args.expect_zero and pr else 0
    rows, wave = env_table(c), env_wave(c, args.id)
    if args.json:
        pub = {k: v for k, v in c.items() if not k.startswith('_')}
        pub['table'], pub['wave'] = rows, wave['wave']
        print(json.dumps(pub, indent=2, sort_keys=True, ensure_ascii=False))
    elif args.table:
        print(table_text(rows) if rows else 'implicit plan (no Session column): one session, no environment table')
    elif args.wave:
        print(wave_text(c, wave))
    else:
        print(census_text(c))
    return 1 if args.expect_zero and c['hits'] else 0


if __name__ == '__main__':
    sys.exit(main())
