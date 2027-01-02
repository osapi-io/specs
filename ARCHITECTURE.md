# How the osapi-io repositories fit together

**The product is a control plane for a Linux fleet.** You declare the state of
your hosts, and osapi keeps them there. A cluster file names each host, its
roles, its labels and its config. One binary runs NATS, the controller and the
agent. A person, a script or an AI agent uses the same API.

Each change that a request makes to a host is a typed operation that osapi
checks, confines and audits. A local command that installs, maintains or removes
osapi itself, such as `osapi install` or `osapi cluster apply`, is
[the exception](components/osapi/install.md#in-the-process-with-no-broker). Its
work runs as root, outside the root broker, on the host or over SSH. You change
a host through the API. You do not log in and edit files. The design comes from
the need to do this on a fleet, not on one machine:

- osapi queues the work, so that the API does not wait for twenty machines.
- The results come back for each host.
- An agent must prove its identity before a job can target it.
- Reconcilers compare the desired state with each host, and fix each difference.

There is one product. An operator runs osapi. Each other repository supports
osapi or controls it.

The `specs` repository has this documentation and is not a component. It is
important in one location below, because it uses `osapi-justfiles` like the
other repositories. Thus a change to the justfiles has an effect on nine
repositories, not eight.

```
      nats-client ─┐
      nats-server ─┼─→ osapi ──→ osapi-orchestrator
      gohai ───────┘           (osapi's read layer: moving to it)

      osapi-lab ←── osapi-mcp  (runs a checkout of osapi on real hosts;
                                typed tools for it, for agents)

      osapi-justfiles          (build, all nine, by fetch)
```

| Repository                                                    | Is                                     | Read it to learn                               |
| ------------------------------------------------------------- | -------------------------------------- | ---------------------------------------------- |
| [osapi](components/osapi/README.md)                           | The API and the agent                  | how a request becomes work on a host           |
| [osapi-orchestrator](components/osapi-orchestrator/README.md) | A declarative layer over osapi's SDK   | how to describe ordered work across hosts      |
| [nats-client](components/nats-client/README.md)               | A wrapper over the NATS client         | what the transport of osapi gives it           |
| [nats-server](components/nats-server/README.md)               | A NATS server embedded in its consumer | how osapi runs its own bus                     |
| [gohai](components/gohai/README.md)                           | A system fact collection library       | how gohai collects facts, if you need them     |
| [osapi-justfiles](components/osapi-justfiles/README.md)       | Shared `just` recipes                  | why `just test` is the same in each repository |
| [osapi-lab](components/osapi-lab/README.md)                   | A fleet of real machines running osapi | how to try a branch on hosts before a release  |
| [osapi-mcp](components/osapi-mcp/README.md)                   | An MCP server for the lab              | which typed tools an agent has in the lab      |

## Where to start

**Start with osapi.** Each of the other seven repositories gives data to it,
uses it or runs it. Thus its document makes the others clear. Read the
[job system](components/osapi/job-system.md) of osapi next, because the full
product uses the queue.

## What crosses a boundary

### The transport

osapi embeds a NATS server through `nats-server` and connects to it through
`nats-client`. **Neither of these repositories knows about the other**, and
neither knows about osapi. They wrap the two ends of the same upstream library.
osapi is the only thing that uses the two.

The reconnection policy and the logging of the embedded server are decided in
the two wrappers, and set by osapi. Neither wrapper states what osapi sets.

The two wrappers stay repositories, because each keeps one end of NATS in one
place ([ADR 0100](adr/0100-nats-server-and-nats-client-stay-repositories.md)).
osapi still imports the upstream server directly in `internal/bus`,
`internal/bus/server` and `internal/bus/storekey`. It also wraps `nats-server`
again in `internal/bus/server`. The high availability of osapi-io/osapi#2526
removes the direct imports and the second wrapper.

[The message bus](components/osapi/transport.md) has how osapi sets them. A
person who debugs the transport looks there.

**osapi calls NATS only through the methods of `nats-client`.** It keeps no
JetStream handle, and it does not call `nats.go` or `jetstream` itself. Each
method takes `ctx` first and the name of the bucket or the stream. Thus each
call to NATS is in the traces and the metrics of osapi, because `nats-client`
makes the span and the metric in one place.

When osapi needs a call that `nats-client` does not have, add the method to
`nats-client`, with its span and its metric. Do not add a direct call in osapi.
A direct call is not in a trace, and nothing tells the person who reads the
trace that a call is not there.

`nats-client` returns concrete types and declares no interface for its own
methods. Each osapi package declares the interface of the methods that it uses,
and makes its mocks from that interface. A bucket goes into a package as its
name, not as a handle.

### The SDK surface

`pkg/sdk/client` is the contract between osapi and its orchestrator. After a
justfile change, a change to it has the widest effect of all code changes in the
organization.

The orchestrator pins a **released tag of osapi**. Thus a break comes later, but
it comes. A rename passes in osapi. It then fails in the orchestrator when
somebody updates the pin. The rule is: **merge a rename and its version update
together**. This is the only coordination rule in this organization that applies
to more than one repository.

The generator of osapi also writes code for the orchestrator: `gen/step` of an
extension module calls `HostStep`
([The typed steps](components/osapi/extension-kit.md#the-typed-steps)). osapi
does not build that code. The orchestrator builds it and runs it, with the osapi
that it pins. Thus a change to `HostStep` goes into the generator of osapi
first. The orchestrator then takes it with its version update, by the same rule.

The connection goes further than the layer for it. The `internal/engine` of the
orchestrator imports the SDK of osapi directly. Thus `internal` there controls
visibility, but it does not make the engine independent. The engine declares no
interface that can isolate it.

In the last phase of osapi-io/osapi#2526, a workflow becomes a kind of osapi,
and the organization archives osapi-orchestrator. Then the Workflow kind is the
one way to write ordered work, and this coordination rule goes with the
orchestrator ([ADR 0088](adr/0088-a-workflow-is-a-kind.md)).

### The command line of gohai and osapi

gohai and osapi have one author, and a person or an agent that knows one binary
knows the other. Thus the two binaries keep these rules. osapi has the rules of
the command line and of disclosure, and gohai has the rules of an extension.
Each binary keeps its own color palette.

| Subject        | The rule                                                                                                                                                                                                                                                                                                                                                                                                                             |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Words          | A noun, then a verb: `extension list`, `dsl behavior get`. The verbs are `list`, `get`, `spec get`, `validate` and `create`, `generate` where a binary generates code, and `verify` where a binary runs the examples of a part on a host.                                                                                                                                                                                            |
| A name         | A flag, `--name`, not a position. `create --name` writes a skeleton.                                                                                                                                                                                                                                                                                                                                                                 |
| JSON           | A persistent `-j, --json` on the root. A mounted command reads it, and does not declare its own.                                                                                                                                                                                                                                                                                                                                     |
| A list         | `{"items": [...]}`. A `get` is one object. A `spec get` is `{"kinds": [...]}`. The answer of a job is `{"job_id", "results"}`, not a list. `results` has one row for each host. When a method gives a `list`, a host with items has one row for each item. Each row has its `hostname` and `status`.                                                                                                                                 |
| A validation   | `{"<count>", "valid", "problems", "fixes"}`. A problem is `{<subject>, rule, message, fix}`.                                                                                                                                                                                                                                                                                                                                         |
| Errors         | Exit 0, 1, or 2 for a usage error. With `--json`, stderr has `{"error", "reason"}`. `help --json` gives this contract and each flag.                                                                                                                                                                                                                                                                                                 |
| Required flags | `MarkFlagRequired`, so a missing flag is a usage error.                                                                                                                                                                                                                                                                                                                                                                              |
| Repeated flags | A string slice: `--tool claude,codex` and two `--tool` flags are the same.                                                                                                                                                                                                                                                                                                                                                           |
| Paths          | `-o, --output` is a file that the command writes, `--dir` a directory that it writes, `--path` a repository that exists, and `--file` a file that it reads.                                                                                                                                                                                                                                                                          |
| Version        | `version` prints a table, and `--json` the snake_case keys `version`, `commit`, `tree_state`, `build_date` and `extensions`. The version is the Go module version with its v, such as `v1.32.0`, also for a release. Each extension that the binary has is a row and an item of `extensions`, with the shape of an item of `extension list`: its name, kind, module and module version. `extension spec get` describes those fields. |
| Help           | Short, then Long. Examples are in the `Example` field. A command that writes files prints a `Next` section.                                                                                                                                                                                                                                                                                                                          |
| Rules          | Each group declares its rules once. `spec get`, `validate` and the help read them. Each spec ends with a section of what is not built, which tells an agent to stop and tell the person.                                                                                                                                                                                                                                             |
| Docs           | The spec pages and the command pages are generated from the binary, and a check fails when they are stale. A how-to page links them, and does not copy them.                                                                                                                                                                                                                                                                         |
| Extensions     | `<vendor>.<name>`, `Register` in `init`, and a duplicate name stops the process. `extension list\|get\|spec get\|validate\|create`, `extension generate` in osapi, and `xbuild --with`. A test kit has `Check(t, …)` and `Problems(…)`.                                                                                                                                                                                              |
| Skills         | `skill list\|get\|install --check`. One managed section in `AGENTS.md`, and `@AGENTS.md` in `CLAUDE.md`. An installable skill that writes an extension: `gohai-extension` and `osapi-extension`. A skill reads the binary, and a test fails when no skill names a command group.                                                                                                                                                     |

gohai keeps these rules (osapi-io/gohai#874), and osapi keeps them
(osapi-io/osapi#2342). A change to one of these rules changes the two binaries
in the same work.

### The build

Each repository gets `osapi-justfiles` through a justfile recipe, at the commit
that `main` is at when the recipe runs. The recipe writes that commit to
`.just/remote/VERSION`, and prints it. No repository asks for a different
commit, so a merge gets to each repository at its next `fetch`. Each repository
ignores `.just/` in git.

`md` goes to all nine consumers, `just` to eight, `go` to six, and `react`,
`docusaurus` and `ansible` to one each. Thus **a change to `md.just` has the
widest effect in the organization.** The specs repository uses it. Its
`just test` checks each change to these documents.

### Continuous integration of the Go repositories

The six Go repositories are gohai, nats-client, nats-server, osapi, osapi-mcp
and osapi-orchestrator. Each has `.github/workflows/go.yml`, and each workflow
runs the checks that `just test` runs on a laptop. Thus a check that passes on a
laptop passes in CI.

Each workflow keeps the cache of golangci-lint between runs. An `actions/cache`
step restores `~/.cache/golangci-lint` before the lint:

```yaml
key: golangci-${{ hashFiles('go.sum', '.golangci.yml') }}-${{ github.sha }}
restore-keys: golangci-${{ hashFiles('go.sum', '.golangci.yml') }}-
```

A run restores the newest cache with the same `go.sum` and `.golangci.yml`, and
saves its own cache at the end. Thus golangci-lint examines only the packages
that changed. On osapi, a run with no cache takes 60 to 110 seconds, and a run
with the cache takes about 2 seconds. A change to `go.sum` or `.golangci.yml`
starts with no cache. A pull request reads the caches of `main` and of its own
branch, not those of a different pull request.

Each workflow has the same four jobs, and the shared `go` module of
osapi-justfiles has their recipes:

- A plan job runs `just go-ci-checks` and `just go-unit-plan`. Their output is
  the matrix of the other jobs. osapi has no plan job (below).
- Check jobs. `go-test` runs the checks of two lists, `go_quick_checks` and
  `go_slow_checks`, and `go-ci-checks` prints the same lists. The quick checks
  share one job, and each slow check is a job. A repository adds its own checks
  to the lists. Thus a check that is added to a list runs on a laptop and in CI.
- Unit jobs. `go-unit-plan` weighs each package by its lines of test code, and
  gives each package to the lightest shard, the heaviest package first. It makes
  one shard for each `go_shard_weight` lines, 20,000 by default, up to
  `go_shard_max`, ten by default. osapi sets `go_shard_max` to four (below).
  Each shard is a job, and `go-unit-shard` runs it with the race detector. Thus
  a new package goes into a shard with no change to the workflow.
- A coverage job. `go-cover-merge` joins the profiles of the shards, and fails
  below the target. Each shard also checks its own profile against the target
  (`go-unit-shard`). With a target of 100 that gives the same answer, because
  the total is 100% only when each package is. gohai and osapi have no coverage
  job: each shard sends its own profile to Codecov, which joins them
  ([gohai#288](https://github.com/osapi-io/gohai/pull/288),
  osapi-io/osapi#1353). The other three repositories still have the coverage
  job.

`.github/actions/setup` in each repository has its own setup. In osapi it also
installs Node.js and Bun (input `js`), because some checks run Prettier through
Bun. CI does not bundle the UI. Only the job of the UI checks installs its
packages (input `ui`), and `go_quick_checks` lints and type-checks it with
`react-lint` and `react-typecheck` (`tsc -b`, no emit). No job needs a file in
`ui/dist`: the Go code builds with no built UI
([The embedded UI](components/osapi/ui.md)), and no Go test reads it
(osapi-io/osapi#2180). The unit shards also skip Node.js and Bun. A release
bundles the UI in the `before` hook of goreleaser. The bundle took most of the
87 seconds of setup in each shard (osapi-io/osapi#1353).

The five repositories have the same jobs so that they stay the same, not for
speed. Each job starts a runner, checks out the code and restores the caches
before it does work, about 30 to 45 seconds. A repository with a run of 1 or 2
minutes gets almost nothing from parallel jobs, and a repository with two
packages gets one shard. GitHub runs about 20 jobs at a time for a public
repository. A workflow with more jobs than that waits for a runner. Thus a quick
check goes in `go_quick_checks`, so that the shards have runners. The limit
counts each repository of the organization, and a push to a pull request cancels
the run of its earlier push (`concurrency`), so that a stale run holds no
runner.

osapi's Go workflow has no plan job, so that each job starts at once
(osapi-io/osapi#1353). Before, the plan waited for a runner and ran for about a
minute, and no check or shard started before about 150 seconds. A pull request
of osapi also starts few jobs, because each job waits for a runner and sets up
before it does work:

- `go.yml` names each check of `go_slow_checks`, and its generated job fails
  when the workflow and the list disagree. Two check jobs run the slow checks,
  in groups of about the same time.
- One `generated` job runs `just generate` and fails on any change, in place of
  five generation checks that each generated the tree again. Then it runs the
  quick checks.
- Each of four unit shards runs `go-unit-plan` and takes its own packages. A
  shard sends its own profile to Codecov, as in gohai, so no coverage job waits
  for the shards. `internal/dslcheck` (about 53 seconds, no statements to cover)
  runs in the job of the FIPS tests.
- `go-vet` runs the prebuilt golangci-lint of the version that `go.mod` pins,
  through golangci-lint-action. Through `go tool`, a cold runner compiled
  golangci-lint itself first. `just go-vet` still runs `go tool` on a laptop.
- Each Go job has a build cache of its own, and the modules have one cache,
  keyed on `go.sum`. A run on `main` saves each build cache with only the
  entries that its job used. A run on a different ref, such as a pull request,
  only restores, so that its caches do not evict those of `main`. Thus `go test`
  takes the result of each package that the change cannot reach from the cache.
  A push to `main` and a run by hand run each test again, so that each result in
  a cache is a result of `main`. One cache for all jobs grew to 6.8 GB, and each
  job took about 4.5 minutes to restore it.
- The checks that need no Go build, such as the commit messages, the markdown
  and the build of the site, are the steps of one job, `lint`. The labeler has a
  job of its own, because only it needs a token that can write to the pull
  request. Branch protection requires `lint` and `go-ok`.
- The integration suite runs each night and by hand. No pull request runs it.

The smallest part of a shard is one package. Thus the package with the most
tests, or the slowest tests, sets the minimum time of the slowest shard.

## Facts that span repositories

There are four. Each is true of a pair, or of the full set. Thus the page of one
repository is not the correct location.

**The dependency graph has one center and one end.** osapi is the only
repository with connections in the two directions. osapi-orchestrator has an
incoming Go connection and no outgoing connection. gohai will have one outgoing
connection, to osapi, as the next paragraph tells.

**The effect of a change does not follow the size of the repository.**
`osapi-justfiles` has no Go code, and it goes to nine repositories.
`nats-server` has few Go files, and it forces a logging decision on the largest
repository.

**Two repositories wrap the two ends of the same upstream library.** The
reconnection policy and the logging that a consumer needs are decided in the
two. osapi is the only consumer of either repository. It records how it sets
them in one location: [the message bus](components/osapi/transport.md).

Before, only this page had those facts. That was a correct finding in the
incorrect repository. A new contributor needed them and did not find them where
a contributor looks.

**gohai is the read layer of osapi.** gohai was written for osapi. What osapi
detects or reads on a host comes from gohai: the platform and its family first,
then memory, CPU, load, disk and the facts. osapi does not keep a copy of a
gohai table, and does not call `gopsutil` itself. When osapi needs a read that
gohai does not have, or an API of gohai does not fit, the change goes into gohai
first, and osapi then uses it.

gohai exports the family of a host (`pkg/gohai/family`), as Ohai names it, and
osapi's agent and behaviors use it: osapi no longer detects the family itself.
The collectors of gohai take their sources (a filesystem, a command runner, a
clock and the family) from the caller, and gohai does not use `gopsutil`
(osapi-io/gohai#292). Thus a behavior of osapi can call a collector with the
sources of `host.Host`, and its example runs on the fake host. osapi does not
use `gopsutil`: its facts, its host, disk, memory, load and process reads, and
the process metrics of its heartbeats come from gohai, on each Linux family
(osapi-io/osapi#960). The node-read behaviors call gohai's collectors with
`host.Host.Sources()`: the host's filesystem, its commands through `RunCmd`, its
clock, its platform as the family, and its resolver. The adapter is in osapi,
and gohai knows nothing of osapi (osapi-io/osapi#965).

## What is not here

How one repository works. Each repository has its own document, with a link
above.

`specs` and `.github`. They are the repositories of the organization, not
components. `specs` describes the components. `.github` has shared configuration
and has no justfile.

______________________________________________________________________

Written from the `go.mod` and justfile of each repository.
