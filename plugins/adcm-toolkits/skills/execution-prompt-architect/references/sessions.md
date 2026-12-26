# Sessions and milestones (one session = one developer)

Canonical reference for brains worked by several developers at once. Read on Step 4b, on 'planifica sesiones' / 'plan sessions', and
whenever a wave prompt carries a `SESSION:` line. The scripts are `templates/session_plan.py`, `templates/env_census.py` and
`templates/brain_lock.py` and `templates/hotfix_log.py` (copied to a brain) and `templates/session_workspace.py` (NEVER copied to a brain; the owner runs `--create` and `--remove`, the sessions run the rest). Their launchers
are `session-plan`, `env-census`, `brain-lock`, `hotfix-log` and `session-workspace`; without the plugin, `python3 {{skill_dir}}/templates/<script>.py`.
Since 0.29 the planner is the main session and every dev works in its own folder: §1 has the model, §12 the planner, §13 the originals and the `status-digest --devs` panel, §14 the move from 0.28, §15 the hotfix lane (0.30), §16 renaming a lane to lowercase (0.31.1).

## 1. Model

- **Session** = one developer: an own machine folder with ALL the project's repos and an own local environment. Default name
  `<project>-dev<N>`, devs counted from 1 (`<project>` = the project name lowercased, alphanumerics only; e.g. `acme-dev2`). Every session name is all lowercase
  (`^[a-z][a-z0-9]+-[a-z][a-z0-9]+$`): the name is also its folder name, so no lane or lane folder has a capital letter, and it must not equal an original
  clone's folder under the root. A folder counts as an existing lane only when it holds a clone, a `.session-env` or a `.claude` directory (an empty pre-created folder is a new lane). Every dev, Dev1 included, works in `<root>/<Session>/<repo>/`. `Repos` = all by default.
  No session works on the brain alone any more: every session holds the code. A session runs its waves in series; sessions run in parallel, each wave with its
  own branch and MR. A "phase session" (one clean conversation per phase a–e) keeps its old meaning.
- **The originals** = the clones directly under the root (`<root>/<repo>`). In an explicit plan they belong to the owner: they stay on their default branch, clean and equal
  to `origin`, for the owner's manual review. No dev works in them and nothing writes to them (§13 says how the guard and the panel enforce it); the only things that touch
  them are `git fetch` and `git pull --ff-only`, from the planner's `--refresh`.
- **The planner is the main session.** It opens at the project root (the folder that holds the brain and the repos), sees everything (the originals, every dev's folder, the
  shared brain, the project memory) and no longer clones code. It reads the shared brain and edits and publishes the plan from its draft clone of the brain,
  `<root>/<Planner>/<brain>` (§12). It owns no wave and is not a dev.
- **The hotfix session** (0.30, optional) is a third kind: a folder like a dev's, with every repo, that repairs reported findings and owns no wave (§15). It is not a dev: it is never counted in `Max sessions`, has no milestone and no lane in `plans.html`.
- **Assignment.** Waves go to a session by continuity (a wave goes where the wave it builds on went) and by load (the sessions' sums of
  `Duration (sessions)` per milestone stay balanced), never by repo or by type of work. Only real dependencies (a wave needs what another
  delivers) order sessions. Two sessions MAY touch the same files, migrations, lockfiles and CI/deploy config: §6 (rebase) absorbs it.
- **Milestone** = a sync point. `H0` is the start (implicit, the left edge of the timeline); every wave belongs to the stage whose milestone
  closes it (H1, H2, …). A milestone is reached when every wave of its stage is closed. Stage k starts where k-1 ends; its width is the
  longest session, summing `Duration (sessions)` (timeframe plan, default 1) of the session's waves in that stage.
- **Implicit mode**: a wave map WITHOUT a `Session` column is one implicit session named after the project, no milestones, no SESSION lines;
  everything behaves as before ("Renueva el brain" leaves a brain implicit). The single session works in the originals, as it always did, and nothing
  of §13 applies to it.
- **Legacy (0.28) plans**: an explicit plan with a dev on Workspace `main` keeps working as in 0.28.4, with one warning that says to move that dev to its own folder
  (§14). Everything below describes the 0.29 model; each legacy difference is named where it matters.
- **Legacy names** (≤0.31.0: capitalized, `^[A-Z][A-Za-z0-9]+-[A-Z][A-Za-z0-9]+$`, e.g. `Acme-Dev2`) keep working in existing plans and lanes; the tools print
  `legacy session name '<name>': rename it with session-workspace --brain <brain> --session <name> --rename-lower` (§16). A NEW lane with such a name is refused
  (`new lanes must be lowercase`), two names of one plan that differ only by case are an error, and name lookups (cwd, `--session`) ignore case.

## 2. Wave map, tables, `Root`, `Max sessions`

The wave map (`task.md`, and `execute.md` §5 without `Status`) takes two columns immediately BEFORE `Depends on` (the readers take Tasks from
the cell after the id and Depends from the last cell):

```
| Status | Wave | Tasks | Gate | Skills to load | Base branch | Session | Milestone | Depends on |
| ☐ | **W3** | T-W3-1 | — | acme-ctx | main | acme-dev2 | H2 | W1 |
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
| acme-planner | — | planner | — |
| acme-dev1 | all | own | acme-dev1 |
| acme-dev2 | all | own | acme-dev2 |
### Session environment
| Session | Dev | Dev shift | Stack shift | Project id |
| acme-dev1 | 1 | 100 | 1000 | acme-dev1 |
| acme-dev2 | 2 | 200 | 2000 | acme-dev2 |
### Milestones
| Milestone | Title | Exit |
| H1 | Environment per session | W1, W2 merged |
| H2 | Quotes live | W3, W4 merged |
```

- `Root` is always written: the folder of the original clones, absolute or relative to the brain. Without it the scripts walk up to the nearest
  `projects/` folder (legacy brains).
- `Max sessions` = how many developers. It caps the sessions ACTIVE (with an open wave) in one stage; above it, `session-plan` errors.
- `Repos`: `all` (default; also an empty cell or `—`) = every git clone directly under the root, session folders skipped. A list is bare folder
  names (no path, no `.`/`..`); anything else is an error of `session-plan`.
- `Workspace`: `own` (default) = `<root>/<Session>/<repo>/`, for every dev; `planner` = §12; `hotfix` = the hotfix lane, §15. `main` (a dev that stays in the originals `<root>/<repo>/`) is the 0.28 model:
  it still parses, at most ONE session may be `main`, and `--check` warns to move it (§14). A plan with no `main` dev is the 0.29 model.
- `Preview`: the session's `tailnet-preview` slug, one profile per session clone; two sessions never share one.
- `Preview` and `Project id` are plain identifiers (letters, digits, dot, dash, underscore; the first a letter or digit), because `session-workspace --create`
  writes them to `.session-env`, which the shell sources (`. ../.session-env`). `session-plan --check` reports anything else as an error naming the
  session, the column and the value, and `--create` refuses to write the file.
- `session-plan --check` rejects (the hotfix rules are in §15): unknown dependency, cycle, a dependency across sessions inside the same stage (it must point to an earlier
  milestone), a dependency on a later stage, a bad or duplicate session name, a session or milestone missing from its table, Session in §5 ≠
  `task.md`, more active sessions in a stage than `Max sessions`, a repeated `Preview`, more than one `main`, and the §8 environment errors.
  Warnings: a listed repo with no original clone, a 🔄 wave on an `own` session, the §8 environment warnings; in the 0.29 model also a 🔄 wave whose SESSION line is
  stamped at the project root ("still in the original clones … until its dev is moved", §14), an Env wave whose prompt runs `--expect-zero` without
  `--root <root>/<Session>` of its own session, and a plan with no `planner` row (add `| <project>-planner | — | planner | — |`, one cell per column of the table; a table with a Goal column takes `Planning` after the name); in a 0.28 plan one
  warning that Workspace `main` is the 0.28 model.

## 3. Planning the sessions

The owner is asked ONE thing per run: how many devs (`Max sessions`) plus a title per milestone; never topics or goals per session. The main
session (the planner) proposes N devs and splits the pending waves by dependencies and load (§1 Assignment): a chain of dependent waves stays in one session
where the load allows, and a dependency that crosses sessions closes an earlier milestone. Sessions are named `<project>-dev1` to
`<project>-dev<N>`; the planner (the main session) proposes and plans them from the project root. "Planifica sesiones" re-plans only the PENDING waves, never ✅ or started ones.

## 4. The SESSION, ENV, REBASE and PLAN lines (`--stamp`)

`session-plan --brain <docs_dir> --stamp` writes, INSIDE the fence of every pending §7 prompt (the 1st line stays: `spend-report` detects
`PHASE x` there):

- 2nd line, every session: `SESSION: acme-dev2 · cwd ~/acme/projects/acme-dev2 · waits W1, W2`. `waits` = the wave's `Depends on` ∪ the
  previous wave of its own session, or `—`. The `cwd` is one per session, where it is opened: its root `<root>/<Session>` (the folder that holds its
  clones, never a clone) for every dev; in a 0.28 plan the project root (the nearest folder that holds both the brain and the workspace root (`~/acme` for `~/acme/ai/ai-brain` + `~/acme/projects`); when the common folder is the home directory or above it, or is the brain or the workspace root itself, the brain's parent) for `main`, the brain for a session without repos. Repo commands use absolute
  paths or `cd <repo>` from there; a prompt never starts with a bare `cd <clone>` as the session start. `session-plan --check` warns about a
  pending fence stamped with another cwd; `--stamp` rewrites it.
- 3rd line, own sessions with an environment row: `ENV: ~/acme/projects/acme-dev2/.session-env · dev 2 · dev shift 100 · stack shift 1000`.
- With two or more sessions, the `REBASE:` line right after them: fetch and rebase onto origin/<base> (origin plus the wave's `Base branch`, default main) when another session's MR merges,
  at phase start and before opening or updating the MR, then repeat the DoD (the §6 rule, echoed in `execute.md` §5).
- Last of the block, every explicit brain: `PLAN: W2 · 3fa9c1d07b2e` = `PLAN: <Wave> · <fp>`. fp = the first 12 hex digits of the sha256 of the wave's
  prompt text (the bodies of all its pending §7 fences, joined) with every stamp-managed line (SESSION, ENV, REBASE, PLAN) removed, so stamping
  never changes it and re-stamping is idempotent; every fence of one wave carries the same fp. It changes when the fence text changes (a re-plan),
  which is what makes a prompt copied before the re-plan refuse to start (§5). `plan-audit` ignores the PLAN line, so a seal written before
  0.28.0 stays valid after a re-stamp. A closed wave loses the line with the others.

It also rewrites, inside those fences, the repo paths `<root>/<repo>` ↔ `<root>/<Session>/<repo>` to the wave's session (an unrecognised path
is a warning). In the 0.29 model a 🔄 wave whose SESSION line is stamped at the project root started in the originals (Dev1 under 0.28): `--stamp` leaves its SESSION, ENV and
body as they are and only rewrites its PLAN line (its fp does not change), until its dev is moved (§14). A 🔄 wave whose PLAN line is current keeps its text: when its paths would change, `--stamp` only warns that the prompt keeps the old ones until
it closes. In the planner's clone that wave also keeps its REBASE line, and its SESSION line when id and cwd are current and `waits` holds its deps plus at most one other wave of its
own session (what a claim drops), so a claim alone does not block `--publish`; elsewhere both lines refresh, and ENV refreshes everywhere. It is idempotent, never stamps ✅ waves and removes its own SESSION, ENV and REBASE lines from the fences of waves that are now closed (the summary line counts them), runs under the brain lock, and refuses (exit 1) with errors, in implicit mode, or with
an unclosed prompt fence (it names the line). It changes the §7 fingerprint, so the plan-audit seal is stale after it: run `--stamp` BEFORE
Step 6b, so the audit runs after the stamp, and seal after: `plan-audit --seal` refuses an audit report older than the documents. After planning,
the prompts page wave list must hold every open wave (`prompts-regen` warns about the ones it lacks).

Prompts of own sessions use the session variables, never fixed values of the original clones: ports, URLs, paths and container names come from
the `ENV:` line and `.session-env` (`SESSION_DEV_SHIFT`, `SESSION_STACK_SHIFT`, `SESSION_PROJECT_ID`, …), in the standard forms
`$((<base port> + SESSION_DEV_SHIFT))`, `$((<base port> + SESSION_STACK_SHIFT))` and `${SESSION_PROJECT_ID}`. Step 6b finds the exceptions with
`env-census --brain <docs_dir> --prompts`.

## 5. The start rule (D4)

A wave starts when every wave in its `Depends on` is merged AND the previous wave of its own session is merged; a wave already started (🔄) waits only
for its dependencies, never for the previous wave of its session. Other sessions' open MRs never
block; there is at most one open MR per session. Claude never merges: the merge is DoD-human. Phase a step 0b stops (⛔) when `pwd` is outside
the `cwd` of its SESSION line (`<root>/<Session>/`; a 0.28 `main` dev or a wave started under 0.28 in the originals: the project root). `status-digest --brain <docs_dir> --session <S>` lists the waves
ready. Without a Session column (one implicit session) the old rule holds: wave N+1 starts after MR N is merged.

A session CLAIMS its wave when it starts it. Phase a, after the BRAIN SYNC line and steps 0 (the seal gate) and 0b (the SESSION pwd check) and before any work, runs
`session-plan --brain <docs_dir> --claim <Wave> --plan <fp>` (`<fp>` from the prompt's own PLAN line; `--session <S>` only when the cwd does not
name the session, inferred as `status-digest` infers it: in the 0.29 model a dev is inferred only from inside its own `<root>/<Session>/` folder; from anywhere else under the
project root (the root itself, `projects/`, an original, the brain, the planner's folder) nothing is inferred, not even with a single dev, and the claim exits 6 asking for `--session`). Under the brain lock it syncs, checks, flips ☐ → 🔄 in the Status cell of the wave map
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

## 7. `session-workspace` (`--create` and `--remove` clone and delete: the owner runs them with `!`; the move of §14 is run by the sessions)

`session-workspace --brain <docs_dir> --session NAME (--create | --status | --remove | --repair | --refresh) [--apply] [--module M] [--root DIR] [--memory-from DIR]`, plus
`--migrate` and `--return-originals` for the move of §14. Without `--apply` it only prints the plan (`--refresh` acts at once). Exit codes: 0 ok · 1 error or refusal · 64 usage · 75 brain lock timeout. An unknown session, an implicit plan or a plan
with errors exit 1. The `--create` dry run prints the plan and marks `would refuse` on any problem `--apply` would stop on (the exit is 1 after the plan); `--migrate` instead prints `refused: <repo>: <what>` lines (exit 1, nothing changed).

- `--create` (per repo): a FULL clone (not a worktree) of the original clone's origin URL (fallback: local clone + `remote set-url`); copies local
  `user.name`/`user.email`, `core.hooksPath` and the `pre-push` hook (the original clone must have an executable one, else exit 1 before anything
  is created); mirrors the `ai-brain` symlink one level deeper (computed with `os.path.relpath`: `../../ai/ai-brain` becomes `../../../ai/ai-brain`) and checks it is git-ignored; copies
  `.claude/settings.local.json` and untracked top-level `.env*` files without printing them; upserts the README row
  `| projects/<S>/ | Workspace de sesión (<repos>) | por clone |` (English tables: under `| Folder |`) and commits it with `brain-lock commit --push`.
  After the clones it writes `<root>/<Session>/.session-env` (`SESSION_NAME`, `SESSION_DEV`, `SESSION_DEV_SHIFT`, `SESSION_STACK_SHIFT`,
  `SESSION_PROJECT_ID`, `SESSION_PREVIEW`, from the §8 table) and `SESSION-ENV.md` beside it (how this dev starts an own stack); both sit
  outside every repo; no environment row → a warning, no file. It never starts containers. Idempotent. It exits 1 when a session clone ends
  with no executable pre-push or an identity different from the original clone's; nothing is undone: fix it there and repeat. A 0.28 `main` session
  creates nothing. For the planner, `--create` clones only the brain (see the planner paragraph below).
- `--status`: per repo, branch, dirty, ahead/behind, hook, identity and symlink, the root memory link, plus the `.session-env` state; a clone that still
  carries its own `autoMemoryDirectory` is flagged `legacy memory link (run --repair)`; exit 1 if a clone is missing.
- `--repair` (existing workspaces, 0.27.0): dry run by default, `--apply` writes; never clones a code repo and never touches the brain. On a planner it also removes
  an `env` key from the clones' settings and re-clones a missing brain clone with the checks of `--create` (a refusal changes nothing). It strips the per-clone
  `autoMemoryDirectory` keys (that key only), sets the root link, refreshes `.session-env` and `SESSION-ENV.md`; idempotent.
- `--remove` refuses on a dirty tree, work hidden from `git status` (for example a file marked assume-unchanged), commits on no remote, commits held only by a custom ref
  (a branch, `refs/keep/*`, a local tag), stashes, a branch without upstream or with unpushed commits, git-ignored content that is not in a folder recognised by name as dependencies, caches or build output (`node_modules`, `.venv`, `dist`, `build`, `__pycache__` ...:
  only the name is judged, never the files inside, so the dry run lists each such folder with its number of files, `dist (3 files)`, and a hand-written file in one is yours
  to notice; the refusal names the rest), a symlinked folder, or an entry that is not one of the session's repos. Otherwise it deletes only `<root>/<Session>/` (with its `.session-env`, `SESSION-ENV.md` and the root `.claude/`) and the README row.
  This stricter check reaches 0.28 plans too.
- Hotfix session (§15): `--create`, `--status`, `--remove`, `--repair` and `--refresh` work as for a dev (full clones of every repo, `.session-env` from its own environment row); `--migrate` refuses (it never worked in the originals).
- `--rename-lower` (0.31.1, dry run by default): renames one lane with a capitalized name to lowercase; see §16.
- Planner (§12): `--create` clones only the brain; `--refresh` fast-forwards the clean originals and syncs the brain clone; `--status` prints one line per original;
  `--repair` lists old 0.28 code clones as `safe to delete` or `NOT safe to delete: <why>` and deletes nothing.
- `--migrate --session <Dev>` (dry run) and `--apply`, then `--return-originals` (dry run, no `--session`) and `--apply`: moving a dev out of the originals, §14. `--migrate` refuses (exit 1, nothing changed) on an uncommitted change (untracked and hidden ones too), a merge, rebase or similar operation in progress, a stash, a detached HEAD, a current branch `origin` lacks or commits of it that `origin` does not have (the dev folder is cloned from `origin`; another remote does not count); other local branches are listed and stay. `--return-originals` switches an original to its default branch only when it is clean, nothing is in progress and the commits of its current branch are on `origin`; a stash or an old branch is information. Neither command, nor `--refresh`, ever overwrites a git-ignored file you wrote: see "When `--return-originals` skips".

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
- Default rule (what `--table` prints): `Dev` is the dev's own number (the one in its session name). The base values (shift 0, the base project id) belong to the
  ORIGINAL clones; no dev has them. In the 0.29 model a row that already exists is kept as it is and a new dev takes the next free pair: dev shift 100 × k, stack
  shift 1000 × k with k the smallest free one, project id `<base>-dev<N>` with N the dev's number (a new plan: acme-dev1 → 100 / 1000 / `acme-dev1`, acme-dev2 → 200 / 2000;
  a migrated one keeps acme-dev2 at 100 / 1000 and Dev1 takes 200 / 2000 / `acme-dev1`). Nothing is renumbered, and a row of a dev with a 0 shift is not kept (it gets the next
  free pair and keeps its Dev number and project id). A 0.28 plan keeps its rule: the `main` dev (Dev 1) has both shifts 0 and the base project id, own sessions take k = 1, 2, …
  Dev, Dev shift and Stack shift are integers, unique per session.
- Stack declared and hits remaining: the environment wave is `WENV-<n>` (first free n; `env-census --wave --id X` overrides). `--wave` prints five labelled
  blocks (the task.md and execute.md §5 map rows, the timeframe row, the §5 lines, the content of its §7 prompt); paste each where it says, as the FIRST wave
  of the first open milestone, in a dev session (0.28: the main session), and render its §7 prompt from `wave-prompt.tmpl` like any wave (its map row, SCOPE = the census files, DoD `env-census --expect-zero` + the DoD-human "two local stacks run at the
  same time without touching each other"), and write `> **Env wave:** <W>`. Every own-session wave that migrates or resets a database
  depends on it, so it sits in a later milestone (`session-plan --check` warns about one without that path). In the 0.29 model the Env wave may belong to ANY dev (`--wave` gives it
  to the first dev that has repos) and its DoD measures that dev's folder: `env-census --brain <docs_dir> --expect-zero --root <root>/<Session>`, never the originals (`--check` warns when
  the prompt runs `--expect-zero` without that `--root`). In a 0.28 plan the Env wave stays in the `main` session and its DoD is the plain `--expect-zero`. No local stack (`stack none`) or
  0 hits → no environment wave. Archived or legacy repos go in the `Env census ignore` line or out of an explicit `Repos` list.
- Rows of the previous release with `Repos` — and `Workspace` — mean brain-only sessions, which ended: they still parse and warn; re-plan with "planifica sesiones".
- `--expect-zero` is exit 1 on a missing root, on 0 repos scanned, and, when `--root` is a session folder, when a repo of that session's `Repos` is missing from it (the line names them and says to run
  `session-workspace --create --apply`): a census that scanned nothing proves nothing. This also applies to 0.28 plans: it used to pass on a false zero.
- The census scans the git-tracked files of every repo under the root (docs, lockfiles, data and `.env*` never). A line that reads a
  `SESSION_` variable, a line or file marked `session-env: base` and the globs of `> **Env census ignore:**` (§5) are not counted.
- `session-plan --check` errors: an environment row for an unknown or repeated session, a non-integer value, an own session without a row, a
  Dev below 1, a 0.28 main session with a shift other than 0, an own session with a zero shift, a shared Dev or shift, a malformed `Env census` line, a census with a stack and hits
  but no `Env wave`, an `Env wave` outside the wave map, outside a dev session (0.28: outside the main session) or outside the first open milestone. Warnings: no table or no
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
· 64 usage (an unknown `--session` included). The planner's cwd (the project root) keeps its `PLANNER` line and still prints one PHASE line per dev. `status-digest --devs` is the panel of §13.

## 11. Out of scope and accepted limits

Out of scope: automatic or assisted merging (Claude never merges) · worktrees · creating tailnet-preview profiles (only documented) ·
re-planning started (🔄) or closed (✅) waves (adding waves to a running plan is in scope, through the planner, §12) · more than one brain per initiative · migrating a hand-edited hero of an old prompts.html · changes to
merge-guard · starting or stopping a session's containers.

Accepted with the audit: `--remove` trusts remote refs without a fetch (a branch deleted remotely without `fetch --prune` passes) · with no
identity in either clone `--create` says ok · `plan_audit` computes fingerprints before taking the lock (it fails safe: a stale seal) · a
`brain-lock commit` pathspec can carry a hunk another session already wrote (mixed attribution, no loss) · a writer that skips
`brain-lock` can still race the final `reset --keep` (git refuses the overwrite, the tree stays `behind:`) · `prompts.html` is rebuilt whole on every
run, so hand edits to its hero are lost · full clones cost disk and network · N sessions mean up to N MRs waiting on the reviewer (`Max sessions` is the brake) · adjacent wave-map rows conflict textually (a claim on the last row against rows the planner appended under it): the second writer retries · a whole-file commit (`--publish`, plain `brain-lock commit`) can carry another session's hunk of the same file (`--claim` carries only its flip).

## 12. Planner

The main session. It keeps planning while the devs execute, from the project root. Owner decisions: ONE planner per project · its own clone of the brain · it adds waves and
re-plans ☐ waves nobody has claimed · a 🔄 or ✅ wave is untouchable, a change that affects one becomes a NEW follow-up wave · ONE atomic publish · Claude
never merges. Triggers: 'abre un planner', 'sesión planner', 'seguir planeando', 'open a planner', 'planner session'.

**Declaration.** A row of `### Sessions` with Workspace `planner`, default name `<project>-planner` (all lowercase, the §1 rule): `| acme-planner | — | planner | — |`. At most one;
it owns no wave, has no environment row and no Preview, its name does not end in `dev<N>`, it is not counted in `Max sessions`, and it needs explicit
sessions with at least one dev or a hotfix session (§15). `session-plan --json` carries `planner: {name, cwd, brain, brain_repo}` (null without one; in the 0.29 model `cwd` is the project root and a `folder` key holds `<root>/<Planner>`, where its brain clone lives); `sessions`, `waves` and every
per-session list stay dev-only, so the planner is never a lane of `plans.html` or of the digest. `session-plan --check` errors name the broken rule.

**Workspace.** From the planner (or any session at the project root) an executor adds the row, runs `--check` and then commits and pushes it with `brain-lock --brain <docs_dir> commit -m "docs: planner row" --push -- execute.md` (the planner's clone of the brain must contain its own row, or `--planner-prompt` there exits 1; `session-workspace --create` refuses, and its dry run prints `would refuse`, while the row is not in the brain's upstream branch); the owner runs, with `!`, `session-workspace --brain <docs_dir>
--session acme-planner --create` (dry run) and then the same with `--apply`. In the 0.29 model it builds ONE clone: `<root>/acme-planner/<brain folder>` = a REAL clone of the brain's origin, with the same checks (the row is upstream, the main brain has a remote and an executable pre-push, an identity). It makes no code clones, no `.env*`, no `.session-env`, no memory link and no trust line: the planner opens at the project root, which holds the project memory natively. When the brain is a subfolder of its git repo, the planner clones the whole repo (`planner.brain_repo`) and `planner.brain` is the subfolder inside it. `--create` and `--repair` store the absolute root and project root in that clone's git config (`adcm.root`, `adcm.projectRoot`), so no command there needs `--root`.
At the start of EVERY planning run: `session-workspace --brain <main brain> --session acme-planner --refresh`. It acts at once (no `--apply`): for each original clone under the root that is clean and on its default branch it runs `git fetch` and `git pull --ff-only`; any other original (another branch, dirty, diverged, no remote or upstream) is left untouched with one line saying why; then it syncs the brain clone. A remote that does not answer stops a step of an original, of the dev folder or of the brain clone check after 15 s (a legacy `--refresh`, `brain-lock`'s own fetch and a first clone have no such limit). Exit 1 only when a git step failed. `--status` prints the brain clone and then one line per original (`ok`, or `not ok: <reasons>`); it reads only and fetches nothing. `--repair` fixes the brain clone and the stored roots and lists the code clones an old 0.28 planner folder still holds, each as `safe to delete` or `NOT safe to delete: <why>` (unpushed commits, a stash, dirty or ignored content, a commit held only by a local tag); it deletes nothing (§14).
In a 0.28 plan (a dev on `main`) the planner keeps the old shape: a folder `<root>/<Planner>/` with clean clones of EVERY repo plus the brain clone, opened there.
The standing prompt: `session-plan --brain <docs_dir> --planner-prompt` (a `LAUNCH:` line, then one text fence); `prompts-regen` renders it as a Planner block
of `prompts.html` (LAUNCH outside the copyable block) and `status-digest --prompt` from the planner prints the same. Its steps are: check `pwd` is the project root, `--refresh`, `status-digest --brain <shared brain> --mrs`, ask what to plan, plan, `--check` → `--stamp` → audit → `--seal`, `--publish`, courier, handoff.

**Planning run.** `status-digest --brain <shared brain>` (the devs' handoffs land there; `--devs` shows what each one is doing, §13) → ask the owner what to plan → plan with the usual roles (new ids continue the sequence; a new wave is assigned by
continuity and load) → `session-plan --check` clean (with a planner it also warns about pending phase-a prompts with no CLAIM step) → `--stamp` → the plan auditor → `plan-audit --seal` → publish.

**Publish.** The planner reads the shared brain and publishes only from its clone. `session-plan --brain <planner brain> --publish -m "<what changed>" -- <edited files, relative to the brain>`: `--check` clean and no
stale PLAN line, then the wave-level diff of the working tree against HEAD (`+` added · `~` changed: wave-map row, prompt fp or detailed-plan section · `-`
removed); a changed or removed wave that is not ☐ at HEAD (at the merge-base with the upstream when there is one: an earlier unpushed commit is pushed too) is refused before any edit; one row is appended to `plan-changes.md` (none when no wave was added, changed or removed; with no change in PATHS at all it prints `nothing to publish` and exits 0); the paths plus that file are
committed and pushed under the brain lock (`brain-lock commit --push --verify`), the synced tree re-checked before the push (every wave it changes or removes against the upstream). `--publish` also refuses when plan-audit is not sealed and current, when a changed file under the docs dir is left out of PATHS, when a touched wave already has handoffs (started under an old prompt), and when pending phase-a prompts carry no CLAIM step (prompts older than 0.28.0), or name the planner clone's path (new prompts carry the devs' brain path).

| Exit | Meaning |
|---|---|
| 0 | published (`published +W21 ~W14 · acme-planner`) |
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

**Hotfix findings.** A project with a hotfix lane (§15) gives the planner two more things: it may add findings (`hotfix-log add`) and it sees the ones the lane passed up (`➡ to planner`): `status-digest` from the project root prints `Hotfix: 2 pending · 1 in progress · 3 in review · 1 to planner` and, when a `➡` row has no wave yet, `to planner, no wave yet: H-004`. The planner turns such a finding into a NEW wave with the usual publish and records it with `hotfix-log wave H-004 W7`. It never fixes code.

## 13. The originals and the dev panel (0.29)

In an explicit plan the original clones (`<root>/<repo>`) stay on their default branch, clean and equal to `origin`: the owner reviews there by hand. Two things keep that true.

**The guard (rule O1 of `main-thread-guard`).** It denies any change to an original: Edit, Write, MultiEdit and NotebookEdit on its files, and Bash that writes to it (redirects, `tee`, `rm`, `mv`, `cp` and `rsync` into it, `sed -i`, and git that writes).
On an original only the known read commands of git pass (`status`, `log`, `diff`, `show`, `blame`, `ls-files`, `rev-parse`, `stash list`, and the like), plus two more: `git fetch` without a refspec that writes a local branch (`git fetch origin` passes, `git fetch origin main:main` is denied) and
`git pull --ff-only` of the default branch (`git pull --ff-only` and `git pull --ff-only origin main` pass; `git pull --ff-only origin <other branch>` and a `pull` without `--ff-only` are denied). A git subcommand the guard does not know is denied. It binds the main thread AND every sub-agent, and `modo directo` or the call
counters do not lift it. The shared brain behind each `ai-brain` link stays writable. It is active only when the plan is explicit, no dev is on Workspace `main` and no 🔄 wave is stamped at the project root (such a wave still runs in the originals, §14); a single implicit session works in the originals as ever and is never blocked.
It fails open and silent on any error, and it does not touch the owner's own terminal: git commands the owner types there are never stopped.

**It does not stop the plugin's own scripts.** The guard judges the command a session types, not the git calls a script makes inside. So `session-workspace` (also `--return-originals --apply`, which switches an original to its default branch) and `status-digest` run from any session while the guard is active: no step of §14 needs the owner's terminal.

**Limits of the guard (the one place that lists them).** It does not see:
- a program that writes without a recognisable write verb: `make`, a build tool, a script that writes files into an original. The panel shows the result afterwards (`dirty`);
- variables and aliases: `D=<original>; git -C "$D" commit …` or `alias g='git -C <original>'; g commit …` are not expanded;
- a project whose repos folder is not called `projects/` and whose plan has no `Root:` line: the guard cannot tell which folders are originals, so nothing is protected. Add the line to `execute.md` §5 (`> **Root:** ../../repos`, relative to the brain) and the originals are covered.

**A dev already `own` with uncommitted work left in an original.** The guard then denies the session's own writes there, and `--return-originals` skips that original (`skipped: … uncommitted change`). The owner commits that work from their own terminal (the guard does not stop it) and pushes it; or, until the original is clean,
the dev's row goes back to Workspace `main` (the plan is then legacy again: one warning, the guard off) and the move of §14 is repeated once the original is clean.

**The panel: `status-digest --brain <docs_dir> --devs`.** Read-only, the same from any folder (project root, a dev folder, the planner's), never fetches (the age it prints is that of the last fetch) and writes no file. It prints, in order:

- `ALERT <repo>: …` lines first, one per original that is off its default branch (`on feat/x, default is main`), dirty (`dirty 2`, with `(1 hidden from git status)` for changes hidden by assume-unchanged or skip-worktree; untracked files count), ahead of `origin/<default>` (`ahead 1 of origin/main`), or without `origin/<default>` (`no origin/main, cannot compare`).
  Behind origin is information, not an alert; stashes and other local branches with commits on no remote are information on the row (`stash 1 · 1 local branch with commits on no remote (newest 5s)`), never an ALERT. An original that a 0.28 `main` dev works in (`in use by <dev>`) raises none;
- `DEVS <n>`, and `MR: not checked (<why>)` once when the forge CLI (`gh` for a GitHub remote, else `glab`) is missing, not logged in, offline or late;
- per dev, in plan order: `[acme-dev1] W3 🔄 phase b · handoff w3-b 2026-12-16 10:02` (or `next W5 · not started`, `no handoff`), then one line per repo: branch · uncommitted · unpushed (`(no upstream)`) · stash · MR of that branch · fetch age · last commit
  (`folder not created`, `<repo>: missing from the folder` or `unreadable (<why>)` when something is wrong). The MR is looked up only for a dev's branch other than the default one, and a GitHub pull request from a fork is ignored;
- `ORIGINALS`, one line per original: branch · clean or `dirty n` · equal to, behind or ahead of `origin/<default>` · fetch age · stash and local-branch information. No MR is looked up there.

`--json` carries the same data; `--no-git` skips git and the forge (each repo then reads `git off`). The planner runs it when it wants to know what each dev is doing; an ALERT is the sign that something wrote to an original (a 0.28 session, the owner by hand, or a program the guard cannot see).

## 14. Migration 0.28 → 0.29

What moves: Dev1 leaves the originals for its own folder `<root>/<project>-dev1/`, the planner stops cloning code and opens at the project root, and the originals go back to their default branch. Devs that already have an own folder (Dev2, …) do not move. A 0.28 plan keeps working until each step is done, with one warning; nothing is lost if you stop between steps. In the plan below `acme` is the project and `<brain>` its brain folder (each session knows the path; paste the texts as they are).

**Who runs what.** The sessions run every command; the owner only says OK. The owner keeps four things nobody else can do: update the plugin, restart or open sessions, accept the trust dialog of a new folder, and give the OK. Each command that changes something has a dry run first: the session runs it, shows the output and waits for the owner's OK before it adds `--apply`.
The guard does not stop these scripts (§13). The text after each session step is what the owner pastes.

**Lowercase first.** A plan from 0.28 has capitalized names (`Acme-Dev1`); this section writes them lowercase. After step 2 and before step 3, rename each lane first (§16): `--migrate` refuses a capitalized row, and so does a `--create` that would make a new folder, with `error: new lanes must be lowercase: rename the row first with session-workspace --brain <brain> --session <name> --rename-lower`.

1. **Owner.** Run `claude plugin marketplace update adcm` and `claude plugin update adcm-toolkits@adcm`, then restart the planner session and Dev1's session (the new scripts and the guard load when a session starts). Nothing else is typed by the owner from here on.
2. **Planner (the 0.28 planner session, or the main session).** Paste:
   > Prepare the 0.29 move of this project (sessions.md §14, step 2). Publish or finish your plan draft, renovate the brain and check the plan. Do not touch the Dev1 row.

   It does three things, in this order:
   - **Publish or finish its draft.** The move edits the Dev1 row of the Sessions table, the environment row and the prompts of Dev1's waves. A planner draft that is committed and not published conflicts with that when it touches the same row or the one next to it: the planner's next sync stops with `brain-lock: conflict with origin/main in: execute.md. it is in the older unpushed commit <sha>, left in place; nothing pushed` (exit 3, nothing is lost). So the planner publishes its draft (`session-plan --brain <planner brain> --publish -m "<message>" -- <files>`, §12) or, only when the owner says to drop it, saves it with `git -C <planner brain> diff @{u} > <file>` and runs `git -C <planner brain> reset --hard @{u}` (`brain-lock sync --discard` does not drop a commit, only uncommitted changes).
     Either way `git -C <planner brain> log @{u}..` must print nothing before the move. A draft that is only edited, not committed, in the shared brain's working tree may stay: the move leaves it out of its commits and keeps it in the tree.
   - **Renovate the brain** with "Renueva el brain al protocolo vigente" and commit it (`brain-lock --brain <brain> commit -m "docs: renovate 0.29.0" --push -- <the files it changed>`).
   - **Check the plan.** `session-plan --brain <brain> --check` prints, besides its summary line, one extra warning per legacy name (`legacy session name '<name>': rename it with session-workspace …`) and this one: `session acme-dev1: Workspace main is the 0.28 model: move it to its own folder (Workspace own, own environment row) and open the planner at the project root` (exit 0). Nothing else changes yet.
3. **Dev1's session.** First rename each lane (§16), one at a time, from the project root with that lane's session closed, with the owner's OK; Dev1 has no folder yet, so only the brain changes for it. Then paste:
   > Move yourself out of the original clones (sessions.md §14, step 3). First leave every original you use clean: commit your work, push the current branch of each repo (no `--force`), apply or drop any stash. Do not switch branches and do not close your wave. Then run `session-workspace --brain <brain> --session acme-dev1 --migrate` (a dry run), show me its output and wait for my OK. Only then run it again with `--apply`, and after it ends stop working in the original clones.

   The dry run prints six steps and changes nothing (exit 0), or it ends with `refused: <repo>: <what is missing>` lines and `migrate acme-dev1: refused, nothing was changed.` (exit 1): "When `--migrate` refuses" below says what each line needs. After the OK, `--apply` does the move, in this order:
   it creates `<root>/acme-dev1/` with a full clone of every repo on the SAME branch and commit as its original (and checks them); it changes the Dev1 row (Workspace `own`, an environment row with the next free shift pair: the shifts of the other devs do not change) and stamps its ☐ and 🔄 prompts for the new folder (the SESSION and ENV lines and the repo paths; the PLAN line and the claim stay).
   The script commits and pushes the brain itself, in up to three commits (`brain-lock`, exit 75 when the lock times out): the README row of the folder (`docs: workspace row for session acme-dev1`, only when the row is new), the plan row (`docs: move session acme-dev1 out of the original clones (Workspace own, dev shift <n>, stack shift <n>)`) and the stamp (`docs: stamp the prompts of session acme-dev1 for its own folder`).
   The script never commits, pushes, stashes or moves anything in the originals. It ends with `done: acme-dev1 now works in its own folder.` (exit 0), the folder to open, what stays behind in the originals (old local branches, git-ignored content outside the folders recognised by name as dependencies, caches or build output, linked worktrees) and a reminder that the local database of the new project id starts empty. Run again after an interruption, it finishes the missing steps: it fetches `origin` first, moves a dev clone only by fast-forward and only when that clone is clean and holds no commit of its own (work already done in the dev folder is never reset: it stops and says so, and says whether the plan row is already written); the dry run of a re-run fetches and checks the same and announces the same stop. On a dev that is already own, with nothing stamped at the project root and no prompt left to stamp, it says `nothing to move` and exits 0; a dev that is own but still has unstamped ☐ prompts goes on to step 5 without steps 1 to 3 as a condition: a clone whose original is still on the same branch follows it by fast-forward, a clone that cannot is a `note:` (not a stop), and a clone whose original is on another branch (already returned) is left as it is, its branch never switched.
4. **Owner.** Close the old Dev1 session (the guard now denies it any write in the originals), open `<root>/acme-dev1/` in Claude Code as a new session, accept the trust dialog once, and paste:
   > Resume your wave in this folder: run `status-digest --brain <brain>` (its PHASE line) and then `status-digest --brain <brain> --prompt`. If your local stack ran on the base ports, restart it with the shifts of `.session-env`.
5. **Planner, at the project root.** The owner opens a planner session at the project root (the folder that holds the brain and the repos), not in `<root>/acme-planner/`, and pastes:
   > Finish the 0.29 move (sessions.md §14, step 5). Run `session-workspace --brain <brain> --session acme-planner --repair` (a dry run; show it, and with my OK run it again with `--apply` if it names a change), then `session-workspace --brain <brain> --session acme-planner --refresh`, then `session-plan --brain <brain> --check` and `status-digest --brain <brain> --devs`.

   `--repair` lists each code clone of the old 0.28 planner folder as `safe to delete` or `NOT safe to delete: <why>` and deletes nothing: the planner reports them and the owner decides. `--refresh` fast-forwards the clean originals and leaves the others as they are, with the reason. `--check` has no 0.28 warning left. `--devs` shows Dev1 in its folder; until step 6 the originals Dev1 used still show an `ALERT` (`on <branch>, default is <default>`).
6. **Planner, with the owner's OK.** Paste:
   > Put the originals back (sessions.md §14, step 6). Run `session-workspace --brain <brain> --return-originals` (a dry run), show me its output and wait for my OK; then run it again with `--apply`.

   `--return-originals` needs no `--session`. It refuses (exit 1) while the plan has a dev on Workspace `main` or a 🔄 wave is still stamped at the project root. Per original, the dry run prints `would pull --ff-only` (already on the default branch), `would switch from <branch> to <default> and fast-forward it`, or `skipped: <reason>`; `--apply` prints `switched from <branch> to <default>; up to date` or `up to date`, each with ` · stays in the original: <old local branches>; a stash (<n>)` when there are any. It never deletes a branch, a stash or a file. The dry run announces the switch; the apply can still report afterwards that the default branch has diverged or that a submodule is left to update. Exit 0 when every original is back; exit 1 when one was skipped
   (`return-originals: some originals were skipped (see above); nothing was deleted`): "When `--return-originals` skips" below says what to do. From then on the guard is active (no dev on `main`, no 🔄 wave at the root).
7. **Planner.** `status-digest --brain <brain> --devs` once more: no ALERT, every original `<default> · clean · equal to origin/<default>`, and `session-plan --brain <brain> --check` clean.

**When `--migrate` refuses.** Only the CURRENT branch of each original has to be on `origin`, the remote the dev folder is cloned from. The message names the repo and what is missing; the script never moves uncommitted changes. In Dev1's session, per line:
`uncommitted change: <file> (commit it)` (untracked files and changes hidden by assume-unchanged or skip-worktree count; commit them, or discard them on purpose) · `N stash(es) (apply or drop them …)` (a stash does not move: `git stash pop` and commit, or `git stash drop`; the check refuses on any stash) ·
`N commit(s) of the current branch are not on origin (push them: git push origin <branch>)` (a commit that only another remote has still refuses) and `branch <b> is not on the remote (push it: git push -u origin <b>)` · `a merge is in progress (finish or abort it)` (also rebase, cherry-pick, revert, bisect) · `HEAD is detached (check out a branch)` · `no remote origin`. Old local branches never refuse: they are listed as `stays in the original: <branch> (N commits on no remote)` and stay there.
Then repeat the dry run. If Dev1 cannot reach that state now, stop: it keeps working in the originals under 0.28 rules, the plan keeps its warning, the guard stays off, and the planner can still use `--devs`, `--status` and `--refresh`.

**When `--return-originals` skips.** An original on another branch moves only when it is clean, nothing (merge, rebase ...) is in progress and the commits of its current branch are on `origin`; otherwise the line reads `skipped: on <branch>, not switched: <what>` (uncommitted changes, commits not on origin, a merge in progress). It also skips when the default branch is checked out in a linked worktree (`branch <default> is checked out in the linked worktree <path>`), and when the fetch fails. A stash or an old local branch is only information (`stays in the original`) and never stops it. An original already on its default branch with uncommitted changes reads `skipped: dirty`.
A git-ignored file is not expendable: `git switch` and a fast-forward overwrite one when the branch they move to tracks that path. Before any move the script fetches (the dry run too, so both say the same) and looks up on disk every path that tree has and the index does not (never through `git status`, so a case-only or NFC/NFD spelling of the name is found too); a file with different content, a directory where that tree has a file, or a file or symlink where it needs a directory reads `skipped: would overwrite the git-ignored file <path>: move or rename it first`, and a file with the same content reads `skipped: the git-ignored file <path> is in the way (same content as <branch>): delete or move it first`; nothing in that repo changes and the exit is 1. Move or rename the file (outside the repo, or to a name the branch does not track), then run the dry run again. A tracked file renamed only by case is not a clash. `--refresh` applies the same rule to the originals and to the brain clone (`skipped: ...`); a fetch that passes the remote time limit skips or stops with its reason (the limit applies to the originals, the alignment of the dev folder and the check of the brain clone; not to a legacy `--refresh`, to `brain-lock`'s own fetch or to a first clone). The originals and the dev clones merge exactly the commit that was checked; the brain clone is synced by `brain-lock`, which checks the commit it writes. Git's own `--no-overwrite-ignore` is used as a second barrier wherever the installed git supports it, and submodules are not recursed into (the barrier does not reach inside them).
What to do is in §13 (a dev already `own` with work left in an original): the owner commits it from their own terminal, then the planner runs the dry run again.

**What happens to the 0.28 planner folder.** `<root>/acme-planner/` held clean clones of every repo plus the brain clone `<root>/acme-planner/<brain>`. The brain clone stays and keeps being the planner's draft clone; the code clones are no longer used. `--repair` (step 5) lists each as `safe to delete` or `NOT safe to delete: <why>` (unpushed commits, a stash, dirty or ignored content, a commit held only by a local tag) and deletes nothing: the owner deletes the safe ones by hand, and looks at the others first. A planner that never existed in 0.28 runs the steps of §12 instead. Dev1's old clones are the originals themselves: they are not deleted, only returned in step 6.

**New plans** start in the 0.29 model: Dev1 is `own` from the start, the originals are never a dev's workspace, and the shifts begin at 100/1000.

## 15. Hotfix lane (0.30)

A third kind of session, next to the devs and the planner, for findings that arrive outside any wave: something the owner or the people who use the platform report. One folder with the same repos as a dev and nothing planned; each finding ends in a small MR against the base branch, assigned to the Reviewer. It needs no wave-map row, no §7 prompt, no `PLAN` line, no audit seal and no claim, and Claude never merges. Out of scope: a production branch, tags, carrying a fix between branches, deployments, deadlines, intake from other systems, more than one hotfix session per project, and a project with no Sessions table (the lane needs the 0.29 model: planner at the root, sessions in subfolders; `session-plan --check` says what is missing). Devs keep sending what is outside their wave to their handoff.

**Declaration.** A row of `### Sessions` with Workspace `hotfix` and its row in `### Session environment` (the row is mandatory):

```
| acme-hotfix | all | hotfix | acme-hotfix |
| acme-hotfix | 9 | 900 | 9000 | acme-hotfix |
```

One cell per column of each table (a table with a Goal column takes `Hotfixes` after the name). Default name `<project>-hotfix`; it matches the session-name rule, does not end in `dev<N>` and is not the folder of an original clone. `Repos` is `all` or bare folder names, at least one. Environment: Dev **9**, shifts **900** and **9000**, project id `<base>-hotfix` (a plain identifier, as §2 requires); when 9 is taken the next free number upward, and both shifts are non-zero and unique like any session's. The existing devs' shifts do not change and the base ports stay the originals'. `session-plan --check` errors name the broken rule: more than one hotfix session, a name that ends in `dev<N>`, a wave assigned to it (`a hotfix session takes no waves`), no environment row or a zero shift, a repeated Preview. It is not counted in `Max sessions`, has no milestone and no lane in `plans.html`; `session-plan --json` carries it under `hotfix: {id, repos, all, preview, env}` (null without one) and keeps `sessions` and `waves` dev-only. A planner needs a dev session OR a hotfix session, so a project can be left with the planner and the lane only; rule O1 of the guard (§13) stays active then and the originals stay untouchable. `env-census --table` keeps the hotfix row and takes its numbers into account; when the plan has the Sessions row but no environment row it proposes the default one (Dev 9, shifts 900 and 9000, `<base>-hotfix`, or the next free number upward), so the row can be pasted instead of typed; `env-census --expect-zero --root <root>/<Session>` knows its folder.

**The log.** One file per project, `hotfixes.md`, always at the documents root, one rule for every command: `--brain` is the folder you give `session-plan`. A brain with modules (`<docs>/modules/<m>/`) still has ONE log, at `<docs>/hotfixes.md`: pass `--brain <docs> --module modules/<m>`, or `--brain <docs>/modules/<m>` (what a session's `ai-brain` link may point at), which infers the module; `--module` takes the `modules/<m>` form and must agree with the folder, and the module only says which plan to read. A folder counts as a module only when `<docs>/modules/<m>` itself holds `task.md` or `execute.md`, `<docs>` is a documents folder and both sit in the same git work tree (the outermost such `modules` wins, matched whatever the case on disk); a `modules` folder anywhere else in the path is just a name, and the folder you pass is the root. A folder with no `task.md`, `execute.md` or `modules/` (a module folder with no plan included) is refused (exit 6), and `init` refuses when another `hotfixes.md` exists above or below the documents root. The file is written only by `hotfix-log`, never edited by hand, and must not be git-ignored (a write refuses naming the rule that ignores it). A row per finding:

```
| ID | Finding | Reported by | In | Repos | Branch | MR | State | Note |
| H-001 | Quote total omits the VAT line | client | 2026-12-19 | acme-web | hotfix/H-001-quote-total-omits-the-vat-line | acme-web!87 | 👀 in review |  |
```

IDs are consecutive and never reused, computed under the brain lock on the confirmed text. The finding is free text (`|`, newlines, backticks and 2 000 characters are kept; the table keeps one line and the full text goes to the `## Details` block under the ID); the branch slug is always safe. States:

| State | Glyph | Meaning |
|---|---|---|
| pending | ☐ | reported, nobody on it |
| in progress | 🔄 | taken: Repos and Branch set |
| in review | 👀 | MR(s) open (one per repo; the MR cell takes several: `web!87, api!45`) |
| closed | ✅ | every MR merged (the date goes in the Note) |
| to planner | ➡ | too big for the lane; the Note says why, and `→ W7` once the planner made it a wave |
| discarded | ✖ | could not be reproduced or the owner dropped it; the Note says why |

A reopened row (👀 or ✖ back to ☐) keeps what it had in its Note as `(was <branch> · <MRs>)` and the next `take` of it gets the branch with `-2` (then `-3` …), so nothing is reused. `(was ` is the script's own marker: text you type that contains it is stored as `[was ` (the words stay).

**Commands.** Launcher `hotfix-log` (without the plugin: `python3 {{skill_dir}}/templates/hotfix_log.py`). The global options go BEFORE the command: `hotfix-log --brain <docs_dir> [--module M] [--root DIR] [--session NAME] COMMAND`. Your session is read from the folder you stand in (`<root>/<Session>/…`, or the project root for the planner); `--session` names it when the cwd does not. `list` only reads the working copy of the brain (it does not sync); every write, `sync` included, brings the brain up to date first.

| Command | Does | Who |
|---|---|---|
| `init` | creates the empty log (no-op when it exists) | planner, hotfix |
| `add --finding TEXT [--by WHO] [--detail TEXT \| --detail-file PATH]` | a ☐ row; prints its ID | planner, hotfix |
| `take ID --repos a,b` | ☐ → 🔄, sets Repos (from the session's repos) and the Branch `hotfix/H-NNN-<slug>`; the Branch is read with `list --json` | hotfix |
| `review ID --mr REF [--mr REF …]` | 🔄 → 👀; REF is `repo!N` (GitLab) or `repo#N` (GitHub), repo one of the row's | hotfix |
| `close ID` | 👀 → ✅ by hand | hotfix |
| `to-planner ID --note TEXT` | ☐ or 🔄 → ➡ | hotfix |
| `wave ID W` | a ➡ row gets `→ W`; W must be a wave of the plan | planner |
| `discard ID --reason TEXT` | ☐, 🔄 or 👀 → ✖ | hotfix |
| `reopen ID --note TEXT` | 👀 or ✖ → ☐ | hotfix |
| `sync [--dry-run]` | reads the forge (`gh` or `glab`, asked in the hotfix session's clone of each repo) for every 👀 row: all MRs merged → ✅; one closed unmerged → ☐ with a note; a forge that does not answer leaves the row as it is | hotfix |
| `list [--state S] [--json]` | read only | any session |
| `prompt [--json]` | prints the lane's standing prompt, resolved (LAUNCH line, blank, text fence; `--json`: `name`, `launch`, `prompt`, `cwd`, `brain`, `module`, `log`, `repos`; 0.31); read only | any session, from any folder |

A dev session is refused with the reason (its findings go to its handoff). `prompt` in a plan with no hotfix row exits 6 (`--json` prints `null`); with no `hotfixes.md` it still prints the prompt, plus a line asking for `hotfix-log init`. Exit codes: 0 done · 1 git or the forge failed or offline (the commit stays local and clean; the next write pushes it) · 3 conflict after one retry · 4 verification failed · 6 refused (session not allowed, invalid state change, unknown ID, malformed or uncommitted file, a documents folder it cannot place, `hotfixes.md` ignored by git, lane not open) · 64 usage (also a `--brain` folder that does not exist) · 75 brain lock timeout (`HOTFIX_LOG_LOCK_TIMEOUT` seconds sets the wait).

**Where it writes.** Each session runs the script in its own copy of the brain: the hotfix session in the shared brain (the `ai-brain` link of its repos), the planner in its draft clone. A write syncs, commits ONLY `hotfixes.md` (HEAD's text plus its own edit, so another session's uncommitted hunk never travels), pushes under the lock and leaves the tree clean; if it fails halfway it undoes its change. Two writers at once both get in, with different IDs. A row in the working copy that the committed file lacks, or a row a command targets that differs from the committed copy (a hand edit or an interrupted write), makes the write refuse with exit 6 and leaves the file as it is; a malformed file refuses naming the line and never renumbers. `session-plan --publish` ignores `hotfixes.md` (a change of it upstream never refuses a publish, the seal and the `PLAN` fingerprints do not measure it) and refuses it in PATHS (`written only by hotfix-log`).

**If a write was interrupted** (a killed command, a hand edit), the next write refuses with exit 6 and prints, for instance:

```
hotfix-log: hotfixes.md:10: row H-009 is not committed (hand edit or an interrupted write): the line is still in the file, copy it if you need it, then restore the file with `git -C <documents root> checkout -- hotfixes.md` (or remove the line) and run the command again
```

(`differs from the committed copy` instead of `is not committed` when the row exists but was edited.) Copy the line if it holds something that matters, run the `git checkout` command exactly as printed (it is the brain's own repo), then run the command again; the finding is dictated again or added again, the IDs stay consecutive.

**Opening the lane (the planner does it; the owner runs what clones).** From the planner session:
1. In its clone of the brain, add the two rows above to the `### Sessions` and `### Session environment` tables of `execute.md` §5, then `session-plan --brain <planner brain> --check` (clean) and `session-plan --brain <planner brain> --publish -m "docs: open the hotfix lane" -- execute.md` (PATHS are relative to the `--brain` folder: with a brain of modules and `--module modules/<m>` write `modules/<m>/execute.md`). After adding the Sessions row, `env-census --brain <planner brain> --table` prints the environment row to paste. The rows touch no wave, so a sealed plan stays sealed; an unaudited plan is refused as always (audit and seal first).
2. The owner runs, with `!`: `session-workspace --brain <docs_dir> --session acme-hotfix --create` (the dry run) and then the same with `--apply`. It clones every repo into `<root>/acme-hotfix/`, links `ai-brain` in each (to whatever the originals' link points at: a module folder in a brain of modules), writes `.session-env` (`SESSION_DEV=9`, shifts 900 and 9000, `SESSION_PROJECT_ID=acme-hotfix` and, since 0.31, `SESSION_KIND=hotfix`, `SESSION_BRAIN` and `SESSION_MODULE`) and `SESSION-ENV.md`, links the memory and commits the README row. It also writes `model` and `effortLevel` in `<root>/acme-hotfix/.claude/settings.local.json`, taken from the LAUNCH line of `templates/hotfix-prompt.tmpl` (a value already there is never overwritten). And it registers the folder in `~/.config/adcm-toolkits/hotfix-lanes.json`, the list of lanes the session-start hook trusts (below); `--remove --apply` unregisters it.
3. `hotfix-log --brain <planner brain> [--module modules/<m>] init` creates and pushes the empty `hotfixes.md` at the documents root (without it every other write exits 6 with `no hotfixes.md in the brain: run `hotfix-log init` first`). The hotfix session itself passes `--brain <its folder>/<repo>/ai-brain`, the link, whatever it points at; it reads the planner's rows after its own `sync`.
4. The owner opens `<root>/acme-hotfix/` in Claude Code, accepts the trust dialog once and dictates a finding; nothing is pasted. The planner can also add findings with `hotfix-log add`.
Existing brains get `hotfix_log.py` and its launcher with `brain-renovate`; the lane is never created by a renovation.

**How the session gets its prompt (0.31).** The plugin's SessionStart hook `scripts/hotfix-lane-start.py` runs when a session starts (startup, clear or compact). It walks up from the folder the session opens in to `.session-env` and acts only when that file says `SESSION_KIND=hotfix` and the folder is a registered lane: it then adds the resolved prompt of the registered brain (and module) as context. In a dev folder, the planner root or a project with no hotfix row it adds nothing. With no `hotfixes.md` it adds a line asking for `hotfix-log init`. It never fails the session start. The session, module and repo names and the folder and brain paths are checked against a safe character set (letters, digits, `. _ / ~ -`) before anything is injected, and a lane whose paths fall outside it gets a one-line notice to run `hotfix-log … prompt` by hand. Session and module names are bounded to 100 characters and repos to 50 of 100.
- **The lane registry.** `~/.config/adcm-toolkits/hotfix-lanes.json` belongs to the user and lives outside every repository, so a clone can bring a `.session-env` and a brain but not an entry here: `{"version": 1, "lanes": {"<lane folder>": {"session": …, "brain": …, "module": …}}}`, folder 0700, file 0600. Only `session-workspace` writes it: `--create --apply` and `--repair --apply` add or update the lane, `--remove --apply` unregisters it, `--status` says when the lane is missing or its entry differs. The hook trusts a folder only when its real path is listed with the same session, brain and module as its `.session-env`, and only when the registry is a regular file of the current user that group and others cannot write; otherwise it adds one fixed line. A lane copied or moved to another machine or another path needs `session-workspace --repair --apply` there once. A registry that cannot be read is never overwritten: fix or delete it, then run `--repair --apply` for each lane. The registry is rewritten without a lock, so run the repairs of several lanes one after another; `--status` shows a lane that is not registered, and running its repair again restores it.
- **One source.** `hotfix-log --brain <docs_dir> [--module modules/<m>] prompt` prints the same text, rendered by the same `hotfix_data` function of `prompts-regen.py` that fills the Hotfix block of `prompts.html`, so page and command cannot differ.
- **Model and effort.** A hook cannot run slash commands, so the LAUNCH line is not typed: the lane folder's `.claude/settings.local.json` carries `model` and `effortLevel`. They apply when the session is opened at the lane folder itself; opened inside one of its repos, the prompt is still added and shows its LAUNCH line, and the owner sets model and effort by hand.
- **Fallback.** If the hook did not run (plugin loaded late), a phrase such as «hotfix: …», «arregla esto: …» or «anota y arregla» inside a registered lane folder makes the session run `hotfix-log --brain <brain> [--module <module>] prompt`, with the brain and module of that folder's entry in `~/.config/adcm-toolkits/hotfix-lanes.json` (never of its `.session-env`), and follow its output. In a folder that is not listed there, or after the hook said so, the session does not run the lane procedure or `session-workspace`: it asks the owner, if the folder is theirs, to run `session-workspace --brain <docs_dir> --session <id> --repair --apply` and open a new session. The Hotfix block of `prompts.html` stays as reference and fallback; regenerate the page from the shared brain (never the planner's clone) with `prompts-regen <wave ids> <prompts.html> --brain <docs_dir> [--module modules/<m>]`.

**Lanes created with 0.30.0.** The folder is not recreated. After updating the plugin and restarting, per project: `renovate-check --brain <docs_dir> --copy-scripts` (the brain copies of `prompts-regen.py` and `hotfix_log.py` changed), then `session-workspace --brain <docs_dir> --session <project>-hotfix --repair` (the dry run) and the same with `--apply` (the repair also registers the lane in `~/.config/adcm-toolkits/hotfix-lanes.json`; until then the hook adds only its fixed line or nothing), then regenerate `prompts.html` once (a page with a Hotfix block reads STALE under `prompts-regen --check` until then; a page without one is unchanged). A brain with no hotfix row changes in nothing.

**The prompt (`templates/hotfix-prompt.tmpl`).** `prompts-regen` renders it, LAUNCH apart from the copyable body. The main session of the lane orchestrates (it decides and delegates; an `adcm-toolkits:executor` writes the code). Per finding: check `pwd` is the session's folder → `sync` and `list` → `take` → size filter (not a defect, a design decision, or more than one module → `to-planner`, tell the owner, stop that finding) → branch `hotfix/H-NNN-<slug>` from `origin/<base>` just fetched, in each repo of the row → reproduce first (a failing test or documented steps; without it ask the owner for data once, then `discard` with the reason) → the executor with files limited to what the reproduction points at, the test that failed now passing → risk filter (money, permissions or access, data or migrations, or MORE THAN 8 FILES: one `adcm-toolkits:auditor` (Opus) before the MR; otherwise no audit and no simplify pass) → MR against the base branch assigned to the Reviewer, with the finding, the reproduction, the fix and the test output (frontend: the `mr-evidence` screenshots), then `review` → the next finding WITHOUT waiting for the merge (the rule of one open MR per session does not apply here; a finding that touches the files of an unmerged hotfix waits ☐) → on requested changes the same branch, `git rebase origin/<base>` and `--force-with-lease` when the base moved → the usual close with the «Para ti» list. It never merges and never edits the plan: what needs planning goes up with `to-planner`. A write refused for a hand edit or an interrupted write (exit 6, `is not committed` / `differs from the committed copy`) is quoted to the owner, never fixed by hand; offline (exit 1) it goes on.

**Seen from outside.** `status-digest` from the project root adds `Hotfix: 2 pending · 1 in review` (and ` · folder acme-hotfix not created` until the folder exists); inside the hotfix folder it prints `HOTFIX [acme-hotfix] findings: …` and the open rows (id, state, MRs or repos, finding); `--devs` adds the session's entry `[acme-hotfix] findings: …` with its repos (`folder not created` while it is missing). A plan with only the planner and the hotfix session (no devs) works. A log it cannot read shows `ALERT hotfixes.md …` and the digest goes on; a folder that is not the plan's hotfix session shows `HOTFIX folder … is not a session of the plan`. `main-thread-guard` treats its folder as any session folder (writable) and never counts it as a dev when it looks for legacy plans.

## 16. Renaming a lane to lowercase

**Who runs what.** A session runs it, the owner gives the OK. Close the lane's Claude session first. Run it from the project root, never inside the lane folder; `<brain>` is the shared brain, never a clone inside the lane.

1. **Session.** `session-workspace --brain <brain> --session <Name> --rename-lower` is the dry run and writes nothing. It prints `rename-lower: Acme-Dev2 -> acme-dev2 (plan only: add --apply)`, one `would ...` line each for the folder, each brain document, the commit and the lane's `--repair`, then `rename-lower: nothing was written; add --apply` and `next:`.
2. **Session, with the owner's OK.** Show the dry run, wait, then run the same command with `--apply`: the same lines without `would`, the repair's output, `rename-lower: done`, `next:`.
   - The brain is synced before anything moves. It gets one commit, `docs: rename session <name> to lowercase` (HEAD plus the rename; uncommitted drafts stay out), pushed. With modules, run once per `--module`; the command the tools suggest then carries `--module <m>`.
   - Rewritten: Session cells, `SESSION: <Name>` lines, `--session <Name>` / `--session=<Name>`, the README row and `projects/<Name>`, `~/…/<Name>` and absolute `<root>/<Name>` paths (a bare `projects/<Name>` also as a branch name, `git push origin projects/<Name>`).
   - Left for a manual edit: `../projects/<Name>`, `./projects/<Name>`, a quoted `--session "<Name>"` and remote specs (`git@host:projects/<Name>/…`). The rename refuses when any of the brain's `task.md`, `execute.md`, timeframe plan (`plan-timeframe.md` / `timeframe-plan.md`), `qa/plan-audit.md` or `README.md` is not UTF-8 in the working copy, the git index or HEAD, even if it does not name the lane: `<file> is not UTF-8: convert it (and git add it if it is staged) first`.
3. **Owner.** Open Claude Code in the renamed folder (a planner of the current model: the project root) and accept the trust dialog once. Paste a fresh prompt (`status-digest --brain <brain> --prompt <wave>:<phase>`): one copied earlier is stale. Run `prompts-regen` if the prompts page shows the old name. The planner's `--refresh` brings the change to its clone.

**What is kept.** Claims, uncommitted and unpushed work, project ids (the local databases). Lanes are full clones, not git worktrees.
A linked worktree created INSIDE a lane clone must be repaired after the rename on a case-sensitive disk with `git -C <lane>/<repo> worktree repair <path of the worktree>` (the files are intact).
The plan-audit seal stays valid: rows of `qa/plan-audit.md` that were current before the rename get the new `execute.md` hash in the same commit, stale rows stay stale. A claimed wave stays claimed, but its `PLAN` fingerprint changes (a fingerprint already out of date stays so), so a prompt pasted before the rename is stale.

**No folder.** A lane with no folder (a 0.28 dev on Workspace `main`): only the brain changes, and a line says the folder, lane-local files and registry steps are skipped.

**0.28 order.** Rename first, then `--migrate` (§14). On a capitalized row, `--migrate` and a `--create` that would make a new folder refuse with `error: new lanes must be lowercase: rename the row first with session-workspace --brain <brain> --session <name> --rename-lower`.

**After a crash or a failed push,** run the same command again: it finishes a `.<name>.rename-lower-tmp` folder, a folder or brain left half done, or an unpushed commit. A second run after a complete one prints `rename-lower: nothing to rename (<name> is lowercase and nothing is stale)` (exit 0).

**Refusals** (the dry run too, nothing changed): an unknown session; a name with no valid lowercase form; two rows or two folders that differ only by case; a leftover temp folder next to the lane folder; the current directory or `--brain` inside the lane; a lane path that is a link, a file or a git clone; plan errors (`session-plan --check`); an implicit plan; one of the brain documents of step 2 not UTF-8. Also with `--apply`, nothing renamed: a brain that cannot sync with its upstream (offline or a conflict); a brain still behind its upstream after the sync, because an uncommitted draft holds it back (`the brain is behind its upstream: commit or drop the draft in <file(s)> first; nothing was renamed`).
