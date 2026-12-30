#!/usr/bin/env python3
"""session-plan - sessions, milestones and layout of a brain's waves (stdlib only).

Reads the wave map (task.md, else execute.md section 5), the `Max sessions`, `Root`, `Env census` and
`Env wave` lines and the Sessions, Session environment and Milestones tables of execute.md section 5, and
the wave durations of the timeframe plan (ES/EN names, a `Duration (sessions)` or `Sessions` column, default 1).
A session name is `<project>-<name>`, all lowercase (`acme-dev2`, default `<project>-dev<N>`; it is also its folder's name). A
capitalised legacy name stays valid with a warning; two names that differ only by case are an error; names match any case.
A wave map without a `Session` column is IMPLICIT mode: one session named after the project, no milestones,
every wave waits for its deps and the previous wave. A session is one developer: a `Repos` cell `all`, empty or
`—` means every git clone directly under the root that is not a session folder (a row with a dash in BOTH Repos
and Workspace is the old brain-only session: no repos, cwd = the brain, and a warning to re-plan).
A wave is closed when it is ✅ done, 🔀 merged (any tag) or ⛔ with a superseded tag (supersed, superad, sustitu,
reemplaz). Closed waves carry no Session or Milestone duty, sit in milestone H0 with width 0, are never stamped,
take no place in their session's order and block nobody. A started wave (🔄) waits only for its dependencies.

Usage:
  session_plan.py --brain DIR [--module M] [--root DIR] (--check | --json | --stamp | --add-columns)
  session_plan.py --brain DIR [--module M] [--root DIR] --claim WAVE [--plan FP] [--session S]
  session_plan.py --brain DIR [--module M] [--root DIR] --publish (-m MSG | -F FILE) -- PATHS
  session_plan.py --brain DIR [--module M] [--root DIR] --planner-prompt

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
           never touches closed waves; a 🔄 wave whose pending fences all carry a current PLAN line keeps its body lines (the planner's
           clone also its REBASE line and its SESSION line when that is a ☐ stamp's: its id and cwd, the deps and at most one
           other wave of the session as waits), so its fp does not move; --stamp notes a held wave whose paths it would have rewritten
           (they stay until the wave closes): a wave with no or an old PLAN line is stamped as always.
           then `PLAN: <Wave> · <fp>` as the last line of the block (every explicit brain): fp = first 12 hex of the sha256 of the
           wave's pending fence bodies with every stamp-managed line (SESSION, ENV, REBASE, PLAN) removed.
  --claim  phase a's first act (a conflict, exit 3, repeats the whole cycle once; a brain with no upstream commits locally and exits 0
           with a note, and a stderr line with the `git push -u <origin, the only remote, else <remote>> <branch>` that lets other clones see it when the brain
           has a remote; on a detached HEAD the line says to check out the brain's branch and run the same --claim again): under the brain lock, sync, check (wave exists and is pending, its Session is the caller's
           (--session, else inferred as status-digest does), its waits are closed, --plan equals the current fp: required in an
           explicit brain), flip ☐ -> 🔄 in the Status cell of task.md and execute.md section 5 and commit + push just that flip (HEAD's text of
           each file plus the flip: another session's uncommitted hunk in the same file is never committed and stays in the tree, staged if it was;
           a wave with no row or no prompt in HEAD is refused, 6, with the line to `brain-lock commit --push` the plan first; --publish stays whole-file);
           brain_lock re-runs the checks on the synced tree before the push (a re-plan in between fails the claim). Already 🔄
           and the caller's, this call committing nothing: exit 0 `already claimed` (`claim ok` when its own commit is in the branch). A failed claim leaves nothing flipped (the inverse edit, never a checkout).
  --add-columns  insert `Session` and `Milestone` before `Depends on` in the wave-map tables of task.md and
           execute.md section 5 that lack them, a `—` in every regular row (a malformed row is skipped with a
           warning naming its line); idempotent; runs under the brain lock.
  --publish  the PLANNER only (the `Workspace planner` row of the Sessions table; run from its own clone of the brain):
           --check clean, no stale PLAN line, a CLAIM step in every pending phase-a prompt, plan-audit sealed and current, no changed or
           untracked file under the docs dir left out of PATHS (all 1), then the wave-level diff of the working tree against HEAD (+ added ~ changed: wave-map
           row, prompt fp or detailed-plan section · - removed); a changed or removed wave that is not ☐ at HEAD is refused (7) before
           any edit (a wave with a handoff, plan_audit.started_waves, counts as taken even while it is ☐); one row is appended to plan-changes.md beside task.md (time · planner · `+W21 ~W14 -W16` · message; a wave that ends as the upstream has it is left out) and
           PATHS + plan-changes.md are committed and pushed under the brain lock, the synced tree re-checked before the push
           (brain-lock --verify): a touched wave claimed or closed upstream fails it. 3 conflict · 4 a touched wave was claimed or
           closed or handed off upstream: the row is removed by the inverse edit, the working edits stay, ONE line gives the recovery.
  --planner-prompt  print the planner's standing prompt (deterministic).
Planner: a Sessions row with Workspace `planner` (default name <project>-planner): at most one, owns no wave, its name does not end
in dev<N>, no environment row, no Preview, never counted in Max sessions; needs explicit sessions and one dev session at least.
--json carries `planner: {name, cwd, brain, brain_repo}` (null without one; brain_repo = the planner's clone of the git repo, brain =
the same folder, or the brain's subfolder inside the clone when the brain is a folder of its repo); `sessions`, `waves` and every per-session list stay dev-only.
Session model (explicit plan, no dev is Workspace `main`; `is_legacy` tells): the planner is the main session, its cwd is the project root and
`planner.folder` = `<root>/<Planner>` holds its clone (every "where its clone lives" reads `folder`); the Env wave may belong to any dev.
In it a 🔄 wave whose SESSION line is stamped at the project root started in the original clones: --stamp leaves its SESSION, ENV and body as
they are (its PLAN fp and its claim stay valid), --check says once that it stays there until its dev is moved, and --claim never infers a dev
from the project root (the planner's folder: it asks for --session); --check also warns when the pending Env wave's prompt runs
`--expect-zero` without `--root <root>/<Session>` of its own session.
A dev on Workspace `main` is the 0.28 model: read as before (planner cwd = its folder, no `folder` key) plus one warning to move it to its own folder.
Root order: --root (a parent that holds a `projects/` folder resolves to it), else the `adcm.root` git config of the brain's repo
(session-workspace stores it, with `adcm.projectRoot`, in the planner's clone), else the `> **Root:** <path>` line of execute.md
(relative to the brain), else the nearest ancestor of the brain with a `projects/` folder.
Exit codes: 0 ok · 1 errors/refused (an unclosed prompt fence refuses --stamp and names its line) · 64 usage ·
75 brain lock timeout. --claim adds 3 conflict · 4 verify failed (plan changed meanwhile) · 5 stale prompt · 6 not yours / not ready /
not pending, each with ONE stderr line naming the reason and the fix. --publish: 0 · 1 errors/offline · 3 conflict · 4 touched wave claimed
upstream · 6 not the planner · 7 touched wave not ☐ at HEAD · 64 usage · 75 lock timeout.
"""
import argparse
import contextlib
import copy
import datetime
import difflib
import hashlib
import json
import math
import os
import re
import shlex
import subprocess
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
GENV = brain_lock.GIT_ENV if brain_lock else None  # git without GIT_*_PATHSPECS: the brain's hooks see stock pathspec rules
try:
    import plan_audit  # noqa: E402
except ImportError:
    plan_audit = None

GLYPHS = '✅🔄⛔⏸☐🔀'
NAME_RX = re.compile(r'^[a-z][a-z0-9]+-[a-z][a-z0-9]+$')  # <project>-dev<N>: the session's name and its folder
LEGACY_NAME_RX = re.compile(r'^[A-Z][A-Za-z0-9]+-[A-Z][A-Za-z0-9]+$')  # 0.31.0 names: still valid, with a warning
# Project id and Preview land in `.session-env`, which a shell sources: a plain identifier or nothing (session_workspace uses this one).
SAFE_ENV_VALUE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*\Z')
DASH = ('', '—', '–', '-', 'n/a')
SESSION_LINE = re.compile(r'^SESSION: (\S+) · cwd (.+?) · waits (.+)$')
ENV_LINE = re.compile(r'^ENV: (\S+) · dev (-?\d+) · dev shift (-?\d+) · stack shift (-?\d+)$')
REBASE_LINE = ("REBASE: fetch and rebase onto origin/%s when another session's MR merges, at phase start and before "
               "opening or updating the MR; then repeat the DoD (execute.md section 5)")
PLAN_LINE = re.compile(r'^PLAN: (\S+) · ([0-9a-f]{12})$')
EXIT_STALE, EXIT_REFUSED = 5, 6  # --claim: stale prompt · not yours / not ready / not pending (3 and 4 are brain_lock's)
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
    """The SESSION, ENV, REBASE and PLAN lines are stamped output, never evidence or rewrite targets."""
    return bool(SESSION_LINE.match(line) or ENV_LINE.match(line) or REBASE_RX.match(line) or PLAN_LINE.match(line))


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


def is_legacy(workspaces):
    """True when one dev of an explicit plan works in the main clones (Workspace `main`): the 0.28 model, read as it was, plus a
    warning. An explicit plan with no `main` dev is the session model (planner at the project root, every dev in its own folder).
    `workspaces`: the Workspace values of the devs ({id: workspace}.values() of build(), or the parsed rows' `workspace`)."""
    return any(w == 'main' for w in workspaces)


def project_root(brain, root):
    """The PROJECT ROOT: the nearest folder that holds both the brain and the workspace root; the brain's parent
    when root is empty, the two share no folder (other drive), or the shared one is the filesystem root, the home
    directory or a folder above it, or the brain or the root itself. A brain given as a symlink is resolved first.
    (A planner's clone sits inside the root: its project root comes from the `adcm.projectRoot` git config, see clone_config.)"""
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


def clone_config(brain, key):
    """The local git config value of `key` in the repo of `brain` ('' when unset or not a repo): session-workspace stores the
    absolute `adcm.root` and `adcm.projectRoot` in the planner's clone, whose own path says nothing about the main brain's."""
    p = subprocess.run(['git', '-C', brain, 'config', '--local', '--get', key], capture_output=True, text=True,
                       env=brain_lock.GIT_ENV if brain_lock else None)
    return p.stdout.strip() if p.returncode == 0 else ''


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
                named_all = [sd.norm(r) for r in repos] in (['all'], ['todos'])
                out.append({'id': sid, 'goal': get(gi) or '', 'repos': repos, 'preview': get(pi),
                            'workspace': ws if ws in ('main', 'planner', 'hotfix') else 'own', 'brain_only': brain_only,
                            'all': not brain_only and (not repos or named_all), 'named_all': named_all})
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


def name_ok(name):
    """True for a session name of either spelling: lowercase, or the legacy capitalised one."""
    return bool(NAME_RX.match(name) or LEGACY_NAME_RX.match(name))


def table_name(ids, name):
    """`name` as the Sessions table spells it (`ids`), whatever its case; `name` itself when no id matches."""
    if name is None or name in ids:
        return name
    return next((i for i in ids if i.casefold() == name.casefold()), name)


def clones_under(root, skip):
    """Git clones directly under the root (a `.git` dir or file), sorted, skipping session folders (any case)."""
    try:
        names = os.listdir(root)
    except OSError:
        return []
    low = {s.lower() for s in skip}
    return sorted(n for n in names if n.lower() not in low and os.path.isdir(os.path.join(root, n))
                  and os.path.exists(os.path.join(root, n, '.git')))


def is_clone_name(root, name):
    """True when a git clone directly under the root is `name`, ignoring case (names are compared, so any disk answers the same)."""
    return name.casefold() in {c.casefold() for c in clones_under(root, ())}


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
    cfg_root, cfg_project = clone_config(brain, 'adcm.root'), clone_config(brain, 'adcm.projectRoot')
    root, root_exists = find_root(brain, root_override or cfg_root, meta['root'])  # --root > adcm.root > the Root line
    proj = os.path.abspath(os.path.expanduser(cfg_project)) if cfg_project else project_root(brain, root)
    plan = {'implicit': not explicit, 'max_sessions': None, 'root': tilde(root),
            'project_root': tilde(proj), 'planner': None, 'hotfix': None, 'errors': errors,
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
    spelled = {}
    for x in sessions:
        first = spelled.setdefault(x['id'].casefold(), x['id'])
        if first != x['id']:
            errors.append("session names differ only by case: '%s' / '%s'" % (first, x['id']))
        if LEGACY_NAME_RX.match(x['id']) and (explicit or x['workspace'] in ('planner', 'hotfix')):
            warnings.append("legacy session name '%s': rename it with session-workspace --brain %s --session %s --rename-lower%s"
                            % (x['id'], tilde(brain), x['id'], ' --module %s' % module if module else ''))
    ids = [x['id'] for x in sessions]
    planners = [x for x in sessions if x['workspace'] == 'planner']
    hotfixes = [x for x in sessions if x['workspace'] == 'hotfix']
    sessions = [x for x in sessions if x['workspace'] not in ('planner', 'hotfix')]  # neither is a dev: every list below is dev-only
    plan['max_sessions'] = parse_max(exec_text)
    ses_of = {w: table_name(ids, rows[w]['session']) for w in order}
    ms_of = {w: rows[w]['milestone'] for w in order}
    malformed = {w for w in order if rows[w].get('malformed') or exec_rows.get(w, {}).get('malformed')}
    if explicit:
        for w in order:
            if w not in exec_rows:
                continue
            ex = exec_rows[w]
            if ses_of[w] is None:  # a column missing in task.md is read from execute.md section 5
                ses_of[w] = table_name(ids, ex['session'])
            if ms_of[w] is None:
                ms_of[w] = ex['milestone']
            if not closed[w] and task_order and task_rows[w]['session'] and ex['session'] \
                    and task_rows[w]['session'].casefold() != ex['session'].casefold():
                errors.append('wave %s: Session %s in execute.md section 5 differs from %s in task.md'
                              % (w, ex['session'], task_rows[w]['session']))
    title = wave_titles(base, order)
    for w in order:
        title[w] = title[w] or rows[w]['title']
    env_rows, env_table = parse_env(sec5)
    for r in env_rows:
        r['session'] = table_name(ids, r['session'])
    new_model = explicit and not is_legacy(x['workspace'] for x in sessions)
    check_planner(plan, brain, root, planners, sessions, env_rows, ses_of, order, explicit, new_model, bool(hotfixes))
    check_hotfix(plan, root, hotfixes, sessions, ses_of, order, explicit)
    pids = {x['id'] for x in planners}
    env_rows = [r for r in env_rows if r['session'] not in pids]
    if not explicit:
        return implicit_plan(plan, brain, base, order, deps, glyph, closed, title, dur), {}
    for s in sessions:  # a session is one developer: `all` / empty / — = every clone under the root
        if s['all']:
            s['repos'] = clones_under(root, [x['id'] for x in sessions + hotfixes])
    legacy = [s['id'] for s in sessions if s['brain_only']]
    if legacy:
        warnings.append('session%s %s: Repos — and Workspace — is the old brain-only session (no repos, cwd = the '
                        'brain); brain-only sessions ended: re-plan the brain with "planifica sesiones"'
                        % ('s' if len(legacy) > 1 else '', ', '.join(legacy)))
    mains = [x['id'] for x in sessions if x['workspace'] == 'main']
    if mains:
        warnings.append('session%s %s: Workspace main is the 0.28 model: move %s to its own folder (Workspace own, own environment '
                        'row) and open the planner at the project root' % ('s' if len(mains) > 1 else '', ', '.join(mains),
                                                                           'them' if len(mains) > 1 else 'it'))
    elif sessions and not planners:
        warnings.append('no planner row in the Sessions table: the main session at the project root has no declared planner '
                        '(add `| <project>-planner | Planning | — | planner | — |`)')
    ctx = {'order': order, 'new_model': new_model, 'deps': deps, 'glyph': glyph, 'closed': closed, 'malformed': malformed, 'title': title,
           'dur': dur, 'ses_of': ses_of, 'ms_of': ms_of, 'sessions': sessions, 'milestones': milestones, 'planner_ids': pids,
           'hotfixes': hotfixes, 'hotfix_ids': {x['id'] for x in hotfixes},
           'exec_text': exec_text, 'root': root, 'root_exists': root_exists, 'env_rows': env_rows, 'env_table': env_table, 'meta': meta,
           'blocks': s7_blocks(exec_text)}
    explicit_plan(plan, brain, ctx)
    return plan, {s['id']: s['workspace'] for s in sessions}


def planner_brain_paths(brain, cwd):
    """(the planner's clone of the brain's git repo, the brain folder inside it) under the planner's folder `cwd`: the same
    folder when the brain is a repo of its own, the subfolder inside the clone of the whole repo when it is a folder of one."""
    top = subprocess.run(['git', '-C', brain, 'rev-parse', '--show-toplevel'], capture_output=True, text=True,
                         env=brain_lock.GIT_ENV if brain_lock else None).stdout.strip()
    rel = os.path.relpath(os.path.realpath(brain), os.path.realpath(top)) if top else '.'
    if rel == '.':
        repo = os.path.join(cwd, os.path.basename(brain))
        return repo, repo
    repo = os.path.join(cwd, os.path.basename(os.path.realpath(top)))
    return repo, os.path.join(repo, rel)


def check_planner(plan, brain, root, planners, devs, env_rows, ses_of, order, explicit, new_model=False, has_hotfix=False):
    """The `Workspace planner` row: at most one, owns no wave, a name that is no `dev<N>`, no environment row, no Preview,
    never a dev (every dev list stays without it), explicit sessions with at least one dev. Sets plan['planner']: its `folder`
    `<root>/<Planner>` holds its brain clone; in the session model (`new_model`) its cwd is the project root and `folder` is
    a key of the block, in the 0.28 model the cwd is that folder and there is no `folder` key."""
    errors = plan['errors']
    if not planners:
        return
    names = ', '.join(x['id'] for x in planners)
    if len(planners) > 1:
        errors.append('more than one planner session: %s' % names)
    pl = planners[0]
    n = pl['id']
    if not name_ok(n):
        errors.append('planner name %s does not match <project>-<name>, default <project>-planner' % n)
    if re.search(r'dev\d+$', n, re.I):
        errors.append('planner name %s ends in dev<N>: a planner is not a dev (default <project>-planner)' % n)
    if n in {x['id'] for x in devs}:
        errors.append('session %s is duplicated in the Sessions table' % n)
    if is_clone_name(root, n):
        errors.append('planner name %s is already a main clone folder in %s' % (n, tilde(root)))
    for w in order:
        if ses_of.get(w) == n:
            errors.append('planner %s owns wave %s: a planner owns no wave' % (n, w))
    for r in env_rows:
        if r['session'] == n:
            errors.append('Session environment: planner %s has no environment: remove its row' % n)
    if pl['preview']:
        errors.append('planner %s has no Preview: it runs no environment' % n)
    if not explicit:
        errors.append('planner %s needs explicit sessions (a Session column in the wave map)' % n)
    elif not devs and not has_hotfix:  # a hotfix session counts as the code session a planner needs (0.30.0)
        errors.append('planner %s needs at least one dev session in the Sessions table' % n)
    folder = os.path.join(root, n)
    repo, inner = planner_brain_paths(brain, folder)
    plan['planner'] = {'name': n, 'cwd': plan['project_root'] if new_model else tilde(folder), 'brain': tilde(inner),
                       'brain_repo': tilde(repo)}
    if new_model:
        plan['planner']['folder'] = tilde(folder)


def check_hotfix(plan, root, hotfixes, devs, ses_of, order, explicit):
    """The `Workspace hotfix` row: at most one, owns no wave, a name that is no `dev<N>`, at least one repo, explicit sessions. Its
    environment row is checked in validate_env. Sets plan['hotfix'] = {id, repos, all, preview, env}; env is filled by explicit_plan."""
    errors = plan['errors']
    if not hotfixes:
        return
    if len(hotfixes) > 1:
        errors.append('more than one hotfix session: %s' % ', '.join(x['id'] for x in hotfixes))
    h = hotfixes[0]
    n = h['id']
    if not name_ok(n):
        errors.append('hotfix name %s does not match <project>-<name>, default <project>-hotfix' % n)
    if re.search(r'dev\d+$', n, re.I):
        errors.append('hotfix name %s ends in dev<N>: a hotfix session is not a dev (default <project>-hotfix)' % n)
    if n in {x['id'] for x in devs}:
        errors.append('session %s is duplicated in the Sessions table' % n)
    if is_clone_name(root, n):
        errors.append('hotfix name %s is already a main clone folder in %s' % (n, tilde(root)))
    if not h['repos'] and not h['named_all']:
        errors.append('hotfix session %s has no repos' % n)
    for r in ([] if h['all'] else h['repos']):
        if not bare_name(r):
            errors.append('hotfix session %s: Repos cell %s is not a bare folder name (no path, no . or ..)' % (n, r))
    for w in order:
        if ses_of.get(w) == n:
            errors.append('wave %s is assigned to the hotfix session %s: a hotfix session takes no waves' % (w, n))
    if not explicit:
        errors.append('hotfix session %s needs explicit sessions (a Session column in the wave map)' % n)
    repos = clones_under(root, [x['id'] for x in devs + hotfixes]) if h['all'] else h['repos']
    plan['hotfix'] = {'id': n, 'repos': repos, 'all': h['all'], 'preview': h['preview'], 'env': None}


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
        if not name_ok(s['id']):
            errors.append('session name %s does not match <project>-<name>, default <project>-dev<N> (%s)'
                          % (s['id'], NAME_RX.pattern))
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
        elif ses_of[w] not in sdict and ses_of[w] not in c['planner_ids'] | c['hotfix_ids']:  # such a wave has its own error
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
    for s in sessions + c['hotfixes']:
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
        for s in sessions + c['hotfixes']:
            for r in ([] if s['all'] else s['repos']):
                if not os.path.isdir(os.path.join(root, r)):
                    warnings.append('session %s: repo %s has no main clone in %s' % (s['id'], r, tilde(root)))
    return sdict, stage


def validate_env(plan, c, sdict, stage, waves):
    """Session environment table, `Env census` and `Env wave` rules; returns {session id: env row}.
    A brain planned before this release (no table, no census line) only gets warnings."""
    errors, warnings = plan['errors'], plan['warnings']
    sessions, meta, order = c['sessions'], c['meta'], c['order']
    own = [s['id'] for s in sessions if s['workspace'] == 'own' and not s['brain_only']]
    hot = [x['id'] for x in c['hotfixes']]
    known = dict(sdict)  # the sessions a row may name: the devs and the hotfix session
    known.update({x['id']: x for x in c['hotfixes']})
    by = {}
    if not c['env_table']:
        if own:
            warnings.append('no Session environment table in execute.md section 5: own sessions %s share dev-server '
                            'and local-stack ports' % ', '.join(own))
    else:
        for r in c['env_rows']:
            sid = r['session']
            if sid not in known:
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
            s = known.get(sid)
            if r['dev'] is not None and r['dev'] <= 0:
                errors.append('Session environment: session %s has Dev %d, devs count from 1' % (sid, r['dev']))
            if s and s['workspace'] == 'main' and (r['dev_shift'], r['stack_shift']) != (0, 0) \
                    and None not in (r['dev_shift'], r['stack_shift']):
                errors.append('Session environment: main session %s must have dev shift 0 and stack shift 0' % sid)
            if sid in own and 0 in (r['dev_shift'], r['stack_shift']):
                errors.append('Session environment: own session %s needs non-zero shifts' % sid)
            if sid in hot and 0 in (r['dev_shift'], r['stack_shift']):
                errors.append('Session environment: hotfix session %s needs non-zero shifts' % sid)
        for key, label in (('dev', 'Dev'), ('dev_shift', 'Dev shift'), ('stack_shift', 'Stack shift')):
            seen = {}
            for sid, r in by.items():
                if r[key] is not None and sid in known:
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
            if r['project_id'] and sid in known:
                pids.setdefault(r['project_id'], []).append(sid)
        for v, ids in sorted(pids.items()):
            if len(ids) > 1:
                errors.append('Session environment: Project id %s is shared by %s' % (v, ', '.join(ids)))
    for sid in hot[:1]:  # the row is not optional for a hotfix session (the table or its row may be missing altogether)
        if sid not in by:
            errors.append('hotfix session %s has no row in the Session environment table' % sid)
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
    if c['new_model']:
        if not s:
            errors.append('Env wave %s must belong to a dev session (it is in %s)' % (ew, c['ses_of'][ew] or 'no session'))
    elif not s or s['workspace'] != 'main':
        mains = [x['id'] for x in sessions if x['workspace'] == 'main']
        errors.append('Env wave %s must belong to the main session%s (it is in %s)'
                      % (ew, ' ' + mains[0] if mains else '', c['ses_of'][ew] or 'no session'))
    if c['new_model'] and s:
        want = os.path.join(c['root'], s['id'])
        cmds = re.sub(r'\\\n', ' ', '\n'.join(c['blocks'].get(ew, [])))
        for ln in re.split(r'&&|\|\||;|\||\n', cmds):  # per command: a --root of another command does not count
            if '--expect-zero' in ln and 'census' in ln and not any(
                    os.path.abspath(os.path.expanduser(m.strip('`\'"').rstrip('/'))) == os.path.abspath(want)
                    for m in re.findall(r'--root[=\s]+(\S+)', ln)):
                warnings.append('Env wave %s: its prompt runs --expect-zero without --root %s (the folder of its own session %s): it would '
                                'measure the original clones' % (ew, tilde(want), s['id']))
                break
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


def at_project_root(cwd, plan):
    """True when a SESSION line's cwd is the project root: a wave stamped there started in the original clones."""
    return os.path.realpath(os.path.expanduser(cwd)) == os.path.realpath(os.path.expanduser(plan['project_root']))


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
                if c['new_model'] and glyph[w] == '🔄' and at_project_root(m.group(2), plan):
                    plan['warnings'].append('wave %s: still in the original clones (its SESSION line is stamped at the project root) and stays '
                                            'there until its dev is moved to its own folder' % w)
                elif m.group(2) != waves[w]['cwd']:
                    plan['warnings'].append('wave %s: the SESSION line is stamped with cwd %s, the plan says %s: run --stamp'
                                            % (w, m.group(2), waves[w]['cwd']))
                break
    old = outdated_plans(c['exec_text'], {'waves': [waves[w] for w in order]})
    if old:
        plan['warnings'].append('PLAN line out of date: %s — run --stamp' % ', '.join(old))
    if plan['planner']:
        bare = claimless_waves(c['exec_text'], {'waves': [waves[w] for w in order]})
        if bare:
            plan['warnings'].append('%s: %s (prompts older than 0.28.0): renovate the brain, then re-render execute.md §7 (sessions.md §7)'
                                    % (NOCLAIM, ', '.join(bare)))
    env = validate_env(plan, c, sdict, stage, waves)
    if plan['hotfix']:
        e = env.get(plan['hotfix']['id'])
        plan['hotfix']['env'] = {k: e[k] for k in ('dev', 'dev_shift', 'stack_shift', 'project_id')} if e else None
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


NOCLAIM = 'pending phase-a prompts carry no CLAIM step'


def claimless_waves(exec_text, plan):
    """☐ waves whose pending phase-a prompts (or phase-less ones) never name `--claim`: prompts older than 0.28.0."""
    lines = (exec_text or '').split('\n')
    start = s7_start(lines)
    if start is None:
        return []
    wave = {w['id']: w for w in plan['waves']}
    seen, has = set(), set()
    for o, c, wid in pending_fences(lines, start, wave)[0]:
        head = next((S7_HEAD.match(lines[k]) for k in range(o, start, -1) if S7_HEAD.match(lines[k])), None)
        if head and head.group(2) not in (None, 'a'):
            continue
        seen.add(wid)
        if any('--claim' in l for l in lines[o + 1:c]):
            has.add(wid)
    return [w['id'] for w in plan['waves'] if w['status'] == '☐' and w['id'] in seen and w['id'] not in has]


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


def restamp(body, w, s, own, ses, repos, path_rx, warns, line3=None, rebase=None, paths=True, keep=None):
    """The fence body with the SESSION line as its 2nd line, the ENV line (`line3`, own sessions only) and the REBASE
    line (`rebase`, the wave's REBASE text in plans of two or more sessions) right after it, and the session's repo paths pointing at its
    clone: `<root>/<Session>/<repo>` for an own workspace, `<root>/<repo>` for main (absolute, ~ and relative
    `<root name>/` forms); with `paths` False the body lines are left as they are, `keep` is a SESSION line to write as it is."""
    def fix(m):
        seg1, seg2 = m.group(2), m.group(3)
        if table_name(ses, seg1) in ses:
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
    new = [ln if stamped(ln) or not paths else path_rx.sub(fix, ln) for ln in body]
    line2 = keep or 'SESSION: %s · cwd %s · waits %s' % (s['id'], w['cwd'], ', '.join(w['waits']) or '—')
    j = 1
    while j < len(new) and stamped(new[j]):  # the old stamp block: SESSION, ENV, REBASE
        j += 1
    new[1:j] = [line2] + ([line3] if line3 else []) + ([rebase] if rebase else [])
    return new  # the PLAN line is added by stamp(): it needs the fingerprint of every fence of the wave


def fence_fp(bodies):
    """Short hash of a wave's prompt text (its pending fence bodies) with every stamp-managed line removed: stamping
    never changes it, so the PLAN line it writes is itself stable."""
    text = '\n--\n'.join('\n'.join(l for l in b if not stamped(l)) for b in bodies)
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:12]


def held_waves(lines, spans, wave):
    """Waves in progress (🔄) whose pending fences all carry a PLAN line with the fp of their current text: --stamp leaves their
    body lines as they are, so the fp the planner's --publish compares does not move for a wave nobody re-planned."""
    bodies = {}
    for o, c, wid in spans:
        bodies.setdefault(wid, []).append(lines[o + 1:c])
    return {wid for wid, b in bodies.items() if wave[wid]['status'] == '🔄' and all(
        any((m := PLAN_LINE.match(ln)) and m.group(1) == wid and m.group(2) == fence_fp(b) for ln in body) for body in b)}


def kept_session_line(body, w, s, wave):
    """The SESSION line of a 🔄 wave's fence when it is the one a ☐ stamp left: this id and cwd, the waits the deps list followed by at
    most one other wave of the same session (a 🔄 wave waits only for its deps; the extra wave is what the claim dropped), else None."""
    head = 'SESSION: %s · cwd %s · waits ' % (s['id'], w['cwd'])
    for ln in body:
        if ln.startswith(head):
            waits = [x for x in ln[len(head):].split(', ') if x != '—']
            extra = waits[len(w['deps']):]
            same = len(extra) <= 1 and all(x != w['id'] and x in wave and wave[x]['session'] == w['session'] for x in extra)
            return ln if sorted(waits[:len(w['deps'])]) == sorted(w['deps']) and same else None  # the deps as a set: a moved row reorders them
    return None


def started_at_root(lines, spans, wave, plan):
    """Waves in progress (🔄) with a pending fence whose SESSION line is stamped at the project root: they started in the original clones."""
    return {wid for o, c, wid in spans if wave[wid]['status'] == '🔄' and any(
        (m := SESSION_LINE.match(ln)) and at_project_root(m.group(2), plan) for ln in lines[o + 1:c])}


def waves_at_root(brain, module, plan):
    """{wave id} of the waves in progress that are still stamped at the project root (execute.md as it is on disk)."""
    lines = (read(os.path.join(module_dir(brain, module), 'execute.md')) or '').split('\n')
    start = s7_start(lines)
    if start is None:
        return set()
    wave = {w['id']: w for w in plan['waves']}
    return started_at_root(lines, pending_fences(lines, start, wave)[0], wave, plan)


def stamp(plan, workspace, brain, module, root_path, move=None, text=None):
    """(path, new text or None when unchanged, notes) for execute.md's section 7; path None = failure (notes[0]).
    `move`: a dev that has just left the original clones (session-workspace --migrate): its 🔄 waves are stamped like its ☐ ones (new
    SESSION and ENV lines, repo paths pointing at its folder) instead of being left as they are. `text`: the text to stamp (HEAD's)."""
    path = os.path.join(module_dir(brain, module), 'execute.md')
    text = read(path) if text is None else text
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
    warns, changed, news = [], 0, []
    held, noted = held_waves(lines, spans, wave), set()
    at_root = set() if is_legacy(workspace.values()) else started_at_root(lines, spans, wave, plan)  # started in the original clones
    moving = {wid for _, _, wid in spans if move and wave[wid]['session'] == move and wave[wid]['status'] == '🔄'}
    at_root, held = at_root - moving, held - moving
    pl = plan.get('planner')
    mine = bool(pl and os.path.realpath(brain) == os.path.realpath(os.path.expanduser(pl['brain'])))
    for o, c, wid in spans:
        w = wave[wid]
        s = ses[w['session']]
        own = workspace.get(s['id']) != 'main'
        rebase = REBASE_LINE % bases.get(wid, 'main') if len(plan['sessions']) >= 2 else None
        keep = None
        if wid in at_root:  # SESSION, ENV and body stay as they are until its dev is moved (the PLAN line is rewritten, its fp is the same)
            news.append([ln for ln in lines[o + 1:c] if not PLAN_LINE.match(ln)])
            continue
        if wid in held:
            probe = restamp(lines[o + 1:c], w, s, own, ses, repos, path_rx, [])
            if wid not in noted and [x for x in probe if not stamped(x)] != [x for x in lines[o + 1:c] if not stamped(x)]:
                noted.add(wid)
                warns.append('%s is in progress: its prompt keeps the old repo paths until it closes' % wid)
        if wid in held and mine:  # the planner's clone leaves the REBASE line of such a fence as it is (absent stays absent), and its
            rebase = next((ln for ln in lines[o + 1:c] if REBASE_RX.match(ln)), None)  # SESSION line when a ☐ stamp left it
            keep = kept_session_line(lines[o + 1:c], w, s, wave)
        news.append(restamp(lines[o + 1:c], w, s, own, ses, repos, path_rx, warns, env_line(s, root_path) if own else None,
                            rebase, wid not in held, keep))
    fps = {wid: fence_fp([n for (_, _, x), n in zip(spans, news) if x == wid]) for _, _, wid in spans}
    for (o, c, wid), new in reversed(list(zip(spans, news))):
        j = 1
        while j < len(new) and stamped(new[j]):
            j += 1
        new = new[:j] + ['PLAN: %s · %s' % (wid, fps[wid])] + new[j:]
        if new != lines[o + 1:c]:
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


# ---------------------------------------------------------------- move a dev out of the original clones (session-workspace --migrate)
def table_span(lines, names):
    """(first, end) line indexes of the first table under the first `###` heading that starts with one of `names`, or None."""
    on, first = False, None
    for i, ln in enumerate(lines):
        m = re.match(r'#{3,}\s+(.*)$', ln)
        if m or re.match(r'#{1,2}\s', ln):
            if first is not None:
                return first, i
            on = bool(m) and sd.norm(sd.plain(m.group(1))).startswith(names)
        elif on and ln.lstrip().startswith('|'):
            first = i if first is None else first
        elif first is not None:
            return first, i
    return (first, len(lines)) if first is not None else None


def set_cell(line, k, value):
    p = pipes(line)
    return line[:p[k] + 1] + ' %s ' % value + line[p[k + 1]:] if len(p) > k + 1 else line


def move_edit(text, sid, env):
    """text with the Sessions row of `sid` turned from Workspace main to own and its Session environment row set to `env` ({dev,
    dev_shift, stack_shift, project_id}; added at the end of the table when it has none; None leaves that table alone). Only those cells
    change. None when nothing changes (run twice = once) or when the Sessions table is missing."""
    raw = text.split('\n')
    lines = sd.strip_comments(text)
    secs = [x for x in sd.sections(lines) if x['kind'] == 'waves']
    lo, hi = (secs[0]['start'], secs[0]['end']) if secs else (0, len(raw))
    out = list(raw)
    span = table_span(lines[lo:hi], ('sessions', 'sesiones'))
    if span is None:
        return None
    first, end = lo + span[0], lo + span[1]
    h = norm_header(sd.cells(raw[first]))
    ci, wi = sd.col(h, r'(?:session|sesion)'), sd.col(h, r'(?:workspace|espacio)')
    for i in range(first + 2, end):
        cs = sd.cells(raw[i])
        if ci is not None and wi is not None and max(ci, wi) < len(cs) and cell(cs[ci]).casefold() == sid.casefold() and sd.norm(cs[wi]) == 'main':
            out[i] = set_cell(raw[i], wi, 'own')
    span = table_span(lines[lo:hi], ('session environment', 'entorno de sesion'))
    if env is not None and span is not None:
        first, end = lo + span[0], lo + span[1]
        h = norm_header(sd.cells(raw[first]))
        cols = [sd.col(h, r'(?:session|sesion)'), sd.col(h, r'dev$'), sd.col(h, r'dev\s*shift'), sd.col(h, r'stack\s*shift'),
                sd.col(h, r'(?:project|proyecto)')]
        vals = [sid, env['dev'], env['dev_shift'], env['stack_shift'], env['project_id']]
        rows = [(i, sd.cells(raw[i])) for i in range(first + 2, end)]
        row = next((i for i, cs in rows if None not in cols and cols[0] < len(cs) and cell(cs[cols[0]]).casefold() == sid.casefold()), None)
        if None not in cols and row is None:
            cells = [''] * len(h)
            for k, v in zip(cols, vals):
                cells[k] = str(v)
            out.insert(end, '| ' + ' | '.join(cells) + ' |')
        elif row is not None:
            for k, v in zip(cols[1:], vals[1:]):
                if k < len(sd.cells(out[row])) and sd.cells(out[row])[k] != str(v):
                    out[row] = set_cell(out[row], k, v)
    new = '\n'.join(out)
    return None if new == text else new


def moved_view(plan, workspace, dev, env):
    """(plan, workspace) as they read once `dev` is own: its waves and session carry its folder `<root>/<dev>` and its environment row.
    A copy: the dry run of --migrate stamps against it before anything is written."""
    p, ws = copy.deepcopy(plan), dict(workspace)
    ws[dev] = 'own'
    folder = tilde(os.path.join(os.path.expanduser(p['root']), dev))
    for w in p['waves']:
        if w['session'] == dev:
            w['cwd'] = folder
    for x in p['sessions']:
        if x['id'] == dev:
            x['cwd'], x['env'] = folder, env
    return p, ws


def stamp_diff(brain, module, root_override, dev, env):
    """The lines `stamp(move=dev)` would change in execute.md once `dev` is own, as unified-diff lines (hunks without context), or None
    when the plan has errors or no section 7."""
    plan, workspace = build(brain, module, root_override)
    if plan['errors'] or plan['implicit']:
        return None
    dev = table_name(workspace, dev)
    if workspace.get(dev) == 'main':
        plan, workspace = moved_view(plan, workspace, dev, env)
    path, new, _notes = stamp(plan, workspace, brain, module, os.path.expanduser(plan['root']), dev)
    if path is None:
        return None
    old = read(path) or ''
    return [l for l in difflib.unified_diff(old.split('\n'), (new if new is not None else old).split('\n'), lineterm='', n=0)
            if not l.startswith(('---', '+++'))]


def run_move(brain, module, root_override, dev, env, part, message):
    """session-workspace --migrate, steps 4 (part `plan`: the dev's Sessions and environment rows) and 5 (part `stamp`: its prompts):
    execute.md is written the way --claim writes it, under the brain lock: sync, edit the working copy, commit HEAD's text plus the edit
    (an uncommitted draft in the same file stays out of the commit and in the working tree), push. 0 or the brain-lock exit code."""
    def cycle(last):
        path = os.path.join(module_dir(brain, module), 'execute.md')
        rc = brain_lock.do_sync(brain)
        if rc:
            print('session-plan: cannot write the brain: it is not in sync with its upstream (see above)', file=sys.stderr)
            return rc
        plan, workspace = build(brain, module, root_override)
        if plan['errors'] or plan['implicit']:
            print('session-plan: refusing to write, the plan has errors (run --check)', file=sys.stderr)
            return 1
        root = os.path.expanduser(plan['root'])
        sid = table_name(workspace, dev)
        if part == 'plan':
            def edit(_p, t):
                return move_edit(t, sid, env)
        else:
            probe = stamp(plan, workspace, brain, module, root, sid)
            if probe[0] is None:
                print('session-plan: cannot stamp: ' + probe[2][0], file=sys.stderr)
                return 1

            def edit(_p, t):
                return stamp(plan, workspace, brain, module, root, sid, t)[1]
        before = read_keep(path)
        new = edit(path, before)
        if new is not None:
            with open(path, 'w', encoding='utf-8', newline='') as fh:
                fh.write(new)
        head = brain_lock.rev(brain, 'HEAD')
        rc = brain_lock.do_commit(brain, ['-m', message], brain_lock.upstream(brain) is not None, [os.path.relpath(path, brain)], edit=edit)
        if rc and brain_lock.rev(brain, 'HEAD') == head:  # nothing committed: the working copy goes back to what it was
            if new is not None and read_keep(path) == new:
                with open(path, 'w', encoding='utf-8', newline='') as fh:
                    fh.write(before)
            if rc == brain_lock.EXIT_CONFLICT and not last:
                return RETRY
        return rc

    def go():
        rc = cycle(False)
        return cycle(True) if rc is RETRY else rc
    if brain_lock is None:
        print('session-plan: brain_lock.py not found next to this script: renovate the brain', file=sys.stderr)
        return 1
    return locked(brain, 'moving a dev', go)


# ---------------------------------------------------------------- claim
def wave_fps(exec_text, plan):
    """{wave: fp} of every wave with a pending prompt fence in execute.md section 7: the fp --stamp writes on its PLAN line."""
    lines = (exec_text or '').split('\n')
    start = s7_start(lines)
    if start is None:
        return {}
    wave = {w['id']: w for w in plan['waves']}
    bodies = {}
    for o, c, wid in pending_fences(lines, start, wave)[0]:
        bodies.setdefault(wid, []).append(lines[o + 1:c])
    return {wid: fence_fp(b) for wid, b in bodies.items()}


def outdated_plans(exec_text, plan):
    """Waves (map order) whose pending fences carry a PLAN line with an fp other than the recomputed one: the prompt text
    was edited after the last --stamp."""
    fps = wave_fps(exec_text, plan)
    lines = (exec_text or '').split('\n')
    start = s7_start(lines)
    if start is None:
        return []
    wave = {w['id']: w for w in plan['waves']}
    bad = set()
    for o, c, wid in pending_fences(lines, start, wave)[0]:
        for ln in lines[o + 1:c]:
            m = PLAN_LINE.match(ln)
            if m and m.group(2) != fps[wid]:
                bad.add(wid)
    return [w['id'] for w in plan['waves'] if w['id'] in bad]


def flip_status(text, wid, old, new):
    """text with the Status glyph of wave `wid` turned from `old` to `new` in the first wave-map row that carries it
    (only that cell of that line changes), or None when no row has it."""
    raw = text.split('\n')
    for ix, body, n, _ in wave_tables(text):
        for c, line in body:
            r = sd.wave_row(c, ix, n)
            if not r or r['id'] != wid or len(c) != n:
                continue
            tokens = re.split(r'(?<!\\)\|', raw[line - 1])
            if len(tokens) - 2 != n:
                continue
            for k in ([ix['status']] if ix['status'] is not None else [0, 1]):
                if old in tokens[k + 1]:
                    tokens[k + 1] = tokens[k + 1].replace(old, new, 1)
                    raw[line - 1] = '|'.join(tokens)
                    return '\n'.join(raw)
    return None


def claim_check(plan, wid, session, fp_arg, fps, brain, started, outdated=()):
    """(exit code, ONE line naming the reason and the fix) of the claim checks; (0, 'claim ok'|'already claimed')
    when they pass. `started`: the verify run on the synced tree, where the flip is already in (status 🔄)."""
    w = next((x for x in plan['waves'] if x['id'] == wid), None)
    fix = 'run `status-digest --brain %s --session %s` for the waves ready' % (tilde(brain), session)
    if not w:
        return EXIT_REFUSED, 'wave %s is not in the wave map: %s' % (wid, fix)
    if w['status'] not in ('☐', '🔄') or (started and w['status'] != '🔄'):
        return EXIT_REFUSED, 'wave %s is %s, not pending: %s' % (wid, w['status'], fix)
    if w['session'] != session:
        return EXIT_REFUSED, 'wave %s belongs to session %s, you are %s: open that session, or %s' % (wid, w['session'], session, fix)
    closed = {x['id'] for x in plan['waves'] if x['closed']}
    unmet = [u for u in w['waits'] if u not in closed]
    if unmet:
        return EXIT_REFUSED, 'wave %s waits for %s (not closed): wait for the merge, then %s' % (wid, ', '.join(unmet), fix)
    if wid in outdated:
        return EXIT_REFUSED, ('the PLAN line of wave %s is out of date in the brain (its prompt was edited after the last stamp): '
                              'the planner runs `session-plan --stamp` and publishes, then %s' % (wid, fix))
    if fp_arg is None and not plan['implicit']:
        return 64, '--plan <fp> is required: copy it from the PLAN line of your prompt (the fp after the dot)'
    if fp_arg is not None and fp_arg != fps.get(wid):
        return EXIT_STALE, ('stale prompt for wave %s: its PLAN fp %s is not the brain\'s %s: run `status-digest --brain %s '
                            '--prompt %s:a` for the fresh prompt' % (wid, fp_arg, fps.get(wid) or 'none', tilde(brain), wid))
    return 0, 'already claimed' if w['status'] == '🔄' and not started else 'claim ok'


def claim_session(plan, arg, new_model=False):
    """(session id, error line|None): --session, else the one the cwd names (status-digest's rule), else the only one; in the session
    model a cwd under the project root names a dev only inside `<root>/<Dev>`: the root (where the planner sits), projects/, an
    original clone, the brain and the planner folder infer no dev, not even the only one."""
    ids = [x['id'] for x in plan['sessions']]
    if arg:
        arg = table_name(ids, arg)
        return (arg, None) if arg in ids else (None, 'unknown session %s (known: %s)' % (arg, ', '.join(ids)))
    if new_model:
        cwd, proj = os.path.realpath(os.getcwd()), os.path.realpath(os.path.expanduser(plan['project_root']))
        rel = os.path.relpath(cwd, os.path.realpath(os.path.expanduser(plan['root'])))
        if (cwd == proj or cwd.startswith(proj + os.sep)) and table_name(ids, rel.split(os.sep)[0]) not in ids:
            return None, ('the cwd is under the project root but not inside <root>/<Dev>, no dev is inferred from it: '
                          'pass --session (one of %s)' % ', '.join(ids))
    scope, _ = sd.session_scope({'ids': ids, 'root': plan['root']}, None)
    if len(scope) == 1:
        return scope[0], None
    try:  # the main session sits at the project root (not under <root>/<Session>): the session whose stamped cwd is the cwd
        here = os.path.realpath(os.getcwd())
        same = [x['id'] for x in plan['sessions'] if os.path.realpath(os.path.expanduser(x['cwd'])) == here]
    except OSError:
        same = []
    if len(same) == 1:
        return same[0], None
    return None, 'cannot tell your session from the cwd: open it in <root>/<Session> or pass --session (one of %s)' % ', '.join(ids)


def claim_files(base):
    return [n for n in ('task.md', 'execute.md') if os.path.isfile(os.path.join(base, n))]


def read_keep(path):
    """The text of `path` with its line endings as they are (a CRLF file stays CRLF), '' when unreadable."""
    try:
        with open(path, encoding='utf-8', errors='replace', newline='') as fh:
            return fh.read()
    except OSError:
        return ''


def undo_flips(base, wid, files):
    """The inverse edit of the claim flip, on the CURRENT content of each file: another session's uncommitted hunk in the
    same file stays byte for byte (never a checkout or a discard)."""
    for name in files:
        path = os.path.join(base, name)
        new = flip_status(read_keep(path), wid, '🔄', '☐')
        if new is not None:
            with open(path, 'w', encoding='utf-8', newline='') as fh:
                fh.write(new)


def verify_command(brain, module, root, wid, session, fp_arg):
    """The claim checks re-run against the synced tree (brain_lock runs it with cwd and ADCM_BRAIN_SYNCED_TREE = that tree)."""
    top = subprocess.run(['git', '-C', brain, 'rev-parse', '--show-toplevel'], capture_output=True, text=True, env=GENV).stdout.strip()
    rel = os.path.relpath(os.path.realpath(brain), os.path.realpath(top)) if top else '.'
    where = '"$ADCM_BRAIN_SYNCED_TREE"' + ('' if rel == '.' else '/' + shlex.quote(rel))
    args = ['--module', module] if module else []
    args += ['--claim', wid, '--verify-claim', '--session', session, '--root', os.path.expanduser(root)]
    args += ['--plan', fp_arg] if fp_arg else []
    return ' '.join([shlex.quote(sys.executable), shlex.quote(os.path.abspath(__file__)), '--brain', where] + [shlex.quote(a) for a in args])


def held_behind(brain, base, files):
    """The sentence naming the claim files another session's uncommitted edit holds behind the upstream (the `behind:` of the
    sync), or '': that edit must be committed or dropped before the claim can converge."""
    up = brain_lock.upstream(brain)
    if not up:
        return ''
    top = brain_lock.repo_paths(brain)[0]
    mine = {os.path.relpath(os.path.join(os.path.realpath(base), n), os.path.realpath(top)): n for n in files}
    moved = set(subprocess.run(['git', '-C', top, 'diff', '--name-only', 'HEAD', up[2]], capture_output=True, text=True, env=GENV).stdout.split())
    held = [mine[p] for p in mine if p in moved and p in brain_lock.dirty_paths(brain)]
    return '' if not held else ('; %s has an uncommitted edit that blocked the sync (behind:): commit or drop that edit first, then re-run'
                                % ', '.join(held))


def head_text(brain, path):
    """`path` as committed at HEAD ('' when HEAD has no such file)."""
    top = brain_lock.repo_paths(brain)[0]
    blob = brain_lock.head_blob(top, os.path.relpath(os.path.realpath(path), os.path.realpath(top)))
    return blob[2].decode('utf-8', 'replace').replace('\r\n', '\n').replace('\r', '\n') if blob else ''  # as `read` sees a file


def head_rows(brain, path):
    """{wave: raw line} of the wave-map rows of `path` as committed at HEAD ({} when HEAD has no such file)."""
    return row_lines(head_text(brain, path))


RETRY = object()  # run_claim: the cycle hit a conflict and starts once more


def run_claim(brain, module, root_override, wid, fp_arg, session_arg, verify_only=False):
    def decide():
        plan, workspace = build(brain, module, root_override)
        session, err = claim_session(plan, session_arg, not plan['implicit'] and not is_legacy(workspace.values()))
        if err:
            return plan, None, EXIT_REFUSED, err
        fps = wave_fps(read(os.path.join(module_dir(brain, module), 'execute.md')), plan)
        code, msg = claim_check(plan, wid, session, fp_arg, fps, brain, verify_only,
                                outdated_plans(read(os.path.join(module_dir(brain, module), 'execute.md')), plan))
        return plan, session, code, msg

    def say(code, msg):
        print('session-plan: ' + msg, file=sys.stderr if code else sys.stdout)
        return code
    if verify_only:  # run by brain_lock on the synced tree: no lock, no sync, no edit
        code, msg = decide()[2:]
        return code if not code else say(code, msg)  # a verify that passes prints nothing: the claim's own line is the one
    if brain_lock is None:
        return say(1, 'brain_lock.py not found next to this script: renovate the brain')

    def cycle(last):
        """One sync, check, flip, commit; RETRY after a conflict (exit 3) that left nothing behind, unless `last`."""
        base = module_dir(brain, module)
        rc = brain_lock.do_sync(brain)
        if rc:
            return say(rc, 'cannot claim wave %s: the brain is not in sync with its upstream (see above)' % wid)
        plan, session, code, msg = decide()
        if code:
            return say(code, msg)
        files = claim_files(base)
        head = brain_lock.rev(brain, 'HEAD')
        missing = [n for n in files if wid in row_lines(read(os.path.join(base, n))) and wid not in head_rows(brain, os.path.join(base, n))]
        in_head = wave_fps(head_text(brain, os.path.join(base, 'execute.md')), plan).get(wid)
        if not missing and in_head != wave_fps(read(os.path.join(base, 'execute.md')), plan).get(wid):
            missing = ['execute.md']  # the rows are committed, its prompt is not
        if missing:  # the claim commits HEAD's text plus its flip: a row that is only in the working tree has nothing to flip
            return say(EXIT_REFUSED, 'wave %s is not in the committed brain (%s): commit the plan first with `brain-lock --brain %s commit --push -m "<message>" -- <PATHS>`'
                       % (wid, ', '.join(missing), tilde(brain)))
        files = [n for n in files if head_text(brain, os.path.join(base, n))]  # an untracked file that does not name the wave is left alone
        flipped = []
        for name in files:  # the tree follows the claim: a file whose row is already 🔄 (by hand) is left as it is
            new = flip_status(read_keep(os.path.join(base, name)), wid, '☐', '🔄')
            if new is not None:
                with open(os.path.join(base, name), 'w', encoding='utf-8', newline='') as fh:
                    fh.write(new)
                flipped.append(name)
        if not flipped and msg != 'already claimed':
            return say(EXIT_REFUSED, 'wave %s has no Status cell to flip in task.md or execute.md section 5' % wid)
        paths = [os.path.relpath(os.path.join(base, n), brain) for n in files]
        pushed = brain_lock.upstream(brain) is not None
        nonce = os.urandom(6).hex()  # tells our own commit from an identical claim another clone pushed first
        rc = brain_lock.do_commit(brain, ['-m', 'claim wave %s (%s)' % (wid, session), '-m', 'claim-id: ' + nonce], pushed, paths,
                                  verify=verify_command(brain, module, plan['root'], wid, session, fp_arg),
                                  edit=lambda path, text: flip_status(text, wid, '☐', '🔄'))  # HEAD's text + the flip: another session's hunk stays out
        if rc and brain_lock.rev(brain, 'HEAD') == head:  # nothing committed: the flip goes back, the rest of the file stays
            undo_flips(base, wid, flipped)
            if rc == brain_lock.EXIT_CONFLICT:  # a neighbouring row changed upstream between the sync and the push
                if not last:
                    return RETRY
                held = held_behind(brain, base, files)
                return say(rc, 'claim of wave %s conflicted with the upstream twice: nothing stays flipped, nothing is pushed; '
                               're-run the same --claim command (same --plan), the prompt is still the right one%s' % (wid, held))
            return say(rc, 'claim of wave %s refused (exit %d): nothing stays flipped; if the plan changed, run `status-digest '
                           '--brain %s --prompt %s:a` for the fresh prompt' % (wid, rc, tilde(brain), wid))
        if rc:
            return say(rc, 'claim of wave %s committed but not pushed (offline?): run the same --claim again to push it' % wid)
        own = subprocess.run(['git', '-C', brain, 'log', '--format=%H', '--grep=claim-id: ' + nonce, head + '..HEAD'],
                             capture_output=True, text=True, env=GENV).stdout.strip()
        msg = 'claim ok' if own else 'already claimed'  # no commit of ours: the claim was already in the branch, or dropped as already upstream
        if not pushed:
            remote = subprocess.run(['git', '-C', brain, 'remote'], capture_output=True, text=True, env=GENV).stdout.split()
            branch = subprocess.run(['git', '-C', brain, 'branch', '--show-current'], capture_output=True, text=True, env=GENV).stdout.strip()
            if remote and branch:
                name = 'origin' if 'origin' in remote else remote[0] if len(remote) == 1 else '<remote>'
                print('session-plan: other clones cannot see this claim: git -C %s push -u %s %s' % (shlex.quote(brain), name, branch),
                      file=sys.stderr)
            elif remote:
                print('session-plan: other clones cannot see this claim, HEAD is detached: check out the brain\'s branch and run the same '
                      '--claim again', file=sys.stderr)
        return say(0, '%s: wave %s · %s%s' % (msg, wid, session, '' if pushed else ' (no upstream: committed locally, nothing pushed)'))

    def go():
        rc = cycle(False)
        return cycle(True) if rc is RETRY else rc
    return locked(brain, 'claiming', go)


# ---------------------------------------------------------------- planner: publish and standing prompt
EXIT_PUBLISH = 7  # --publish: a changed or removed wave is not ☐ at HEAD (refused before any edit)
CHANGES = 'plan-changes.md'
HOTFIX_LOG = 'hotfixes.md'  # at the brain's docs root; written only by hotfix-log, never by --publish
CHANGES_HEAD = ('# Plan changes\n\nOne row per `session-plan --publish` (the planner appends it): time · planner · waves '
                '(+ added, ~ changed, - removed) · message.\n\n| Time | Planner | Waves | Message |\n|---|---|---|---|\n')
PLAN_FILES = ('task.md', 'execute.md') + DETAILED + TIMEFRAMES
LAUNCH = 'LAUNCH: /model fable · /effort max'
PLANNER_PROMPT_LEGACY = """SESSION: {name} · cwd {cwd} · waits —
BRAIN: {brain}
The planner of {name}'s project: ONE planner keeps planning while the devs execute. It owns no wave, has no environment and is not a dev: it works only in this folder, with clean clones and its own clone of the brain. It may add waves and re-plan ☐ waves nobody has claimed; a 🔄 or ✅ wave is untouchable. It publishes with one atomic push.
0. SESSION line: `pwd` is not {cwd} (or inside it) → ⛔ STOP and report.
1. WORKSPACE: `session-workspace --brain {main}{mod} --session {name} --refresh` (no plugin: `python3 <skill_dir>/templates/session_workspace.py …`): clean clones and the brain clone at {brain}.
2. STATUS: `status-digest --brain {brain}{mod} --mrs`; read its answer, never the task docs. A STALE line is said, never investigated in silence.
3. ASK the owner what to plan, unless they already said.
4. PLAN with the skill's roles: the main session orchestrates; researchers and executors do the reading and the writing. Rules: add waves and re-plan only ☐ waves nobody claimed; a change that affects a 🔄 or ✅ wave becomes a NEW follow-up wave; new ids continue the sequence; assign each new wave to a session by continuity (the wave it builds on) and by load (the sessions' sums of Duration balanced), never by repo or type of work.
5. CHECK → STAMP → AUDIT → SEAL: `session-plan --brain {brain}{mod} --check` clean → `--stamp` → the plan auditor (its report is qa/plan-audit.md) → `plan-audit --brain {brain}{mod} --seal`.
6. PUBLISH: `session-plan --brain {brain}{mod} --publish -m "<what changed>" -- <PATHS>` (one atomic push; it appends a row to plan-changes.md). PATHS = EVERY file you changed or created under the brain folder, relative to it, including `qa/plan-audit.md` (the seal) and the ones the plan auditor or the researchers wrote: a changed or untracked file left out refuses the publish; so does an audit that is not sealed and current. Exit 0 → done · 3 conflict or 4 a wave was claimed meanwhile → the one line it prints gives the recovery (save the diff, `brain-lock sync --discard -- <paths>`, re-apply every hunk except the named waves, then step 5 again) · 7 a wave you touched is not ☐: stop touching it, make a follow-up wave.
7. CLOSE: the courier delivers the plan changes (`adcm-toolkits:courier`); paste its links once, at the end.
8. HANDOFF: write it, end with `HANDOFF: <path>` and the owner runs /clear. The courier's links stay last, below it. Every end without a courier (a ⛔ stop, nothing published) has as its very LAST line the link to the prompts page, as `courier-preflight {main} --block-only --account auto --only {page}` prints it; it prints no link → `Prompts page: not published yet`."""

PLANNER_PROMPT = """SESSION: {name} · cwd {cwd} · waits —
BRAIN: {brain}
The planner of {name}'s project: the main session, at the project root, ONE planner keeps planning while the devs execute. It owns no wave, has no environment and is not a dev: it reads the project from here (the shared brain at {main}, the devs' folders, the original clones) and edits and publishes the plan only from its own clone of the brain at {brain}. It may add waves and re-plan ☐ waves nobody has claimed; a 🔄 or ✅ wave is untouchable. It publishes with one atomic push.
0. SESSION line: `pwd` is not {cwd}, the project root (or inside it) → ⛔ STOP and report.
1. WORKSPACE: `session-workspace --brain {main}{mod} --session {name} --refresh` (no plugin: `python3 <skill_dir>/templates/session_workspace.py …`): it fast-forwards the original clones under the project root that are clean and on their default branch (any other one is left as it is, with its reason) and syncs the brain clone at {brain}.
2. STATUS: `status-digest --brain {main}{mod} --mrs` (the shared brain: the devs' handoffs land there; one PHASE line per dev); read its answer, never the task docs. A STALE line is said, never investigated in silence.
3. ASK the owner what to plan, unless they already said.
4. PLAN with the skill's roles: the main session orchestrates; researchers and executors do the reading and the writing. Rules: add waves and re-plan only ☐ waves nobody claimed; a change that affects a 🔄 or ✅ wave becomes a NEW follow-up wave; new ids continue the sequence; assign each new wave to a session by continuity (the wave it builds on) and by load (the sessions' sums of Duration balanced), never by repo or type of work.
5. CHECK → STAMP → AUDIT → SEAL: `session-plan --brain {brain}{mod} --check` clean → `--stamp` → the plan auditor (its report is qa/plan-audit.md) → `plan-audit --brain {brain}{mod} --seal`.
6. PUBLISH: `session-plan --brain {brain}{mod} --publish -m "<what changed>" -- <PATHS>` (one atomic push; it appends a row to plan-changes.md). PATHS = EVERY file you changed or created under the brain folder, relative to it, including `qa/plan-audit.md` (the seal) and the ones the plan auditor or the researchers wrote: a changed or untracked file left out refuses the publish; so does an audit that is not sealed and current. Exit 0 → done · 3 conflict or 4 a wave was claimed meanwhile → the one line it prints gives the recovery (save the diff, `brain-lock sync --discard -- <paths>`, re-apply every hunk except the named waves, then step 5 again) · 7 a wave you touched is not ☐: stop touching it, make a follow-up wave.
7. CLOSE: the courier delivers the plan changes (`adcm-toolkits:courier`); paste its links once, at the end.
8. HANDOFF: write it, end with `HANDOFF: <path>` and the owner runs /clear. The courier's links stay last, below it. Every end without a courier (a ⛔ stop, nothing published) has as its very LAST line the link to the prompts page, as `courier-preflight {main} --block-only --account auto --only {page}` prints it; it prints no link → `Prompts page: not published yet`."""


def planner_prompt(plan, brain, module=None):
    pl = plan['planner']
    tmpl = PLANNER_PROMPT if pl.get('folder') else PLANNER_PROMPT_LEGACY  # `folder` is the session model's key
    return LAUNCH + '\n\n```text\n' + tmpl.format(name=pl['name'], cwd=pl['cwd'], folder=pl.get('folder'), brain=pl['brain'],
                                                  main=tilde(brain), mod=' --module ' + shlex.quote(module) if module else '',
                                                  page=shlex.quote(os.path.normpath(os.path.join(module or '', 'prompts.html')))) + '\n```'


def prompts_naming(exec_text, plan, needles):
    """Waves (map order) whose pending fences in execute.md section 7 contain one of `needles` (paths)."""
    lines = (exec_text or '').split('\n')
    start = s7_start(lines)
    if start is None:
        return []
    wave = {w['id']: w for w in plan['waves']}
    hit = {wid for o, c, wid in pending_fences(lines, start, wave)[0] if any(n in ln for ln in lines[o + 1:c] for n in needles)}
    return [w['id'] for w in plan['waves'] if w['id'] in hit]


def row_lines(text):
    """{wave: raw line} of the wave-map rows of a document."""
    raw, out = (text or '').split('\n'), {}
    for ix, body, n, _ in wave_tables(text or ''):
        for c, line in body:
            r = sd.wave_row(c, ix, n)
            if r:
                out.setdefault(r['id'], raw[line - 1])
    return out


def without_closed_runs(exec_text, plan):
    """execute.md with the run of stamp-managed lines `--stamp` rewrites (the contiguous `stamped()` lines right after the first body
    line) taken out of every CLOSED prompt fence of section 7: a close without a later --stamp leaves that run there and --stamp then
    removes it, the one change forgiven; a pending fence is never touched."""
    lines = (exec_text or '').split('\n')
    start = s7_start(lines)
    if start is None:
        return exec_text or ''
    wave = {w['id']: w for w in plan['waves']}
    spans = pending_fences(lines, start, wave, closed=True)[0]
    for o, c, _ in sorted(spans, reverse=True):
        k = o + 2
        while k < c and stamped(lines[k]):
            k += 1
        del lines[o + 2:k]
    return '\n'.join(lines)


def wave_facts(brain, module, root):
    """{wave: {status, session, sig, clean}} of a brain folder; sig = what a re-plan of the wave changes: its two wave-map rows,
    its prompt fp, and the plan-audit fingerprints of its detailed-plan and execute.md blocks; clean = the same tuple computed on
    the text whose closed fences lost their stamp run (what `--stamp` leaves of a closed wave). Compare with `differs`."""
    plan, _ = build(brain, module, root)
    base = module_dir(brain, module)
    task, exe = read(os.path.join(base, 'task.md')), read(os.path.join(base, 'execute.md'))
    rows_t, rows_e, fps = row_lines(task), row_lines(exe), wave_fps(exe, plan)
    fp_ad = plan_audit.fingerprints(base)[0] if plan_audit else {}
    fp_clean = fp_ad
    if plan_audit:
        bare = without_closed_runs(exe, plan)
        fp_clean = {w: (d, plan_audit.digest(plan_audit.wave_blocks(bare, w))) for w, (d, _) in fp_ad.items()}
    started = plan_audit.started_waves(base) if plan_audit else set()
    sig = lambda ad, w: (rows_t.get(w), rows_e.get(w), fps.get(w), ad.get(w))
    return {w['id']: {'status': w['status'], 'session': w['session'], 'started': w['id'] in started,
                      'sig': sig(fp_ad, w['id']), 'clean': sig(fp_clean, w['id'])}
            for w in plan['waves']}


def differs(old, new):
    """Whether wave facts `new` (the working or synced tree) changed the wave against `old` (a git ref): the only forgiven change is
    `--stamp` removing the whole stamp run of a closed wave, so `new` may equal `old` with its closed runs removed."""
    return new['sig'] != old['sig'] and new['sig'] != old['clean']


def taken_label(*facts):
    """Why a wave can no longer be changed: its status when it is not ☐, a handoff on file (started under an old prompt), else None."""
    for f in facts:
        if f and f['status'] != '☐':
            return f['status']
    if any(f and f['started'] for f in facts):
        return '☐ with a handoff on file, started under an old prompt'
    return None


def ref_facts(brain, module, root, ref):
    """wave_facts of the plan files as they are at git ref `ref` (a copy in a temp folder)."""
    import tempfile
    top = subprocess.run(['git', '-C', brain, 'rev-parse', '--show-toplevel'], capture_output=True, text=True, env=GENV).stdout.strip()
    rel = os.path.relpath(os.path.realpath(brain), os.path.realpath(top))
    mod = (module or '').strip('/')
    with tempfile.TemporaryDirectory(prefix='session-plan-ref-') as tmp:
        dest = os.path.join(tmp, os.path.basename(brain) or 'brain')
        os.makedirs(os.path.join(dest, mod) if mod else dest)
        for name in PLAN_FILES:
            path = '/'.join(x for x in (rel if rel != '.' else '', mod, name) if x)
            p = subprocess.run(['git', '-C', brain, 'show', '%s:%s' % (ref, path)], capture_output=True, env=GENV)
            if p.returncode == 0:
                with open(os.path.join(dest, mod, name), 'wb') as fh:
                    fh.write(p.stdout)
        hdir = '/'.join(x for x in (rel if rel != '.' else '', mod, 'handoffs') if x)  # the handoffs say which waves were started
        for path in subprocess.run(['git', '-C', brain, 'ls-tree', '-r', '--name-only', '--full-tree', ref, '--', hdir],
                                   capture_output=True, text=True, env=GENV).stdout.split('\n'):
            p = subprocess.run(['git', '-C', brain, 'show', '%s:%s' % (ref, path)], capture_output=True, env=GENV) if path else None
            if p is not None and p.returncode == 0:
                target = os.path.join(dest, mod, 'handoffs', os.path.basename(path))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, 'wb') as fh:
                    fh.write(p.stdout)
        return wave_facts(dest, module, root)


def publish_verify_command(brain, module, root, touched):
    """The re-check run by brain_lock on the synced tree: no error in the plan and every touched wave still ☐ upstream."""
    top = subprocess.run(['git', '-C', brain, 'rev-parse', '--show-toplevel'], capture_output=True, text=True, env=GENV).stdout.strip()
    rel = os.path.relpath(os.path.realpath(brain), os.path.realpath(top)) if top else '.'
    where = '"$ADCM_BRAIN_SYNCED_TREE"' + ('' if rel == '.' else '/' + shlex.quote(rel))
    args = ['--module', module] if module else []
    args += ['--verify-publish', ','.join(touched), '--root', os.path.expanduser(root)]
    return ' '.join([shlex.quote(sys.executable), shlex.quote(os.path.abspath(__file__)), '--brain', where] + [shlex.quote(a) for a in args])


def claimed_upstream(brain, module, root, touched, ref, facts=None):
    """[(wave, status or handoff label, owner)] of the touched waves that are no longer ☐, or have a handoff, at `ref`."""
    facts = facts or ref_facts(brain, module, root, ref)
    return [(w, taken_label(facts[w]), facts[w]['session']) for w in touched if w in facts and taken_label(facts[w])]


def delta(old, new, upf=None):
    """The waves changed or removed from facts `old` to facts `new` (map order), less those `new` leaves as they are in `upf`."""
    same = lambda w: upf and w in new and w in upf and not differs(upf[w], new[w])
    return [w for w in new if w in old and differs(old[w], new[w]) and not same(w)] + [w for w in old if w not in new]


def merge_base(brain, ref):
    p = subprocess.run(['git', '-C', brain, 'merge-base', 'HEAD', ref], capture_output=True, text=True, env=brain_lock.GIT_ENV)
    return p.stdout.strip() if p.returncode == 0 else None


def run_verify_publish(brain, module, root, touched):
    """In the synced tree: every wave it changes or removes against the upstream (all the unpushed commits, not only this
    call's) must be ☐ with no handoff there; `touched` is checked only without an upstream."""
    plan, _ = build(brain, module, root)
    for e in plan['errors']:
        print('session-plan: error: ' + e, file=sys.stderr)
    if plan['errors']:
        return 1
    up = os.environ.get(brain_lock.ENV_UPSTREAM) if brain_lock else None
    facts = None if up else wave_facts(brain, module, root)
    if up:
        upf = ref_facts(brain, module, root, up)
        hit = claimed_upstream(brain, module, root, delta(upf, wave_facts(brain, module, root)), up, upf)
    else:
        hit = [(w, taken_label(facts[w]), facts[w]['session']) for w in touched if w in facts and taken_label(facts[w])]
    for w, st, owner in hit:
        print('session-plan: wave %s was claimed or closed upstream (%s, %s)' % (w, st, owner or 'no session'), file=sys.stderr)
    return 1 if hit else 0


def from_earlier(waves, earlier, fork, up, brain):
    """The refusal tail for `waves` that an earlier unpushed commit (fork..HEAD) changed: a recovery with no history rewrite."""
    hit = [w for w in waves if w in earlier]
    if not hit:
        return ''
    span = subprocess.run(['git', '-C', brain, 'rev-list', '--reverse', '--abbrev-commit', '%s..HEAD' % fork], capture_output=True,
                          text=True, env=brain_lock.GIT_ENV).stdout.split()
    ws = ', '.join(hit)
    return ('; %s %s %s changed in the earlier unpushed commit%s %s, which stay%s in place: restore %s to its upstream text (`git -C %s '
            'show %s:<file>`) in a new edit, then --check → --stamp → the plan auditor → plan-audit --seal → --publish'
            % ('wave' if len(hit) == 1 else 'waves', ws, 'was' if len(hit) == 1 else 'were', '' if len(span) == 1 else 's',
               ', '.join(span), 's' if len(span) == 1 else '', ws, tilde(brain), up[2]))


def add_row(path, row):
    """Append `row` to plan-changes.md (header first when the file is missing); returns whether the file was created."""
    new = not os.path.isfile(path)
    text = CHANGES_HEAD if new else read(path)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(text + ('' if text.endswith('\n') else '\n') + row + '\n')
    return new


def drop_row(path, row, created):
    """The inverse edit of add_row, on the CURRENT content: the row goes, the rest of the file stays; a file add_row created
    that holds nothing else goes too."""
    text = read(path)
    if text is None:
        return
    lines = text.split('\n')
    if row in lines:
        del lines[len(lines) - 1 - lines[::-1].index(row)]
    new = '\n'.join(lines)
    if created and new == CHANGES_HEAD:
        os.remove(path)
    else:
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(new)


def run_publish(brain, module, root_override, msg, msg_file, paths):
    def say(code, line):
        print('session-plan: ' + line, file=sys.stderr if code else sys.stdout)
        return code
    if brain_lock is None:
        return say(1, 'brain_lock.py not found next to this script: renovate the brain')
    if (msg is None) == (msg_file is None) or not paths:
        return say(64, 'usage: --publish (-m MSG | -F FILE) -- PATHS')
    text = msg if msg is not None else read(msg_file)
    if not (text or '').strip():
        return say(64, 'the commit message is empty or %s is unreadable' % msg_file)
    if any(os.path.basename(os.path.normpath(p)) == HOTFIX_LOG for p in paths):
        return say(1, 'refusing to publish: %s is written only by hotfix-log: take it out of PATHS' % HOTFIX_LOG)

    def go():
        plan, _ = build(brain, module, root_override)
        pl = plan['planner']
        if not pl or os.path.realpath(brain) != os.path.realpath(os.path.expanduser(pl['brain'])):
            return say(EXIT_REFUSED, 'only the planner publishes, from its own clone of the brain%s: open the planner session '
                       'and run it there' % (' (%s)' % pl['brain'] if pl else ', and this brain declares no planner'))
        bad = plan['errors'] or [w for w in plan['warnings'] if w.startswith(('PLAN line out of date', NOCLAIM))]
        if bad:
            for e in bad:
                print('session-plan: ' + e, file=sys.stderr)
            return say(1, 'refusing to publish: --check has errors, a stale PLAN line or prompts without a CLAIM step (run --check, then --stamp)')
        clone = sorted({x for p in (pl['brain'], pl['brain_repo']) if p for x in (p, os.path.expanduser(p), os.path.realpath(os.path.expanduser(p)))})
        own = prompts_naming(read(os.path.join(module_dir(brain, module), 'execute.md')), plan, clone)
        if own:
            return say(1, "refusing to publish: the pending prompt of wave %s names the planner clone (%s): new prompts carry the devs' brain "
                       "path (the one `BRAIN:` of the other prompts), never this clone's; fix the path, then --stamp, re-seal and publish"
                       % (', '.join(own), pl['brain']))
        root = os.path.expanduser(plan['root'])
        head, work = ref_facts(brain, module, root, 'HEAD'), wave_facts(brain, module, root)
        added = [w for w in work if w not in head]
        changed = [w for w in work if w in head and differs(head[w], work[w])]
        removed = [w for w in head if w not in work]
        up = brain_lock.upstream(brain)
        fork = merge_base(brain, up[2]) if up else None  # an earlier unpushed commit is pushed too: its waves are checked as well
        forked = ref_facts(brain, module, root, fork) if fork and fork != brain_lock.rev(brain, 'HEAD') else head
        upf = ref_facts(brain, module, root, up[2]) if up else {}
        earlier = delta(forked, head) if forked is not head else []
        taken = [(w, taken_label(forked[w], work.get(w)), forked[w]['session']) for w in delta(forked, work, upf)
                 if taken_label(forked[w], work.get(w))]  # a wave left as it is upstream is not pushed: never refused
        if taken:
            return say(EXIT_PUBLISH, 'refused: %s — only ☐ waves can be changed or removed; make a NEW follow-up wave instead%s'
                       % (', '.join('wave %s is %s (%s)' % t for t in taken), from_earlier([t[0] for t in taken], earlier, fork, up, brain)))
        base = module_dir(brain, module)
        chg = os.path.join(base, CHANGES)
        top, folder, named = brain_lock.repo_paths(brain, paths)
        dirty = brain_lock.dirty_paths(brain)
        if not any(p == n or p.startswith(n.rstrip('/') + '/') for p in dirty for n in named) and not brain_lock.unpushed(top):
            return say(0, 'nothing to publish: none of the PATHS has a change and nothing is waiting to be pushed')
        if plan_audit is None:
            return say(1, 'plan_audit.py not found next to this script: renovate the brain')
        fps, ids = plan_audit.fingerprints(base)
        sealed, why = plan_audit.do_check(base, None, fps, ids)[:2]
        if sealed != 'ok':
            return say(1, 'refusing to publish: plan-audit is not sealed and current for this tree (%s): run the plan auditor, then '
                       '`plan-audit --brain %s --seal`, and list qa/plan-audit.md in PATHS' % ('; '.join(why), tilde(brain)))
        scope = '' if folder == '.' else folder.rstrip('/') + '/'
        left = sorted(p[len(scope):] for p in brain_lock.dirty_paths(brain) if p.startswith(scope) and p[len(scope):] not in (CHANGES, HOTFIX_LOG)
                      and not any(p == n or p.startswith(n.rstrip('/') + '/') for n in named))
        if left:
            return say(1, 'refusing to publish: changed or untracked files under the docs dir are not in PATHS: %s: PATHS must hold every '
                       'file you changed or created (plan-audit writes qa/plan-audit.md, the seal); add them or discard them'
                       % ', '.join(left))
        final = lambda w: bool(up) and w in work and w in upf and not differs(upf[w], work[w])  # as upstream has it: nothing to report
        summary = ' '.join(['+' + w for w in added if not final(w)] + ['~' + w for w in changed if not final(w)]
                           + ['-' + w for w in removed if not up or w in upf]) or '—'
        first = text.strip().split('\n')[0].replace('|', '/')
        row = '| %s | %s | %s | %s |' % (datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                                         pl['name'], summary, first)
        log = summary != '—'  # a publish that adds, changes or removes no wave leaves no row
        created = add_row(chg, row) if log else False
        files = list(dict.fromkeys(list(paths) + ([os.path.relpath(chg, brain)] if log else [])))
        touched = changed + removed
        before = brain_lock.rev(brain, 'HEAD')
        margs = ['-m', text] if msg is not None else ['-F', msg_file]
        rc = brain_lock.do_commit(brain, margs, True, files, verify=publish_verify_command(brain, module, plan['root'], touched))
        if rc and brain_lock.rev(brain, 'HEAD') != before:
            return say(rc, 'publish committed but not pushed (offline?): run `brain-lock --brain %s sync` to push it' % tilde(brain))
        if rc:
            if log:
                drop_row(chg, row, created)
            if rc in (3, 4):
                why, hit = 'a conflict with the upstream (files above)', []
                if rc == 4:
                    upf = ref_facts(brain, module, root, up[2]) if up else {}
                    hit = claimed_upstream(brain, module, root, delta(forked, wave_facts(brain, module, root), upf), up[2], upf) if up else []
                    why = ', '.join('wave %s was claimed or closed upstream (%s, %s)' % (w, st, o or 'no session') for w, st, o in hit) \
                        or 'the plan changed upstream'
                older = [w for w, _, _ in hit if w in earlier]
                redo = '' if hit and len(older) == len(hit) else (
                    ': save the diff, `brain-lock --brain %s sync --discard -- %s`, re-apply every hunk except the named waves, then '
                    '--check → --stamp → the plan auditor → plan-audit --seal → --publish' % (tilde(brain), ' '.join(files)))
                return say(rc, 'publish refused (exit %d: %s), plan-changes row removed, your edits intact%s%s'
                           % (rc, why, redo, from_earlier(older, earlier, fork, up, brain)))
            return say(rc, 'publish failed (exit %d): nothing pushed, plan-changes row removed' % rc)
        return say(0, 'published %s · %s' % (summary if log else 'files only', pl['name']))
    return locked(brain, 'publishing', go)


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
    mode.add_argument('--claim', metavar='WAVE')
    mode.add_argument('--publish', action='store_true')
    mode.add_argument('--planner-prompt', action='store_true')
    mode.add_argument('--verify-publish', metavar='WAVES', help=argparse.SUPPRESS)
    ap.add_argument('-m', dest='message')
    ap.add_argument('-F', dest='message_file')
    ap.add_argument('paths', nargs='*')
    ap.add_argument('--plan', metavar='FP')
    ap.add_argument('--session')
    ap.add_argument('--verify-claim', action='store_true', help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.module and '..' in re.split(r'[\\/]+', args.module):
        ap.error('--module must not contain ".."')
    brain = os.path.abspath(os.path.expanduser(args.brain))
    if not os.path.isdir(brain):
        ap.error('brain dir not found: %s' % brain)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if args.paths and not args.publish:
        ap.error('unexpected arguments: ' + ' '.join(args.paths))
    if args.publish:
        return run_publish(brain, args.module, args.root, args.message, args.message_file, args.paths)
    if args.verify_publish is not None:
        return run_verify_publish(brain, args.module, args.root or '', [w for w in args.verify_publish.split(',') if w])
    if args.claim:
        return run_claim(brain, args.module, args.root, args.claim, args.plan, args.session, args.verify_claim)
    if args.stamp:
        return run_stamp(brain, args.module, args.root)
    if args.add_columns:
        return run_add_columns(brain, args.module)
    plan, _ = build(brain, args.module, args.root)
    if args.planner_prompt:
        if not plan['planner'] or plan['errors']:
            print('session-plan: %s' % ('the plan has errors (run --check)' if plan['errors'] else 'no planner declared in the Sessions table (Workspace planner)'),
                  file=sys.stderr)
            return 1
        print(planner_prompt(plan, brain, args.module))
        return 0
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
