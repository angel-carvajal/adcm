# engineering

General code principles for agents that implement from a brief. `SKILL.md` is the rule text; this file says how the skill loads and where its rules come from.

## How it loads

- Preloaded by the `executor` and `executor-frontend` agents, so it holds under any brief.
- Or name it on a brief's `SKILLS:` line. The main session uses it to write briefs and to read RETURNs.

## Sources

The principles are distilled from four public rule sets and rewritten for non-interactive sub-agents: where a source says "ask the user", this skill says escalate. The ideas are restated in this plugin's own words. All four state an MIT license.

- `andrej-karpathy-skills` (forrestchang), after Andrej Karpathy's notes on LLM coding pitfalls: think before coding, simplicity first, surgical changes, goal-driven execution.
- `pstack` (cursor/plugins, by Lauren Tan): smallest change, root causes, boundary discipline, reader load, behavior tests, prove it works.
- `gstack` (garrytan/gstack): its investigate skill: root cause before a fix, the three-strike stop, a regression test that fails without the fix.
- `untangle-codebase` (caldoai/skills): what changes together lives together; a special case is a smell.
