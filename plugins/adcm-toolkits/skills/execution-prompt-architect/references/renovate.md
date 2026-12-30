# Renovate an existing brain

Read on 'renovate the brain', 'upgrade the brain', 'renueva el brain' or 'actualiza el protocolo'. It brings an older
brain up to the checker's target (`renovate-check --version`) and never re-plans: wave scope, state and logbook stay.

## 0. Requirement and snapshot
Deterministic first, model second. `{{skill_dir}}` = this skill's base dir; `<docs_dir>` = the brain. A plugin shipping
`renovate_check.py` must be loaded (`/reload-plugins` or a new session); its `scripts/launchers/` launchers (`status-digest`,
`renovate-check`, `plans-regen`, `prompts-regen`, `map-refresh`, `plan-audit`, `docsync-apply`) run bare; without the plugin: `python3 {{skill_dir}}/templates/<script>.py`.
- Never read `task.md` or `execute.md`. State: `status-digest --brain <docs_dir>`
- Snapshot (pasted into every brief): `renovate-check --brain <docs_dir> --all-modules --invariants`
  Exit 0 `up-to-date` (stop: 0 agents) · 1 `needed(<blocks>)` · 2 no brain or unreadable · 64 usage.

## 1. Scripts (deterministic, 0 agents)
`renovate-check --brain <docs_dir> --all-modules --copy-scripts` copies the missing SCRIPTS files into
`<docs_dir>/scripts/` and replaces the `outdated` ones (an untouched copy of an older release, known from `script-releases.json`; the block is `needed`): plain `--copy-scripts` refreshes missing and known-release copies. Any other differing copy is `custom` (`SCRIPTS ok · custom: <file>`): informational, never blocks `up-to-date`, never touched. LIST every `custom:` copy to the owner and ASK before `--copy-scripts --force-custom` (the old `--force-outdated` is a deprecated alias), whatever the Protocol line says; never force silently. A copy taken from a plugin newer than the installed one also reads as custom. After the refresh, run plans-regen and prompts-regen so the pages take the new shells. Only `cache-dep: <file>` (a script reading `plugins/cache/`) needs an executor.

## 1b. Map (deterministic, 0 agents)
On `MAP missing` or `MAP partial` (or `MAP ok` with `review: map has no project block`), in the block order after
RULES and before CONTEXT, the orchestrator runs `map-refresh --project <root> --brain <docs_dir>` (a module brain:
`--brain <docs_dir>/modules/<m>`); `<root>` is the context skill's `**Usual root path:**`. Root unresolved →
`map-refresh --brain <docs_dir> --init`: the three shells, so `MAP ok` plus the review line until a project run
(their check gives exit 0, `MAP: fresh` and `note: no project block`).
A dir whose EXECUTE is already ok and whose MAP is `missing` | `partial` gets no executor: the orchestrator adds its
README `map/` row at the close as a logged ≤20-line fix, verbatim from `references/project-structure.md` rule 7 (still
0 agents), and the audit gate checks it like any other dir. Never an executor, never a commit: the close's doc-sync
commit carries `map/`. Exit 0 written | unchanged | fresh · 1 stale · 2 missing | unresolved · 64
usage. The words differ: the check's `partial` = 1-2 map files absent or without the `map-refresh: scan` marker; the
refresh check's `missing(<file>)` = a map file absent or without that marker (shells without a project block are `fresh`).

## 2. One executor per needed block
For EVERY block in `needed(...)` (state `missing`, `partial`, `unparsed`; RULES: `needed`), ONE `Agent(subagent_type:
"adcm-toolkits:executor")` (sonnet) with `{{skill_dir}}/templates/renovate-brief.md`, the check output and the snapshot.
- Order, sequential: SCRIPTS (cache-dep) → ARTIFACTS → EXECUTE → TASK → RULES → MAP (step 1b, no executor) → CONTEXT.
  Modules after the root.
- EXECUTE keeps the brain's gate-report path (`qa/<wave>/gate-*.md` when `qa/` has per-wave folders) when aligning §1/§7.
  Since 0.16.0 `lacks` can name `reviewer-line`, `merge-rule`, `links-once` or the retired merge policy (`auto-` + `merge`, in §3 only).
  Since 0.22.0 `lacks` can name `phase-sessions`, `handoff-token`, `docsync-check`, `plan-audit-check` or `main-thread`: the executor
  copies the matching sentences from the current `execute.md.tmpl` (brief line PHASES) into pending waves' prompts and §1/§2b/§4;
  executed waves are never re-split or re-audited; once the execute block is ok, run SKILL.md Step 6b once for the pending waves. `--copy-scripts` also brings `plan_audit.py`, `docsync_apply.py` and (0.23.0) `spend_report.py` (since 0.26.0 sixteen SCRIPTS files: also the handoff template, the two briefs, `session_plan.py`, `brain_lock.py` and `env_census.py`, which siblings: `prompts-regen.py` exits 1 without `session_plan.py`; `status_digest.py` falls back to the single-session output; `session_workspace.py` is never copied to a brain).
  Since 0.23.0 `lacks` can name `spend-report` (no `spend-report --phase` in the phase prompts) or `launch-line` (no `LAUNCH: /model` line): the executor copies them from the current `execute.md.tmpl`/phase prompts.
  Since 0.24.0 `lacks` can name `evidence-ask` (no `mr-evidence capture` literal): the executor copies it from the current `execute.md.tmpl` (§7 phase a step 3a + the VISUAL CHECK evidence paragraph).
  Since 0.25.0 `lacks` can name `session-rule` (no `previous wave of its own session`: the §1 principle 12, the §3 merge-policy paragraph and the §4 wave-start line) or `brain-lock` (no `brain-lock commit`: the §2b phase-B bullet that carries the `--check` / `--write` / `status-digest` run, plus the §2b step-9 sentence `brain-lock --brain … commit … --push --` that the bullet's "step 9" points at): the executor copies only those places from the current `execute.md.tmpl`; §7 prompts and the plan-audit seal stay untouched.
  A renovated brain stays IMPLICIT: one unnamed session, no `SESSION:` lines, §7 prompts and the plan-audit seal untouched, behaviour unchanged (the §3 text itself says a wave map with no `Session` column is one implicit session, wave N+1 after MR N). Renovation never plans sessions: «planifica sesiones» is the separate opt-in that re-plans the PENDING waves into sessions and milestones, re-seals plan-audit and prints the workspace commands (`references/sessions.md`).
  Since 0.34.0 `lacks` can name `prompts-line` (no `The prompts line closes every session end`): the executor copies the §2b paragraph and the §4 phase-close sentence from the current `execute.md.tmpl` and leaves the §7 prompts alone. Neither section names a wave, so no plan-audit fingerprint changes and the seal stays valid. A pending wave's frozen prompt learns the rule from the `artifact-guard` Stop hook, so the owner refreshes that hook (HOOKS line below).
  Since 0.19.0 `lacks` can name `map-step` (no `map-refresh` call in §2b): the executor writes the template's §1 principle 9
  map sentences, the §2b step 1 **map** field, the step 6 `map-refresh` call and the step 7 wording.
  The executor writes the template's text: the `> **Reviewer:** <handle> (<forge>) · **Merge policy:** wait` line under the Protocol line,
  §1 principle 12, §3 (2-row table + the `**Claude never merges.**` paragraph), the §2b paragraph `exactly once per delivery close` (steps
  5/7 consistent: no guard-built block, no links every turn) and, in §7, only the ☐ 🔄 ⛔ ⏸ prompts (precondition previous MR merged,
  delivery = open the MR + assign the Reviewer, never merge, close = links once + a `Para ti` line `MR !N → review and merge (<reviewer>)`).
  Reviewer unknown → `_pending — owner sets it_`: `review: reviewer pending → owner sets @handle` (never `needed`); "Para ti" asks for it.
- HOOKS (informational, never `needed`; JSON `blocks.hooks`): `review: merge-guard hook missing …` / `review: artifact-guard hook missing |
  outdated …` name what `$CLAUDE_CONFIG_DIR/hooks` (else `~/.claude/hooks`) lacks, or an artifact-guard that differs from
  `templates/artifact-guard.py` (`unknown`, no line, when that template is not beside the checker). Renovation never installs hooks: the
  final message hands the owner a scratchpad install script to run with `!`.
- SESSIONS `review: sessions implicit · N open waves → offer the owner "planifica sesiones" (plan sessions)` (notice only: never `needed`, never changes the exit code or the last line, shown on an up-to-date brain too; JSON `blocks.task.sessions_implicit` + `open_waves`): printed when the wave map has no `Session` column and N >= 6 waves are not closed (✅ 🔀). The final message relays it to the owner as ONE offer sentence ("N open waves run as one implicit session; say «planifica sesiones» to split them into sessions"); the renovation never plans sessions, that stays the separate opt-in run.
- ARTIFACTS `review: no active_account declared` is not in `needed`: the final message gives the owner
  `courier-preflight <docs_dir> --set-active-account <name>` (declarative when no `url_<name>` family exists).
- RULES (`needed` on `fix` findings): the checker resolves its targets itself (project memory dir from
  `$CLAUDE_CONFIG_DIR` + the container path, container `CLAUDE.md`/`AGENTS.md`, brain `README.md`; `--memory-dir PATH`
  overrides, `--no-rules` skips; the old linear merge rule "wave N+1 waits for MR N", stated without the previous wave of its own session, is a `fix`: `linear-merge-rule`). `fix` → ONE executor with the RULES block; `review` findings go to the owner in the
  final message, untouched. The memory lives outside the repo: never committed.
- MAP (`needed` on `missing` | `partial`; JSON `blocks.map` = {state, missing, blocks}) never gets an executor: step 1b.
  A brain whose code has no `code-project-context-*` skill gets `MAP n/a`: the map arrives only by a context-generator
  run (STEP 4.6), never by renovation.
- CONTEXT last, only on `CONTEXT ok (<skill>)`: its executor runs STEP 4.5 `--update`, adds the map routing rows and the rule
  «Maintain the map» to the skill's `SKILL.md` when it lacks `map/utilities.md`, patch-bumps the context plugin (else
  `plugin update` does nothing), commits + pushes its repo and RETURNs `PLUGIN: <plugin>@<marketplace> <old> → <new>`; the main session then runs `claude plugin
  marketplace update <marketplace>` and `claude plugin update <plugin>@<marketplace>` (no CLI → hand both to the
  owner) and reminds `/reload-plugins` or a new session. `n/a` is skipped.
- A block that returns `STOP` (an invariant would change, or it needs re-planning) goes to the user.

## 3. Audit gate
ONE `Agent(subagent_type: "adcm-toolkits:auditor")` (read-only), brief ≤40 lines:
- `git -C <docs_dir> diff --stat`: only the expected files, no deletions of history; the INVARIANTS line (s7 headers,
  h2 sections, logbook entries, wave rows) before and after: identical (`lines=` may grow);
- generators: `plans-regen --check` / `prompts-regen --check` only for rows whose `regen` uses them
  (`regen none` is not checked; exit 3 = hand-maintained layout, leave it);
- `map-refresh --brain <docs_dir> --check` → exit 0 for every dir with a map (root and each module's `--brain`); in the
  diff, `map/` holds only new files or regenerated blocks, plus the brain README's `map/` row;
- `renovate-check --brain <docs_dir> --all-modules` → `RENOVATE: up-to-date`; a public brain also gets the privacy grep.
Findings go back to the SAME executor only under the 5-minute rule (`SendMessage`, < 5 min idle), else to a new executor with a relay file of ≤ 40 lines.

## 4. Close
- Doc-sync in the brain's own repo is ONE sonnet executor (`templates/docsync-brief.md`, two phases): the logbook entry
  `[REFRESH] protocol <target>` (with its `Next:` line) goes in as a `docsync-apply` sheet, then commit + push. The main session writes no sheet.
- ONE `Agent(subagent_type: "adcm-toolkits:courier")` with the `artifact-courier` skill's `templates/courier-brief.md`,
  `REGEN: yes`; the LAST courier RETURN's links block goes last in the final message, once. Rows never sealed (decks, demos) are republished and sealed once.

## 5. Idempotency, budget, drift
Repeating the phrase on a renovated brain prints `RENOVATE: up-to-date`, 0 agents. Typical budget 4-7 of this session's 20
(executors 2-5, auditor 1 with 1 Opus quota — `model: sonnet` once the Opus quota is spent —, courier 1). Census drift: renovate adds `artifacts.json`
rows, so the next wave's SCOPE census may STOP: re-run it, fix its `expected` line (≤20-line shortcut, logged), never re-plan.

## Sessions without the agent types
No `adcm-toolkits:*` types (not reloaded): `Agent(subagent_type: "general-purpose", model: "sonnet")` with the same
briefs, one per block ("Renovate this brain to the current protocol: apply each block the check lists from
`renovate-brief.md`, one sonnet agent per block"). Two states go back to the owner: `needed(scripts)` after a failed copy
(`failed x (symlink)`, read-only dir) and `ARTIFACTS unparsed` (a registry `--set-regen` cannot repair).
