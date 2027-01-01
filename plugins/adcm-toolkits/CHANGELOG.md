# Changelog — adcm-toolkits

## 0.34.0 — 2026-12-31

Minor bump: an `mr-reviewer` skill that reviews one merge request or pull request on request, and every session end closes with its links block. The review is new and opt-in; the links block comes from the plugin's own `session-links` hooks after an update and a restart, with nothing to copy per project; the prompts line in the prompt text reaches an existing brain through a renovation and the refreshed `artifact-guard` hook.

- **Added: `mr-reviewer` skill.** It reviews one GitLab merge request or GitHub pull request when asked: a script fetches it into a pack, an Opus agent reads the code, the intent, the evidence and the repository's rules, and on risky changes a second agent tries to refute the findings. The review is static, it never merges, and it publishes comments or approves only on the owner's answer.
- **Added: review after the merge.** `mr-review fetch --force` also takes an already merged request: the rule files are read at the commit its diff starts from, never at the target's tip, and it can be commented but never approved.
- **Added: `reviewer` agent.** Opus, with Read, Grep, Glob, Bash and Write (for its findings file inside the pack); it never publishes, approves or runs the change.
- **Added: `mr-review` launcher.** `fetch`, `findings`, `verdicts`, `report`, `post` and `approve`; `post` and `approve` change the forge only with `--write`. A rate-limited call (HTTP 429, or GitHub's rate-limit 403) waits and is retried, at most 10 waits per command and 10 minutes of waiting in total.
- **Added: `mr-review` host and token rules.** It calls only gitlab.com, github.com, the host of a git remote or a host with a stored CLI login; any other needs `--trust-host`. Token variables are not passed to a host they do not belong to, and `ffmpeg` gets none.
- **Added: binaries are never approved unseen.** Each binary is listed as not reviewed and approval is refused unless it is a verified image or video; a binary with a source extension, a Git LFS pointer and a renamed binary count too. An empty file or a mode-only change is not a binary; an added file with content and an empty diff makes the review partial.
- **Changed: `mr-review` limits.** The rule-folder search goes from 40 to 200 folders and skips those the target branch does not have; `post` refuses a request closed without a merge and says so when the merge came after the fetch; the `APPROVABLE` and `PARTIAL` text follows the report language.
- **Status of `mr-reviewer`.** Live-tested on GitLab on 2026-12-31: `fetch`, `findings`, `verdicts`, `report`, `post` and `approve`. The GitHub flow has not run against a real forge yet.
- **Changed: the prompts line closes every session end.** A session that ends without a courier links block (phases a, b and c, a phase d or e without a courier, a ⛔ stop or partial, the hotfix, planner and `dependency-renovate` sessions, a status answer) has the link to the prompts page as its last line, or `Prompts page: not published yet`. The templates, the phase, hotfix and planner prompts and the orchestrator rule say so.
- **Added: `session-links` hooks (ship in the plugin).** Every session end of a project brain closes with its links block, with no courier, no per-project copy and no memory note. The block is MR/PR, the lane's local and preview addresses (only while its `tailnet-preview` process is alive), Planes and Prompts, Prompts last; phases d and e, and a close after a delivery, list the close-block rows of the closing module, those the courier returned and the pages the main session published. The Stop hook blocks a session end whose final message does not finish with it and gives the exact lines to send (the message's ⛔ line, HANDOFF line and /clear sentence, then the block); after two blocks in one turn it only shows them to the owner. While `artifact-guard` demands the courier or finds a stale page, this hook stays silent and checks again at the next stop. A courier delivery or a written handoff is a session end too, unless a background task is unfinished or the message ends in a question, and a registry without a prompts page gets the block without that line. It requires only the links of its own block. A PostToolUse hook hands the model the block when it writes a handoff. It works offline, takes Planes and Prompts straight from the registry when `courier-preflight` fails, fails open with one line in `errors.log` and a `systemMessage`, touches `alive-<session id>` in its data folder on every main-thread Stop, and `session-links.py --block` prints the block.
- **Changed: the `artifact-guard` Stop hook checks it.** An end with a `HANDOFF: <file>.md` line, and a status answer, must carry the prompts link; closes of phases a, b and c need no courier, even when `task.md` changed.
- **Changed: the `artifact-guard` Stop hook steps aside for `session-links`.** When that hook runs at the stop (it touches `alive-<session id>` in the plugin data folder; older than 10 s does not count), the installed guard asks nothing about closing links; courier and stale pages are unchanged. Copy the new `artifact-guard.py` over the installed hook after updating: an older copy still asks on its own.
- **Changed: the status answer.** `status-digest` prints a `PROMPTS <url>` line, and the answer takes two calls (`--mrs`, then `--prompt`) with the launch line and the next prompt in code fences, ready to copy.
- **Changed: `notify-stop` ignores a lone prompts line.** It is neither a links block nor the end of the question above it.
- **Renovate.** `renovate-check` has a new EXECUTE flag, `prompts-line` (the literal `The prompts line closes every session end`): a brain without it reads as needed. The §7 prompts are not touched.
- **Migration from 0.33.0.** Update the plugin and restart. Copy the new `artifact-guard.py` over the installed hook and renovate each brain; the commands are in the plugin README.
- **Version constants.** The version markers read 0.34.0; `script-releases.json` regenerated.

## 0.33.0 — 2026-12-28

Minor bump: an `engineering` skill with general code principles, preloaded by both executors, and a short rule for how the orchestrator writes to the owner. Nothing changes in a brain or in a prompt already rendered.

- **Added: `engineering` skill.** Eleven principles for writing code from a brief, in any stack: know what done is, never pick silently between two readings, prefer the simpler way; the smallest change, surgical edits, root cause before a fix; pure logic with validation at the boundary, one place per decision, no layer that only forwards; tests that assert behavior, and proof by running the real thing. The brief's decisions and the repository's written conventions win over them. Distilled from four public rule sets and rewritten for non-interactive sub-agents; the skill's README names them.
- **Changed: both executors preload it.** `executor` preloads `engineering` (3,141 B, about 1.0k tokens); `executor-frontend` preloads `engineering`, `frontend-design` and `frontend-engineering` (15,920 B, about 5.3k tokens, inside the 6k cap on preloaded text).
- **Added: review side.** `auditor` step 8 reports speculative code, changes the brief did not ask for, a bug fix with no reproduction or test, and tests that assert internals or cannot fail.
- **Added: messages to the owner.** The orchestrator rule gains a section: lead with the answer or the next action, number the steps, restate the state in one line every turn, stop lists at five, give times as numbers and errors plainly, and end with one concrete next action. The fixed closing lines stay last. Adapted from the public `i-have-adhd` output rules.
- **Migration from 0.32.0.** Update the plugin and restart. No brain change is needed.
- **Version constants.** The version markers read 0.33.0; `script-releases.json` regenerated.

## 0.32.0 — 2026-12-28

Minor bump: a `frontend-engineering` skill with code-structure rules for component frontends, a test-integrity rule in every agent that touches code, and a new comment policy. Nothing changes for a project without a component frontend, except that its agents no longer weaken a test to reach green and write fewer comments.

- **Added: `frontend-engineering` skill.** Rules for the code of a component frontend (React and TypeScript first): one folder per component with its unit test and its index; the unit test next to the code it tests; logic outside components, split by kind (pure rules, state, API calls, static data, utilities), with a unit test for every pure rule; an entry file that only mounts; about 250 lines as the signal to split a file; no single index that re-exports the whole tree; a missing unit runner is reported as a gap, never installed. The repository's written convention wins, new code follows the rules, and existing code is restructured only when a wave asks for it, in a commit that only moves files.
- **Changed: `executor-frontend` preloads two skills.** `frontend-design` and `frontend-engineering`: 12,733 B, about 4.2k tokens, inside the 6k cap on preloaded text.
- **Added: test integrity in the agents.** `executor` and `executor-frontend` carry a `## Test integrity` section: a red test is evidence of a defect; the forbidden ways to green are listed; a test that is itself wrong is a STOP, changed only with the orchestrator's permission and reported in a `TEST-CHANGE:` line that the orchestrator copies into the audit brief and the commit message; known reds of the baseline do not grow. `auditor` reads every test the diff touches and ranks a test weakened without that permission Major at least. The rule lives in the agent bodies, so it holds under any brief.
- **Changed: the test rule in `execution-prompt-architect`.** The existing lines are widened in place with the forbidden list and the stop rule (execute.md §1.2 and its §2 mirrors, the wave prompt's LOOP, simplifier brief and fix phase, the STOP IF lines, SKILL.md). No second rule is added.
- **Changed: comment policy.** Comments are few and describe the code as it stands (what a function does, what a variable holds, special conditions), never its history: no change or decision narration, no plan references, no line repeated in words, no commented-out code. The rule replaces "comments explain the WHY" in place across `execution-prompt-architect` (execute.md §1.10, detailed-plan §0, the master plan, the brief FORBIDDEN lines and the simplifier brief). `executor` and `executor-frontend` carry it as a `## Comments` section, so it holds under any brief, and `auditor` reports comment noise in added lines.
- **Added: two entries in `conventions.md.tmpl`.** Component structure and Unit test runner.
- **Migration from 0.31.1.** Update the plugin and restart. No brain change is needed for the rule to apply; a brain rendered earlier keeps the one-line wording in its execute.md and wave prompts until they are rendered again. A code context gets the two conventions entries at its next refresh.
- **Version constants.** The version markers read 0.32.0; `script-releases.json` regenerated.

## 0.31.1 — 2026-12-26

Patch: session (lane) names and their folders are all lowercase. A project with one implicit session changes nothing.

- **Changed: lane names.** The name pattern is `^[a-z][a-z0-9]+-[a-z][a-z0-9]+$`; the defaults are `<project>-dev<N>`, `<project>-planner` and `<project>-hotfix`, where `<project>` is the project name lowercased, alphanumerics only (e.g. `acme-dev2`). Templates, references and examples use this form.
- **Changed: legacy names.** A capitalized name from 0.31.0 or earlier (`Acme-Dev2`) keeps working in existing plans and lanes, with the warning `legacy session name '<name>': rename it with session-workspace --brain <brain> --session <name> --rename-lower`. A new lane with such a name is refused (`new lanes must be lowercase`), and two names of one plan that differ only by case are an error.
- **Changed: name lookups.** Matching by cwd and by `--session` ignores case.
- **Added: `session-workspace --rename-lower`.** Renames one existing lane (folder, brain documents, lane-local files) to lowercase; a dry run without `--apply`. Plan-audit seal rows that were current stay valid (stale ones stay stale); a claimed wave stays claimed but its `PLAN` fingerprint changes, so a prompt pasted before the rename is stale. In a 0.28 plan, rename first, then `--migrate`. See `references/sessions.md` §16.
- **Added: `selftest-all.py --jobs`.** It accepts `--jobs N` or `--jobs auto` (CPU count, at most 8) to run suites concurrently. Result lines keep the serial order and the total line is unchanged. A suite that fails or times out while others run is re-run once alone; if it then passes it is reported as `FLAKY`, counts as passed and is listed on a final `flaky under --jobs:` line. The main-thread guard suites run in the pool like the rest (each keeps its state in its own temp folder) and are only listed last; with `--jobs` above 1 the per-suite timeout defaults to 1800 s. The default is still 1, which runs as before.
- **Fixed: found in review.** Planner and hotfix names that differ from an original clone only by case are refused; `status-digest --devs` and the hotfix log resolve lane folders by their on-disk spelling; removing a lane only unregisters that lane.
- **Renovate.** `renovate-check` has a new EXECUTE flag, `lowercase-lanes` (the literal `Session names are lowercase` in `execute.md`, carried by `execute.md.tmpl` §5): a brain without it reads as needed.
- **Migration from 0.31.0.** Update the plugin and restart; per project renovate the brain, run `renovate-check --brain <docs_dir> --copy-scripts`, then `session-workspace --rename-lower` (dry run, then `--apply`) for each lane. The commands are in the plugin README.
- **Version constants.** The version markers read 0.31.1; `script-releases.json` regenerated.

## 0.31.0 — 2026-12-22

Minor bump: the hotfix lane starts without pasting any prompt. Nothing changes for a brain without a `hotfix` row; dev and planner folders are byte-identical to 0.30.0.

- **Added: `hotfix-log prompt`.** `hotfix-log --brain <brain> [--module M] prompt [--json]` prints the lane's resolved standing prompt (LAUNCH line, blank, text fence; `--json` gives `name`, `launch`, `prompt`, `cwd`, `brain`, `module`, `log`, `repos`). It renders with the same `hotfix_data` function of `prompts-regen.py` that fills the Hotfix block of `prompts.html`, so page and command cannot differ. No hotfix row: exit 6 (`--json`: `null`). No `hotfixes.md`: the prompt is still printed, plus a line asking for `hotfix-log init`.
- **Added: a SessionStart hook.** `scripts/hotfix-lane-start.py`: when a session starts (startup, clear or compact) in a hotfix lane folder or inside it, it adds the resolved prompt as context. It walks up from the cwd to `.session-env`, acts only on `SESSION_KIND=hotfix`, and trusts only a lane registered on this machine: the folder must be listed in `~/.config/adcm-toolkits/hotfix-lanes.json` (a file of the user, outside every repository, that `session-workspace` writes) with the same session, brain and module as its `.session-env`, and the brain and module used are the registry's. A marked folder that is not listed, or a registry that is not a regular file of the user that only the user can write, gets one fixed line and nothing is run. It adds nothing in a dev folder, at the planner root or in a project with no hotfix row, asks for `hotfix-log init` when there is no `hotfixes.md`, and never fails the session start. The session, module and repo names and the folder and brain paths are checked against a safe character set (letters, digits, `. _ / ~ -`) before anything is injected; a lane whose paths fall outside it gets a one-line notice to run `hotfix-log … prompt` by hand. Session and module names are bounded to 100 characters and repos to 50 of 100; every form respects the 10,000-character limit.
- **Changed: `session-workspace`.** For the hotfix lane only, it writes `SESSION_KIND`, `SESSION_BRAIN` and `SESSION_MODULE` in `.session-env`, and `model` and `effortLevel` in the folder's `.claude/settings.local.json`, taken from the LAUNCH line of `hotfix-prompt.tmpl` (existing values are never overwritten). It also keeps the lane registry `~/.config/adcm-toolkits/hotfix-lanes.json` (folder 0700, file 0600, replaced atomically, other entries kept): `--create --apply` and `--repair --apply` add or update the lane's entry, `--remove --apply` deletes it, the dry runs say what they would do, `--status` says when the lane is not registered or its entry differs, and a registry that cannot be read or trusted is left untouched with a warning (exit 1).
- **Changed: LAUNCH is no longer typed.** A hook cannot run slash commands, so `/model fable · /effort high` is not typed any more: the lane folder's settings carry both. They apply when the session is opened at the lane folder itself; opened inside one of its repos, the prompt is still added and its LAUNCH line is shown, and the owner sets model and effort by hand.
- **Changed: the page wording.** `prompts.html` keeps the Hotfix block, now described as reference and fallback, not a step. A page that has the block reads STALE under `prompts-regen --check` until it is regenerated once; a page without one is unchanged.
- **Added: a skill fallback.** Inside a registered lane folder, «hotfix: …», «arregla esto: …» or «anota y arregla» make the session run `hotfix-log --brain <brain> prompt`, with the brain and module of the lane's registry entry, and follow its output, in case the hook did not run (plugin loaded late). In a folder that is not registered (lane not repaired yet, copied from another machine) the session does not run the lane procedure: it asks the owner to run `session-workspace --repair --apply` and open a new session.
- **Migration from 0.30.0.** Update the plugin and restart; per project `renovate-check --copy-scripts` (the brain copies of `prompts-regen.py` and `hotfix_log.py` changed), `session-workspace --repair` with `--apply` for the lane session, and regenerate `prompts.html`. The lane folder is not recreated. The commands are in the plugin README.
- **Version constants.** The version markers read 0.31.0; `script-releases.json` regenerated.

## 0.30.0 — 2026-12-19

Minor bump: a third kind of session, the hotfix lane, with a findings log and a fixed prompt. Nothing changes for a brain without a `hotfix` row, except `"hotfix": null` in `session-plan --json` (and in the plan embedded in `prompts.html`) and that `session-plan --publish` ignores and refuses `hotfixes.md` in every brain.

- **Added: the hotfix lane.** A third session kind next to the devs and the planner (`Workspace hotfix`, default name `<Project>-Hotfix`, at most one, never `Dev<N>`): a folder like a dev's, with every repo, that repairs reported findings in small MRs and never takes a wave. `session-plan --check` errors when a wave is assigned to it. It counts as the code session a planner needs, so a project can stay with planner + hotfix and no dev, and O1 stays on for the originals. The lane is never created by itself: the planner adds the row and its environment row, publishes, and runs `session-workspace --create`.
- **Added: the findings log `hotfixes.md`.** One file at the documents root of the brain, one row per finding, written only by `hotfix-log` (stdlib, copied to a brain like `session_plan.py`). Each write takes the brain lock, syncs, commits only `hotfixes.md` and pushes; a failed write leaves the file as it was, and a hand-edited file that no longer parses is refused with the line. States: pending, in progress, in review, closed, to the planner, discarded.
- **Added: the `hotfix-log` commands.** `init` and `add` (the planner or the hotfix session), `take`, `review`, `close`, `to-planner`, `discard`, `reopen` and `sync` (the hotfix session only), `wave` (the planner only, records the wave a to-the-planner finding became), `list` (read only, any session). `sync` reads the forge: every MR of an in-review row merged closes it, one closed without merge sends it back to pending, a forge that is down leaves it as it was (`--dry-run` writes nothing). A dev's session is refused with the reason; exit codes 0, 1, 3, 4, 6, 64, 75.
- **Added: the fixed prompt.** `hotfix-prompt.tmpl` (copied to a brain, since `prompts-regen` reads it next to itself) renders the standing prompt of the lane; `prompts.html` gains a Hotfix section (static skeleton) filled in from the page data by a small inline script, and a static nav pill; the shell and its marker do not change, and a brain without the row prints the 0.29.0 page except for the `"hotfix":null` key in its data blob (no block, no nav pill, no inline script). `prompts-regen --check` names a missing or different block.
- **Changed: `session-plan`.** `--json` gains `hotfix` (`id`, `repos`, `all`, `preview`, `env`, or `null`); `plan['sessions']` still lists only devs. The hotfix session's row in the Session environment table is mandatory, with non-zero shifts. `--publish` ignores `hotfixes.md` (a change of it on the remote no longer stops a publish and it is never in the publish commit) and refuses it in PATHS; this holds in every brain, with or without a lane.
- **Changed: `session-workspace`.** `--create`, `--status`, `--remove` and `--repair` build and keep the hotfix folder like a dev's; `--migrate` refuses it (a hotfix session never worked in the originals).
- **Added: the panel.** The planner's `status-digest` gains a `Hotfix:` line with the counts and its queue; inside the hotfix folder the digest shows the log (`HOTFIX [session] findings`, the open rows) instead of waves; `status-digest --devs` adds an entry for the session (the findings counts, then per repo branch, uncommitted, unpushed, stash, MR and last commit, as for a dev; no wave or phase). An unreadable `hotfixes.md` is an `ALERT hotfixes.md` line.
- **Changed: `env-census`.** `--table` keeps the hotfix row it finds and proposes one when it is missing (Dev 9, shifts 900/9000, project id `<base>-hotfix`; when a row holds Dev 9, the next free Dev number upward with shifts 100n / 1000n of that number, moving n up past any shift pair a row holds); `--expect-zero` knows the hotfix folder. The hotfix session is never chosen for the Env wave.
- **Guard.** `main-thread-guard` needed no rule change: the hotfix row already counts as a code session in `compute_active` (a comment says so).
- **Docs and templates.** `references/sessions.md` §15 and the Hotfix lane section of `SKILL.md` (with its trigger phrases); `execute.md.tmpl` carries the lane's rules; the plugin README lists `hotfix-log`.
- **Renovate.** `renovate-check` copies `hotfix_log.py` and `hotfix-prompt.tmpl` to a brain (eighteen files); a brain on 0.29.0 lacks exactly those two and its untouched copies read as `outdated`, never `custom`.
- **Version constants.** The version markers read 0.30.0; `script-releases.json` regenerated.

## 0.29.0 — 2026-12-16

Minor bump: the planner is the main session at the project root, every dev works in its own folder, and the original clones are left alone.

- **Changed: the planner is the main session.** It opens at the project root (the folder that holds the brain and the repos), sees the originals, every dev's folder and the shared brain, and no longer clones code. It reads the shared brain and edits and publishes the plan from its draft clone `<root>/<Planner>/<brain>`. `session-plan --json` carries `planner.folder` (that folder) and its `cwd` is the project root; `--planner-prompt` starts with `session-workspace --refresh` and reads the shared brain.
- **Changed: every dev, Dev1 included, works in `<root>/<Session>/<repo>`.** The original clones stay on their default branch for the owner's manual review. New plans write Dev1 as Workspace `own`; the environment table gives the base values to the originals and each dev the next free shift pair (a row that exists is kept, nothing is renumbered). The Env wave may belong to any dev and its DoD is `env-census --expect-zero --root <root>/<Session>`; `session-plan --check` warns when the prompt omits that `--root`. `--claim` without `--session` infers a dev only from inside its own folder; from anywhere else under the project root it exits 6 and asks for `--session`.
- **Added: `status-digest --devs`.** A read-only panel from any folder: per dev its wave, phase and last handoff and, per repo, branch, uncommitted, unpushed, stash, MR and last commit; then one line per original. An `ALERT` comes first when an original is off its default branch, is dirty (untracked files and changes hidden from `git status` count), is ahead of origin, or has no `origin/<default>`. Stashes and local branches with commits on no remote are information on the row, never an ALERT. No MR is looked up on the default branch, and a GitHub pull request from a fork is ignored. It never fetches.
- **Added: guard rule O1.** `main-thread-guard` denies any change to an original: Edit/Write, git that writes and shell writes, for the main thread and sub-agents, also in `modo directo`. On an original only the known read commands of git pass, plus `git fetch` without a refspec that writes a local branch and `git pull --ff-only` of the default branch (`git pull --ff-only origin <other branch>` is denied); a git subcommand the guard does not know is denied. The shared brain stays writable. It is active only in an explicit plan with no dev on Workspace `main` and no 🔄 wave stamped at the project root; the owner's own terminal is not affected, and neither are the plugin's own scripts (the guard judges the command, not the git calls inside a script). Limits, in one place (`references/sessions.md` §13): a program that writes without a recognisable verb, variables and aliases, and a project whose repos folder is not `projects/` and whose plan has no `Root:` line (not protected: add the line).
- **Changed: `session-workspace` for the planner.** `--create` clones only the brain; `--refresh` fast-forwards the clean originals (the rest are left as they are, with the reason) and syncs the brain clone; `--status` prints one line per original; `--repair` lists the code clones of an old 0.28 planner folder as `safe to delete` or `NOT safe to delete` and deletes nothing.
- **Added: moving Dev1, run by the sessions.** `session-workspace --migrate --session <Dev>` (dry run; `--apply` does it) refuses (exit 1, nothing changed, `refused: <repo>: <what>` lines) unless every original the dev uses is clean (untracked and hidden changes count), has no stash, no detached HEAD and no merge or rebase in progress, and its current branch and its commits are on `origin` (the dev folder is cloned from it: a commit only another remote has refuses, with `push them: git push origin <branch>`); other local branches are listed and stay in the original. It creates the folder on the same branches (a re-run fetches `origin` first and moves a clone only by fast-forward, only when it is clean and holds no commit of its own; otherwise it stops and says whether the plan row is already written; the dry run of a re-run makes the same checks and announces the same stop), verifies the commits, then commits and pushes the brain itself, in up to three commits (the README row, the dev's row and shifts, the stamp of its ☐ and 🔄 prompts, which keep their claim). `--return-originals` needs no `--session`: dry run (it announces the switch; the apply can still report afterwards that the default branch has diverged or that a submodule is left to update), then `--apply`; it puts each original back on its default branch only when it is clean, nothing is in progress and its current branch is on `origin` (a stash or an old branch is information), skips the rest (exit 1, also when a linked worktree holds the default branch) and deletes nothing. A dev that is already own and has nothing at the root still goes to step 5 while a ☐ prompt is unstamped, without steps 1 to 3 as a condition: a clone whose original is still on its branch follows it by fast-forward, one that cannot is a `note:`, and a clone whose original is on another branch (already returned) is left as it is; `nothing to move` is said only when nothing is left to stamp. `--stamp` leaves a 🔄 wave stamped at the project root as it is until its dev is moved, and `--check` says so. The steps are in `references/sessions.md` §14: the planner first publishes or finishes its draft (a committed, unpublished draft that touches the same or the next row conflicts at its next sync), Dev1's session runs `--migrate` and the planner runs `--return-originals`, each showing the dry run and waiting for the owner's OK; the owner only updates the plugin, restarts or opens sessions, accepts the trust dialog and says OK.
- **Changed: no git-ignored file of yours is overwritten.** `git switch` and a fast-forward treat ignored files as expendable when the branch they move to tracks the path, so `--return-originals`, `--refresh` (originals and the brain clone) and the dev folder's alignment never move on their own. They fetch first (the dry run too; the time limit of a remote call applies to the originals, the dev folder's alignment and the check of the brain clone, not to a legacy `--refresh`, to `brain-lock`'s own fetch or to a first clone) and look every path the target tree has and the index does not up on disk: anything there (also under another case or NFC/NFD spelling, whatever `git status` shows), a file or symlink where a directory is needed, or a file with the same content skips that repo with `would overwrite the git-ignored file <path>: move or rename it first` or, for an identical file, `the git-ignored file <path> is in the way (same content as <branch>): delete or move it first`, changes nothing and exits 1 in `--return-originals`. The originals and the dev clones then merge exactly the commit that was checked (never the name `@{u}`); the brain clone is synced by `brain-lock`, which checks the commit it writes. Git's `--no-overwrite-ignore` is used wherever the installed git supports it, and submodules left alone (`--no-recurse-submodules`; a submodule that then differs from its recorded commit shows as a change).
- **Fixed: `brain-lock` no longer replaces an ignored file or symlink by a directory.** When the commit it syncs to needs a directory where an untracked file or symlink sits on disk, the shared tree stays where it is with the usual `behind:` warning, the same as for a changed path that exists on disk as an ignored file; a tracked file the new tree replaces by a directory still passes.
- **Legacy plans.** A plan with a dev on Workspace `main` keeps working as in 0.28.4, with one warning that says to move it. An implicit single-session plan does not change.
- **Changed for legacy plans too:** `env-census --expect-zero` now exits 1 on a missing root, on 0 repos scanned, or when a session's `Repos` are missing from its folder (it used to pass on a false zero); `session-workspace --remove` now refuses work hidden from `git status`, git-ignored content outside the folders recognised by name as dependencies, caches or build output (`node_modules`, `dist`, `build`, `__pycache__` ...: only the name is judged, so the dry run of `--remove` and `--repair` lists each such folder with its number of files), and commits held only by custom refs.
- **Docs and templates.** `references/sessions.md` is rewritten for the new model (§13 the originals and the panel, §14 the migration 0.28 → 0.29); `SKILL.md`, `project-structure.md`, `task.md.tmpl`, `execute.md.tmpl` and `wave-prompt.tmpl` no longer put Dev1 in the originals or a planner that clones code; the plugin README has the upgrade steps and the O1 row.
- **Version constants.** The version markers read 0.29.0; `script-releases.json` regenerated.

## 0.28.4 — 2026-12-15

- **Fixed: the `artifact-guard` Stop hook blocked while sub-agents were still running.** Each async agent's RETURN reaches the transcript twice: a `peer` message and a `task-notification` attachment (`queued_command`, the notice sits in `attachment.prompt`). The first closed the agent; the second closed nothing and was counted as an id-less RETURN, a count never reset and subtracted from the agents still open, so the in-flight count reached 0 with live agents. Now:
  - the attachment form closes the agent it names, and a notice is recognised by `origin.kind` or by its opening `<task-notification>` tag, so a notice whose `origin` is missing or a string still closes its agent;
  - a RETURN counts as id-less only when it names no agent at all (`<tool-use-id>`, `<task-id>`, `origin.from`, `senderTaskId`; for an attachment, in `attachment.origin`);
  - a RETURN naming an id the hook never saw closes the oldest open agent whose launch ack gave no agentId, and the id is remembered, so the second form does nothing; if every open agent has a known id it closes nobody. A `uds:` sender never closes an agent;
  - `<task-id>` and `<tool-use-id>` are read from the notice header only, never from inside `<result>`, so a report that quotes another agent's id no longer closes it;
  - a list or dict in `origin.from` no longer raises.
  Known limit: a background-shell notice with only a `<task-id>` is indistinguishable from an agent's, so it can close an agent whose ack gave no agentId.
- **Tested:** the guard selftest runs the whole hook on a Stop JSON: RETURNs in both forms in four orders (agents still running stay silent), a notice with no or a string `origin`, a quoted id in `<result>`, a `list` in `origin.from`, and launch acks without agentId (alone, with another agent running, notice first), plus controls that still block. The notice-without-origin, quoted-id and ack-without-agentId cases fail on the earlier 0.28.4 draft.
- **Version constants.** The version markers read 0.28.4; `script-releases.json` regenerated.

## 0.28.3 — 2026-12-15

- **Fixed: a wave in progress blocked every publish.** The planner's `--stamp` still moved the prompt of a 🔄 wave nobody had re-planned, so `--publish` ended with exit 7: a claim drops the previous wave from `waits`, a second session adds a REBASE line, a repo added to the session rewrites the paths. Now `--stamp` leaves the prompt text (every line it does not manage itself) of a 🔄 wave whose PLAN line is current as it is, in any brain. In the planner's clone that wave also keeps its REBASE line, and its SESSION line when the id and the cwd are the current ones and the waits are its deps, in any order, plus at most one other wave of its own session. A new cwd, new deps or a new environment is stamped and refused as before; the gate code is untouched.
- **Changed: a repo added to the session of a wave in progress publishes.** 0.28.2 refused it. The prompt of that wave keeps its old paths until it closes, and `--stamp` prints one warning naming the wave.
- **Fixed: `--claim` messages.** `claim ok` when its own commit is in the branch, also when the row was flipped to 🔄 by hand; `already claimed` only when it committed nothing. In a brain with a remote whose branch tracks nothing, or on a detached HEAD, one stderr line says that other clones cannot see the claim and what to run (exit 0, as before).
- **Fixed: phantom rows in `plan-changes.md`.** The row leaves out waves that end exactly as the upstream has them, added and removed ones included.
- **Security: three more pathspec variables.** The git calls of `brain-lock` and `session-plan`, and the brain's hooks they run, no longer inherit `GIT_ICASE_PATHSPECS`, `GIT_GLOB_PATHSPECS` or `GIT_NOGLOB_PATHSPECS`.
- **Added: `session-workspace --repair` finishes a planner's workspace.** It removes an `env` key left in the settings of the code clones (that key only, its value never printed) and re-clones a missing brain clone with the checks of `--create`; a refusal is decided before anything changes and ends in one `error:` line, exit 1. It never writes a settings file that resolves outside the clone or is hard-linked.
- **Fixed: `session-workspace --refresh` without `origin/HEAD`.** It asks the remote for the default branch (read-only, 15 s at most) before it falls back to local main or master, and leaves no process behind when the remote does not answer.
- **Version constants.** The version markers read 0.28.3; `script-releases.json` regenerated.

## 0.28.2 — 2026-12-15

- **Fixed: `--publish` refused waves the planner never touched.** A wave closed without a later `--stamp` keeps its SESSION, ENV, REBASE and PLAN lines in its closed fence, and the planner's `--stamp` removes them, which changed the wave fingerprint and ended the publish with exit 7. The one change now forgiven is exactly that: removing the whole stamp run (the contiguous stamp-managed lines right after the first body line) of a CLOSED prompt fence. Every other edit, including one inside a run, a stamp-looking line added to it, or any change to the run of a pending fence, is refused (exit 7, or 4 when the dev claims after the planner's early check). The audit seal, `plan_audit.fingerprints` and the PLAN fp are unchanged.
- **Fixed: `--claim` published another session's half-done hunk.** The claim committed the whole `task.md` and `execute.md`, so an uncommitted edit of another session in the same file went upstream with it. Now the claim commit holds the text of each file at HEAD plus the status flip and nothing else: `brain_lock.do_commit(..., edit=)` builds it in a temporary index (the hooks run and see only that change), then puts the real index back in step (the flip, or the flip on top of a staged foreign hunk, which stays staged); the working tree is never rewritten. The claim reads and writes `task.md` and `execute.md` with their line endings intact (a CRLF file stays CRLF, also after a refused claim). A wave whose row or prompt is not in HEAD yet (the plan is not committed) is refused with exit 6 and one line saying to run `brain-lock commit --push` first. `--publish` and the plain `brain-lock commit` stay whole-file.
- **Version constants.** The version markers read 0.28.2; `script-releases.json` regenerated.

## 0.28.1 — 2026-12-15

- **Security: the brain's hooks ran with literal pathspecs.** `brain-lock` ran every git call with `GIT_LITERAL_PATHSPECS=1`, so the brain's own hooks (pre-commit, pre-push identity and privacy gates, post-checkout, reference-transaction) inherited it, and a hook that filters with a glob pathspec silently inspected nothing. Now no git call `brain-lock` makes carries the variable, an inherited one included; each caller PATH is passed as a `:(literal)` pathspec, so a PATH is still never a glob or pathspec magic. New selftest case: eight hooks record the variable through a commit with a replay and a push, a `sync` and a `sync --discard`.
- **Security: `--publish` checked the wrong baseline.** The waves were diffed against local HEAD, so an earlier commit that a publish made but could not push was pushed by the next publish without its waves being checked, and a wave a dev claimed in between was re-planned. Now the verify step derives the changed and removed waves itself, from the synced tree against the upstream, and refuses (exit 4) any that is not ☐ or has a handoff there; the early refusal (exit 7) uses the merge-base with the upstream as its baseline. A refused wave that comes from an earlier unpushed commit is named with the commit and a recovery that rewrites no history: restore the wave to its upstream text in a new edit, then `--check` → `--stamp` → the plan auditor → `--seal` → `--publish`. The version markers read 0.28.1; `script-releases.json` regenerated.

## 0.28.0 — 2026-12-15

Minor bump: every brain commit syncs with its upstream, a dev claims its wave, and a planner session keeps planning while the devs execute.

- **Added: every brain commit syncs.** `brain-lock commit` fetches, replays the change in a temporary worktree and pushes with a retry; exit 3 is a conflict and exit 4 a failed `--verify`, and either way the pre-call state is restored. New `brain-lock sync [--discard]` brings a brain level with its upstream. A brain that is a subfolder of its repo works, and paths are taken literally (no pathspec magic).
- **Added: a dev claims its wave.** Phase a starts with `session-plan --claim <Wave> --plan <fp>`: it flips ☐ to 🔄 and pushes just those files. A prompt whose PLAN line is stale is refused (exit 5, 6), a text conflict is retried once (exit 3), and a brain with no upstream commits locally and exits 0. `--stamp` writes the PLAN line; `--check` warns about a PLAN line out of date.
- **Changed: handoffs and doc-sync.** Phases a, b and c commit and push their handoff at the close; doc-sync B runs `session-plan --stamp` after `docsync-apply --write`; the seal commit pushes.
- **Added: the planner session.** A Sessions row with Workspace `planner` (one per project, no wave, outside `Max sessions`); `session-workspace` builds its folder with clean clones and its own clone of the brain, and `--refresh` fast-forwards them at the start of every planning run. `session-plan --publish -m <msg> -- <paths>` appends a row to `plan-changes.md`, commits and pushes atomically, and refuses a wave that is not ☐, a prompt with no CLAIM step, a missing or stale seal, and a changed file left out of PATHS (exits 1, 3, 4, 6, 7). `--json` carries a `planner` block, `--planner-prompt` prints its standing prompt (a Planner block in `prompts.html`, page shell v7), and `status-digest` shows `PLAN:` and `PLANNER` lines.
- **Changed: seal rows carry their own time.** `plan-audit --seal` writes the time each row was sealed, not one time for the block.
- **Changed: renovate.** `renovate-check` flags an `execute.md` without the BRAIN SYNC, CLAIM, handoff-commit or `--stamp` blocks; the README lists the upgrade steps from 0.27.0.
- **Accepted limits.** Adjacent wave-map rows conflict textually and the second writer retries; a whole-file commit (`--claim`, `--publish`) can carry another session's hunk of the same file; the first seal after the upgrade rewrites the time of every row.
- **Version constants.** The version markers read 0.28.0; `script-releases.json` regenerated.

## 0.27.0 — 2026-12-09

Minor bump: the `session-workspace` CLI gains `--repair` and `--memory-from`.

- **Changed: a session opens at its root.** `session-plan --stamp` writes ONE `cwd` per session in the `SESSION:` line: `<root>/<Session>` (the folder that holds its clones, never a repo) for an own session, the project root (the nearest folder that holds both the brain and the workspace root (`~/acme` for `~/acme/ai/ai-brain` + `~/acme/projects`); when the common folder is the home directory or above it, or is the brain or the workspace root itself, the brain's parent) for `main`, the brain for a session without repos; it no longer follows the repo a wave names. Repo commands use absolute paths or `cd <repo>` from there. Phase a step 0b tests that `pwd` is that folder or inside it. `plan-audit` check 9, `sessions.md`, `SKILL.md`, `execute.md.tmpl`, `wave-prompt.tmpl` and the launcher README say the same.
- **Changed: one memory link per session.** `session-workspace` writes ONE `autoMemoryDirectory` in `<root>/<Session>/.claude/settings.local.json`, pointing at the memory of the project root (the nearest folder that holds both the brain and the workspace root (`~/acme` for `~/acme/ai/ai-brain` + `~/acme/projects`); when the common folder is the home directory or above it, or is the brain or the workspace root itself, the brain's parent; its own `autoMemoryDirectory`, else `<config>/projects/<slug>/memory`); no clone carries the key (`--create` removes it from the clones). A missing or empty memory folder warns and links nothing; an existing root link that differs is kept unless `--memory-from DIR` is given. `--remove` also removes the root `.claude/`. The owner trusts the session folder once, not each repo.
- **Added: `session-workspace --repair`.** For existing workspaces: dry run by default, `--apply` writes; never clones, never touches the brain; strips the per-clone keys, sets the root link, refreshes `.session-env` and `SESSION-ENV.md`; idempotent. `--status` shows the root link and flags `legacy memory link (run --repair)` per clone. `--memory-from DIR` takes the memory from another project folder.
- **Added: stale-stamp check.** `session-plan --check` warns when a pending fence is still stamped with another cwd than the plan's (`run --stamp`); `status-digest-selftest.py` covers a cwd equal to `<root>/<Session>`.
- **Fixed.** The per-clone links pointed at memory folders that were empty (the memory belongs to the project root, not to a clone), and each clone asked for its own trust dialog.
- **Fixed: session roots and settings files.** The plan's `--json` (and the prompts page built from it) carries the project root in `~` form, never an absolute home path; `--remove` refuses a session-root `.claude/` that holds anything it did not create; a brain passed through a clone's symlink resolves to the real project root; settings files that are symlinks are never written through (create and repair); a read-only settings file gives a warning and exit 1 instead of a traceback.
- **Version constants.** The version markers read 0.27.0; `script-releases.json` regenerated.

## 0.26.1 — 2026-12-08

- **Security: shell injection through `.session-env`.** `session-workspace --create` wrote `Project id` and `Preview` (cells of the brain's `execute.md` tables) unquoted into `<root>/<Session>/.session-env`, which a shell sources (`. ../.session-env`), so a value such as `x; touch pwned` or `$(id)` ran on the developer's machine. Now both values must be plain identifiers (`[A-Za-z0-9][A-Za-z0-9._-]*`, one regex, `session_plan.SAFE_ENV_VALUE`, used by both scripts): `--create` exits 1 with "is not a plain identifier" and writes no `.session-env`. `Preview` is a `tailnet-preview` slug, and the allowed set is a superset of the slug rule. A `.session-env` already written by 0.26.0 is not rewritten: see the upgrade note in the README.
- **`session-plan --check`** reports the same rule as an ERROR naming the session, the column and the value (`Project id`, `Preview`), so the plan fails before any workspace is created.
- **Selftest.** New cases in `session-workspace-selftest.py` (metacharacters, command substitution, backtick, space, quote refused with no file on disk; plain values pass) and `session-plan-selftest.py`.
- **Version constants.** The version markers read 0.26.1; `script-releases.json` regenerated.

## 0.26.0 — 2026-12-07

- **A session is one developer.** A session now owns a folder with ALL the project's repos and its own local environment, named `<Project>-Dev<N>` (the `main` session is Dev 1 and works in the main clones). Waves go to a session by continuity and load, never by repo or type; files, migrations, lockfiles and CI/deploy config may be shared between sessions. The one question to the owner is how many devs (`Max sessions`) plus a title per milestone.
- **Rebase between sessions.** `session-plan --stamp` writes a `REBASE:` line (two or more sessions; origin plus the wave's base branch) after the `SESSION:` and `ENV:` lines. The `execute.md` template gains the rebase steps (phase a start, before the MR, before every MR update): `git fetch origin`, `git rebase origin/<base>` on the wave branch, own migrations re-stamped, shared files keep both changes, DoD repeated, `--force-with-lease` for a pushed branch. merge-guard is untouched.
- **Environment per session.** `execute.md` §5 always carries a `Root:` line and, above one dev, an `Env census` line, a Session environment table (Dev, Dev shift, Stack shift, Project id) and an optional `Env census ignore` line for archived or legacy repos. The new `env-census` (`env_census.py`, the sixteenth SCRIPTS file) counts the fixed local values of the repos' tracked files; `--table` prints the environment table, `--wave` the environment wave as five labelled blocks (`WENV-<n>`, `--id` overrides; its section 7 prompt is rendered from `wave-prompt.tmpl`), `--prompts` lists the fixed main-clone values in the prompts of own sessions, `--expect-zero` is the wave's DoD. `session-workspace --create` writes `<root>/<Session>/.session-env` and `SESSION-ENV.md`; prompts use `$((<base port> + SESSION_DEV_SHIFT))`, `$((<base port> + SESSION_STACK_SHIFT))` and `${SESSION_PROJECT_ID}`. With a declared stack and hits, planning adds the WENV wave from the `--wave` blocks; no stack, no wave.
- **session_plan fixes.** The root comes from the `Root:` line (then `--root`, then the nearest `projects/`). Closed waves (done, merged, or superseded) need no Session or Milestone, sit in H0 with width 0, are never stamped and block nobody; a started wave never waits for the previous wave of its session. A malformed row (wrong cell count or no closing pipe) is an error for an open wave and a warning for a closed one; `--add-columns` skips it with a warning. New `--add-columns` inserts the `Session` and `Milestone` columns before assigning. Session names clash case-insensitively. `--stamp` fixes the cwd per wave and rewrites relative repo paths; the digest's session-plan sub-call timeout is 15 s like the audit's. `--stamp` also removes its own SESSION, ENV and REBASE lines from the fences of waves that are now closed, and counts those fences in its summary line; running it twice changes nothing.
- **prompts.html.** A wave with no prompt in section 7 renders as a "needs planning" card instead of aborting; the timeline shows closed waves as a count chip; the payload is deduplicated; shell v6 (rebuilt whole on every run). `prompts-regen` warns when the page wave list lacks an open wave of the plan.
- **Courier.** The courier publishes through the `Artifact` tool or the `claude-artifacts` MCP surface (`courier-preflight --surface mcp`); there a page above 600 KB is republished in place under the same URL; on the `Artifact` tool it is still re-issued as a new artifact.
- **artifact-guard v8.** Silent while any sub-agent launched in the session has not returned its RETURN; the silence is bounded to 90 minutes, after which the guard speaks again.
- **Renovate notice.** `renovate-check` offers "planifica sesiones" as a review line (never in `needed`) when an implicit-session brain has six or more open waves; superseded waves are not counted open. `SCRIPTS` goes from 15 to 16 files.
- **plan-audit.** The auditor brief carries a 60-turn budget and keeps the report in its RETURN layout as it goes, writing no file (a partial report names the cross-checks not reached); `plan-audit --seal` refuses a report older than the documents it fingerprints, so the audit runs after `--stamp`; closed waves follow the same rule as session-plan.
- **Agents scale for planning.** "Planifica sesiones" uses 5 agents up to 40 open waves, one more per further 25 open waves, never above 12, all inside the session's 20.
- **Selftest.** New `env-census-selftest.py`; the session-plan, session-workspace, prompts-regen, status-digest, plan-audit, artifact-guard, renovate and courier-preflight suites grow with the new cases.
- **Breaking.** Brain-only sessions ended: no session works on the brain alone. A row of the previous release with `Repos` — and `Workspace` — still parses as brain-only (no repos, cwd = the brain) and warns; re-plan it with "planifica sesiones". The owner refreshes his installed `artifact-guard.py` copy from `templates/` (v8; it is owner-installed, not loaded from the plugin).
- **Version constants.** The version markers read 0.26.0.

## 0.25.2 — 2026-12-06

- **Release-aware renovation.** `renovate_check.py` no longer calls every differing script copy `outdated`. A new table, `templates/script-releases.json` (`{file: {sha256: plugin.json version at the commit that introduced the blob}}` for the fifteen SCRIPTS files; the version is a label only, since work commits can still carry the previous version, and only the hash being in the table drives the verdict; built from git by `scripts/script_releases.py --write`, verified by `--check`), tells an untouched copy of an older release from a real customisation. A copy equal to the template is ok; a hash in the table is `outdated` (the SCRIPTS block becomes `needed` and plain `--copy-scripts` replaces it); any other hash is `custom` (listed, informational, never blocks `up-to-date`, replaced only by the force flag). A missing or unreadable table makes every differing copy `custom` plus one review line.
- **Flag.** `--force-custom` replaces the custom copies; `--force-outdated` stays as a deprecated alias. The plain line reads `SCRIPTS … · missing a · outdated b · custom: c · copied d`; the JSON `blocks.scripts` gains `custom` and `warning`, and `outdated` now means known-release copies only.
- **Rule.** Every `custom:` copy is listed to the owner and the orchestrator asks before `--force-custom`, whatever the Protocol line says; never forced silently. A copy from a plugin newer than the installed one reads as custom.
- **Copy safety.** A hard-linked destination is unlinked before the copy, so a file outside `scripts/` is never written through.
- **Selftest.** Six new cases (table current, generator check, release-aware scan, deeply nested table, hard-linked copy, real 0.24.1 brain); `session_protocol` now seeds its 0.24.x brain from the 0.24.1 release in git and falls back to the current templates without `.git`.
- **Version constants.** Seven markers read 0.25.2.

## 0.25.1 — 2026-12-03

- **Fix: justified prose on narrow screens.** At 768px and below, prose in `plans.html` and `prompts.html` is left-aligned with automatic hyphenation, which removes the wide word gaps of justified text. Wider screens keep justified prose.
- **Fix: scroll shadow on tab strips.** At 768px and below the strips show a shadow on the side that has hidden tabs (the `plans.html` top bar and the `prompts.html` phase tabs), in both themes; wider layouts are unchanged.
- **Fix: plans.html theme button.** At 768px and below the theme button leads the tab strip instead of sticking to the right edge, so it no longer covers a tab.
- **Fix: prompts.html session names.** A session name never breaks inside itself. The timeline's name column fits the widest name up to 45vw, then truncates with an ellipsis and keeps the full name in `title`.
- **Fix: prompts.html state glyphs.** The glyphs in the legend and in the phase tabs sit in a fixed box, so the gap to the label is the same everywhere.
- **Shell versions.** `plans.html` is now shell v6 (CSS only): a page built by 0.25.0 receives it on the next `plans-regen` run with the brain's refreshed copy of the template (`shell: rebuilt v5→v6`). `prompts.html` stays shell v5, because every `prompts-regen` run rebuilds the whole page from the brain's template copy.
- **Version constants.** `plugin.json`, the `execute.md.tmpl` Protocol line and the version strings of `courier_preflight.py`, `renovate_check.py`, `status_digest.py` and the renovate selftest read 0.25.1.
- **Docs: renovation keeps old generators.** The documented renovation copied only missing scripts and kept every `custom:` copy, so a brain on 0.24.x ended up-to-date with its old generators and templates and its pages on the old shell. `renovate.md` and `SKILL.md` now say to run `--copy-scripts --force-outdated` when the Protocol line is older than the target (a `custom:` copy stays only when the Protocol line already equals the target), then both regens; the README gains the upgrade section.
- **Upgrade.** A brain regenerates with its own copies of the generators and templates under `scripts/`, so updating the plugin alone changes nothing in its pages. For a brain on 0.24.x or older, run the renovation with `--copy-scripts --force-outdated` and then both regens (`plans-regen` prints `shell: rebuilt v4→v6`). For a brain on 0.25.0, run `renovate-check --brain <docs_dir> --copy-scripts --force-outdated` (it lists `plans-html.tmpl` and `prompts-html.tmpl` as `custom:`, so the flag is needed) or copy the two templates by hand, change the `> **Protocol:**` line of `execute.md` to `adcm-toolkits 0.25.1`, run the stored `regen` commands (`python3 scripts/plans-regen.py --brain . --lang <lang> plans.html` prints `shell: rebuilt v5→v6`; `prompts-regen` as registered), then let the courier republish.

## 0.25.0 — 2026-12-03

- **Parallel sessions.** A plan can split its waves into session lanes named `<Project>-<Goal>`. The wave map gains `Session` and `Milestone` columns,
  the plan gains `Sessions` and `Milestones` tables and a `Max sessions` limit. Start rule D4: a wave starts when every wave in its `Depends on` is merged
  and the previous wave of its own session is merged; other sessions' open MRs never block. Claude still never merges, and a single-session plan (no
  `Session` column) is one implicit session that behaves exactly as before. Why: independent goals queued behind one linear MR chain.
- **New launchers.** `session-plan` (`session_plan.py`: `--check`, `--json`, `--stamp`), `session-workspace` (`session_workspace.py`: full clones per session with
  identity, pre-push hook, `ai-brain` symlink, local settings and a memory link; owner-run, never copied into a brain) and `brain-lock`
  (`brain_lock.py`: `run` and `commit --push` behind one flock per brain, exit 75 when busy).
- **status-digest per session.** PHASE, SPEND and STALE per session, `--session`, the session inferred from the cwd, `--prompt Wx` from that wave's
  newest handoff; an ambiguous `--prompt` exits 1 with the candidates. Single-session output stays byte-identical.
- **prompts.html v5 and plans.html v5.** `prompts.html` is data-driven, with a session timeline, a wave picker and phase tabs, and is rebuilt whole on every
  run: hand edits to the hero are lost. Both pages are full width and the Gantt groups lanes by `Session`.
- **Shared brain behind brain-lock.** The plan-audit seal, the `docsync-apply` writes (exit 75 when the lock is busy) and the courier's step 7 commit go
  through the lock, re-entrant under `brain-lock run`; phase closes print `--prompt Wx`; plan-audit gains cross-check 9.
- **renovate.** `SCRIPTS` goes from 13 to 15 files (`session_plan.py`, `brain_lock.py`; `session_workspace.py` is never copied). The `EXECUTE` block gains
  the flags `session-rule` and `brain-lock`; the `RULES` block gains the finding `linear-merge-rule` (the pre-0.25 "wave N+1 waits for MR N" sentence) in
  memory notes, CLAUDE.md and the brain README. A renovated brain stays implicit; «planifica sesiones» is the opt-in. The selftest gains a seam case: the rule
  is silent on the shipped texts read from disk and fires on the 0.24.x sentence.
- **Skill text.** `execution-prompt-architect`: Step 4b, the section "Planifica sesiones", `references/sessions.md` (the canon), `orchestrator-rule.md`
  and `project-structure.md`. The description gains the triggers 'planifica sesiones' and 'plan sessions' and keeps 'batch migration plan' and 'plan por lotes' (non-trigger prose shortened to fit 1,024 characters).
- **Version constants.** `plugin.json`, the `execute.md.tmpl` Protocol line and the version strings of `courier_preflight.py`, `renovate_check.py`,
  `status_digest.py` and the renovate selftest read 0.25.0. Selftest-all: 27 suites.
- **Upgrade.** Update the marketplace and the plugin, then reload. A brain owner runs "Renueva el brain al protocolo vigente" (copies the two session
  scripts, adds `session-rule` and `brain-lock` to `execute.md`, corrects the linear merge sentence); the brain stays a single implicit session.
  Unchanged: Claude never merges, the hooks, the agent budget of 20 per session, single-session plans and their digest output.

## 0.24.1 — 2026-11-24

- **Fix: mr-evidence and explainer-record exited on Google Fonts.** The host guard now lets GET stylesheet/font requests to `fonts.googleapis.com` and
  `fonts.gstatic.com` through (read-only public assets; offline fetch failures abort only that request). Everything else to those hosts
  still ends the run (exit 6 in mr-evidence, exit 2 in explainer-record, which shares the guard); `allowHosts` stays loopback-only. Only `https:` with no port or userinfo qualifies. Selftest cases cover the `<link>`, `fetch()`, `http://` and redirect-to-document paths.

## 0.24.0 — 2026-11-23

- **MR evidence.** New `mr-evidence` launcher (`skills/explainer-video/scripts/evidence.mjs`, spec and rules in `references/evidence.md`):
  `doctor`, `check`, `capture`, `attach`, `run` take desktop/mobile screenshots and a silent captioned mp4 of the branch's local dev server
  and upload them to the GitLab MR (`## Evidencia` between `<!-- evidence:start -->` and `<!-- evidence:end -->`, or an MR note). GitHub
  repos get an "adjuntar a mano" block. Why: frontend MRs carried no visual evidence; screenshots only reached the phone.
- **`--mode` is media only.** `--mode screenshots|video|both|none` picks the media; the new boolean `--note` posts an MR note instead of
  replacing the description region (default placement is the description). `--mode body|note` exits 64 with a hint. The note case of
  `evidence-selftest.py` covers both. The launcher still rewrites `--env-file` to `--creds-file`.
- **executor-frontend.** With `EVIDENCE: spec` in its brief it writes `qa/evidence/<Wx>.json` and returns `EVIDENCE-SPEC:`; it never
  captures or uploads (`docs/agents.md`). The orchestrator's rule lives in `execution-prompt-architect/references/orchestrator-rule.md`, section "MR evidence".
- **dependency-renovate.** The existing single AskUserQuestion round gains one question: upload the diff/after shots to the MR? (yes | no;
  no video). On yes, `mr-evidence attach --files <S>/<shots dir> --md-out <S>/mr/evidence.md` runs before `glab mr create` (no new capture)
  and `deps-check changelog --format mr --evidence <file>` renders it in `{{EVIDENCE_BLOCK}}` after `### Visual smoke`. Logs and
  `.npmrc`/`.env` values still never go in the MR. Files: `SKILL.md`, `README.md`, `references/flow.md`, `templates/major-brief.md`,
  `templates/mr-description.md.tmpl`, `scripts/deps_check.py`, `scripts/deps-check-selftest.py`.
- **execution-prompt-architect.** New phase a step 3a (after the status-digest step, before any executor) asks once for UI waves: MR evidence `screenshots | video | both | none`. The answer is recorded as the handoff/task `Evidence:` label and phase c reuses it. `## Evidencia: pendiente (<reason>)` is written between the `<!-- evidence:start -->` and `<!-- evidence:end -->` markers so a later run replaces it. The `mr-evidence run` Bash call carries `timeout: 600000`. The deterministic `mr-evidence` script is the one stated exception to "the main session never renders". Files: `SKILL.md`, `references/orchestrator-rule.md`, `references/renovate.md`, `templates/wave-prompt.tmpl`, `templates/execute.md.tmpl`, `templates/task.md.tmpl`.
- **renovate_check.** New `evidence-ask` flag in `lacks` (a template without the `mr-evidence capture` literal); the selftest gains 4 merge-guard cases.
- **executor-frontend.** Returns `EVIDENCE-SPEC: not asked` when its brief carries no `EVIDENCE:` line.
- **dependency-renovate patch-minor.** `templates/patch-minor-brief.md` now wires evidence like the major brief: `mr-evidence attach --files {{scratch}}/smoke/diff-patch-minor ... --md-out {{evidence_file}}` before `glab mr create` and `--evidence {{evidence_file}}` on the `--format mr` render. `{{evidence_file}}` (empty = the user said no) is defined in `references/flow.md`; the major brief names its diff dir explicitly (`diff-{{wave_slug}}`).
- **mr-evidence hardening.** SIGTERM/SIGHUP cleanup of the dev server and temp files, stricter spec validation, and `glab mr note create` for the `--note` placement.
- **Version constants.** `plugin.json` and the version strings of `courier_preflight.py`, `renovate_check.py`, `status_digest.py` and the
  renovate selftest read 0.24.0 (the `execute.md.tmpl` Protocol line follows with the template owner's change).

## 0.23.0 — 2026-11-19

- **Effort.** The planning skill stops recommending the multi-agent effort mode and drops its explanation: `/effort max` is for the
  planning run only. Every phase of `wave-prompt.tmpl` (and the phase shells of `execute.md.tmpl`) gets one launch line OUTSIDE its fenced
  block, because a pasted first line starting with `/` runs as a command: `LAUNCH: /model fable · /effort high` for phases a and c,
  `LAUNCH: /model opus · /effort high` for b, d and e. `status-digest --prompt` prints that line before the block. The deep-reasoning keyword is typed by
  the user for one design turn and is never baked into a prompt; `CLAUDE_CODE_EFFORT_LEVEL` is never suggested (it overrides
  sub-agent effort). `executor`, `executor-frontend` and `researcher` default to `effort: medium`; ⚠gate executor calls and
  `researcher` + `model: opus` calls pass `effort: high` per call.
- **Phase c is one round.** No Workflows, auditors or verifications: DoD green on round 1 goes to `Next phase: b`, where verification
  lives. Advisory waves keep c → d, also without Workflows or auditors; their check is the scripted DoD.
- **SendMessage is not free.** It adds 0 to the agent counter but re-reads the agent's whole context: resume only the same task with
  < 5 min idle; otherwise a new executor with a relay file of ≤ 40 lines, counted against the 20. Exempt: courier retry and doc-sync
  phase B. Doubts to a researcher or auditor follow the 5-minute rule; the simplify fix round is a new executor.
- **No mid-run STOP IF from the orchestrator.** It adopts the verifier's minimal fix unless it cites evidence and logs each override as
  `override: <reason + evidence>`.
- **Handoff labels.** `handoff.md.tmpl` gains `DoD recipe:`, `Traps:` and `Spend:` (≤ 40 lines). `status_digest.py` reads them as logbook
  labels (`traps:` / `spend:` on the LAST LOG block) and prints a `SPEND` line from the latest handoff, truncated, inside its 40-line cap.
  Side tasks that surface mid-phase are queued for the close: the memory-index warning (`check-memory-index.py --brief`) now says so.
- **Spend report.** `spend-report` (`spend_report.py`, launcher) joins the plugin; every phase close runs
  `spend-report --phase <letter>` and copies its line 1 into the handoff `Spend:` label.
- **Tiers.** One rule replaces every own-tier rule: the orchestrator never implements first and never audits or verifies a diff in its own
  context; every audit goes to a fresh agent at the tier the table names, whatever the main model; the simplify pass runs `model: opus`
  in a fresh context. The tier-down when the main model is not the top one is gone; Haiku is for inventories only. Where the text named
  the main thread as Fable it now says "the orchestrator".
- **Selftests.** `status-digest-selftest.py` covers the launch line, the spend line, the new labels and asserts that `--prompt` output,
  `wave-prompt.tmpl` and `SKILL.md` carry no effort-mode keyword.
- **Renovation and sibling skills.** `renovate_check.py` copies `spend_report.py` (thirteen SCRIPTS) and flags brains that lack the
  `spend-report` close or the `launch-line`; `prompts-regen` carries each LAUNCH line into its prompts.html card; the own-tier and
  SendMessage wording of `business-context-generator`, `dependency-renovate` and `design-direction-architect` follows the rules above.
- **Version constants.** `plugin.json`, the `execute.md.tmpl` Protocol line and the version strings of
  `courier_preflight.py`, `renovate_check.py`, `status_digest.py` and the renovate selftest read 0.23.0.

Notes: run `claude plugin marketplace update adcm` and `claude plugin update adcm-toolkits@adcm`, then reload plugins or restart sessions.
Existing brains adopt the new phase prompts only through the renovation phrase.

## 0.22.2 — 2026-11-16

- **Hardened: coarse path.** The textual tamper check also runs on a normalised copy of the input (quotes and backslashes removed, home
  shorthand expanded), so a path split by quoting no longer slips past it.
- **Hardened: time budget.** Measured in CPU time (0.6 s) with a 3 s wall-clock safety net, so a loaded machine cannot trip it. On the
  attended main thread outside direct mode a command too costly to evaluate is denied instead of falling back to the coarse rules.
  Sub-agents, direct mode and unattended runs keep the coarse path.
- **Hardened: words too long to probe.** Brace lists are expanded before the length test; a path-changing command (`rm`, `mv`, `cp`,
  `chmod` and the like) or a redirection whose target is still too long to probe is denied on every thread. Long arguments to
  interpreters, filters, SQL or commit messages are unaffected.
- **Added: rule X3.** On the attended main thread outside direct mode a command whose evaluation exceeds the CPU budget (0.6 s) is denied
  as too costly; when only the 3 s wall-clock net trips (a stalled machine) the coarse rules apply instead. Brace lists: every
  alternative is judged on its own (the first 64 against the filesystem, all of them lexically up to 4096); ranges are not expanded;
  a path-changing command or redirection with an operand too long to probe, or with more than 4096 alternatives, is denied on every
  thread. On the coarse path the normalised copy also drops command-substitution spans.
- **Not changed on purpose.** Commands over 16 KB from sub-agents are still allowed unless they name the guard's paths, because writing
  files through large heredocs is normal sub-agent work.
- **Selftests.** 22 suites, 946 checks, 0 failures (full run of the untouched suites from the 0.22.1 run, plus this
  refresh of the guard, notify-stop and version-constant suites). Guard suites: `main-thread-budget` (118),
  `compaction-breaker` (54), `heavy-read-guard` (27), `guard-fuzz` (3). `--mutation` kills all 60 mutants over 9
  suites (main-thread-budget 35, compaction-breaker 9, heavy-read-guard 5, docsync-apply 3, plan-audit 3,
  memory-index-check 2, status-digest 1, artifact-guard 1, guard-fuzz 1).
- **Version constants.** `plugin.json`, the `execute.md.tmpl` Protocol line and the version strings of `courier_preflight.py`,
  `renovate_check.py`, `status_digest.py` and the renovate selftest read 0.22.2.

Notes: run `claude plugin marketplace update adcm` and `claude plugin update adcm-toolkits@adcm`, then reload plugins or restart sessions.
Nothing to copy: the artifact-guard template is unchanged since 0.22.0.

## 0.22.1 — 2026-11-16

- **Fixed: guard let calls through.** For a command with an environment-variable prefix followed by a path-taking verb (`mv`, `cd`),
  the guard resolved an internal marker as a path, raised an internal error and let the call through unchecked and uncounted. Found in
  live use one day after 0.22.0 through the guard's own error log. A line with unbalanced quotes also skipped the tamper rule.
- **Changed: an internal error no longer means "allow".** A parse-free fallback keeps the compaction lock and handoff gate, the Bash / Read
  budget, the Bash size caps and a textual tamper check. Filesystem probes never raise. State is updated before fragile work. Commands over
  16 KB, or evaluation over 0.6 s, take that coarse path without word-by-word parsing; on the attended main thread outside direct mode a command over 16 KB is denied (edit cap). A command over 16 KB that names the guard's state or installation is denied with its own reason.
- **Added: visible errors.** Internal errors show as `⚠ guard errors: n` in the counter line; `errors.log` lines carry event, tool, thread,
  frames and the offending word, and the file is capped at 200 lines.
- **Added: stricter tamper rule.** A relative word is resolved against every directory the line names; a line that touches the guard's own
  paths must be one plain read-only line (no heredoc, command substitution, comment or unbalanced quote).
- **Added: state recovery.** When a session's state is missing or unreadable, the guard rebuilds it from the session transcript (Bash and
  Read counts, compactions, handoff written) instead of starting at zero. Deleting the state resets nothing, and a session that predates
  the install starts with its real counts. A handoff counts on recovery only when the file on disk holds at least 300 characters. A new session after `/clear` still starts at zero.
- **Changed: tamper and Read details.** `pushd` and the builtin or command forms of `cd` are tracked, relative words and globs are
  resolved against every directory the line names, and a line the tokenizer cannot read is still judged line by line. Non-finite Read
  limits count as whole-file reads.
- **Selftests.** 22 suites, 938 checks, 0 failures. Guard suites: `main-thread-budget` (110), `compaction-breaker`
  (54), `heavy-read-guard` (27), `guard-fuzz` (3; fixed seed, 5000 structured inputs per run). `--mutation` kills all
  53 mutants over 9 suites (main-thread-budget 28, compaction-breaker 9, heavy-read-guard 5, docsync-apply 3,
  plan-audit 3, memory-index-check 2, status-digest 1, artifact-guard 1, guard-fuzz 1).
- **Version constants.** `plugin.json`, the `execute.md.tmpl` Protocol line and the version strings of `courier_preflight.py`,
  `renovate_check.py`, `status_digest.py` and the renovate selftest read 0.22.1.

Notes: run `claude plugin marketplace update adcm` and `claude plugin update adcm-toolkits@adcm`, then restart sessions or reload plugins.
Nothing to copy: the artifact-guard template is unchanged since 0.22.0.

## 0.22.0 — 2026-11-14

- **main-thread-guard.** New plugin hook `scripts/main-thread-guard.py` (SessionStart, UserPromptSubmit, PreCompact,
  PreToolUse, PostToolUse; registered in `hooks/hooks.json`, fail open) that keeps the main session orchestrating.
  Rules, first match wins: T0 (every thread: nothing in a session changes the guard's state folder or its own files,
  meaning the three files that decide whether it runs and the folders that hold them; on those paths, or when one of them is the working directory, Bash is limited to
  a read-only allowlist with no write redirection and no environment prefix, editors are denied, and scheduling tools
  whose text carries an escape phrase are refused). The rest apply to the main thread only: R1 (lock on the 3rd
  compaction), R1b (at the 2nd compaction every other tool is denied until a handoff of at least 300 characters is
  written: state, pending items, live agents, next step, resume prompt), M1 (memory index line over 150 characters),
  R6 (a status question, a prompt that is essentially the status phrase alone, gets 3 calls; ordinary prompts that merely
  contain the word are not capped), R3 (no whole-file reads of files over 40 KB or of plan docs, no image or PDF reads, no
  transcript dumps), X1 (no browser tools, no Artifact publish or read), X2 (edits over 20 lines, Bash scripts over 25
  lines), R2 (25 Bash/Grep/Glob and 8 Read calls per session; environment caps can only lower the defaults).
  Sub-agents are exempt after T0.
- **Direct mode.** `sin tanto lío` (one turn) and `modo directo` (sticky until `modo orquestador`) are honoured only from the owner's own prompt, never inside quotes, code, pasted blocks or hand-backs; they switch off R2, R3, R6, X1 and X2 but never T0, R1, R1b or M1.
- **Unattended runs.** Headless and SDK sessions count compactions and receive notes but are never denied anything except by T0; `ADCM_GUARD_FORCE=1` forces attended mode for tests.
- **Phase sessions with handoffs.** The execute.md protocol runs one clean session per phase (a implement, b gate, c
  gate fixes, d doc-sync and close, e production close). Each phase ends with `HANDOFF: <path>`, a file from the new
  `handoff.md.tmpl`; the guard stamps a `Main thread` metric line into it, and phase prompts open with a short guard
  note.
- **Two-phase doc-sync.** New `docsync_apply.py` (launcher `docsync-apply`) applies a JSON edit sheet with `--check` then `--write`, resolves marker placeholders and lints long lines; doc-sync is always one executor in two phases (`docsync-brief.md`), and the main session never writes a sheet.
- **Plan-audit gate (Step 6b).** New `plan_audit.py` (launcher `plan-audit`, `plan-audit-brief.md`): an auditor's
  contradiction report is sealed per wave with hashes; `--check` fails on a missing, failed, open or stale seal,
  `prompts-regen` refuses to render and the digest withholds the next prompt until it passes.
- **Status digest.** `status_digest.py` gains a PHASE line, `--prompt [WAVE:PHASE]` (prints the exact phase prompt), `--mrs` (best-effort open MRs/PRs, 8 s timeout), a STALE note when a handoff or commit is newer than the logbook, and a `main:` metric with a warning flag.
- **check-memory-index.** New `scripts/check-memory-index.py` (launcher `check-memory-index`): line length and token-estimate limits for memory indexes (`--file`, `--all`, `--brief`, `--json`); the guard runs it at session start.
- **artifact-guard v7 and media rule.** The owner-installed `artifact-guard.py` template retries before blocking;
  sub-agents return `MEDIA: sent` or `MEDIA: unsent: <paths>` and the main session sends unsent paths by path without
  opening them. The courier, executor-frontend and researcher agents carry the rule.
- **Renovate.** `renovate_check.py` detects the phase-protocol literals and reports `partial` until a brain is renovated; renovate and status briefs updated.
- **Selftests.** New `scripts/selftest-all.py` runs every `*-selftest.py` (`--only`, `--list`, `--mutation`): 21
  suites, 902 checks, 0 failures. New suites: `main-thread-budget` (89), `compaction-breaker` (43), `heavy-read-guard`
  (26), `memory-index-check` (11), `docsync-apply` (22), `plan-audit` (21). Extended: `artifact-guard` (33),
  `status-digest` (60), `prompts-regen` (20), `renovate` (27). Eight suites carry mutation controls that neutralise
  one marked condition each and require the suite to fail; `--mutation` kills all 44 mutants (main-thread-budget 22,
  compaction-breaker 7, heavy-read-guard 5, docsync-apply 3, plan-audit 3, memory-index-check 2, status-digest 1,
  artifact-guard 1).
- **Version constants.** `plugin.json`, the `execute.md.tmpl` Protocol line and the version strings of `courier_preflight.py`, `renovate_check.py`, `status_digest.py` and the renovate selftest read 0.22.0.

Notes: run `claude plugin marketplace update adcm` and `claude plugin update adcm-toolkits@adcm`, then restart open sessions. After the update the owner re-copies the artifact-guard template over the installed copy:
`cp "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/cache/adcm/adcm-toolkits/0.22.0/skills/execution-prompt-architect/templates/artifact-guard.py" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/hooks/artifact-guard.py"`.
Existing brains adopt the phase protocol only through the renovation phrase "Renueva el brain al protocolo vigente". The owner's global rule file is not touched by the plugin; its prose now defers to the hooks.

## 0.21.0 — 2026-11-13

- **Phone notification after long turns.** New Stop hook `scripts/notify-stop.py`, registered in the plugin's
  `hooks/hooks.json`. When a turn ran longer than `ADCM_NOTIFY_MIN_SECONDS` (default 300) and no notification was
  sent in it, the hook asks the main session to call the native `PushNotification` tool once, with `status:
  "proactive"` and a fixed minimal text (`Claude finished in <folder>` / `Claude needs you in <folder>`; the latter
  when the final message ends with a question).
- **Links stay last.** When the final message ends with the links block, the hook only emits a desktop notification
  (terminal sequence) instead of asking for a tool call, so the links remain the last lines.
- **Silent cases and switch-off.** `ADCM_NOTIFY=off` disables it. It also stays silent while background tasks or
  scheduled wake-ups are pending, on a re-entrant stop, in headless (`-p` / SDK) runs, and on Bedrock, Vertex and Foundry. No state file, no external service, no secrets.
- **"Notify the owner" rule.** `orchestrator-rule.md`, the artifact-courier skill, `execute.md.tmpl` (GUARDRAILS &
  CLOSE and section 2b step 5), `wave-prompt.tmpl`, dependency-renovate (gate and handover) and `renovate-brief.md`
  now tell the main session to notify once, right before the final message, on a delivery close, a stop that needs
  the owner, or a failed gate; never from a sub-agent.
- **Renovate marker.** `renovate_check.py` gains the `notify-rule` marker: brains generated before 0.21.0 report
  `partial` until renovated.
- **Selftests.** New `scripts/notify-stop-selftest.py` (27 checks); the renovate selftest covers the new marker.
- **Version constants.** `plugin.json`, the `execute.md.tmpl` Protocol line and the version strings of
  `courier_preflight.py`, `renovate_check.py`, `status_digest.py` and the renovate selftest read 0.21.0.

Notes: existing brains run "Renueva el brain al protocolo vigente" (renovate) once to pick up the new rule. The hook
ships with the plugin and needs no registration; in an old session, run `/reload-plugins` or restart once. Phone
delivery needs Remote Control connected and the `/config` toggle "Push when Claude decides"; the tool skips itself
when you are at the terminal.

## 0.20.0 — 2026-11-12

- **Launchers moved to `scripts/launchers/`.** claude.ai and Cowork refuse any plugin with a top-level `bin` folder, so
  the eleven launchers (`git mv`, history kept) and their README now live in `scripts/launchers/`. They resolve the
  plugin root one level deeper (`../..`); the scripts they run and their exit codes are unchanged.
- **SessionStart hook.** New `hooks/hooks.json` runs `scripts/launchers-path.sh`, which prepends the launchers
  folder to the Bash PATH by writing an `export PATH=…` line to `CLAUDE_ENV_FILE` once (it skips when the line is
  already there). It prints nothing to stdout and exits 0 in every case, so bare launcher names keep working in Claude Code.
- **`${CLAUDE_PLUGIN_ROOT}` fallback.** Where the hook does not run, call
  `${CLAUDE_PLUGIN_ROOT}/scripts/launchers/<name>`. Each skill that names a launcher says so once; briefs and
  templates keep the bare names.
- **One-sentence plugin description.** The plugin description is now one sentence (170 characters), identical in
  `plugin.json` and `marketplace.json`.
- **Shorter skill descriptions.** `execution-prompt-architect` and `design-direction-architect` descriptions are
  under 1,024 characters with every trigger kept.
- **Agents README moved.** `agents/README.md` is now `docs/agents.md`: every `.md` inside `agents/` loads as an
  agent, and the validator warned that the file had no frontmatter.
- **Selftests resolve the new depth.** The selftests that run a launcher (tailnet-preview, deps-smoke, design-board,
  explainer-video) point at `scripts/launchers/`.
- **Version constants.** `plugin.json`, the `execute.md.tmpl` Protocol line and the version strings of
  `courier_preflight.py`, `renovate_check.py`, `status_digest.py` and the renovate selftest read 0.20.0.

Notes: no behavior of any script changes. Owners who copied the hooks keep them; the new hook ships with the
plugin and needs no registration. In an old session, run `/reload-plugins` or restart once so the hook runs.

## 0.19.0 — 2026-11-08

- **Brain map.** The code-project-context generator now writes `map/` in the brain (`utilities.md`,
  `patterns.md`, `where-to-look.md`) from the scanner's candidates: shared helpers with their signature and an
  exemplar consumer, development patterns with their anti-pattern, and which doc answers what. Human columns
  are preserved on every refresh. The `map-refresh` launcher and its selftest keep it current by script.
- **Pattern families.** Planning now extracts a family when the same shape repeats: one generic base,
  per-entity subclasses that supply only their type and endpoint, and utility types instead of hand-written
  variants. The least code wins; the plan names the over-abstraction risk next to the saving.
- **Executors apply reuse.** `executor` and `executor-frontend` (also for frontend code) share a `## Reuse`
  block plus a TypeScript block: apply the plan's reuse verdict, look the map up before writing a helper, and
  report the `REUSED` and `RULE-OF-TWO` lines in the RETURN.
- **The generated skill keeps the map fresh.** The context skill gets a routing row (new code or shared logic
  goes to the map first), a rule «Maintain the map» and the script call in its section 2b.
- **`renovate-check`: `map` block.** New flag `map-step` and a deterministic step 1b; `SCRIPTS` stays at 7. A
  brain whose code has no `code-project-context-*` skill gets the map only through a context-generator run
  (STEP 4.6), never through renovation (`MAP n/a`).
- **dependency-renovate.** New skill that renews the dependencies of one project on demand. A deterministic
  plan comes first; one Sonnet executor ships one verified MR with every patch and minor bump; one Opus
  executor per major ships its own stacked Draft MR with migration notes; an Opus auditor gates; Claude never
  merges. Each run records a changelog entry and an MR description rendered by script.
- **deps-check.** Launcher with five subcommands (`preflight`, `plan`, `changelog`, `context`, `status`),
  exits 0/1/2/64 and one write flag, `--write`. Advisories come from the bulk endpoint, independent of the
  package-manager version.
- **deps-smoke.** Launcher that shoots one PNG per route and diffs a before and an after set, in pure Node.
- **Context generator: dependencies.md.** A mixed file rendered by script (declared and locked versions,
  runtime and CI pins) whose human Policy section is preserved on every refresh.
- **Scanner.** New `dependency_manifest` block, the real package manager instead of the npm label in pnpm
  repos, and `update.affected_context_files`.
- **merge-guard.** Also denies the auto-merge option of the GitLab merge-request create command. The owner
  reinstalls the hook to pick it up.
- **Tailnet preview link.** The delivery close can add a third preview link: an HTTPS tailnet URL served by
  `tailscale serve`, tailnet-only and never public, that opens the local preview from a phone on any network.
- **`tailnet-preview` launcher.** `doctor`, `up`, `status`, `url`, `down`, `list`; `--apply` is the only
  write flag. It keeps the dev server alive after the session (detached, `caffeinate`), checks port
  collisions and falls back to LAN-only without Tailscale.
- **Courier step 8b.** New field `Tailnet:`; the line is verified by curl. The guard is unchanged (29
  selftest cases).
- **Owner setup.** Tailscale Standalone, a neutral machine name, MagicDNS and HTTPS certificates, then
  `tailnet-preview doctor`.
- **Notes.** A brain whose code has no `code-project-context-*` skill gets the map only through a
  context-generator run (STEP 4.6), not by renovation (`MAP n/a`). The map reflects the working branch until
  it is merged. Brains on an earlier protocol line report `protocol-line` → `needed(execute)` and the
  renovation adds the map. The tailnet text lives in the plugin: no new renovate marker, no brain renewal.

## 0.18.1 — 2026-10-15

- **Mobile fix for `plans.html` / `prompts.html`.** The sticky topbar wrapped its wave chips into many rows
  (819 px of an 844 px phone viewport, 238 px on a 1440 px desktop) and hid the content. It is now one
  swipeable row (≤56 px) at every viewport size, with the theme toggle pinned at the edge; the hero padding
  shrinks at ≤768 px and reduced-motion also disables smooth scrolling. Both shells carry a `shell vN`
  marker (bump it whenever the style block changes).
- **Shell refresh in `plans-regen.py` / `prompts-regen.py`.** An existing regen-made page whose shell marker
  is missing or older than the template's gets its `<style>` block and marker replaced on the next regen
  (`shell: rebuilt vX→vN`), articles and hand-written hero untouched; `--check` reports it as stale
  (`would rebuild`) and writes nothing; a page regen never produced fails loudly.
- **Protocol 0.18.1** (`execute.md.tmpl` Protocol line, `renovate_check.py`, `status_digest.py`,
  `courier_preflight.py`). Brains run their own copies of the regen scripts under `scripts/`: refresh them
  with a renovation (`--force-outdated` when the copies count as custom) or by hand, then let the courier
  republish.

## 0.18.0 — 2026-10-14

- **design-board.** The design-direction-architect skill now builds one fixed design board by script, as a
  single HTML with five tabs: options, references (each with its public source URL), market, method and
  tokens. Three live options render in iframes; font, scale and colour toggles export the chosen tokens.
  Content lives in `board.json` plus fragments in `board.d/`; the board is registered in
  `.design/artifacts.json` with `regen: design-board build .`.
- **Scripts and launcher.** `scripts/design-board.py`, `scripts/capture.mjs` and the launcher
  `bin/design-board` (`doctor|init|capture|check|build|mark|adopt|log|pack`). Exit codes 0/1/2/64; for
  `capture`, 1 means some URL failed and 2 means the environment is not ready. Selftest of 24 cases with
  a generic Acme fixture.
- **Sources.** Awwwards joins the mined sources, a manual `.design/inspiration/` folder covers Pinterest,
  and the board gains a market research section.
- **Removed.** `contact-sheet.html`, `variants.html` and `extract-site.mjs` are gone;
  `curation-protocol.md` and `variant-preview.md` are folded into `board.md`.
- **Breaking.** `tokens.css` names move to the `--color-*` / `--step-*` / `--font-*` contract. Packs made
  before 0.18.0 regenerate with `design-board adopt`.
- **Agents.** Researcher agents may write one JSON fragment under `.design/board.d/`; `executor-frontend`
  treats the exported `tokens.css` as the source of truth.
- **Protocol.** The Protocol moves to 0.18.0 (`execute.md.tmpl` Protocol line, `renovate_check.py`,
  `status_digest.py`, `courier_preflight.py`). New reference `tokens-contract.md` and template
  `decision-entry.md.tmpl`.

## 0.17.0 — 2026-10-12

- **explainer-video.** New skill that records explainer videos of web apps with AI voice-over from JSON
  storyboards. The model only writes the storyboard; once the owner approves it, `scripts/record.mjs`
  (+ `lib/`) renders it with zero model turns: Playwright screencast, one TTS clip per step, ffmpeg mux,
  poster, contact sheet, verify report and manifest. Everything is config-driven (`baseUrl`, `allowHosts`
  guard that also checks redirects, `guionesDir` / `outDir` anchored to the config's own folder). Voice
  defaults to `edge:es-MX-DaliaNeural` with `piper` / `say` fallbacks that are never applied silently.
  `{{env:VAR}}` secrets are redacted in the logs both raw and URL-encoded. Flags `--check`, `--dry`,
  `--verify`, `--doctor` (synthesizes one word and reports an engine that cannot synthesize) and `--mute`;
  exit codes 0/1/2/3/4/64. Ships a Python selftest of 30 cases including an offline smoke E2E, a SKILL.md
  with the two-phase flow (storyboard → owner OK → script records), `references/`, `templates/` and
  generic Acme fixtures.
- **Launchers.** `bin/explainer-record` is the first Node launcher (it puts Node >= 20 first on PATH when
  an nvm 2x install exists); `bin/README.md` now covers both the Python and the Node launchers.

## 0.16.0 — 2026-10-05

- **Claude never merges.** `execute.md` declares a `Reviewer` (`> **Reviewer:** @handle (gitlab|github)
  · **Merge policy:** wait`) and §3 is fixed text: a wave ends with its MR open, pipeline green,
  simplify pass done and assigned to the Reviewer; the merge is a DoD-human row and wave N+1 starts
  only after MR N is merged. The `auto-merge` example is gone from the template, the executors and
  the orchestrator rule forbid merging and pushing code to the default branch; docs repos (ai-brain,
  marketplaces) keep committing and pushing to main directly.
- New PreToolUse hook `templates/merge-guard.py` (matcher `Bash|mcp__.*merge.*`): denies `gh pr merge`,
  `glab mr merge|accept`, merge API calls, MCP merge tools (`merge_merge_request`, `merge_pull_request`,
  `accept_merge_request`), and — while on main|master|develop|trunk — `git merge` / `git pull [--rebase]
  <remote> <other branch>` / `git rebase <other ref>` / `git reset --hard <other ref>`; also `git push`
  with a `merge_when_pipeline_succeeds`/`auto_merge` push option or a `<src>:<protected>` refspec
  (`HEAD:main`, `feature/x:main`). Tokenizer-based (wrappers, `bash -c`, `$()`, heredocs, comments),
  fail-open, 2 s git timeout; plain `git commit`, `git push`, `git push origin main` and sync forms
  (`git merge origin/main`, `git pull`, `git pull --rebase`) stay allowed, so docs repos are unaffected.
- The links block is printed **once per delivery close**, in the orchestrator's final message after
  the last courier RETURN; progress turns carry no links and no agent other than the courier returns
  URLs. `artifact-guard` v6 demands the block only when a courier returned (or the main session
  published) in the turn, evaluates the LAST message only, never hands over a self-built block, and
  blocks docs-touched-without-courier once with "delega el cierre en el courier".
- `courier-preflight` default report points to `--block-only` instead of printing the links marker.
- `renovate-check`: EXECUTE markers `reviewer-line`, `merge-rule`, `links-once` (+ `auto-merge`
  named when still present), `review:` line for a pending Reviewer, informational HOOKS block
  (`merge-guard` missing / `artifact-guard` outdated → `review:`, never `needed`).

## 0.15.2 — 2026-10-04

- Gate reports keep the brain's layout: the verifier brief's `REPORT PATH` is
  `qa/gate-<w>.md` for new brains or the existing per-wave layout (`qa/<wave>/gate-*.md`)
  when the brain already has one; renovate never changes an existing convention.
- `courier-preflight --set-active-account NAME` on a registry that declares no account and
  has no `url_<NAME>` family just declares `active_account` (exit 0) instead of failing;
  `--summary --account …` ends with the resolved account; `renovate-check` flags a registry
  with rows but no declared account as `review` with the command to declare it.
- Renovate's CONTEXT block ends with the plugin update: the executor reports
  `PLUGIN: <plugin>@<marketplace> <old> → <new>` and the main session runs
  `plugin marketplace update` + `plugin update` (or hands them to the owner) and reminds the
  reload — a refreshed context skill is not live until the installed plugin loads it.

## 0.15.1 — 2026-10-04

- The delivery close always prints the links of the CURRENT session's claude.ai account:
  the courier brief's `ACCOUNT` defaults to `auto`; the courier probes the registry's
  `url_<account>` families with the Artifact tool, works on the family that opens, seals
  it with `--mark-published … --account <x>`, records `last_session_account` in the
  registry so the next close starts there, and builds the `=== LINKS ===` block from that
  family (`courier-preflight … --block-only --account <x>`). A URL the session cannot open
  is never printed as the close. Trigger: a session on another account printed the
  registry's canonical URL after re-issuing the page, so the owner tapped a link of the
  other account.
- `artifact-guard.py` accepts any per-account stamp family (`published_at_<x>` /
  `sha256_<x>`) as publish evidence, so a close sealed under `--account` is not reported
  stale; it already accepted `url_<x>` links. Selftests: guard 16, preflight 10.
- `bin/` executables on the Bash PATH while the plugin is enabled (`courier-preflight`,
  `status-digest`, `renovate-check`, `plans-regen`, `prompts-regen`): bare, prefix-stable
  commands for the main session and the courier (POSIX sh wrappers that exec the plugin's
  own script with `PYTHONDONTWRITEBYTECODE`).
- Registry seal denied by the auto-mode classifier ("Create Public Surface" on a local
  `artifacts.json` write): the courier returns `REGISTRY: blocked by permissions: <exact
  command>` and the main session hands the command to the owner to run with `!`, never
  runs it itself. The documented remedy is an `autoMode.allow` exception in the owner's
  user settings describing the seal as a local file edit (README), not a permission
  bypass.

## 0.15.0 — 2026-10-03

Lessons from the first three real renovations.

- `plans-regen.py`: an inline-code `<!--` no longer opens an HTML comment that swallows the
  rest of the document (two real trackers lost 60–85 % of their detailed plan); wave ids
  without a digit or with a lowercase suffix (`WX`, `WSKILL-ARCH`, `W2a`, `WC-V2`) get their
  badge, Gantt row and task cards; free-text wave references resolve against the wave map's
  known ids first (digit-bearing ids stay as a fallback for maps that are incomplete); a link
  whose URL is a code span can no longer inject attributes (XSS);
  `--check` exits 3 on a hand-maintained layout (keep `regen: none`); `--init` on an existing
  file needs `--force`. New `plans-regen-selftest.py`.
- `prompts-regen.py`: lowercase-suffix ids; multiple deliveries per wave (`## Entrega|Delivery`
  headings, one `<pre>` + copy button each; single-delivery waves render byte-identically);
  status badges no longer show a literal `<strong>`; `--closed summary` (default) renders
  closed waves as a title + badge + note instead of the full prompt, so the page stays under
  the courier's re-issue size and keeps its URL (`--closed full` = the previous render);
  `--init` without its template exits 2 instead of a traceback; `--init --check` creates
  nothing. New `prompts-regen-selftest.py`.
- `status_digest.py` finds `courier_preflight.py` from a brain copy (newest installed plugin
  as a last resort); `courier_preflight.py` is now the seventh script copied into
  `<docs_dir>/scripts/`; `renovate_check.py` flags brain scripts that read templates from a
  plugin cache path (`cache-dep`), which break when the cache is purged.
- `courier_preflight.py --account NAME` / `--mark-published … --account` /
  `--set-active-account`: per-account URLs (`url_<account>`, `active_account`) are first-class;
  the courier never re-issues on another account unless the brief says
  `REISSUE ON OTHER ACCOUNT: yes` (brief field `ACCOUNT:`); the re-issue threshold moves from
  300 KB to 600 KB (`--threshold-kb 600`): compacting closed waves alone left pending-heavy
  trackers (400–520 KB) above 300 KB, so they would still get a new URL at every close.
  New `courier-preflight-selftest.py`.
- Policies made unambiguous: the agent budget is **20 per session** (planning run, each wave's
  clean session and a renovation are separate sessions); a ⚠gate verifier that must produce a
  report returns it under `REPORT:` and the main session saves it verbatim (third explicit
  exception to the pure-orchestrator rule); renovate's generator checks apply only to rows
  whose `regen` uses the generators; census drift caused by renovate is a ≤20-line SCOPE fix,
  not a re-plan.

## 0.14.2 — 2026-10-03

- `renovate_check.py` gains the **RULES** block: it resolves the project's auto-memory
  directory (`$CLAUDE_CONFIG_DIR/projects/<sanitized container>/memory/`, override
  `--memory-dir`, skip `--no-rules`) plus the container's `CLAUDE.md`/`AGENTS.md` and the
  brain `README.md`, and flags obsolete protocol notes with a versioned pattern list: old
  protocol versions, pre-0.14 role assignments, the courier spawned as `general-purpose`,
  "read task.md at start", "artifact-courier does not exist", sub-agents sending media
  (`fix`), and prompts-only regen / plans.html by hand / guard-counts-main-only / historical
  version mentions (`review`). Negated or current wordings ("never reads task.md",
  "sub-agents have no SendUserFile", the general-purpose fallback) are not findings; a
  finding already quoted in a `**Superseded (protocol …)**` note is dropped, so the block is
  idempotent. The checker never writes memory and never scans a config dir's own CLAUDE.md
  or ORCHESTRATOR.md. Selftest: 20 cases.
- Renovate's executor brief and `references/renovate.md`: the RULES block appends a dated
  `Superseded` note at the end of a memory file (never edits or deletes a line), marks the
  `MEMORY.md` hook, and edits CLAUDE.md/AGENTS.md lines in place; `review` findings go to
  the owner.

## 0.14.1 — 2026-10-03

- `execution-prompt-architect`: **renovate** — one phrase ("renovate the brain" / "renueva el
  brain al protocolo vigente") upgrades an existing brain to the current protocol without
  re-planning. `templates/renovate_check.py` (stdlib, deterministic) reports per block what is
  missing — `scripts/` copies (and copies them with `--copy-scripts`), `artifacts.json` rows
  without `regen` (with the suggested `--set-regen` command), `execute.md` markers (agent
  types, model rule, status-digest line, `LAST LOG` resume, `Next:`/`blocked`, `SKILLS:` on
  pending waves, protocol line), the `task.md` pending-human section, the code-context skill
  name — plus `--invariants` (counts renovate must not change) and `--all-modules`. Exit 0
  up-to-date · 1 needed · 2 unparsed · 64 usage. `references/renovate.md` is the flow for the
  main session; `templates/renovate-brief.md` the per-block executor brief; `templates/
  renovate-selftest.py` 15 cases (two audit rounds: header prefixes, wrapped skill lines,
  protocol mismatch, symlink-safe copies, unparsed registries, line-cap ordering).
- `execute.md.tmpl` now carries `> **Protocol:** adcm-toolkits <version>` under the title, so
  the checker and future upgrades know which protocol a brain was generated with; a selftest
  case asserts that plugin.json, the template line and the checker version agree.

## 0.14.0 — 2026-10-03

- New `agents/` catalog — the tiers of the orchestration protocol as plugin agent types, so
  the default model and the tool set of a delegation are fixed by the definition, not by the brief:
  `adcm-toolkits:courier` (Sonnet, `artifact-courier` preloaded, no Edit/Write),
  `adcm-toolkits:auditor` (Opus, read-only: Read/Grep/Glob/Bash, effort high),
  `adcm-toolkits:executor` (Sonnet, all tools), `adcm-toolkits:executor-frontend` (Sonnet,
  the `frontend-design` skill preloaded ≈2.5k tokens per spawn, builds inside the `.design/`
  pack), `adcm-toolkits:researcher` (Sonnet by default, `model: opus` per call, web + browser,
  no writes except captures) and `adcm-toolkits:digester` (Sonnet, read-only, status-digest
  fallback). `agents/README.md` has the table and the measured preload cost.
- Delegation rule across the six skills, the execution templates and `orchestrator-rule.md`:
  an `adcm-toolkits:*` type fixes the tool set and the default model; the tier rules still set
  the model per call (`executor` + `model: opus` on ⚠gate waves, `auditor` + `model: sonnet`
  after the Opus quota); `general-purpose` needs an explicit `model`. Briefs carry a `SKILLS:`
  line (the wave's "Skills to load"): area knowledge lives in skills loaded per brief, never in
  per-area agents. Fallback when the plugin is absent: `general-purpose` + explicit model.
- Plugin agents load at the next session or `/reload-plugins`.
- `artifact-guard.py`: the stale-artifacts message now names `adcm-toolkits:courier` (the
  `general-purpose` + `model: sonnet` form stays as the no-plugin fallback); selftest 13/13.

## 0.13.0 — 2026-10-03

- `execution-prompt-architect`: new `templates/status_digest.py` (stdlib, deterministic) answers
  "where did we leave off" from `task.md` in ≤40 lines — project, git state, wave counts and the
  waves in progress / blocked / ready, the newest logbook entry (date, wave, `[PARTIAL]`, next,
  blocked, agents used), pending human actions in any of the four shapes real trackers use,
  and the artifact preflight line. Exit 0 ok · 1 partial · 2 unparsed · 64 usage. `--entry K`
  prints one logbook entry in full; `--json` for tools. Tolerates ES/EN headings in the same
  file, extra glyphs with tags, non-numeric wave ids, malformed rows, unsorted logbooks and
  leftover template placeholders.
- `templates/status-brief.md`: the Sonnet fallback brief used only when the digest exits 2.
- `templates/status-digest-selftest.py`: 28 synthetic cases (RED→GREEN), including the
  silent-failure traps two audit rounds found: rows without a glyph, a mid-line `<!--`,
  undated or indented headings, an unrecognised or header-only pending section, `W2a` vs
  `W2`, "Blocked: None of …" kept as a blocker, and CLI hardening (minimum width, line
  floor with NEXT always kept, `--entry` cap, `..` in `--module`, git timeouts).
- The main session never reads `task.md`, `execute.md` or the plans to learn project state:
  session-start section in SKILL.md, hard rule, `orchestrator-rule.md`, §2/§4 of
  `execute.md.tmpl` and the wave prompt all point to the digest; the script is copied to
  `<docs_dir>/scripts/` at planning time.
- `task.md.tmpl`: logbook entries carry a `Next:` label and new trackers get a canonical
  `## DoD-human pending` table, so the digest needs no heuristics on new projects.

## 0.12.2 — 2026-10-03

- `artifact-courier`: verified that sub-agents have no `SendUserFile` tool (they do have the
  Chrome tools). The courier now always returns `MEDIA: unsent: <paths>` (recording a GIF to
  disk when asked) and the main session sends the files; procedure step 9, SKILL.md and the
  execution-prompt-architect close template say so.

## 0.12.1 — 2026-10-03

- `artifact-courier`: the courier now checks its own tool list first and returns
  `blocked: no Artifact tool in this session` when the Artifact tool is absent (headless
  `-p` runs expose none to any agent), so the main session reports instead of
  investigating. Found in the first end-to-end run.
- `artifact-courier`: `regen: none` marks a hand-maintained HTML (mockups, one-off pages);
  the preflight stops flagging it `needs-regen` and the courier publishes the file as it is.
  Set it with `courier_preflight.py <docs_dir> --set-regen <file> none`. A stamped
  hand-maintained row whose source docs are newer than the HTML is `fresh`, not `regen-due`
  (found in the first end-to-end run: two rows stayed stale after a successful publish).
- `artifact-courier`: procedure step 7 and the brief say where the commit runs — inside the
  repository that contains the registry, which is often nested in a container that is not a repo.

## 0.12.0 — 2026-10-03

- New skill `artifact-courier`: the delivery close of a session runs in one Sonnet
  sub-agent per batch (normally one), never in the main session. `scripts/courier_preflight.py` classifies every
  row of `artifacts.json` (fresh / stale-inplace / stale-reissue above ~300 KB / new /
  missing / needs-regen), runs each row's `regen`, pages the live version the Artifact
  tool requires before an in-place republish, applies the identical-content retry rule,
  re-issues oversized artifacts keeping `previous_url`/`reissued`, stamps `published_at`,
  `version` and `sha256` atomically, sends the visual-check media and returns a status
  table plus the phone-tappable links block the main session pastes verbatim
  (`templates/courier-brief.md`, ≤40 lines).
- `execution-prompt-architect`: `templates/plans-regen.py` — `plans.html` is now generated
  by script from the four plan documents (`--init`, `--check`, ES/EN name sets, wave
  statuses from `task.md`, CSS Gantt from the timeframe) and never hand-rendered; both
  generators and both `.tmpl` shells are copied next to each other into the brain's
  `scripts/` and the exact command lives in the row's `regen`. New `courier` role (Sonnet
  always, one per batch — 1 of the 20 reserved, no Opus quota) and a `capture` role
  for the visual check; closes delegate to it; repo paths, hashes
  and pending DoD-human now sit ABOVE the links block, which is always the last lines.
- `artifact-guard.py` v5: trusts registry stamps (`published_at` ≥ mtime or an equal
  `sha256`) as publish evidence, evaluates the links block once over the union of modules
  closing in the turn, and its stale message points to the courier instead of asking the
  main session to read the live version; still fail-open. Ships
  `artifact-guard-selftest.py` (stdlib, RED→GREEN cases).
- `design-direction-architect`: the contact sheet and the variants page are published by
  the courier; the closing block becomes plain Markdown bullets grouped by label prefix.
- Pure-orchestrator hard rule across the six skills
  (`execution-prompt-architect/references/orchestrator-rule.md`): the main session briefs
  sub-agents with an explicit model, reads their returns and decides; Sonnet executes and
  publishes, Opus investigates and audits; the owner's phrases `sin tanto lío` (one task)
  and `modo directo` (until `modo orquestador`) switch the rule off.

## 0.11.0 — 2026-09-19

- `business-context-generator`: mines EXISTING sources before interviewing — sales
  decks, database migrations and price catalogs, quoting tools, a sibling venture's
  execution docs, brand tokens and memory files — fanning out one sub-agent per
  source family under the same 20-agent tiered protocol; consolidates a fact sheet
  where every fact carries its source path, date, confidence and confidentiality
  class, then interviews only for the UNKNOWNs.
- `execution-prompt-architect` / `references/project-structure.md`: documents the two
  container homes (own ventures `~/<venture>/` vs. client work
  `~/clientes_projects/<client>/`), the three supported positions of `ai-brain`
  (canonical `ai/ai-brain/`, container-root `ai-brain/`, `docs/ai-brain/` + mandatory
  symlink) and why the `artifact-guard` Stop hook only discovers two of them,
  marketplace naming variants (`-admin`, `-common`, `-commercial`, `-platform`,
  `-academic`), the bilingual document-name sets (rule 9, `task.md`/`execute.md`
  never translate), and Day-0 `directory`-source marketplace registration for a
  brand-new client (rule 10).
- `execution-prompt-architect` SKILL.md: filenames now explicitly follow the
  venture's chosen document-name set, not just the interaction language; orchestrator
  direct fixes (the ≤~20-line escalation-ladder shortcut) must be LOGGED in the
  `task.md` logbook; Step 7 reworked into "the visual artifacts" — `plans.html`
  (stakeholders) plus `prompts.html` (the operator, on a phone; regenerated from
  `execute.md` §7's `### Wave <ID>` headers, never hand-edited) — both registered in
  `artifacts.json` and republished on change; the registry/guard discovery
  documented against the two positions it can actually see.
- Templates: `execute.md.tmpl`, `wave-prompt.tmpl` and `task.md.tmpl` gained the
  `orchestrator fix:` logbook field, the `prompts.html` regeneration step
  (`prompts-regen.py`) in the doc-sync close, and the doc-name-set note in every
  "keep the document name" instruction (6 templates). Ships `prompts-regen.py` +
  `prompts-html.tmpl` — the `prompts.html` generator script and its HTML shell.
- `code-project-context-generator`: container/brain detection now points at
  `project-structure.md`'s "Where ai-brain may live" and documents the
  `-common`/`-platform`/`-commercial` marketplace variants.

## 0.10.0 — 2026-09-15

- Reuse-first planning, comment policy, and a code-simplifier pass over every wave's
  integrated diff before the final DoD run.

## 0.9.1 — 2026-09-15

- `design-direction-architect`: the research phase before any UI is built.

## 0.9.0 — 2026-09-07

- `agentic-seo-report`: SEO + agent-readiness audits with confidentiality
  guardrails.

## 0.8.0 — 2026-09-06

- Orchestrator/auditor/executor tiers (Fable orchestrates, Opus audits and runs
  gates, Sonnet implements) with an escalation ladder.

## 0.7.1 — 2026-09-05

- Agent budget of 20 with tiered roles (executor implements, opus/sonnet
  sub-agents audit).

## 0.7.0 — 2026-09-02

- Hard cap of 5 sub-agents per phase and per wave session (the multi-agent effort mode included).

## 0.6.6 — 2026-09-02

- Close block always delivers `localhost` alongside the LAN IP.

## 0.6.5 — 2026-09-02

- `artifact-guard` v3 enforces the close-links FORMAT (Markdown link per line, last
  lines of the message, nothing after).

## 0.6.4 — 2026-08-28

- Closes are read on a phone: tappable links + media last.

## 0.6.3 — 2026-08-28

- Hardened `artifact-guard` against review findings.

## 0.6.2 — 2026-08-28

- Published artifacts registry + deterministic close guard (plus pre-publish review
  fixes).

## 0.6.1 — 2026-08-27

- Two hard rules learned in real wave execution; everything AI lives under `ai/`
  (`ai/ai-brain` + `modules/<mod>` lazy doc).

## 0.6.0 — 2026-08-25

- Codified the project container convention (`projects/` grouping, one git repo per
  engineering project, ALL docs in `ai-brain`; review fixes and template sync).

## 0.5.0 — 2026-08-17

- Self-contained wave prompts + usage-map (shared surfaces → consumer census).

## 0.4.0 — 2026-08-03

- Added the `business-context-generator` skill.

## 0.3.2 — 2026-07-04

- Project name + timeframe plan + Timeline Gantt.

## 0.3.1 — 2026-06-25

- Baked the code-legibility (anti indentation-hell) convention into generated
  plans; wave Status markers enforced at close (§7); mandatory VISUAL CHECK for UI
  waves.

## 0.3.0 — 2026-06-12

- Added the `execution-prompt-architect` skill.

## 0.1.0 — 2026-06-06 / 2026-06-07

- Initial public release; `code-project-context-generator` enhanced into a richer,
  refreshable knowledge base; marketplace translated to English with per-skill
  READMEs.
