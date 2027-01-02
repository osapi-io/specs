# Constitution

These are the rules for each repository in this organization. They are in one
file because there are seven repositories. If you write a rule seven times, you
must keep seven copies the same.

Each rule is here because the organization made the error first. A rule that
somebody adds only to fill a document is noise. Thus each rule names its
evidence, where there is evidence.

## Documentation

A repository states all of the conventions that apply to it. A reference to
guidance in a different location does not replace that statement. These readers
see only the one repository:

- a reviewer who reads a pull request in a browser
- a contributor who works offline
- an agent with one checkout

When a convention applies to more than one repository, each repository states it
in the same words. Thus a different word means a different rule.

Do not write a rule as prose if a tool already enforces it. The configuration is
the statement of record. The documentation says where the configuration is.
People must update prose about the settings of a tool by hand, and no check
finds an error in it. Thus the prose becomes incorrect, but it continues to look
correct.

## Verification

Measure a claim about the codebase. Do not only examine the code. If you read
the code and make a conclusion, that is a hypothesis. If you run a check that
fails when the claim is false, that is a result.

When you report that work is complete, give the output that shows it. "Tests
pass" is a claim. The command and its output are evidence.

If a check can be automatic, make it automatic. A rule that only a review
enforces stays true only until the reviewer is busy.

## Design

A system that grows one feature at a time gets a new shape with each feature.
Each shape works alone. Together, the shapes make a system that is difficult to
learn, and a fix in one shape does not fix the others. These rules keep one
design.

**Build one concept one way everywhere.** If one DSL works one way, each DSL
works that way. If one path has spans, each path has spans. If one extension
point registers one way, each extension point registers that way. Examine each
change against these concerns:

- the definitions and the generators: the DSLs, the catalogs and what they
  generate
- the extension points
- the spans, the metrics and the logs
- the audit entries
- the errors and the refusals
- the status, the conditions and the timeline
- the config and its defaults
- the permissions
- the names and the verbs
- what a user reads: the API, the CLI, the SDK, the UI, the MCP server, the
  skills and the docs show the same thing
- the tests and the lab
- the alignment of gohai and osapi

A change that adds a second way to do a thing also changes each use of the first
way to the second way. If it cannot do that, it does not add the second way.

**Find the general mechanism before you add one.** One general mechanism is
better than several special ones. Before you add a mechanism, find the mechanism
that does the job now. If none does, find one that can do it after a small
change. A change deletes what it makes unnecessary, in the same change. In
osapi, a form that a release has continues to work, with a warning, for one
minor release first
([ADR 0082](adr/0082-each-release-is-compatible-with-the-last-minor.md)).

**Examine each change for four things.** Ask these questions of each design and
of each change:

1. Simplicity: does it need to exist? Is it the simplest design for its job? Can
   one general mechanism replace several special ones?
2. Bugs: which real defects does it have? Give each defect the command that
   shows it.
3. Design problems: how does it fail? What is its limit on the largest fleet?
   What can each attacker do through it? What does an upgrade do to it?
4. Consistency: does it build each concept in the way that the list above gives?

**A design names the use cases that it serves.** The integration tests cover
each of these use cases.
[The principles of osapi](components/osapi/principles.md) give the use cases of
osapi, the size of its fleet and its attackers.

On 1 Jan 2027 a review of the whole of osapi, at `a5ffba98bc`, found many shapes
for one concept (osapi-io/osapi#2526). Each feature brought its own shape, and
no change converted the shapes before it. The review found these shapes, with
others:

- seven DSLs, where the endpoint kit repeats the files of the behavior kit
- 30 loops in two framework shapes and two status shapes
- four shapes of an event
- five paths for an agent to join
- desired state in seven shapes
- labels that come from six sources

These commands measure the DSLs, the kits, the loops and the framework shapes
again, at osapi `1446e7975d`. That commit has two more built-in loops than
`a5ffba98bc`:

```sh
cd ~/git/osapi-io/osapi
r=1446e7975d
# 7: the DSLs
git grep -h 'dsl\.Register(' $r -- '*.go' ':!*_test.go' | wc -l
# 18: the names of the endpoint kit, of its 21, that the behavior kit also has
comm -12 <(git ls-tree --name-only $r:internal/behavior | sort) \
  <(git ls-tree --name-only $r:internal/controller/endpoint | sort) | wc -l
# 31: the built-in loops. Each audit sink adds one more.
git grep -l 'reconciler\.Register' $r -- 'internal/reconcilers/*.go' \
  ':!*_test.go' | wc -l
# 2: the framework shapes, reconciler.New and reconciler.NewSteps
git grep -h 'newManagerFn *=' $r -- '*.go' ':!*_test.go' |
  awk '{print $NF}' | sort -u
```

## Audit and telemetry are part of the design

A change that adds a path, or that changes state, says in its design which audit
entry it writes and which spans it makes. Its test shows them. They are not
added after the change merges.

- **Audit.** Each change of state writes one audit entry: who did it (a person,
  a token, the system or an agent), what it did, to what, and the result. This
  includes a change that does not go through an API, such as a local command or
  the work of a process on its own.
- **Spans.** Each operation that crosses a process or a store has a span: a
  request, a job, a read or a write of NATS, a vault, a command.
- **No secret in either.** A value of a secret, a token or a key is never an
  attribute of a span or a field of an audit entry. A test checks it.

On 25 Nov 2026 a sweep found more than ten changes of state with no audit entry,
and six areas with no spans: each one was added without them
(osapi-io/osapi#1425, osapi-io/osapi#1426).

## What a user can call, a user can learn without the source

People and their agents use osapi with no access to its source: from the binary,
the SDK and the docs. Thus a change that adds or changes what a user can call
ships with what teaches it, in the same change:

- **A command or an endpoint** is named in a reference of the skill that its
  user reads, `osapi` or `osapi-operations`, with its `--json` use, and links
  its page in the docs.
- **An SDK service or type** is in the SDK's own catalog (`osapi sdk`), and the
  `osapi-sdk` skill teaches it from that catalog, not from source files.
- **The skills come from the binary.** `osapi skill install` writes the skills
  of the build that runs it, and they read that build's catalogs:
  `osapi help --json`, `osapi dsl … get`, `osapi sdk`. A skill never points at a
  file of the repository.

A test enforces it: a command group or an SDK service that no skill names fails
CI (osapi-io/osapi#1473). On 26 Nov 2026 an audit found twelve command groups,
among them the join tokens, NATS auth and the agent's service, that no skill
named.

## Tooling

Declare each tool that a repository runs in the location where the repository
declares its tools. A tool that comes from the installation of each developer is
not the same tool on each machine. It is also not the tool that continuous
integration runs.

The two provisioning paths use the same version. If nothing updates a version
automatically, the two paths use the latest release, so that they change
together. If a mechanism updates the version, the two paths pin it, and that
mechanism changes the two. If one path pins a version and the other path does
not, the two versions become different.

Pin a tool when you commit its output. Then the committed file does not change
when a different person runs the generator.

Pin a GitHub Action from outside the organization by its full commit SHA. Put
its version in a comment at the end of the line:

```yaml
uses: actions/checkout@<40-character sha> # v7.0.0
```

The owner of an action can move a tag. A workflow that pins a tag runs the code
that the tag points to today. That is how the tj-actions/changed-files
compromise got to its users. Nobody can move a SHA. Dependabot reads the comment
and changes the SHA and the comment together. Thus the pin needs no maintenance.

Each workflow declares the token permissions that it needs in a `permissions:`
block. Put the block at the top of the workflow or on each job. The default
token of the repository is read-only:

```yaml
permissions:
  contents: read
```

Without a block, the workflow gets the default of the repository setting. On an
older repository, that default is write access to all things, which includes the
approval of pull requests. A workflow that declares nothing gets that default.
Thus each third-party action that it runs can push to the default branch.

A declared block also tells the purpose of a workflow. A workflow that labels
stale issues asks for `issues: write`, and a reader can see why. If a workflow
needs write access and does not declare it, it fails without a clear error. A
stale-issue job on a read-only default fails in this way.

## The language version

A tool version and a language version are different promises. The tool version
is the version that this repository builds with. The language version in
`go.mod` is a minimum. It is the oldest release that a consumer can build with.
Of the two versions, only the language version applies to other people.

The directive never moves down. It names the newest Go minor release that the
repository uses at the time it changes. When Go releases the next minor, the
directive stays where it is, and it is then the older of the two most recent
releases. When Go releases the minor after that, the directive moves up one
release. Thus the directive is never older than the older of the two most recent
releases, and a repository never lowers it to support an older release. Tool
provisioning still uses the latest release. A toolchain that is newer than the
minimum is always permitted, and it shows new vet findings early.

Continuous integration builds the minimum version. A declaration alone is not
sufficient. A repository that tests one version and promises two did not test
the promise. A day can come when a newer standard library call compiles locally.
On that day, the build of the minimum version breaks for each consumer, and
nothing reports it. The job that builds the minimum reads the version from
`go.mod`. It does not write the version again. Thus a change to the directive
also changes the build.

This file does not record the current release. The toolchain list gives it. The
reason is the same as the reason that this file does not record the repository
list.

## Correction

If a rule is incorrect when you apply it, stop the work. Correct the rule first,
in its own change. If you correct the rule and the code together, the rule only
describes what you already did. Also, the correction is in a place where no
reviewer examines it as a change of rule.

Write a requirement from evidence that the repository already has: its
configuration, its history, or a failure that occurred. A standard that you
invent to fill a template is noise, not a constraint. The repository does not
obey it from the first day.

## Repositories

The repositories in this organization are the result of
`gh repo list osapi-io --no-archived --visibility public`. No document keeps a
copy of that list.

A written list is correct when you write it. It is incorrect after somebody adds
the next repository, and nothing shows that change. Work on more than one
repository gets the set from the command each time. To use fewer repositories,
make the set smaller when you use it. Do not keep a second list.

Do not record what a command can give. Such a record is a cache that nothing
updates and nothing checks. It looks current until somebody measures it.

## Tracking

An issue records that something must change. The page records the result of that
change. These are two stages of one piece of work, not two records of it. The
pull request that makes the page true closes the issue.

An issue keeps an intent when nobody works on it. Track work in progress where
you do it. If you copy it into issues, you make a second list. That list becomes
different from the first, and a reader can find the incorrect list first.

Open an issue when the work is larger than the current change. When the work is
not larger, fix it directly. This rule applies most to an inconsistency that you
find during a different task. If you make the change larger, the fix is hidden
in a diff about a different subject. If you say nothing, the fix is lost.
Neither result is tracking.

Work that you agree to do later is an issue from the time that you agree to it.
This includes a next step that you name at the end of a change, a candidate that
you give with other candidates, and each step of a plan page that nobody has
started. Before you open the issue, look for an issue that has the work. A plan
page tells the order and the design. Thus the issue links to its section and
does not copy it.

The task list of an agent, its memory and the text of a session are not records.
They stop when the session stops, and nobody else can read them. An agent can
use a task list for the steps of the change that it does now. Each item that is
not done when the change merges becomes an issue, or the agent deletes it.

An issue has the evidence that found it, with the command that shows the problem
again. The reason is the same as for a page.

Open an issue in the repository where the change goes. Do not open it in the
design record, because the reader of the code looks in the repository. Thus work
across the organization reads issues together with pull requests and alerts. If
nobody writes an intent as an issue, nobody can find that work.

Do not open an issue for a problem that an attacker can use. An issue is public
when you open it. Report the problem as a draft advisory on the repository that
it affects.

## The documents

The page of a repository tells what the repository is before it tells what
people decided about it. In this order, it tells:

1. what the repository is
2. where it is among the other repositories
3. how to build it
4. what a consumer can depend on
5. what somebody measured, and the command that measures it again
6. where its prose and its code do not agree
7. what it does not include

Documentation that only grows at the end records a sequence of changes. It tells
what people decided, and never what the thing is. A new reader learns how one
mechanism works before the reader learns the purpose of the repository. The
osapi documentation was in that state after five changes: 1,840 lines, no
statement of purpose, no dependency and no architecture.

A page explains a system to a person who must work on it. It is not a
specification. It has no requirement identifiers, no "MUST", no user stories and
no acceptance scenarios. A person who learns the system reads a page many times.
The formal style helps a reviewer one time, and it makes the page more difficult
for that reader each time.

A heading names the thing. Add its path if the path helps. Write a statement in
the present tense, and write it one time. A design decision gives its reason in
one sentence, at the first location where it occurs. For example, the reason
that the liveness probe checks nothing goes next to the liveness probe.

The decisions are in `adr/` of specs, one architecture decision record (ADR) for
each decision. An ADR tells what was decided, why, which options were rejected,
and that the decision is settled. The page links the ADR next to the sentence of
the reason. A page does not tell who decided, or when. A changed decision is a
new ADR, and the same change deletes the old ADR. Git keeps the old ADR, so a
page keeps no history. [adr/README.md](adr/README.md) tells when to write an
ADR.

On 28 December 2026, 54 lines of 26 pages had the words of a decision, such as
"The owner decided this on". The owner's decisions were also in comments on
about 65 issues. Reviewing agents did not read these as settled, and asked to
change designs that the owner had decided:

```sh
cd ~/git/osapi-io/specs
git grep -c -i -E 'owner (selected|decided|chose)|decided on|the decision' -- components ARCHITECTURE.md
```

A page has no comments about the document itself. It does not tell how somebody
found a fact, that a fact is important, or what an earlier version said.

If it is shorter to show a thing than to describe it, show it. A configuration
block, a directory tree, a response shape and a command are documentation. A
paragraph about the shape of a configuration block is not documentation.

The documentation is a tree. The `README.md` of a component tells what the
repository is and links to its subjects. A subject that needs an explanation
gets its own page next to the README. A repository that one page can explain
keeps one page.

A change goes into the page of its subject. For example, a change about how
osapi queues work goes into the page about the queue. Merge it with the text
that is already there. The README gets one link, or nothing.

If you add each change at the end of one page, the page tells something about
each subject but explains nothing. The documentation of one repository was in
that state after seven changes. It had five subjects in 266 lines. It told a
small amount about each subject, and not sufficient information about any
subject.

The merge is the work. Two statements about the same mechanism become one
statement. The statement that stays has the content of the two. A page that
grows only at the end is a record of how somebody wrote it. It does not describe
what is true.

Write a page in a human voice. Check it for the signs of machine prose:

- em dashes
- bold labels that say the same thing as the line after them
- title case headings
- "serves as" in place of "is"
- lists of three items where the subject does not have three items

Each page in each repository in this organization uses Simplified Technical
English (ASD-STE100). STE uses one word for one thing, short sentences, the
active voice, and commands for steps. This rule applies to each README, each
CONTRIBUTING, the documentation site, and the skills that a binary ships.

A reader whose first language is not English can understand the page in only one
way. An agent that writes the next page has one style to copy. This file states
the rule, and no other file states it. The files of a repository do not write it
again. [ste-100](.claude/skills/ste-100/SKILL.md) has the rules and checks a
page against them.

Text that a generator writes obeys the rule through its source: the definition,
the comment or the template. Command names, flags, code and example output are
technical names, not sentences. Do not change them.

## What the repositories agree on

These rules apply to more than one repository. Thus they are here, and not in
the repository that found them first.

### The repository list is a command, not a document

The repositories in this organization are the result of this command:

```sh
gh repo list osapi-io --no-archived --visibility public
```

**No document keeps a copy of that list.** A written list is correct when you
write it. It is incorrect after somebody adds the next repository, and nothing
shows that change. Thus work on more than one repository gets the set from the
command each time. To use fewer repositories, make the set smaller when you use
it.

`--no-archived` is important. Archived repositories have Dependabot pull
requests that cannot merge, and a search of the organization counts them.

This rule started as a deletion. A list of the repositories, which people
updated by hand, had a dependency graph, which people also updated by hand. The
`go.mod` files and the justfiles already gave that graph. The list was removed,
and the rule that replaced it is `global/repositories` in each constitution.

**People broke the rule after that, and that is the useful part.** The baseline
of `osapi-justfiles` listed six consumers. The command gives seven, because
`specs` also gets justfile modules. The writer made the list from the six
*components*, not from the result of the command. **It was incorrect when the
writer made it. It did not become stale.** Age did not cause the error. The
point of view of the writer caused it.

### A rule a document states is reachable from the repository it binds

If these documents state a rule that people must obey, the repository where
those people work also states it, in one line. The reasons stay here. The
repository needs only the rule, so that a person with one checkout can find it.

A measurement of `osapi` on 2026-09-30 found ten rules that a contributor must
obey. The documentation of `osapi` stated two of them, and did not state eight.
Two of the eight had security advisories. Thus a checkout did not show some of
the rules that cost this organization the most.

```sh
cd ~/git/osapi-io/osapi
grep -ilE 'consistent across all layers' CONTRIBUTING.md   # stated
grep -ilE 'upsert' CONTRIBUTING.md                          # was not
```

### Every README has the shape of its kind

A README has the headings of its kind, in this order. The kinds are the ones
that [ARCHITECTURE.md](ARCHITECTURE.md) uses: the product, the components, and
the repositories of the organization. A repository can add its own headings
after Features, or after Usage where there is no Features, and before
Contributing. Collectors in gohai and Targeting in osapi-orchestrator are
examples. [templates/README.md](templates/README.md) has the shape of a Go
component, the most common kind.

| Kind                 | Repositories                                                   | Headings                                                                                                                             |
| -------------------- | -------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| The product          | osapi                                                          | Features, What you can ask, Where it goes next, Alternatives, Getting started, Documentation, Sister projects, Contributing, License |
| A Go component       | gohai, nats-client, nats-server, osapi-mcp, osapi-orchestrator | Install, Features, Usage (optional), Examples, Documentation, Contributing, License                                                  |
| Another component    | osapi-justfiles, osapi-lab                                     | Usage, Documentation (optional), Contributing, License                                                                               |
| An organization repo | specs, .github                                                 | Usage, its own headings, Contributing (where it has one), License                                                                    |

Each `##` heading starts with one emoji from this index. The same heading always
has the same emoji:

| Heading                 | Emoji |
| ----------------------- | ----- |
| Install                 | 📦    |
| Features                | ✨    |
| Usage, Getting started  | 🚀    |
| Examples                | 🧪    |
| Documentation           | 📚    |
| What you can ask        | 💬    |
| Where it goes next      | 🧭    |
| Alternatives            | ⚖️    |
| Sister projects         | 🧩    |
| Related works           | 🔗    |
| Collectors              | 🧰    |
| Targeting               | 🎯    |
| Operations              | ⚙️    |
| Skills                  | 🤖    |
| Doc-driven development  | 📝    |
| The design docs         | 🗂️    |
| Change the profile page | ✏️    |
| Contributing            | 🤝    |
| License                 | 📄    |

A new heading gets an emoji in this table before a README uses it. A new
repository gets a kind in the first table, and the same kind in ARCHITECTURE.md.

Emojis go only on `##` headings, and in the items of a Features list. Do not put
them in other headings or in body text. Use bold rarely, and never as the label
at the start of each item of a list.

```sh
cd ~/git/osapi-io
for r in */; do
  [ -f "$r/README.md" ] && echo "$r $(grep -E '^## ' "$r/README.md" | tr '\n' '|')"
done
```

### Each pull request passes its checks before it merges

Branch protection on `main` requires the checks of each pull request. The
`.github/repos.json` of the repository names them in
`branch_protection.required_status_checks.contexts`, and
`gh reposync --apply --repo <name>` sets them. After a change to `repos.json`
merges, run it. `gh reposync --check` shows a difference.

GitHub requires only the checks that the list names. With no list, it requires
nothing.

`required_status_checks.strict` is `false`. A pull request merges when its own
checks passed, also when `main` moved after they ran. Thus a merge does not wait
for a rebase and a second run of CI. CI on `main` finds a break that two pull
requests make together. A pull request that conflicts with one that merged still
needs a rebase.

A required check must report on each pull request:

- **A workflow that gives a required check runs on each pull request.** It has
  no `paths:` filter on `pull_request`. A workflow that does not start gives no
  check, and branch protection waits for that check with no end.
- **To skip work, skip the jobs, not the workflow.** A `changes` job finds
  whether the pull request changes the files that the jobs test, and each job
  runs only when it does. A pull request of docs does not run `go test`.
- **Require a gate job, not the jobs that it skips.** Branch protection counts a
  skipped job as passed. A failed job skips each job after it, so those jobs
  pass too. Thus a workflow that skips jobs has one job, such as `go-ok`, that
  runs each time. It passes when each job passed, or when none had to run and
  each was skipped. The list names that job.
- **Each required name is one job.** Two jobs with the same name, such as `lint`
  in two workflows, make the name unclear.
- **A job that a pull request must pass is in the list in the same change.** A
  new job that is not in the list does not block a merge. A renamed job that is
  in the list blocks each merge until the list changes.

On 10 Dec 2026, `main` of each repository required no check. `repos.json` had
`strict: true` and no list, and `gh reposync` always sent an empty list. With
auto-merge, osapi-io/osapi#2163 merged 12 seconds after its last push, before
its checks ran (retr0h/gh-reposync#6, osapi-io/nats-client#286).

### A Dependabot update merges by itself after its cooldown

Dependabot opens a pull request for a release only when the release is old
enough. The `cooldown` of each entry in `.github/dependabot.yml` sets the age:
`default-days: 7` on each entry, and `semver-major-days: 14` on the ecosystems
that use semver (`gomod`, `bun`, `npm`, `uv`, `swift`). A hijacked release is
usually found and removed in that time.

`.github/workflows/dependabot-auto-merge.yml` then turns on auto-merge for a
minor or a patch update. GitHub merges the pull request with a squash when the
checks that `repos.json` requires pass. The workflow trusts only Dependabot:

- The pull request and the push that starts the run are both by
  `dependabot[bot]`. A push by somebody else turns auto-merge off, because the
  commit is then not the one that Dependabot made.
- `dependabot/fetch-metadata` gives the update type. A group gets the highest
  type in the group. A major update turns auto-merge off. This also applies when
  a later push by Dependabot changes the update to a major one.

The `restrictions` of branch protection in `repos.json` let only the owner push
to `main`, and GitHub merges as the account that turned auto-merge on. Thus the
workflow turns it on with `AUTOMERGE_TOKEN`, a token of the owner that is a
Dependabot secret of the organization. Only a run that Dependabot starts can
read a Dependabot secret.

A major update, and a pull request with a commit from somebody other than
Dependabot, wait for a person. The
[org-status](.claude/skills/org-status/README.md) merge queue vets each of them,
then merges it.

A security update does not wait for the cooldown, and a minor or a patch
security update merges by itself on the day that it opens. The advisory that
GitHub reviewed names the fixed version, and a fix that waits a week leaves the
vulnerability in place for that week.

A repository runs the workflow only when its `repos.json` names required checks.
With no required check, auto-merge merges immediately, as the section above
shows. A bump that conflicts with a merged one waits, and Dependabot rebases it.

On 24 Dec 2026, 21 Dependabot pull requests of osapi-io were open. The
org-status merge queue asked Dependabot to rebase or recreate 12 of them, one
after the other, and each one then ran CI again. The owner then decided to trust
the updates of Dependabot, and no other author.

### A Go package is one thing

These rules apply to each Go repository:

1. **A package holds one kind of thing.** Its name tells what it holds. Do not
   make a package named `util`, `common`, `helpers` or `shared`. Such a name
   tells nothing, and code that is not related collects in it.
2. **The name of a package is the last part of its path.** An exported name does
   not repeat the name of its package inside a longer name. A caller reads
   `atomicfile.Write`, not `atomicfile.WriteFileAtomic`. The main type of a
   package can have the name of the package, as `time.Time` and
   `context.Context` do.
3. **A caller does not need an alias.** If a file must import two packages that
   have the same name, rename one of the packages. An alias is a different name
   in each file that uses the package. Mock packages are the exception: each is
   named `mocks`, beside the code that it mocks, so a test that uses two of them
   gives one an alias. A clash with a package outside the module, or between two
   names that are both correct, also takes an alias.
4. **A directory can group packages that belong together.** The name of the
   directory tells what the group is, for example `telemetry/` for `metrics` and
   `tracing`.
5. **Do not put many packages under one package.** A package is one thing. If
   packages collect under it, find the group that they make, and give that group
   its own directory.

Rules 1 to 3 come from the Go documentation:
[Effective Go](https://go.dev/doc/effective_go#package-names) and
[Package names](https://go.dev/blog/package-names). A repository puts its own
rules about the layout in its `CONTRIBUTING.md`, after these.

This command counts the imports that use an alias of a package in the same
module. A change to the layout makes the count smaller:

```sh
cd ~/git/osapi-io/osapi
git grep -hP '^\t+[a-zA-Z][a-zA-Z0-9]* "github.com/osapi-io/osapi/' -- '*.go' ':!*.gen.go' | wc -l
```

### Go code does not panic

Code that is not a test never calls `panic`. A function returns an error, also
for a registration error or a programming error, and `main` reports the error
and exits with a code that is not zero. A panic stops the whole process. In an
agent that is a host with no management. In a library it is a crash in the
program of somebody else.

A `recover` that stops a panic from a dependency is permitted. The `forbidigo`
linter of each Go repository fails a `panic` outside a test:

```sh
cd ~/git/osapi-io/<repo>
git grep -nE '\bpanic\(' -- '*.go' ':!*_test.go' ':!*.gen.go'
```

### Every CONTRIBUTING.md has one shape

[templates/CONTRIBUTING.md](templates/CONTRIBUTING.md) has the sections that the
`CONTRIBUTING.md` of each repository shares, with their headings, their order
and their text. A repository copies them and puts its own sections between them.
It does not rename, move or remove a shared section. A paragraph that the
template marks as optional stays only where its condition is true. specs has no
code, so its `CONTRIBUTING.md` has its own shape. `.github` has no
`CONTRIBUTING.md`, because GitHub shows that file of `.github` in each
repository of the organization that has none of its own.

Each repository has these sections: Before you start, Prerequisites with Coding
agents, Before you commit, Branches, Commit messages, Submit a pull request, AI
usage and FAQ. The Go repositories also have Setup, Project structure, Code
style with Documentation, Code standards with its five subsections, and Tests
with Test file conventions.

A change to a shared section starts in its template. The same work then changes
each repository. Nobody can trust a convention that is different in each
repository.

[templates/AGENTS.md](templates/AGENTS.md) does the same for `AGENTS.md`. Its
shared parts are the summary line, the introduction, Run tools, Where the rules
come from, Track work in issues, Commit trailer and Design pages.
[templates/CLAUDE.md](templates/CLAUDE.md) is the whole `CLAUDE.md` of each
repository: a pointer to `AGENTS.md` and to this constitution. specs has its own
`AGENTS.md`, for the same reason. The `AGENTS.md` of `.github` has only the
shared parts that apply to a repository with no code, no tools and no build. It
leaves out Run tools and Design pages. Its summary line, its introduction and
Where the rules come from have their own text, because `.github` has no tools
and no `CONTRIBUTING.md`.

```sh
cd ~/git/osapi-io
for r in */; do
  [ -f "$r/CONTRIBUTING.md" ] && echo "$r $(grep -cE '^##+ ' "$r/CONTRIBUTING.md")"
done
```
