#!/usr/bin/env python3
"""Regenerate prompts.html (shell v7, data-driven) from execute.md §7 and the session plan.

Why this exists: a hand-built prompts.html carries each wave's status in several places that get
edited separately and drift apart. Here the page is materialised WHOLE from `prompts-html.tmpl`
(next to this script) on every run, and everything wave-specific lives in ONE JSON blob that the
template's inline renderer draws. If this page and execute.md ever disagree, execute.md wins: rerun.

Template contract (`prompts-html.tmpl`): the marker `<!-- prompts-html shell v7 -->` right before
`<style>`; `<html lang="{{LANG}}">`; `{{PROJECT_NAME}}` (HTML-escaped); sections `intro`, `timeline`,
`picker`; and `<script type="application/json" id="prompts-data">{{DATA_JSON}}</script>`. The three
placeholders are substituted in ONE pass (a prompt that mentions one is never rescanned). A leading
doc comment of the template (one that is not the shell marker) is dropped from the page.

Data (one object, key order fixed, `& < >` written as \\u0026 \\u003c \\u003e like design-board.py):
  {"v":7,"lang":..,"project":..,"plan":<session-plan --json>,"planner":{"name","launch","prompt"}(only with a planner),"hotfix":{"name","launch","prompt"}(only with a hotfix row),"lines":[str,...],
   "waves":[{"id","title","status"(glyph),"gate":bool,"session","open":"a".."e"|null,
             "phases":[{"p":"a".."e"|null,"title","status"(text),"launch":str|null,"cd":str,
                        "collapsed":bool,"deliveries":[{"heading":str|null,"t":[int,...]}]}]}]}
A delivery's prompt text is `"\\n".join(lines[i] for i in t)`: `lines` is ONE table of the unique lines of every
prompt on the page (the phase prompts of 88 waves share most of their boilerplate), so the page carries each
line once and the browser joins them back; the copied text is byte-identical to the §7 fence body.
A wave allow-listed but with NO block in §7 is carried as a card the page renders as "no prompt yet, needs
planning": `"missing":true` and `phases: []` (the key exists only on such waves); the ids go to stderr as a
warning and the exit code stays 0. A brain with no `## 7.` header at all still aborts.
`open` is the first phase that is not done (null for legacy waves, which carry one phase `p: null`).
`cd` is the wave's cwd from the session plan. `--closed summary` (default) leaves `deliveries: []`
on done phases that have a prompt; `--closed full` keeps every prompt.

Session plan: the sibling `session_plan.py --brain <dir> --json` runs by subprocess (like plan_audit.py);
`--session-json FILE` reads that JSON from a file instead (test flag). A missing sibling exits 1
("renovate the brain"); a plan with `errors` exits 1 `session-plan gate:` and nothing is written.

Planner: when the plan's `planner` key is set, `session_plan.py --planner-prompt` (sibling) feeds `data.planner` = {name, launch, prompt}: the
shell draws the Planner section from it (LAUNCH in its own element, the fence body alone in the copyable block, the page's own copy button, a nav
pill). No key when the plan has none, or when the prompt cannot be had (a warning on stderr). `--check` names a missing, different or removed
Planner block.

Hotfix lane (0.30.0): when the plan's `hotfix` key is set (a `Workspace hotfix` row), `data.hotfix` = {name, launch, prompt} is rendered here from
`hotfix-prompt.tmpl` (next to this script: LAUNCH line, then one text fence; placeholders SESSION, CWD, BRAIN, MODULE, REPOS) and the page gains ONE
section `#hotfix` (inside <main>, after the wave sections: a static skeleton that a small inline script fills in from the blob) and a static nav
pill, so the shell and its marker stay as they are. No `hotfix` key (or null) or a missing template (a warning on stderr) = no key, no markup: the page is the one of 0.29.0.
`--check` names a missing, different or removed Hotfix block.

Old pages: v1-v6 pages (cards, the v5 blob or the v6 static Planner section) are rebuilt whole and report `shell: rebuilt vA→v7`. A v5-v7 page
has no cards and is accepted. Project name precedence: --project > `project` in the old JSON > the old
<title> > the brain's container directory name. Titles for headers with no title of their own:
prompts-titles.json, then the old JSON blob's titles / old cards' <h2>, then the wave id.
`--check` compares bytes and lists the waves whose JSON object changed.

§7 header convention (see `templates/execute.md.tmpl`):
  `### Ola <ID> [— <title>] [— <status glyph + text>]`   (Spanish)
  `### Wave <ID> [— <title>] [— <status glyph + text>]`  (English)
`<ID>` is `[A-Z][A-Za-z0-9-]*` (`W2`, `WSEC-3`, `W2a`, `W2b` are four distinct waves). Status precedence
(one glyph per wave): the START of the status text, else ✅ > ⛔ > ⏸ > 🔄 > ☐.

Per-phase headers (protocol >= 0.22.0): `### <ID> · <phase> — <title> [—] <status glyph + text>` with phase
a-e (an optional `Wave `/`Ola ` before <ID>). A wave's status is the aggregate of its phases: ⛔ > ⏸ > 🔄
when any phase has it, ✅ when every phase is ✅. `LAUNCH:` lines between a phase heading and its fence
become the phase's `launch`.

Plan-audit gate: when execute.md says `> **Protocol:** adcm-toolkits X.Y.Z` with X.Y.Z >= 0.22.0, the
sibling plan_audit.py runs `--check` first. Exit 1 prints the reasons and exits 1 with nothing written;
exit 2 (stale only) prints a `plan-audit warning:` line and continues; a missing sibling blocks like exit 1;
an unexpected exit, timeout or unparsable output only warn.

Several deliveries per wave: every ```` ```text ```` fence between a wave header and the next `### ` is a
prompt; a fence under a `## Entrega …` / `## Delivery …` heading carries that heading. Collecting stops at
the next `## ` that is not an Entrega/Delivery heading.

Usage:
  python3 prompts-regen.py <comma-list-of-wave-ids> <out.html> --brain <dir>
      [--lang es|en] [--project "<name>"] [--titles <path>] [--closed summary|full]
      [--session-json FILE] [--init] [--check]

Exit codes: 0 ok/up to date · 1 --check stale (or <out> missing), a gate, or a usage error ·
2 prompts-html.tmpl (next to this script) is missing. `--init --check` never creates <out>.
"""
import argparse
import contextlib
import html
import io
import json
import pathlib
import re
import subprocess
import sys

GLYPH = re.compile(r'(✅|⛔|⏸|🔄|☐)')
DATA_RE = re.compile(r'<script type="application/json" id="prompts-data">(.*?)</script>', re.S)
MARKER = 'prompts-html'
HOTFIX_TMPL = 'hotfix-prompt.tmpl'
HERE = pathlib.Path(__file__).resolve().parent  # the template and the sibling scripts sit next to this one


def shell_version(text, name):
    """Version of the shell marker `<!-- NAME shell vN -->` in a page; a page without one is v1."""
    m = re.search(rf'<!-- {name} shell v(\d+) -->', text)
    return int(m.group(1)) if m else 1


def parse_s7(exec_text):
    """Parse execute.md §7 into a list of {id, title, status, bodies, line} dicts,
    one per `### Ola|Wave <ID> ...` header (`phase` None) or `### <ID> · <phase> — ...` header, in document order. `bodies` is the wave's
    list of {heading, text} prompts (see the module docstring): `heading` is the text of
    the `## Entrega|Delivery …` line a fence sits under, or None for a headingless fence."""
    lines = exec_text.split('\n')
    start = next((i for i, l in enumerate(lines) if re.match(r'^##\s*7\.', l)), None)
    if start is None:
        sys.exit('execute.md: no §7 header found (expected a line starting with "## 7.")')
    waves, i = [], start
    while i < len(lines):
        m = re.match(r'^### (?:(?:(?:Ola|Wave) )?([A-Z][A-Za-z0-9-]*) · ([a-e])|(?:Ola|Wave) ([A-Z][A-Za-z0-9-]*))\s*(.*)$',
                     lines[i])
        if not m:
            i += 1
            continue
        wid, phase, rest = m.group(1) or m.group(3), m.group(2), m.group(4).strip()
        rest = rest[2:].strip() if rest.startswith('— ') else rest
        # title = everything before the first " — <glyph>" (or " (<glyph>"); status = from the glyph on.
        cut = re.search(r'\s—\s(?=[✅⛔⏸🔄☐])|\s\((?=[✅⛔⏸🔄☐])' + (r'|\s(?=[✅⛔⏸🔄☐])' if phase else ''), rest)
        if GLYPH.match(rest):
            # the header starts straight into the status (`### Wave W2 — 🔄 IN PROGRESS (…)`): no title of its own.
            title, status = wid, rest
        elif cut is None:
            title, status = rest, '☐'
        elif cut.start() == 0:
            title, status = wid, rest
        else:
            title, status = rest[:cut.start()].strip(), rest[cut.end():].strip()
        # title in parens (`### Wave WX (title) — 🔄 …`) → drop the parens themselves.
        if title.startswith('(') and title.endswith(')'):
            title = title[1:-1]
        # the prompts: every fence up to the next `### ` (a header with NO prompt of its own must not
        # swallow the following header's fence), pairing each with the `## Entrega|Delivery …` heading
        # above it; any other `## ` (a later `## Notas`, the next section) ends the wave. The first prompt
        # fence may be bare (legacy), later ones must be ```text; every other fence (```bash, a bare one after
        # the first prompt, 4+ backticks) is skipped opener-to-closer, so its closing ``` never opens a prompt
        # and a `## ` / `### ` line inside it never ends the wave.
        bodies, heading, launch, j = [], None, None, i + 1
        while j < len(lines) and not lines[j].startswith('### '):
            line = lines[j]
            fence = re.match(r'^(`{3,})(.*)$', line)
            if line.startswith('LAUNCH:'):
                launch = line[len('LAUNCH:'):].strip()  # the line between a phase heading and its fence
            elif line.startswith('## '):
                if not re.match(r'^##\s+(?:Entrega|Delivery)\b', line):
                    break
                heading = line[2:].strip()
            elif fence and len(fence.group(1)) == 3 and (fence.group(2).strip() == 'text' or
                                                          (not bodies and not fence.group(2).strip())):
                k = j + 1
                while k < len(lines) and lines[k].strip() != '```':
                    k += 1
                text = '\n'.join(lines[j + 1:k])
                if text:
                    bodies.append({'heading': heading, 'text': text, 'launch': launch})
                    launch = None
                j = k
            elif fence:
                closer = re.compile(r'^`{%d,}\s*$' % len(fence.group(1)))
                j += 1
                while j < len(lines) and not closer.match(lines[j].strip()):
                    j += 1
            j += 1
        waves.append({'id': wid, 'phase': phase, 'title': title, 'status': status, 'bodies': bodies, 'line': i + 1})
        i = j
    return waves


def glyph(status):
    # The status's LEADING glyph wins (a 🔄 wave with "Phase 1 ✅" inside stays 🔄, like the wave map);
    # if the status doesn't start with a glyph, fall back to precedence ✅ > ⛔ > ⏸ > 🔄 over the full text.
    m = re.match(r'\s*(✅|⛔|⏸|🔄|☐)', status)
    if m:
        return m.group(1)
    for g in ('✅', '⛔', '⏸', '🔄'):
        if g in status:
            return g
    return '☐'


def short_status(status):
    """The badge text: a status longer than 160 chars is cut at its first parenthesis; backticks are dropped
    and the result is capped at 220 chars."""
    s = status.split('(')[0].strip() if len(status) > 160 else status
    s = s.replace('`', '')
    return s[:220]


def wave_map_glyph(brain, wid):
    """The leading status glyph of task.md's wave-map row for this wave: its first cell, else the cell
    after the id. None if task.md or the row or a glyph is missing."""
    try:
        t = (brain / 'task.md').read_text()
    except OSError:
        return None
    first = re.search(r'^\|\s*([^|]*?)\s*\|\s*\*\*' + re.escape(wid) + r'\*\*\s*\|', t, re.M)
    after = re.search(r'^\|\s*[^|]*\|\s*\*\*' + re.escape(wid) + r'\*\*\s*\|\s*(.*?)\s*\|', t, re.M)
    for cell in (first.group(1) if first else '', after.group(1).strip() if after else ''):
        g = GLYPH.match(cell)
        if g:
            return g.group(1)
    return None


def is_closed(brain, w):
    """True for a ✅ wave: its §7 header glyph, or — when the header carries no status of its own
    (the bare ☐ parse_s7 assigns) — the task.md wave-map glyph. An explicit status in the header wins."""
    if w['status'] != '☐':
        return glyph(w['status']) == '✅'
    return wave_map_glyph(brain, w['id']) == '✅'


def load_titles(path):
    """Optional {"<ID>": "<title>"} map for headers with no title of their own. Missing file → {}."""
    if path is None or not path.exists():
        return {}
    return json.loads(path.read_text(encoding='utf-8'))


def aggregate(glyphs):
    """One wave glyph out of its phases': ✅ only when all are, else the first of ⛔ ⏸ 🔄, else ☐."""
    if glyphs and all(g == '✅' for g in glyphs):
        return '✅'
    return next((g for g in ('⛔', '⏸', '🔄') if g in glyphs), '☐')


def old_data(html_text):
    """The `prompts-data` JSON blob of a v5 page, or None (v1-v4 page, no blob, unparsable)."""
    m = DATA_RE.search(html_text)
    if not m:
        return None
    try:
        d = json.loads(m.group(1))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def hand_titles(html_text):
    """Fallback titles from the page being replaced: the old JSON blob's wave titles and the <h2> of old
    cards, keyed by the UPPERCASED id (look it up with `wid.upper()`: card ids are lowercase, wave ids may
    carry a lowercase suffix like `W2a`). Last resort, used only for headers with no title of their own
    and no prompts-titles.json entry."""
    out = {}
    for m in re.finditer(r'<section class="card" id="([^"]+)">.*?<h2>(.*?)</h2>', html_text, re.S):
        out[m.group(1).upper()] = re.sub(r'<[^>]+>', '', m.group(2)).strip()
    for w in (old_data(html_text) or {}).get('waves') or []:
        if isinstance(w, dict) and w.get('id') and w.get('title'):
            out[str(w['id']).upper()] = str(w['title'])
    return out


def old_project(html_text):
    """The project name of the page being replaced: its JSON `project`, else its <title>."""
    d = old_data(html_text)
    if d and d.get('project'):
        return str(d['project'])
    m = re.search(r'<title>(.*?)</title>', html_text, re.S)
    if m:
        t = re.sub(r'^Prompts\s+', '', html.unescape(m.group(1)).strip())
        if t and '{{' not in t:
            return t
    return None


def phase_entry(brain, ph, closed, cwd, pack):
    """(shown status, JSON phase object) for one §7 entry. A header with no status of its own that the
    task.md wave map closed shows ✅; only a done phase that HAS a prompt collapses under `--closed summary`."""
    done = is_closed(brain, ph)
    shown = '✅' if done and ph['status'] == '☐' else ph['status']
    collapsed = closed == 'summary' and done and bool(ph['bodies'])
    return shown, {'p': ph['phase'], 'title': ph['title'], 'status': short_status(shown),
                   'launch': next((b['launch'] for b in ph['bodies'] if b.get('launch')), None),
                   'cd': cwd, 'collapsed': collapsed,
                   'deliveries': [] if collapsed else
                   [{'heading': b['heading'], 't': pack(b['text'])} for b in ph['bodies']]}


def gated_waves(brain):
    """Ids whose wave-map Gate cell (task.md, else execute.md) is not empty; the plan title has the gate marker
    stripped and phase headings never carry one. Empty when status_digest.py is not next to this script."""
    try:
        sys.path.insert(0, str(HERE))
        import status_digest as sd
        from session_plan import DASH
        for name in ('task.md', 'execute.md'):
            lines = sd.strip_comments((pathlib.Path(brain) / name).read_text(encoding='utf-8', errors='replace'))
            rows = sd.parse_waves(lines, sd.sections(lines))['rows']
            if rows:
                return {r['id'] for r in rows if r['gate'] and r['gate'].strip().lower() not in DASH}
    except (ImportError, OSError):
        pass
    return set()


def wave_map_ids(brain):
    """Ids of the task.md (else execute.md) wave map; empty when status_digest.py is not next to this script."""
    try:
        sys.path.insert(0, str(HERE))
        import status_digest as sd
        for name in ('task.md', 'execute.md'):
            lines = sd.strip_comments((pathlib.Path(brain) / name).read_text(encoding='utf-8', errors='replace'))
            rows = sd.parse_waves(lines, sd.sections(lines))['rows']
            if rows:
                return {r['id'] for r in rows}
    except (ImportError, OSError):
        pass
    return set()


def brain_project(brain):
    """The project name session_plan.py uses (the H1 of task.md / execute.md); the brain's parent folder name
    when session_plan.py is not next to this script or no H1 names it."""
    folder = brain.resolve().parent.name
    try:
        sys.path.insert(0, str(HERE))
        with contextlib.redirect_stdout(io.StringIO()):
            from session_plan import project_name
            name = project_name(str(brain), str(brain))
    except (ImportError, OSError, SystemExit):
        return folder
    return folder if name == (brain.resolve().name or 'Project') else name


def build(brain, allow, lang, titles_path, old_html, closed, plan, project):
    """The v7 data object for `allow` (in that order). `closed` is 'summary' (done phases carry no deliveries)
    or 'full'."""
    entries = parse_s7((brain / 'execute.md').read_text())
    waves = {w['id']: w for w in entries if not w['phase']}
    phased = {}
    for w in entries:
        if w['phase']:
            phased.setdefault(w['id'], []).append(w)
    hand = hand_titles(old_html or '')
    titled = {k: v for k, v in load_titles(titles_path).items() if v}
    for wid, tt in titled.items():
        if wid in waves:
            waves[wid]['title'] = tt
    for wid, w in waves.items():
        if w['title'] == wid and wid.upper() in hand:
            w['title'] = hand[wid.upper()]
    planned = {w['id']: w for w in plan.get('waves') or [] if isinstance(w, dict) and 'id' in w}
    known = set(planned) | wave_map_ids(brain)
    typos = [a for a in allow if a not in known and a not in waves and a not in phased]
    if typos:
        sys.exit(f'wave id not in the wave map nor in execute.md §7 (typo?): {",".join(typos)}. Nothing written.')
    # a wave of the wave map with no §7 heading, or a heading with no fenced prompt, is "no prompt yet"
    def promptless(a):
        heads = phased.get(a) or ([waves[a]] if a in waves else [])
        return not any(h['bodies'] for h in heads) and not (heads and all(is_closed(brain, h) for h in heads))
    missing = [a for a in allow if promptless(a)]
    if missing:
        print(f'warning: no prompt in §7 for {len(missing)} wave(s), rendered as "needs planning": '
              f'{",".join(missing)}', file=sys.stderr)

    absent = [x['id'] for x in plan.get('waves') or [] if isinstance(x, dict) and 'id' in x and x['id'] not in allow
              and not x.get('closed') and glyph(x.get('status') or '☐') != '✅']
    if absent:
        print(f'warning: {len(absent)} open wave(s) of the plan are not in the page wave list: '
              f'{",".join(absent)} (pass them in the wave ids so a re-plan does not ship a page without them)',
              file=sys.stderr)
    out, gated = [], gated_waves(brain)
    table, index = [], {}

    def pack(text):
        """The text as a list of indexes into the page-wide table of unique lines."""
        ids = []
        for line in text.split('\n'):
            if line not in index:
                index[line] = len(table)
                table.append(line)
            ids.append(index[line])
        return ids

    for a in allow:
        pw = planned.get(a, {})
        if a in missing:
            out.append({'id': a, 'title': titled.get(a) or pw.get('title') or hand.get(a.upper()) or a,
                        'status': glyph(pw.get('status') or '☐'), 'gate': a in gated,
                        'session': pw.get('session') or '', 'open': None, 'phases': [], 'missing': True})
            continue
        heads = phased.get(a) or [waves[a]]  # a legacy `### Wave <ID>` entry is one phase with `p: null`
        pe = [phase_entry(brain, ph, closed, pw.get('cwd') or '', pack) for ph in heads]
        shown = [s for s, _ in pe]
        # wave title: prompts-titles.json > non-empty plan title > the first heading's own title
        title = titled.get(a) or pw.get('title') or heads[0]['title']
        status = aggregate([glyph(s) for s in shown])
        if status == '☐' and glyph(pw.get('status') or '☐') == '🔄':
            status = '🔄'  # a claim flips only the wave map: the §7 heading still says pending
        out.append({'id': a, 'title': title, 'status': status,
                    'gate': a in gated or any('⚠' in x for x in [title] + [h['title'] for h in heads] + shown),
                    'session': pw.get('session') or '',
                    'open': next((e['p'] for s, e in pe if glyph(s) != '✅'), None),
                    'phases': [e for _, e in pe]})
    return {'v': 7, 'lang': lang, 'project': project, 'plan': plan, 'lines': table, 'waves': out}


def dump_data(data):
    """Compact JSON safe inside a <script> element (`& < >` escaped like design-board.py)."""
    s = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    return s.replace('&', '\\u0026').replace('<', '\\u003c').replace('>', '\\u003e')


def read_template(tmpl_path):
    """The template text without a leading doc comment (one that is not the shell marker)."""
    tmpl = tmpl_path.read_text(encoding='utf-8')
    lead = re.match(r'\A\s*<!--.*?-->\s*', tmpl, re.S)
    if lead and 'shell v' not in lead.group(0):
        tmpl = tmpl[lead.end():]
    if '{{DATA_JSON}}' not in tmpl:
        sys.exit(f'{tmpl_path}: no {{{{DATA_JSON}}}} placeholder (a pre-v5 template) — renovate the brain')
    return tmpl


def render(tmpl, data):
    """Materialise the whole page: the three placeholders in ONE pass, so substituted text is never rescanned."""
    vals = {'DATA_JSON': dump_data(data), 'PROJECT_NAME': html.escape(data['project']), 'LANG': data['lang']}
    return re.sub(r'\{\{(DATA_JSON|PROJECT_NAME|LANG)\}\}', lambda m: vals[m.group(1)], tmpl)


def planner_data(brain, plan, module=None):
    """{name, launch, prompt} for a plan with a planner (`session_plan.py --planner-prompt`: the LAUNCH line, a blank line, one
    text fence), else None. The shell draws it. A prompt that cannot be had warns on stderr and gives None."""
    if not isinstance(plan.get('planner'), dict):
        return None
    script = HERE / 'session_plan.py'
    out = ''
    if script.is_file():
        try:
            p = subprocess.run([sys.executable, '-B', str(script), '--brain', str(brain)] + (['--module', module] if module else []) + ['--planner-prompt'],
                               capture_output=True, text=True, timeout=60)
            out = p.stdout if p.returncode == 0 else ''
        except (OSError, subprocess.TimeoutExpired):
            out = ''
    m = re.match(r'(LAUNCH:[^\n]*)\n+```\w*\n(.*?)\n```\s*\Z', out, re.S)
    if not m:
        print('prompts-regen: planner prompt unavailable (session_plan.py --planner-prompt): Planner block skipped', file=sys.stderr)
        return None
    return {'name': str(plan['planner'].get('name', '')), 'launch': m.group(1)[len('LAUNCH:'):].strip(), 'prompt': m.group(2)}

def hotfix_values(root, plan, module=None):
    """The five placeholders of the hotfix template for a plan whose `hotfix` row has an id."""
    hf = plan['hotfix']
    name = str(hf['id'])
    return {'SESSION': name, 'CWD': f"{str(plan.get('root') or '').rstrip('/')}/{name}", 'BRAIN': tilde(pathlib.Path(root).resolve()),
            'MODULE': f' --module {module}' if module else '', 'REPOS': ', '.join(str(r) for r in hf.get('repos') or []) or 'all repos'}


def hotfix_data(root, plan, module=None):
    """{name, launch, prompt} of the hotfix lane for a plan with a `hotfix` row, rendered from `hotfix-prompt.tmpl` (same shape as the planner's),
    else None. A missing or malformed template warns on stderr and gives None."""
    hf = plan.get('hotfix')
    if not isinstance(hf, dict) or not hf.get('id'):
        return None
    vals = hotfix_values(root, plan, module)
    name = vals['SESSION']
    try:
        text = (HERE / HOTFIX_TMPL).read_text(encoding='utf-8')
    except OSError:
        text = ''
    m = re.match(r'(LAUNCH:[^\n]*)\n+```\w*\n(.*?)\n```\s*\Z', re.sub(r'\{\{(SESSION|CWD|BRAIN|MODULE|REPOS)\}\}', lambda k: vals[k.group(1)], text), re.S)
    if not m:
        print(f'prompts-regen: {HOTFIX_TMPL} unavailable next to the script: Hotfix block skipped', file=sys.stderr)
        return None
    return {'name': name, 'launch': m.group(1)[len('LAUNCH:'):].strip(), 'prompt': m.group(2)}


def tilde(path):
    """`path` with the home directory written as ~ (the prompts of the brain do the same)."""
    home, s = str(pathlib.Path.home()), str(path)
    return '~' + s[len(home):] if home not in ('', '/') and (s == home or s.startswith(home + '/')) else s


def hotfix_section(lang):
    """The static skeleton of the hotfix block plus the script that draws it from `data.hotfix` (the page's own copy button style)."""
    ui = {'es': {'h': 'Hotfix', 'standing': 'Prompt permanente', 'copy': 'Copiar', 'copyprompt': 'Copiar prompt', 'copied': 'Copiado ✓',
                 'manual': 'Selecciona y copia (Cmd+C)',
                 'note': 'Referencia y respaldo: la sesión del carril recibe este prompt sola al abrir su carpeta (hook SessionStart del plugin). '
                         'Pégalo solo si el hook no corrió, o ejecuta `hotfix-log --brain <brain> prompt`.'},
          'en': {'h': 'Hotfix', 'standing': 'Standing prompt', 'copy': 'Copy', 'copyprompt': 'Copy prompt', 'copied': 'Copied ✓',
                 'manual': 'Select and copy (Cmd+C)',
                 'note': 'Reference and fallback: the lane session receives this prompt by itself when its folder is opened (SessionStart hook of the plugin). '
                         'Paste it only if the hook did not run, or run `hotfix-log --brain <brain> prompt`.'}}[lang if lang in ('es', 'en') else 'es']
    script = (
        "document.addEventListener('DOMContentLoaded',()=>{const D=JSON.parse(document.getElementById('prompts-data').textContent),h=D.hotfix,S=" + dump_data(ui) + ";if(!h)return;\n"
        "const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};\n"
        "const copy=async(txt,b,l)=>{const done=m=>{b.textContent=m;b.classList.add('done');setTimeout(()=>{b.textContent=l;b.classList.remove('done')},2000)};\n"
        "try{await navigator.clipboard.writeText(txt);done(S.copied)}catch(e){const ta=el('textarea');ta.style.cssText='position:fixed;opacity:0;left:0;top:0';"
        "ta.value=txt;document.body.append(ta);ta.select();let ok=false;try{ok=document.execCommand('copy')}catch(_){}ta.remove();"
        "if(ok)done(S.copied);else{b.textContent=S.manual;setTimeout(()=>{b.textContent=l},3000)}}};\n"
        "const btn=(txt,l)=>{const b=el('button','copy',l);b.type='button';b.onclick=()=>copy(txt,b,l);return b};\n"
        "document.getElementById('hf-h').textContent=S.h+' · '+h.name;const body=document.getElementById('hf-body'),lc=el('div','launch'),\n"
        "dl=el('div','dl'),bar=el('div','pbar'),pre=el('pre'),code=el('code',null,h.prompt);\n"
        "lc.append(el('span','tid','LAUNCH'),el('code',null,h.launch),btn(h.launch,S.copy));pre.append(code);\n"
        "bar.append(el('span','h',S.standing),btn(h.prompt,S.copyprompt));dl.append(bar,pre);body.append(el('p','note-muted',S.note),lc,dl)})")
    return ('<section class="sec" id="hotfix" aria-labelledby="hf-h">\n  <div class="sec-h"><h2 id="hf-h"></h2></div>\n  <div id="hf-body"></div>\n</section>\n'
            f'<script id="hotfix-js">\n{script}\n</script>\n')


def add_hotfix(text, lang):
    """Insert the hotfix section after the last section of <main> (else before </body>) and its pill before the nav's spacer; a page with
    neither anchor (a bare stand-in template) is returned as it is."""
    sec = hotfix_section(lang)
    for anchor in ('</main>', '</body>'):
        if anchor in text:
            text = text.replace(anchor, sec + anchor, 1)
            break
    else:
        return text
    pill = '<a class="pill" id="nav-hotfix" href="#hotfix">Hotfix</a>\n  '
    return text.replace('<span class="grow">', pill + '<span class="grow">', 1) if '<span class="grow">' in text else text


def planner_diff(old, now, key='planner', label='Planner'):
    """Why the `key` block (Planner, Hotfix) differs between the old blob and the new data, else ''."""
    before, after = (old or {}).get(key), now.get(key)
    if before == after:
        return ''
    return label + ' block ' + ('missing' if not before else 'removed' if not after else 'differs')


def load_plan(brain, session_json, module=None):
    """The session plan (`session_plan.py --json`, or the --session-json file). Errors → exit 1, nothing written."""
    err = ''
    if session_json is not None:
        try:
            raw = session_json.read_text(encoding='utf-8')
        except OSError as exc:
            sys.exit(f'session-plan gate: cannot read {session_json}: {exc}')
    else:
        script = HERE / 'session_plan.py'
        if not script.is_file():
            sys.exit('session-plan gate: session_plan.py is missing next to prompts-regen.py — renovate the brain')
        try:
            p = subprocess.run([sys.executable, '-B', str(script), '--brain', str(brain)] + (['--module', module] if module else []) + ['--json'],
                               capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            sys.exit(f'session-plan gate: session_plan.py did not run ({type(exc).__name__}). Nothing written.')
        raw, err = p.stdout, p.stderr
    try:
        plan = json.loads(raw)
        if not isinstance(plan, dict):
            raise ValueError
    except ValueError:
        sys.exit(f'session-plan gate: unreadable session-plan output: {(err or raw).strip()[-200:]}. Nothing written.')
    errors = plan.get('errors') or []
    if errors:
        sys.exit('session-plan gate: ' + '; '.join(str(e) for e in errors) +
                 '. Nothing written. Fix the Sessions / Milestones tables and run session-plan --check.')
    for w in plan.get('warnings') or []:
        print(f'session-plan warning: {w}')
    return plan


def expand(data):
    """The wave objects of a blob with every delivery's `t` indexes joined back into `text` (a v5 blob already
    carries `text`), so a change in the shared line table never flags a wave whose prompts did not change."""
    lines = (data or {}).get('lines') or []
    out = {}
    for w in (data or {}).get('waves') or []:
        if not isinstance(w, dict):
            continue
        w = json.loads(json.dumps(w))
        for ph in w.get('phases') or []:
            for d in ph.get('deliveries') or []:
                if 't' in d:
                    d['text'] = '\n'.join(lines[i] for i in d.pop('t') if i < len(lines))
        out[w.get('id')] = w
    return out


def changed_waves(old, data, allow):
    """The ids in `allow` whose JSON object differs from the old page's (all of them for a page with no blob)."""
    before = expand(old)
    now = expand(data)
    return [a for a in allow if json.dumps(before.get(a), sort_keys=True) != json.dumps(now[a], sort_keys=True)]


def plan_audit_gate(brain, execute_text):
    """Protocol >= 0.22.0 only: run the sibling plan_audit.py --check. Exit 1 → message + sys.exit(1) (nothing
    written yet); exit 2 → a warning line; a missing sibling or an unexpected exit → a warning line."""
    m = re.search(r'>\s*\*\*Protocol:\*\*\s*adcm-toolkits\s+(\d+)\.(\d+)(?:\.(\d+))?', execute_text)
    if not m or tuple(int(x or 0) for x in m.groups()) < (0, 22, 0):
        return
    script = HERE / 'plan_audit.py'
    if not script.is_file():
        sys.exit('plan-audit gate: plan_audit.py is missing next to prompts-regen.py — renovate the brain')
    try:
        p = subprocess.run([sys.executable, '-B', str(script), '--brain', str(brain), '--check', '--json'],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f'plan-audit warning: the audit check did not run ({type(exc).__name__}); not checked')
        return
    try:
        info = json.loads(p.stdout)
    except ValueError:
        info = {'reasons': [(p.stderr or p.stdout).strip()[:200]]}
    why = '; '.join(info.get('reasons') or []) or 'no detail'
    if p.returncode == 1:
        sys.exit(f'plan-audit gate: {why}. Nothing written. Run the plan auditor (templates/plan-audit-brief.md), '
                 f'save its RETURN to {brain}/qa/plan-audit.md and `plan-audit --brain {brain} --seal`.')
    if p.returncode == 2:
        print(f'plan-audit warning: {why}; re-audit those waves and re-seal')
    elif p.returncode != 0:
        print(f'plan-audit warning: unexpected exit {p.returncode} ({why}); the audit was not checked')


def main():
    ap = argparse.ArgumentParser(
        description='Regenerate prompts.html (v7, data-driven) from execute.md §7 and the session plan.')
    ap.add_argument('wave_ids', help='comma-separated wave ids, in the order the page should list them (e.g. W1,W2,WSEC-3)')
    ap.add_argument('out', help='path to the prompts.html to rebuild (or to create first, with --init)')
    ap.add_argument('--brain', required=True, type=pathlib.Path,
                     help='directory holding execute.md (and optionally task.md, prompts-titles.json)')
    ap.add_argument('--module', metavar='REL', default=None,
                     help='a brain that holds its docs in a module folder: --brain is the docs root, execute.md is read from <brain>/REL '
                          'and REL is passed to session_plan.py (--json and --planner-prompt), as status-digest does')
    ap.add_argument('--lang', choices=['es', 'en'], default='es',
                     help='page language: <html lang> and the renderer\'s UI strings (default: es)')
    ap.add_argument('--project',
                     help='project name substituted for {{PROJECT_NAME}} (default: the old page\'s project, then '
                          'its <title>, then the project name of the brain as session-plan reads it, then the brain\'s parent directory name)')
    ap.add_argument('--titles', type=pathlib.Path, default=None,
                     help='path to a {"<ID>": "<title>"} JSON map for headers with no title of their own '
                          '(default: <brain>/prompts-titles.json)')
    ap.add_argument('--closed', choices=['summary', 'full'], default='summary',
                     help='how done phases are carried: summary (default) = no deliveries, full = every prompt. '
                          'Pending, in-progress and blocked phases always carry theirs')
    ap.add_argument('--session-json', type=pathlib.Path, default=None,
                     help='test flag: read the session-plan JSON from FILE instead of running session_plan.py')
    ap.add_argument('--init', action='store_true',
                     help='if <out> does not exist, create it from prompts-html.tmpl (next to this script); '
                          'exit 2 if that template is missing. With --check it never creates <out>')
    ap.add_argument('--check', action='store_true',
                     help='exit 1 if the regenerated page would differ (byte-wise) from <out> (or <out> is missing); '
                          'print the waves whose JSON changed and write nothing')
    args = ap.parse_args()

    allow = args.wave_ids.split(',')
    out = pathlib.Path(args.out)
    root = args.brain
    if args.module and '..' in pathlib.PurePath(args.module).parts:
        ap.error('--module must not contain ".."')
    brain = root / args.module.strip('/') if args.module else root
    titles_path = args.titles if args.titles is not None else brain / 'prompts-titles.json'

    if not (brain / 'execute.md').exists():
        sys.exit(f'{brain}/execute.md not found')
    plan_audit_gate(brain, (brain / 'execute.md').read_text())

    would_init = args.init and not out.exists()
    if not out.exists() and not args.init:
        sys.exit(f'{out} does not exist (pass --init to create it from prompts-html.tmpl)')
    tmpl_path = HERE / 'prompts-html.tmpl'
    if not tmpl_path.is_file():
        print(f'{tmpl_path} not found (prompts-html.tmpl must sit next to this script); nothing written', file=sys.stderr)
        sys.exit(2)
    old_text = None if would_init else out.read_text(encoding='utf-8', errors='replace')
    if old_text is not None and '<section class="card"' not in old_text and not DATA_RE.search(old_text):
        sys.exit(f'{out}: not a regen page (no cards and no prompts-data blob); nothing written')

    plan = load_plan(root, args.session_json, args.module)
    tmpl = read_template(tmpl_path)
    project = args.project or (old_project(old_text) if old_text else None) or brain_project(brain)
    data = build(brain, allow, args.lang, titles_path, old_text, args.closed, plan, project)
    pdata = planner_data(root, plan, args.module)
    hdata = hotfix_data(root, plan, args.module)
    blocks = {k: v for k, v in (('planner', pdata), ('hotfix', hdata)) if v}
    if blocks:
        data = {**{k: v for k, v in data.items() if k != 'lines'}, **blocks, 'lines': data['lines']}
    new_text = render(tmpl, data)
    if hdata:
        new_text = add_hotfix(new_text, data['lang'])

    now_v = shell_version(tmpl, MARKER)
    was_v = shell_version(old_text, MARKER) if old_text else now_v
    verb = 'would rebuild' if args.check else 'rebuilt'
    shell_line = f'shell: {verb} v{was_v}→v{now_v}' if now_v != was_v else 'shell: current'

    if args.check:
        if would_init:
            print(f'  --check: {out} does not exist ({tmpl_path.name} would be materialized by --init); nothing written')
            sys.exit(1)
        if new_text.encode('utf-8') == out.read_bytes():
            print(f'  --check: {out} is up to date ({len(allow)} waves)')
            return
        diffing = changed_waves(old_data(old_text), data, allow)
        why = ' · '.join(x for x in (planner_diff(old_data(old_text), data), planner_diff(old_data(old_text), data, 'hotfix', 'Hotfix')) if x)
        print(f'  --check: {out} is STALE, {len(diffing)}/{len(allow)} waves differ: {diffing} · {shell_line}' + (f' · {why}' if why else ''))
        sys.exit(1)

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(new_text, encoding='utf-8')
    if would_init:
        print(f'  --init: materialized {out} from {tmpl_path.name} (project={project})')
    print(f'  {shell_line}')
    print(f'  waves: {len(allow)} · phases: {sum(len(w["phases"]) for w in data["waves"])} '
          f'· {len(new_text.encode("utf-8")) // 1024} KiB → {out}')
    for w in data['waves']:
        print(f'    {w["id"]:11} {w["status"]}  {w["title"][:60]}')
        if w.get('missing'):
            print(f'      {w["id"]} · no prompt in §7 (needs planning)')
        for ph in w['phases'] if w['phases'] and w['phases'][0]['p'] else []:
            print(f'      {w["id"]} · {ph["p"]}  {glyph(ph["status"])}  {ph["title"][:56]}')
    done = [w['id'] for w in data['waves'] if w['status'] == '✅' and any(p['collapsed'] for p in w['phases'])]
    part = [w['id'] for w in data['waves'] if w['status'] != '✅' and any(p['collapsed'] for p in w['phases'])]
    if done:
        print(f'  done waves carried as summaries ({len(done)}): {",".join(done)} '
              f'(--closed full keeps their prompts)')
    if part:
        print(f'  waves in progress with closed phases carried as summaries ({len(part)}): {",".join(part)} '
              f'(--closed full keeps their prompts)')


if __name__ == '__main__':
    main()
