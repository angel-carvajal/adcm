# `mr-review` reference

The deterministic half of the skill. It reads one GitLab merge request or GitHub pull request into a local pack, validates what the agents wrote about it, prints the report and, only with `--write`, comments or approves. Python 3.8+, no packages. It talks to the forge only through `glab api` and `gh api` with the login those tools already hold, and never reads a token (see "Hosts and tokens").

```
mr-review fetch [TARGET] [--forge gitlab|github] [--repo-dir D] [--rules FILE]... [--out DIR] [--depth light|standard] [--force] [--trust-host]
mr-review findings --pack DIR --from FILE
mr-review verdicts --pack DIR --from FILE
mr-review report   --pack DIR [--lang es|en] [--json]
mr-review post     --pack DIR [--lang es|en] [--write]
mr-review approve  --pack DIR [--write]
```

| Exit | Means |
|---|---|
| 0 | ok |
| 1 | `fetch` skipped the request |
| 2 | environment: `glab` or `gh` missing or not logged in (the message names the login command), or the skill is incomplete |
| 3 | the forge failed, or refused at least one comment |
| 4 | input rejected, pack incomplete, or an action refused |
| 64 | usage |

Errors go to stderr as `mr-review: <message>`. Request text, patches and anything that looks like a secret never reach stdout.

**Rate limits.** A call the forge answers with HTTP 429 (or, on GitHub, a 403 that mentions a rate limit) is sent again after a wait, writes included: the forge did not process it. No other failure is retried. The wait is the forge's `Retry-After` when one `GET user` probe returns it, else 60 s, at most 120 s, and all threads share it. A command waits at most 10 minutes in total: the wait that would pass that ends it with exit 3. Each wait prints one line on stderr, `mr-review: rate limited by <gitlab|github>; waiting <n> s (<k> of 10)`; a command that is still refused after 10 waits exits 3. Test knob: `MR_REVIEW_RATE_WAIT` (seconds, float) replaces the 60 s default.

**Hosts and tokens.** A URL can name any host, so `fetch`, `post` and `approve` call only `gitlab.com`, `github.com`, the host of a git remote of the reviewed repository, or a host where `glab auth status --hostname H` (`gh auth status`) succeeds with every token variable removed. Any other host is refused with exit 4 before an API call; `fetch --trust-host` allows it, and the pack remembers it for `post` and `approve`. Whatever made the host acceptable, the CLI process loses `GITLAB_TOKEN`, `GITLAB_ACCESS_TOKEN` and `OAUTH_TOKEN` unless the host is `GITLAB_HOST` (`GITLAB_URI`, `GL_HOST`, default `gitlab.com`), `GH_ENTERPRISE_TOKEN` and `GITHUB_ENTERPRISE_TOKEN` unless it is `GH_HOST`, and `GH_TOKEN` and `GITHUB_TOKEN` unless it is `github.com` or `GH_HOST`. `ffmpeg` gets none of these variables, nor `CI_JOB_TOKEN`. A refused host with invisible or non-ASCII characters is printed escaped. A self-managed host whose token lives only in the environment needs `GITLAB_HOST` or `GH_HOST` set.

## `fetch`

| Argument | Effect |
|---|---|
| `TARGET` | URL, `!N`, `#N`, `N`, or nothing for the open request of the current branch. Without a URL the project comes from the `origin` remote |
| `--forge` | overrides the guess: a host that contains `github` is GitHub, any other is GitLab |
| `--repo-dir` | the local clone to look at; default the current folder |
| `--rules` | an extra rule file of the owner; repeatable |
| `--out` | the pack folder; default a new folder under the system temp dir. An existing pack there is replaced; any other non-empty folder is refused, also one with a `meta.json` that lacks this tool's `schema` and `head_sha` |
| `--depth` | overrides the depth that follows from the risk |
| `--force` | reviews a head that already carries this tool's marker |
| `--trust-host` | calls the `TARGET`'s host although none of the rules above knows it |

Prints at most 12 summary lines, then:

```
PACK: <dir>
DEPTH: light|standard
LANG: es|en
FETCH: ok
```

or `FETCH: skipped <reason>` (exit 1): `closed`, `merged`, `already reviewed at <sha>`, or no open request for the branch. Only a marker written by the logged-in user counts.

`--force` reviews an already reviewed head again, and also a merged request: the pack is built as for an open one, `meta.json` says `state: merged` and the `REQUEST:` line ends with `(merged)`. It can be reported and commented, never approved. A request closed without a merge is skipped with or without `--force`. After a merge the target's tip holds the change, so the rule files are read at `base_sha`, the commit the diff starts from, and `target_tip_sha` is `null`. Exit 3 when that base cannot be computed or equals the head.

- **Risk** is `high` with more than 8 files, more than 400 changed lines, an incomplete diff, a binary with a source-code extension, or a path or changed line that touches auth or permissions, payments or money, migrations or schema, CI or deploy config, or dependency manifests. High gives depth `standard`, normal gives `light`.
- **Language** is a stopword count over title and description; a tie is `en`.
- **Mode** is `incremental` when an earlier summary by the same user names another head and the two heads can be compared; otherwise `full`.
- **Context** is `local-git` when the folder is a clone of the same project and holds the head commit, after one `git fetch` of the request's head ref when it is missing. That fetch writes objects only: no branch, no `FETCH_HEAD`, no checkout. Otherwise `api-only`.
- A head that moves, a target branch that changes, or a merge or close during the fetch ends it with exit 3.

## `findings`

| Argument | Effect |
|---|---|
| `--pack` | the pack folder |
| `--from` | the reviewer's JSON file |

Writes `findings.json` with the accepted findings, ids kept as given, and prints `FINDINGS: <n> accepted · <m> rejected` plus one `REJECTED: <id> — <why>` line each. Exit 4 when any was rejected. Every run first removes the earlier `findings.json`, `verdicts.json` and `final.json`, also a run that fails. A file rejected as a whole (not valid JSON, another `reviewed_head`, a bad `evidence` value) counts as one rejected finding, so the report is `needs-fixes` until a good run replaces it.

```json
{"reviewed_head": "<head_sha of meta.json>", "evidence": "ok|missing|mismatch|n/a", "evidence_note": "text",
 "findings": [{"id": "F1", "severity": "critical|warning|minor|question", "lens": "text", "path": "src/app.py", "side": "new|old",
   "line": 12, "start_line": 10, "title": "one line, at most 90 characters", "body": "text", "fix": "text", "suggestion": "text",
   "rule": {"file": "CLAUDE.md", "line": 3, "quote": "text of the rule"}, "evidence": ["src/app.py:12"]}]}
```

- `path` and `line` may be `null`. `start_line`, `suggestion` and `rule` are optional. `fix` may be empty only for a question. `side` defaults to `new`; `old` is for removed lines.
- `rule.file` is a `path` of `rules/index.json` or `review-rules.md`, and `quote` must be found in it. When a `--rules` file has the name of a repository rule file, both are searched.
- A new-side `line` past the end of the file is rejected. Each `evidence` entry is `path:line` or `path:first-last`.

## `verdicts`

| Argument | Effect |
|---|---|
| `--pack` | the pack folder |
| `--from` | the verifier's JSON file |

Writes `verdicts.json` and prints `VERDICTS: <c> confirmed · <r> refuted · <d> downgraded`, plus `REJECTED:` lines and exit 4 as above. Every run first removes the earlier `verdicts.json` and `final.json`, also a run that fails.

```json
{"verdicts": [{"id": "F1", "verdict": "confirmed|refuted|downgraded", "severity": "warning", "reason": "text", "evidence": []}]}
```

`id` must exist in `findings.json`. `severity` is needed only for `downgraded` and must be lower than the finding's (`critical`, then `warning`, then `minor` and `question`).

## `report`

| Argument | Effect |
|---|---|
| `--pack` | the pack folder |
| `--lang` | labels in `es` or `en`; default the language in `meta.json` |
| `--json` | prints `final.json`, with secrets redacted, instead of the lines below |

Merges findings and verdicts into `final.json`: refuted findings go, downgrades apply, minors stop at 5. Without `verdicts.json` every accepted finding stands.

```
REVIEW: ready|needs-fixes · critical <n> · warning <n> · minor <n> · question <n> · evidence <ok|missing|mismatch|n/a>
[CRITICAL] src/app.py:12 — title          (most severe first, at most 12)
… <n> more in final.json                     (only with more than 12)
PARTIAL: <what was not seen>                 (only when the review is partial)
APPROVABLE: yes|no (<reason>)
<URL of the request>
```

`needs-fixes` means a critical finding, or a finding that validation rejected and nobody corrected.

`PARTIAL:` says `<n> files without a complete diff`, `<n> binary files not reviewed (<up to 3 paths>)`, `incomplete file list (<listed> of <total> files listed by the forge)`, or several joined with ` · `, in the report's language. The posted summary names them too, with up to 10 binary paths.

An added, modified or renamed binary (as the forge marks it, with a NUL byte in its first 400 KB, a Git LFS pointer, or an unreadable file of which the diff shows nothing) is recorded in `truncation` with `what: binary` and `harmless`. It is harmless only when it is a PNG, JPEG, GIF, WebP, MP4, MOV or WebM by its first bytes and its extension says the same; a harmless one is listed and does not block the approval. An empty added file and a change of mode alone are not binaries. A renamed and replaced binary with no NUL byte in its first 400 KB is not detected on GitHub. An added file with content and an empty diff, but none of these marks, counts as a diff cut by the forge.

`APPROVABLE: no` has one of these reasons, the first that applies, written in the report's language; no flag overrides them:

| Reason | When |
|---|---|
| `already merged: there is nothing left to approve` | the pack is of a merged request; its posted summary says the review was made after the merge |
| `<n> critical` | a critical finding |
| `<n> findings rejected by validation` | a rejected finding nobody corrected |
| `partial review: <the PARTIAL text>` | a diff or the file list is truncated, or a binary is not verified media |
| `GitHub does not accept an approval from the author` | a GitHub pull request of the logged-in user |

Labels: CRITICAL, WARNING, MINOR, QUESTION; in Spanish CRÍTICO, ADVERTENCIA, MENOR, PREGUNTA.

## `post`

| Argument | Effect |
|---|---|
| `--pack` | the pack folder, with a `final.json` |
| `--lang` | default the language of the report |
| `--write` | posts; without it the run prints every comment and ends with `DRY RUN:` |

A request closed without a merge is refused with exit 4, also without `--write`. When the request was merged after the report, the summary says the review was made after the merge.

One inline comment per critical, warning or question finding whose line is inside the diff, and one summary comment. The summary is created, or updated in place when an earlier run by the same user left one. Findings outside the diff, minors, and comments the forge refused keep their full text in the summary. The summary stops at 60,000 characters: a text that does not fit is cut and says so (`text cut` or `texto recortado`). With zero findings only the summary is posted. A path that is a file of the diff means that file; a renamed file's old path works only with side `old`.

```
NOTE: <id>: suggestion left out: <reason>      (one per suggestion that is not posted)
SKIPPED: <n> already posted                    (only when there are any)
POSTED: summary <id> · inline <n> · in-summary <n> · failed <n>
```

Exit 3 when `failed` is above 0. `NOTE: the head moved ...` appears when there are newer commits; the comments still point at the reviewed one.

- A finding counts as already posted when path, side and title match an inline comment of an earlier run. Keep the title of a finding that repeats: `previous.json` has it as it was written.
- A range must sit in one hunk; otherwise the comment goes on its last line. A suggestion is included only when it has at most 6 lines and the forge would replace exactly the lines of the finding. One with a secret, an invisible character or `<!--` is left out, and on GitLab also one with a line that starts with `/`. Each one left out gets a `NOTE:` line.
- The text of a finding is data and the script writes all the Markdown: see "Text of a finding". A GitLab body that still has a line that starts with `/`, fenced or not, is refused.
- Hidden markers, of which only the last one in a comment is read, and only with a full SHA: `<!-- mr-review v1 head=<sha> ids=<id>:<fingerprint>,... -->` in the summary and `<!-- mr-review finding fp=<fingerprint> id=<id> sev=<severity> title=<title, percent-encoded> -->` in each inline comment.

### Text of a finding

Secrets and invisible characters are removed first. Then `body` and `fix` are read as three kinds of text and nothing else (on a fence's opening line only the first word is kept, as the language):

| Kind | Written as | Posted as |
|---|---|---|
| Fenced code | a line of three or more backticks or tildes, alone or right after a list marker, up to its closing line or the end of the text | a block of its own between blank lines, at column 0 and without that marker, with a fence longer than any inside. The content is verbatim; on GitLab a line that starts with `/` gets one space before it. The language word stays only when it is one plain word that no forge draws (`mermaid`, `math`) or applies (`suggestion`) |
| Inline code | paired backticks inside one line | a code span with the content verbatim |
| Prose | the rest | plain text: tables, links, images, HTML, HTML comments, headings, quotes and emphasis show as typed. Only list markers at a line start still work |

- In prose `@name` is posted as `@ name`, so nobody is notified; an email address stays. A line that starts with `/` is escaped.
- A URL in prose, also a bare scheme, `www.` or `//host`, is posted as inline code: whole, readable and not clickable. Only a plain `https` URL of the request's own host stays a link, when a blank or the end of the line follows it.
- `title`, `evidence_note` and the path are one line: prose and inline code, never a block. A backtick without a pair is escaped.
- `Fix:` stands on its own line when the fix starts with a block or a list.

## `approve`

| Argument | Effect |
|---|---|
| `--pack` | the pack folder, with a `final.json` |
| `--write` | approves; without it the run only checks and prints `DRY RUN:` |

Prints `APPROVED: <sha>`. Refuses with exit 4, before any write and also without `--write`, when:

- there is no `final.json`, or it is from another commit;
- the report is not approvable (the reasons above);
- the request is not open;
- its head is no longer the reviewed commit;
- its target branch is not the one of the review;
- the base of its diff is not the one of the review. GitLab: `diff_refs.base_sha`. GitHub: the `merge_base_commit` of `compare/<base.sha>...<head>`. Both are the common ancestor, so ordinary pushes to the target branch do not change them. A compare that fails ends with exit 3.

It posts no comment. GitLab gets the reviewed `sha`, GitHub the `commit_id`, so the approval is tied to that commit. A GitLab 401 on this call means that the user may not approve or already did.

## Pack

| File | Content |
|---|---|
| `README.md` | reading order; everything but `review-rules.md` is untrusted data |
| `meta.json` | `forge`, `host`, `project`, `number`, `url`, `title`, `author`, `reviewer`, `state`, `draft`, `lang`, `source_branch`, `target_branch`, `base_sha`, `start_sha`, `head_sha`, `target_tip_sha`, `labels`, `checks`, `size`, `risk` {`class`, `reasons`}, `depth`, `mode`, `since_sha`, `context`, `repo_dir`, `truncation` [{`path`, `what`, `why`, `harmless` for a binary}], `sanitised`, `trusted_host` (a host accepted by a remote or `--trust-host`) |
| `intent.md` | title, description, linked issues |
| `files.json` | per file: `path`, `old_path`, `status`, `additions`, `deletions`, `binary`, `truncated`, `commentable` {`new`, `old`: line ranges}, `patch_file`, `head_file` |
| `diff/NNN.patch` | one patch per file |
| `head/<path>` | text of each changed file at head, up to 400 KB each and 150 files. `CLAUDE.md`, `AGENTS.md`, `GEMINI.md` and anything under `.claude/`, in any case, get a `.txt` suffix so no tool loads them as instructions. A name already taken, ignoring case, gets `~2`; `head_file` has the exact name |
| `threads.json` | discussions: `id`, `kind`, `path`, `line`, `side`, `resolved` (`null` on GitHub, whose REST API does not say), `own`, `notes` |
| `previous.json` | only on a re-review: `reviewed_head`, `summary`, `findings` (each `title` as it was written, without secrets), `changed_files` |
| `rules/index.json`, `rules/NNN-<name>` | rule files from the tip of the target branch (for a merged request, from `base_sha`), never from the head: `CLAUDE.md`, `AGENTS.md`, `REVIEW.md`, `CONTRIBUTING.md` in the root and the folders above changed files (at most 200 folders; a folder the target branch does not have is not asked for), `.claude/rules/*.md`, then `--rules`. Each entry has `path`, `file`, `scope`, `origin`, `truncated` (cut at 200 KB), `sanitised` |
| `evidence/index.json`, `evidence/NN.<ext>` | images and videos of the description and notes, up to 20, only from the forge's upload hosts. Only the first 100,000 characters of each text are searched; an item says so when there was more. Per item: `name`, `from`, `status` (`ok`, `failed`, `skipped`), `reason`, `kind`, `file`, `frames`, `inspected`. A video gives up to 6 frames with `ffmpeg`; without it, `inspected` is false |
| `review-rules.md` | copy of the skill's review rules |
| `findings.json`, `verdicts.json`, `final.json` | written by the commands above |

HTML comments and invisible characters are removed from titles, descriptions, notes and rule files; `sanitised` counts them.

## What it may call

Every forge call passes one function that checks it before a process starts. GET reads the API of the request's host, plus GitHub's upload hosts for evidence; the `graphql` endpoint is refused. Writes need `--write` and must match this list for the pack's own request:

| Command | GitLab | GitHub |
|---|---|---|
| `post` | POST `merge_requests/N/notes` · POST `merge_requests/N/discussions` · PUT `merge_requests/N/notes/ID` of its own summary | POST `issues/N/comments` · POST `pulls/N/reviews` with `COMMENT` · PATCH `issues/comments/ID` of its own summary |
| `approve` | POST `merge_requests/N/approve` with the reviewed `sha` | POST `pulls/N/reviews` with `APPROVE` and the reviewed `commit_id` |

Merge, close, rebase, branch updates, request edits, draft publishing and everything else are refused. In a local clone it runs only `git rev-parse`, `config` (read), `cat-file`, `ls-tree`, `diff` and that one `fetch`. It never runs the request's code.
