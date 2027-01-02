# AGENTS.md

Test: `just test` | Format: `just md-fmt`

Read [CONTRIBUTING.md](CONTRIBUTING.md) first. Then read
[CONSTITUTION.md](CONSTITUTION.md). This file has only the rules that are
specific to agents. They apply to each coding agent.

## Run tools

Run tools through `mise`, not from your path:

```bash
mise exec -- just test
```

`mise` is active in the shell of a person. It supplies the versions that
`.mise.toml` declares. The shell of an agent does not activate `mise`. Thus a
bare `just` runs the version that is installed globally. That version is usually
older.

The symptom is a check that fails here but passes in CI, on a file that nobody
changed. If this occurs, find the version that ran. Do this before you accept
the failure as real.

## Use the lab

[The lab](components/osapi-lab/README.md) runs osapi on Linux VMs on a Mac, the
hub. An agent can deploy the lab with no person present. The hub and the VMs
have passwordless sudo, so no recipe asks for a password.

Deploy the lab when a change needs a real host: to run the integration tests, or
to see that a read or a write operates on Linux.

- `just lab-session <name> "<commands>"` in osapi-lab holds the lab for your
  deploy and your tests, and gives it back at the end, also when a step fails.
  Use the issue as the name, such as `osapi-1139`. Other agents wait for it.
- `just bump` in osapi-lab puts your osapi build on each VM, and restarts osapi
  there, in about two minutes. Use it first for a change to osapi: it bakes no
  image. Run it in your session, with `LAB_SESSION` set.
- `just deploy` in osapi-lab bakes new images and clones the VMs again, in about
  twenty minutes. Use it when `packer/` changed, such as the config of an agent.
  `just bump` refuses to run then, and says so.
- `just ssh <vm>` opens a shell on a VM. Remove each file that you copy to a VM
  when you finish.
- `just int` in osapi-lab runs osapi's integration tests against the lab, with
  the run `deployment` that CI runs on its VMs, on `ubuntu-1` by name. Run it in
  your session after `just bump`, for each change that a real host can show.
  [What CI and the lab do differently](components/osapi/integration-tests.md#what-ci-and-the-lab-do-differently)
  has the differences.

A test in the lab includes the UI. The controller on `controller-1` serves it,
at the URL that `.lab/config/osapi.yaml` of osapi-lab names. For each flow that
the change touches, add its methods as steps on the Plans page, run them, and
look at the result: the fields that it asks for, the rows that it shows, and a
refusal. Then report the UI results with the CLI and integration results. A
passing type check of the UI is not a test of it. On 21 November 2026 a route
change went to review with the UI only type-checked, and a person had to ask for
the click-through. The UI is not on a local host. Thus an agent does not type a
token into it: a person signs in, then the agent continues. Remove the blocks
that you add, and anything that the flows wrote on a VM, when you finish.

Ask a person before `just teardown`, and before a change to the security
settings of the lab, such as its firewall or its sudo rules.

## Read the documents before you change them

For work on osapi, read
[the principles of osapi](components/osapi/principles.md) first.
[Design](CONSTITUTION.md#design) in the constitution has the rules that each
design obeys, in each repository.

Read the page of the component under `components/`, and the subjects that it
links. That page is the current description of how the component operates. It is
more current than other prose about the component.

Read the ADRs of the area in [adr/](adr/README.md) before you change a design or
review it. An accepted ADR is settled. Do not ask to undo it. If the evidence
shows that it is incorrect, propose a new ADR that replaces it.

Use the words of [GLOSSARY.md](GLOSSARY.md). It gives one word for each concept,
and the words that it replaces.

Read [ARCHITECTURE.md](ARCHITECTURE.md) when the work has an effect on how the
repositories fit together. The page of a component describes only its own
operation. Thus it does not have an agreement between components. If the page
does not have an agreement, that is not evidence that the agreement does not
exist.

Nothing here permits work that the constitution forbids. If you cannot obey a
request and the constitution together, say so. Do not select one and say
nothing.

## What you find during the work

Record an inconsistency. Do not make the change larger, and do not ignore the
inconsistency. Open an issue on the repository where the fix goes, with the
command that found it, and label it `side-finding`, its type and its component.
Then continue your work. [Issues](CONTRIBUTING.md#issues) has the rule, and
[Labels](CONTRIBUTING.md#labels) has the labels. Agents most often make the
change larger.

A page that does not agree with the code is the same situation. Say so. Fix the
page in its own change. Do not write around the error.

Work that you agree to do later is also an issue, in the repository where the
change goes. Open it when you agree to the work, with its labels. Work that
waits on a different issue is `blocked`, with a blocked-by link to that issue.
Your task list, your memory and the text of the session are not records. They
stop when the session stops, and nobody else can read them. Use a task list only
for the steps of the change that you do now.
[Tracking](CONSTITUTION.md#tracking) has the rule.

An independent agent checks your findings before you open the issue or start the
work. Use a new agent, not a fork, because a fork has your context. Give it the
goal, the files and your list. Do not give it your reasons. The agent finds what
the list does not have or has incorrectly. It measures each claim with a
command. Decide which of its findings are valid. Change the list. Send the list
to the agent again for a review. Stop when the agent approves the list, or after
three rounds. Then open the issue or start the work. Write the rounds of the
check in the body of the issue or of the pull request. Write each finding that
is still open there too. A finding of a reviewer does not need this check,
because the reviewer is an independent agent.

## Make a change

**Work in a worktree from a new `origin/main`.** Rebase it onto `origin/main`
again just before you open the pull request. When the owner wants to see each
edit as you make it, for example in the Docusaurus dev server, work on a branch
in the main checkout. Never leave changes behind in a checkout after the work
merged or moved.

**Put changes that edit the same files in sequence.** Changes that edit the same
registration lists or generated files cannot all stay mergeable at the same
time. Each merge makes the others conflict. Open one, merge it, then start the
next. Give parallel agents only work in different files. On 22 and 23 November
2026, 13 parallel migration pull requests each needed a rebase and a new
generation, many of them two times.

**Decide a choice that a rule of the project answers.** Make it, and write it in
the description of the pull request. Ask the owner only about a choice that no
rule answers, or that changes the design. Give a recommendation with the
question.

**Write an ADR when the owner decides.** A decision of the owner that meets the
bar of [adr/README.md](adr/README.md) gets an ADR in the same change. The page
gets the reason in one sentence and a link to the ADR. A decision that changes
an accepted ADR is a new ADR, and the same change deletes the old ADR.

**Keep each release compatible.** From v0.4.0, a release of osapi keeps what the
last minor release gives its users, because a team builds its platform on a
release
([ADR 0082](adr/0082-each-release-is-compatible-with-the-last-minor.md)). The
rule covers the API, the SDK and the CLI commands with their flags and their
`--json` output. It also covers the config keys, the cluster file, the join
string, the NATS subjects and KV keys that components share, and the stored
state.

- A form that a change removes or renames keeps working, with a warning, for one
  minor release. The next minor release removes it.
- A controller works with the agents of the last minor release.
- Stored state moves only through a migration
  ([ADR 0068](adr/0068-install-runs-the-migrations-of-a-release.md)).
- A form that no release has, such as a form that only `main` has, is not in the
  rule. Change it or delete it everywhere, in the same change, with no
  deprecated flag and no field for old callers.

In osapi, the facts of the last release in `internal/apicontract/testdata` are a
gate of CI. A test fails when a change removes or changes a route, a field, a
command or a flag of the release that the release did not mark.

**Read a host through gohai.** osapi reads and detects facts through gohai. When
gohai does not have a read that osapi needs, or its API does not fit, change
gohai first. Merge and release gohai, then use it in osapi. Do not copy the read
into osapi. [What gohai reads](components/gohai/collectors.md#what-gohai-reads)
tells which reads belong in gohai, and which stay in osapi.

**Generate test doubles.** A double of an interface of the organization is a
`mockgen` mock in a `mocks` package. Do not write a fake by hand. The exceptions
are in the Test doubles section of each CONTRIBUTING.md.

**Remove a plan when its work is built.** A plan page, such as a migration plan,
is temporary. Move each part that you build into the page of its subject, and
delete the plan when the work is complete.

**Change a shared convention in each repository at the same time.** The Go
repositories of osapi-io have the same sections of CONTRIBUTING.md, in the same
order. The `.github/` directory of each repository has the same configuration
files. Change a convention in each repository and in `templates/CONTRIBUTING.md`
together. Do not add a configuration file in a different location: a root
`codecov.yml` replaces `.github/codecov.yml`, and nothing fails.

## Check a change

Run only the checks that can find a problem in your change. CI runs the full
suite on the pull request. The full suite of osapi takes approximately ten
minutes. Do not run it, and do not run a test of a full directory tree. In this
repository, `just test` is fast, and it is the gate.

Do not run checks while you edit. Run them one time, before the commit:

- `go test -cover` on each package that you changed.
- The format checks of the kinds of file that the branch changes against
  `origin/main`: `just go-fmt-check` for Go files, and `just md-fmt-check`,
  `just docs-fmt-check` and `just react-fmt-check` for the other files. Run
  `go tool golangci-lint run` on the changed packages. CI found unformatted
  files that an edit script changed on osapi #710, #718, #721 and #887.
- When you move or delete a route or a command in osapi, keep the form of the
  last release, with its mark, for one minor release. Record the
  `internal/apicontract` golden file again. Then search `docs/docs/sidebar`,
  `test/integration` and `ui/` for the old path, the old API page and the old
  command words. Run `go test ./cmd/` too.
- When you add or change a gohai collector field, run `go generate ./...`, which
  writes `pkg/gohai/validate/gohai.schema.json`, and `just md-fmt`.

## Open a pull request

Open the pull request when the change is complete and its checks pass. Do not
ask first.

- Open it ready, never as a draft. When something is not tested, say so in the
  description.
- A change to a component has a specs pull request. Open the specs pull request
  first. Put `Specs: <url>` in the description of the component pull request
  when you create it, and link back from the specs pull request.
- Put `Closes #<n>` in the description for each issue that it completes.
- Before you push to a branch again, make sure that its pull request did not
  merge. A squash merge orphans a commit that you push after it.
- Do not wait on CI after you open a pull request. Start the next work.
- Give it a title of 50 characters or fewer. The squash merge makes the title
  the commit subject.
- Two other agents review each pull request: a standards review and a code
  review. Never certify your own pull request.
  [pr-review-model](.claude/skills/pr-review-model/SKILL.md) has the labels and
  the steps.
- To fix a batch of issues, use [fix-round](.claude/skills/fix-round/SKILL.md):
  commits on a working branch with no pull request, and one pull request with
  one CI run at the end.

When the owner asks to close out the work, merge each pull request when it has
both review labels, `standards-reviewed` and `code-reviewed`, and its checks
pass: the specs pull request first, then the component pull request. Rebase a
pull request that conflicts, generate again, and push. After you push a fix,
watch the new run. Do not leave a green pull request unmerged.

## Close an issue

Close an issue only when each item that it waits on is closed: its sub-issues,
and the issues that it names as a part or as a block. Tick its task boxes when
it closes. Each item of a tracker that is not complete has its own issue, as a
sub-issue of the tracker.

An issue about current behavior does not wait on a design that nobody decided.
Move each such part to a `decision` issue in the repository where it would be
built, write a comment on the original issue, and close the original on the
current work.

A security finding that somebody can exploit, in a public repository, is a
private draft security advisory, not an issue. An issue is public when it opens.

## Report to the owner

- Give the full URL of each issue, pull request, commit and run. Do not use link
  text, and do not give a number without its URL.
- After you open or change pull requests, list each one that is still open from
  the work, one URL on each line, with what it does and what it waits on. List
  only the pull requests that you opened.

## Write a page

**Run `unslop` on all text that you write.** It applies to prose here as
`mdformat` applies to the format. The sign that it finds most often is the em
dash.

**Use `/document`. Do not write a page by hand.** It has the voice, puts the
subject in the correct location and runs `unslop`.

**Write sentences in Simplified Technical English.** The constitution requires
STE for the pages of each repository, not only these pages. `/ste-100` writes
and checks them. Use it here, and when you change the docs of a different
repository from this one. The voice decides what a page says. STE decides how
each sentence says it.

**Put content in the page of its subject.** The README of a component is an
index. It tells what the repository is, and has a table of links to its
subjects. Text about how osapi queues work goes in the page about the queue.
Merge it with the text that is there. Do not add it at the end.

## Commit trailer

When an agent writes a commit, end the commit message with a trailer that names
the agent. Use the trailer that the documentation of the agent gives.

The skills are in `.claude/skills`. `.agents/skills` is a link to that
directory. Thus each coding agent uses the same skills.
