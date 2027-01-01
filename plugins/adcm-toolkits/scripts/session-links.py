#!/usr/bin/env python3
# Every session end of a project brain closes with its links block. Stop: blocks a session end whose final message does not
# finish with it, and stays silent while artifact-guard blocks that close for a courier or a stale page. PostToolUse (Write|Edit of a handoff): hands the model the block. `--block [--cwd DIR]` prints it.
# Offline, fail open: any error is one line in errors.log and exit 0.
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from urllib.parse import urlsplit

sys.dont_write_bytecode = True

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(PLUGIN, "skills", "execution-prompt-architect", "templates")
COURIER_DIR = os.path.join(PLUGIN, "skills", "artifact-courier", "scripts")
COURIER = os.path.join(COURIER_DIR, "courier_preflight.py")
# The closing block: its kinds in order, with the emoji of the lines built here (artifact lines bring the registry's own).
LINK_ORDER = (("mr", "🔀"), ("local", "🖥️"), ("preview", "🌐"), ("artifact", None), ("plans", None), ("prompts", None))
RANK = {kind: i for i, (kind, _) in enumerate(LINK_ORDER)}
EMOJI = dict(LINK_ORDER)
PAGE_KINDS = {"plans.html": "plans", "prompts.html": "prompts"}
MAX_BLOCKS = 2
OPEN_WORK = ("🔄", "⛔", "🔀")
MR_REF = re.compile(r"\b(?:MR\s*!|PR\s*#)(\d+)")
# "sin mergear" must read as open, so the open words are tried first.
MR_STATES = (("open", r"sin mergear|abierto|abierta|\bopen(?:ed)?\b|unmerged|not merged"),
             ("merged", r"merged|mergead[oa]"), ("closed", r"closed|cerrad[oa]"))
MR_NUM = re.compile(r"(?:\bMR\s*!|\bPR\s*#|(?<![\w/])!)(\d+)")  # inside a Branch/MR bullet a bare `!N` counts too
# An MR/PR address in any of its forms; group 1 is the address they all compare by.
MR_URL = re.compile(r"^(.*?/(?:merge_requests|pull)/\d+)(?:/(?:diffs|commits))?/?(?:[?#].*)?$")
TARGET = r'\]\((\S+?)(?:[ \t]+"[^"\n]*")?\)'  # a link's address, its optional title aside
LINK_TARGET = re.compile(TARGET)
BULLET_LINK = re.compile(r"^ {0,3}[-*•]\s*\[[^\]]+" + TARGET + r"\s*$")  # indented 4 or more it is code, not a link
ZERO_WIDTH = re.compile("[\u200b-\u200d\u2060\ufeff]+(?=[ \t\r]*$)", re.M)  # invisible characters closing a line
SCHEME_HOST = re.compile(r"^[A-Za-z][\w+.-]*://[^/?#]*")
# Looser than the guard's HANDOFF_LINE: any case, a list marker, number, emoji or bold before the word, a parenthesis after
# it, the path on the same or the next line. Group 1 is what follows the colon or the spaced dash.
HANDOFF_ANY = re.compile(r"^[^\w\n|\[]*(?:\d{1,3}[.)][^\w\n|\[]*)?HANDOFF[*`_]*(?:[ \t]*\([^)\n]*\))?[*`_]*(?:[ \t]*:|[ \t]+[—–-](?=[ \t]))"
                         r"[ \t*`_]*(?:\r?\n[ \t]*)?([^\n]*)$", re.M | re.I)
AFTER_PATH = re.compile(r"[*`_>]*[ \t]*(?:$|[(.,;:|·—–→-])")  # prose after the path means the line is not a close
# A stop: ⛔ first on its line, at most after bold, quote or heading marks, never after a list marker.
STOP_FIRST = re.compile(r"^[^\S\n]*(?:(?:\*\*|__|>|#{1,6})[^\S\n]*)*⛔", re.M)
PROMPT_HEAD = re.compile(  # fixed heading of wave-prompt.tmpl and hotfix-prompt.tmpl, as the paste may wrap it
    r"(?:^|>|\bdocument:)[ \t>*`\"']*(?:Start a clean session in EXECUTION mode — "
    r"|SESSION: [^\n]* · cwd [^\n]*\n\s*BRAIN: [^\n]*\n\s*The hotfix lane of this project: )", re.M)
PROMPT_HEAD_CHARS = 800
BRAIN_ARG = re.compile(r"--(?:only|brain|module)[ =]+\S+")
PHASE_DE = re.compile(r"handoffs/[^/]+-\d+-[de]\.md$")
INSTRUCTION = "session-links: this session end lacks its links block. Reply with only these lines, no comment:"
INSTRUCTION_END = ("Send exactly these lines and nothing after them; they already satisfy every other hook's demand about "
                   "links.")


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def data_dir():
    base = os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.join(config_dir(), "adcm-toolkits")
    return os.path.join(os.path.abspath(os.path.expanduser(base)), "session-links")


def log(text):
    try:
        os.makedirs(data_dir(), exist_ok=True)
        with open(os.path.join(data_dir(), "errors.log"), "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%dT%H:%M:%S ") + " ".join(str(text).split())[:400] + "\n")
    except OSError:
        pass


def load(path):
    name = os.path.splitext(os.path.basename(path))[0].replace("-", "_")
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def artifact_guard():
    return load(os.path.join(TEMPLATES, "artifact-guard.py"))


def run(cmd, timeout):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return ""
    return p.stdout.strip() if p.returncode == 0 else ""


def url_of(line):
    found = re.search(r"\]\((\S+)\)", line)
    return found.group(1) if found else ""


def norm(url):
    url = SCHEME_HOST.sub(lambda m: m.group(0).lower(), url.replace("%2D", "-").replace("%2d", "-"))
    found = MR_URL.match(url)
    return found.group(1) if found else url.split("?")[0].rstrip("/")


def module_of(rel):
    """"modules/<m>" of a registry row's file, "" for the root module."""
    parts = rel.split("/")
    return "/".join(parts[:2]) if parts[0] == "modules" and len(parts) > 2 else ""


def is_handoff(path, cwd, registries):
    """A .md file in the handoffs folder of a registry's docs dir, or of one of its modules."""
    if not path.endswith(".md"):
        return False
    folder = os.path.dirname(os.path.realpath(os.path.join(cwd, os.path.expanduser(path))))
    base = os.path.dirname(folder)
    return os.path.basename(folder) == "handoffs" and any(
        base == docs or os.path.dirname(base) == os.path.join(docs, "modules") for docs, _ in registries)


def preview_kind(guard, url):
    """"local", "preview" (LAN or tailnet) or None, by the address alone."""
    host = urlsplit(url).hostname or ""
    if host in ("localhost", "127.0.0.1"):
        return "local"
    return "preview" if guard.LAN_URL.match(url) or host.endswith(".ts.net") else None


# --------------------------------------------------------------------------- the lane and its preview

def lane_of(cwd):
    """(session folder, {name: value}) of the nearest `.session-env` (session-workspace writes it), else (None, {})."""
    d, home = os.path.realpath(cwd), os.path.realpath(os.path.expanduser("~"))
    while True:
        path = os.path.join(d, ".session-env")
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    pairs = [line.strip().split("=", 1) for line in fh if "=" in line and not line.startswith("#")]
            except OSError as exc:
                log(f"unreadable {path}: {exc}")
                return d, {}
            return d, {k: v.strip("'\"") for k, v in pairs}
        if d == home or os.path.dirname(d) == d:
            return None, {}
        d = os.path.dirname(d)


def preview_lines(env):
    """Local and tailnet links of the lane's preview, only while tailnet-preview's own run state proves it is alive."""
    slug = env.get("SESSION_PREVIEW")
    if not slug or not re.match(r"^[\w.-]+$", slug):
        return []
    try:
        sys.path.insert(0, COURIER_DIR)
        tp = load(os.path.join(COURIER_DIR, "tailnet_preview.py"))
        store = tp.StateDir(None)
        state = store.read(store.run_path(slug))
        if not state or not tp.is_ours(state):
            return []
        urls = [("local", "localhost", f"http://localhost:{state['port']}/")]
        if state.get("mapped") and state.get("tailnet_host"):
            urls.append(("preview", "tailnet", f"https://{state['tailnet_host']}:{state['https_port']}/"))
    except Exception as exc:
        log(f"preview of {slug}: {exc!r}")
        return []
    return [(kind, url, f"- [{EMOJI[kind]} {slug} · {label}]({url})") for kind, label, url in urls]


# --------------------------------------------------------------------------- merge requests

def handoffs_of(sd, base):
    """{wave: [(nn, mtime, path, Branch/MR bullet, text)] newest first}."""
    out, folder = {}, os.path.join(base, "handoffs")
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        m, path = sd.HAND_NAME.match(name), os.path.join(folder, name)
        if not m:
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        bullets = [b for b in map(sd.BULLET.match, text.splitlines(True)[:60]) if b]
        branch = next((b.group(2) for b in bullets if sd.norm(sd.plain(b.group(1))).rstrip(": ") == "branch/mr"), "")
        out.setdefault(m.group(1), []).append((int(m.group(2)), mtime, path, branch, text))
    for items in out.values():
        items.sort(reverse=True)
    return out


def segment(bullet, number, after):
    """The text of a Branch/MR bullet on one side of `number`, up to the neighbouring MR it names."""
    refs = list(MR_NUM.finditer(bullet))
    for i, m in enumerate(refs):
        if m.group(1) == number:
            if after:
                return bullet[m.end():refs[i + 1].start() if i + 1 < len(refs) else len(bullet)]
            return bullet[refs[i - 1].end() if i else 0:m.start()]
    return None


def state_of(bullet, number):
    part = segment(bullet, number, True)
    if part is None:
        return None
    found = [(hit.start(), state) for state, rx in MR_STATES for hit in [re.search(rx, part, re.I)] if hit]
    return min(found)[1] if found else None


def repo_named(bullet, number, names):
    """The clone named last before `number` in the bullet (branch names are not repo names), or None."""
    part = re.sub(r"`[^`]*/[^`]*`", " ", segment(bullet, number, False) or "")
    hits = [(m.start(), name) for name in names for m in re.finditer(r"(?<![\w/-])" + re.escape(name) + r"(?![\w/-])", part)]
    return max(hits)[1] if hits else None


def module_links(sd, sp, docs, module, message):
    """([(MR number, wave)], {wave: handoffs}, plan) of one module of the brain."""
    base = sp.module_dir(docs, module)
    handoffs = handoffs_of(sd, base)
    try:
        plan = sp.build(docs, module, None)[0]
    except Exception:
        plan = {"waves": [], "sessions": [], "root": None, "project_root": None}
    ids = [s["id"] for s in plan["sessions"]]
    scope = sd.session_scope({"ids": ids, "root": plan["root"]}, None)[0] or []
    mine = [w for w in plan["waves"] if w["session"] in scope]
    named = set(re.findall(r"handoffs/([^/\s]+?)-\d{2,}-[a-e]\.md", message))
    current = [w["id"] for w in mine if w["status"] in OPEN_WORK or w["id"] in named]
    waiting = []
    if len(scope) == 1:
        if not current:
            done = [w["id"] for w in mine if w["id"] in handoffs]
            if done:
                current = [max(done, key=lambda w: max(h[1] for h in handoffs[w]))]
        closed = {w["id"] for w in plan["waves"] if w["closed"]}
        upcoming = next((w for w in mine if not w["closed"]), None)
        waiting = [d for d in upcoming["waits"] if d not in closed] if upcoming else []
    mrs = []
    for wave in current + waiting:
        for item in handoffs.get(wave, []):
            found = MR_REF.findall(item[3])
            if found:
                mrs += [(n, wave) for n in found]
                break
    return mrs, handoffs, plan


def clones(cwd, docs, lane, plan):
    """{name: dir} of the code clones of the first place that has any: the lane, the cwd's repo and its siblings, the cwd,
    the plan's roots."""
    mtg = load(os.path.join(PLUGIN, "scripts", "main-thread-guard.py"))
    top = run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], 1)
    for root in (lane, os.path.dirname(top) if top else None, cwd, plan.get("project_root"), plan.get("root")):
        if not root:
            continue
        found = {name: path for name, (path, _) in mtg.clones_of(os.path.expanduser(root)).items()
                 if name != "ai-brain" and path != os.path.realpath(docs)}
        if found:
            return found
    return {}


def web_base(sd, remote):
    """(https URL of the repository, forge) from a git remote; an ssh host alias is resolved with `ssh -G` (no network)."""
    host = sd.remote_host(remote)
    m = re.match(r"^(?:[A-Za-z][\w+.-]*://[^/]+/|[^/]+:)(.+?)(?:\.git)?/?$", remote)
    if not host or not m:
        return None, None
    if not remote.startswith(("http://", "https://")) and not host.startswith("-"):
        config = run(["ssh", "-G", host], 1)
        host = next((line.split(None, 1)[1] for line in config.splitlines() if line.startswith("hostname ")), host)
        host = re.sub(r"^(?:altssh\.(?=gitlab\.com$)|ssh\.(?=github\.com$))", "", host)
    return f"https://{host}/{m.group(1).lstrip('/')}", "github" if "github" in host else "gitlab"


def mr_lines(cwd, docs, lane, message):
    """(merge request lines of the session's waves and of every `MR !N` the message names, URLs of the latter alone):
    the block requires the waves' ones, the rest it only offers."""
    # session_plan and status_digest import each other as siblings, and scope a session by the process cwd
    sys.path.insert(0, TEMPLATES)
    os.chdir(cwd)
    import session_plan as sp
    sd = sp.sd
    mrs, every, plan = [], [], {}
    for module in [None] + list(sd.list_modules(docs)):
        found, handoffs, built = module_links(sd, sp, docs, module, message)
        mrs += found
        every += handoffs.items()
        plan = plan or built
    known = {n for n, _ in mrs}
    waves = set(known)
    for number in MR_REF.findall(message):
        if number not in known:
            wave = next((w for w, items in every for h in items if number in MR_REF.findall(h[3])), None)
            mrs.append((number, wave))
            known.add(number)
    if not mrs:
        return [], set()
    found, bases, lines, extra = None, {}, [], set()
    for number, wave in dict(reversed(mrs)).items():
        # Numbers repeat across repositories: only the message and the handoffs of the MR's own wave speak for it.
        own = sorted((h for w, items in every if w == wave for h in items), key=lambda h: h[1], reverse=True)
        bullets = [h[3] for h in own if any(m.group(1) == number for m in MR_NUM.finditer(h[3]))]
        address = re.compile(r"https?://[^\s<>()\[\]`]+?/(?:merge_requests|pull)/" + number + r"(?!\d)")
        # The handoffs speak first, then the clone; the closing message only when neither has an address.
        url = next((m.group(0) for text in bullets + [h[4] for h in own] for m in [address.search(text)] if m), None)
        name = None
        if not url:
            found = clones(cwd, docs, lane, plan) if found is None else found
            name = next((r for r in (repo_named(t, number, found) for t in bullets) if r), None)
            name = name or (next(iter(found)) if len(found) == 1 else None)
            if name and name not in bases:
                bases[name] = web_base(sd, run(["git", "-C", found[name], "remote", "get-url", "origin"], 1))
            base, forge = bases.get(name, (None, None))
            url = f"{base}/{'pull' if forge == 'github' else '-/merge_requests'}/{number}" if base else None
        if not url:
            said = address.search(message)
            url = said.group(0) if said else None
        if not url:
            log(f"MR {number}: no URL derivable (clones: {', '.join(sorted(found)) or 'none'}; repo named: {name}) in {cwd}")
            continue
        forge = "github" if "/pull/" in url else "gitlab"
        if number not in waves:
            extra.add(url)
        state = state_of(bullets[0], number) if bullets else None
        label = " · ".join(x for x in (("PR #" if forge == "github" else "MR !") + number, wave, state) if x)
        lines.append(("mr", url, f"- [{EMOJI['mr']} {label}]({url})"))
    return lines[::-1], extra


# --------------------------------------------------------------------------- the block

def registry_rows(guard, registries):
    """{url: row} for every URL of every registry row (account variants included)."""
    return {u: a for _, data in registries for a in data.get("artifacts") or []
            if isinstance(a, dict) and isinstance(a.get("file"), str) for u in guard.urls_of(a)}


def registry_lines(guard, data):
    """The Planes and Prompts lines straight from the registry rows, for when courier_preflight cannot print them."""
    fmt = load(COURIER).fmt_link
    return ["- " + fmt({**a, "url": url}) for a in data.get("artifacts") or []
            if isinstance(a, dict) and isinstance(a.get("file"), str) and os.path.basename(a["file"]) in PAGE_KINDS
            and a.get("in_close_block", True) is not False for url in [guard.account_url(data, a)] if url]


def artifact_lines(guard, registries):
    """(kind, url, line) exactly as `courier_preflight --block-only --account auto` prints them; when it fails, the
    registry's own Planes and Prompts."""
    rows, out = registry_rows(guard, registries), []
    for reg_dir, data in registries:
        cmd = [sys.executable, "-B", COURIER, reg_dir, "--block-only", "--account", "auto"]
        try:
            p = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=4,
                               stdin=subprocess.DEVNULL, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
            failed = f"exit {p.returncode}: {p.stderr}" if p.returncode else ""
        except (OSError, subprocess.SubprocessError) as exc:
            failed = type(exc).__name__
        if failed:
            log(f"courier_preflight in {reg_dir}: {failed}")
        for line in registry_lines(guard, data) if failed else p.stdout.splitlines():
            url = url_of(line)
            if url in rows and url not in [u for _, u, _ in out]:
                out.append((PAGE_KINDS.get(os.path.basename(rows[url]["file"]), "artifact"), url, line.strip()))
    return out


class Close:
    """The closing block of one session end. `where` picks the module like the guard does; `full` (phases d/e, or a courier
    delivery the guard will hold the close to) lists the close-block rows of that module, those the courier returned and
    those the main session published (`published`: their URLs), else only Planes and Prompts."""

    def __init__(self, guard, registries, cwd, message="", where="", full=False, returns=(), published=()):
        self.guard, self.rows = guard, registry_rows(guard, registries)
        self.picked = guard.prompts_rows(registries, where)
        picked = {u for _, a in self.picked for u in guard.urls_of(a)}
        pages = artifact_lines(guard, registries)
        if full:
            mods = {module_of(a["file"]) for _, a in self.picked} or {max(
                (m for m in {module_of(a["file"]) for a in self.rows.values()} if m and m in where), key=len, default="")}
            said = "\n".join([*returns, *published])
            pages = [x for x in pages if module_of(self.rows[x[1]]["file"]) in mods
                     or any(u in said for u in guard.urls_of(self.rows[x[1]]))]
        else:
            dirs = {os.path.dirname(a["file"]) for _, a in self.picked}
            plans = [x for x in pages if x[0] == "plans"]
            plans = [x for x in plans if os.path.dirname(self.rows[x[1]]["file"]) in dirs] or plans
            pages = plans + [x for x in pages if x[0] == "prompts" and x[1] in picked]
        lane, env = lane_of(cwd)
        try:
            mrs, extra = mr_lines(cwd, registries[0][0], lane, message)
        except Exception as exc:
            log(f"merge request lines: {exc!r}")
            mrs, extra = [], set()
        self.lines = mrs + preview_lines(env) + pages
        self.required = [(kind, url) for kind, url, _ in self.lines if url not in extra]
        self.merge(returns)
        self.lines.sort(key=lambda x: (RANK[x[0]], x[0] == "prompts" and x[1] in picked))

    def merge(self, returns):
        """Folds in the rows of the courier's blocks: its account URL wins, its curl-checked preview rows replace ours."""
        replaced = set()
        for i, ret in enumerate(reversed(list(returns))):
            marks = list(self.guard.LINKS_RE.finditer(ret))
            for line in ret[marks[-1].end():].split("\n") if marks else []:
                url = url_of(line)
                if not url or not self.guard.LINK_LINE.match(line):
                    continue
                line = "- " + line.strip().lstrip("-*• ")
                if url in self.rows:
                    if any(url == u for _, u, _ in self.lines):
                        continue
                    a = self.rows[url]
                    same = [x for x in self.lines if self.rows.get(x[1]) is a]
                    if same and i:
                        continue
                    kind = PAGE_KINDS.get(os.path.basename(a["file"]), "artifact")
                    self.lines = [x for x in self.lines if x not in same] + [(kind, url, line)]
                    self.required = [r for r in self.required if self.rows.get(r[1]) is not a] + [(kind, url)]
                    continue
                kind = preview_kind(self.guard, url)
                if i or not kind:
                    continue
                if kind not in replaced:
                    replaced.add(kind)
                    self.lines = [x for x in self.lines if x[0] != kind]
                    if not any(k == kind for k, _ in self.required):
                        self.required.append((kind, url))
                self.lines.append((kind, url, line))

    def text(self, prompts_only=False):
        picked = {u for _, a in self.picked for u in self.guard.urls_of(a)}
        return [line for kind, url, line in self.lines if not prompts_only or (kind == "prompts" and url in picked)]

    def accepts(self, message, prompts_only=False):
        """The message ends with a group of bullet links holding the block, in the format the guard asks."""
        guard, group = self.guard, []
        message = ZERO_WIDTH.sub("", message)
        for line in reversed(guard.unfenced(message).split("\n")):
            if line.strip():
                found = BULLET_LINK.match(line)
                if not found:
                    break
                group.append(norm(found.group(1)))
        group.reverse()
        picked = {norm(u) for _, a in self.picked for u in guard.urls_of(a)} & {norm(u) for _, u, _ in self.lines}
        required = [(k, u) for k, u in self.required if not prompts_only or (k == "prompts" and norm(u) in picked)]
        if not group or (picked and group[-1] not in picked):
            return False
        for kind, url in required:
            if kind in ("local", "preview"):  # any live address of that kind: the courier's path may differ from ours
                if not any(preview_kind(guard, u) == kind for u in group):
                    return False
            elif norm(url) not in group:
                return False
        ours = {norm(u) for _, u, _ in self.lines} | {norm(u) for u in self.rows}
        if not all(u in ours or MR_URL.match(u) or preview_kind(guard, u) for u in group):
            return False
        union = [self.rows[u] for _, u in required if u in self.rows]
        # The guard compares addresses as text: hand it each one as the registry writes it, without its title.
        known = {norm(u): u for u in self.rows}
        plain = LINK_TARGET.sub(lambda m: f"]({known.get(norm(m.group(1)), m.group(1))})", message)
        return not (guard.links_format_problems(plain, union) or guard.local_link_problems(message))


# --------------------------------------------------------------------------- hooks

def handoff_paths(message, cwd):
    """The paths of the message's HANDOFF lines, however they are decorated; inside a code fence too."""
    paths = []
    for rest in HANDOFF_ANY.findall(message):
        rest = rest.strip().lstrip("*`_<>•- \t")
        link = re.match(r"\[[^\]]*\]\(<?([^)\n]+?\.md)>?\)", rest)
        found = link or re.match(r"(.+?\.md)(?![\w/-])", rest)
        if not found or not AFTER_PATH.match(rest[found.end():]):
            continue
        path = found.group(1)
        if (not link and " " in path and not path.startswith(("/", "~", "./", "../"))
                and not os.path.isfile(os.path.join(cwd, path))):
            continue
        paths.append(path)
    return paths


def clear_sentence(message):
    """The message's own /clear sentence (cut off its HANDOFF line when it shares it), or None."""
    said = [line.strip() for line in message.split("\n") if "/clear" in line and not BULLET_LINK.match(line)]
    if not said:
        return None
    line = said[-1]
    if HANDOFF_ANY.match(line):
        line = re.sub(r"^.*?\.md(?:\)|[*`_>])*", "", line, count=1).lstrip(" \t.,;:|·—–→-")
    return line or None


def turn_facts(guard, transcript, cwd, registries):
    """(prompt, commands, wrote a handoff) of the current turn of the main thread."""
    prompt, commands, wrote = "", [], False
    with open(transcript, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                entry = json.loads(line)
                if guard.is_human_prompt(entry):
                    prompt, commands, wrote = guard.text_of(entry["message"]["content"]), [], False
                elif entry.get("type") == "assistant":
                    for b in entry["message"]["content"]:
                        if not isinstance(b, dict) or b.get("type") != "tool_use":
                            continue
                        inp = b.get("input") or {}
                        commands.append(str(inp.get("command") or ""))
                        wrote = wrote or (b.get("name") in ("Write", "Edit")
                                          and is_handoff(str(inp.get("file_path") or ""), cwd, registries))
            except (ValueError, AttributeError, KeyError, TypeError):
                continue
    return prompt, "\n".join(commands), wrote


def published_urls(guard, registries, publishes):
    """The URLs of the registry rows the (epoch, realpath, url) publishes name, by file or by URL."""
    files, urls = {path for _, path, _ in publishes}, {url for _, _, url in publishes}
    return [u for reg_dir, data in registries for a in data.get("artifacts") or []
            if isinstance(a, dict) and isinstance(a.get("file"), str)
            and (guard.real(os.path.join(reg_dir, a["file"])) in files or urls & set(guard.urls_of(a)))
            for u in guard.urls_of(a)]


def still_running(data):
    """The stop payload lists a background task that has not finished, read as notify-stop reads it."""
    done = load(os.path.join(PLUGIN, "scripts", "notify-stop.py")).DONE
    return any(not isinstance(t, dict) or t.get("status") not in done for t in data.get("background_tasks") or [])


def asks(message):
    lines = [line for line in message.split("\n") if line.strip()]
    return bool(lines) and ZERO_WIDTH.sub("", lines[-1]).rstrip(" \t\r*_`)\"'").endswith("?")


def emit(out):
    print(json.dumps(out, ensure_ascii=True))


def heartbeat(session_id):
    """Proof for other hooks that this one ran in the session."""
    try:
        os.makedirs(data_dir(), exist_ok=True)
        path = os.path.join(data_dir(), "alive-" + safe_id(session_id))
        with open(path, "a", encoding="utf-8"):
            os.utime(path)
    except OSError:
        pass


def safe_id(session_id):
    return re.sub(r"[^\w.-]", "_", str(session_id or "session"))


def guard_blocks(guard, data):
    """The installed guard blocks this stop for a missing courier or a stale page: that close is its own."""
    if data.get("stop_hook_active") or not os.path.isfile(os.path.join(config_dir(), "hooks", "artifact-guard.py")):
        return False  # the guard only warns on a re-entrant stop, and says nothing when it is not installed
    try:
        stale, links, pending = guard.check(data)
    except Exception as exc:
        log(f"artifact-guard check: {exc!r}")
        return False
    return not pending and bool(stale or "no_courier" in (links or {}))


def stop(data, cwd, guard, registries):
    transcript = os.path.expanduser(str(data.get("transcript_path") or ""))
    t = guard.parse_transcript(transcript) if os.path.isfile(transcript) else {}
    if t.get("inflight"):
        return  # a sub-agent is still out: its RETURN brings a new stop, as for the guard
    message = str(data.get("last_assistant_message") or "")
    message = message if message.strip() else t.get("last_text") or ""

    state_path = os.path.join(data_dir(), safe_id(data.get("session_id")) + ".json")
    # Blocks are counted per turn (the last human prompt), whatever stop_hook_active says.
    turn, active, chain = t.get("turn_start"), bool(data.get("stop_hook_active")), {}
    if os.path.isfile(state_path):
        try:
            with open(state_path, encoding="utf-8") as fh:
                chain = json.load(fh)
        except ValueError:
            pass
        chain = chain if isinstance(chain, dict) else {}
        if not (chain.get("turn") == turn and (turn is not None or active)):
            chain = {}
            os.remove(state_path)
    blocks = chain.get("blocks", 0)

    paths = handoff_paths(message, cwd)
    prompt, commands, wrote = turn_facts(guard, transcript, cwd, registries) if t else ("", "", False)
    opened = bool(PROMPT_HEAD.search(prompt[:PROMPT_HEAD_CHARS]))
    status = t.get("status") or ""
    prompts_only = chain.get("status") if active and chain else bool(status) and not opened
    # a pasted execution prompt alone is no end signal: a question or a wait is not a close
    returns = t.get("delivered") or []
    publishes = [p for p in t.get("publishes") or [] if turn and p[0] >= turn]
    delivered = bool(returns or publishes)
    stops = [line.strip() for line in guard.unfenced(message).split("\n") if STOP_FIRST.match(line)]
    # A handoff written or a delivery is a weak end signal: not while work is still out, nor under a question.
    weak = (delivered or wrote) and not (still_running(data) or asks(message))
    if not ((active and blocks) or paths or status or stops or weak):
        return
    if guard_blocks(guard, data):
        return  # checked again at the next stop

    ends = [m.group(0) for m in guard.HANDOFF_LINE.finditer(guard.unfenced(message))]
    ends += ["HANDOFF: " + p for p in paths] + ([status] if status else [])
    where = "\n".join(ends or BRAIN_ARG.findall(prompt + "\n" + commands))
    full = delivered or any(PHASE_DE.search(p) for p in paths)
    published = published_urls(guard, registries, publishes)
    close = Close(guard, registries, cwd, message, where, full, returns, published)
    if not close.text(prompts_only) or not close.required:
        return  # only an empty block is silent
    if close.accepts(message, prompts_only):
        if os.path.isfile(state_path):
            os.remove(state_path)
        return
    head = [] if prompts_only or not paths else ["HANDOFF: " + paths[-1]]
    clear = None if prompts_only else clear_sentence(message)
    stop_line = stops[-1:]  # the owner must still read why the session stopped
    lines = stop_line + head + ([clear] if clear and [clear] != stop_line else []) + close.text(prompts_only)
    if blocks >= MAX_BLOCKS:
        emit({"systemMessage": "Links:\n" + "\n".join(lines)})
        return
    os.makedirs(data_dir(), exist_ok=True)
    with open(state_path, "w", encoding="utf-8") as fh:  # written first: an unwritable state never blocks
        json.dump({"turn": turn, "blocks": blocks + 1, "status": prompts_only}, fh)
    emit({"decision": "block", "reason": "\n".join([INSTRUCTION] + lines + [INSTRUCTION_END])})


def post_tool_use(data, cwd, guard, registries):
    path = str((data.get("tool_input") or {}).get("file_path") or "")
    if not is_handoff(path, cwd, registries):
        return
    line, de = "HANDOFF: " + path, bool(PHASE_DE.search(path))
    block = Close(guard, registries, cwd, line, line, de).text()
    if not block:
        return
    text = (f"session-links: handoff written. Close the final message in this order: `{line}`, the /clear sentence, then the "
            "block below as the VERY LAST lines, nothing after it. This overrides older \"last two lines\" wording.")
    if de:
        text += (" Paste THIS block in place of the courier's `=== LINKS ===` block; if the courier returned localhost / LAN / "
                 "tailnet preview rows, put them in place of this block's local/preview lines (under the MR/PR lines).")
    emit({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text + "\n" + "\n".join(block)}})


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # the lines carry emoji whatever the locale says
    if "--block" in sys.argv[1:]:
        parser = argparse.ArgumentParser(description="print the closing links block")
        parser.add_argument("--block", action="store_true")
        parser.add_argument("--cwd", default=os.getcwd())
        args = parser.parse_args()
        data, cwd = {}, os.path.abspath(os.path.expanduser(args.cwd))
    else:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        cwd = data.get("cwd") or os.getcwd()
    guard = artifact_guard()
    if data.get("agent_id"):
        return
    if data.get("hook_event_name") == "Stop":
        heartbeat(data.get("session_id"))  # only once it can do its job: the guard steps aside on it
    registries = guard.find_registries(cwd)
    if not registries:
        return
    if not data:
        for line in Close(guard, registries, cwd).text():
            print(line)
    elif data.get("hook_event_name") == "PostToolUse":
        post_tool_use(data, cwd, guard, registries)
    else:
        stop(data, cwd, guard, registries)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        log(f"{type(exc).__name__}: {exc}")
        if "--block" not in sys.argv[1:]:
            emit({"systemMessage": "session-links failed, see errors.log"})  # the guard stepped aside: nobody else speaks
    sys.exit(0)
