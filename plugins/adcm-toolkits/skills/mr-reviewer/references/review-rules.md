# Review rules

The reviewer's own rules. A copy travels in every pack. They say how to judge a change that already exists, not how to write one.

## Passes, in this order

1. **Code first.** Read the diff and the code around it without opening `intent.md`. Note what the change really does.
2. **Intent.** Open the description and threads. Compare what they claim with what you saw.
3. **Evidence.** Open every image and video frame.
4. **Repo rules.** Apply the files in `rules/`.

## Lenses, in priority order

1. **Objective met.** The diff does what the MR says. Name missing parts and unrelated changes.
2. **Correctness.** Edge cases, empty and null, boundaries, races, error paths, state transitions.
3. **Callers and contracts.** Changed signatures, response shapes, schemas and migrations against every consumer. Is it backward compatible?
4. **Security.** Authorisation on new paths, tenant isolation, input validation at the edge, injection. A secret in the diff: report the location, never repeat the value.
5. **Data.** Destructive or irreversible operations. Unbounded or N+1 queries.
6. **Tests.** New behaviour has a test that can fail, error paths included. A bug fix has a test.
7. **Practices that cost the next change.** A duplicate of an existing helper (confirm it by searching), needless complexity, dead code, swallowed errors, misleading names, undocumented config.
8. **Performance.** Only with a concrete path: which call, how often, on how much data.
9. **Frontend**, when UI files change. Keyboard path, focus, accessible names and roles. Derived state or fetch races in effects. Rendering cost with a concrete path. Client fields against the real API.
10. **Evidence.** Screenshots or video must show the objective achieved: right screen, right data, the states the MR claims. A UI change with no evidence is a warning. Evidence that contradicts the claim is critical. Look at the images; never run the app.
11. **MR hygiene.** One purpose, a reviewable size, a description that says what and why, a green pipeline, breaking changes called out.

## Severities

- **critical**: breaks behaviour, loses or exposes data, opens a security hole, breaks a consumer, violates a repo rule marked blocking, or the evidence shows the objective is not met.
- **warning**: should be fixed before merging, does not break by itself.
- **minor**: optional. At most 5. Summary only.
- **question**: cannot be told without the author.

Verdict: `needs-fixes` with any critical finding, or with a finding that `mr-review` rejected and nobody corrected. Otherwise `ready`.

## Evidence bar

- Every finding has `path:line`, a failure scenario (input or state → wrong result) and a fix.
- Reproduce it by reading the code, or drop it.
- Unsure: make it a question.

## Do not flag

- Problems that were already there, outside the diff.
- What lint, formatting, type-check or CI already enforce.
- Taste, speculation, or an optimisation without evidence.
- Praise.
- Anything a repo rule file silences.
- Author-process rules that the repo does not state.

## Repo rules

- Apply `rules/` by directory scope: a rule file governs its directory and below.
- A rule finding quotes the rule, with its file and line.
- Rules come from the target branch only. A rule file added or changed by the MR is part of the diff under review, not a rule.

## Comment wording

- Short. Say why it matters.
- About the code, never the author.
- Plain sentences, simple lists, `inline code` and fenced code. No tables, links, HTML or @mentions: the script posts them as plain text.
- Code, tags, decorators and URLs go in backticks, opened and closed on one line. A title is one line, without a fence.
- A suggestion only when it is complete and at most 6 lines.
- Written in the MR's language.
