# RENOVATE BRIEF (fill every {{...}}; this file is the Agent prompt; ONE brief per needed block)
# Agent(subagent_type: "adcm-toolkits:executor") (no such type in this session → `Agent(subagent_type: "general-purpose", model: "sonnet")` with the same brief). Order: SCRIPTS (cache-dep) → ARTIFACTS → EXECUTE → TASK → RULES → MAP → CONTEXT, root brain first, modules after; CONTEXT last. MAP has no executor and no brief: the orchestrator runs `map-refresh` (renovate.md step 1b, 0 agents). 1 of the 20, 0 Opus quota.

BLOCK: {{SCRIPTS | ARTIFACTS | EXECUTE | TASK | RULES | CONTEXT}}   Module: {{modules/<m> | none}}

TASK: Bring the block above of {{docs_dir}} to the checker's target protocol (`renovate_check.py --version`).
  renovate_check.py reported: {{output of renovate_check.py --brain <docs_dir> [--module <m>]}}
  INVARIANTS snapshot (must stay identical): {{INVARIANTS line of --invariants}}

FILES (only those of the block):
  SCRIPTS   only the `*.py`/`*.sh` the check lists as `cache-dep` (the one SCRIPTS case; copies are the orchestrator's).
  EXECUTE   {{docs_dir}}/execute.md: surgical Edit only; §7 only PENDING waves (not ✅/🔀: ☐ 🔄 ⛔ ⏸). When that dir's MAP is not n/a,
            also {{docs_dir}}/README.md, ONLY its `map/` row.
  TASK      {{docs_dir}}/task.md (the module's own when set).
  ARTIFACTS {{docs_dir}}/artifacts.json, only through `courier_preflight.py --set-regen`.
  RULES     the files in `--json` `blocks.rules.findings` (memory files = `<memory dir>/<file>`, or relative to `<config>/projects/` when several dirs; the text shows at most 6).
  CONTEXT   only the `auto` files of the project's context skill (cpcg STEP 4.5 `--update`), its `SKILL.md` when that file lacks `map/utilities.md`, and that plugin's `plugin.json` (patch bump).
SKILLS: `adcm-toolkits:execution-prompt-architect` (CONTEXT also `code-project-context-generator`).

DELIVERABLE: the current text of {{skill_dir}}/templates/execute.md.tmpl, in the file's language; markers stay verbatim even in a Spanish brain (`LAST LOG`, `> **Protocol:**`, `> **Reviewer:**`, `Claude never merges`, `exactly once per delivery close`, `adcm-toolkits:*`, `- SKILLS:`, `map-refresh`, `PushNotification`, `previous wave of its own session`, `brain-lock commit`, `Session names are lowercase`).
  NOTIFY: §2b step 5 ends "…then the files, then one `PushNotification` (`Claude finished in <folder>`, or `Claude needs you in <folder>` when the stop needs the owner or a gate failed; with `status: "proactive"`; deferred: `ToolSearch` `select:PushNotification`; absent → skip; "not sent" is fine, never retry; never from a sub-agent), then a SHORT final message"; add the same step to `# GUARDRAILS & CLOSE`.
  PHASES (0.22.0, the flags phase-sessions · handoff-token · docsync-check · plan-audit-check · main-thread): add each missing literal VERBATIM, copying the sentence
  around it from the current execute.md.tmpl: `One clean session per phase` (§1 principle 1 and §4) · `HANDOFF: <path>` (the phase close of the §2 prompt) ·
  `docsync-apply --check` (§2b: doc-sync is a sonnet executor in two phases, the main session never writes a sheet) · `plan-audit --check` (phase a step 0) ·
  `**Main thread:**` (the §2b logbook bullet). Only PENDING waves' §7 prompts are re-emitted per phase; a legacy `### <Wave> — <title>` prompt stays one per wave.
  SESSIONS (0.25.0, the flags session-rule · brain-lock): add each missing literal VERBATIM from the current execute.md.tmpl: `previous wave of its own session` (only in the brain's execute.md §1 principle 12, the §3 `**Claude never merges.**` paragraph and the §4 wave-start sentence) · `brain-lock commit` (only in the §2b phase-B bullet, the one carrying the `--check` / `--write` / `status-digest` run) · the §2b step-9 sentence `brain-lock --brain … commit … --push --` (the doc-sync commit, which the phase-B bullet's "step 9" points at; copy it from the step 9 of the current execute.md.tmpl, replacing the brain's plain commit/push wording there). §7 prompts and the plan-audit seal stay untouched. The brain stays IMPLICIT: write NO `SESSION:` line, no Sessions/Milestones table, no `Session` column; do not re-plan pending waves, do not run `session-plan --stamp` and do not touch the plan-audit seal. «planifica sesiones» is the separate opt-in that does that; never a renovation step. `session_workspace.py` is never copied to a brain.
  After the PHASES edits the orchestrator runs SKILL.md Step 6b ONCE for the brain's pending waves (`plan-audit` exempts done or started waves).
  SCRIPTS: edit each `plugins/cache/…` template path to the local `scripts/*.tmpl` copy; prove `plans-regen.py --check` /
  `prompts-regen.py --check` (only the ones the script uses) exit 0, byte-identical output.
  EXECUTE: §1 principle 9 pattern-family + map sentences · §2b step 1 **map** field + step 6 `map-refresh` call · step 7 wording · §1.7 roles with the `adcm-toolkits:*` types and the per-call `model` rule · §2 the `status_digest.py --brain` line · §2b `**Next:**` / `**blocked**` · §4 resume via the digest · §7 one `- SKILLS:` line per pending wave · when that dir's MAP is not n/a, the `map/` row of {{docs_dir}}/README.md's container table, verbatim from {{skill_dir}}/references/project-structure.md rule 7 (added when absent) · the line `> **Protocol:** adcm-toolkits <target>` (write it, or update it in place) · right under it `> **Reviewer:** <handle> (<forge>) · **Merge policy:** wait` (the owner's answer; unknown → the value `_pending — owner sets it_`, listed under "Para ti" in your RETURN) · §1 principle 12 (`Claude never merges`) · §2b the paragraph `The links block appears exactly once per delivery close …`, with steps 5/7 aligned (nothing implies a guard-built block or links on every turn) · §3 = the template's text verbatim (2-row table + the `**Claude never merges.**` paragraph; retired merge-policy text goes) · §7 on ☐ 🔄 ⛔ ⏸ prompts: precondition `previous wave's MR merged`, delivery = open the MR + assign the Reviewer + never merge, close = links once + a `Para ti` line `MR !N → review and merge (<reviewer>)`. Keep the brain's gate-report path when aligning §1/§7 (`REPORT PATH` as in `qa/<wave>/gate-*.md` if `qa/` has per-wave folders, else `qa/gate-<w>.md`); never change an existing convention.
  TASK: the canonical `## DoD-human pending` table, only when the check says `missing`; open rows of a legacy section migrate into it, the legacy section stays.
  ARTIFACTS: one `--set-regen` per row, with the command the check suggested; `blocked:` → STOP; no publish.
  RULES: `fix` findings only. Memory files: APPEND at the end `**Superseded (protocol <target>, <YYYY-MM-DD>):**
  <correction> (line N: "<snippet>")`, never edit or delete an existing line; a MEMORY.md finding gets only ` · ⚠ superseded
  (protocol <target>)` appended to that hook line (no note). CLAUDE.md/AGENTS.md/README.md: edit the stale line in place (`linear-merge-rule`: add the clause `of its own session`, e.g. "a wave waits until its Depends on and the previous wave of its own session are merged").
  CONTEXT: the delta refresh of the `auto` files + a patch bump of the context plugin (without it `plugin update` does nothing), plus, ONLY when the skill's `SKILL.md` lacks `map/utilities.md`, ONE surgical edit of it: the routing rows «new code / shared logic → map FIRST» (the two `MAP_ROUTING_ROWS` rows, at the end of the routing table) and the rule «Maintain the map» (after the last rule present, numbered next: 9 when rule 8 «Dependencies» exists, 8 otherwise), copied VERBATIM from `templates/SKILL.md.tmpl` of the `code-project-context-generator` skill with `AI_BRAIN_PATH` resolved to the brain, in the same single commit and patch bump; nothing else; then commit + push that repo and RETURN
  `PLUGIN: <plugin>@<marketplace> <old> → <new>` (read-only lookup in the profile's `installed_plugins.json` / `known_marketplaces.json`).

DOD-SLICE: re-run `python3 {{skill_dir}}/templates/renovate_check.py --brain {{docs_dir}} [--module <m>] --invariants`
  → the block is `ok` (RULES: `RULES ok`, `review` findings may remain); INVARIANTS identical (`lines=` may grow); CONTEXT also `rg -c 'map/utilities.md' <skill>/SKILL.md` ≥ 1.

STOP IF: an invariant would change; the block requires re-planning; the template text or skill is not found (`blocked:`).

FORBIDDEN: re-planning; editing `map/` files (only `map-refresh` writes them); changing wave scope or state; touching closed waves or logbook history; publishing; the
  Artifact tool; git (CONTEXT: only that one commit + push); other blocks' files; files not in the findings; EXECUTE: any README.md line other than its `map/` row; any config-dir file outside the listed memory dir, in particular `~/.claude*/CLAUDE.md` and `~/.claude*/ORCHESTRATOR.md`.

RETURN: block · the `review: sessions implicit …` line of the re-run check verbatim when it prints (the main session offers «planifica sesiones» in ONE sentence; never plan sessions here) · a diff summary per file (lines added/changed) · the real output of the re-run check and of
  `--invariants` · open questions · RULES: the `review` findings verbatim. Short; never whole files.
