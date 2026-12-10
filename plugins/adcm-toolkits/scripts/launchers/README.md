# scripts/launchers/

Bare-name launchers for the plugin's Python and Node scripts. The plugin's SessionStart hook
(`hooks/hooks.json` → `scripts/launchers-path.sh`) prepends this folder to the Bash tool's PATH through `CLAUDE_ENV_FILE`;
they carry the executable bit, no manifest key. Where that hook does not run (claude.ai, Cowork), call
`${CLAUDE_PLUGIN_ROOT}/scripts/launchers/<name>`. The folder is not a top-level `bin` folder because claude.ai and Cowork refuse plugins that have one. Each resolves the plugin root from its own path (symlinks followed) and runs its script with `python3 -B <script> "$@"` (`node <script> "$@"` for the Node launchers).

`courier-preflight` runs `skills/artifact-courier/scripts/courier_preflight.py`; `status-digest`,
`renovate-check`, `plans-regen` and `prompts-regen` run the `status_digest.py`, `renovate_check.py`,
`plans-regen.py` and `prompts-regen.py` of `skills/execution-prompt-architect/templates/`; `map-refresh` runs
`skills/code-project-context-generator/scripts/map_refresh.py`.

`check-memory-index` runs `scripts/check-memory-index.py` (the memory-index limits: line length and token estimate; `--file`, `--all`, `--brief`, `--json`; exits 0/1/64, or 75 when the brain lock times out).

`plan-audit` and `docsync-apply` run `plan_audit.py` (the contradiction-audit seal and check of a brain's plan before prompts are rendered) and `docsync_apply.py` (the two-phase doc-sync sheet: `--check`, then `--write`) of `skills/execution-prompt-architect/templates/`.

`session-plan` runs `session_plan.py` of `skills/execution-prompt-architect/templates/` (sessions, milestones and layout of a brain's waves: `--brain DIR [--module M] [--root DIR]` with one of `--check` (errors and warnings, exit 0/1), `--json` (the layout the prompts page reads), `--add-columns` (inserts the `Session` and `Milestone` columns before `Depends on` in the wave-map tables that lack them, under the brain lock; run it before assigning sessions) or `--stamp` (writes the `SESSION:` (and `ENV:`, and with two or more sessions `REBASE:`, which names origin plus the wave's base branch) lines (its `cwd` is the session root `<root>/<Session>`, the project root for `main` (the nearest folder that holds both the brain and the workspace root; the brain's parent when the common folder is the home directory or above it, or is the brain or the workspace root itself), never a clone) and the session's repo paths into the pending section-7 prompts, under the brain lock; refuses on errors or in implicit mode); exits 0/1/64, or 75 when the brain lock times out).

`brain-lock` runs `brain_lock.py` of the same folder: `--brain DIR [--timeout 120] run -- CMD...` runs CMD under the brain's flock (`<git-common-dir>/adcm-brain.lock`) and `commit (-m MSG | -F FILE) [--push] -- PATH...` does an explicit-pathspec add + commit (+ push) inside it; nothing to commit exits 0 (with `--push`, commits left unpushed are still pushed), `ADCM_BRAIN_LOCK` is exported by `run` and a child that inherits it for the same lock skips the lock, a busy lock exits 75, usage 64.

`session-workspace` runs `session_workspace.py` of the same folder (run by the owner, never copied into a brain): `--brain DIR --session NAME (--create | --status | --remove | --repair) [--apply] [--module M] [--root DIR] [--memory-from DIR]`; without `--apply` it prints the plan and changes nothing (a problem `--apply` would refuse on, such as a main clone with no pre-push hook, is marked `would refuse` in the plan and the exit is 1). `--create` makes `<projects>/<Session>/<repo>/` full clones (hook, identity, `ai-brain` symlink, settings and `.env*` copied without printing them) and sets ONE `autoMemoryDirectory` in `<root>/<Session>/.claude/settings.local.json`, pointing at the memory of the project root (the nearest folder that holds both the brain and the workspace root; the brain's parent when the common folder is the home directory or above it, or is the brain or the workspace root itself: its own `autoMemoryDirectory` if it sets one, else `<config>/projects/<slug>/memory`; `--memory-from DIR` takes it from another folder; a missing or empty memory folder warns and links nothing; an existing root link that differs is kept unless `--memory-from` is given; the key is removed from the clones), and commits the brain README row with `brain-lock commit --push`; `--status` shows the root link and flags `legacy memory link (run --repair)` per clone; `--repair` fixes existing workspaces (dry run by default, `--apply` writes; never clones, never touches the brain; strips the per-clone keys, sets the root link, refreshes `.session-env` and `SESSION-ENV.md`; idempotent); `--remove` (it also removes the root `.claude/`) refuses anything dirty, unpushed, without upstream or not created by it; open the session folder once and accept the trust dialog, not each repo; a `main` or repo-less session creates nothing; exits 0/1/64, or 75 when the brain lock times out.

`env-census` runs `env_census.py` of `skills/execution-prompt-architect/templates/` (read-only; copied into a brain, because the environment wave's DoD runs it from there): `--brain DIR [--module M] [--root DIR] [--json] [--expect-zero]`, default a table of the fixed local values (ports, stack ids, `localhost` URLs) of the repos' tracked files plus the `> **Env census:**` line; `--table` the session environment table, `--wave` the environment wave (id `WENV-<n>`, first free n; `--id X` overrides), printed as five labelled blocks (task.md and execute.md section 5 map rows, timeframe row, section 5 lines, section 7 prompt content) that the orchestrator pastes where each says, its prompt rendered from `wave-prompt.tmpl` like any wave; archived or legacy repos go in the `> **Env census ignore:**` line, or out of an explicit `Repos` list; the standard forms of a shifted value are `$((<base port> + SESSION_DEV_SHIFT))`, `$((<base port> + SESSION_STACK_SHIFT))` and `${SESSION_PROJECT_ID}`; `--prompts` lists the fixed main-clone values in the section-7 prompts of the open waves of own sessions (`Wave · Phase · Line · Value`, last line `ENV PROMPTS: N fixed values in M waves`); `--expect-zero` exits 1 while any remain; exits 0/1/64.

`spend-report` runs `spend_report.py` of `skills/execution-prompt-architect/templates/` (read-only, stdout only, at most 10 lines: handoff line, one row per model family, one `ALARM` line per alarm; `--session`, `--project`, `--until`, `--phase`, `--selftest`).

`explainer-record` is a Node launcher: it runs `skills/explainer-video/scripts/record.mjs` with `node` instead of `python3`.
Recording needs Node 20+, so it puts the newest nvm 2x install (version order) first on PATH and falls back to the `node` already there;
its `--doctor` flag reports what is missing (Node, Playwright, browser, ffmpeg, voice).

`mr-evidence` is the same kind of Node 20+ launcher for `skills/explainer-video/scripts/evidence.mjs`: `doctor`, `check`, `capture`, `attach`, `run` take screenshots (desktop 1280 + mobile 375 per route) and a silent captioned mp4 of the branch's local dev server (loopback only; login from `EVIDENCE_USER`/`EVIDENCE_PASS` in `.env.local`, read only by the script) and upload them to a GitLab MR with `glab api projects/:id/uploads` (`attach --mr N [--note]` edits the region between `<!-- evidence:start -->` and `<!-- evidence:end -->` or, with `--note`, posts a note; `attach --files <dir>` uploads existing PNG/MP4 without a spec). It prints `EVIDENCE: ok|failed(<code>)`, `MEDIA: unsent: <paths>` and the markdown block; exits 0/1/2/3/4/5/6/64. The launcher passes `--env-file` on as `--creds-file` (Node would load it itself). Spec, markers and the production-database warning: `skills/explainer-video/references/evidence.md`.

`design-board` is the launcher of the `design-direction-architect` board: `doctor` and `capture` run `skills/design-direction-architect/scripts/capture.mjs` with `node` (same Node 20+ shim as `explainer-record`);
`init`, `check`, `build`, `mark`, `adopt`, `log` and `pack` run `design-board.py` with `python3 -B`; any other subcommand prints the usage on stderr and exits 64.

`tailnet-preview` runs `skills/artifact-courier/scripts/tailnet_preview.py` with `python3 -B`: `doctor`, `up`, `status`, `url`, `down`, `list` (`up`/`down` change nothing without `--apply`; exits 0/1/2/64; `--json`). It keeps a project's dev server alive after the session (detached, `caffeinate`) and maps it with `tailscale serve` to `https://<machine>.<tailnet>.ts.net:<port>/` for the owner's phone; without Tailscale it falls back to LAN-only. Setup and lifecycle: `skills/artifact-courier/references/tailnet-preview.md`.

`deps-check` runs `skills/dependency-renovate/scripts/deps_check.py` with `python3 -B`: `preflight`, `plan`, `changelog`, `context`, `status` (read-only; `--write` is the only write flag and without it a command prints `would write <path>`; exits 0/1/2/64). It plans one dependency run from the project's manifests and the registries. `deps-smoke` is a Node shim like `explainer-record`: it runs `skills/dependency-renovate/scripts/deps_smoke.mjs` with `node` (`doctor`, `shoot`, `diff`): `shoot` takes one PNG per route and `diff` compares a before and an after set pixel by pixel; exits 0/1/2/64.

Auto mode: the classifier may deny the registry seal (`courier-preflight … --mark-published`) as
"Create Public Surface" although it only edits the project's local `artifacts.json`. The documented
remedy is an `autoMode.allow` prose exception in the owner's user settings (keep `"$defaults"` first):
`"Artifact Registry Sealing: running the plugin's courier preflight (courier-preflight or
scripts/courier_preflight.py) with --mark-published, --set-regen or --set-active-account seals or
annotates an artifact row in the project's local artifacts.json. It is a local file edit: nothing is
published; the artifact URL is only recorded text. Create Public Surface does not apply."`
If the seal is still denied, the courier returns `REGISTRY: blocked by permissions: <command>` and the
owner runs that command with `!`.
A second prose exception the owner may add to `autoMode.allow` (keep `"$defaults"` first) covers the tailnet preview:
`"Tailnet Preview: running the plugin's tailnet preview launcher (tailnet-preview or scripts/tailnet_preview.py) with up or down --apply starts or stops the current project's local development server and maps or unmaps it with tailscale serve (never tailscale funnel), so only devices signed in to the owner's own private tailnet can open it. Nothing becomes reachable from the public internet. Create Public Surface does not apply."`
If it is still denied, the owner runs the exact command with `!`. Optional, since the `footerLinksRegexes` key is not publicly documented: a footer badge for the
tailnet link, in the same entry shape as the owner's existing `footerLinksRegexes` entries:
`{"type":"regex","pattern":"\\[(?<t>[^\\]]{1,40})\\]\\(https://(?<h>[a-z0-9-]+\\.[a-z0-9-]+\\.ts\\.net(?::\\d{1,5})?)/[^)\\s]*\\)","url":"https://{h}/","label":"{t}"}`

## Hooks
The plugin's own `hooks/hooks.json` ships `main-thread-guard.py` (SessionStart, UserPromptSubmit, PreCompact, PreToolUse, PostToolUse), `notify-stop.py` (Stop) and the PATH hook; they need no registration. The two hooks below stay owner-installed.
`artifact-guard.py` (Stop) and `merge-guard.py` (PreToolUse · matcher `Bash|mcp__.*merge.*` · timeout 10) live in `skills/execution-prompt-architect/templates/`. The owner copies them to
`$CLAUDE_CONFIG_DIR/hooks/` (default `~/.claude/hooks/`) and registers them in the user `settings.json` (`hooks.Stop` / `hooks.PreToolUse`):
```json
{"hooks": {"Stop": [{"matcher": "", "hooks": [
  {"type": "command", "command": "python3 ~/.claude/hooks/artifact-guard.py", "timeout": 20}]}]}}
{"hooks": {"PreToolUse": [{"matcher": "Bash|mcp__.*merge.*", "hooks": [
  {"type": "command", "command": "python3 ~/.claude/hooks/merge-guard.py", "timeout": 10}]}]}}
```
`renovate-check` prints `review:` lines when either hook is missing or outdated. A registration that still has the old matcher `Bash` leaves the MCP merge tools unguarded: re-run the installer, which updates it in place.
merge-guard denies `gh pr merge`, `glab mr merge|accept`, merge API calls, the MCP merge tools (`mcp__…merge_merge_request|merge_pull_request|accept_merge_request|merge_mr|merge_pr`; any other non-Bash tool passes) and, while on main|master|develop|trunk, `git merge` / `git pull [--rebase] <remote> <other-branch>` / `git rebase <ref>` / `git reset --hard|--soft|--keep|--merge <ref>` (sync forms stay allowed: `origin/main`, `upstream/main`, `@{u}`, the same branch, `HEAD~N`). It also denies a `git push` that sets an auto-merge push option (`merge_request.merge_when_pipeline_succeeds`, `merge_request.auto_merge`, `auto_merge`) or pushes another ref into a protected name (`HEAD:main`, `feature/x:main`, `+feat:refs/heads/main`). It never touches `git commit` or plain pushes (`git push`, `git push origin main`, `git push origin main:main`) — the docs repos push straight to main.
