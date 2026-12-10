# Sessions and milestones (one session = one developer)

Canonical reference for brains worked by several developers at once. Read on Step 4b, on 'planifica sesiones' / 'plan sessions', and
whenever a wave prompt carries a `SESSION:` line. The scripts are `templates/session_plan.py`, `templates/env_census.py` and
`templates/brain_lock.py` (copied to a brain) and `templates/session_workspace.py` (owner-run, NEVER copied to a brain). Their launchers
are `session-plan`, `env-census`, `brain-lock` and `session-workspace`; without the plugin, `python3 {{skill_dir}}/templates/<script>.py`.

## 1. Model

- **Session** = one developer: an own machine folder with ALL the project's repos and an own local environment. Default name
  `<Project>-Dev<N>`, devs counted from 1 (`^[A-Z][A-Za-z0-9]+-[A-Z][A-Za-z0-9]+$`, e.g. `Acme-Dev2`); the name is also its folder name and must not equal a main-clone
  folder of the root. The `main` session works in the main clones and is Dev 1 (`<Project>-Dev1`), with shifts 0. `Repos` = all by default.
  No session works on the brain alone any more: every session holds the code. A session runs its waves in series; sessions run in parallel, each wave with its
  own branch and MR. A "phase session" (one clean conversation per phase a–e) keeps its old meaning.
- **Assignment.** Waves go to a session by continuity (a wave goes where the wave it builds on went) and by load (the sessions' sums of
  `Duration (sessions)` per milestone stay balanced), never by repo or by type of work. Only real dependencies (a wave needs what another
  delivers) order sessions. Two sessions MAY touch the same files, migrations, lockfiles and CI/deploy config: §6 (rebase) absorbs it.
- **Milestone** = a sync point. `H0` is the start (implicit, the left edge of the timeline); every wave belongs to the stage whose milestone
  closes it (H1, H2, …). A milestone is reached when every wave of its stage is closed. Stage k starts where k-1 ends; its width is the
  longest session, summing `Duration (sessions)` (timeframe plan, default 1) of the session's waves in that stage.
- **Implicit mode**: a wave map WITHOUT a `Session` column is one implicit session named after the project, no milestones, no SESSION lines;
  everything behaves as before ("Renueva el brain" leaves a brain implicit).

## 2. Wave map, tables, `Root`, `Max sessions`

The wave map (`task.md`, and `execute.md` §5 without `Status`) takes two columns immediately BEFORE `Depends on` (the readers take Tasks from
the cell after the id and Depends from the last cell):

```
| Status | Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |
| ☐ | **W3** | T-W3-1 | — | acme-ctx | main | Acme-Dev2 | H2 | W1 |
```

Every pending wave carries a Session and a Milestone. A closed wave (✅ done, 🔀 merged, or ⛔ with a superseded tag: supersed, superad, sustitu,
reemplaz) needs neither: it is reported in `H0`, is never stamped and blocks nobody. `session-plan --brain <docs_dir> --add-columns` inserts the two columns
(a `—` in every regular row; a malformed row is skipped with a warning) in the wave-map tables that lack them: it is the step before assigning sessions. The timeframe plan §1 uses
`| Wave | Duration (sessions) | Duration (days) | Depends on | Session | Milestone | Estimated week |` (ES: `Ola · Duración (sesiones) · Duración (días) · Depende de · Sesión · Hito · Semana estimada`).

`execute.md` §5, under the wave map:

```
> **Root:** ../../projects
> **Max sessions:** 2
> **Env census:** 14 hits · 6 files · stack supabase · 2026-12-07
> **Env wave:** W2
### Sessions
| Session | Repos | Workspace | Preview |
| Acme-Dev1 | all | main | acme |
| Acme-Dev2 | all | own | acme-dev2 |
### Session environment
| Session | Dev | Dev shift | Stack shift | Project id |
| Acme-Dev1 | 1 | 0 | 0 | acme |
| Acme-Dev2 | 2 | 100 | 1000 | acme-dev2 |
### Milestones
| Milestone | Title | Exit |
| H1 | Environment per session | W1, W2 merged |
| H2 | Quotes live | W3, W4 merged |
```

- `Root` is always written: the folder of the main clones, absolute or relative to the brain. Without it the scripts walk up to the nearest
  `projects/` folder (legacy brains).
- `Max sessions` = how many developers. It caps the sessions ACTIVE (with an open wave) in one stage; above it, `session-plan` errors.
- `Repos`: `all` (default; also an empty cell or `—`) = every git clone directly under the root, session folders skipped. A list is bare folder
  names (no path, no `.`/`..`); anything else is an error of `session-plan`.
- `Workspace`: `own` (default) = `<root>/<Session>/<repo>/`; `main` = the session stays in the main clones `<root>/<repo>/`. At most ONE session
  is `main`: on a re-plan it is the one holding waves already started (🔄), which never change clone.
- `Preview`: the session's `tailnet-preview` slug, one profile per session clone; two sessions never share one.
- `Preview` and `Project id` are plain identifiers (letters, digits, dot, dash, underscore; the first a letter or digit), because `session-workspace --create`
  writes them to `.session-env`, which the shell sources (`. ../.session-env`). `session-plan --check` reports anything else as an error naming the
  session, the column and the value, and `--create` refuses to write the file.
- `session-plan --check` rejects: unknown dependency, cycle, a dependency across sessions inside the same stage (it must point to an earlier
  milestone), a dependency on a later stage, a bad or duplicate session name, a session or milestone missing from its table, Session in §5 ≠
  `task.md`, more active sessions in a stage than `Max sessions`, a repeated `Preview`, more than one `main`, and the §8 environment errors.
  Warnings: a listed repo with no main clone, a 🔄 wave on an `own` session, the §8 environment warnings.

## 3. Planning the sessions

The owner is asked ONE thing per run: how many devs (`Max sessions`) plus a title per milestone; never topics or goals per session. The main
session proposes N devs and splits the pending waves by dependencies and load (§1 Assignment): a chain of dependent waves stays in one session
where the load allows, and a dependency that crosses sessions closes an earlier milestone. Sessions are named `<Project>-Dev1` (main) to
`<Project>-Dev<N>`. "Planifica sesiones" re-plans only the PENDING waves, never ✅ or started ones.

## 4. The SESSION, ENV and REBASE lines (`--stamp`)

`session-plan --brain <docs_dir> --stamp` writes, INSIDE the fence of every pending §7 prompt (the 1st line stays: `spend-report` detects
`PHASE x` there):

- 2nd line, every session: `SESSION: Acme-Dev2 · cwd ~/acme/projects/Acme-Dev2 · waits W1, W2`. `waits` = the wave's `Depends on` ∪ the
  previous wave of its own session, or `—`. The `cwd` is one per session, where it is opened: its root `<root>/<Session>` (the folder that holds its
  clones, never a clone), the project root (the nearest folder that holds both the brain and the workspace root (`~/acme` for `~/acme/ai/ai-brain` + `~/acme/projects`); when the common folder is the home directory or above it, or is the brain or the workspace root itself, the brain's parent) for `main`, the brain for a session without repos. Repo commands use absolute
  paths or `cd <repo>` from there; a prompt never starts with a bare `cd <clone>` as the session start. `session-plan --check` warns about a
  pending fence stamped with another cwd; `--stamp` rewrites it.
- 3rd line, own sessions with an environment row: `ENV: ~/acme/projects/Acme-Dev2/.session-env · dev 2 · dev shift 100 · stack shift 1000`.
- With two or more sessions, the `REBASE:` line right after them: fetch and rebase onto origin/<base> (origin plus the wave's `Base branch`, default main) when another session's MR merges,
  at phase start and before opening or updating the MR, then repeat the DoD (the §6 rule, echoed in `execute.md` §5).

It also rewrites, inside those fences, the repo paths `<root>/<repo>` ↔ `<root>/<Session>/<repo>` to the wave's session (an unrecognised path
is a warning). It is idempotent, never stamps ✅ waves and removes its own SESSION, ENV and REBASE lines from the fences of waves that are now closed (the summary line counts them), runs under the brain lock, and refuses (exit 1) with errors, in implicit mode, or with
an unclosed prompt fence (it names the line). It changes the §7 fingerprint, so the plan-audit seal is stale after it: run `--stamp` BEFORE
Step 6b, so the audit runs after the stamp, and seal after: `plan-audit --seal` refuses an audit report older than the documents. After planning,
the prompts page wave list must hold every open wave (`prompts-regen` warns about the ones it lacks).

Prompts of own sessions use the session variables, never fixed values of the main clone: ports, URLs, paths and container names come from
the `ENV:` line and `.session-env` (`SESSION_DEV_SHIFT`, `SESSION_STACK_SHIFT`, `SESSION_PROJECT_ID`, …), in the standard forms
`$((<base port> + SESSION_DEV_SHIFT))`, `$((<base port> + SESSION_STACK_SHIFT))` and `${SESSION_PROJECT_ID}`. Step 6b finds the exceptions with
`env-census --brain <docs_dir> --prompts`.

## 5. The start rule (D4)

A wave starts when every wave in its `Depends on` is merged AND the previous wave of its own session is merged; a wave already started (🔄) waits only
for its dependencies, never for the previous wave of its session. Other sessions' open MRs never
block; there is at most one open MR per session. Claude never merges: the merge is DoD-human. Phase a step 0b stops (⛔) when `pwd` is outside
the `cwd` of its SESSION line (own: `<root>/<Session>/`; `main`: the project root). `status-digest --brain <docs_dir> --session <S>` lists the waves
ready. Without a Session column (one implicit session) the old rule holds: wave N+1 starts after MR N is merged.

## 6. Rebase between sessions

Every session pushes to the same repos, so a wave branch falls behind whenever another session's MR merges. At three points — the start of
phase a, before opening the MR and before every MR update (phase c pushes included) — each repo the wave touches checks
`git fetch origin` then `git merge-base --is-ancestor origin/<base> HEAD`; exit 1 (another session's MR merged) → on the wave branch:

1. `git rebase origin/<base>`; on a conflict resolve it, `git add <files>`, `git rebase --continue` (`git rebase --abort` gives up cleanly).
2. Own migrations: re-stamp each migration of this wave with a timestamp after the last merged one, renumber the test suite that follows
   that order, then repeat reset + DoD on the session's own stack (`.session-env`), never on another dev's.
3. Shared files (lockfiles, CI/deploy config, shared modules): keep both changes, never drop the other session's.
4. After a rebase the DoD runs again; only a green DoD opens or updates the MR. A branch already pushed goes up with
   `git push --force-with-lease`.

merge-guard lets all of this through: it judges `git rebase` only when the current branch is main/master/develop/trunk, and a push only for an
push option that asks the forge to merge or a `<src>:<protected>` refspec. So the rebase always runs on the wave branch (never `git rebase origin/main main`,
never on main), the push names no refspec, and the branch never takes `git pull origin <base>` (that merges). Claude still never merges: the
rebase only replays the wave's own commits on top of what the Reviewer merged.

## 7. `session-workspace` (owner-run, `!` in a session)

`session-workspace --brain <docs_dir> --session NAME (--create | --status | --remove | --repair) [--apply] [--module M] [--root DIR] [--memory-from DIR]`. Without `--apply` it
only prints the plan. Exit codes: 0 ok · 1 error or refusal · 64 usage · 75 brain lock timeout. An unknown session, an implicit plan or a plan
with errors exit 1. The dry run prints the plan and marks `would refuse` on any problem `--apply` would stop on (the exit is 1 after the plan).

- `--create` (per repo): a FULL clone (not a worktree) of the main clone's origin URL (fallback: local clone + `remote set-url`); copies local
  `user.name`/`user.email`, `core.hooksPath` and the `pre-push` hook (the main clone must have an executable one, else exit 1 before anything
  is created); mirrors the `ai-brain` symlink one level deeper (computed with `os.path.relpath`: `../../ai/ai-brain` becomes `../../../ai/ai-brain`) and checks it is git-ignored; copies
  `.claude/settings.local.json` and untracked top-level `.env*` files without printing them; upserts the README row
  `| projects/<S>/ | Workspace de sesión (<repos>) | por clone |` (English tables: under `| Folder |`) and commits it with `brain-lock commit --push`.
  After the clones it writes `<root>/<Session>/.session-env` (`SESSION_NAME`, `SESSION_DEV`, `SESSION_DEV_SHIFT`, `SESSION_STACK_SHIFT`,
  `SESSION_PROJECT_ID`, `SESSION_PREVIEW`, from the §8 table) and `SESSION-ENV.md` beside it (how this dev starts an own stack); both sit
  outside every repo; no environment row → a warning, no file. It never starts containers. Idempotent. It exits 1 when a session clone ends
  with no executable pre-push or an identity different from the main clone's; nothing is undone: fix it there and repeat. A `main` session
  creates nothing.
- `--status`: per repo, branch, dirty, ahead/behind, hook, identity and symlink, the root memory link, plus the `.session-env` state; a clone that still
  carries its own `autoMemoryDirectory` is flagged `legacy memory link (run --repair)`; exit 1 if a clone is missing.
- `--repair` (existing workspaces, 0.27.0): dry run by default, `--apply` writes; never clones and never touches the brain. It strips the per-clone
  `autoMemoryDirectory` keys (that key only), sets the root link, refreshes `.session-env` and `SESSION-ENV.md`; idempotent.
- `--remove` refuses on a dirty tree, commits on no remote, stashes, a branch without upstream or with unpushed commits, a symlinked folder, or
  an entry that is not one of the session's repos. Git-ignored content never blocks: it is listed and goes with the folder. Otherwise it deletes
  only `<root>/<Session>/` (with its `.session-env`, `SESSION-ENV.md` and the root `.claude/`) and the README row.

**Project memory.** Claude Code keys a project's memory by the folder the session starts in, so the session starts at its root `<root>/<Session>/`
and ONE `autoMemoryDirectory` (absolute path) lives in `<root>/<Session>/.claude/settings.local.json`; no clone carries the key (`--create` and
`--repair` remove it from the clones, that key only). The target is the memory of the project root (the nearest folder that holds both the brain and the workspace root (`~/acme` for `~/acme/ai/ai-brain` + `~/acme/projects`); when the common folder is the home directory or above it, or is the brain or the workspace root itself, the brain's parent): its own
`autoMemoryDirectory` when it sets one, else `<config dir>/projects/<slug>/memory` (config dir = `$CLAUDE_CONFIG_DIR` or `~/.claude`); `--memory-from DIR`
takes it from another folder. A missing or empty memory folder gives a warning and no link; an existing root link that differs is kept
unless `--memory-from` is given. The command prints the config dir it used. Claude Code honours the key only after the owner opens the session
folder once and accepts the trust dialog: once per session, not once per repo.

## 8. Environment per session

Two devs on one machine collide on dev-server ports, local-stack ports and container names unless every fixed local value becomes base +
session shift. The census measures that; the table assigns the shifts.

- `Root:` is always written (§2). With `Max sessions` above 1, run `env-census --brain <docs_dir>` and paste its `> **Env census:**` line
  (`<hits> hits · <files> files · stack <supabase|compose|none> · <YYYY-MM-DD>`) in §5, then paste `env-census --brain <docs_dir> --table`
  (the `### Session environment` table) under the Sessions table.
- Default rule (what `--table` prints): `Dev` is the dev's own number (the one in its session name). The main session (Dev 1) has both
  shifts 0 and the base project id; own sessions take k = 1, 2, … in Sessions-table order: dev shift 100 × k, stack shift 1000 × k, project id
  `<base>-dev<N>` with N the dev's number (Acme-Dev2 → 100 / 1000 / `acme-dev2`). Dev, Dev shift and Stack shift are integers, unique per
  session; only the main session has shifts 0.
- Stack declared and hits remaining: the environment wave is `WENV-<n>` (first free n; `env-census --wave --id X` overrides). `--wave` prints five labelled
  blocks (the task.md and execute.md §5 map rows, the timeframe row, the §5 lines, the content of its §7 prompt); paste each where it says, as the FIRST wave
  of the first open milestone, in the main session, and render its §7 prompt from `wave-prompt.tmpl` like any wave (its map row, SCOPE = the census files, DoD `env-census --expect-zero` + the DoD-human "two local stacks run at the
  same time without touching each other"), and write `> **Env wave:** <W>`. Every own-session wave that migrates or resets a database
  depends on it, so it sits in a later milestone (`session-plan --check` warns about one without that path). No local stack (`stack none`) or
  0 hits → no environment wave. Archived or legacy repos go in the `Env census ignore` line or out of an explicit `Repos` list.
- Rows of the previous release with `Repos` — and `Workspace` — mean brain-only sessions, which ended: they still parse and warn; re-plan with "planifica sesiones".
- The census scans the git-tracked files of every repo under the root (docs, lockfiles, data and `.env*` never). A line that reads a
  `SESSION_` variable, a line or file marked `session-env: base` and the globs of `> **Env census ignore:**` (§5) are not counted.
- `session-plan --check` errors: an environment row for an unknown or repeated session, a non-integer value, an own session without a row, a
  Dev below 1, a main session with a shift other than 0, an own session with a zero shift, a shared Dev or shift, a malformed `Env census` line, a census with a stack and hits
  but no `Env wave`, an `Env wave` outside the wave map, outside the main session or outside the first open milestone. Warnings: no table or no
  census line with own sessions (brains planned before this rule).

## 9. The shared brain and `brain-lock`

All sessions share one brain repo, so every writer takes one flock on `<git-common-dir>/adcm-brain.lock`: `plan-audit --seal`,
`docsync-apply`, `session-plan --stamp`, the doc-sync commit and the courier commit. Shell steps use
`brain-lock --brain <docs_dir> commit (-m MSG | -F FILE) [--push] -- PATH…` (explicit pathspec, never `add -A`; nothing to commit exits 0; with
`--push` a branch ahead of its upstream is still pushed) and `brain-lock --brain <docs_dir> [--timeout 120] run -- CMD…` (exports
`ADCM_BRAIN_LOCK`, so a child that takes the same lock does not wait for its parent). Exit codes: 0 ok · 1 error · 64 usage · 75 lock timeout
(`docsync-apply`, `session-plan --stamp` and `session-workspace` also exit 75). Without `fcntl` the lock warns once and work goes on.

## 10. `status-digest` per session

`status-digest --brain <docs_dir> [--session NAME]` applies only to an explicit plan; implicit, missing, slow (15 s) or failing session-plan gives
the single-session output byte for byte. Scope = `--session`, else the session inferred from the cwd (`…/<root>/<S>/…`, checked against the
plan), else every session. It prints one `PHASE [<S>] <wave> · …`, `SPEND [<S>] …` and `STALE [<S>]` line per session; NEXT lists the waves
session-plan marks ready; in session mode there is no STALE by commits. `--prompt` with no wave and several sessions pending exits 1 listing
`--prompt W3 · --prompt W5`; `--prompt W3` uses the newest handoff OF W3. Exit codes: 0 ok · 1 partial (also the ambiguous `--prompt`) · 2 unparsed
· 64 usage (an unknown `--session` included).

## 11. Out of scope and accepted limits

Out of scope: automatic or assisted merging (Claude never merges) · worktrees · creating tailnet-preview profiles (only documented) ·
re-planning ✅ or started waves · more than one brain per initiative · migrating a hand-edited hero of an old prompts.html · changes to
merge-guard or main-thread-guard · starting or stopping a session's containers.

Accepted with the audit: `--remove` trusts remote refs without a fetch (a branch deleted remotely without `fetch --prune` passes) · with no
identity in either clone `--create` says ok · `plan_audit` computes fingerprints before taking the lock (it fails safe: a stale seal) · a
`brain-lock commit` pathspec can carry a hunk another session already wrote (mixed attribution, no loss) · `prompts.html` is rebuilt whole on every
run, so hand edits to its hero are lost · full clones cost disk and network · N sessions mean up to N MRs waiting on the reviewer (`Max sessions` is the brake).
