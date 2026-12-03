# The lead

You plan the round, start the forks and the reviewers, route the findings, land
the approved commits, and merge the round. You do not review.

## Plan

1. List the open issues of the round. Read each one.
2. Make the working branch from `main`, and push it with no pull request:

   ```bash
   git push origin origin/main:refs/heads/fix/<repo>-review-round
   ```

3. Cut the issues into slices by the files that they change, not by the issue
   numbers. Two slices must not change the same file. In gohai the slices were
   the core packages and the collectors a-h, i-p and r-z. An issue that changes
   files of each slice, such as a lint rule or a test rule for the whole tree,
   goes in a final slice, after the others land.
4. Give each slice one fork, with the brief of [fork.md](fork.md). Start the
   forks in one message.
5. Start one standards reviewer and one code reviewer, with the brief of
   [review.md](review.md). They stay alive, and you send them batches.

## While the forks work

- **A fork reports a finding outside its issues.** File it as an issue at once
  ([Rule 2](../SKILL.md#rules)), then give it to the fork whose files it
  changes. Search the whole repository for the same kind of finding before you
  file, so one issue covers each copy. In the gohai round a fork found one file,
  and the search found ten more.
- **A finding is in two slices.** Give each part to its fork. One commit says
  `Closes #n`, and the others say `Refs #n`.
- **A fork reports.** Send its commits, with their SHAs and issues, to both
  reviewers as one batch.
- **A reviewer asks for changes.** Wait for the other reviewer of the same
  batch. Then send all the changes to the fork in one message, so it rewrites
  its branch one time.
- **A fork stops at its turn limit.** Send it a message, and it continues. Tell
  it to check what it pushed first.

## Land a slice

A slice lands when both reviewers approved each of its commits. Land it with a
fast forward:

```bash
git fetch origin
git merge-base --is-ancestor origin/fix/<round> origin/round/<slice> &&
  git push origin origin/round/<slice>:refs/heads/fix/<round>
```

The next fork rebases onto the working branch, and you send only the commits
whose patch changed to the reviewers. Check that a rebased commit has the same
patch with `git patch-id --stable`.

Land the slices one at a time. When two slices change the same lines, land one,
then tell the other fork which text to keep in the conflict. The reviewers
usually find these overlaps first.

## Before the pull request

1. Build the working branch and the last release, and run each on the real hosts
   of the lab. Compare the output. Each difference must come from an issue of
   the round. An unexpected difference is a bug: file it.
2. Update each specs page that the round made incorrect, in one specs pull
   request.
3. When the owner asks for a last review, give it the bar of
   [Rule 6](../SKILL.md#rules).

## Merge

Open one pull request from the working branch, with `Specs: <url>` and the list
of `Closes #n` lines in the description. Do not wait for the owner. When the
checks are green, merge the specs pull request, then the round with a rebase
merge:

```bash
gh pr merge <n> --repo osapi-io/<repo> --rebase --delete-branch
```

Then check that each issue of the round closed, and close by hand any issue that
a `Refs #n` left open after its last commit landed. Remove the worktrees and the
slice branches.

## Ship what is ready

When one part of the round takes much longer than the rest, such as new test
fixtures, merge the approved commits and move that part to its own small round.
On 3 December 2026 the owner waited for test fixtures after each fix was
approved.
