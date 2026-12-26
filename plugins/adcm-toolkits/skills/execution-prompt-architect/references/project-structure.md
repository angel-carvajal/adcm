# Project container structure (the standard layout)

The canonical filesystem layout every generated artifact (ai-brain, context skills,
marketplaces) must respect. Read this BEFORE deciding where to write anything. If the
user's existing layout differs, their layout wins — but when creating a NEW project,
this is the default, applied without asking.

## The container

Containers live in one of two places, by relationship: **Own ventures** →
`~/<venture>/` (one folder per venture the owner runs). **Client
work** → `~/clientes_projects/<client>/`, one container per client, same internal
layout. A brand-new client is registered the same day as a `directory` marketplace
(rule 10) before any remote exists.

```
~/<project>/                 ← CONTAINER — NOT a git repo, NO loose files at this level
├── ai/                      ← EVERYTHING AI lives here (plain folder, no git of its own)
│   ├── ai-brain/            ← own git repo — ALL documentation lives here:
│   │   ├── README.md        ←   documents THIS whole container layout (versioned here)
│   │   ├── docs/            ←   product docs (spec, plan, ADRs/decisions, backlog, …)
│   │   ├── modules/<mod>/   ←   lazy per-module doc (its own six-doc family) when the
│   │   │                        container hosts several modules/initiatives
│   │   ├── map/             ←   lazy brain map (utilities.md · patterns.md · where-to-look.md), generated and refreshed by script; a module keeps its own modules/<mod>/map/
│   │   ├── handoffs/        ←   one `<Wave>-<nn>-<phase>.md` per closed phase session (templates/handoff.md.tmpl)
│   │   ├── qa/              ←   gate reports `gate-<wave>.md` and `plan-audit.md` (the plan-contradiction audit, sealed)
│   │   └── …                ←   the six execution documents + visuals (plans/prompts html)
│   ├── <slug>-{ai|ia}-admin/    ← own git repo — private plugin marketplace (business context, council)
│   └── <slug>-{ai|ia}-common/   ← own git repo — operational/engineering plugins (optional)
└── projects/                ← plain grouping folder (no git of its own)
    ├── <project-a>/         ← own git repo — one engineering project
    └── <project-b>/         ← own git repo — another engineering project
```

**Session workspaces.** A session is one developer (`references/sessions.md`). The folder of the original clones is the **root**, declared by the
`> **Root:**` line of `execute.md` §5 (default `projects/`). Every dev, Dev1 included, gets its own folder of FULL clones of ALL the project's
repos plus its `.session-env`, `<root>/<Session>/<repo>/` (`<Session>` = `<project>-dev<N>`, e.g. `acme-dev2`; created by
`session-workspace --create --apply`, never copied to a brain). The original clones stay in `<root>/<repo>/`, on their default branch, for the owner's manual review: no dev works in them and, in an explicit plan, the guard denies every write to them (it finds them in a `projects/` folder or at the `> **Root:**` line; its limits are in `references/sessions.md` §13). Every dev OPENS at its root, `<root>/<Session>/` (never inside a repo). The planner is the main session: it opens at the project root (the nearest folder that holds both the brain and the workspace root (`~/acme` for `~/acme/ai/ai-brain` + `~/acme/projects`); when the common folder is the home directory or above it, or is the brain or the workspace root itself, the brain's parent), clones no code and keeps only its draft clone of the brain in `<root>/<Planner>/<brain>`. A 0.28 plan with a dev on Workspace `main` still works in the originals until it is moved (`references/sessions.md` §14).

Some containers use a different grouping name (`p-engineering/`, `engineering/`) or —
in single-app businesses — a directly-named repo at container level (e.g. `web/`).
`projects/` is the default for new containers. **Git lives PER project, never at the
grouping-folder or container level.**

## Where ai-brain may live (and why it matters)

Canonical: `<container>/ai/ai-brain/`. Two accepted alternates are LIVE in
production:

- `<container>/ai-brain/` at the container root (a venture whose brain sits at `~/<venture>/ai-brain/` and whose
  with the code under `p-engineering/` instead of `projects/`).
- `docs/ai-brain/` plus a symlink `ai/ai-brain -> ../docs/ai-brain` (a venture that keeps its docs under `docs/`), where the
  symlink is MANDATORY.

Why it matters: the Stop hook `templates/artifact-guard.py` discovers the artifacts
registry by walking UP from cwd to `$HOME` looking for exactly
`ai/ai-brain/artifacts.json` or `ai-brain/artifacts.json` (`REGISTRY_CANDIDATES`). Any
other layout is invisible to it, and the freshness/links enforcement silently becomes
a no-op. A symlink satisfies the check — create it in the SAME session that creates
`artifacts.json`.

## Rules

1. **The container is never a git repo** and carries no loose files — a root README
   would be unversioned; the layout documentation lives in `ai-brain/README.md`, and
   the project's `code-project-context-*` skill (lazy-loading) is what routes sessions
   through the structure.
2. **ALL documentation lives in `ai/ai-brain/`** — execution documents, product
   spec/plan/decisions/backlog, visuals, logbook. Code repos carry only code plus
   their operational `CLAUDE.md`/`README.md`; those reference the docs via
   `ai-brain/…` relative paths.
3. **Every major repo folder is its own git repo** (`ai/` and `projects/` themselves are plain grouping folders) (local-only at first; remotes live in
   a per-project GitLab/GitHub group when they exist, marketplaces under an `ai/` or
   `ia/` subgroup).
4. **Each engineering project gets a gitignored symlink to the brain**:
   `ln -s ../../ai/ai-brain ai-brain` from the project root — or, when the project is a
   MODULE with lazy doc, `ln -s ../../ai/ai-brain/modules/<mod> ai-brain` (depth
   matches nesting). A clone inside a session workspace sits one level deeper, so its link carries one more
   `../` (`../../../ai/ai-brain`; `session-workspace` computes it). This
   keeps relative paths (`ai-brain/execute.md`, `ai-brain/docs/SPEC.md`) resolving
   locally in build sessions, while the brain versions independently. Doc changes made
   through the symlink are committed in the **ai-brain repo**, never in the code repo.
5. **Execution sessions start in the specific project repo**
   (`<container>/projects/<project>/`, or `<container>/projects/<Session>/<repo>/` in a session workspace), not in the container. Wave prompts must name
   that path explicitly.
6. **Marketplaces live under `<container>/ai/`**, one repo per marketplace, each with
   `.claude-plugin/marketplace.json` + `plugins/<plugin>/skills/<skill>/`. Naming:
   `<slug>-{ai|ia}-admin` for business context/leadership, `<slug>-{ai|ia}-common` for
   operational plugins. Marketplace registration lives in the profile's Claude
   settings (`extraKnownMarketplaces`/`enabledPlugins`), never in the container.
   Fuller naming: `<venture>-{ai|ia}-admin` (business context / leadership), `-common`
   (operational/engineering), plus per-venture variants already in use (`-commercial`,
   `-platform`, `-academic`) when a venture's marketplace split warrants it — one repo
   per marketplace either way.
7. **`ai-brain/README.md` is mandatory** and carries: the container table
   (`| Folder | What it is | Git |`), the doc map, the symlink setup line, a status line
   pointing at the task tracker, and disambiguation against sibling
   projects/businesses. Once the brain has a `code-project-context-*` skill, the table
   also carries a `map/` row (`| map/ | Brain map: utilities · patterns · pointers — generated by script, human fields preserved | — |`).
8. **The logbook commits in `ai-brain/`**, not in code MRs: closing a wave touches two
   repos (code + brain) and, when facts changed, a third (the marketplace, with a
   plugin version bump). A new engineering project = a new folder in `projects/` with
   its own git and its own symlink.
9. **Document names follow the venture's working language**: Spanish-speaking
   ventures deploy `propuesta-ejecutiva.md, plan-maestro.md, plan-detallado.md,
   plan-timeframe.md, task.md, execute.md, plans.html, prompts.html`; `task.md` and
   `execute.md` keep their English names in BOTH languages (addressed by tooling: the
   `artifact-guard` `close_markers` default, and every cross-reference in the
   prompts). The English set (`executive-proposal.md, master-plan.md,
   detailed-plan.md, timeframe-plan.md`) is the alternative. Whichever set is chosen
   is FIXED per container, recorded in `ai-brain/README.md`, and
   `artifacts.json.close_markers` names the real third document (e.g.
   `["task.md","execute.md","plan-detallado.md"]`). Never rename an existing
   deployment.
11. **Phase sessions leave handoffs and an audit.** `ai-brain/handoffs/<Wave>-<nn>-<phase>.md` is written by the closing
    phase session (the hook stamps its `**Main thread:**` line); `ai-brain/qa/plan-audit.md` is the auditor's RETURN, saved
    verbatim and sealed by `plan-audit --seal`. Both are brain files, committed in the brain repo with the doc-sync.
10. **Day-0 marketplace registration is a `directory` source**: before a client
    container has a remote, register from the local path
    (`{"source":"directory","path":"<container>/ai/<slug>-ia-admin"}` in the
    profile's `extraKnownMarketplaces`, via `claude plugin marketplace add <path>` +
    `claude plugin install <plugin>@<marketplace>`); migrate to `git`/`github` when
    the remote exists. Registration lives in the profile's settings, never in the
    container.
