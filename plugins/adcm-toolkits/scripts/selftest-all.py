#!/usr/bin/env python3
"""Run every *-selftest.py of the plugin and print one result line per suite plus a total.

  python3 selftest-all.py [--only SUBSTR] [--list] [--mutation] [--timeout SECONDS] [--jobs N|auto]

--only SUBSTR   run just the suites whose path contains SUBSTR
--list          print the discovered suites and exit
--mutation      run `--mutation` on the suites that support it (a mutant that survives fails the suite)
--jobs N|auto   run up to N suites at once (default 1, serial; auto = CPU count, at most 8). Lines keep the serial order.
                A suite that fails while others run is re-run once alone: passing then reads FLAKY and counts as passed.
--timeout S     seconds allowed to each suite (default 900, or 1800 when --jobs is above 1: suites slow down under load)
Exit 0 when every suite passes, 1 when any fails, 64 on bad usage. The four main-thread guard suites are listed last.
"""
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.stdout.reconfigure(line_buffering=True)

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SELF = (os.path.join("skills", "execution-prompt-architect", "templates", "spend_report.py"),)  # selftest runs as `--selftest`
LAST = ("guard-fuzz", "compaction-breaker", "main-thread-budget", "heavy-read-guard")  # report order only


def discover():
    found = []
    for root, dirs, files in os.walk(PLUGIN):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
        found += [os.path.join(root, f) for f in files if f.endswith("-selftest.py")]
    found += [os.path.join(PLUGIN, r) for r in SELF if os.path.isfile(os.path.join(PLUGIN, r))]
    key = lambda p: (any(n in os.path.basename(p) for n in LAST), os.path.relpath(p, PLUGIN))
    return sorted(found, key=key)


def supports_mutation(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return "--mutation" in fh.read()
    except OSError:
        return False


def counts(out):
    m = re.findall(r"(\d+)\s*/\s*(\d+)\s+(?:checks?\s+)?(?:passed|ok)", out, re.I)
    if m:
        return int(m[-1][0]), int(m[-1][1])
    m = re.findall(r"(\d+) PASS . (\d+) FAIL . (\d+) SKIP \(of (\d+)\)", out)
    if m:
        return int(m[-1][0]), int(m[-1][3])
    m = re.findall(r"(\d+)/(\d+)\s*$", out, re.M)
    if m:
        return int(m[-1][0]), int(m[-1][1])
    k = re.findall(r"KILLED", out)
    return (len(k), len(k)) if k else (0, 0)


def run_suite(path, mutation, env, timeout):
    """(output, exit code, seconds) of one run of one suite."""
    cmd = [sys.executable, "-B", path] + (["--selftest"] if path.endswith(SELF) else ["--mutation"] if mutation else [])
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=os.path.dirname(path), env=env, capture_output=True, text=True, timeout=timeout)
        out, rc = (p.stdout or "") + (p.stderr or ""), p.returncode
    except subprocess.TimeoutExpired:
        out, rc = "timeout", 1
    return out, rc, time.time() - t0


def run_parallel(suites, jobs, run, emit):
    """Pool, then the re-runs of its failures; `emit` gets the results in discovery order."""
    done, shown = {}, 0

    def finish(path, result, flaky=False):
        nonlocal shown
        done[path] = (result, flaky)
        while shown < len(suites) and suites[shown] in done:
            emit(suites[shown], *done[suites[shown]])
            shown += 1

    again = set()
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(run, s): s for s in suites}
        try:
            for f in as_completed(futures):
                if f.result()[1] == 0:
                    finish(futures[f], f.result())
                else:
                    again.add(futures[f])
        except BaseException:
            for f in futures:
                f.cancel()
            raise
    for s in suites:
        if s in again:
            result = run(s)
            finish(s, result, flaky=result[1] == 0)


def main(argv):
    only, listing, mutation, timeout = None, False, False, None
    jobs = 1
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--list":
            listing = True
        elif a == "--mutation":
            mutation = True
        elif a in ("--only", "--timeout", "--jobs") and i + 1 < len(argv):
            i += 1
            if a == "--only":
                only = argv[i]
            elif a == "--jobs":
                if argv[i] == "auto":
                    jobs = min(os.cpu_count() or 1, 8)
                elif re.fullmatch(r"[0-9]+", argv[i]) and int(argv[i]) >= 1:
                    jobs = int(argv[i])
                else:
                    print("usage: --jobs takes a whole number of at least 1, or auto", file=sys.stderr)
                    return 64
            else:
                try:
                    timeout = int(argv[i])
                except ValueError:
                    print("usage: --timeout takes whole seconds", file=sys.stderr)
                    return 64
        else:
            print(__doc__, file=sys.stderr)
            return 64
        i += 1
    if timeout is None:
        timeout = 1800 if jobs > 1 else 900
    suites = [s for s in discover() if only is None or only in os.path.relpath(s, PLUGIN)]
    if mutation:
        suites = [s for s in suites if supports_mutation(s)]
    if listing:
        for s in suites:
            print(os.path.relpath(s, PLUGIN) + ("  [mutation]" if supports_mutation(s) else ""))
        return 0
    if not suites:
        print("no suites matched", file=sys.stderr)
        return 64
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    failed, flaky, ok_n, all_n = [], [], 0, 0

    def run(path):
        return run_suite(path, mutation, env, timeout)

    def emit(path, result, was_flaky=False):
        nonlocal ok_n, all_n
        out, rc, secs = result
        rel = os.path.relpath(path, PLUGIN)
        a, b = counts(out)
        ok_n, all_n = ok_n + a, all_n + b
        if rc != 0:
            failed.append(rel)
        if was_flaky:
            flaky.append(rel)
        status = "FAIL" if rc != 0 else "FLAKY" if was_flaky else "OK"
        print("%-*s %-82s %4d/%-4d %5.1fs" % (5 if jobs > 1 else 4, status, rel, a, b, secs))  # FLAKY exists under --jobs only
        if rc != 0:
            for line in out.strip().splitlines()[-8:]:
                print("     " + line[:200])

    if jobs > 1:
        run_parallel(suites, jobs, run, emit)
    else:
        for s in suites:
            emit(s, run(s))
    print("TOTAL%s: %d suites · %d failed · %d/%d checks" % (" (mutation)" if mutation else "", len(suites), len(failed), ok_n, all_n))
    if flaky:
        print("flaky under --jobs: " + ", ".join(flaky))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
