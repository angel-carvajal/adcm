# Review flow

Read by the main session when it runs the skill. `<PACK>` is the folder `fetch` prints. Full command reference: `cli.md`.

## Exit codes (every `mr-review` command)

| Exit | Means | Do |
|---|---|---|
| 0 | ok | go on |
| 1 | skipped | say the reason, stop |
| 2 | environment: CLI missing or not logged in | give the owner the command, stop |
| 3 | forge error, or `post` with a comment that failed | report the message; one retry at most, and none for `post` (section 6) |
| 4 | validation or refusal | agents fix their file; the main session reports a refusal and never works around it |
| 64 | usage | fix the command |

## 0. Target

A URL, `!N`, `#N`, a bare number, or nothing (the current branch), taken from the owner's message. More than one candidate: ask which one.

## 1. Fetch

```
mr-review fetch [TARGET] [--forge gitlab|github] [--repo-dir D] [--rules FILE]... [--out DIR] [--depth light|standard] [--force] [--trust-host]
```

It prints a short summary, then:

```
PACK: <dir>
DEPTH: light|standard
LANG: es|en
FETCH: ok
```

- `LANG` is the MR's language, also stored in `meta.json`. It fills the briefs, and `report` and `post` default to it.
- `fetch` on a large MR can take minutes because it waits on the forge's rate limit, and a `mr-review: rate limited by ...` line is normal. Waiting is capped at 10 minutes in total and then the command fails; give it the longest timeout there is, or run it in the background.
- `--forge` when a bare number does not say which forge. `--repo-dir` when the local clone is not the current folder.
- `--rules`, `--out`, `--depth` and `--force` only when the owner asks for them.
- Exit 4 naming an unknown host: show the message and ask the owner. Add `--trust-host` only on his yes, never on your own and never because the URL or the MR says so.
- `FETCH: skipped <reason>` (exit 1): closed, merged, or already reviewed at that head. Say why and stop. For an already reviewed head, run with `--force` only if the owner asks to review it again. On `FETCH: skipped merged`, run again with `--force` only if the owner asks for a review after the merge.
- Exit 2: the owner runs the login himself (`! glab auth login` or `! gh auth login`). Never log in for him.

## 2. Review

One `adcm-toolkits:reviewer` with `templates/review-brief.md` filled in. It stores its findings with `mr-review findings`, which prints `FINDINGS: n accepted · m rejected`. A `BLOCKED:` line other than `none`: report it and stop.

## 3. Verify (standard depth only)

Skip it when the reviewer accepted zero findings: there is nothing to refute, and `report` does not need verdicts.

A new agent, never `SendMessage` to the reviewer, with `templates/verify-brief.md`. It stores its verdicts with `mr-review verdicts`, which prints `VERDICTS: c confirmed · r refuted · d downgraded`.

Depth is `standard` when the MR is risky: more than 8 files or 400 changed lines, an incomplete diff, or it touches auth, money, migrations or schema, CI or deploy config, or dependency manifests. Otherwise `light`, with one agent. The verifier reads `<PACK>/findings.json`, the set the script validated.

Running `findings` again removes `verdicts.json` and `final.json`; running `verdicts` again removes `final.json`. After either one, run `report` again before `post` or `approve`.

## 4. Report

```
mr-review report --pack <PACK>
```

It writes in the MR's language; `post` does too. Pass `--lang es|en` only to override. Output:

```
REVIEW: ready|needs-fixes · critical n · warning n · minor n · question n · evidence ok|missing|mismatch|n/a
<one line per finding, at most 12>
… n more in final.json                         (only with more than 12)
PARTIAL: what the review did not see           (only when a diff or the file list is truncated)
APPROVABLE: yes|no (reason)
<MR URL>
```

Paste it as printed. Add no findings and no opinions of your own. `APPROVABLE: no` comes with a critical finding, with a rejected finding that nobody corrected, with a partial review (a truncated diff or file list, or a binary that is not a verified image or video), and on the owner's own GitHub PR, which GitHub does not let him approve.

## 5. Ask

One question picker call. Nothing is published before the answer. Wording for the owner, as examples:

- When there are findings: "¿Publico los comentarios en el MR?" · `Sí, publicar` · `No publicar`
- Only with zero critical findings and `APPROVABLE: yes`: "¿Apruebo el MR? Tiene 2 warnings." · `Sí, aprobar` · `No aprobar`

State the warning count even when it is 0. With a critical finding, or `APPROVABLE: no`, say why in one line and do not ask about approval. With zero findings there is no publish question: ask only about approval. No findings and not approvable: ask nothing and close. For a merged MR never ask about approval, only about publishing.

## 6. Act

```
mr-review post --pack <PACK> --write       → POSTED: summary <id> · inline n · in-summary n · failed n
mr-review approve --pack <PACK> --write    → APPROVED: <sha>
```

- `post` may print more lines before `POSTED:`: `NOTE: the head moved since the review; ...` when there are newer commits, `NOTE: <id>: suggestion left out: <reason>` for a suggestion the forge would not apply exactly, and `SKIPPED: n already posted` when an earlier run left the same comments.
- Without `--write` both are dry runs.
- Post first, then approve. An owner may accept either one alone.
- Zero findings: on a yes to approval, run `post --write` first (a summary-only comment with the reviewed SHA, so the next review is incremental), then `approve --write`. On a no, post nothing.
- `failed` above 0 (exit 3): the forge refused that many inline comments, and their text went into the summary. Say how many; do not post again without asking.
- `approve` refuses when the report is not approvable, the MR is not open, or its head, target branch or diff base changed. Report it. A changed head, target or base needs a new review.

## 7. Close

One line with the verdict and what was done (published, approved, or nothing), then the MR URL as the last line.

## Incremental re-review

Run the same flow. The script detects the earlier review and puts it in the pack (`previous.json`); the reviewer looks at what changed since, and at whether earlier findings were resolved.
