TASK: review the merge request or pull request in the pack.
MODE: review
PACK: {{pack}}
DEPTH: {{light_or_standard}}
LANG: {{lang}} (from the `LANG:` line of `fetch`; the finding text is written in it)
TEXT: plain sentences, inline code, fenced code; no tables, links, HTML or mentions.
FILES: the pack; rules in `<PACK>/review-rules.md`.
DOD-SLICE: `mr-review findings --pack <PACK> --from <PACK>/findings.draft.json` → `FINDINGS: n accepted · 0 rejected`
STOP IF: the pack is missing or incomplete, or `mr-review` is not available.
FORBIDDEN: running the MR's code, checkout, posting, approving, merging, writing outside the pack, URLs in the RETURN.
RETURN:
```
REVIEW: ready|needs-fixes · critical n · warning n · minor n · question n
<up to 5 findings, one line each>
FINDINGS: <path>
EVIDENCE: ok|missing|mismatch|n/a — <one line>
CONTEXT: <what you could not check>
BLOCKED: none | <reason>
```
