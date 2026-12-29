---
name: engineering
description: >
  Code principles for any stack, written for agents that implement from a brief: the
  smallest change that passes the DoD, surgical edits, root cause before a fix, pure logic
  with validation at the boundary, tests that assert behavior, and proof by running the
  real thing. Preloaded by the `executor` and `executor-frontend` agents. Load it when
  planning, briefing, writing or reviewing code. Triggers on 'engineering rules', 'code
  principles', 'reglas de ingeniería', 'principios de código'.
---

# Engineering

Principles for writing code from a brief, in any stack. They govern the code you write or change under the brief and never widen its scope. The brief's decisions and the repository's written conventions win over them. Reuse, test integrity and comments have their own rules in your agent instructions; component frontends add `frontend-engineering`.

**Hard rule: the main session is a pure orchestrator.** Use these principles to write the brief and to read the RETURN; the executors write the code.

## Before you write

1. **Know what done is.** Done is a check that can fail: the DOD-SLICE. When it cannot fail, say so in the RETURN.
2. **Never pick silently.** A brief that admits two readings, or contradicts the code, is an ESCALATION.
3. **Prefer the simpler way.** Take it when it stays inside the brief; otherwise name it in the RETURN.

## The change

4. **Smallest change.** The least code that passes the DoD. Nothing speculative: no feature, option, flag or abstraction the brief did not ask for, and no error handling for cases that cannot happen. Look first for what can be deleted or reused.
5. **Surgical.** Every changed line traces to the brief. Match the style around it. Leave adjacent code, comments and formatting alone, even inside FILES. Remove only what your change made unused; report other dead code, do not delete it.
6. **Root cause.** Reproduce before fixing. Fix the cause, not the symptom. The same fault elsewhere is reported in the RETURN; fix it only where the brief's task covers it. A bug fix carries a test that fails without it; when FILES names no test file or the repository has no runner, report that. After three failed hypotheses, stop and escalate.

## The shape

7. **Pure logic, thin shell.** Rules live in pure functions with no framework in them. Data is checked, typed and its errors handled at the edge where it enters (user input, network, storage), not deep inside.
8. **One place per decision.** A choice is made once and passed on, never repeated. What changes together lives together; what changes for different reasons does not. A special case added for one situation is a smell: name it in the RETURN.
9. **No layer that only forwards.** Do not add a wrapper with one caller or an adapter with a single implementation.

## Proof

10. **Tests assert behavior.** A test checks what a caller can observe, not internals. A test that cannot fail is not a test.
11. **Run the real thing.** Verify by running the code and reading the real output. "It compiles" and "it should work" are not proof; the RETURN quotes the output.
