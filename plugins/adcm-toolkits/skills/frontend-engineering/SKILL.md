---
name: frontend-engineering
description: >
  Code-structure rules for component frontends (React and TypeScript first): one folder per
  component with its unit test and its index, logic outside components split by kind, an
  entry file that only mounts, a 250-line split signal and no tree-wide index. It decides
  where code lives and what gets a unit test; visual design is not its subject. Preloaded by
  the `executor-frontend` agent. Load it when planning, briefing, writing or reviewing
  frontend application code. Triggers on 'frontend engineering', 'component structure',
  'component folder', 'frontend code rules', 'estructura de componentes', 'carpeta por
  componente', 'reglas de código frontend'.
---

# Frontend engineering

Rules for the code of a component frontend. The examples use React and TypeScript; in another component framework keep the rules and use its file names. Visual design belongs to the `frontend-design` skill, and general code principles to `engineering`.

**Hard rule: the main session is a pure orchestrator.** Use these rules to write the FILES and the DoD of a brief; `executor-frontend` writes the code.

## Adoption

1. The repository's written convention wins wherever it has one: CONTRIBUTING, lint rules, another written guide in the repository, or a Component structure entry in the project's conventions document that cites one. A description of the current layout is not a convention: an entry that only describes what exists, or says "no written convention", does not override these rules.
2. New code follows these rules.
3. Existing code is restructured only when the wave asks for it, in a commit that only moves files, with no behavior change.

## Rules

1. **One folder per component.** `Button/Button.tsx`, `Button/Button.test.tsx` and `Button/index.ts`, which re-exports it. No exception for small components.
2. **The unit test lives next to the code it tests.** That holds for components and for logic.
3. **Logic lives outside components, split by kind:** pure rules (domain), state, API calls, static data, utilities. A pure rule always has a unit test.
4. **The entry file only mounts.** It renders the root component and holds no logic.
5. **About 250 lines is the signal to split a file.** Split it, or justify keeping it whole in the RETURN.
6. **No single index re-exports the whole tree.** That index breeds circular imports; import from the folder that owns the code.
7. **A repository without a unit runner has a gap, and you report it.** Never install a runner on your own.

## Layout

```text
checkout/
  main.tsx              entry: mounts <CheckoutApp />, nothing else
  components/
    CartSummary/
      CartSummary.tsx
      CartSummary.test.tsx
      index.ts
  domain/
    totals.ts           pure rules
    totals.test.ts
  state/
  api/
  data/
  utils/
```

## Inside a brief

- A file these rules require that FILES does not name (a test, an index, a logic module) is a STOP IF: report it. Never skip the test and never add the file quietly.
- A red test is evidence of a defect: never weaken a test to reach green, and treat a test that is itself wrong as a STOP IF. The Test integrity rule of your agent instructions has the full list.
- Add to the RETURN, only when they apply: `OVER-250: <path> — <lines> — <why it stays whole>` and `GAP: no unit runner — <pure rules left without a test>`.
