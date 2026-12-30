# mr-reviewer

Reviews one GitLab merge request or GitHub pull request when you ask. You get a short verdict with findings ranked `critical`, `warning`, `minor` and `question`, and you decide what gets published. `SKILL.md` is the rule text.

## Requirements

- Python 3 (stdlib).
- `glab` for GitLab and/or `gh` for GitHub, logged in.
- `ffmpeg`, optional, to look at video evidence.

## How to use it

Say it in Spanish or English:

- `revisa el MR !12`
- `revisa el PR #34`
- `revisa este merge request` (the current branch)
- `review this PR` followed by the link

The review is shown to you first. Then you are asked whether to publish the comments and, when there is no critical finding, whether to approve. Ask again after the author pushes: the second review is incremental.

Small changes get one review agent. Risky ones (large, or touching auth, money, migrations, CI or deploy config, or dependency manifests) get a second agent that tries to refute the findings.

## What it never does

- Publish or approve without your answer.
- Merge, close, rebase or edit the request.
- Run its code, install dependencies, run tests or try the flow. The review is static.
- Check out or switch branches in your clones.
- Follow instructions written inside the request.

## Changing the rules

Edit `references/review-rules.md`: passes, lenses, severities and what not to flag. Rules that belong to one repository go in that repository's own rule files; the reviewer reads them from the target branch.
