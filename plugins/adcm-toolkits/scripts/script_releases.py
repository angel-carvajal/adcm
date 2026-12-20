#!/usr/bin/env python3
"""script_releases.py - build or check script-releases.json, the table renovate_check.py reads.

The table maps each of the eighteen SCRIPTS files to {sha256: "<plugin.json version at the commit that introduced that blob>"} (informational: a work commit can still carry the previous version; only membership of the hash drives the verdict).
A brain copy whose hash is in the table is an untouched copy of an older release (`outdated`); any other hash is
the project's own (`custom`). The table is built from git: every commit that touched a file contributes its blob
(the version is plugin.json at that commit), plus the working-tree file. The checker never needs git: it reads the table.

  script_releases.py --write    rewrite templates/script-releases.json (sorted, stable)
  script_releases.py --check    exit 1 when the file differs from what git and the tree say, 0 when equal

Stdlib only, Python >= 3.8. Run it inside the plugin's git checkout, last, after the version bump.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # plugins/adcm-toolkits
EPA = os.path.join(ROOT, "skills", "execution-prompt-architect")
TEMPLATES = os.path.join(EPA, "templates")
TABLE = os.path.join(TEMPLATES, "script-releases.json")
PLUGIN_JSON = os.path.join(ROOT, ".claude-plugin", "plugin.json")
SCRIPTS = ("status_digest.py", "status-brief.md", "plans-regen.py", "plans-html.tmpl",
           "prompts-regen.py", "prompts-html.tmpl", "courier_preflight.py", "plan_audit.py", "docsync_apply.py",
           "handoff.md.tmpl", "docsync-brief.md", "plan-audit-brief.md", "spend_report.py",
           "session_plan.py", "brain_lock.py", "env_census.py", "hotfix_log.py", "hotfix-prompt.tmpl")


def where(name):
    if name == "courier_preflight.py":
        return os.path.join(ROOT, "skills", "artifact-courier", "scripts", name)
    return os.path.join(TEMPLATES, name)


def git(top, *args):
    p = subprocess.run(["git", "-C", top, *args], capture_output=True)
    return p.stdout if p.returncode == 0 else None


def version_of(raw):
    try:
        return json.loads(raw.decode("utf-8")).get("version")
    except (AttributeError, ValueError, UnicodeDecodeError):
        return None


def build():
    top = (git(HERE, "rev-parse", "--show-toplevel") or b"").decode().strip()
    if not top:
        raise SystemExit("script_releases.py: not inside a git checkout")
    top = os.path.realpath(top)
    plugin_rel = os.path.relpath(os.path.realpath(PLUGIN_JSON), top)
    versions = {}  # commit -> plugin.json version at that commit
    table = {}
    for n in SCRIPTS:
        rel = os.path.relpath(os.path.realpath(where(n)), top)
        hashes = {}
        log = (git(top, "log", "--format=%H", "--", rel) or b"").decode().split()
        for c in reversed(log):  # oldest first: the first commit that carries a blob gives the plugin.json version recorded for it (not necessarily its release)
            blob = git(top, "show", f"{c}:{rel}")
            if blob is None:
                continue  # the commit deleted the file
            if c not in versions:
                versions[c] = version_of(git(top, "show", f"{c}:{plugin_rel}"))
            if versions[c]:
                hashes.setdefault(hashlib.sha256(blob).hexdigest(), versions[c])
        try:
            with open(where(n), "rb") as fh:
                cur = hashlib.sha256(fh.read()).hexdigest()
            with open(PLUGIN_JSON, "rb") as fh:
                now = version_of(fh.read())
            if now:
                hashes.setdefault(cur, now)
        except OSError:
            pass
        table[n] = dict(sorted(hashes.items()))
    return dict(sorted(table.items()))


def render(table):
    return json.dumps(table, indent=1, sort_keys=True) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build or check script-releases.json.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true", help="rewrite the table")
    g.add_argument("--check", action="store_true", help="exit 1 when the table differs")
    args = ap.parse_args(argv)
    text = render(build())
    if args.write:
        with open(TABLE, "w", encoding="utf-8") as fh:
            fh.write(text)
        print("wrote %s (%d files, %d hashes)" % (TABLE, len(SCRIPTS), sum(len(v) for v in json.loads(text).values())))
        return 0
    try:
        with open(TABLE, encoding="utf-8") as fh:
            same = fh.read() == text
    except OSError:
        same = False
    print("script-releases.json: %s" % ("up to date" if same else "DIFFERS (run script_releases.py --write)"))
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
