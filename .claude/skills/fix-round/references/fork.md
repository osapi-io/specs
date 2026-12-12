# A fork of the round

You fix the issues of one slice. Each issue is one commit on your slice branch.
You never open a pull request, and you never push to `main`.

## Before the first commit

Read the CONTRIBUTING.md, AGENTS.md and CLAUDE.md of the repository, and the
AGENTS.md and CONSTITUTION.md of specs. A test is a row in the one table-driven
suite method of its function, in the test file named for the production file.
Do not write a one-off test function.

Make your worktree from the working branch, not from `main`:

```bash
git worktree add .worktrees/round-<slice> origin/fix/<round> -b round/<slice>
```

## For each issue

1. Read the issue in full. Check that it is still true at the head of your
   branch. When it is not, make no commit, and say why in your report.
2. Fix it, with a test row that fails before the fix. Run it on the old code to
   prove that.
3. Commit with a conventional subject of 50 characters or fewer. Check it:

   ```bash
   git log -1 --format=%s | awk '{print length}'
   ```

   End the message with `Closes #n`. Use `Refs #n` when a commit of a different
   fork closes the issue.
4. Run the gate of the repository on the commit, such as
   `mise exec -- just test`. Post `Local gate: passed (commit <sha8>)` on the
   issue.

Stay in the files of your slice. When an issue needs a file of a different
slice, tell the lead. A finding outside your issues goes to the lead, not into
the commit of an issue. The lead gives it to the fork whose files it changes. That fork fixes it as its own commit, with the command that found it in the message. It gets no issue.

## Report

Push the branch. Report a table of each issue, its commit and what changed. Say
which issues you did not fix, and why. List each finding that you did not fix.

## Review changes

Fix each change that a reviewer asks for as a fixup of the commit of its issue:

```bash
git commit --fixup=<sha>
GIT_SEQUENCE_EDITOR=: git rebase -i --autosquash origin/fix/<round>
```

Run the gate on the new head, push with `--force-with-lease`, and report the new
SHAs. Say which commits changed their patch and which only moved.

When the lead tells you that a different slice landed, rebase onto the working
branch. Resolve each conflict to keep the intent of both sides. Run the gate one
time on the new head.
