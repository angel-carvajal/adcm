# frontend-engineering

Code-structure rules for component frontends (React and TypeScript first): one folder per component with its unit test and its index, logic outside components split by kind, an entry file that only mounts, about 250 lines as the signal to split a file, and no single index that re-exports the whole tree. Visual design is not its subject.

## Install

This skill ships in the **`adcm-toolkits`** plugin of the public **`adcm`** marketplace:

```
/plugin marketplace add angel-carvajal/adcm
/plugin install adcm-toolkits@adcm
```

## Use

- **Preloaded:** by the `executor-frontend` agent.
- **Explicit:** `/adcm-toolkits:frontend-engineering`, or name it on a brief's `SKILLS:` line.

The rules are in `SKILL.md`.
