---
name: execution-prompt-architect
description: >
  Turns a task description plus deep code analysis into an execution-plan family
  (executive proposal, master plan, detailed plan, timeframe plan, task tracker) and an
  execution protocol with copy-paste prompts per wave (GOAL · TASKS · SCOPE manifest ·
  LOOP · WORKFLOW fan-out · GUARDRAILS & CLOSE) whose loop exits by verifiable DoD,
  never by fatigue. Triggers when the user asks to 'create an execution plan', 'generate
  optimal prompts', 'plan my migration', 'wave execution plan', 'batch migration plan',
  'execution prompts', 'plan de ejecución', 'prompts por olas', 'plan por lotes', 'genera
  los prompts', or any request for a code-analysis-driven plan with ready-to-run prompts
  per wave; also at session start on 'where did we leave off', 'dónde nos quedamos', 'en
  qué quedamos', 'status del proyecto', 'project status', 'retomar el proyecto', 'resume
  the project'; and on 'renovate the brain', 'upgrade the brain', 'renueva el brain',
  'actualiza el protocolo', 'planifica sesiones', 'plan sessions', 'abre un planner',
  'sesión planner', 'seguir planeando', 'open a planner', 'planner session'; and on 'abre un carril
  de hotfixes', 'sesión de hotfix', 'anota un hallazgo', 'open a hotfix lane', inside a
  hotfix lane folder 'hotfix:', 'arregla esto:', 'anota y arregla'.
compatibility: >
  Works with any Claude model. In Claude Code the code analysis fans out to
  sub-agents using the model/effort the user picks; in environments without
  sub-agents it degrades to sequential analysis. Sub-agent fan-out is budgeted at
  20 per session (a planning run, each clean wave session and a renovation count separately) with fixed roles by model tier: the main session (the orchestrator)
  orchestrates and runs the DoD, Opus sub-agents investigate and audit (and
  implement ⚠gate waves), Sonnet sub-agents implement from executor briefs, with an
  escalation ladder Sonnet → Opus → orchestrator in every effort level. Every wave adds ONE packaged `code-simplifier:code-simplifier` pass
  called with an explicit `model: opus`: it spends 1 of the 20 and 1 of the Opus
  quota, which therefore reserves TWO slots — the ⚠gate verifier and the simplify
  pass. Where that plugin is not installed, the same simplifier brief goes to ONE
  `adcm-toolkits:executor` with `model: opus` — the brief is the contract, the plugin only its carrier. Generated prompts are tuned for a high-effort orchestrator but run on any
  model.
---

# Execution Prompt Architect

Generate the six-document execution brain of a project — `executive-proposal.md`,
`master-plan.md`, `detailed-plan.md`, `timeframe-plan.md`, `task.md`, `execute.md` — from the user's goals plus a deep,
multi-agent analysis of their code. The core principle: **work ships in waves of
batched sessions, each driven by a self-verifying loop whose only exit criterion is a
command-verifiable Definition of Done**, with tracked goals, workflow fan-out for
parallelism, a code-simplifier pass over every wave's integrated diff before the
final DoD run, and adversarial verification at risk gates.

## Language

Auto-detect the user's language from their messages (Spanish or English) and use it
for ALL interaction and ALL generated documents. The templates are written in English;
translate headings and boilerplate when generating in Spanish (keep the canonical
section names `GOAL / TASKS / SCOPE / LOOP / VISUAL CHECK / WORKFLOW / GUARDRAILS &
CLOSE` in English — they are protocol keywords).

Generated document FILENAMES follow the venture's working language
(`references/project-structure.md` rule 9), not the interaction language alone: a
Spanish-speaking venture's run deploys the Spanish set (`propuesta-ejecutiva.md,
plan-maestro.md, plan-detallado.md, plan-timeframe.md, plans.html, prompts.html`); an
English-speaking venture's run deploys the English set (`executive-proposal.md,
master-plan.md, detailed-plan.md, timeframe-plan.md, plans.html, prompts.html`) —
`task.md` and `execute.md` NEVER translate, in either set. Pick the set ONCE per
container, record it in `ai-brain/README.md` and in `artifacts.json.close_markers`
(the real third document's name), and use it consistently in every cross-link, every
`# SCOPE` reference and every §7 prompt — never mix sets inside one container.

## Agent roles (the tiered protocol)

Every phase of this skill — and every wave prompt it generates — runs on the same
three roles, plus single-shot agents the orchestrator calls once per wave: the
code-simplifier, the delivery courier and, on UI waves, the visual-check capture (see Accounting). They are fixed by protocol,
not chosen per run. The full orchestrator rule — what the main session never does,
the brief format, the tiers, messages to the owner and the escape hatch — lives in
`references/orchestrator-rule.md`:

| Role | Model | Does | Never does |
|---|---|---|---|
| **Orchestrator** | the main session (the orchestrator; effort `high`, `/effort max` only for the planning run) | Decides design and scope — the reuse verdict included: it audits every deliverable for duplication (does this logic already exist? do two or more components need it? do two or more entities share its SHAPE (pattern family)? should it be extracted?) before a line of code exists. Audits the *deliverables* Opus returns (solution, files, considerations) against the project context. Writes the **executor brief** per task. Runs the DoD-auto itself. Checkpoint-commits and launches the wave's `code-simplifier` pass over the integrated diff, then re-runs the DoD after it. Integrates parallel executors. Last rung of the escalation ladder; tiny fixes (≤~20 lines) when a brief would cost more than the change. Every such direct fix is LOGGED in the `task.md` logbook (`orchestrator fix: <file> — <why a brief cost more>`); an unlogged orchestrator edit is a protocol violation, not a shortcut. A pure orchestrator: it never reads bulk files, never edits beyond that ≤20-line shortcut, never renders, publishes or browses (except the deterministic `mr-evidence` script, which prints paths only) — the user's phrases `sin tanto lío` (one task) and `modo directo` (until `modo orquestador`) switch that off (`references/orchestrator-rule.md`). | Implement first or audit or verify a diff in its own context: every audit goes to a fresh agent at the tier this table names, whatever the main model (an Opus auditor under an Opus main is fine); the simplify pass runs `model: opus` in a fresh context. Raise a STOP IF of its own mid-run: it adopts the verifier's minimal fix unless it cites evidence, and logs each override as `override: <reason + evidence>`. Review code line by line — it audits deliverables and runs commands. Merge an MR or push code to the default branch. Print links in progress turns. |
| **Investigator / Auditor** | `adcm-toolkits:researcher` + `model: opus` investigates, `adcm-toolkits:auditor` (`opus`) reviews and verifies gates (quota 10 per session; 2 reserved — the ⚠gate verifier and the simplify pass) | Investigation, Scope manifests, deliverables (solution · files to touch with why · considerations · open questions · **reuse census**, read from `map/utilities.md` + `map/patterns.md` FIRST: the helper that already does this and must be consumed, or the logic or shape two or more components need with its target path and every consumer), regression review over the executor's diff, adversarial verification at gates, attack checklists. **Executor on ⚠gate waves** (`adcm-toolkits:executor` + `model: opus`) and 2nd rung of the ladder. | Implement on NO-gate waves except by escalation — the one exception is the per-wave simplify pass, which rewrites the integrated diff without changing behavior, from a brief, and never verifies itself. Decide scope. |
| **Executor** | `adcm-toolkits:executor` (`sonnet`), or `adcm-toolkits:executor-frontend` on UI and frontend-code waves — when the wave loads design skills OR the task's FILES are frontend app code (components, pages, hooks/composables, client services/stores); cost: the `engineering`, `frontend-design` and `frontend-engineering` preloads (~5.3k tokens) | Implements NO-gate tasks from an executor brief — up to 4 in parallel with disjoint files, each in its own worktree; a shared helper is never a disjoint file, so the task that extracts it closes BEFORE its consumers start and never runs beside them. Returns a diff summary per file + the DoD-slice commands it ran WITH their output + what it extracted or consumed and which consumers it rewired + open questions / STOPs — never a bare "done". Reads only the map entries its brief's `Map:` line names (plus the ONE `rg` lookup its Reuse rule allows before writing an unnamed helper), and RETURNs `RULE-OF-TWO` — every pair of same logic or shape it saw that the brief does not name (report only, never extract). Relieves Opus on audits once the Opus quota is spent. | Decide scope. Touch files outside its brief (the shared helper and its named consumers ARE in scope when the manifest lists them). Invent a shared abstraction its brief does not name — extraction is decided in planning. Write comments that narrate decisions, rationale, changes or wave/task references. Improvise on a doubt (it stops and reports). Self-approve. Merge an MR or push code to the default branch. Return URLs (only the courier does). |
| **Courier** | `adcm-toolkits:courier` (`sonnet` ALWAYS; one per batch, 0 Opus quota) | Runs the delivery close (`artifact-courier` skill): republishes stale registry rows, returns `MEDIA: unsent` paths and the links block. | Edit HTML or docs; publish unlisted rows. |
| **Capture** | `adcm-toolkits:researcher` (`sonnet`; browser, no edits), on UI waves only; 1 of the 20, 0 Opus quota | The visual check: renders the touched pages in headless Chrome (≥1280 and 375), RETURNS PNG paths + findings. | Edit code, docs or HTML. Judge or approve the result. |

Courier and Capture notes: the orchestrator never reads live artifacts, never calls the Artifact tool, never assembles the links block and pastes
the last courier RETURN's block once, in the final message; a session end without a courier closes with the prompts line instead. The main session sends `MEDIA: unsent` paths by path, without opening them, and reads
the capture agent's findings. When the brief's DoD includes the VISUAL CHECK, `executor-frontend` captures it itself, never both.

The types fix each role's `model` and tool set, so the brief does not have to (they load at the next session or `/reload-plugins`; no plugin in this session → `Agent(subagent_type: "general-purpose", model: "<tier>")` with the same brief).

**Per-task cycle (NO-gate waves).**
1. `adcm-toolkits:researcher` (`model: opus`) investigates → deliverable (`solution · files to touch with why ·
   considerations · open questions · reuse census` — never code). The orchestrator
   audits THAT deliverable with the context it holds: does it cover every consumer of
   the shared surfaces? is a file missing? does it contradict an inviolable decision?
   does it duplicate logic that already exists, or logic or a shape a sibling entity shares —
   should it be extracted into a shared helper or generic base both consume?
   Concrete doubts go back to the SAME agent only under the 5-minute rule (see Accounting; otherwise a new
   agent with a relay file), at most 5 rounds, until consensus.
2. The orchestrator writes the **executor brief** (below) and launches the executor (`adcm-toolkits:executor`; `executor-frontend` on UI and frontend-code waves) —
   `isolation: 'worktree'` / a separate worktree when several run in parallel.
3. Sonnet implements and returns: diff summary per file, DoD-slice commands run
   with their output, doubts/STOPs.
4. The orchestrator runs the DoD-slice ITSELF. A failure goes back to the SAME
   Sonnet only under the 5-minute rule (see Accounting), else to a new executor with a relay file. The second failure of the SAME DoD line → **escalate**
   (ladder below).
5. `adcm-toolkits:auditor` reviews regression over the integrated diff (named flows + checklist);
   findings go back to the executor currently holding the task.
6. With those findings fixed and the worktrees integrated, the orchestrator makes a
   checkpoint commit and spawns ONE simplify pass over the integrated diff: the
   packaged agent `code-simplifier:code-simplifier` with an explicit `model: opus`,
   driven by the **simplifier brief** (files = the wave's diff list and nothing else ·
   the project conventions override the agent's built-in style defaults · the executor
   briefs' design decisions are not negotiable · the comment policy · no behavior,
   dependency, formatting-only or test changes). It edits the wave branch in place,
   returns a diff
   summary and what it skipped; the orchestrator commits its diff. It never
   self-approves and never closes the wave.
7. The orchestrator runs the FULL DoD-auto of the wave AFTER the simplify pass and
   closes. If the DoD fails after the pass: ONE fix round by a NEW
   `adcm-toolkits:executor` (`model: opus`, relay file ≤ 40 lines, counted against the 20); a
   second failure → back to the checkpoint commit (`git reset --hard` while unpushed,
   `git revert` of the simplify commit if already pushed) and close on the pre-simplify
   diff, recorded in the logbook. That retry is its own cap: it consumes neither the 5
   fix rounds nor the 3-attempt rule.

**⚠gate waves**: same cycle, but the executor in step 2 is `adcm-toolkits:executor` + `model: opus` and the final
adversarial verification is ANOTHER `adcm-toolkits:auditor` (the reserved one) that did not see the
implementation. The simplify pass runs BEFORE that verification — the verifier
attacks the bytes that ship, and it is never the simplifier. Ladder: Opus →
orchestrator. The verifier's brief carries `REPORT PATH: {{docs_dir}}/qa/gate-<w>.md` (or the brain's existing `qa/<wave>/gate-*.md` layout): the
auditor stays read-only and returns the full report under `REPORT:`, and the orchestrator
saves it verbatim (exception 3 of `references/orchestrator-rule.md`).

**Escalation ladder — Sonnet → Opus → orchestrator, 2 failures per rung.** When an
executor fails the SAME DoD line twice, the task moves one tier up as a NEW agent
carrying the attempt log (what was tried, what failed, the exact output). Opus
failing twice → the orchestrator implements it itself. The session-level rule
stands on top: 3 attempts on the same failure without converging → stop and
report. Every escalation is recorded in the logbook.

**Executor brief (what the orchestrator hands to an executor — ≤40 lines).**
`TASK` (ID + title) · `FILES` (Modify/Create with why, Read-first exemplars, and —
when the manifest says so — the shared helper to create or consume plus EVERY
consumer to rewire — from the Scope manifest — and the `Map:` entries to read) · `SKILLS` (the wave's *Skills to load*, loaded with
`Skill` before starting) · `DELIVERABLE` (Opus's audited
deliverable, with the orchestrator's decisions applied) · `DESIGN DECISIONS` (what is
settled and not negotiable, the reuse verdict included: consume, extract to that exact
path, or deliberate duplicate, plus the helper's home; for a pattern family: the base path, its
type parameter and what each member supplies — model/type + endpoint) · `DOD-SLICE` (`command →
expected result`, run before returning; an extraction adds the build/test of every
rewired consumer and the duplication census → 1) · `STOP IF` (conditions to stop and
report instead of improvising: an expected file is missing, a consumer contract would
change, a test would have to be degraded or is itself wrong, the census diverges, the logic
to extract has a consumer the census does not name, the helper's home would cross a repo
boundary, or the deliverable would have to WRITE a duplicate (logic or shape) the brief does not name —
a sighting goes to the `RULE-OF-TWO` line and the executor continues) · `FORBIDDEN` (paths
outside the brief — the shared helper and its named consumers ARE in scope when the
brief lists them —, dependency changes, hand-written type variants, edits to `map/`, and comments narrating decisions, rationale,
changes, wave/task IDs or execution-doc names) · `RETURN` (diff summary per file · commands +
output · what was extracted or consumed and which consumers or members were rewired · the
`REUSED` and `RULE-OF-TWO` lines · open questions). A poor brief produces poor code: the brief carries the investigation, the
executor never re-derives it. The comment ban is one FORBIDDEN line; the policy itself
is inherited from `detailed-plan.md` §0 Conventions, never restated at length.

**Accounting.** One counter per session (the planning run, each wave in its own clean
session and a renovation are separate sessions, 20 each), starting at zero. Every delegated agent (`Agent` tool or Workflow `agent()`) adds 1 whatever
its model; `SendMessage` adds 0 to the agent counter but re-reads the agent's whole context: resume only the same task with < 5 min idle; otherwise a NEW executor with a relay file of ≤ 40 lines, counted against the 20 (exempt: courier retry and doc-sync phase B). Every call names its `model` OR is an
`adcm-toolkits:*` type: a per-call `model` overrides the type's default: `researcher` +
`model: opus` for Opus investigations, `executor` + `model: opus` for ⚠gate waves and
Opus-written sections, `auditor` + `model: sonnet` once the Opus quota is spent; types fix the TOOL SET, the tier rules still set the model.
Other packaged agents still name their `model`: the plugin's frontmatter is irrelevant. The `executor`, `executor-frontend` and `researcher` types default to `effort: medium`; ⚠gate `executor` calls and `researcher` + `model: opus` calls pass `effort: high` per call. **Budget: 20.** The close reserves 1 of the 20 for the delivery courier (one courier per batch,
normally 1), `adcm-toolkits:courier` (fixed `sonnet`)
spends 0 Opus quota; an extra batch, or a retry as a NEW agent, costs 1 each;
a retry by `SendMessage` to the same courier is exempt from the 5-minute rule. **Opus quota: 10 per session**, 2 of them reserved — 1 for
the ⚠gate verifier and 1 for the per-wave simplify pass
(`code-simplifier:code-simplifier` called with `model: opus`: 1 of the 20 and 1 of the
quota); audits and regression reviews pass to `sonnet` once `opus < OPUS_QUOTA - 2` no
longer holds, while the gate verifier never downgrades; the simplify pass always runs `model: opus` in a
fresh context and spends 1 of the quota. Sonnet
executors do not consume Opus quota but do consume
budget. Reaching 20 means STOP and ask (AskUserQuestion) whether the user authorizes
more for THIS run; never exceed it silently. The orchestrator never implements first and never audits or verifies a diff in its own context; every audit goes to a fresh agent at the tier the table names, whatever the main model (an Opus auditor under an Opus main is fine); the simplify pass runs `model: opus` in a fresh context. Haiku is for inventories only. The brief is the contract and the packaged agent only its default
carrier: where `code-simplifier:code-simplifier` is not installed, the same `## Simplifier
brief` goes to ONE `adcm-toolkits:executor` with `model: opus` (the auditor type has no Edit) — same model, cost, cap and RETURN —
and the logbook `Simplifier:` field records which carrier ran. In
environments without sub-agents everything degrades to the orchestrator working
sequentially.

## Session start — where did we leave off

Session start or a status question ('where did we leave off', 'dónde nos quedamos', 'project status', 'qué sigue'): TWO calls, nothing else. The first:
`status-digest --brain <docs_dir> [--module modules/<mod>] --mrs` — the plugin launcher from `scripts/launchers/`, always bare (no `cd … &&`,
no env assignment before it; same for `renovate-check`, `plans-regen`, `prompts-regen`, `plan-audit`, `docsync-apply`). Launchers are on the Bash PATH
through the plugin's SessionStart hook; if a bare name is not found, run `${CLAUDE_PLUGIN_ROOT}/scripts/launchers/<name>`.
Without the plugin: `python3 {{skill_dir}}/templates/status_digest.py` or the brain copy `python3 <docs_dir>/scripts/status_digest.py`.

The main session answers from that output with the links it printed, says STALE when the digest prints it, offers to dig deeper and
never investigates silently: the guard caps a status turn at 3 calls. It never reads `task.md`, `execute.md` or the plans.
The second call, `status-digest --brain <docs_dir> [--module modules/<mod>] --prompt`, is relayed verbatim after the digest so the chat shows a copy control: the `LAUNCH:` line in its own code fence, the prompt
body in a ```text fence (a longer fence when the body holds backtick fences). Exit 1 → its reason instead. The LAST line is the prompts line: `- [Prompts](<url>)` with the URL of the digest's `PROMPTS` line, or
`Prompts page: not published yet`. Detail: `references/orchestrator-rule.md`, "Status questions".
`--prompt [WAVE:PHASE]` prints the exact next phase prompt; `--entry [K]` prints the K-th newest logbook entry (≤40 lines).
Exit `0` ok · `1` partial (the digest is enough) · `2` unparsed: ONE `Agent(subagent_type: "adcm-toolkits:digester")`
with `templates/status-brief.md` (1 of the 20, 0 Opus quota) · `64` usage error.

## Renovate an existing brain

On 'renovate the brain', 'upgrade the brain', 'renueva el brain' or 'actualiza el protocolo', for a
brain planned under an older protocol. It never re-plans and never edits `execute.md` from memory:
`renovate-check --brain <docs_dir> --all-modules --invariants`
(plain `--copy-scripts` copies the missing scripts and replaces the `outdated` ones, the untouched copies of older releases; every `custom:` copy is listed to the owner and the orchestrator asks before `--force-custom`, whatever the Protocol line says, never silently; then run plans-regen and prompts-regen) lists which blocks are missing — SCRIPTS ·
ARTIFACTS · EXECUTE · TASK · RULES · MAP · CONTEXT (MAP is `n/a`, never `needed`, without a `code-project-context-*` skill) — and the main session launches ONE `adcm-toolkits:executor`
per needed block (MAP: step 1b, no executor) with `templates/renovate-brief.md`, then an auditor gate and the courier close.
`RENOVATE: up-to-date` means 0 agents. RULES annotates obsolete memory notes (a dated `Superseded` note is appended, nothing deleted) and corrects container `CLAUDE.md` lines in place. Full flow, orders and gates: `references/renovate.md`.
When the check prints `review: sessions implicit · N open waves`, the renovation's final message relays it as ONE offer sentence («planifica
sesiones» splits them among devs); the renovation itself never plans sessions.

## Planifica sesiones

On 'planifica sesiones' / 'plan sessions', for a brain already in flight (decision D5: "Renueva el brain" gives it ONE implicit session and no change
of behaviour; this phrase re-plans only its PENDING waves — never ✅ or started ones — into sessions and milestones). A session is one developer
(canon: `references/sessions.md`). Agents: 5 up to 40 open waves, one more per further 25 open waves, never above 12, all inside the session's 20:
1. ONE `adcm-toolkits:researcher` extracts the dependencies and estimates of the pending waves (more researchers, one per slice of waves, when the scale allows).
2. The main session proposes N devs (`Max sessions`) and splits the pending waves by dependencies + load, never by repo or type (Step 4b
   rules); ONE AskUserQuestion confirms how many devs and the milestone titles.
3. ONE `adcm-toolkits:executor` runs `session-plan --brain <docs_dir> --add-columns` (it adds the `Session` and `Milestone` columns before assigning),
   writes the `Root:` line and the tables, runs the env census steps (Step 4b.3), then `session-plan --check` and `--stamp`. Closed waves (done, merged,
   or superseded: tags supersed, superad, sustitu, reemplaz) need no Session or Milestone and sit in H0; a started wave never waits for the previous wave
   of its session. Rows of the previous release with `Repos` — and `Workspace` — keep meaning brain-only and warn: re-plan them. A plan with a dev on Workspace `main` (0.28) keeps working with one warning;
   `references/sessions.md` §14 moves it to the 0.29 model.
4. The audit runs AFTER the stamp: ONE scoped `adcm-toolkits:auditor` (Step 6b), then `plan-audit --seal` (it refuses a report older than the documents it
   fingerprints), then the courier close. After planning, the prompts page wave list must hold every open wave (`prompts-regen` warns about the missing ones).
5. The main session prints, for the owner to run with `!`, `session-workspace --brain <docs_dir> --session <S> --create --apply` for every dev
   session (it clones, so it is never run by an agent); the owner opens each session at `<root>/<Session>/` and accepts the trust dialog once, not once per repo.

## Planner session

The planner is the main session: it opens at the project root (the folder that holds the brain and the repos), sees the originals, every dev's folder and the shared brain, and clones no code. On 'abre un planner' / 'sesión planner' / 'seguir planeando' / 'open a planner' / 'planner session': one session that keeps planning while the devs
execute (canon: `references/sessions.md` §12). It needs an explicit-sessions brain; the steps:
1. Run from the project root. ONE `adcm-toolkits:executor` adds the row `| <project>-planner | — | planner | — |` (one cell per column of the table: a table with a Goal column takes `Planning` after the name) to the `### Sessions` table of `execute.md` §5
   (no environment row, no Preview, no wave), runs `session-plan --brain <docs_dir> --check` until it is clean, and then commits and pushes the row:
   `brain-lock --brain <docs_dir> commit -m "docs: planner row" --push -- execute.md` (the planner's clone of the brain is cloned from the pushed branch: without its row there,
   `--planner-prompt` exits 1, and `session-workspace --create` refuses, its dry run prints `would refuse`, until the row is upstream).
2. Give the owner, to run with `!`, `session-workspace --brain <docs_dir> --session <project>-planner --create` (the dry run) and then the same with `--apply`
   (it clones, so never an agent). It makes ONE clone, the brain's, at `<root>/<project>-planner/<brain>`: no code clones. The planner reads the shared brain and edits and publishes only from that clone.
3. The owner pastes the planner prompt: the Planner block of `prompts.html`, or `session-plan --brain <docs_dir> --planner-prompt` (`status-digest --prompt` from
   the project root prints the same steps). It starts with `session-workspace --brain <docs_dir> --session <project>-planner --refresh` (fast-forwards the clean originals, syncs the brain clone) and reads
   `status-digest --brain <docs_dir> --devs` when it needs to know what each dev is doing (`references/sessions.md` §13).
Rules (the owner's decisions): ONE planner per project · its own clone of the brain · it adds waves and re-plans ☐ waves nobody has claimed · 🔄 and ✅
waves are untouchable: a change that affects one becomes a NEW follow-up wave · ONE atomic publish (`session-plan --publish`) · Claude never merges. Nothing writes to the originals (guard rule O1; its limits are in `references/sessions.md` §13); a project still on 0.28 moves with `references/sessions.md` §14.

## Hotfix lane

A third kind of session, next to the devs and the planner: one folder with the same repos as a dev and nothing planned, that repairs the findings the owner or the users report, each in a small MR against the base branch. It owns no wave and needs no plan row, seal or claim; its findings live in `hotfixes.md` of the brain, written only by `hotfix-log`. On 'abre un carril de hotfixes' / 'carril de hotfixes' / 'sesión de hotfix' / 'anota un hallazgo' / 'open a hotfix lane' / 'hotfix lane':
the planner opens it (rows, with `env-census --table` printing the environment row, then `session-plan --publish`, `session-workspace --create`, `hotfix-log init`, the owner opens the folder, accepts the trust dialog and dictates a finding: the plugin's SessionStart hook gives the session its prompt, nothing is pasted) or, for 'anota un hallazgo', adds the finding with `hotfix-log add`. The steps, the commands and the rules are in `references/sessions.md` §15 (the fixed prompt is `templates/hotfix-prompt.tmpl`); the lane is never created by "Renueva el brain".

**Inside the lane (fallback).** On 'hotfix: …' / 'arregla esto: …' / 'anota y arregla', when the session does not already hold the lane's prompt:
1. The lane folder is the nearest folder, from the cwd upwards, that holds `.session-env`. The fallback applies only when its real path is a key under `lanes` of `~/.config/adcm-toolkits/hotfix-lanes.json`: read that file. Brain and module come from that entry, never from `.session-env` or anything else in the folder or its repos.
2. Registered, and the hook's prompt is not in the context (plugin loaded late): run `hotfix-log --brain <entry brain> [--module <entry module>] prompt` and follow its output.
3. Not registered (a lane not repaired since 0.30.0, a folder copied from another machine, or one that only looks like a lane), or the hook already said the folder is not a registered lane: do not run the lane procedure and do not run `session-workspace` yourself. Tell the owner that the folder is not a registered hotfix lane and that, if it is theirs, they run `session-workspace --brain <docs_dir> --session <id> --repair --apply` (a brain of modules adds `--module modules/<m>`) and open a new session.

## Execution flow

### Step 1 — Setup: project name, main model and effort

Ask the user (one AskUserQuestion call, three questions):

1. **Project name** — the name to use in ALL generated documents (titles, headers)
   and as `{{project_name}}` in the optional HTML. Never infer it silently from the
   folder/repo: ask explicitly, offering the inferred name as the suggested option.
2. **Main session model** — the orchestrator's model: `fable` (recommended),
   `opus`, `sonnet`. Sub-agent models are NOT chosen here: the tiered protocol fixes
   them (`opus` investigates/audits and runs ⚠gate waves, `sonnet` implements — see "Agent roles").
3. **Effort for the analysis** — list `low`, `medium`, `high`, `max`. Recommend **max** for the planning run only
   (`/effort max`); the phase sessions it generates run at `high` (each phase prompt has its own launch line, outside
   its fenced block). The user types the deep-reasoning keyword himself, in ONE design turn when a decision is hard;
   it is never baked into a prompt. Never suggest `CLAUDE_CODE_EFFORT_LEVEL` (it overrides sub-agent effort).
   Effort changes how deep the work thinks, never who implements or how many agents it spends: **no effort level
   changes the roles or the 20-agent budget**.

Then check whether a `code-project-context-*` skill for this project is installed:

- If yes → load it before analyzing; it is the project map. Its routing row for new code
  and shared logic (map FIRST) points to `<docs_dir>/map/` (`modules/<mod>/map/` in a brain
  with modules). When `map/` exists, planning FIRST runs `map-refresh --brain <dir> --check`
  (read-only: exit 0 fresh · 1 stale · 2 missing or unresolved; a stale map is read with that
  caveat and reported in the plan's notes), then reads the entries through that routing row;
  each Step 3 manifest agent receives those paths and reads only the entries its bucket
  needs before any duplication `rg`. Planning never WRITES the map (`map-refresh` writes it
  only at a wave close). No `map/` yet → say «no map yet: code-project-context-generator
  STEP 4.6 or renovation brings it» and continue with raw `rg`.
- If no → tell the user that running `code-project-context-generator` first is
  recommended for best results, and offer to continue without it (raw analysis).

### Step 2 — The task(s)

Ask the user what they want to achieve. Tell them explicitly:

> You can give me complex analysis tasks (audits, migrations, multi-repo refactors,
> "modernize X", "make Y multi-tenant") and I will derive the full work plan — or
> simply describe what you want solved and I will plan it.

Accept one or many tasks, across one or many repos. Ask follow-ups only for what the
code cannot answer (who's on the team, hard constraints, what is out of scope —
deadlines and dedication are asked later in Step 4, don't ask twice).

**Where the documents go — read `references/project-structure.md` first.** Default:
**`ai/ai-brain/` at the CONTAINER level** — the container `{ai, projects}` is never a
git repo; EVERYTHING AI lives under `ai/` (`ai/ai-brain` own repo with ALL
documentation — execution docs, the product's spec/plan/decisions/backlog under
`docs/`, and per-module lazy doc under `modules/<mod>/` — plus the plugin
marketplaces); the code lives under `projects/` (plain grouping folder, one git repo
PER project) and each project gets a gitignored symlink `ai-brain ->
../../ai/ai-brain` (or `.../modules/<mod>` for a module) so relative paths resolve in
build sessions. NEVER place `ai-brain/` or product docs inside a code repo's git;
NEVER `git init` the container or the grouping folders; the container layout is
documented in `ai/ai-brain/README.md` (generate it too). Confirm with the user only
when their existing layout visibly differs. ⚠ Because `ai-brain/` is NESTED, the harness/environment header reports the
container cwd as "not a git repo" — that is the container, not `ai-brain/`: sessions
must verify with `git -C ai-brain status` and every doc-sync (phase B of the doc-sync executor) ends with
commit+push. The container itself is `~/<venture>/` for own
ventures and `~/clientes_projects/<client>/` for client work; the brain is
`ai/ai-brain/` canonically, with `<container>/ai-brain/` and `docs/ai-brain` +
`ai/ai-brain -> ../docs/ai-brain` as supported alternates — the symlink REQUIRED in
the third case because the artifact guard only discovers `ai/ai-brain/artifacts.json`
or `ai-brain/artifacts.json` (see `references/project-structure.md` → "Where ai-brain
may live").

### Step 3 — Code analysis (fan-out)

Analyze the project with the effort from Step 1, under the tiered protocol ("Agent
roles"): the main session consolidates and decides; sub-agents investigate. Always
fan out when the environment allows it — at any effort level — but **within the
agent budget: at most 20 delegated agents for the WHOLE of Step 3 — the planning
session's 20** (counter starts at zero; agents 1–10 `opus`, 11–20 `sonnet`). The fan-out is bucketed, never
one-agent-per-item. Indicative split (adapt, never exceed):

- **1 architecture agent** (`adcm-toolkits:researcher` + `model: opus`; covers ALL repos — with several repos it
  receives the full list): architecture, entry points, conventions, test/CI
  commands that exist TODAY (these become DoD-auto commands later). Skip it when a
  `code-project-context-*` skill is loaded — the map already exists and the slot is
  freed.
- **Up to 6 manifest agents** (`adcm-toolkits:researcher` + `model: opus`): group the user's tasks by repo/area into at
  most 6 buckets; each agent returns a **structured Scope manifest** for EVERY task
  in its bucket, not prose:
  - `Modify:` each file with a 1-line why · `Create:` each new file
  - `Read first:` exemplar files (the pattern to copy)
  - `Impact:` for every shared surface touched, the consumer census — who calls it,
    where, how many (e.g. a component edited for one page but rendered by 10 more:
    list the 10). The solution must keep the contract for ALL consumers or their
    adaptation enters the task's scope, and the DoD must cover them.
  - `Reuse:` per task, EXACTLY one verdict, as structure and not prose:
    `consume: <existing helper path>` · `extract: <helper path under a shared root>
    <- consumers: <files>` · `deliberate duplicate: <why>` · `none`. A pattern family is a
    qualifier on consume/extract, never a fifth verdict:
    `consume family: <base path> → member <file> (supplies <Model> + <endpoint>)` ·
    `extract family: <base path> (<Base><T>) <- members: <Entity: file, …> (each supplies only its model/type + endpoint)`.
    Trigger = rule of TWO: logic that two or more components use or need, or a shape that
    two or more entities share.
    Pattern family — the rule of TWO applied to SHAPE: two or more entities/components with the
    same shape (CRUD/API calls per entity, list/detail/form, table columns, validation, data
    fetching) share ONE generic base (an abstract class with generics, or a generic
    function/hook/composable) and each member supplies only its model/type and endpoint
    (`ProvidersService extends BaseApiService<Provider>`). TS utility types (`Partial`, `Pick`,
    `Omit`, `Record`, `ReturnType`, `Parameters`, `Awaited`, `NonNullable`) replace hand-written
    variants. Least code: the minimum lines, zero duplicates. The same-behavior guard holds per
    member; a base forced onto members that would not change together is over-abstraction.
    Guard = the same-behavior
    test: extract only when both consumers would change together; when they are
    expected to diverge, record `deliberate duplicate` with the why. Home = the
    project's shared root (the `code-project-context` usage-map lists `shared_roots`;
    otherwise the repo convention). Cross-repo tiebreak: a shared package if one
    exists, else the repo owning the surface the logic is coupled to (detailed-plan §0
    coupling rule), the other consuming it through the existing dependency direction;
    with no dependency direction it is a `deliberate duplicate` recorded in the
    logbook. Method: read the map FIRST through the context skill's routing row —
    `map/utilities.md` (helpers), `map/patterns.md` (families and their bases),
    `map/where-to-look.md` (which doc answers what); then `rg -n` the distinctive lines of
    the logic each task will write or touch across the repo; a same-named function defined
    in two files is a copy-paste signal; shape signals: `rg -n "extends Base\w*<|<T[,> ]"`
    and the same exported names per entity (`get|list|create|update|delete<Entity>`); the usage-map lists consumers of shared symbols but never duplicates, and
    its `shared_roots` is where the helper lands. The agent PROPOSES the extraction —
    nobody implements in Step 3.
  - `Map:` the map entries the task consumes (`utilities.md › <name>`, `patterns.md ›
    <family>`) or `none` — names, never copies; what a task creates reaches the map through
    `map-refresh` at that wave's close, never by hand.
  - `Census:` a cheap re-verification command (`grep -rl ... | wc -l`) with the
    expected count and date — file lists go stale between planning and execution; this
    is the guard. Exclude build/test artifacts (`coverage`, `reports`, `dist`,
    `.next`, …) or prefer `rg -l` (respects .gitignore) so local artifacts never
    inflate the count. Duplication flavour when the task extracts:
    `rg -l '<distinctive snippet>' | wc -l` → N today, expected 1 after the task —
    same STOP-on-divergence semantics as any census. For a family: the per-entity
    duplicated body line → 1 (the base).
  - `Symbol notes:` exact members to delete/preserve/rename when the analysis has
    them; a family's members (`Entity: file`) are listed here; also the overflow home for
    long reuse detail — the full consumer list of an extracted helper — when the prompt's SCOPE budget cannot hold it.
- **1 risk agent** (`adcm-toolkits:researcher` + `model: opus`): what can break, what needs an adversarial gate
  (security, money, data isolation, irreversible migrations), plus over-abstraction —
  an extraction that couples two previously independent components, or a base forced
  onto family members that diverge, is a risk and belongs in master-plan §6. This is
  the adversarial cross-check: it receives the consolidated inventory and tries to
  refute it.
- **The rest of the budget** goes to the deliverable audit loop (follow-ups to the
  SAME agents via `SendMessage` follow the 5-minute rule, otherwise a new agent counts 1; a fresh verifier costs 1) and, when
  it fits, a small refuter panel (`adcm-toolkits:auditor`) over the consolidated inventory — `model: opus` while the
  Opus quota (10) lasts, `model: sonnet` after. Nobody implements in Step 3.

No unbounded amplifiers: loop-until-dry, judge panels and "completeness critic"
agents with no cap of their own are **banned** here — each one multiplies the count
past the budget. The same cap governs the per-wave simplify pass: ONE pass, its edits
applied in ONE round, never a simplify → verify → simplify loop. Refuter panels are allowed only when they fit in the 20 and every
call names its `model`. If a bucket comes back incomplete, ask THAT agent again
(`SendMessage`, only under the 5-minute rule) or let the MAIN session fill the gap itself with Read/Grep before
spending a new agent. Consolidation is always done by the main session, never
delegated. If the project genuinely does not fit (e.g. more than 20 repos/areas),
STOP and ask (AskUserQuestion) whether the user authorizes a larger budget for THIS
run, showing the planned count — never exceed it silently.

Workflow reference shape (optional; the whole Step 3 is ONE workflow, ≤20 `agent()` calls — the
planning session's 20 — every call with an `adcm-toolkits:*` `agentType` and an explicit `model`):

```js
// The same guard is reused by the wave workflows (implement / review phases).
const BUDGET = 20, OPUS_QUOTA = 10
let used = 0, opus = 0, sonnet = 0
const modelFor = role => {            // role: 'research' | 'audit' | 'execute' | 'gate' | 'verify' | 'simplify'
  if (role === 'execute') return 'sonnet'        // NO-gate executors are always sonnet
  if (role === 'gate' || role === 'verify') return 'opus'   // ⚠gate executor / verifier: reserved opus
  if (role === 'simplify') return 'opus'         // one simplify pass per wave: reserved opus
  return opus < OPUS_QUOTA - 2 ? 'opus' : 'sonnet'   // research/audits: opus until the 2 reserved slots, then sonnet
}
const typeFor = {                     // the type fixes the tool set; modelFor still sets the model
  research: 'adcm-toolkits:researcher', audit: 'adcm-toolkits:auditor', verify: 'adcm-toolkits:auditor',
  execute: 'adcm-toolkits:executor',    // 'adcm-toolkits:executor-frontend' on UI and frontend-code waves
  gate: 'adcm-toolkits:executor', simplify: 'code-simplifier:code-simplifier' }
const spend = (role, prompt, opts) => {
  if (used >= BUDGET) throw new Error('agent budget exhausted — ask the user')
  const model = modelFor(role); used++; model === 'opus' ? opus++ : sonnet++
  return agent(prompt, {...opts, model, agentType: typeFor[role]})
}
// Step 3 — analysis buckets: [architecture?] + ≤6 manifest buckets; main session consolidates
const buckets = await parallel(BUCKETS.map(b => () =>
  spend('research', b.prompt, {label: b.key, phase: 'Analyze', schema: b.schema})))
const inventory = consolidate(buckets.filter(Boolean))   // plain code, no agent
const risk = await spend('research', riskPrompt(inventory), {phase: 'Risk', schema: RISK})
log(`agents used: ${used}/${BUDGET} (opus ${opus} · sonnet ${sonnet})`)
return { inventory, risk }
// Wave workflows use the same spend(): spend('execute', brief, {isolation: 'worktree'})
// for ≤4 parallel Sonnet executors, spend('audit', …) for regression review,
// spend('simplify', simplifierBrief, {}) ONCE per wave in the review phase,
// spend('gate', …) for the ⚠gate executor and spend('verify', …) for its verifier.
```

Consolidate into an internal inventory: candidate tasks, each with repo(s),
technical detail, **its Scope manifest**, verifiable DoD candidates, dependencies,
and risk level. Group coupled tasks (1–4) into **waves** ordered by the dependency
graph, and SEQUENCE every extraction inside that graph: the helper plus the rewiring
of ALL its current consumers is ONE task (a family base + its existing members likewise;
new members depend on it), each consuming task lists it under `Depends
on`, so the extraction closes before its consumers start and is never parallelised
with them. The manifests — reuse verdicts included — are serialized into
`detailed-plan.md` task cards (source of truth) and inlined into each wave prompt's
`# SCOPE` — this investigation is paid ONCE, here; executing sessions never repeat it.

### Step 4 — Time frame

After the analysis and BEFORE generating any document, ask the user (one
AskUserQuestion call, four questions):

1. **Target date or available weeks** — a hard deadline date, or how many weeks are
   available (or "no fixed date" → estimate purely from effort and generate
   `timeframe-plan.md` in RELATIVE mode: "Week 1..N from start" instead of calendar
   dates; convert to dates only when a start date exists).
2. **Dedication** — execution sessions per week, and whether the owner is full-time
   or part-time for reviews / DoD-human turnaround.
3. **Fixed external milestones** — demo, launch, contractual dates the schedule must
   respect (or none).
4. **Reviewer and forge** — `reviewer_handle` (who gets every wave's MR assigned and
   merges it) and the forge, `gitlab` or `github`. Both fill execute.md §3; Claude never
   merges. An unanswered one stays `_pending — owner sets it_`.

With the wave inventory from Step 3 plus these answers, derive the schedule that
becomes `timeframe-plan.md` (generated in Step 5): estimated duration per wave in
sessions AND calendar days, dependencies, what runs in parallel, the critical path,
calendarized milestones, a **15–20% buffer**, the estimated close date, and a
week-by-week table. If the math does not fit the target date, say so explicitly and
propose scope cuts or more sessions — never silently compress estimates to fit.

### Step 4b — Sessions and milestones

Optional: a plan for ONE developer skips it (implicit mode, nothing changes). Step 4 is already the four-question call, so this is a second,
single AskUserQuestion. Canon: `references/sessions.md`. A session is one developer: an own folder with ALL the project's repos
(`Repos` = all) and an own local environment, named `<project>-dev<N>` with devs counted from 1 (`acme-dev1`, `acme-dev2`, …). Session names are all lowercase (`^[a-z][a-z0-9]+-[a-z][a-z0-9]+$`; `<project>` = the project name lowercased, alphanumerics only), and so are their folders; a capitalized name from 0.31.0 or earlier keeps working with a warning (`references/sessions.md` §16 renames the lane). Every dev, Dev1 included, works in `<root>/<Session>/`,
never in the original clones, which stay on their default branch for the owner's review (`references/sessions.md` §13). The planner is the main session and works at the project root.
1. The main session proposes N devs and splits the waves from the Step 3 dependency DAG and estimates: a wave goes to a session by
   continuity (it follows the wave it builds on) and by load (balanced `Duration (sessions)` per milestone), never by repo or by type. Only real
   dependencies (a wave needs what another delivers) order sessions, and one that crosses sessions points to an earlier milestone. Files,
   migrations, lockfiles and CI/deploy config shared between sessions are allowed: the rebase rule (`references/sessions.md` §6) absorbs them.
2. ONE AskUserQuestion: how many devs (`Max sessions`) + a title per milestone (H1, H2, …; H0 is the start). Never topics or goals per session.
3. Step 5 writes the `Session` and `Milestone` columns (before `Depends on`; on a brain without them `session-plan --add-columns` adds them first; closed waves, that is done, merged or superseded, need neither and sit in H0) in `task.md` and `execute.md` §5, the `Root:` line (always), the
   Sessions and Milestones tables and `Max sessions` in §5, and `Session`/`Milestone`/`Duration (sessions)` in `timeframe-plan.md`. With
   `Max sessions` above 1 it then runs `env-census --brain <docs_dir>`, pastes its `Env census` line and the `--table` output (`references/sessions.md`
   §8); archived or legacy repos go in the `Env census ignore` line or out of an explicit `Repos` list; when a stack exists and hits remain it pastes the five
   labelled blocks of `--wave` (wave `WENV-<n>`, `--id` overrides) where each says, as the first wave of the first open milestone, in a dev session, renders its
   section 7 prompt from `wave-prompt.tmpl` like any wave, and writes `Env wave`; every own-session wave that migrates or resets depends on it, so it sits in a later milestone. No local stack → no wave.
   Then `session-plan --brain <docs_dir> --check` must exit 0 (bare launchers; without the plugin `python3 {{skill_dir}}/templates/<script>.py`).

### Step 5 — Generate the six documents

Write to the chosen output directory — this is the `{{docs_dir}}` the templates
consume: the path of the `ai-brain/` folder AS SEEN FROM THE CODE REPO where execution
sessions run (with the standard symlink it is literally `ai-brain`; prompts also name
the absolute code-repo path to start the session in). Use the templates in `templates/`
(read each template right before generating its document):

| Document | Template | Role |
|---|---|---|
| `executive-proposal.md` | `templates/executive-proposal.md.tmpl` | PITCH (first part of the family): what is sought, what we gain, the plan in N steps, when/who, investment & risk, and **what we ask to approve** — written for non-technical stakeholders, derived from master-plan content but jargon-free, no task IDs, no commands |
| `master-plan.md` | `templates/master-plan.md.tmpl` | WHY: core decision, target architecture, wave order + rationale, timeline with exit gates, live risks, affected repos, inviolable decisions |
| `detailed-plan.md` | `templates/detailed-plan.md.tmpl` | WHAT: conventions + base DoD, then every task — ID `T-<WAVE>-<n>`, title, repo(s), owner, technical description, **Scope manifest (the Step 3 investigation, structured: Modify/Create with why, Read-first, Impact census, Reuse/extraction plan with pattern families, Map entries, Census freshness check, Symbol notes)**, DoD checkboxes, depends-on/blocks |
| `timeframe-plan.md` | `templates/timeframe-plan.md.tmpl` | WHEN: schedule summary (start/target/dedication/buffer/estimated close), per-wave schedule table (sessions, calendar days, depends on, session, milestone, estimated week), critical path, calendarized milestones + DoD-human, week-by-week table, calendar assumptions & risks — built from Step 3's estimates + Step 4's answers |
| `task.md` | `templates/task.md.tmpl` | STATE: wave map table (wave, tasks, gate ⚠, skills to load, base branch, depends on) + DoD-human pending + weekly burn + logbook; read at session start only through `status_digest.py` |
| `execute.md` | `templates/execute.md.tmpl` | HOW: §1 principles (incl. §1.9 REUSE, §1.10 COMMENTS, §1.11 SIMPLIFY) · §2 canonical prompt template · §2b doc-sync at close (logbook — `Reuse:`, `Map:` and `Simplifier:` included — + status flips + later-wave manifest refresh + artifact delivery by the courier (regen + republish + links block) + final message + map refresh by script + delta refresh of the project context skill) · §3 merge/delivery policy · §4 checkpoint/resume · §5 wave map · §6 attack checklists per gate · §7 instantiated copy-paste prompts per wave |

> Filenames above are the English set. On a Spanish-speaking venture's run, use the
> Spanish set from rule 9 instead (`propuesta-ejecutiva.md, plan-maestro.md,
> plan-detallado.md, plan-timeframe.md` — `task.md` and `execute.md` unchanged) and
> keep every cross-link — the table above, the §2b doc-sync, `artifacts.json` — using
> that same set consistently.

When filling `execute.md` §3 (merge/delivery policy), set `{{reviewer_handle}}` and `{{forge}}`
(`gitlab|github`) from Step 4 question 4 — the `> **Reviewer:**` line and the merge policy: wait
(**Claude never merges**; the owner merges; rule D4: a wave starts when every wave in its `Depends on` is merged and the previous wave of its own session is merged). A missing answer
keeps the placeholder `_pending — owner sets it_` and the final message's "Para ti" lists it.

Cross-link them: executive-proposal → master-plan → detailed-plan →
timeframe-plan → task.md → execute.md. The generated `execute.md` carries the line
`> **Protocol:** adcm-toolkits <plugin version>` (the template has it), which `renovate_check.py`
reads to know what an old brain lacks. Every fact in
the prompts must trace back to the analysis — never invent commands, paths or repo
names; use the ones found in Step 3.

Also copy `templates/status_digest.py`, `templates/status-brief.md`, `templates/plan_audit.py`, `templates/docsync_apply.py`, `templates/session_plan.py`, `templates/brain_lock.py`, `templates/env_census.py` (`session_workspace.py` is owner-run and never copied to a brain), `templates/handoff.md.tmpl`, `templates/spend_report.py`, `templates/docsync-brief.md`, `templates/plan-audit-brief.md` and `courier_preflight.py` (from the
`artifact-courier` skill's `scripts/`, so the digest finds it from the brain) to
`{{docs_dir}}/scripts/` here, and create the empty folders `{{docs_dir}}/handoffs/` and `{{docs_dir}}/qa/` (none of these copied files is part of Step 7, which is
conditional on the HTML question): sessions without the plugin run
`python3 {{docs_dir}}/scripts/status_digest.py --brain {{docs_dir}}` at session start instead of
reading `task.md`, and exit 2 goes to one `adcm-toolkits:digester` with the copied `status-brief.md` (a session without the plugin sends that brief to one `sonnet` agent).

### Step 6 — The wave prompts (the heart)

For EVERY wave, instantiate `templates/wave-prompt.tmpl` inside `execute.md` §7, once per phase, and the phase set follows the wave type: a d e for a wave with no gate,
a b c d e with a gate or an advisory gate. Phases (a implement + DoD · b gate · c gate fixes · d doc-sync + courier close · e merge close), each prompt under
`### <Wave> · <phase> — <title>` followed by one fenced block. Phase e exists for every wave: after the merge it is the production close
(smoke, post-prod markers, doc-sync B, courier) when the wave deploys; a no-deploy wave gets the mini e (verify the merge, doc-sync flips the
wave to done, courier if a registered page changed, `Next phase: none`). A gate PASS skips c; d always ends with `Next phase: e`.
Budgets: a at most 170 lines, b to e at most 90 each. The markers `{{MAINTHREAD}}`, `{{MAP}}`, `{{SKILLSYNC}}`, `{{SMOKE}}` and `{{POSTPROD}}`
stay literal in the prompts: the doc-sync fills them. The phase prompts point at `<docs_dir>/scripts/` for the handoff template and the two briefs.
One clean session per phase: a phase never continues into the next, it closes with `HANDOFF: <path>` (`templates/handoff.md.tmpl`) and the prompts line.
Legacy brains keep `### <Wave> — <title>`, one prompt per wave. Non-negotiable rules:

1. Six sections, always: `# GOAL`, `# TASKS`, `# SCOPE (manifest)`, `# LOOP`,
   `# WORKFLOW (fan-out)`, `# GUARDRAILS & PHASE CLOSE` (+ a 7th, `# VISUAL CHECK`,
   immediately after `# LOOP` on UI waves — rule 8).
2. **DoD-auto is the loop's exit criterion**: every checkbox is
   `command → expected result`, runnable as-is in that repo. DoD-human (actions only
   the user can take: dashboards, DNS, purchases, approvals) is listed separately and
   leaves the task `blocked`, never `completed`. The exit criterion is the FULL
   DoD-auto run AFTER the wave's simplify pass: the simplifier is not a checkbox, it
   runs before the last run, so the green DoD is always the DoD of the shipped bytes.
   One Base DoD line makes comment hygiene command-verifiable (detailed-plan §0).
3. **WORKFLOW is always present**, whatever the effort of the executing session:
   it opens with the **AGENT BUDGET & ROLES** block and spells out the per-task
   cycle from "Agent roles" — `researcher` (`model: opus`) investigates → the orchestrator audits the
   deliverable → executor brief → `adcm-toolkits:executor` (`executor-frontend` on UI and frontend-code waves) agents implement (≤4 in parallel,
   disjoint files, own worktrees; an extraction task runs before its consumers, never
   beside them) → the orchestrator runs the DoD-slice, escalating
   Sonnet → Opus → itself on the 2nd failure of the same line → the orchestrator
   integrates the worktrees → `adcm-toolkits:auditor` regression review → the orchestrator
   checkpoint-commits and runs ONE simplify pass (`code-simplifier:code-simplifier`,
   `model: opus`, from the `## Simplifier brief`) → the orchestrator runs the FULL
   DoD-auto. On ⚠gate waves
   the executor is `adcm-toolkits:executor` + `model: opus`, the simplify pass runs BEFORE the mandatory **adversarial
   verification**, which is ANOTHER `adcm-toolkits:auditor` (the reserved one) that did NOT implement,
   attacking the diff with that wave's attack checklist from §6 (its brief names `REPORT PATH:
   {{docs_dir}}/qa/gate-<w>.md` or the brain's existing `qa/<wave>/gate-*.md` layout; it returns the report under `REPORT:` and you save it verbatim). WORKFLOW embeds one
   `## Executor brief` block per task, pre-filled from SCOPE, plus the single
   `## Simplifier brief` block. Never emit a WORKFLOW where the main session
   implements first, where an executor self-approves, where the orchestrator audits or verifies a diff in its own context, or whose agents add up to more than 20 (investigators +
   executors + reviewers + the simplify pass + verifier).
4. Loop discipline: brief → execute → verify (the orchestrator runs the DoD-slice)
   → fix → repeat, then ONE simplify pass → re-verify. Max 5 rounds; the executor's
   2nd failure of the SAME DoD line escalates the task one tier up (Sonnet → Opus →
   orchestrator) with the attempt log; 3 attempts on the SAME failure at session level
   → stop and report. The simplify pass carries its own cap and consumes neither: a
   FULL DoD-auto failure after it gets ONE fix round by a NEW executor
   (`model: opus`, relay file ≤ 40 lines), and a second failure reverts to the checkpoint commit and
   closes on the pre-simplify diff, logged. Never degrade tests to pass: a red test is
   evidence of a defect until proven otherwise, and the prompt asks for working software,
   not for a green suite. Every LOOP names the forbidden ways to green (`skip`, `only` or
   `fixme`; a deleted or commented-out test; a removed or loosened assertion; an expected
   value changed to match the output; a snapshot regenerated without a reason; a raised
   timeout or retry; a special case in the code that only serves the test) and the stop
   rule: a test that is itself wrong (the requirement changed) is a STOP IF, reported with
   the evidence and changed only with the orchestrator's permission; the executor's RETURN
   then carries a `TEST-CHANGE:` line (test, requirement, before and after), the
   orchestrator copies it into the audit brief and the commit message, and the auditor
   ranks any other weakened test Major at least. Known reds of the baseline never grow,
   and one that turns green is reported. Never mark done what is not done.
5. Prompts are written for **the orchestrator at high effort** (precise, dense, zero ambiguity)
   but must be executable by any model.
6. Each prompt is self-contained AND declares its mode: its first line is `Start a clean session in EXECUTION mode — <project> ·
   Wave <Wave> · PHASE <phase> (<name>)` — never plan mode, the plan IS the prompt — then it carries the 3-line main-thread
   guard note, loads the project context skill, and names the EXACT task IDs and spec sections it works on.
   Phase a opens with step 0: `plan-audit --brain <docs_dir> --check --wave <Wave>` must exit 0.
7. **`# SCOPE` embeds the investigation.** Per task, inlined from its Scope manifest
   card in `detailed-plan.md`: Modify/Create lists (each file with its 1-line why),
   Read-first exemplars, the Impact census (shared surface ← N consumers; contract
   kept for all or adaptation in scope; DoD covers the consumers), the **reuse verdict
   in 1–2 lines** — `- Reuse: consume <path>` · `consume family <base> → member <file>` ·
   `extract → <path>; rewire <A,B,C>` · `extract family → <base><T>; members <A,B,C> (model +
   endpoint only)` · `deliberate duplicate — <why>` · `none` — plus a `- Map:` line
   (`utilities.md › <name>` · `patterns.md › <family>` | `none`, read only these entries,
   never edit `map/`), a Census
   freshness check the session runs FIRST (`command → expected N · tolerance`;
   divergence ⇒ STOP and re-scope against detailed-plan before writing code), and
   symbol notes when they fit. Budget UNCHANGED: ~15 lines/task (hard cap 25 for
   legitimately multi-file tasks; compress with brace-globs first), ≤60/wave — the
   reuse line lives INSIDE the ~15 and long consumer lists overflow to
   the detailed-plan card. Census tolerance: exact/±1 for small counts (<10), ±X%
   only for large censuses. SCOPE is the positive scope; GUARDRAILS stays the negative.
8. **UI waves require a VISUAL CHECK.** Any wave touching `.pug`/`.html`/`.scss`/`.css`/components must,
   before marking a UI task done, have the capture DELEGATED to an `adcm-toolkits:researcher` (`sonnet`; browser, no edits; 1 of the 20, 0 Opus
   quota; the main session never renders or screenshots (except the deterministic `mr-evidence` script, which prints paths only); when the brief's DoD includes this VISUAL CHECK,
   the `executor-frontend` captures it itself — never both) that renders the page in headless Chrome
   (Playwright/Puppeteer + the system browser) — desktop (≥1280) + mobile (375), both languages if i18n — and
   RETURNS the PNG paths plus its findings; judging the screenshots is that agent's job, never the main session's.
   Sub-agents return `MEDIA: unsent: <paths>`; the main session sends them with SendUserFile by path, without opening them. `grep`/`build` never catch real width,
   wrong-language text, or overlap. The wave-prompt emits a `# VISUAL CHECK` section for these waves; if the
   project has no screenshot helper, the first UI task creates one. MR evidence (screenshots/video in the MR) is asked in phase a step 3a and uploaded by `mr-evidence`: `references/orchestrator-rule.md`, "MR evidence".

With sessions (Step 4b), prompts of own sessions take ports, URLs, paths and container names from the session variables (the `ENV:` line,
`.session-env`), never the fixed values of the original clones, and every phase a/c carries the rebase steps (`references/sessions.md` §6). Shifted values use the standard forms `$((<base port> + SESSION_DEV_SHIFT))`, `$((<base port> + SESSION_STACK_SHIFT))` and `${SESSION_PROJECT_ID}`. The last
act of Step 6 is `session-plan --stamp --brain <docs_dir>`: it writes the `SESSION:` line (2nd line inside each pending fence), the `ENV:` line
(own sessions), the `REBASE:` line (two or more sessions; it names origin plus the wave's base branch) and fixes the repo paths of every pending prompt. Its `cwd` is where the session OPENS: the session's root `<root>/<Session>/` (the folder that holds its clones; one per session, never inside a repo), the brain for a session without repos; the project root (the nearest folder that holds both the brain and the workspace root (`~/acme` for `~/acme/ai/ai-brain` + `~/acme/projects`); when the common folder is the home directory or above it, or is the brain or the workspace root itself, the brain's parent) belongs to the planner, and to a 0.28 `main` dev. A prompt never tells the author to open the session in a clone: repo commands use absolute paths or `cd <repo>` from the session root. `session-plan --check` warns about a pending fence still stamped with another cwd (`run --stamp`). A stamp changes the §7 fingerprint,
so it runs BEFORE Step 6b and the seal comes after it: the audit runs after the stamp, and `plan-audit --seal` refuses a report older than the documents.

### Step 6b — Plan-contradiction audit (mandatory, after Step 6 and before Step 7)

`plan-audit` fingerprints every heading block that names a wave, the §7 phase prompts included, so the audit runs AFTER Step 6 has written them.
1. ONE `adcm-toolkits:auditor` (read-only; 1 of the 20, 1 Opus quota) runs `templates/plan-audit-brief.md`: it cross-checks the gate items, the test and
   suite cards, the §7 phase prompts and the owner's decisions against the documents.
2. Its RETURN is saved verbatim to `<docs_dir>/qa/plan-audit.md`; the first line is `PLAN-AUDIT: PASS|FAIL · contradictions <n> · open <n>`.
3. Every contradiction is asked to the owner (AskUserQuestion) before anything is rendered or executed. The decisions are applied by ONE
   `adcm-toolkits:executor`, never by the main session.
4. Re-audit until PASS with open 0, then `plan-audit --brain <docs_dir> --seal` (it refuses a report older than the documents; the audit report is written after them).
5. Step 7 may not start unless `plan-audit --brain <docs_dir> --check` exits 0 (`prompts-regen` refuses anyway, message prefix `plan-audit gate:`).
   Exit 2 = stale: a wave's plan changed since the seal, re-audit that wave. A wave session's phase a starts with `--check --wave <Wave>`.

Pending waves only: `plan-audit` exempts waves that are done or already started. When a doc-sync changes a LATER wave's plan, the closing phase
re-audits those waves in scoped mode before it closes: `plan-audit --check` exit 2, the scoped `plan-audit-brief.md`, then `--seal`.
A brain renovated to this protocol runs Step 6b once for its pending waves. With sessions, the audit also cross-checks that dependencies between
sessions point to an earlier milestone and that each SESSION line matches the wave map (it quotes `session-plan --check`). Shared files between
sessions are never a finding; a fixed port, path or container name of the original clones inside a pending own-session prompt is a contradiction,
found with `env-census --brain <docs_dir> --prompts` (it ends with `ENV PROMPTS: N fixed values in M waves`).

### Step 7 — The visual artifacts (plans.html + prompts.html)

After writing the six documents, ask (AskUserQuestion) whether to generate the HTML
pair for this initiative.

If yes, generate both — the main session never writes either HTML: it writes the four
`.md` documents, and both pages come out of generator scripts (below), run by the
delivery courier. It never opens or edits brain HTML either, in the planning run or
at any close.

- **`plans.html`** from `templates/plans-html.tmpl`: doc-nav to switch between the
  four planning-doc tabs — the **executive proposal is tab 1, active by default**
  (it's what stakeholders see first) — hero header, sidebar TOC, light/dark toggle,
  wave/task tables as styled tables, ⚠ gates as badges, and a **Timeline** tab that
  renders `timeframe-plan.md` as a lightweight pure-CSS Gantt (one bar per wave
  positioned by week on a CSS grid, stream colors, today marker, milestone diamonds,
  legend) with the week-by-week table below. The content comes from the four
  markdown documents, with the Step 1 project name as `{{project_name}}`.
  Audience: stakeholders. It is GENERATED, never rendered by hand, by
  `templates/plans-regen.py` (`plans-regen --brain <docs_dir> <out>
  [--lang es|en] [--project NAME] [--init [--force]] [--check]`): `--init` instantiates the
  shell from `templates/plans-html.tmpl` (kept next to the script) and `--init --force` is the only way
  to replace an existing custom layout; `--check` exits 3 when the file has no `doc-*` articles (a
  hand-maintained layout: keep `regen none`, or `--init --force`); later runs
  patch only the four document articles, so head and scripts stay byte-identical (the `<style>` block and shell marker are refreshed when the template's shell version is newer), and wave statuses derive from the `task.md` wave map.
  With a `Session` column the Timeline rows are the sessions (the column named exactly `Session`/`Sesión`, ahead of any stream column).
- **`prompts.html`**: the §7 wave prompts rendered as copy-paste cards, with a status
  badge per wave and a nav to jump between waves. Audience: the operator, reading on
  a phone. Its state has exactly ONE source of truth — the `### <Wave> · <phase> — <title>` headers of
  `execute.md` §7 (`### Wave <ID>` on brains of the previous protocol) (the `✅ DONE (date)` / `🔄 IN PROGRESS` / `⛔ BLOCKED` / `☐`
  markers) — both the nav mark and the card badge derive from that same header, so
  `prompts.html` is REGENERATED by script and NEVER hand-edited. Regenerate it with
  `templates/prompts-regen.py` (`prompts-regen --brain <docs_dir> [--lang
  es|en] [--closed summary|full] <comma-list-of-wave-ids> <out>`), whose HTML shell is
  `templates/prompts-html.tmpl`. Closed (✅) waves render as one-line summaries by default
  (`--closed summary`, no `<pre>` prompt, so the page stays under the ~600 KB re-issue size);
  `--closed full` renders them as before.
  The page is **shell v5** and is rebuilt WHOLE from data on every run (one `prompts-data` JSON), so hand edits to its hero are lost. It shows
  §1 a short intro, §2 the sessions × milestones timeline (one row per session, bars by status, dependency connectors) and §3 a wave picker
  (typeahead, or session → wave) that opens one wave's phases a–e as tabs. It runs `session-plan` as a sibling script and refuses
  (`session-plan gate:`, nothing written) when the plan has errors.

**Both generators are COPIED into `{{docs_dir}}/scripts/` at first generation, each
with its template** — `plans-regen.py` + `plans-html.tmpl` and `prompts-regen.py` +
`prompts-html.tmpl` (a script's `--init` looks for its `.tmpl` beside itself, so a
script copied alone breaks) — so later sessions regenerate without the plugin
installed (the files Step 5 copied already went there,
whatever the HTML answer). The copies are those of the plugin version the
generated `execute.md` names in its `> **Protocol:** adcm-toolkits <plugin version>` line. The exact command goes into the `regen` field of the artifact's row in
`artifacts.json`: for `plans.html` it is `python3 scripts/plans-regen.py --brain . --lang <lang> plans.html`
WITHOUT `--init` (`plans-regen.py` auto-initializes the shell when the output file is missing);
for `prompts.html` the stored command MUST include `--init`, `--lang <plan language>` and the
comma-list of wave ids (`prompts-regen.py` needs them; update the list when waves are added;
`--init` only materializes the shell when the output is missing and is a no-op once it exists);
the courier runs it, the main session never does. A project that
already has its own builder keeps it: `regen` points at whichever one it uses.

Both are registered in `{{docs_dir}}/artifacts.json` and republished whenever their
source changes: `plans.html` at every wave close (its four source docs change at
close), `prompts.html` whenever a §7 prompt is regenerated or a wave status flips —
practically every close too. The publishing is done by the `artifact-courier`
sub-agent (`adcm-toolkits:courier`), never by the main session — the first
publish included (a row without `url` is a `new` row for the courier). The planning
run only writes the rows (with the `regen` commands above); the courier runs each `regen` —
`plans-regen.py` initializes the shell by itself when `plans.html` does not exist yet, and the first
`prompts.html` is created by the courier too, because the stored `prompts-regen.py` command includes `--init` — and publishes.

**Published artifacts registry + guard (whenever any generated HTML — `plans.html`,
`prompts.html`, mockups — gets published as a claude.ai Artifact).** Record every
published file in `{{docs_dir}}/artifacts.json` (`{"close_markers": ["task.md",
"execute.md", "detailed-plan.md"], "artifacts": [{"file": "<path relative to docs
dir>", "url": "<canonical artifact URL>", "title": …, "favicon": …, "in_close_block":
true, "regen": "python3 scripts/plans-regen.py --brain . --lang <lang> plans.html"}]}` (for `prompts.html` the
`regen` carries `--init`, the language and the wave ids: `python3 scripts/prompts-regen.py --brain . --lang <lang> --init W0,W1,W2 prompts.html`, with
the plan's real ids);
`in_close_block` is optional — set it `false` to keep an artifact out of the
mandatory links block; `regen` is the command the courier runs from the docs dir
before publishing): it is the
single source of truth for the URLs, and the courier alone writes its publish stamps
(`published_at`, `version`, `sha256`, `published_bytes`, and `previous_url` /
`reissued` when an artifact is re-issued). The courier republishes to the SAME URL
when the HTML changes — and re-issues an artifact above ~600 KB as a NEW artifact,
keeping the old URL in `previous_url` — and the delivery close ends with the links
block it returns (execute.md §2b steps 5 and 7), once, in the final message after the last
courier RETURN; progress turns carry no links, and a session end without a courier closes with the prompts line. Then install the deterministic
guard: copy `templates/artifact-guard.py` to the owner's Claude profile (e.g. `~/.claude/hooks/artifact-guard.py`) and register
it as a `Stop` hook in the profile's `settings.json` (`{"hooks": {"Stop": [{"matcher":
"", "hooks": [{"type": "command", "command": "python3 ~/.claude/hooks/artifact-guard.py",
"timeout": 20}]}]}}`). The hook walks up from cwd looking for `ai-brain/artifacts.json`
or `ai/ai-brain/artifacts.json` (never above the user's home dir) — the registry only
enforces when the docs dir carries one of those names; any other layout leaves the
hook as a silent no-op. The brain MUST therefore sit at one of the two discoverable
positions (`ai/ai-brain/` or a container-root `ai-brain/`) or the guard never fires —
a `docs/ai-brain` layout needs `ln -s ../docs/ai-brain ai/ai-brain` to become visible
to it (`references/project-structure.md` → "Where ai-brain may live"). It blocks the
close while a registered artifact changed on disk without evidence of a later
publish — a publish in the transcript, or the courier's stamp (`published_at` newer
than the file, or an identical `sha256`) — and, only when a courier returned in the
turn, blocks it when the final message lacks that courier's block (v6: it never hands
over a self-built block): ONE block evaluated over the union of every
module that closes in the turn. No
registry ⇒ the hook is a no-op, so it is safe profile-wide. A manual step that must
happen every session is not a note — it is a hook.

## Hard rules

- **Every wave prompt is self-contained — governance non-negotiable.** The executing
  session must not need the planning conversation and must not re-analyze the
  project: `# SCOPE` embeds the Step 3 results (files + why + impact + reuse +
  census). If an executing session has to re-derive file lists with exploratory
  Glob/Grep, the prompt was generated wrong — and hunting for duplication at execution
  time is exactly that banned exploration: the reuse verdict arrives DECIDED, and the
  only execution-time reuse work is consuming the named helper or base, running its
  census FIRST like any census, and ONE lookup — `rg -n '<name|shape>'` over
  `utilities.md`/`patterns.md` before writing an unnamed helper, base or hook (hit →
  consume it and report; miss → never extract). The census check is the freshness guard:
  manifests may go stale, so prompts verify cheaply FIRST and re-scope only on
  divergence. Duplication an executor finds anyway is REPORTED through the `RULE-OF-TWO` line, never improvised on:
  the orchestrator applies a fixed rule — if EVERY implicated file is already in this
  wave's SCOPE, amend the brief(s) and extract in-wave (helper first, consumers after,
  serialized, never in parallel), updating the card at close; if ANY file is outside,
  record it in the logbook `Reuse:` field as a follow-up candidate and refresh the
  later-wave manifests at doc-sync.
- **Deep by design, bounded by budget and roles — the agent budget is 20.** At
  most 20 delegated agents per session — the planning run (Step 3), each executing wave
  session and a renovation are separate sessions, 20 each; the 21st asks the user — under the tiered protocol ("Agent roles"): the main session
  orchestrates, audits deliverables, writes executor briefs and runs the DoD — it
  never implements first and never audits or verifies a diff in its own context (every audit goes to a fresh agent at the tier this list names, whatever the main model; the simplify pass runs `model: opus` in a fresh context); `opus` investigates,
  audits, reviews regression, verifies gates and implements ⚠gate waves (quota 10,
  2 reserved: the gate verifier and the per-wave simplify pass; `adcm-toolkits:researcher`
  / `adcm-toolkits:auditor`); `sonnet` (`adcm-toolkits:executor`, `executor-frontend` on UI
  waves) implements NO-gate tasks from briefs (≤4 in parallel, own worktrees) and never self-approves;
  ONE packaged `code-simplifier:code-simplifier` pass per wave, called with an explicit
  `model: opus`, costs 1 of the 20 and 1 of the quota and never verifies its own edits;
  one delivery `adcm-toolkits:courier` per batch (normally 1; each extra batch = 1 more of the 20), always `sonnet`, 0 Opus quota;
  escalation Sonnet →
  Opus → orchestrator on the 2nd failure of the same DoD line; every call names
  its model or is an `adcm-toolkits:*` type. This holds in EVERY effort level.
  Exceeding 20 is a protocol violation; it may only be raised by the user's
  explicit authorization for that single run, and the logbook records `agents
  used: n/20 (opus a · sonnet b) · escalations` with `simplify`, `courier` and (UI waves) `capture` among the agent roles. Depth comes from six documents +
  one self-contained prompt per phase + cheap tiers doing the volume (implementation
  and exhaustive reviews) while the orchestrator's context stays lean. Do not
  silently cut corners either; if the user wants cheap, they pick a lighter effort
  in Step 1 — the budget is a cost lever, not a quality lever.
- No invented verification: every DoD-auto line must use commands/scripts that exist
  in the repo (or that a task in the plan explicitly creates first).
- No secrets ever — in documents, prompts, or examples; variable names only.
- No hardcoded dates in templates' logbooks — "today's date at execution time".
- If the project is too small for waves (a single simple task), still produce the
  six documents with a single wave W1 — the protocol is the value.
- Timeframe math must be honest: durations derive from Step 3's estimates, the
  15–20% buffer is never dropped, and DoD-human latency counts as calendar time. If
  a fixed target date doesn't fit, surface the conflict — never shrink estimates.
- Code quality is a deliverable, not optional: `detailed-plan.md` §0 Conventions
  always carries the anti-indentation-hell rule (max ~3-4 nesting levels, early
  returns/guard clauses, extract named helpers, flatten ternaries, deep HTML out of the
  formatter), the **reuse rule** (logic that exists is consumed; logic two or more
  components need is extracted once into a shared helper both consume, and a shape
  two or more entities share becomes one generic base — shape → one generic base, utility
  types, least code — decided in
  planning, recorded in the task's Scope manifest, never improvised while implementing)
  and the **comment rule** (comments are few and describe the code as it stands: what a
  function does, what a variable holds, special conditions, public APIs; they never
  narrate decisions, rationale, changes, wave/task IDs or execution-doc names — that
  record lives in git, in master-plan, the detailed-plan cards and the task.md logbook,
  and a comment repeating it is a second record that rots). The
  adversarial verification on ⚠gate waves — and the advisory review when a NO-gate wave has one —
  may flag indentation hell, leftover duplication and comment noise as maintainability
  findings. Every wave closes with ONE `code-simplifier` pass over its integrated diff
  before the final DoD-auto run.
- **The orchestrator is pure.** The main session analyzes, writes briefs, launches sub-agents with an explicit `model` or an `adcm-toolkits:*` type
  (Plan and Explore included), reads their short RETURNs and decides. Three exceptions only: the ≤20-line shortcut (logged), the verbatim save of a
  sub-agent's RETURN to the path its brief names (gate reports, `qa/plan-audit.md`, digests), and the owner's escape phrases `sin tanto lío` (that task)
  and `modo directo` (until `modo orquestador`). Full rule, brief format, tier table: `references/orchestrator-rule.md`.
- **Enforced by hooks, not by memory.** `main-thread-guard`: T0 tamper · R1 lock at the 3rd compaction · R1b handoff gate at the 2nd · M1 memory index lines ≤150 ·
  R6 status turn capped at 3 calls · R3 no heavy reads, images or PDFs · X1 no browser, no Artifact writes · X2 edits ≤20 lines · R2 25 Bash / 8 Read.
  `merge-guard`: no merge commands. `artifact-guard` (Stop): links block once per close, as the last lines; the prompts link at every session end. Install both guards (`templates/`) as hooks.
- **Session state comes from one digest call** (`status-digest --brain <docs_dir> --mrs`, see Session start), never from `task.md`.
- **Phase sessions.** One clean session per phase; each ends with `HANDOFF: <path>` and the owner runs /clear and pastes the next phase prompt. Each phase prompt has ONE launch line (`LAUNCH: /model … · /effort …`) outside its fenced block, because a pasted first line starting with `/` runs as a command; `status-digest --prompt` prints it before the block. Every phase close runs `spend-report --phase <letter>` and copies its line 1 (after `Spend: `) into the handoff's `Spend:` label, next to `DoD recipe:` and `Traps:`. Side tasks that surface mid-phase (a memory-index warning, a stray cleanup) are queued in the handoff and done at the close, never mid-run. The orchestrator never raises a STOP IF mid-run: it adopts the verifier's minimal fix unless it cites evidence, and logs each override as `override: <reason + evidence>`.
- **Doc-sync is a sonnet executor's job**, from `templates/docsync-brief.md`, in two phases. A builds the sheet and markers and leaves `docsync-apply --sheet <scratch>/sheet.json --markers <scratch>/markers.json --root <brain_dir> --check`
  clean (scratch files, never in the repo; the tool runs no git), writing no doc. B (by `SendMessage` with the marker values) runs `--write`, `status-digest`, commits by explicit path and pushes.
  The main session never writes or edits a sheet; the handoff is written before B so the stamped metric can be copied.
- **Media.** A sub-agent cannot load SendUserFile: it returns `MEDIA: unsent: <paths>`. The main session sends them with SendUserFile by path,
  without opening them (ToolSearch `select:SendUserFile`). Judging screenshots is a sub-agent's job. MR evidence: `references/orchestrator-rule.md`, "MR evidence".
- **Upgrades go through renovate.** Bringing an existing brain to the current protocol is `references/renovate.md` (checker, one executor per block,
  audit gate, courier) — never a hand-edit of `execute.md` from memory, never a re-plan of waves.
- **Published HTML has one canonical URL and a registry.** Any generated HTML that is published as an artifact is recorded in `{{docs_dir}}/artifacts.json`;
  the `adcm-toolkits:courier` runs each row's `regen`, republishes it to that SAME URL (re-issuing above ~600 KB), stamps the row and returns the links
  block. The main session never calls the Artifact tool, reads or edits brain HTML, or assembles the block. The brain must be reachable as
  `ai/ai-brain/` or `ai-brain/` from the code repos, or `artifact-guard` never fires.
- **Closes are read on a phone.** Links are plain Markdown bullets `- [emoji Title](url)`, never in code fences, backticks or 4-space indentation.
  Order: narrative with paths and hashes → media → the pending DoD-human lines → in phases d and e the PHASE CLOSE lines (`HANDOFF: <path>` + the /clear sentence), then the last courier RETURN's block as the LAST lines, once per close (no courier block — phases a, b, c, a stop, a partial, the hotfix, planner and status endings — → the prompts line is the last: `references/orchestrator-rule.md`, "The prompts line");
  progress turns, 'Para ti' notes, answers and audits carry no links and no `=== LINKS ===` marker. No agent except the courier returns URLs.
- **Claude never merges.** A wave ends with its MR open, pipeline green, simplify pass done and assigned to the Reviewer (`> **Reviewer:**` in execute.md);
  the merge is a DoD-human item. Rule D4: a wave starts when every wave in its `Depends on` is merged and the previous wave of its own session is merged
  (other sessions' open MRs never block; a plan without a Session column is one implicit session: wave N+1 starts after MR N is merged). The docs repo (ai-brain) and the marketplaces commit and push to main
  directly. `renovate-check` prints a `review:` line when `merge-guard` is not installed.
