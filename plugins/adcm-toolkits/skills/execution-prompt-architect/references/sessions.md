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

## 4. The SESSION, ENV, REBASE and PLAN lines (`--stamp`)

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
- Last of the block, every explicit brain: `PLAN: W2 · 3fa9c1d07b2e` = `PLAN: <Wave> · <fp>`. fp = the first 12 hex digits of the sha256 of the wave's
  prompt text (the bodies of all its pending §7 fences, joined) with every stamp-managed line (SESSION, ENV, REBASE, PLAN) removed, so stamping
  never changes it and re-stamping is idempotent; every fence of one wave carries the same fp. It changes when the fence text changes (a re-plan),
  which is what makes a prompt copied before the re-plan refuse to start (§5). `plan-audit` ignores the PLAN line, so a seal written before
  0.28.0 stays valid after a re-stamp. A closed wave loses the line with the others.

It also rewrites, inside those fences, the repo paths `<root>/<repo>` ↔ `<root>/<Session>/<repo>` to the wave's session (an unrecognised path
is a warning). A 🔄 wave whose PLAN line is current keeps its text: when its paths would change, `--stamp` only warns that the prompt keeps the old ones until
it closes. In the planner's clone that wave also keeps its REBASE line, and its SESSION line when id and cwd are current and `waits` holds its deps plus at most one other wave of its
own session (what a claim drops), so a claim alone does not block `--publish`; elsewhere both lines refresh, and ENV refreshes everywhere. It is idempotent, never stamps ✅ waves and removes its own SESSION, ENV and REBASE lines from the fences of waves that are now closed (the summary line counts them), runs under the brain lock, and refuses (exit 1) with errors, in implicit mode, or with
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

A session CLAIMS its wave when it starts it. Phase a, after the BRAIN SYNC line and steps 0 (the seal gate) and 0b (the SESSION pwd check) and before any work, runs
`session-plan --brain <docs_dir> --claim <Wave> --plan <fp>` (`<fp>` from the prompt's own PLAN line; `--session <S>` only when the cwd does not
name the session, inferred as `status-digest` infers it). Under the brain lock it syncs, checks, flips ☐ → 🔄 in the Status cell of the wave map
(`task.md` and `execute.md` §5, wherever the doc-sync flips it) and commits and pushes just its flip in those two files (the commit holds the text of each file at HEAD plus the flip, built in a temporary index, so another session's half-done hunk in the same file is never published; it stays in the working tree byte for byte, and staged if it was staged; a wave whose row or prompt is not in HEAD yet is refused, ONE line saying to commit the plan with `brain-lock commit --push` first), so the planner of a later session sees
the wave as taken, and a prompt copied before a re-plan refuses to start. The checks run a second time against the synced tree just before the push
(brain-lock `--verify`): a re-plan that landed in between fails the claim and the flip is undone by the inverse edit, never by a checkout, so another
session's uncommitted hunk in the same file survives byte for byte (line endings included), and the claim's index entries are restored as they were. Checks: the wave exists and is ☐ (already 🔄 and yours = `already claimed`,
exit 0, a resumed phase a, which also pushes a claim left unpushed offline; a brain with no upstream commits locally and exits 0 with a note; with a remote but no tracking branch, or on a detached HEAD, a stderr line says what to run so other clones see the claim) · its Session is the caller · its `waits` are closed (the rule above) ·
`--plan` equals the current fp (required with explicit sessions; an implicit brain has no PLAN line and claims without it). Phase d's doc-sync closes a
wave that is already 🔄; `status-digest` shows a 🔄 wave with no handoff as in progress, never as ready.

| Exit | Meaning (ONE stderr line: the reason and the fix) |
|---|---|
| 0 | claimed, or `already claimed` |
| 3 | conflict with the upstream (brain-lock) after the whole cycle was repeated once: pre-call state restored, nothing pushed; the line says to re-run the same `--claim` |
| 4 | the re-run checks failed on the synced tree (the plan changed meanwhile): flip undone, nothing pushed |
| 5 | stale prompt: its fp is not the brain's; `status-digest --brain <docs_dir> --prompt <Wave>:a` gives the fresh prompt |
| 6 | not yours (another session's wave) · not ready (`waits` open) · not pending (✅ ⛔ ⏸ …) · unknown wave or session |
| 1 | offline or a git step failed: nothing flipped if no commit was made; a commit left local is pushed by re-running the same `--claim` |
| 64 | usage (`--plan` missing in an explicit brain) · 75 brain lock timeout |

Phase a stops (⛔) on any non-zero exit and reports the printed line.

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

`session-workspace --brain <docs_dir> --session NAME (--create | --status | --remove | --repair | --refresh) [--apply] [--module M] [--root DIR] [--memory-from DIR]`. Without `--apply` it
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
- `--repair` (existing workspaces, 0.27.0): dry run by default, `--apply` writes; never clones a code repo and never touches the brain. On a planner it also removes
  an `env` key from the clones' settings and re-clones a missing brain clone with the checks of `--create` (a refusal changes nothing). It strips the per-clone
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

brain-lock works when the brain is a subfolder of its git repo. All sessions share one brain working copy, so every writer takes one flock on `<git-common-dir>/adcm-brain.lock`: `plan-audit --seal`,
`docsync-apply`, `session-plan --stamp`, the doc-sync commit and the courier commit. The tree can hold other sessions' uncommitted
edits at any moment, and a planner session pushes from its own clone, so the remote gets ahead. Shell steps use:
- `brain-lock --brain <docs_dir> commit (-m MSG | -F FILE) [--push [--verify CMD]] -- PATH…` — explicit pathspec, never `add -A`;
  nothing to commit exits 0 (with `--push` unpushed commits still go up). With `--push` and an upstream: fetch → the unpushed
  commits are rebased onto the upstream in a temporary detached worktree (never in the shared tree) → `--verify CMD` (a shell
  command run in that tree with `ADCM_BRAIN_SYNCED_TREE` = its path and `ADCM_BRAIN_UPSTREAM` = e.g. `origin/main`, before each
  push attempt) → push `<tip>:<branch>` (a rejected push re-syncs, at most 3 attempts) → `git reset --keep <tip>` of the shared
  tree. No upstream → a plain `git push`, as before.
- `brain-lock --brain <docs_dir> sync [--discard -- PATH…]` — the same fetch + replay + `reset --keep`, no commit, no push. Every
  phase prompt (a-e), the doc-sync B and the courier start with it. `--discard` first drops the uncommitted changes of the named
  paths ONLY (back to HEAD, untracked ones deleted) and prints each: the recovery of deterministic writers (regenerated pages,
  `docsync-apply --write`), never for hand-written files.
- `brain-lock --brain <docs_dir> [--timeout 120] run -- CMD…` (exports `ADCM_BRAIN_LOCK`, so a child that takes the same lock does
  not wait for its parent).
Invariants (each one a `brain-lock-selftest` case): never a stash, a force-push or a merge commit; another session's uncommitted
edits (tracked, staged, untracked or ignored) are never modified or discarded; in OTHER files they are never carried either, but a
whole-file `commit` carries the edits that sit in the SAME file it commits (§12; the claim alone carries only its flip, `do_commit(..., edit=)`); never a half-rebased or conflicted tree. When
such an edit sits on a file the incoming change touches, the shared tree stays where it was with a `behind:` warning (exit 0, the
push counted) and the next call converges once that edit is committed or dropped. Phases a, b and c commit and push their own
handoff (b also its gate report) at the close; the seal commit after a re-audit is `commit --push -- <explicit paths>`.

| Exit | `commit` / `sync` | What to do |
|---|---|---|
| 0 | ok (also nothing to commit, no upstream on `sync`, a `behind:` warning) | go on |
| 1 | a git step failed, offline (fetch failed) or a push that kept failing: an own commit stays local | phase start: note it, go on; a close: report it, the next call pushes |
| 3 | conflict with the upstream: nothing pushed, pre-call state restored (own commit undone, its edits back in the tree); stderr lists the files and names an older unpushed commit when that one conflicts (left in place) | deterministic writer whose files are all its own: `sync --discard -- <them>`, regenerate, commit, once; otherwise stop and report |
| 4 | `--verify` failed: nothing pushed, pre-call state restored | the claim no longer holds: re-read and decide |
| 64 | usage | fix the call |
| 75 | lock timeout | wait, retry once |

`docsync-apply`, `session-plan --stamp` and `session-workspace` also exit 75. Without `fcntl` the lock warns once and work goes on.
Library (`import brain_lock`): `held(brain, timeout)`, `do_commit(brain, ['-m', msg], push, paths, verify=None)`, `discard(brain,
paths)` + `do_sync(brain)` (both under `held`), `EXIT_CONFLICT`, `EXIT_VERIFY`, `ENV_SYNCED_TREE`, `ENV_UPSTREAM`.

## 10. `status-digest` per session

`status-digest --brain <docs_dir> [--session NAME]` applies only to an explicit plan; implicit, missing, slow (15 s) or failing session-plan gives
the single-session output byte for byte. Scope = `--session`, else the session inferred from the cwd (`…/<root>/<S>/…`, checked against the
plan), else every session. It prints one `PHASE [<S>] <wave> · …`, `SPEND [<S>] …` and `STALE [<S>]` line per session; NEXT lists the waves
session-plan marks ready; in session mode there is no STALE by commits. `--prompt` with no wave and several sessions pending exits 1 listing
`--prompt W3 · --prompt W5`; `--prompt W3` uses the newest handoff OF W3. Exit codes: 0 ok · 1 partial (also the ambiguous `--prompt`) · 2 unparsed
· 64 usage (an unknown `--session` included).

## 11. Out of scope and accepted limits

Out of scope: automatic or assisted merging (Claude never merges) · worktrees · creating tailnet-preview profiles (only documented) ·
re-planning started (🔄) or closed (✅) waves (adding waves to a running plan is in scope, through the planner, §12) · more than one brain per initiative · migrating a hand-edited hero of an old prompts.html · changes to
merge-guard or main-thread-guard · starting or stopping a session's containers.

Accepted with the audit: `--remove` trusts remote refs without a fetch (a branch deleted remotely without `fetch --prune` passes) · with no
identity in either clone `--create` says ok · `plan_audit` computes fingerprints before taking the lock (it fails safe: a stale seal) · a
`brain-lock commit` pathspec can carry a hunk another session already wrote (mixed attribution, no loss) · a writer that skips
`brain-lock` can still race the final `reset --keep` (git refuses the overwrite, the tree stays `behind:`) · `prompts.html` is rebuilt whole on every
run, so hand edits to its hero are lost · full clones cost disk and network · N sessions mean up to N MRs waiting on the reviewer (`Max sessions` is the brake) · adjacent wave-map rows conflict textually (a claim on the last row against rows the planner appended under it): the second writer retries · a whole-file commit (`--publish`, plain `brain-lock commit`) can carry another session's hunk of the same file (`--claim` carries only its flip).

## 12. Planner

One extra session that keeps planning while the devs execute. Owner decisions: ONE planner per project · its own clone of the brain · it adds waves and
re-plans ☐ waves nobody has claimed · a 🔄 or ✅ wave is untouchable, a change that affects one becomes a NEW follow-up wave · ONE atomic publish · Claude
never merges. Triggers: 'abre un planner', 'sesión planner', 'seguir planeando', 'open a planner', 'planner session'.

**Declaration.** A row of `### Sessions` with Workspace `planner`, default name `<Project>-Planner`: `| Acme-Planner | Planning | — | planner | — |`. At most one;
it owns no wave, has no environment row and no Preview, its name does not end in `Dev<N>`, it is not counted in `Max sessions`, and it needs explicit
sessions with at least one dev. `session-plan --json` carries `planner: {name, cwd, brain, brain_repo}` (null without one); `sessions`, `waves` and every
per-session list stay dev-only, so the planner is never a lane of `plans.html` or of the digest. `session-plan --check` errors name the broken rule.

**Workspace.** From the main session an executor adds the row, runs `--check` and then commits and pushes it with `brain-lock --brain <docs_dir> commit -m "docs: planner row" --push -- execute.md` (the planner's clone of the brain must contain its own row, or `--planner-prompt` there exits 1; `session-workspace --create` refuses, and its dry run prints `would refuse`, while the row is not in the brain's upstream branch); the owner runs, with `!`, `session-workspace --brain <docs_dir>
--session Acme-Planner --create` (dry run) and then the same with `--apply`. It builds `<root>/Acme-Planner/` with a clean full clone of EVERY repo (no `.env*` files, no
`.session-env`, no environment) and `<root>/Acme-Planner/<brain folder>` = a REAL clone of the brain's origin (the main brain needs a remote and an
executable pre-push); each repo's `ai-brain` symlink points at that clone. The owner opens the folder once and accepts the trust dialog. At the start of
EVERY planning run: `session-workspace --brain <main brain> --session Acme-Planner --refresh` (fast-forwards the clean clones on their default branch, asked to the remote when `origin/HEAD` is missing,
syncs the brain clone, one line per clone). `--create` and `--repair` store the absolute root and project root in the planner brain clone's git config (`adcm.root`, `adcm.projectRoot`), so no command there needs `--root`. When the brain is a subfolder of its git repo, the planner clones the whole repo (`planner.brain_repo`) and `planner.brain` is the subfolder inside it. The settings file copied to a planner loses its `env` key.
The standing prompt: `session-plan --brain <docs_dir> --planner-prompt` (a `LAUNCH:` line, then one text fence); `prompts-regen` renders it as a Planner block
of `prompts.html` (LAUNCH outside the copyable block) and `status-digest --prompt` from the planner prints the same.

**Planning run.** `status-digest` → ask the owner what to plan → plan with the usual roles (new ids continue the sequence; a new wave is assigned by
continuity and load) → `session-plan --check` clean (with a planner it also warns about pending phase-a prompts with no CLAIM step) → `--stamp` → the plan auditor → `plan-audit --seal` → publish.

**Publish.** `session-plan --brain <planner brain> --publish -m "<what changed>" -- <edited files, relative to the brain>`: `--check` clean and no
stale PLAN line, then the wave-level diff of the working tree against HEAD (`+` added · `~` changed: wave-map row, prompt fp or detailed-plan section · `-`
removed); a changed or removed wave that is not ☐ at HEAD (at the merge-base with the upstream when there is one: an earlier unpushed commit is pushed too) is refused before any edit; one row is appended to `plan-changes.md` (none when no wave was added, changed or removed; with no change in PATHS at all it prints `nothing to publish` and exits 0); the paths plus that file are
committed and pushed under the brain lock (`brain-lock commit --push --verify`), the synced tree re-checked before the push (every wave it changes or removes against the upstream). `--publish` also refuses when plan-audit is not sealed and current, when a changed file under the docs dir is left out of PATHS, when a touched wave already has handoffs (started under an old prompt), and when pending phase-a prompts carry no CLAIM step (prompts older than 0.28.0), or name the planner clone's path (new prompts carry the devs' brain path).

| Exit | Meaning |
|---|---|
| 0 | published (`published +W21 ~W14 · Acme-Planner`) |
| 1 | errors, a stale PLAN line, a prompt with no CLAIM step, a missing or stale seal, a changed file left out of PATHS, or offline (a commit made but not pushed: `brain-lock --brain <brain> sync` pushes it) |
| 3 | conflict with the upstream (files named) |
| 4 | a touched wave was claimed or closed upstream while planning, or ☐ with a handoff on file |
| 6 | not the planner (the row is missing, or this is not its brain clone) |
| 7 | a wave you changed or removed is not ☐ at HEAD (or at the merge-base with the upstream), or ☐ with a handoff on file: stop touching it, make a follow-up wave |
| 64 · 75 | usage · brain lock timeout |

Recovery for 3 and 4 (the one line `--publish` prints): the `plan-changes.md` row was removed by the inverse edit and your edits are intact → save the
diff → `brain-lock --brain <brain> sync --discard -- <the files>` → re-apply every hunk except the named waves → `--check` → `--stamp` → audit → `--seal`
→ `--publish` again. A named wave changed by an earlier unpushed commit (the line names the commit) is instead restored to its upstream text in a new edit, then `--check` → `--stamp` → audit → `--seal` → `--publish`: no history rewrite.

**`plan-changes.md`** (beside `task.md`, written only by `--publish`): `| <ISO time> | <planner> | +W21 ~W14 -W16 | <message> |`, one row per publish (waves that end as the upstream has them are left out), header
created with the first row. `status-digest` shows the latest row to EVERY session as `PLAN: changed <time> by <planner> · <waves>` (it sheds first when
the digest is long); run from the planner's cwd or with `--session <planner>` it prints `PLANNER [<name>]: <N> plan changes · last <time>` instead of the
PHASE, SPEND and ready lines (the project lines stay), and `--prompt` prints `--planner-prompt`.

**The PLAN line and the claim.** `--check` warns `PLAN line out of date: <waves> — run --stamp` when a pending prompt was edited after the last stamp;
`status-digest` prints it as `STALE: PLAN line out of date: <waves> — run --stamp`. Two refusals follow from it: `--publish` refuses while it stands, and
`--claim` refuses (6, "PLAN line out of date") for a wave whose prompt moved since the stamp, besides exit 5 for a prompt whose fp is not the brain's:
a dev never starts from a prompt the planner has not re-stamped.

**Seal and doc-sync.** `plan-audit --seal` writes the time each row was sealed (`Sealed` per row, not one time for the block), so the seal time follows each
wave. Doc-sync B runs `session-plan --stamp` after `docsync-apply --write`, so the stamped lines of the closed waves are
removed and the PLAN lines stay in step. `--publish` forgives exactly that change, removing the whole stamp run of a closed fence (a closed wave's, or one whose section-7 heading says ✅), and no other edit of a ✅ or 🔄 wave.
