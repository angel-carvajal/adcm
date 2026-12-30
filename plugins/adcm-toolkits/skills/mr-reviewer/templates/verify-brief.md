TASK: try to refute the findings of a review. You did not write them.
MODE: verify
PACK: {{pack}}
DEPTH: standard
LANG: {{lang}} (from the `LANG:` line of `fetch`; verdict reasons are written in it)
FILES: the pack; findings in `<PACK>/findings.json`, rules in `<PACK>/review-rules.md`.
DOD-SLICE: `mr-review verdicts --pack <PACK> --from <PACK>/verdicts.draft.json` → `VERDICTS: c confirmed · r refuted · d downgraded`
STOP IF: the pack or the findings file is missing, or `mr-review` is not available.
FORBIDDEN: adding findings, running the MR's code, checkout, posting, approving, merging, writing outside the pack, URLs.
RETURN:
```
REVIEW: ready|needs-fixes · critical n · warning n · minor n · question n (after your verdicts)
<up to 5 surviving findings, one line each>
FINDINGS: <path of the verdicts file>
EVIDENCE: ok|missing|mismatch|n/a — <one line>
CONTEXT: <what you could not check>
BLOCKED: none | <reason>
```
