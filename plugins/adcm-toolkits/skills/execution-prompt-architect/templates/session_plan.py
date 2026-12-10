#!/usr/bin/env python3
"""session-plan - sessions, milestones and layout of a brain's waves (stdlib only).

Reads the wave map (task.md, else execute.md section 5), the `Max sessions`, `Root`, `Env census` and
`Env wave` lines and the Sessions, Session environment and Milestones tables of execute.md section 5, and
the wave durations of the timeframe plan (ES/EN names, a `Duration (sessions)` or `Sessions` column, default 1).
A wave map without a `Session` column is IMPLICIT mode: one session named after the project, no milestones,
every wave waits for its deps and the previous wave. A session is one developer: a `Repos` cell `all`, empty or
`—` means every git clone directly under the root that is not a session folder (a row with a dash in BOTH Repos
and Workspace is the old brain-only session: no repos, cwd = the brain, and a warning to re-plan).
A wave is closed when it is ✅ done, 🔀 merged (any tag) or ⛔ with a superseded tag (supersed, superad, sustitu,
reemplaz). Closed waves carry no Session or Milestone duty, sit in milestone H0 with width 0, are never stamped,
take no place in their session's order and block nobody. A started wave (🔄) waits only for its dependencies.

Usage:
  session_plan.py --brain DIR [--module M] [--root DIR] (--check | --json | --stamp | --add-columns)

  --check  print errors and warnings; exit 0 clean, 1 with errors
  --json   print the layout (sorted keys, no timestamps); exit 1 when it carries errors
  --stamp  write `SESSION: <S> · cwd <cwd> · waits <W..|—>` as the 2nd line inside every pending
           section-7 fence; the cwd is the session's ROOT `<root>/<S>` (the folder that holds its clones, one per
           session, never a clone), the project root (nearest folder holding the brain and the root) for the `main` session, the brain for a
           session without repos; open the session there, reach a repo by an absolute path or `cd <repo>`.
           Own sessions with an environment row add
           `ENV: <root>/<S>/.session-env · dev N · dev shift D · stack shift S` as the 3rd; plans of two or more
           sessions add `REBASE: fetch and rebase onto origin/<base> when another session's MR merges, at phase
           start and before opening or updating the MR; then repeat the DoD (execute.md section 5)`, <base> from
           the wave's Base branch cell, default main) and rewrite repo
           paths <root>/<repo> <-> <root>/<Session>/<repo> (also relative `<root name>/<repo>`) to the wave's
           session; idempotent; runs under the brain lock; refuses on errors or in implicit mode;
           never touches closed waves.
  --add-columns  insert `Session` and `Milestone` before `Depends on` in the wave-map tables of task.md and
           execute.md section 5 that lack them, a `—` in every regular row (a malformed row is skipped with a
           warning naming its line); idempotent; runs under the brain lock.
Root order: --root (a parent that holds a `projects/` folder resolves to it), else the `> **Root:** <path>`
line of execute.md (relative to the brain), else the nearest ancestor of the brain with a `projects/` folder.
Exit codes: 0 ok · 1 errors/refused (an unclosed prompt fence refuses --stamp and names its line) · 64 usage ·
75 brain lock timeout.
"""
import argparse
import contextlib
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import status_digest as sd  # noqa: E402  (header, table and dependency rules shared with the digest)
except ImportError:
    print('session-plan: status_digest.py missing next to session_plan.py: renovate the brain', file=sys.stderr)
    sys.exit(1)

try:
    import brain_lock  # noqa: E402
except ImportError:
    brain_lock = None
LOCK_TIMEOUT = brain_lock.LockTimeout if brain_lock else ()

GLYPHS = '✅🔄⛔⏸☐🔀'
NAME_RX = re.compile(r'^[A-Z][A-Za-z0-9]+-[A-Z][A-Za-z0-9]+$')
# Project id and Preview land in `.session-env`, which a shell sources: a plain identifier or nothing (session_workspace uses this one).
SAFE_ENV_VALUE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*\Z')
DASH = ('', '—', '–', '-', 'n/a')
SESSION_LINE = re.compile(r'^SESSION: (\S+) · cwd (.+?) · waits (.+)$')
ENV_LINE = re.compile(r'^ENV: (\S+) · dev (-?\d+) · dev shift (-?\d+) · stack shift (-?\d+)$')
REBASE_LINE = ("REBASE: fetch and rebase onto origin/%s when another session's MR merges, at phase start and before "
               "opening or updating the MR; then repeat the DoD (execute.md section 5)")
REBASE_RX = re.compile('^' + re.escape(REBASE_LINE).replace('%s', r'\S+') + '$')
SUPERSEDED = re.compile(r'supersed|superad|sustitu|reemplaz')  # renovate_check.SUPERSEDED keeps the same words
CENSUS_RX = re.compile(r'^(\d+)\s*hits?\s*·\s*(\d+)\s*files?\s*·\s*stack\s+(supabase|compose|none)\s*·\s*(\d{4}-\d{2}-\d{2})$')
MIGRATES = re.compile(r'\b(?:supabase\s+(?:db\s+(?:reset|push)|migration\s+up)|prisma\s+(?:migrate|db\s+push)|'
                      r'db:(?:migrate|reset|setup)|alembic\s+(?:upgrade|downgrade)|drizzle-kit\s+(?:push|migrate)|'
                      r'(?:knex|sequelize|typeorm|flyway|goose)\s+(?:\S+\s+)?migrat\w*|manage\.py\s+migrate|'
                      r'migrate\s+(?:dev|deploy|reset|up|latest))\b', re.I)
S7_HEAD = re.compile(r'^### (?:(?:(?:Ola|Wave) )?([A-Z][A-Za-z0-9-]*) · ([a-e])|(?:Ola|Wave) ([A-Z][A-Za-z0-9-]*))\s*(.*)$')
DELIVERY = re.compile(r'^##\s+(?:Entrega|Delivery)\b')
TIMEFRAMES = ('plan-timeframe.md', 'timeframe-plan.md')
DETAILED = ('plan-detallado.md', 'detailed-plan.md')
TITLE_SEP = r'\s*[—–:-]\s*'


class Parser(argparse.ArgumentParser):
    def error(self, message):
        print('usage error: ' + message, file=sys.stderr)
        sys.exit(64)


def read(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            return fh.read()
    except OSError:
        return None


def tilde(path):
    home = os.path.expanduser('~')
    return '~' + path[len(home):] if path == home or path.startswith(home + os.sep) else path


def cell(c):
    t = sd.tidy(c)
    return None if t.lower() in DASH else t


def norm_header(row):
    return [sd.norm(sd.plain(c)) for c in row]


def module_dir(brain, module):
    return os.path.join(brain, module.strip('/')) if module else brain


def s7_start(lines):
    """Index of execute.md's `## 7.` heading, or None."""
    return next((i for i, l in enumerate(lines) if re.match(r'^##\s*7\.', l)), None)


def ends_s7(line):
    """Section 7 ends at the next `## ` heading that is not an Entrega/Delivery heading."""
    return line.startswith('## ') and not DELIVERY.match(line)


def repo_path_rx(root_path):
    """`<root>/<seg1>[/<seg2>]` with the root in absolute, ~ or relative `<root name>` form; groups: root, seg1, seg2."""
    ab = os.path.abspath(root_path)
    forms = sorted({ab, tilde(ab), os.path.basename(ab)} - {''}, key=len, reverse=True)
    return re.compile(r'(?<![\w.~/-])(%s)/([A-Za-z0-9._-]*[A-Za-z0-9_-])(?:/([A-Za-z0-9._-]*[A-Za-z0-9_-]))?' % '|'.join(re.escape(f) for f in forms))


def is_relative(m):
    """True when a repo_path_rx match uses the relative `<root name>/...` form."""
    return not m.group(1).startswith(('/', '~'))


def stamped(line):
    """The SESSION, ENV and REBASE lines are stamped output, never evidence or rewrite targets."""
    return bool(SESSION_LINE.match(line) or ENV_LINE.match(line) or REBASE_RX.match(line))


def is_closed(glyph, tag):
    """The one closed rule: ✅ done, 🔀 merged (any tag) or ⛔ with a superseded tag."""
    return glyph in ('✅', '🔀') or (glyph == '⛔' and bool(SUPERSEDED.search(sd.norm(tag or ''))))


# ---------------------------------------------------------------- parse
def parse_meta(text):
    """The `> **Root:**`, `> **Env census:**` and `> **Env wave:**` quote lines of execute.md:
    {root, census, census_error, env_wave}; the first of each wins."""
    out = {'root': None, 'census': None, 'census_error': None, 'env_wave': None}
    for ln in sd.strip_comments(text or ''):
        if not ln.lstrip().startswith('>'):
            continue
        p = sd.tidy(ln).lstrip('> ').strip()
        m = re.match(r'(?i)(root|ra[ií]z|env census|env wave)\s*:\s*(.*)$', p)
        if not m:
            continue
        key, val = m.group(1).lower(), m.group(2).strip()
        if key == 'env census':
            if out['census'] is None and out['census_error'] is None:
                c = CENSUS_RX.match(val)
                if c:
                    out['census'] = {'hits': int(c.group(1)), 'files': int(c.group(2)), 'stack': c.group(3),
                                     'date': c.group(4)}
                else:
                    out['census_error'] = val
        elif key == 'env wave':
            if out['env_wave'] is None:
                out['env_wave'] = None if val.lower() in DASH else re.split(r'[\s,;·]+', val)[0].rstrip('.:;')
        elif out['root'] is None and val and val.lower() not in DASH:
            out['root'] = val
    return out


def project_root(brain, root):
    """The PROJECT ROOT: the nearest folder that holds both the brain and the workspace root; the brain's parent
    when root is empty, the two share no folder (other drive), or the shared one is the filesystem root, the home
    directory or a folder above it, or the brain or the root itself. A brain given as a symlink is resolved first."""
    b = os.path.abspath(brain)
    if os.path.islink(b):
        b = os.path.realpath(b)
    fallback = os.path.dirname(b)
    if not root:
        return fallback
    r = os.path.abspath(os.path.expanduser(root))
    try:
        common = os.path.commonpath([b, r])
    except ValueError:
        return fallback
    home = os.path.abspath(os.path.expanduser('~'))
    if common in (os.path.abspath(os.sep), home, b, r) or home.startswith(common + os.sep):
        return fallback
    return common


def find_root(brain, override, declared=None):
    """(root path, exists): --root, else the `Root:` line (relative to the brain), else the legacy walk up to
    the nearest ancestor that holds a `projects/` folder."""
    if override:
        p = os.path.abspath(os.path.expanduser(override))
        if os.path.basename(p) != 'projects' and os.path.isdir(os.path.join(p, 'projects')):
            p = os.path.join(p, 'projects')
        return p, os.path.isdir(p)
    if declared:
        p = os.path.expanduser(declared)
        p = os.path.abspath(p if os.path.isabs(p) else os.path.join(brain, p))
        return p, os.path.isdir(p)
    d = brain
    while True:
        if os.path.isdir(os.path.join(d, 'projects')):
            return os.path.join(d, 'projects'), True
        up = os.path.dirname(d)
        if up == d:
            return os.path.join(os.path.dirname(brain), 'projects'), False
        d = up


def wave_sections(text):
    """Lines of every wave-map section of the document, heading line first."""
    lines = sd.strip_comments(text or '')
    return [lines[s['start']:s['end']] for s in sd.sections(lines) if s['kind'] == 'waves']


def wave_tables(text, first_section=False):
    """[(header index dict, [(row cells, 1-based line)], header width, (first, end) line indexes)] of every
    wave-map table of the wave-map sections, or of the first one only (escaped pipes stay inside their cell)."""
    lines = sd.strip_comments(text or '')
    out = []
    for s in [s for s in sd.sections(lines) if s['kind'] == 'waves'][:1 if first_section else None]:
        i = s['start'] + 1
        while i < s['end']:
            j = i
            while j < s['end'] and lines[j].lstrip().startswith('|'):
                j += 1
            rows = [(c, k + 1) for k in range(i, j) for c in [sd.cells(lines[k])] if not sd.is_sep(c)]
            ix = sd.wave_header(rows[0][0]) if rows else None
            if ix:
                h = norm_header(rows[0][0])
                ix['session'] = next((k for k, x in enumerate(h) if x in ('session', 'sesion')), None)
                ix['milestone'] = next((k for k, x in enumerate(h) if x in ('milestone', 'hito')), None)
                ix['base'] = sd.col(h, r'(?:base|rama)\b')
                out.append((ix, rows[1:], len(rows[0][0]), (i, j)))
            i = max(j, i + 1)
    return out


def closing_pipe(line):
    """True when a table row ends with an unescaped `|`."""
    s = line.rstrip()
    return s.endswith('|') and not s.endswith('\\|')


def parse_wave_map(text, name='task.md'):
    """({id: row}, order, has_session_column, [(wave, malformed-row message)]) of the first wave-map table with
    wave rows. With a Session column every wave row must have the header's cell count and a closing pipe."""
    raw = (text or '').split('\n')
    for ix, body, n, _ in wave_tables(text):
        rows, order, bad = {}, [], []
        for c, line in body:
            r = sd.wave_row(c, ix, n)
            if not r or r['id'] in rows:
                continue
            regular = len(c) == n
            if ix['session'] is not None and (not regular or not closing_pipe(raw[line - 1])):
                bad.append((r['id'], '%s line %d: malformed row: %s (wave %s)' % (
                    name, line, 'no closing pipe' if regular else '%d cells, expected %d' % (len(c), n), r['id'])))
                r['malformed'] = True
            for key in ('session', 'milestone', 'base'):
                r[key] = cell(c[ix[key]]) if regular and ix[key] is not None else None
            rows[r['id']] = r
            order.append(r['id'])
        if order:
            return rows, order, ix['session'] is not None, bad
    return {}, [], False, []


def section5(text):
    """Lines of the wave-map section of execute.md (headings kept) or []."""
    secs = wave_sections(text)
    return secs[0] if secs else []


def sub_tables(lines, names):
    """Cell tables under the first `###` heading whose normalised text starts with one of `names`."""
    seg, on = [], False
    for ln in lines:
        m = re.match(r'#{3,}\s+(.*)$', ln)
        if m or re.match(r'#{1,2}\s', ln):
            on = bool(m) and sd.norm(sd.plain(m.group(1))).startswith(names)
            continue
        if on:
            seg.append(ln)
    return sd.tables(seg)


def parse_sessions(lines):
    for tb in sub_tables(lines, ('sessions', 'sesiones')):
        h = norm_header(tb[0])
        ci = sd.col(h, r'(?:session|sesion)')
        if ci is None:
            continue
        gi, ri = sd.col(h, r'(?:goal|meta|objetivo)'), sd.col(h, r'repos')
        wi, pi = sd.col(h, r'(?:workspace|espacio)'), sd.col(h, r'(?:preview|vista)')
        out = []
        for c in tb[1:]:
            get = lambda i: cell(c[i]) if i is not None and i < len(c) else None  # noqa: E731
            sid = get(ci)
            if sid:
                repos = [x.strip() for x in (get(ri) or '').split(',') if x.strip() and x.strip() not in DASH]
                ws = sd.norm(get(wi) or '')
                brain_only = not get(ri) and not get(wi)  # the previous release's brain-only session
                out.append({'id': sid, 'goal': get(gi) or '', 'repos': repos, 'preview': get(pi),
                            'workspace': 'main' if ws == 'main' else 'own', 'brain_only': brain_only,
                            'all': not brain_only and (not repos or [sd.norm(r) for r in repos] in (['all'], ['todos']))})
        return out
    return []


def parse_env(lines):
    """(rows, table present) of the `### Session environment` table:
    | Session | Dev | Dev shift | Stack shift | Project id |; a non-integer number is listed in row['bad']."""
    for tb in sub_tables(lines, ('session environment', 'entorno de sesion')):
        h = norm_header(tb[0])
        ci = sd.col(h, r'(?:session|sesion)')
        if ci is None:
            continue
        cols = {'dev': sd.col(h, r'dev$'), 'dev_shift': sd.col(h, r'dev\s*shift'),
                'stack_shift': sd.col(h, r'stack\s*shift'), 'project_id': sd.col(h, r'(?:project|proyecto)')}
        out = []
        for c in tb[1:]:
            get = lambda i: cell(c[i]) if i is not None and i < len(c) else None  # noqa: E731
            sid = get(ci)
            if not sid:
                continue
            row, bad = {'session': sid, 'project_id': get(cols['project_id'])}, []
            for k in ('dev', 'dev_shift', 'stack_shift'):
                v = get(cols[k])
                row[k] = int(v) if v and re.fullmatch(r'[+-]?\d+', v) else None
                if row[k] is None:
                    bad.append(k.replace('_', ' ').capitalize())
            row['bad'] = bad
            out.append(row)
        return out, True
    return [], False


def clones_under(root, skip):
    """Git clones directly under the root (a `.git` dir or file), sorted, skipping session folders (any case)."""
    try:
        names = os.listdir(root)
    except OSError:
        return []
    low = {s.lower() for s in skip}
    return sorted(n for n in names if n.lower() not in low and os.path.isdir(os.path.join(root, n))
                  and os.path.exists(os.path.join(root, n, '.git')))


def parse_milestones(lines):
    for tb in sub_tables(lines, ('milestones', 'hitos')):
        h = norm_header(tb[0])
        ci = sd.col(h, r'(?:milestone|hito)')
        if ci is None:
            continue
        ti, ei = sd.col(h, r'(?:title|titulo)'), sd.col(h, r'(?:exit|salida)')
        out = []
        for c in tb[1:]:
            get = lambda i: sd.tidy(c[i]) if i is not None and i < len(c) else ''  # noqa: E731
            if get(ci) and get(ci) not in DASH:
                out.append({'id': get(ci), 'title': get(ti), 'exit': get(ei)})
        return out
    return []


def parse_max(text):
    for ln in sd.strip_comments(text or ''):
        m = re.match(r'(?:>\s*)?max\w*\.?\s*(?:de\s+)?(?:sessions|sesiones)(?:\s+simultaneas)?\s*:?\s*(\d+)\b',
                     sd.norm(sd.plain(ln)))
        if m:
            return int(m.group(1))
    return None


def parse_durations(base):
    out = {}
    for name in TIMEFRAMES:
        text = read(os.path.join(base, name))
        if text is None:
            continue
        for tb in sd.tables(sd.strip_comments(text)):
            h = norm_header(tb[0])
            di = sd.col(h, r'(?:duration|duracion)\s*\((?:sessions|sesiones)\)')
            di = sd.col(h, r'(?:sessions|sesiones)$') if di is None else di
            if di is None:
                continue
            for c in tb[1:]:
                if di >= len(c):
                    continue
                wid = next((sd.wave_id(x) for x in c[:2] if sd.wave_id(x)), None)
                num = re.search(r'\d+(?:[.,]\d+)?', c[di])
                if wid and num:
                    out[wid[0]] = max(1, int(math.ceil(float(num.group(0).replace(',', '.')))))
            return out
    return out


def project_name(base, brain):
    for name in ('task.md', 'execute.md'):
        text = read(os.path.join(base, name))
        if text:
            lines = sd.strip_comments(text)
            n, _ = sd.parse_header(lines, sd.sections(lines))
            if n:
                return re.sub(r'[^A-Za-z0-9]+', '', n) or n
    return os.path.basename(brain) or 'Project'


def unknown_deps(text, ids):
    t = sd.tidy(text)
    rest = re.sub(sd.id_rx(ids), ' ', t)
    return [w for w in re.split(r'[\s,;/&()+]+', rest) if re.fullmatch(r'[A-Z][A-Za-z0-9-]*\d[A-Za-z0-9-]*', w)]


# ---------------------------------------------------------------- plan
def toposort(items, deps_of):
    """Map order, but a wave never precedes a dependency inside `items`; a cycle falls back to map order."""
    left, out, ids = list(items), [], set(items)
    while left:
        pick = next((w for w in left if all(d not in ids or d in out for d in deps_of[w])), None)
        pick = pick or left[0]
        left.remove(pick)
        out.append(pick)
    return out


def find_cycle(order, deps):
    state, stack = {}, []

    def visit(w):
        state[w] = 1
        stack.append(w)
        for d in deps[w]:
            if state.get(d) == 1:
                return stack[stack.index(d):] + [d]
            if d not in state:
                found = visit(d)
                if found:
                    return found
        state[w] = 2
        stack.pop()
        return None
    for w in order:
        if w not in state:
            found = visit(w)
            if found:
                return found
    return None


def wave_titles(base, order):
    """{wave: title} from the detailed plan's `## Wave|Ola <id> — <title>` heading (a trailing gate marker is
    stripped), else the first cell of the timeframe row `**<id> — <title>**`, else ''. Never the Tasks cell."""
    det = next((t for t in (read(os.path.join(base, n)) for n in DETAILED) if t), '')
    tf = next((t for t in (read(os.path.join(base, n)) for n in TIMEFRAMES) if t), '')
    out = {}
    for w in order:
        m = re.search(r'^##\s+(?:Wave|Ola)\s+%s%s(.+?)\s*$' % (re.escape(w), TITLE_SEP), det, re.M | re.I)
        t = re.sub(r'[\s⚠️✅⛔⏸🔄☐]+$', '', m.group(1)).strip() if m else ''
        if not t:
            m = re.search(r'^\|\s*\*\*(?:(?:Wave|Ola)\s+)?%s%s([^*|]+?)\s*\*\*' % (re.escape(w), TITLE_SEP), tf, re.M | re.I)
            t = m.group(1).strip() if m else ''
        out[w] = t
    return out


def track_fence(fence, line):
    """The open fence (its backtick run) after `line`, given the one open before it (None = outside a fence):
    a backtick run opens a fence; a bare run at least as long closes it."""
    f = re.match(r'^(`{3,})', line)
    if not f:
        return fence
    return None if fence and len(f.group(1)) >= len(fence) and not line.strip(' `') else (fence or f.group(1))


def s7_blocks(exec_text, numbered=False):
    """{wave: [lines]} of execute.md section 7 under each wave heading (a heading inside a fence is body text);
    numbered=True gives (1-based line number, line) pairs."""
    lines = (exec_text or '').split('\n')
    start = s7_start(lines)
    out = {}
    if start is None:
        return out
    cur, fence = None, None
    for n, line in enumerate(lines[start + 1:], start + 2):
        fence = track_fence(fence, line)
        h = None if fence else S7_HEAD.match(line)
        if not fence and ends_s7(line):
            break
        if h:
            cur = h.group(1) or h.group(3)
        if cur:
            out.setdefault(cur, []).append((n, line) if numbered else line)
    return out


def build(brain, module, root_override):
    """(plan, {session id: 'main'|'own'}); the workspace map feeds --stamp and is not part of the JSON contract."""
    base = module_dir(brain, module)
    errors, warnings = [], []
    task_rows, task_order, task_ses, task_bad = parse_wave_map(read(os.path.join(base, 'task.md')))
    exec_text = read(os.path.join(base, 'execute.md'))
    exec_rows, exec_order, exec_ses, exec_bad = parse_wave_map(exec_text, 'execute.md')
    rows, order = (task_rows, task_order) if task_order else (exec_rows, exec_order)
    explicit = task_ses or exec_ses
    meta = parse_meta(exec_text)
    root, root_exists = find_root(brain, root_override, meta['root'])
    plan = {'implicit': not explicit, 'max_sessions': None, 'root': tilde(root),
            'project_root': tilde(project_root(brain, root)), 'errors': errors,
            'warnings': warnings, 'total': 0, 'sessions': [], 'milestones': [], 'waves': [], 'edges': [],
            'env_census': meta['census'], 'env_wave': meta['env_wave']}
    if not order:
        errors.extend(msg for _, msg in task_bad + exec_bad)
        errors.append('no wave map found (task.md or execute.md section 5)')
        return plan, {}
    # rows are task.md's whenever it has a map, so its Status glyph wins (the execute.md map has none)
    glyph = {w: (rows[w]['glyph'] if (rows[w]['glyph'] or '') in GLYPHS else '☐') for w in order}
    closed = {w: is_closed(glyph[w], rows[w]['tag']) for w in order}
    for w, msg in task_bad + exec_bad:  # a malformed row of a closed wave only warns
        (warnings if closed.get(w) else errors).append(msg)
    if task_order and exec_order:
        for w in task_order:
            if w not in exec_rows and not closed[w]:
                warnings.append('wave %s is open in task.md but missing from the execute.md section 5 wave map' % w)
    dur = parse_durations(base)
    undated = sum(1 for w in order if not closed[w] and w not in dur)
    if undated:
        warnings.append('%d open wave(s) have no duration in the timeframe plan: each counts as 1 session' % undated)
    tok = sd.id_rx(order)
    deps = {}
    for w in order:
        deps[w], _ = sd.parse_deps(rows[w]['dep'], order, tok)
        for u in unknown_deps(rows[w]['dep'], order):
            errors.append('wave %s depends on unknown wave %s' % (w, u))
    cyc = find_cycle(order, deps)
    if cyc:
        errors.append('dependency cycle: ' + ' -> '.join(cyc))
    sec5 = section5(exec_text)
    sessions, milestones = parse_sessions(sec5), parse_milestones(sec5)
    plan['max_sessions'] = parse_max(exec_text)
    ses_of = {w: rows[w]['session'] for w in order}
    ms_of = {w: rows[w]['milestone'] for w in order}
    malformed = {w for w in order if rows[w].get('malformed') or exec_rows.get(w, {}).get('malformed')}
    if explicit:
        for w in order:
            if w not in exec_rows:
                continue
            ex = exec_rows[w]
            if ses_of[w] is None:  # a column missing in task.md is read from execute.md section 5
                ses_of[w] = ex['session']
            if ms_of[w] is None:
                ms_of[w] = ex['milestone']
            if not closed[w] and task_order and task_rows[w]['session'] and ex['session'] \
                    and task_rows[w]['session'] != ex['session']:
                errors.append('wave %s: Session %s in execute.md section 5 differs from %s in task.md'
                              % (w, ex['session'], task_rows[w]['session']))
    title = wave_titles(base, order)
    for w in order:
        title[w] = title[w] or rows[w]['title']
    if not explicit:
        return implicit_plan(plan, brain, base, order, deps, glyph, closed, title, dur), {}
    for s in sessions:  # a session is one developer: `all` / empty / — = every clone under the root
        if s['all']:
            s['repos'] = clones_under(root, [x['id'] for x in sessions])
    legacy = [s['id'] for s in sessions if s['brain_only']]
    if legacy:
        warnings.append('session%s %s: Repos — and Workspace — is the old brain-only session (no repos, cwd = the '
                        'brain); brain-only sessions ended: re-plan the brain with "planifica sesiones"'
                        % ('s' if len(legacy) > 1 else '', ', '.join(legacy)))
    env_rows, env_table = parse_env(sec5)
    ctx = {'order': order, 'deps': deps, 'glyph': glyph, 'closed': closed, 'malformed': malformed, 'title': title,
           'dur': dur, 'ses_of': ses_of, 'ms_of': ms_of, 'sessions': sessions, 'milestones': milestones,
           'root': root, 'root_exists': root_exists, 'env_rows': env_rows, 'env_table': env_table, 'meta': meta,
           'blocks': s7_blocks(exec_text)}
    explicit_plan(plan, brain, ctx)
    return plan, {s['id']: s['workspace'] for s in sessions}


def in_order(deps_w, order):
    return [x for x in order if x in deps_w]


def waits_after(dep_list, prev, status):
    """A wave waits for its deps and for the previous wave of its session; a started (🔄) wave only for its deps."""
    return dep_list + ([prev] if prev and prev not in dep_list and status != '🔄' else [])


def wave_bases(base):
    """{wave: base branch} from the Base branch cell of the wave map (task.md first, then execute.md section 5),
    default main; only the first word of the cell counts."""
    out = {}
    for name in ('execute.md', 'task.md'):
        rows, order, _, _ = parse_wave_map(read(os.path.join(base, name)), name)
        for w in order:
            m = re.match(r'[\w./-]+', rows[w]['base'] or '')
            out[w] = m.group(0) if m else out.get(w, 'main')
    return out


def implicit_plan(plan, brain, base, order, deps, glyph, closed, title, dur):
    name = project_name(base, brain)
    plan['sessions'] = [{'id': name, 'goal': '', 'repos': [], 'preview': None, 'cwd': tilde(brain), 'lane': 0,
                         'env': None}]
    t, prev = 0, None
    waves = {}
    for w in toposort(order, deps):
        d = dur.get(w, 1)
        dep_list = in_order(deps[w], order)
        waves[w] = {'id': w, 'title': title[w], 'session': name, 'milestone': None, 'duration': d, 'start': t,
                    'end': t + d, 'deps': dep_list, 'waits': waits_after(dep_list, prev, glyph[w]), 'status': glyph[w],
                    'closed': closed[w], 'ready': False, 'cwd': tilde(brain)}
        t, prev = t + d, w
    finish(plan, order, waves, deps, t)
    return plan


def bare_name(r):
    """False when a Repos entry is a path (separator, absolute, `.` or `..`) instead of a bare folder name."""
    return not (r in ('.', '..') or '/' in r or '\\' in r or os.path.isabs(r))


def validate(plan, c):
    """Append the explicit-mode errors and warnings to `plan`; return ({id: session row}, {wave: milestone index}).
    Closed waves are exempt from Session and Milestone: their stage is None (milestone H0)."""
    errors, warnings = plan['errors'], plan['warnings']
    order, deps, glyph, ses_of, ms_of = c['order'], c['deps'], c['glyph'], c['ses_of'], c['ms_of']
    sessions, milestones, root = c['sessions'], c['milestones'], c['root']
    try:
        folders = os.listdir(root) if c['root_exists'] else []
    except OSError:
        folders = []
    sdict = {}
    for s in sessions:
        if s['id'] in sdict:
            errors.append('session %s is duplicated in the Sessions table' % s['id'])
        sdict.setdefault(s['id'], s)
        if not NAME_RX.match(s['id']):
            errors.append('session name %s does not match <Project>-<Name>, default <Project>-Dev<N> '
                          '(^[A-Z][A-Za-z0-9]+-[A-Z][A-Za-z0-9]+$)' % s['id'])
        for f in folders:
            if f.lower() == s['id'].lower() and os.path.exists(os.path.join(root, f, '.git')):
                errors.append('session name %s is already a main clone folder in %s%s'
                              % (s['id'], tilde(root), '' if f == s['id'] else ' (%s)' % f))
        if not s['all']:
            for r in s['repos']:
                if not bare_name(r):
                    errors.append('session %s: Repos cell %s is not a bare folder name (no path, no . or ..)' % (s['id'], r))
    mdict = {m['id']: i for i, m in enumerate(milestones)}
    done = {w for w in order if c['closed'][w]}
    for w in order:
        if w in done:
            continue
        if not ses_of[w]:
            if w not in c['malformed']:
                errors.append('wave %s has no Session' % w)
        elif ses_of[w] not in sdict:
            errors.append('wave %s: session %s is not in the Sessions table' % (w, ses_of[w]))
        if not ms_of[w]:
            if w not in c['malformed']:
                errors.append('wave %s has no Milestone' % w)
        elif ms_of[w] not in mdict:
            errors.append('wave %s: milestone %s is not in the Milestones table' % (w, ms_of[w]))
    stage = {w: None if w in done else mdict.get(ms_of[w]) for w in order}
    for w in order:
        for d in deps[w]:
            if stage[w] is None or stage[d] is None:
                continue
            if stage[d] > stage[w]:
                errors.append('wave %s (%s) depends on %s, which belongs to a later milestone (%s)' % (w, ms_of[w], d, ms_of[d]))
            elif stage[d] == stage[w] and ses_of[d] != ses_of[w]:
                errors.append('wave %s (%s) depends on %s (%s) inside milestone %s: a dependency across sessions must '
                              'point to an earlier milestone' % (w, ses_of[w], d, ses_of[d], ms_of[w]))
    for k, m in enumerate(milestones):
        active = sorted({ses_of[w] for w in order if stage[w] == k and not c['closed'][w] and ses_of[w]})
        if plan['max_sessions'] is not None and len(active) > plan['max_sessions']:
            errors.append('milestone %s has %d active sessions (%s), above Max sessions %d'
                          % (m['id'], len(active), ', '.join(active), plan['max_sessions']))
    pv = {}
    for s in sessions:
        if s['preview'] and not SAFE_ENV_VALUE.match(s['preview']):
            errors.append('session %s: Preview %r is not a plain identifier (letters, digits, dot, dash, underscore): '
                          'it is written to .session-env, which the shell sources' % (s['id'], s['preview']))
        if s['preview']:
            pv.setdefault(s['preview'], []).append(s['id'])
    for p, ids in sorted(pv.items()):
        if len(ids) > 1:
            errors.append('Preview %s is used by more than one session: %s' % (p, ', '.join(ids)))
    if not c['root_exists']:
        errors.append('root folder %s not found: add a `> **Root:** <path>` line to execute.md section 5 or pass --root'
                      % tilde(root))
    mains = [s['id'] for s in sessions if s['workspace'] == 'main']
    if len(mains) > 1:
        errors.append('more than one session is Workspace main: ' + ', '.join(mains))
    if c['root_exists']:
        for s in sessions:
            for r in ([] if s['all'] else s['repos']):
                if not os.path.isdir(os.path.join(root, r)):
                    warnings.append('session %s: repo %s has no main clone in %s' % (s['id'], r, tilde(root)))
    for w in order:
        s = sdict.get(ses_of[w])
        if s and glyph[w] == '🔄' and s['workspace'] == 'own':
            warnings.append('wave %s is in progress (🔄) but session %s uses its own workspace; the started clone is the '
                            'main one' % (w, s['id']))
    return sdict, stage


def validate_env(plan, c, sdict, stage, waves):
    """Session environment table, `Env census` and `Env wave` rules; returns {session id: env row}.
    A brain planned before this release (no table, no census line) only gets warnings."""
    errors, warnings = plan['errors'], plan['warnings']
    sessions, meta, order = c['sessions'], c['meta'], c['order']
    own = [s['id'] for s in sessions if s['workspace'] == 'own' and not s['brain_only']]
    by = {}
    if not c['env_table']:
        if own:
            warnings.append('no Session environment table in execute.md section 5: own sessions %s share dev-server '
                            'and local-stack ports' % ', '.join(own))
    else:
        for r in c['env_rows']:
            sid = r['session']
            if sid not in sdict:
                errors.append('Session environment: session %s is not in the Sessions table' % sid)
            elif sid in by:
                errors.append('Session environment: session %s has more than one row' % sid)
            by.setdefault(sid, r)
            for b in r['bad']:
                errors.append('Session environment: session %s: %s is not an integer' % (sid, b))
        for sid in own:
            if sid not in by:
                errors.append('Session environment: own session %s has no row' % sid)
        for sid, r in by.items():
            s = sdict.get(sid)
            if r['dev'] is not None and r['dev'] <= 0:
                errors.append('Session environment: session %s has Dev %d, devs count from 1' % (sid, r['dev']))
            if s and s['workspace'] == 'main' and (r['dev_shift'], r['stack_shift']) != (0, 0) \
                    and None not in (r['dev_shift'], r['stack_shift']):
                errors.append('Session environment: main session %s must have dev shift 0 and stack shift 0' % sid)
            if sid in own and 0 in (r['dev_shift'], r['stack_shift']):
                errors.append('Session environment: own session %s needs non-zero shifts' % sid)
        for key, label in (('dev', 'Dev'), ('dev_shift', 'Dev shift'), ('stack_shift', 'Stack shift')):
            seen = {}
            for sid, r in by.items():
                if r[key] is not None and sid in sdict:
                    seen.setdefault(r[key], []).append(sid)
            for v, ids in sorted(seen.items()):
                if len(ids) > 1:
                    errors.append('Session environment: %s %d is shared by %s' % (label, v, ', '.join(ids)))
        pids = {}
        for sid, r in by.items():
            if r['project_id'] and not SAFE_ENV_VALUE.match(r['project_id']):
                errors.append('Session environment: session %s: Project id %r is not a plain identifier (letters, digits, '
                              'dot, dash, underscore): it is written to .session-env, which the shell sources'
                              % (sid, r['project_id']))
            if r['project_id'] and sid in sdict:
                pids.setdefault(r['project_id'], []).append(sid)
        for v, ids in sorted(pids.items()):
            if len(ids) > 1:
                errors.append('Session environment: Project id %s is shared by %s' % (v, ', '.join(ids)))
    census, ew = meta['census'], meta['env_wave']
    if meta['census_error'] is not None:
        errors.append('Env census line does not read `<hits> hits · <files> files · stack <supabase|compose|none> · '
                      '<YYYY-MM-DD>`: %s' % meta['census_error'])
    elif census is None and own:
        warnings.append('no Env census line in execute.md section 5: the local environment of the sessions was never '
                        'measured')
    if census and census['stack'] != 'none' and census['hits'] > 0 and not ew:
        errors.append('Env census reports %d hits and stack %s but there is no Env wave line'
                      % (census['hits'], census['stack']))
    if not ew:
        return by
    if ew not in waves:
        errors.append('Env wave %s is not in the wave map' % ew)
        return by
    if c['closed'][ew]:  # a done, merged or superseded Env wave has no placement duty
        return by
    s = sdict.get(c['ses_of'][ew])
    if not s or s['workspace'] != 'main':
        mains = [x['id'] for x in sessions if x['workspace'] == 'main']
        errors.append('Env wave %s must belong to the main session%s (it is in %s)'
                      % (ew, ' ' + mains[0] if mains else '', c['ses_of'][ew] or 'no session'))
    first = next((k for k in range(len(c['milestones'])) if any(stage[w] == k and not c['closed'][w] for w in order)), None)
    if first is not None and stage[ew] != first:
        errors.append('Env wave %s must sit in %s, the first milestone with pending waves (it is in %s)'
                      % (ew, c['milestones'][first]['id'], c['ms_of'][ew] or 'no milestone'))
    for w in order:
        x = waves[w]
        ws = sdict.get(x['session'])
        if w == ew or c['closed'][w] or not ws or ws['id'] not in own:
            continue
        if MIGRATES.search('\n'.join(c['blocks'].get(w, []))) and ew not in ancestors(w, waves):
            warnings.append('wave %s migrates or resets a database in own session %s but has no dependency path to '
                            'Env wave %s' % (w, x['session'], ew))
    return by


def ancestors(w, waves):
    """Every wave reachable through `waits` (dependencies and the previous wave of the session)."""
    seen, todo = set(), list(waves[w]['waits'])
    while todo:
        u = todo.pop()
        if u not in seen and u in waves:
            seen.add(u)
            todo.extend(waves[u]['waits'])
    return seen


def lay_out(order, deps, dur, stage, ses_of, sessions, milestones):
    """Stage k starts where k-1 ends and is as wide as its longest session; a session runs its waves in series
    (dependencies first, then map order). Returns ({wave: (start, end, previous wave of the session, session row)},
    [(stage start, stage end)], total)."""
    slots, bounds, t0 = {}, [], 0
    last = {s['id']: None for s in sessions}
    for k in range(len(milestones)):
        width = 0
        for s in sessions:
            t = t0
            for w in toposort([w for w in order if stage[w] == k and ses_of[w] == s['id']], deps):
                d = dur.get(w, 1)
                slots[w] = (t, t + d, last[s['id']], s)
                last[s['id']] = w
                t += d
            width = max(width, t - t0)
        bounds.append((t0, t0 + width))
        t0 += width
    return slots, bounds, t0


def explicit_plan(plan, brain, c):
    sdict, stage = validate(plan, c)
    order, deps, glyph, ses_of, ms_of = c['order'], c['deps'], c['glyph'], c['ses_of'], c['ms_of']
    sessions, root = c['sessions'], c['root']

    def cwd_of(s, w=None):
        """Where the session is opened: its own folder `<root>/<Session>` (one cwd per session, never a clone),
        the project root (plan['project_root']) for the main session; a session without repos works at the brain."""
        if not s['repos']:
            return tilde(brain)
        return tilde(plan['project_root'] if s['workspace'] == 'main' else os.path.join(root, s['id']))
    slots, bounds, total = lay_out(order, deps, c['dur'], stage, ses_of, sessions, c['milestones'])
    waves = {}
    for w in order:
        # a done wave, or one with an unknown session or milestone (reported by validate), sits at the left edge
        start, end, prev, s = slots.get(w, (0, 0, None, sdict.get(ses_of[w])))
        dep_list = in_order(deps[w], order)
        waves[w] = {'id': w, 'title': c['title'][w], 'session': ses_of[w],
                    'milestone': 'H0' if c['closed'][w] else ms_of[w], 'duration': c['dur'].get(w, 1),
                    'start': start, 'end': end, 'deps': dep_list, 'waits': waits_after(dep_list, prev, glyph[w]),
                    'status': glyph[w], 'closed': c['closed'][w], 'ready': False,
                    'cwd': cwd_of(s, w) if s else tilde(brain)}
    for w in order:  # a pending fence still stamped with another cwd (a per-repo one of 0.26.x) is stale
        if c['closed'][w]:
            continue
        for line in c['blocks'].get(w, []):
            m = SESSION_LINE.match(line)
            if m:
                if m.group(2) != waves[w]['cwd']:
                    plan['warnings'].append('wave %s: the SESSION line is stamped with cwd %s, the plan says %s: run --stamp'
                                            % (w, m.group(2), waves[w]['cwd']))
                break
    env = validate_env(plan, c, sdict, stage, waves)
    for i, s in enumerate(sessions):
        e = env.get(s['id'])
        plan['sessions'].append({'id': s['id'], 'goal': s['goal'], 'repos': s['repos'], 'preview': s['preview'],
                                 'cwd': cwd_of(s), 'lane': i,
                                 'env': {k: e[k] for k in ('dev', 'dev_shift', 'stack_shift', 'project_id')} if e else None})
    for k, m in enumerate(c['milestones']):
        ws = [w for w in order if stage[w] == k]
        members = [w for w in order if ms_of[w] == m['id']]  # done waves count by the column they still carry
        plan['milestones'].append({'id': m['id'], 'title': m['title'], 'exit': m['exit'], 'start': bounds[k][0],
                                   'end': bounds[k][1], 'waves': ws,
                                   'reached': bool(members) and all(c['closed'][w] for w in members)})
    finish(plan, order, waves, deps, total)


def finish(plan, order, waves, deps, total):
    for w in order:
        x = waves[w]
        x['ready'] = x['status'] == '☐' and all(waves[u]['closed'] for u in x['waits'])
    plan['waves'] = [waves[w] for w in order]
    plan['edges'] = [[d, w] for w in order for d in in_order(deps[w], order)]
    plan['total'] = total
    plan['errors'] = list(dict.fromkeys(plan['errors']))
    plan['warnings'] = list(dict.fromkeys(plan['warnings']))


# ---------------------------------------------------------------- stamp
def closes_fence(line, ticks):
    s = line.strip()
    return s == '```' if ticks == 3 else re.match(r'^`{%d,}\s*$' % ticks, s) is not None


def pending_fences(lines, start, wave, closed=False):
    """((open index, close index, wave id) of every prompt fence of a pending section-7 entry: a ```text fence,
    or a bare ``` one when it is the entry's first prompt; 1-based lines of pending fences that never close).
    The closer scan stops at a section-7 heading or at the next numbered `## N.` section (prompt bodies may hold
    `## ` lines of their own). With `closed`, the fences of the closed entries instead."""
    spans, unclosed, i, cur, bodies = [], [], start + 1, None, 0
    while i < len(lines):
        line = lines[i]
        if ends_s7(line):
            break
        h = S7_HEAD.match(line)
        if h:
            g = re.search('[✅⛔⏸🔄☐]', h.group(4))
            wid = h.group(1) or h.group(3)
            done = bool(wid in wave and (wave[wid]['closed'] or (g and g.group(0) == '✅')))
            cur = wid if wid in wave and done == closed else None
            bodies = 0
        fence = re.match(r'^(`{3,})(.*)$', line)
        if fence:
            ticks, kind = len(fence.group(1)), fence.group(2).strip()
            pend = cur and ticks == 3 and (kind == 'text' or (not kind and not bodies))
            k = i + 1
            # a pending fence that meets a new opener with an info string (appendix or delivery fence) never closed
            while k < len(lines) and not closes_fence(lines[k], ticks) and not S7_HEAD.match(lines[k]) \
                    and not re.match(r'^##\s*\d+\.', lines[k]) and not (pend and re.match(r'^`{3,}[^\s`]', lines[k])):
                k += 1
            shut = k < len(lines) and closes_fence(lines[k], ticks)
            if pend and not shut:
                unclosed.append(i + 1)
            elif pend and k > i + 1:
                spans.append((i, k, cur))
                bodies += 1
            i = k if shut else k - 1
        i += 1
    return spans, unclosed


def env_line(s, root_path):
    """`ENV: <root>/<Session>/.session-env · dev N · dev shift D · stack shift S` of an own session with an
    environment row, else None."""
    e = s.get('env')
    if not e or None in (e['dev'], e['dev_shift'], e['stack_shift']):
        return None
    return 'ENV: %s · dev %d · dev shift %d · stack shift %d' % (
        tilde(os.path.join(root_path, s['id'], '.session-env')), e['dev'], e['dev_shift'], e['stack_shift'])


def restamp(body, w, s, own, ses, repos, path_rx, warns, line3=None, rebase=None):
    """The fence body with the SESSION line as its 2nd line, the ENV line (`line3`, own sessions only) and the REBASE
    line (`rebase`, the wave's REBASE text in plans of two or more sessions) right after it, and the session's repo paths pointing at its
    clone: `<root>/<Session>/<repo>` for an own workspace, `<root>/<repo>` for main (absolute, ~ and relative
    `<root name>/` forms)."""
    def fix(m):
        seg1, seg2 = m.group(2), m.group(3)
        if seg1 in ses:
            repo, tail = seg2, None
        elif seg1 in repos:
            repo, tail = seg1, seg2
        else:
            if not is_relative(m):  # a relative `<root name>/x` is too common in prose to warn about
                warns.append('%s: path %s is not a known repo or session folder' % (w['id'], m.group(0)))
            return m.group(0)
        if repo not in s['repos']:
            return m.group(0)
        out = m.group(1) + '/' + (s['id'] + '/' if own else '') + repo
        return out + ('/' + tail if tail else '')
    new = [ln if stamped(ln) else path_rx.sub(fix, ln) for ln in body]
    line2 = 'SESSION: %s · cwd %s · waits %s' % (s['id'], w['cwd'], ', '.join(w['waits']) or '—')
    j = 1
    while j < len(new) and stamped(new[j]):  # the old stamp block: SESSION, ENV, REBASE
        j += 1
    new[1:j] = [line2] + ([line3] if line3 else []) + ([rebase] if rebase else [])
    return new


def stamp(plan, workspace, brain, module, root_path):
    """(path, new text or None when unchanged, notes) for execute.md's section 7; path None = failure (notes[0])."""
    path = os.path.join(module_dir(brain, module), 'execute.md')
    text = read(path)
    if text is None:
        return None, None, ['execute.md not found']
    lines = text.split('\n')
    start = s7_start(lines)
    if start is None:
        return None, None, ['execute.md has no section 7']
    wave = {w['id']: w for w in plan['waves']}
    ses = {s['id']: s for s in plan['sessions']}
    repos = {r for s in plan['sessions'] for r in s['repos']}
    path_rx = repo_path_rx(root_path)
    spans, unclosed = pending_fences(lines, start, wave)
    cleaned = 0
    for o, c, _ in reversed(pending_fences(lines, start, wave, closed=True)[0]):  # a closed wave keeps no stamp
        k = o + 2
        while k < c and stamped(lines[k]):
            k += 1
        if k > o + 2:
            del lines[o + 2:k]
            cleaned += 1
    if cleaned:
        spans, unclosed = pending_fences(lines, start, wave)
    bases = wave_bases(module_dir(brain, module))
    if unclosed:
        return None, None, ['unclosed prompt fence at line %s of execute.md' % ', '.join(map(str, unclosed))]
    warns, changed = [], 0
    for o, c, wid in reversed(spans):
        w = wave[wid]
        s = ses[w['session']]
        body = lines[o + 1:c]
        own = workspace.get(s['id']) != 'main'
        new = restamp(body, w, s, own, ses, repos, path_rx, warns, env_line(s, root_path) if own else None,
                      REBASE_LINE % bases.get(wid, 'main') if len(plan['sessions']) >= 2 else None)
        if new != body:
            changed += 1
            lines[o + 1:c] = new
    out = '\n'.join(lines)
    return path, (out if out != text else None), ['%d/%d prompt fences updated · %d closed fences cleaned' % (changed, len(spans), cleaned)] + warns


def locked(brain, verb, fn):
    """fn() under the brain lock (without it, and a note, when brain_lock.py is missing); 75 on a lock timeout."""
    if brain_lock:
        ctx = brain_lock.held(brain)
    else:
        print('session-plan: brain_lock not found next to this script, %s without the lock' % verb, file=sys.stderr)
        ctx = contextlib.nullcontext()
    try:
        with ctx:
            return fn()
    except LOCK_TIMEOUT as exc:
        print('session-plan: ' + str(exc), file=sys.stderr)
        return 75


def run_stamp(brain, module, root_override):
    def go():
        plan, workspace = build(brain, module, root_override)
        if plan['errors']:
            print('session-plan: refusing to stamp, the plan has errors (run --check)', file=sys.stderr)
            return 1
        if plan['implicit']:
            print('session-plan: refusing to stamp an implicit plan (no Session column)', file=sys.stderr)
            return 1
        path, new, notes = stamp(plan, workspace, brain, module, os.path.expanduser(plan['root']))
        if path is None:
            print('session-plan: ' + notes[0], file=sys.stderr)
            return 1
        if new is not None:
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(new)
        print('session-plan: stamp ' + ('written' if new is not None else 'unchanged') + ' · ' + notes[0])
        for n in notes[1:]:
            print('warning: ' + n)
        return 0
    return locked(brain, 'stamping', go)


# ---------------------------------------------------------------- add columns
def pipes(line):
    """Offsets of the cell-separating pipes of a table row: an escaped pipe or one inside a code span is text
    (the rule of status_digest.cells)."""
    out, tick, k = [], False, 0
    while k < len(line):
        if line[k] == '\\' and line[k + 1:k + 2] == '|':
            k += 2
            continue
        tick ^= line[k] == '`'
        if line[k] == '|' and not tick:
            out.append(k)
        k += 1
    return out


def add_columns(text, name, first_section):
    """(new text, [notes], [warnings]): `Session` / `Milestone` inserted before `Depends on` (at the end when the
    table has none) in every wave-map table with wave rows that lacks them; regular rows get `—`, malformed rows
    are skipped."""
    lines, notes, warns = text.split('\n'), [], []
    for ix, body, n, (i, j) in wave_tables(text, first_section):
        names = [x for x, k in (('Session', ix['session']), ('Milestone', ix['milestone'])) if k is None]
        if not names or not any(sd.wave_row(c, ix, n) for c, _ in body):
            continue
        at = ix['depends'] if ix['depends'] is not None else n
        head, rows = None, 0
        for k in range(i, j):
            ln = lines[k]
            cs, p = sd.cells(ln), pipes(ln)
            if len(cs) != n or not closing_pipe(ln) or len(p) != n + 1:
                warns.append('%s line %d: malformed row skipped by --add-columns: %s' % (
                    name, k + 1, '%d cells, expected %d' % (len(cs), n) if len(cs) != n else 'no closing pipe'))
                continue
            if sd.is_sep(cs):
                fill = '---|' * len(names)
            elif head is None:
                head, fill = k, ''.join(' %s |' % x for x in names)
            else:
                fill, rows = ' — |' * len(names), rows + 1
            pos = p[at] + 1
            lines[k] = ln[:pos] + fill + ln[pos:]
        notes.append('%s line %d: %s added (%d row%s)' % (name, i + 1, ', '.join(names), rows, '' if rows == 1 else 's'))
    return '\n'.join(lines), notes, warns


def run_add_columns(brain, module):
    def go():
        base, found, notes, warns, writes = module_dir(brain, module), False, [], [], []
        for name, first in (('task.md', False), ('execute.md', True)):
            path = os.path.join(base, name)
            text = read(path)
            if text is None:
                continue
            found = found or bool(parse_wave_map(text, name)[1])
            new, n, w = add_columns(text, name, first)
            notes += n
            warns += w
            if new != text:
                writes.append((path, new))
        if not found:
            print('session-plan: no wave map found (task.md or execute.md section 5)', file=sys.stderr)
            return 1
        for path, new in writes:
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(new)
        print('session-plan: add-columns ' + ('written · ' + ' · '.join(notes) if writes else
                                              'unchanged · every wave map has Session and Milestone'))
        for w in warns:
            print('warning: ' + w)
        return 0
    return locked(brain, 'adding columns', go)


def main(argv=None):
    ap = Parser(description='Sessions, milestones and layout of a brain.')
    ap.add_argument('--brain', required=True)
    ap.add_argument('--module')
    ap.add_argument('--root')
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--json', action='store_true')
    mode.add_argument('--stamp', action='store_true')
    mode.add_argument('--add-columns', action='store_true')
    args = ap.parse_args(argv)
    if args.module and '..' in re.split(r'[\\/]+', args.module):
        ap.error('--module must not contain ".."')
    brain = os.path.abspath(os.path.expanduser(args.brain))
    if not os.path.isdir(brain):
        ap.error('brain dir not found: %s' % brain)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if args.stamp:
        return run_stamp(brain, args.module, args.root)
    if args.add_columns:
        return run_add_columns(brain, args.module)
    plan, _ = build(brain, args.module, args.root)
    if args.json:
        print(json.dumps(plan, sort_keys=True, ensure_ascii=False))
        return 1 if plan['errors'] else 0
    if args.check:
        for e in plan['errors']:
            print('error: ' + e)
        for w in plan['warnings']:
            print('warning: ' + w)
        if plan['errors']:
            print('session-plan: %d error(s)' % len(plan['errors']))
            return 1
        print('session-plan: ok · %s · %d session(s) · %d wave(s) · %d milestone(s) · total %d'
              % ('implicit' if plan['implicit'] else 'explicit', len(plan['sessions']), len(plan['waves']),
                 len(plan['milestones']), plan['total']))
        return 0


if __name__ == '__main__':
    sys.exit(main())
