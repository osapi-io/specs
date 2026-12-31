---
name: fix-round
description: Fix a batch of issues in one osapi-io repository with no CI until the end. Forks fix the issues by slices of files on branches with no pull request, two independent reviewers approve each commit on its issue, the lead lands the approved commits on one working branch, and one pull request with one CI run merges the whole round with a rebase merge. Use it when the owner asks to fix a batch of issues, to work through the findings of a review, to fix all the open issues of a repository, or to do this without CI, and when you plan, run or land such a round. Use pr-review-model for one change, not this.
compatibility: Requires the gh CLI, authenticated against osapi-io, and git. A repository qualifies only if its workflows run on pull requests and on pushes to main, not on pushes to other branches.
license: MIT
metadata:
  author: osapi-io
  source: https://github.com/osapi-io/specs
---

# Fix round

A fix round fixes a batch of issues in one repository, with one CI run at the
end. Each fix is one commit on a branch that has no pull request. A push to such
a branch starts no workflow. Two reviewers approve each commit on its issue, not
on a pull request. At the end, one pull request runs CI one time, and a rebase
merge keeps each commit, so the `Closes #n` line of each commit closes its
issue.

The owner made this way of working on 3 December 2026 for 25 gohai review
issues. Before that, each fix was a pull request with its own full CI run, and
the runners spent hours on the queue. The round fixed 35 issues with one CI run.

Use [pr-review-model](../pr-review-model/SKILL.md) for one change. Use this
skill for a batch.

## Route

| You are, or you ask | Read |
| --- | --- |
| The lead: plan, start, land and merge the round | [lead.md](references/lead.md) |
| A fork that fixes a slice of the issues | [fork.md](references/fork.md) |
| A standards or a code reviewer of the round | [review.md](references/review.md) |
| Test fixtures from real hosts, or data that can leak | [fixtures.md](references/fixtures.md) |

## Rules

1. **Check the triggers first.** Read the `on:` block of each workflow. The
   round works only if no workflow runs on a push to a branch that is not
   `main`. If one does, ask the owner before you start.
2. **File first.** Each finding is an issue before a fork writes code. That
   includes each finding that a fork or a reviewer makes during the round. An
   independent agent checks each finding that is not from a reviewer before you
   file it ([AGENTS.md](../../../AGENTS.md#what-you-find-during-the-work)).
3. **One commit for each issue.** It ends with `Closes #n`, or `Refs #n` when a
   different commit closes the issue. A fix to a review finding is a fixup of
   that commit, never a new commit on top.
4. **No author certifies its own commit.** A commit lands only with an approval
   from both reviewers that names its current SHA, or that names an earlier SHA
   with the same patch ID.
5. **No pull request until the end.** A fork never opens one, and never pushes
   to `main`.
6. **Freeze the rules.** A round adds no new standard. The last review counts
   only a bug with a reproducing test, or a break of a rule that is already
   written. "Clean" is the expected result.
7. **An exploitable finding is never an issue.** Send it to the lead, who makes
   a private draft advisory.
