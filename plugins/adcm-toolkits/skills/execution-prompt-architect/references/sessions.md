# Sessions and milestones (parallel lanes)

Canonical reference for brains that run several lanes of work at once. Read on Step 4b, on 'planifica sesiones' / 'plan sessions',
and whenever a wave prompt carries a `SESSION:` line. The scripts are `templates/session_plan.py` and `templates/brain_lock.py`
(both copied to a brain) and `templates/session_workspace.py` (owner-run, NEVER copied to a brain). Their launchers are
`session-plan`, `brain-lock` and `session-workspace`; without the plugin, `python3 {{skill_dir}}/templates/<script>.py`.

## 1. Model

- **Session** = a named lane `<Project>-<Goal>` (`^[A-Z][A-Za-z0-9]+-[A-Z][A-Za-z0-9]+$`, e.g. `Acme-Quoter`). The name is also its folder name
  and must not equal a main-clone folder of `projects/`. A lane runs its waves in series; lanes run in parallel, each with its own branch and MR.
  A "phase session" (one clean conversation per phase a–e) keeps its old meaning.
- **Milestone** = a sync point. `H0` is the start (implicit, the left edge of the timeline); every wave belongs to the stage whose milestone
  closes it (H1, H2, …). A milestone is reached when every wave of its stage is merged. Stage k starts where k-1 ends; its width is the longest
  lane, summing `Duration (sessions)` (timeframe plan, default 1) of the lane's waves in that stage.
- **Implicit mode**: a wave map WITHOUT a `Session` column is one implicit session named after the project, no milestones, no SESSION lines;
  everything behaves as before ("Renueva el brain" leaves a brain implicit).

## 2. Wave map, tables, `Max sessions`

The wave map (`task.md`, and `execute.md` §5 without `Status`) takes two columns immediately BEFORE `Depends on` (the readers take Tasks from
the cell after the id and Depends from the last cell):

```
| Status | Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |
| ☐ | **W3** | T-W3-1 | — | acme-ctx | main | Acme-Quoter | H2 | W1 |
```

With the columns, EVERY wave carries a Session and a Milestone, done waves included. The timeframe plan §1 uses
`| Wave | Duration (sessions) | Duration (days) | Depends on | Session | Milestone | Estimated week |` (ES: `Ola · Duración (sesiones) · Duración (días) · Depende de · Sesión · Hito · Semana estimada`).

`execute.md` §5, under the wave map:

```
> **Max sessions:** 3
### Sessions
| Session | Goal | Repos | Workspace | Preview |
| Acme-Base | Boilerplate and integration | acme-api, acme-web | main | acme |
| Acme-Quoter | Quote engine | acme-api, acme-web | own | acme-quoter |
| Acme-Docs | Brain-only lane | — | — | — |
### Milestones
| Milestone | Title | Exit |
| H1 | Stable boilerplate | W1, W2 merged |
| H2 | Modules integrated | W3, W4, W5 merged |
```

- `Max sessions` caps the sessions ACTIVE (with a pending wave) in one stage; above it, `session-plan` errors. It is asked on every planning run.
- `Workspace`: `own` (default) = `<container>/projects/<Session>/<repo>/`; `main` = the session stays in the main clones `projects/<repo>/`.
  At most ONE session is `main`: on a re-plan it is the one holding waves already started (🔄), which never change clone.
- **Brain-only lane**: `Repos`, `Workspace` and `Preview` are `—`; its prompts run at the brain, it has no MR, so "merged" = the wave is ✅.
- A `Repos` cell must be bare folder names (no path, no `.`/`..`); anything else is an error of `session-plan`.
- `session-plan --check` rejects: unknown dependency, cycle, a dependency across two sessions inside the same stage, a dependency on a later
  stage, a bad or duplicate session name, a session or milestone missing from its table, Session in §5 ≠ `task.md`, more active sessions in a
  stage than `Max sessions`, a repeated `Preview`, more than one `main`. Warnings: a repo with no main clone, a 🔄 wave on an `own` session.

## 3. The SESSION line and `--stamp`

`session-plan --brain <docs_dir> --stamp` writes the 2nd line INSIDE the fence of every pending §7 prompt (the 1st line stays: `spend-report`
detects `PHASE x` there):

`SESSION: Acme-Quoter · cwd ~/acme/projects/Acme-Quoter/acme-api · waits W1, W2`

`waits` = the wave's `Depends on` ∪ the previous wave of its own session, or `—`. The `cwd` is per wave: the first repo of the session that the
wave's prompts name, else the session's first repo (brain-only lane: the brain; `main` session: `<root>/<repo>`). `--stamp` also rewrites, inside
those fences, the repo paths `<root>/<repo>` ↔ `<root>/<Session>/<repo>` to the wave's session (an unrecognised path is a warning). It is idempotent,
never touches ✅ waves, runs under the brain lock, and refuses (exit 1) with errors, in implicit mode, or with an unclosed prompt fence (it names the line).
It changes the §7 fingerprint, so the plan-audit seal is stale after it: run `--stamp` BEFORE Step 6b and seal after.

## 4. The start rule (D4)

A wave starts when every wave in its `Depends on` is merged AND the previous wave of its own session is merged. Other sessions' open MRs never
block; there is at most one open MR per session; a brain-only lane's "merged" is the wave ✅. Claude never merges: the merge is DoD-human. Phase a
step 0b stops (⛔) when `pwd` is outside the session's workspace (own: `<root>/<Session>/`; `main`: its main clones; brain-only: the brain).
`status-digest --brain <docs_dir> --session <S>` lists the waves ready. Without a Session column (one implicit session) the old rule holds: wave N+1 starts after MR N is merged.

## 5. `session-workspace` (owner-run, `!` in a session)

`session-workspace --brain <docs_dir> --session NAME (--create | --status | --remove) [--apply] [--module M] [--root DIR]`. Without `--apply` it
only prints the plan. Exit codes: 0 ok · 1 error or refusal · 64 usage · 75 brain lock timeout. An unknown session, an implicit plan or a plan
with errors exit 1.

- `--create` (per repo): a FULL clone (not a worktree) of the main clone's origin URL (fallback: local clone + `remote set-url`); copies local
  `user.name`/`user.email`, `core.hooksPath` and the `pre-push` hook (the main clone must have an executable one, else exit 1 before anything
  is created); mirrors the `ai-brain` symlink one level deeper (computed with `os.path.relpath`: `../../ai/ai-brain` becomes `../../../ai/ai-brain`) and checks it is git-ignored; copies
  `.claude/settings.local.json` and untracked top-level `.env*` files without printing them; upserts the README row
  `| projects/<S>/ | Workspace de sesión (<repos>) | por clone |` (English tables: under `| Folder |`) and commits it with `brain-lock commit --push`.
  Idempotent. It exits 1 when a session clone ends with no executable pre-push or an identity different from the main clone's; nothing is undone:
  fix it there and repeat. A `main` session or a brain-only lane creates nothing.
- `--status`: per repo, branch, dirty, ahead/behind, hook, identity, symlink and memory link; exit 1 if a clone is missing.
- `--remove` refuses on a dirty tree, commits on no remote, stashes, a branch without upstream or with unpushed commits, a symlinked folder, or
  an entry that is not one of the session's repos. Git-ignored content never blocks: it is listed and goes with the folder. Otherwise it deletes
  only `projects/<Session>/` and the README row.

**Project memory.** Claude Code keys a project's memory by the clone path. `--create` sets `autoMemoryDirectory` (absolute path) in the session
clone's `.claude/settings.local.json` to the MAIN clone's memory folder (`<config dir>/projects/<slug>/memory`; config dir = `$CLAUDE_CONFIG_DIR`
or `~/.claude`) and prints the config dir it used. Claude Code honours it only after the owner opens each new folder once and accepts the trust
dialog.

## 6. The shared brain and `brain-lock`

All sessions share one brain repo, so every writer takes one flock on `<git-common-dir>/adcm-brain.lock`: `plan-audit --seal`,
`docsync-apply`, `session-plan --stamp`, the doc-sync commit and the courier commit. Shell steps use
`brain-lock --brain <docs_dir> commit (-m MSG | -F FILE) [--push] -- PATH…` (explicit pathspec, never `add -A`; nothing to commit exits 0; with
`--push` a branch ahead of its upstream is still pushed) and `brain-lock --brain <docs_dir> [--timeout 120] run -- CMD…` (exports
`ADCM_BRAIN_LOCK`, so a child that takes the same lock does not wait for its parent). Exit codes: 0 ok · 1 error · 64 usage · 75 lock timeout
(`docsync-apply`, `session-plan --stamp` and `session-workspace` also exit 75). Without `fcntl` the lock warns once and work goes on.

## 7. `status-digest` per session

`status-digest --brain <docs_dir> [--session NAME]` applies only to an explicit plan; implicit, missing, slow (5 s) or failing session-plan gives
the single-session output byte for byte. Scope = `--session`, else the session inferred from the cwd (`…/projects/<S>/…`, checked against the
plan), else every session. It prints one `PHASE [<S>] <wave> · …`, `SPEND [<S>] …` and `STALE [<S>]` line per session; NEXT lists the waves
session-plan marks ready; in session mode there is no STALE by commits. `--prompt` with no wave and several sessions pending exits 1 listing
`--prompt W3 · --prompt W5`; `--prompt W3` uses the newest handoff OF W3. Exit codes: 0 ok · 1 partial (also the ambiguous `--prompt`) · 2 unparsed
· 64 usage (an unknown `--session` included).

## 8. Ports and previews

Two sessions with UI waves at once collide on the dev-server port: give each session ONE fixed port (for example a base port plus its `lane`
from `session-plan --json`) in its `.claude/settings.local.json` or run command, and keep it for every wave of the session. The `Preview` cell
is the session's `tailnet-preview` slug, one profile per session clone; previews of different sessions never share a slug.

## 9. Out of scope and accepted limits

Out of scope: automatic or assisted merging (Claude never merges) · worktrees · creating tailnet-preview profiles (only documented) ·
re-planning ✅ or started waves · more than one brain per initiative · migrating a hand-edited hero of an old prompts.html · changes to
merge-guard or main-thread-guard · assigning dev-server ports by script.

Accepted with the audit: `--remove` trusts remote refs without a fetch (a branch deleted remotely without `fetch --prune` passes) · with no
identity in either clone `--create` says ok · `plan_audit` computes fingerprints before taking the lock (it fails safe: a stale seal) · a
`brain-lock commit` pathspec can carry a hunk another session already wrote (mixed attribution, no loss) · `prompts.html` is rebuilt whole on every
run, so hand edits to its hero are lost · full clones cost disk and network · N sessions mean up to N MRs waiting on the reviewer (`Max sessions` is the brake).
