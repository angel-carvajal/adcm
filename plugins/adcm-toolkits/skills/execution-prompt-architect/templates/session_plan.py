#!/usr/bin/env python3
"""session-plan - lanes, milestones and layout of a brain's waves (stdlib only).

Reads the wave map (task.md, else execute.md section 5), the `Max sessions` line and the Sessions and
Milestones tables of execute.md section 5, and the wave durations of the timeframe plan (ES/EN names,
default 1). A wave map without a `Session` column is IMPLICIT mode: one session named after the project,
no milestones, every wave waits for its deps and the previous wave.

Usage:
  session_plan.py --brain DIR [--module M] [--root DIR] (--check | --json | --stamp)

  --check  print errors and warnings; exit 0 clean, 1 with errors
  --json   print the layout (sorted keys, no timestamps); exit 1 when it carries errors
  --stamp  write `SESSION: <S> · cwd <cwd> · waits <W..|—>` as the 2nd line inside every pending
           section-7 fence and rewrite repo paths <root>/<repo> <-> <root>/<Session>/<repo> to the wave's
           session; idempotent; runs under the brain lock; refuses on errors or in implicit mode;
           never touches done waves.
--root is the `projects/` folder (a parent that holds a `projects/` folder is accepted too); by default the
nearest ancestor of the brain that has a `projects/` folder. Exit codes: 0 ok · 1 errors/refused (an unclosed
prompt fence refuses --stamp and names its line) · 64 usage · 75 brain lock timeout.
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

GLYPHS = '✅🔄⛔⏸☐'
NAME_RX = re.compile(r'^[A-Z][A-Za-z0-9]+-[A-Z][A-Za-z0-9]+$')
DASH = ('', '—', '–', '-', 'n/a')
SESSION_LINE = re.compile(r'^SESSION: (\S+) · cwd (.+?) · waits (.+)$')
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
    """`<root>/<seg1>[/<seg2>]` with the root in absolute or ~ form; groups: root, seg1, seg2."""
    ab = os.path.abspath(root_path)
    forms = sorted({ab, tilde(ab)}, key=len, reverse=True)
    return re.compile(r'(?<![\w.~/-])(%s)/([A-Za-z0-9._-]*[A-Za-z0-9_-])(?:/([A-Za-z0-9._-]*[A-Za-z0-9_-]))?' % '|'.join(re.escape(f) for f in forms))


# ---------------------------------------------------------------- parse
def find_root(brain, override):
    if override:
        p = os.path.abspath(os.path.expanduser(override))
        if os.path.basename(p) != 'projects' and os.path.isdir(os.path.join(p, 'projects')):
            p = os.path.join(p, 'projects')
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


def wave_tables(text):
    """[(header index dict, rows, header width)] of every wave-map table of the wave-map sections."""
    out = []
    for sec in wave_sections(text):
        for tb in sd.tables(sec[1:]):
            ix = sd.wave_header(tb[0])
            if ix:
                h = norm_header(tb[0])
                ix['session'] = next((i for i, x in enumerate(h) if x in ('session', 'sesion')), None)
                ix['milestone'] = next((i for i, x in enumerate(h) if x in ('milestone', 'hito')), None)
                out.append((ix, tb[1:], len(tb[0])))
    return out


def parse_wave_map(text):
    """({id: row}, order, has_session_column) of the first wave-map table with wave rows."""
    for ix, body, n in wave_tables(text):
        rows, order = {}, []
        for c in body:
            r = sd.wave_row(c, ix, n)
            if not r or r['id'] in rows:
                continue
            regular = len(c) == n
            r['session'] = cell(c[ix['session']]) if regular and ix['session'] is not None else None
            r['milestone'] = cell(c[ix['milestone']]) if regular and ix['milestone'] is not None else None
            rows[r['id']] = r
            order.append(r['id'])
        if order:
            return rows, order, ix['session'] is not None
    return {}, [], False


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
                out.append({'id': sid, 'goal': get(gi) or '', 'repos': repos, 'preview': get(pi),
                            'workspace': 'main' if ws == 'main' else 'own'})
        return out
    return []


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


def prompt_repos(exec_text, root_path, session_ids, repos_all):
    """{wave: [(repo, session folder or None)]} named by the wave's own section-7 prompts, as `<root>/<repo>`
    or `<root>/<Session>/<repo>` (absolute or ~ form)."""
    lines = (exec_text or '').split('\n')
    start = s7_start(lines)
    out = {}
    if start is None:
        return out
    rx = repo_path_rx(root_path)
    cur, fence = None, None
    for line in lines[start + 1:]:
        f = re.match(r'^(`{3,})', line)
        if f:
            fence = None if fence and len(f.group(1)) >= len(fence) and not line.strip(' `') else (fence or f.group(1))
        h = None if fence else S7_HEAD.match(line)
        if not fence and ends_s7(line):
            break
        if h:
            cur = h.group(1) or h.group(3)
        if cur and not SESSION_LINE.match(line):  # the stamped SESSION line is output, not evidence
            for m in rx.finditer(line):
                a, b = m.group(2), m.group(3)
                repo = b if a in session_ids else a
                if repo in repos_all:
                    out.setdefault(cur, []).append((repo, a if a in session_ids else None))
    return out


def build(brain, module, root_override):
    """(plan, {session id: 'main'|'own'}); the workspace map feeds --stamp and is not part of the JSON contract."""
    base = module_dir(brain, module)
    errors, warnings = [], []
    task_rows, task_order, task_ses = parse_wave_map(read(os.path.join(base, 'task.md')))
    exec_text = read(os.path.join(base, 'execute.md'))
    exec_rows, exec_order, exec_ses = parse_wave_map(exec_text)
    rows, order = (task_rows, task_order) if task_order else (exec_rows, exec_order)
    explicit = task_ses or exec_ses
    root, root_exists = find_root(brain, root_override)
    plan = {'implicit': not explicit, 'max_sessions': None, 'root': tilde(root), 'errors': errors,
            'warnings': warnings, 'total': 0, 'sessions': [], 'milestones': [], 'waves': [], 'edges': []}
    if not order:
        errors.append('no wave map found (task.md or execute.md section 5)')
        return plan, {}
    dur = parse_durations(base)
    tok = sd.id_rx(order)
    deps = {}
    for w in order:
        deps[w], _ = sd.parse_deps(rows[w]['dep'], order, tok)
        for u in unknown_deps(rows[w]['dep'], order):
            errors.append('wave %s depends on unknown wave %s' % (w, u))
    cyc = find_cycle(order, deps)
    if cyc:
        errors.append('dependency cycle: ' + ' -> '.join(cyc))
    # rows are task.md's whenever it has a map, so its Status glyph wins (the execute.md map has none)
    glyph = {w: (rows[w]['glyph'] if rows[w]['glyph'] in GLYPHS else '☐') for w in order}
    sec5 = section5(exec_text)
    sessions, milestones = parse_sessions(sec5), parse_milestones(sec5)
    plan['max_sessions'] = parse_max(exec_text)
    ses_of = {w: rows[w]['session'] for w in order}
    ms_of = {w: rows[w]['milestone'] for w in order}
    if explicit:
        for w in order:
            if w not in exec_rows:
                continue
            ex = exec_rows[w]
            if ses_of[w] is None:  # a column missing in task.md is read from execute.md section 5
                ses_of[w] = ex['session']
            if ms_of[w] is None:
                ms_of[w] = ex['milestone']
            if task_order and task_rows[w]['session'] and ex['session'] and task_rows[w]['session'] != ex['session']:
                errors.append('wave %s: Session %s in execute.md section 5 differs from %s in task.md'
                              % (w, ex['session'], task_rows[w]['session']))
    title = wave_titles(base, order)
    for w in order:
        title[w] = title[w] or rows[w]['title']
    if not explicit:
        return implicit_plan(plan, brain, base, order, deps, glyph, title, dur), {}
    explicit_plan(plan, brain, order, deps, glyph, title, dur, ses_of, ms_of, sessions, milestones, root, root_exists,
                  exec_text)
    return plan, {s['id']: s['workspace'] for s in sessions}


def in_order(deps_w, order):
    return [x for x in order if x in deps_w]


def waits_after(dep_list, prev):
    """A wave waits for its deps and for the previous wave of its lane."""
    return dep_list + ([prev] if prev and prev not in dep_list else [])


def implicit_plan(plan, brain, base, order, deps, glyph, title, dur):
    name = project_name(base, brain)
    plan['sessions'] = [{'id': name, 'goal': '', 'repos': [], 'preview': None, 'cwd': tilde(brain), 'lane': 0}]
    t, prev = 0, None
    waves = {}
    for w in toposort(order, deps):
        d = dur.get(w, 1)
        dep_list = in_order(deps[w], order)
        waves[w] = {'id': w, 'title': title[w], 'session': name, 'milestone': None, 'duration': d, 'start': t,
                    'end': t + d, 'deps': dep_list, 'waits': waits_after(dep_list, prev), 'status': glyph[w],
                    'ready': False, 'cwd': tilde(brain)}
        t, prev = t + d, w
    finish(plan, order, waves, deps, t)
    return plan


def bare_name(r):
    """False when a Repos entry is a path (separator, absolute, `.` or `..`) instead of a bare folder name."""
    return not (r in ('.', '..') or '/' in r or '\\' in r or os.path.isabs(r))


def validate(plan, order, deps, glyph, ses_of, ms_of, sessions, milestones, root, root_exists):
    """Append the explicit-mode errors and warnings to `plan`; return ({id: session row}, {wave: milestone index})."""
    errors, warnings = plan['errors'], plan['warnings']
    sdict = {}
    for s in sessions:
        if s['id'] in sdict:
            errors.append('session %s is duplicated in the Sessions table' % s['id'])
        sdict.setdefault(s['id'], s)
        if not NAME_RX.match(s['id']):
            errors.append('session name %s does not match <Project>-<Goal> (^[A-Z][A-Za-z0-9]+-[A-Z][A-Za-z0-9]+$)' % s['id'])
        if os.path.exists(os.path.join(root, s['id'], '.git')):
            errors.append('session name %s is already a main clone folder in %s' % (s['id'], tilde(root)))
        for r in s['repos']:
            if bare_name(r) is False:
                errors.append('session %s: Repos cell %s is not a bare folder name (no path, no . or ..)' % (s['id'], r))
    mdict = {m['id']: i for i, m in enumerate(milestones)}
    for w in order:
        if not ses_of[w]:
            errors.append('wave %s has no Session' % w)
        elif ses_of[w] not in sdict:
            errors.append('wave %s: session %s is not in the Sessions table' % (w, ses_of[w]))
        if not ms_of[w]:
            errors.append('wave %s has no Milestone' % w)
        elif ms_of[w] not in mdict:
            errors.append('wave %s: milestone %s is not in the Milestones table' % (w, ms_of[w]))
    stage = {w: mdict.get(ms_of[w]) for w in order}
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
        active = sorted({ses_of[w] for w in order if stage[w] == k and glyph[w] != '✅' and ses_of[w]})
        if plan['max_sessions'] is not None and len(active) > plan['max_sessions']:
            errors.append('milestone %s has %d active sessions (%s), above Max sessions %d'
                          % (m['id'], len(active), ', '.join(active), plan['max_sessions']))
    pv = {}
    for s in sessions:
        if s['preview']:
            pv.setdefault(s['preview'], []).append(s['id'])
    for p, ids in sorted(pv.items()):
        if len(ids) > 1:
            errors.append('Preview %s is used by more than one session: %s' % (p, ', '.join(ids)))
    mains = [s['id'] for s in sessions if s['workspace'] == 'main']
    if len(mains) > 1:
        errors.append('more than one session is Workspace main: ' + ', '.join(mains))
    if root_exists:
        for s in sessions:
            for r in s['repos']:
                if not os.path.isdir(os.path.join(root, r)):
                    warnings.append('session %s: repo %s has no main clone in %s' % (s['id'], r, tilde(root)))
    for w in order:
        s = sdict.get(ses_of[w])
        if s and glyph[w] == '🔄' and s['workspace'] == 'own':
            warnings.append('wave %s is in progress (🔄) but session %s uses its own workspace; the started clone is the '
                            'main one' % (w, s['id']))
    return sdict, stage


def lay_out(order, deps, dur, stage, ses_of, sessions, milestones):
    """Stage k starts where k-1 ends and is as wide as its longest lane; a lane runs its waves in series
    (dependencies first, then map order). Returns ({wave: (start, end, previous wave of the lane, session row)},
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


def explicit_plan(plan, brain, order, deps, glyph, title, dur, ses_of, ms_of, sessions, milestones, root, root_exists,
                  exec_text):
    sdict, stage = validate(plan, order, deps, glyph, ses_of, ms_of, sessions, milestones, root, root_exists)
    named = prompt_repos(exec_text, root, set(sdict), {r for s in sessions for r in s['repos']})

    def clone(s, repo):
        return tilde(os.path.join(root, repo) if s['workspace'] == 'main' else os.path.join(root, s['id'], repo))

    def cwd_of(s, w=None):
        if not s['repos']:
            return tilde(brain)
        seen = {r for r, _ in named.get(w, [])}
        return clone(s, next((r for r in s['repos'] if r in seen), s['repos'][0]))
    for i, s in enumerate(sessions):
        plan['sessions'].append({'id': s['id'], 'goal': s['goal'], 'repos': s['repos'], 'preview': s['preview'],
                                 'cwd': cwd_of(s), 'lane': i})
    slots, bounds, total = lay_out(order, deps, dur, stage, ses_of, sessions, milestones)
    waves = {}
    for w in order:
        # a wave with an unknown session or milestone (reported by validate) sits at the left edge
        start, end, prev, s = slots.get(w, (0, 0, None, sdict.get(ses_of[w])))
        dep_list = in_order(deps[w], order)
        waves[w] = {'id': w, 'title': title[w], 'session': ses_of[w], 'milestone': ms_of[w], 'duration': dur.get(w, 1),
                    'start': start, 'end': end, 'deps': dep_list, 'waits': waits_after(dep_list, prev),
                    'status': glyph[w], 'ready': False, 'cwd': cwd_of(s, w) if s else tilde(brain)}
    for k, m in enumerate(milestones):
        ws = [w for w in order if stage[w] == k]
        plan['milestones'].append({'id': m['id'], 'title': m['title'], 'exit': m['exit'], 'start': bounds[k][0],
                                   'end': bounds[k][1], 'waves': ws, 'reached': bool(ws) and all(glyph[w] == '✅' for w in ws)})
    finish(plan, order, waves, deps, total)


def finish(plan, order, waves, deps, total):
    for w in order:
        x = waves[w]
        x['ready'] = x['status'] == '☐' and all(waves[u]['status'] == '✅' for u in x['waits'])
    plan['waves'] = [waves[w] for w in order]
    plan['edges'] = [[d, w] for w in order for d in in_order(deps[w], order)]
    plan['total'] = total
    plan['errors'] = list(dict.fromkeys(plan['errors']))
    plan['warnings'] = list(dict.fromkeys(plan['warnings']))


# ---------------------------------------------------------------- stamp
def closes_fence(line, ticks):
    s = line.strip()
    return s == '```' if ticks == 3 else re.match(r'^`{%d,}\s*$' % ticks, s) is not None


def pending_fences(lines, start, wave):
    """((open index, close index, wave id) of every prompt fence of a pending section-7 entry: a ```text fence,
    or a bare ``` one when it is the entry's first prompt; 1-based lines of pending fences that never close).
    The closer scan stops at a section-7 heading or at the next numbered `## N.` section (prompt bodies may hold
    `## ` lines of their own)."""
    spans, unclosed, i, cur, bodies = [], [], start + 1, None, 0
    while i < len(lines):
        line = lines[i]
        if ends_s7(line):
            break
        h = S7_HEAD.match(line)
        if h:
            g = re.search('[✅⛔⏸🔄☐]', h.group(4))
            wid = h.group(1) or h.group(3)
            cur = wid if wid in wave and wave[wid]['status'] != '✅' and not (g and g.group(0) == '✅') else None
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


def restamp(body, w, s, own, ses, repos, path_rx, warns):
    """The fence body with the SESSION line as its 2nd line and the session's repo paths pointing at its clone:
    `<root>/<Session>/<repo>` for an own workspace, `<root>/<repo>` for main."""
    def fix(m):
        seg1, seg2 = m.group(2), m.group(3)
        if seg1 in ses:
            repo, tail = seg2, None
        elif seg1 in repos:
            repo, tail = seg1, seg2
        else:
            warns.append('%s: path %s is not a known repo or session folder' % (w['id'], m.group(0)))
            return m.group(0)
        if repo not in s['repos']:
            return m.group(0)
        out = m.group(1) + '/' + (s['id'] + '/' if own else '') + repo
        return out + ('/' + tail if tail else '')
    new = [ln if SESSION_LINE.match(ln) else path_rx.sub(fix, ln) for ln in body]
    line2 = 'SESSION: %s · cwd %s · waits %s' % (s['id'], w['cwd'], ', '.join(w['waits']) or '—')
    if len(new) > 1 and SESSION_LINE.match(new[1]):
        new[1] = line2
    else:
        new.insert(1, line2)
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
    if unclosed:
        return None, None, ['unclosed prompt fence at line %s of execute.md' % ', '.join(map(str, unclosed))]
    warns, changed = [], 0
    for o, c, wid in reversed(spans):
        w = wave[wid]
        s = ses[w['session']]
        body = lines[o + 1:c]
        new = restamp(body, w, s, workspace.get(s['id']) != 'main', ses, repos, path_rx, warns)
        if new != body:
            changed += 1
            lines[o + 1:c] = new
    out = '\n'.join(lines)
    return path, (out if out != text else None), ['%d/%d prompt fences updated' % (changed, len(spans))] + warns


def run_stamp(brain, module, root_override):
    if brain_lock:
        ctx = brain_lock.held(brain)
    else:
        print('session-plan: brain_lock not found next to this script, stamping without the lock', file=sys.stderr)
        ctx = contextlib.nullcontext()
    try:
        with ctx:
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
    except LOCK_TIMEOUT as exc:
        print('session-plan: ' + str(exc), file=sys.stderr)
        return 75


def main(argv=None):
    ap = Parser(description='Sessions, milestones and layout of a brain.')
    ap.add_argument('--brain', required=True)
    ap.add_argument('--module')
    ap.add_argument('--root')
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--json', action='store_true')
    mode.add_argument('--stamp', action='store_true')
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
