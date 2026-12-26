#!/usr/bin/env python3
"""hotfix-log - the findings log of the hotfix lane (stdlib only).

`hotfixes.md` sits at the root of the brain's docs folder (one per project) and is written only by this script: the hotfix session
(in the shared brain) and the planner (in its draft clone). A write is: resolve the session -> take the brain lock -> sync ->
commit ONLY `hotfixes.md` (HEAD's text plus our edit, so another session's uncommitted hunk never travels) -> push. The ID is
computed on the confirmed text, under the lock, on every attempt; a conflict is retried once. A write that exits non-zero leaves
`hotfixes.md` as it was.

Usage: hotfix_log.py --brain DIR [--module M] [--root DIR] [--session NAME] COMMAND
  init                                          create the empty log (no-op when it exists)            planner, hotfix
  add --finding TEXT [--by WHO] [--detail TEXT | --detail-file PATH]   a row `☐ pending`; prints its ID planner, hotfix
  take ID --repos a,b                           ☐ -> 🔄, sets Repos and the branch hotfix/H-NNN-<slug>   hotfix
  review ID --mr REF [--mr REF ...]             🔄 -> 👀; REF = repo!N or repo#N, repo in the row       hotfix
  close ID                                      👀 -> ✅ (the date goes in Note)                        hotfix
  to-planner ID --note TEXT                     ☐ or 🔄 -> ➡                                            hotfix
  wave ID W                                     a ➡ row: Note `→ W`; W must be a wave of the plan       planner
  discard ID --reason TEXT                      ☐, 🔄 or 👀 -> ✖                                         hotfix
  reopen ID --note TEXT                         👀 or ✖ -> ☐                                            hotfix
  sync [--dry-run]                              👀 rows: every MR merged -> ✅; one closed unmerged -> ☐; forge down -> untouched
  list [--state S] [--json]                     read only, any session
  prompt [--json]                               the lane's standing prompt, resolved (read only, any cwd, no session check)
Free text never reaches a shell: git and the forge CLIs are run with argument lists. Exit codes: 0 done · 1 git failed or offline
(the commit stays local and clean; the next write pushes it) · 3 conflict after one retry · 4 verification · 6 refused (session not
allowed, invalid state change, unknown ID, malformed file, lane not open) · 64 usage · 75 lock timeout.

Library: read_log(brain) -> None | {'last_id', 'rows': [row], 'counts'}; row = {id, finding, by, date, repos, branch, mrs, state, note,
wave}; state in pending | in_progress | in_review | closed | planner | discarded. Raises LogError (.line, .msg) on a malformed file.
"""
import argparse
import contextlib
import datetime
import importlib.util
import io
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import session_plan as sp  # noqa: E402
except ImportError:
    print('hotfix-log: session_plan.py missing next to hotfix_log.py: renovate the brain', file=sys.stderr)
    sys.exit(1)
if not hasattr(sp, 'HOTFIX_LOG'):  # a renovated brain kept an older `custom:` copy of session_plan.py
    if __name__ == '__main__':
        print('hotfix-log: %s predates 0.30.0 (no hotfix lane): renovate that copy of session_plan.py' % getattr(sp, '__file__', 'session_plan.py'),
              file=sys.stderr)
        sys.exit(6)
    raise ImportError('hotfix-log: session_plan.py next to hotfix_log.py predates 0.30.0: renovate that copy')
sd, brain_lock = sp.sd, sp.brain_lock
if brain_lock is None:
    print('hotfix-log: brain_lock.py missing next to hotfix_log.py: renovate the brain', file=sys.stderr)
    sys.exit(1)

HOTFIX_LOG = sp.HOTFIX_LOG
EXIT_REFUSED = 6
STATES = (('pending', '☐', 'pending'), ('in_progress', '🔄', 'in progress'), ('in_review', '👀', 'in review'),
          ('closed', '✅', 'closed'), ('planner', '➡', 'to planner'), ('discarded', '✖', 'discarded'))
GLYPH_STATE = {g: k for k, g, _ in STATES}
LABEL = {k: '%s %s' % (g, w) for k, g, w in STATES}
STATE_NAMES = [k for k, _, _ in STATES]
COLUMNS = ['ID', 'Finding', 'Reported by', 'In', 'Repos', 'Branch', 'MR', 'State', 'Note']
(C_ID, C_FINDING, C_BY, C_DATE, C_REPOS, C_BRANCH, C_MR, C_STATE, C_NOTE) = range(9)
HEAD_TEXT = ('# Hotfix log\n> Written only by `hotfix-log`. Last ID: H-000\n\n| ' + ' | '.join(COLUMNS) + ' |\n|'
             + '---|' * len(COLUMNS) + '\n\n## Details\n')
ID_RX = re.compile(r'^H-(\d{3,})$')
REPO_RX = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
REF_RX = re.compile(r'^([A-Za-z0-9][A-Za-z0-9._-]*)([!#])(\d+)$')
NONE = ('', '—', '–', '-')
RETRY = object()


class LogError(ValueError):
    def __init__(self, line, msg):
        super().__init__('%s:%d: %s' % (HOTFIX_LOG, line, msg))
        self.line, self.msg = line, msg


class Refuse(Exception):
    pass


# ---------------------------------------------------------------- the file
def enc(text):
    return text.replace('\\', '\\\\').replace('|', '\\|')


BIDI = re.compile('[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]')  # direction marks: never stored in a table cell or printed
CONTROL = re.compile('[\x00-\x1f\x7f-\x9f]')


def printable(text):
    """`text` safe for a terminal: no control byte (C0, DEL, C1), no direction mark; the words stay."""
    return CONTROL.sub(' ', BIDI.sub('', text))


def oneline(text):
    return ' '.join(printable(text).split())


def split_row(line):
    """The decoded cells of a table line (`\\|` is a pipe, `\\\\` a backslash), or None when it is no table line."""
    s = line.strip()
    if not s.startswith('|'):
        return None
    cells, cur, esc = [], [], False
    for ch in s[1:]:
        if esc:
            cur.append(ch if ch in '\\|' else '\\' + ch)
            esc = False
        elif ch == '\\':
            esc = True
        elif ch == '|':
            cells.append(''.join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if esc:
        cur.append('\\')
    if ''.join(cur).strip():
        cells.append(''.join(cur).strip())
    return cells


def render(cells):
    return '| ' + ' | '.join(enc(c) for c in cells) + ' |'


def none_if_dash(cell):
    return '' if cell in NONE else cell


def row_of(cells):
    note = cells[C_NOTE]
    wave = re.match(r'→\s*([A-Za-z0-9][\w.-]*)', note) if cells[C_STATE][:1] == '➡' else None
    return {'id': cells[C_ID], 'finding': cells[C_FINDING], 'by': cells[C_BY], 'date': cells[C_DATE],
            'repos': [x.strip() for x in none_if_dash(cells[C_REPOS]).split(',') if x.strip()],
            'branch': none_if_dash(cells[C_BRANCH]),
            'mrs': [x.strip() for x in none_if_dash(cells[C_MR]).split(',') if x.strip()],
            'state': GLYPH_STATE[cells[C_STATE][:1]], 'note': note, 'wave': wave.group(1) if wave else ''}


def parse(text):
    """The structure of a log text: {'lines', 'rows' (row + 'idx', 'cells'), 'end' (index after the last row), 'last' (header
    number), 'last_idx', 'next'}. LogError names the first bad line."""
    lines = text.split('\n')
    last = last_idx = None
    for i, ln in enumerate(lines):
        m = ln.startswith('>') and re.search(r'Last ID:\s*H-(\d+)', ln)
        if m:
            last, last_idx = int(m.group(1)), i
            break
    if last is None:
        raise LogError(1, 'no `> ... Last ID: H-NNN` line')
    hi = next((i for i, ln in enumerate(lines) if ln.lstrip().startswith('|')), None)
    if hi is None:
        raise LogError(len(lines), 'no table')
    head = split_row(lines[hi])
    if [c.lower() for c in head] != [c.lower() for c in COLUMNS]:
        raise LogError(hi + 1, 'table header must be: ' + ' | '.join(COLUMNS))
    sep = split_row(lines[hi + 1]) if hi + 1 < len(lines) else None
    if not sep or not all(re.fullmatch(r':?-{3,}:?|-+', c) for c in sep):
        raise LogError(hi + 2, 'the separator line `|---|---|...|` is missing')
    rows, seen, i = [], {}, hi + 2
    while i < len(lines) and lines[i].lstrip().startswith('|'):
        n, cells = i + 1, split_row(lines[i])
        if len(cells) != len(COLUMNS):
            raise LogError(n, 'row has %d columns, expected %d (%s)' % (len(cells), len(COLUMNS), ' | '.join(COLUMNS)))
        if not ID_RX.match(cells[C_ID]):
            raise LogError(n, 'the first column must be an ID like H-012, found %r' % cells[C_ID][:30])
        if cells[C_ID] in seen:
            raise LogError(n, 'duplicate ID %s (first on line %d)' % (cells[C_ID], seen[cells[C_ID]]))
        seen[cells[C_ID]] = n
        if cells[C_STATE][:1] not in GLYPH_STATE:
            raise LogError(n, 'unknown state %r in the State column (use ☐ pending, 🔄 in progress, 👀 in review, ✅ closed, '
                              '➡ to planner, ✖ discarded)' % cells[C_STATE][:20])
        rows.append(dict(row_of(cells), idx=i, cells=cells))
        i += 1
    for k in range(i, len(lines)):
        if lines[k].strip() == '## Details':
            break
        if lines[k].strip():
            raise LogError(k + 1, 'only blank lines may sit between the table and `## Details`: a row goes inside the table, '
                                  'above its last line (move or remove this line)')
    top = max([last] + [int(ID_RX.match(r['id']).group(1)) for r in rows])
    return {'lines': lines, 'rows': rows, 'end': i, 'last': last, 'last_idx': last_idx, 'next': top + 1}


def counts_of(rows):
    out = {k: 0 for k in STATE_NAMES}
    for r in rows:
        out[r['state']] += 1
    return out


def read_log(brain):
    """The log of `brain` (the working copy), or None when there is no hotfixes.md. Raises LogError on a malformed file."""
    path = os.path.join(brain, HOTFIX_LOG)
    if not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8', newline='') as fh:
        p = parse(fh.read())
    rows = [{k: v for k, v in r.items() if k not in ('idx', 'cells')} for r in p['rows']]
    return {'last_id': max(p['next'] - 1, 0), 'rows': rows, 'counts': counts_of(rows)}


def today():
    t = os.environ.get('HOTFIX_LOG_TODAY', '')
    return t if re.fullmatch(r'\d{4}-\d{2}-\d{2}', t) else datetime.date.today().isoformat()


def slug(text):
    t = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', t).strip('-')[:40].strip('-') or 'fix'


# ---------------------------------------------------------------- operations: op(parsed, lines, args, ctx) -> (verb, ID)
def norm_id(raw):
    m = re.fullmatch(r'[Hh]-?(\d+)', raw.strip())
    if not m:
        raise Refuse('%r is not an ID like H-012' % raw[:30])
    return 'H-%03d' % int(m.group(1))


def find_row(p, raw):
    hid = norm_id(raw)
    r = next((x for x in p['rows'] if x['id'] == hid), None)
    if not r:
        raise Refuse('unknown ID %s' % hid)
    return r


def need_state(r, allowed, verb):
    if r['state'] not in allowed:
        raise Refuse('%s is %s: cannot %s (needs %s)' % (r['id'], LABEL[r['state']], verb, ' or '.join(LABEL[s] for s in allowed)))


def put(lines, r, **cells):
    idx = {'finding': C_FINDING, 'repos': C_REPOS, 'branch': C_BRANCH, 'mr': C_MR, 'state': C_STATE, 'note': C_NOTE}
    for k, v in cells.items():
        r['cells'][idx[k]] = LABEL[v] if k == 'state' else v
    lines[r['idx']] = render(r['cells'])


def need_text(value, what):
    t = oneline(value or '')
    if not t:
        raise Refuse('%s must not be empty' % what)
    return t


WAS_RX = re.compile(r'\(was [^()]*\)')


def note_text(value, what):
    """User text for a Note: `(was ...)` is the script's own history marker, so a typed one becomes `[was ...]` (the words stay)."""
    t = WAS_RX.sub(lambda m: '[' + m.group(0)[1:-1] + ']', need_text(value, what))  # a closed marker keeps its bracket balanced
    return t.replace('(was ', '[was ')



def append_details(lines, hid, body):
    if not any(ln.strip() == '## Details' for ln in lines):
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ['', '## Details']
    while lines and not lines[-1].strip():
        lines.pop()
    run = max([len(m) for m in re.findall(r'`+', body)] + [2])
    fence = '`' * (run + 1)
    lines += ['', '### ' + hid, fence] + body.split('\n') + [fence, '']


def op_add(p, lines, a, ctx):
    orig = a.finding or ''
    f = need_text(orig, 'the finding')
    n = ctx.get('n') or p['next']
    ctx['n'] = n
    hid = 'H-%03d' % n
    cells = [hid, f, need_text(a.by or 'owner', '--by'), today(), '—', '—', '—', LABEL['pending'], '']
    lines.insert(p['end'], render(cells))
    lines[p['last_idx']] = re.sub(r'Last ID:\s*H-\d+', 'Last ID: H-%03d' % max(n, p['last']), lines[p['last_idx']], count=1)
    parts = []
    if orig.strip() != f:
        parts.append(orig.strip('\n'))
    extra = a.detail
    if a.detail_file:
        try:
            with open(a.detail_file, encoding='utf-8', newline='') as fh:
                extra = fh.read()
        except (OSError, UnicodeDecodeError) as exc:
            raise Refuse('cannot read --detail-file %s: %s' % (a.detail_file, exc))
    if extra:
        parts.append(extra)
    if parts:
        append_details(lines, hid, '\n\n'.join(parts))
    return 'add', hid


def op_take(p, lines, a, ctx):
    r = find_row(p, a.id)
    need_state(r, ('pending',), 'take')
    repos = []
    for x in (a.repos or '').split(','):
        x = x.strip()
        if not REPO_RX.match(x):
            raise Refuse('%r is not a repo folder name' % x[:40])
        if x not in repos:
            repos.append(x)
    known = ctx.get('repos') or []
    for x in repos:
        if known and x not in known:
            raise Refuse('repo %s is not one of the hotfix session\'s repos (%s)' % (x, ', '.join(known)))
    base = 'hotfix/%s-%s' % (r['id'], slug(r['finding']))
    branch, n = base, 1
    history = ' '.join(WAS_RX.findall(r['note']))
    while re.search(re.escape(branch) + r'(?![\w-])', history):
        n += 1
        branch = '%s-%d' % (base, n)
    put(lines, r, repos=', '.join(repos), branch=branch, state='in_progress')
    return 'take', r['id']


def op_review(p, lines, a, ctx):
    r = find_row(p, a.id)
    need_state(r, ('in_progress',), 'review')
    refs = []
    for ref in a.mr or []:
        m = REF_RX.match(ref)
        if not m:
            raise Refuse('%r is not an MR reference: use repo!N (GitLab) or repo#N (GitHub)' % ref[:40])
        if m.group(1) not in r['repos']:
            raise Refuse('MR %s: %s is not one of the repos of %s (%s)' % (ref, m.group(1), r['id'], ', '.join(r['repos']) or 'none'))
        if ref not in refs:
            refs.append(ref)
    if not refs:
        raise Refuse('review needs at least one --mr')
    put(lines, r, mr=', '.join(refs), state='in_review')
    return 'review', r['id']


def op_close(p, lines, a, ctx):
    r = find_row(p, a.id)
    need_state(r, ('in_review',), 'close')
    put(lines, r, state='closed', note='closed ' + today())
    return 'close', r['id']


def op_to_planner(p, lines, a, ctx):
    r = find_row(p, a.id)
    need_state(r, ('pending', 'in_progress'), 'send to the planner')
    put(lines, r, state='planner', note=note_text(a.note, '--note'))
    return 'to-planner', r['id']


def op_wave(p, lines, a, ctx):
    r = find_row(p, a.id)
    need_state(r, ('planner',), 'assign a wave to')
    w = (a.wave or '').strip()
    if w not in ctx.get('waves', ()):
        raise Refuse('wave %s is not in the plan (waves: %s)' % (w[:30], ', '.join(ctx.get('waves', ())) or 'none'))
    rest = re.sub(r'^→\s*\S+(?:\s*·\s*)?', '', r['note'])
    put(lines, r, note='→ %s%s' % (w, ' · ' + rest if rest else ''))
    return 'wave', r['id']


def op_discard(p, lines, a, ctx):
    r = find_row(p, a.id)
    need_state(r, ('pending', 'in_progress', 'in_review'), 'discard')
    put(lines, r, state='discarded', note='discarded: ' + note_text(a.reason, '--reason'))
    return 'discard', r['id']


def reset_row(lines, r, note):
    """Back to ☐: Repos/Branch/MR clear, the Note keeps what was there as `(was <branch> · <mr refs>)` (older ones stay too)."""
    old = ' · '.join(x for x in ([r['branch']] if r['branch'] else []) + [', '.join(r['mrs'])] if x)
    kept = WAS_RX.findall(r['note'])
    put(lines, r, repos='—', branch='—', mr='—', state='pending',
        note=' '.join([note] + (['(was %s)' % old] if old else []) + kept))


def op_reopen(p, lines, a, ctx):
    r = find_row(p, a.id)
    need_state(r, ('in_review', 'discarded'), 'reopen')
    reset_row(lines, r, 'reopened: ' + note_text(a.note, '--note'))
    return 'reopen', r['id']


def op_sync(p, lines, a, ctx):
    done = []
    for r in p['rows']:
        d = ctx['decisions'].get(r['id'])
        if r['state'] != 'in_review' or not d or d[0] != ' '.join(r['mrs']):
            continue
        if d[1] == 'closed':
            put(lines, r, state='closed', note='closed ' + today())
        else:
            reset_row(lines, r, d[2])
        done.append('%s %s' % (r['id'], 'closed' if d[1] == 'closed' else 'reopened'))
    if not done:
        return None, None
    return 'sync %s' % ', '.join(done), None


OPS = {'add': op_add, 'take': op_take, 'review': op_review, 'close': op_close, 'to-planner': op_to_planner, 'wave': op_wave,
       'discard': op_discard, 'reopen': op_reopen, 'sync': op_sync}
WHO = {'init': ('planner', 'hotfix'), 'add': ('planner', 'hotfix'), 'wave': ('planner',), 'list': None}
for _n in ('take', 'review', 'close', 'to-planner', 'discard', 'reopen', 'sync'):
    WHO[_n] = ('hotfix',)


def apply(text, name, a, ctx):
    """(new text, verb, ID) of op `name` on `text`; LogError / Refuse when the text or the change is not valid."""
    p = parse(text)
    lines = list(p['lines'])
    verb, hid = OPS[name](p, lines, a, ctx)
    return '\n'.join(lines), verb, hid


# ---------------------------------------------------------------- session and plan
def resolve(plan, arg):
    """(session id, kind) of the caller: --session, else the folder the cwd sits in; kind is dev | hotfix | planner."""
    devs = [x['id'] for x in plan['sessions']]
    hot = plan['hotfix']['id'] if plan['hotfix'] else None
    pl = plan['planner']['name'] if plan['planner'] else None

    def named(s):
        """`s` as the Sessions table spells it (compared by casefold: macOS disks ignore case), else None."""
        return next((x for x in [hot, pl] + devs if x and x.casefold() == s.casefold()), None)

    def kind(s):
        s = named(s)
        return None if s is None else 'hotfix' if s == hot else 'planner' if s == pl else 'dev'
    cwd = os.path.realpath(os.getcwd())
    root = os.path.realpath(os.path.expanduser(plan['root']))
    rel = os.path.relpath(cwd, root).split(os.sep)[0]
    if arg and kind(rel) == 'dev' and not rel.startswith('..'):
        return named(rel), 'dev'  # --session cannot take a dev folder's cwd out of its session
    if arg:
        if not kind(arg):
            raise Refuse('unknown session %s (known: %s)' % (arg, ', '.join(devs + [x for x in (hot, pl) if x])))
        return named(arg), kind(arg)
    if kind(rel) and not rel.startswith('..'):
        return named(rel), kind(rel)
    if pl and cwd == os.path.realpath(os.path.expanduser(plan['project_root'])):
        return pl, 'planner'
    return None, None


def say(code, msg):
    print('hotfix-log: ' + msg, file=sys.stderr if code else sys.stdout)
    return code


def quiet(fn, *a, **kw):
    """brain_lock talks on stdout: keep it off ours (stdout carries the answer: an ID, a listing)."""
    with contextlib.redirect_stdout(sys.stderr):
        return fn(*a, **kw)


def write_file(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as fh:
        fh.write(text)


def read_raw(path):
    try:
        with open(path, encoding='utf-8', newline='') as fh:
            return fh.read()
    except FileNotFoundError:
        return None


def head_log(brain):
    top = brain_lock.repo_paths(brain)[0]
    blob = brain_lock.head_blob(top, os.path.relpath(os.path.realpath(os.path.join(brain, HOTFIX_LOG)), os.path.realpath(top)))
    return None if blob is None else blob[2].decode('utf-8')


def ignored_by(brain):
    """`<source>:<line>: <pattern>` of the git rule that ignores hotfixes.md, or None."""
    p = subprocess.run(['git', '-C', brain, 'check-ignore', '-v', '--', HOTFIX_LOG], capture_output=True, text=True, env=sp.GENV)
    if p.returncode != 0 or not p.stdout.strip():
        return None
    head = p.stdout.split('\t')[0].rsplit(':', 2)
    return '%s:%s: %s' % tuple(head) if len(head) == 3 else p.stdout.strip()


def refuse_ignored(brain):
    why = ignored_by(brain)
    return say(EXIT_REFUSED, '%s is ignored by git (%s): it would never be committed; remove that rule first' % (HOTFIX_LOG, why)) if why else None


def failure(code, brain, head, path, original, label, answer=None):
    """After a non-zero commit: HEAD unchanged -> the file goes back to what it was; HEAD moved (kept local) -> it equals HEAD already."""
    if brain_lock.rev(brain, 'HEAD') == head:
        if original is None:
            quiet(brain_lock.discard, brain, [HOTFIX_LOG])
        else:
            write_file(path, original)
        return say(code, '%s failed (exit %d): %s is as it was' % (label, code, HOTFIX_LOG))
    if answer:
        print(answer)  # the row exists locally: its ID is still the answer
    return say(code, '%s committed locally but not pushed (offline?): the next write pushes it' % label)


def empty_commit(brain, path, original, label):
    """A commit that reported success but left hotfixes.md unchanged in HEAD (git saw nothing to commit): unstage and remove what this call
    wrote, put back what was there, and fail: claiming a write that is in no commit would be a lie."""
    quiet(brain_lock.discard, brain, [HOTFIX_LOG])
    if original is not None:
        write_file(path, original)
    return say(1, '%s: nothing was committed (git saw no change in %s): the staged and written copy is removed, %s is as it was'
               % (label, HOTFIX_LOG, HOTFIX_LOG))


def run_init(brain):
    path = os.path.join(brain, HOTFIX_LOG)

    def cycle(last):
        if head_log(brain) is None and refuse_ignored(brain) is not None:
            return EXIT_REFUSED
        rc = quiet(brain_lock.do_sync, brain)
        if rc in (brain_lock.EXIT_CONFLICT, brain_lock.EXIT_VERIFY):
            return RETRY if rc == brain_lock.EXIT_CONFLICT and not last else say(rc, 'cannot init: the brain is not in sync (see above)')
        if head_log(brain) is not None:
            return say(0, '%s already exists: nothing to do' % HOTFIX_LOG)
        original = read_raw(path)
        try:
            if original is not None:
                parse(original)
        except LogError as exc:
            return say(EXIT_REFUSED, str(exc))
        others = other_logs(brain)
        if others:
            return say(EXIT_REFUSED, 'another %s exists above or below the documents root %s: %s: one log per documents root; use that one '
                                     '(--brain its folder) or remove it first' % (HOTFIX_LOG, brain, ', '.join(others)))
        if original is None:
            write_file(path, HEAD_TEXT)
        head, pushed = brain_lock.rev(brain, 'HEAD'), brain_lock.upstream(brain) is not None
        rc = quiet(brain_lock.do_commit, brain, ['-m', 'hotfix: init'], pushed, [HOTFIX_LOG])
        if rc:
            if rc == brain_lock.EXIT_CONFLICT and not last and brain_lock.rev(brain, 'HEAD') == head:
                if original is None:
                    quiet(brain_lock.discard, brain, [HOTFIX_LOG])
                return RETRY
            return failure(rc, brain, head, path, original, 'init')
        if head_log(brain) is None:
            return empty_commit(brain, path, original, 'init')
        return say(0, 'created %s' % HOTFIX_LOG)
    return go_twice(brain, cycle)


def lock_timeout():
    try:
        return float(os.environ.get('HOTFIX_LOG_LOCK_TIMEOUT', ''))
    except ValueError:
        return brain_lock.DEFAULT_TIMEOUT


def go_twice(brain, cycle):
    def go():
        rc = cycle(False)
        return cycle(True) if rc is RETRY else rc
    try:
        with brain_lock.held(brain, lock_timeout()):
            return go()
    except brain_lock.LockTimeout as exc:
        print('hotfix-log: ' + str(exc), file=sys.stderr)
        return 75


def restore_hint(brain):
    top = brain_lock.repo_paths(brain)[0]
    rel = os.path.relpath(os.path.realpath(os.path.join(brain, HOTFIX_LOG)), os.path.realpath(top))
    return 'git -C %s checkout -- %s' % (shlex.quote(os.path.realpath(top)), shlex.quote(rel))


def changed_ids(before, after):
    old = {r['id']: r['cells'] for r in parse(before)['rows']}
    return [r['id'] for r in parse(after)['rows'] if r['id'] in old and old[r['id']] != r['cells']]


def check_working_copy(brain, confirmed, original, a, ids=None):
    """LogError when the working copy holds a row HEAD lacks (ids=None) or, for the rows in `ids`, cells HEAD does not have: a hand
    edit or a killed write. The command is refused, the text is not touched; other rows' foreign edits are not our business."""
    head_rows = {r['id']: r for r in parse(confirmed)['rows']}
    for r in parse(original)['rows']:
        if ids is None and r['id'] not in head_rows:
            what = 'is not committed'
        elif ids is not None and r['id'] in ids and r['id'] in head_rows and head_rows[r['id']]['cells'] != r['cells']:
            what = 'differs from the committed copy'
        else:
            continue
        raise LogError(r['idx'] + 1, 'row %s %s (hand edit or an interrupted write): the line is still in the file, copy it if you need '
                                     'it, then restore the file with `%s` (or remove the line) and run the command again'
                       % (r['id'], what, restore_hint(brain)))


def run_write(brain, name, a, ctx0, plan_check=None):
    """One write of op `name`: sync, validate on HEAD's text, apply to the working copy, commit only that edit, push."""
    path = os.path.join(brain, HOTFIX_LOG)

    def cycle(last):
        if refuse_ignored(brain) is not None:
            return EXIT_REFUSED
        rc = quiet(brain_lock.do_sync, brain)
        if rc in (brain_lock.EXIT_CONFLICT, brain_lock.EXIT_VERIFY):
            return RETRY if rc == brain_lock.EXIT_CONFLICT and not last else say(rc, 'cannot write: the brain is not in sync with its upstream (see above)')
        if rc:
            print('hotfix-log: the brain is not in sync with its upstream (offline?): working on the local copy', file=sys.stderr)
        confirmed = head_log(brain)
        if confirmed is None:
            return say(EXIT_REFUSED, 'no %s in the brain: run `hotfix-log init` first' % HOTFIX_LOG)
        original = read_raw(path)
        ctx = dict(ctx0)
        try:
            ctx = plan_check(ctx, confirmed) if plan_check else ctx
            if original is not None and getattr(a, 'id', None):
                check_working_copy(brain, confirmed, original, a, [norm_id(a.id)])
            new_head, verb, hid = apply(confirmed, name, a, ctx)
            if verb is None:
                return say(0, 'sync: nothing to change')
            if original is not None:
                check_working_copy(brain, confirmed, original, a, changed_ids(confirmed, new_head))
            if original is not None:
                check_working_copy(brain, confirmed, original, a)
            new_work = apply(original, name, a, dict(ctx))[0] if original is not None else new_head
            parse(new_work)
        except (LogError, Refuse) as exc:
            return say(EXIT_REFUSED, str(exc))
        head, pushed = brain_lock.rev(brain, 'HEAD'), brain_lock.upstream(brain) is not None
        label = hid or verb.split()[0]
        write_file(path, new_work)
        message = 'hotfix(%s): %s' % (hid, verb) if hid else 'hotfix: ' + verb
        rc = quiet(brain_lock.do_commit, brain, ['-m', message], pushed, [HOTFIX_LOG],
                   edit=lambda p, text: apply(text, name, a, dict(ctx))[0])
        if rc:
            if rc == brain_lock.EXIT_CONFLICT and not last and brain_lock.rev(brain, 'HEAD') == head:
                write_file(path, original) if original is not None else None
                return RETRY
            return failure(rc, brain, head, path, original, label, hid if name == 'add' else None)
        if head_log(brain) == confirmed:
            return empty_commit(brain, path, original, label)
        print(hid if name == 'add' else '%s: %s' % (hid, verb) if hid else verb)
        return 0
    return go_twice(brain, cycle)


# ---------------------------------------------------------------- sync (forge)
def forge_of_clone(path):
    p = subprocess.run(['git', '-C', path, 'config', '--get', 'remote.origin.url'], capture_output=True, text=True, env=sp.GENV)
    return sd.forge_of({'remote': p.stdout.strip()}) if p.returncode == 0 else None


def mr_state(plan, repo, branch, ref):
    """('open'|'merged'|'closed', None) or (None, why): the state of one MR through gh or glab, asked in the hotfix session's clone."""
    m = REF_RX.match(ref)
    path = on_disk(os.path.abspath(os.path.join(os.path.expanduser(plan['root']), plan['hotfix']['id'], repo)))
    if not m or not os.path.isdir(path):
        return None, 'no clone of %s in the hotfix folder' % repo
    forge = forge_of_clone(path)
    if not forge:
        return None, 'the remote of %s has no forge' % repo
    kind, val = sd.mr_lookup(path, branch, forge, int(m.group(3)))
    if kind != 'ok':
        return None, val
    if val is None or val[1] not in ('open', 'merged', 'closed'):
        return None, '%s: no answer for %s' % (forge, ref)
    return val[1], None


def decide(plan, rows):
    """{ID: (the MR cell, 'closed' | 'pending', note)} for the 👀 rows that moved, and the warnings for the ones that could not be read."""
    out, warns = {}, []
    for r in rows:
        if r['state'] != 'in_review' or not r['mrs']:
            continue
        states = {}
        for ref in r['mrs']:
            st, why = mr_state(plan, REF_RX.match(ref).group(1) if REF_RX.match(ref) else '', r['branch'], ref)
            states[ref] = st
            if st is None:
                warns.append('%s: %s not checked (%s): the row stays as it is' % (r['id'], ref, why))
        cell = ' '.join(r['mrs'])
        shut = [ref for ref, st in states.items() if st == 'closed']
        if shut:
            out[r['id']] = (cell, 'pending', 'MR %s closed without merge' % ', '.join(shut))
        elif all(st == 'merged' for st in states.values()):
            out[r['id']] = (cell, 'closed', '')
    return out, warns


def run_sync(brain, plan, a, ctx0):
    if a.dry_run:
        text = read_raw(os.path.join(brain, HOTFIX_LOG))
        try:
            p = parse(text) if text is not None else None
        except LogError as exc:
            return say(EXIT_REFUSED, str(exc))
        if p is None:
            return say(EXIT_REFUSED, 'no %s in the brain: run `hotfix-log init` first' % HOTFIX_LOG)
        out, warns = decide(plan, p['rows'])
        for w in warns:
            print('hotfix-log: ' + w, file=sys.stderr)
        for hid, (_, st, note) in sorted(out.items()):
            print('would %s %s%s' % ('close' if st == 'closed' else 'reopen', hid, '' if st == 'closed' else ' (%s)' % note))
        print('sync --dry-run: %d row(s) would change, nothing written' % len(out))
        return 0

    def check(ctx, confirmed):
        out, warns = decide(plan, parse(confirmed)['rows'])
        for w in warns:
            print('hotfix-log: ' + w, file=sys.stderr)
        return dict(ctx, decisions=out)
    return run_write(brain, 'sync', a, ctx0, check)


# ---------------------------------------------------------------- list
def run_list(brain, a):
    try:
        data = read_log(brain)
    except LogError as exc:
        return say(EXIT_REFUSED, str(exc))
    if a.json:
        if data and a.state:
            data = dict(data, rows=[r for r in data['rows'] if r['state'] == a.state])
        print(json.dumps(data, ensure_ascii=False, sort_keys=True))
        return 0
    if data is None:
        print('no %s yet (run `hotfix-log init`)' % HOTFIX_LOG)
        return 0
    print(' · '.join('%d %s' % (data['counts'][k], k.replace('_', ' ')) for k in STATE_NAMES))
    for r in data['rows']:
        if a.state and r['state'] != a.state:
            continue
        print(printable('%s  %s  %s%s%s' % (r['id'], LABEL[r['state']], r['finding'], '  [%s]' % ', '.join(r['repos']) if r['repos'] else '',
                                            '  %s' % ', '.join(r['mrs']) if r['mrs'] else '')))
    return 0


# ---------------------------------------------------------------- prompt
def page_script():
    """The sibling prompts-regen.py as a module: the lane's prompt has ONE render, the one the page uses."""
    spec = importlib.util.spec_from_file_location('prompts_regen', os.path.join(HERE, 'prompts-regen.py'))
    mod = importlib.util.module_from_spec(spec)
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True  # `prompt` never writes
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = keep
    return mod


def unrenderable(name):
    print('hotfix-log: %s missing or unusable: renovate the brain (`renovate-check --copy-scripts`)' % os.path.join(HERE, name), file=sys.stderr)
    return 1


def run_prompt(brain, module, a):
    plan, _ = sp.build(brain, module, a.root)
    if plan['errors']:
        return say(EXIT_REFUSED, 'the plan has errors (run session-plan --check): %s' % '; '.join(plan['errors']))
    if not plan['hotfix']:
        if a.json:
            print('null')
            return 0
        return say(EXIT_REFUSED, 'no hotfix session in the plan')
    try:
        page = page_script()
        values, render = page.hotfix_values, page.hotfix_data
    except Exception:  # noqa: BLE001 - missing, older or broken copy
        return unrenderable('prompts-regen.py')
    with contextlib.redirect_stderr(io.StringIO()):  # its warning speaks of the page's block
        data = render(brain, plan, module)
    if not data:
        return unrenderable(page.HOTFIX_TMPL)
    log = os.path.isfile(os.path.join(brain, HOTFIX_LOG))
    if not log:
        print('hotfix-log: no %s yet (run `hotfix-log init`)' % HOTFIX_LOG, file=sys.stderr)
    if a.json:
        vals = values(pathlib.Path(brain), plan, module)
        print(json.dumps(dict(data, cwd=vals['CWD'], brain=vals['BRAIN'], module=module, log=log, repos=plan['hotfix']['repos']),
                         ensure_ascii=False))
    else:
        print('LAUNCH: %s\n\n```text\n%s\n```' % (data['launch'], data['prompt']))
    return 0


# ---------------------------------------------------------------- cli
class Parser(argparse.ArgumentParser):
    def error(self, message):
        print('usage error: ' + message, file=sys.stderr)
        sys.exit(64)


VALUE_FLAGS = ('--module', '--finding', '--by', '--detail', '--detail-file', '--repos', '--mr', '--note', '--reason', '--session', '--root', '--brain', '--state')


def glue(argv):
    """`--flag -text` -> `--flag=-text`: a value that starts with a dash is still its flag's value."""
    out, i = [], 0
    while i < len(argv):
        if argv[i] in VALUE_FLAGS and i + 1 < len(argv) and argv[i + 1].startswith('-'):
            out.append('%s=%s' % (argv[i], argv[i + 1]))
            i += 2
        else:
            out.append(argv[i])
            i += 1
    return out


def parser():
    ap = Parser(description='The findings log of the hotfix lane.', allow_abbrev=False)
    ap.add_argument('--brain', required=True)
    ap.add_argument('--module')
    ap.add_argument('--root')
    ap.add_argument('--session')
    sub = ap.add_subparsers(dest='cmd', required=True, parser_class=lambda **kw: Parser(allow_abbrev=False, **kw))
    sub.add_parser('init')
    p = sub.add_parser('add')
    p.add_argument('--finding', required=True)
    p.add_argument('--by')
    g = p.add_mutually_exclusive_group()
    g.add_argument('--detail')
    g.add_argument('--detail-file')
    p = sub.add_parser('take')
    p.add_argument('id')
    p.add_argument('--repos', required=True)
    p = sub.add_parser('review')
    p.add_argument('id')
    p.add_argument('--mr', action='append', required=True)
    sub.add_parser('close').add_argument('id')
    for n, flag in (('to-planner', '--note'), ('discard', '--reason'), ('reopen', '--note')):
        p = sub.add_parser(n)
        p.add_argument('id')
        p.add_argument(flag, required=True)
    p = sub.add_parser('wave')
    p.add_argument('id')
    p.add_argument('wave')
    sub.add_parser('sync').add_argument('--dry-run', action='store_true')
    p = sub.add_parser('list')
    p.add_argument('--state', choices=STATE_NAMES)
    p.add_argument('--json', action='store_true')
    sub.add_parser('prompt').add_argument('--json', action='store_true')
    return ap


def is_module(d):
    return os.path.isfile(os.path.join(d, 'task.md')) or os.path.isfile(os.path.join(d, 'execute.md'))


def on_disk(path):
    """`path` (already a realpath) with every component spelled as the disk spells it: on a case-insensitive disk `Modules` and
    `modules` are one folder and must not become two roots. A component that cannot be listed keeps the spelling it has."""
    cur = os.sep
    for part in path.split(os.sep)[1:]:
        try:
            names = os.listdir(cur)
        except OSError:
            names = []
        asked = os.path.join(cur, part)  # absent on a case-sensitive disk when spelled otherwise: then the name alone decides
        same = part if part in names else next((n for n in sorted(names) if n.casefold() == part.casefold()
                                                and (not os.path.exists(asked) or os.path.samefile(os.path.join(cur, n), asked))), part)
        cur = os.path.join(cur, same)
    return cur


def has_plan(d):
    """A folder with a plan of its own (task.md or execute.md) or with at least one module under `modules/`."""
    base = os.path.join(d, 'modules')
    try:
        mods = os.listdir(base)
    except OSError:
        mods = []
    return is_module(d) or any(is_module(os.path.join(base, m)) for m in mods)


def work_tree(d):
    """The real path of the git work tree that holds `d`, or None outside one."""
    p = subprocess.run(['git', '-C', d, 'rev-parse', '--show-toplevel'], capture_output=True, text=True, env=sp.GENV)
    return os.path.realpath(p.stdout.strip()) if p.returncode == 0 and p.stdout.strip() else None


def doc_root(brain):
    """(documents root, module or None): the ONE folder that holds hotfixes.md for whatever folder `brain` names; never guessed from a
    folder NAME alone. p = realpath(brain), every component spelled as on disk. p belongs to a module layout only when ALL hold:
    (1) p lies at or below some `X/modules/<m>` (`modules` matched case-insensitively); (2) `X/modules/<m>` holds task.md or execute.md;
    (3) X is a documents folder (task.md, execute.md, or a module under its `modules/`); (4) X and p are in the same git work tree.
    Several `modules` components: the OUTERMOST that qualifies; root = X, module = `modules/<m>`. p == X/modules (X qualifying by 3
    and 4) gives root X, module None. In every other case root = p, which must hold task.md, execute.md or a `modules/` folder with
    a module, else Refuse (exit 6). The log is `<root>/hotfixes.md`, always."""
    p = on_disk(os.path.realpath(os.path.expanduser(brain)))
    parts = p.split(os.sep)
    for i in range(1, len(parts)):
        if parts[i].lower() != 'modules':
            continue
        x = os.sep.join(parts[:i]) or os.sep
        mod = parts[i] + '/' + parts[i + 1] if i + 1 < len(parts) else None
        if (mod is None or is_module(os.path.join(x, parts[i], parts[i + 1]))) and has_plan(x) and work_tree(x) == work_tree(p):
            return x, mod
    if not (is_module(p) or sd.list_modules(p)):
        raise Refuse('%s is not a documents folder (no task.md, execute.md or modules/): pass the folder you give session-plan as --brain' % p)
    return p, None


def pick_module(brain, module, need_plan):
    """(documents root, module whose plan is read or None). The log is always at the root. Raises Refuse (exit 6)."""
    if module:
        parts = module.replace('\\', '/').split('/')
        if os.path.isabs(module) or '..' in parts or module.startswith('~'):
            raise Refuse('--module %s: must be a folder below the documents root (no absolute path, no `..`), like `--module modules/billing`'
                         % module)
    module = (module or '').strip('/') or None
    root, found = doc_root(brain)
    d = os.path.abspath(brain)  # the root spelled as the user spelled the brain (the plan's paths follow that spelling), when it is that folder
    while os.path.realpath(d) != root and d != os.path.dirname(d):
        d = os.path.dirname(d)
    root = d if os.path.realpath(d) == root else root
    if module:
        if found and module != found:
            raise Refuse('--module %s disagrees with --brain %s, which is the module %s of %s: drop --module or pass --brain %s'
                         % (module, brain, found, root, root))
        mdir = os.path.join(root, module)
        rel = os.path.relpath(os.path.realpath(mdir), os.path.realpath(root))
        if not is_module(mdir) or rel == '.' or rel.startswith('..'):
            raise Refuse('--module %s: %s has no task.md or execute.md below %s (modules here: %s)'
                         % (module, mdir, root, ', '.join(sd.list_modules(root)) or 'none'))
        return root, module
    if found or is_module(root):
        return root, found
    mods = sd.list_modules(root)
    if len(mods) > 1 and need_plan:
        raise Refuse('%s holds several modules (%s) and no plan of its own: pass --module M (the plan is read from the module, the log stays '
                     'at %s); for instance `hotfix-log --brain %s --module %s ...`'
                     % (root, ', '.join(mods), os.path.join(root, HOTFIX_LOG), root, mods[0]))
    return root, mods[0] if len(mods) == 1 else None


def other_logs(root):
    """Every other hotfixes.md that could be taken for this one: in a folder above the documents root (up to the git top) or anywhere
    below it. A log in a sibling tree of the same repo is another project's and is not listed."""
    top = os.path.realpath(brain_lock.repo_paths(root)[0])
    root = os.path.realpath(root)
    out, d = [], os.path.dirname(root)
    while (d == top or d.startswith(top + os.sep)):
        if os.path.isfile(os.path.join(d, HOTFIX_LOG)):
            out.append(os.path.join(d, HOTFIX_LOG))
        if d == top:
            break
        d = os.path.dirname(d)
    for cur, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x != '.git']
        if HOTFIX_LOG in files and cur != root:
            out.append(os.path.join(cur, HOTFIX_LOG))
    return sorted(out)


def main(argv=None):
    a = parser().parse_args(glue(list(sys.argv[1:] if argv is None else argv)))
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    brain = os.path.abspath(os.path.expanduser(a.brain))
    if not os.path.isdir(brain):
        print('hotfix-log: brain dir not found: %s' % brain, file=sys.stderr)
        return 64
    try:
        brain, module = pick_module(brain, a.module, a.cmd != 'list')
    except Refuse as exc:
        return say(EXIT_REFUSED, str(exc))
    if a.cmd == 'list':
        return run_list(brain, a)
    if a.cmd == 'prompt':
        return run_prompt(brain, module, a)
    plan, _ = sp.build(brain, module, a.root)
    try:
        who, kind = resolve(plan, a.session)
    except Refuse as exc:
        return say(EXIT_REFUSED, str(exc))
    if not who:
        return say(EXIT_REFUSED, 'cannot tell your session from the cwd: open it in <root>/<Session> (or at the project root for the planner) or pass --session')
    if kind == 'dev':
        return say(EXIT_REFUSED, '%s is a dev session: findings are written by the hotfix session or the planner; put it in your handoff' % who)
    if kind not in WHO[a.cmd]:
        return say(EXIT_REFUSED, '%s is the %s session: `%s` is written by the %s' % (who, kind, a.cmd, ' or '.join(WHO[a.cmd])))
    if not plan['hotfix']:
        return say(EXIT_REFUSED, 'no hotfix session in the plan: the planner opens the lane first')
    if a.cmd == 'init':
        return run_init(brain)
    ctx = {'repos': plan['hotfix']['repos'], 'waves': [w['id'] for w in plan['waves']]}
    if a.cmd == 'sync':
        return run_sync(brain, plan, a, ctx)
    return run_write(brain, a.cmd, a, ctx)


if __name__ == '__main__':
    sys.exit(main())
