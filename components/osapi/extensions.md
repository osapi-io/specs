# Extensions

This page is a design. osapi-io/osapi#1064 tracks it. When a part is built, its
text moves to the page of its subject, and this page loses it.

An extension is Go code from outside osapi that a custom osapi binary compiles
in. It is one part with its own name. The part is a behavior, an endpoint group
or a [gohai extension](../gohai/README.md#extensions). A gohai extension is a
collector whose fact the agent keeps next to its built-in facts. One gohai
extension is one collector in the same way. A module can hold more than one
extension. Each part has what a built-in part has. That is a route, a command, a
permission, an API spec, a page in the docs and an SDK method. It is also audit
entries, spans, and a place in the UI.

A team that wants its behavior in osapi itself sends a pull request. The
behavior is then a built-in. An extension is for a behavior that stays with the
team.

Go cannot load code into a binary that runs. Go's `plugin` package needs the
same toolchain and dependency versions as the host binary. Thus osapi compiles
extensions in, as `gohai xbuild` and `xcaddy` do. The owner decided this on 11
and 20 December 2026. Go modules are the registry, and `go.sum` and the checksum
database are the trust.

## How gohai does it

osapi does the same things as gohai, in the same way:

- An extension is a plain Go module. It calls `collector.New[T]` and
  `gohai.Register` in `init`. Its name is `<vendor>.<name>`, with one dot. A
  built-in name has no dot, so the two cannot clash.
- `gohai xbuild --with <module>` writes a `main` package that imports each
  extension, and builds it.
- `gohai extension list|get|spec get|validate --json` reads the extensions that
  the binary has. A skill reads them there, not from the source.
- An extension module pins gohai with a `tool` directive, and runs
  `go tool gohai`. Its CI runs `go tool gohai skill install --check`.

[The command line of gohai and osapi](../../ARCHITECTURE.md#the-command-line-of-gohai-and-osapi)
has the rules that the two binaries keep.

## osapi xbuild

```bash
osapi xbuild --with github.com/acme/gohai-raid@v1.2.0 -o ./osapi
GOOS=linux GOARCH=arm64 osapi xbuild --with github.com/acme/gohai-raid=../gohai-raid \
  -o ./dist/osapi-linux-arm64
```

`--with` takes an osapi extension and a gohai extension in the same way. It has
the forms of `gohai xbuild`: `<package>` and `<package>@<version>` from the
module proxy, or `<package>=<dir>` from a directory that is not published. For a
private module, set `GOPRIVATE`, such as `GOPRIVATE=github.com/acme/*`. The go
command then gets the module from git, with the credentials of git, and not
through the proxy or the checksum database.

xbuild writes a `main.go` that runs the `main` of osapi, and an `extensions.go`
that blank-imports each package, whose `init` registers its part. It writes a
`go.mod` for the module `osapi.invalid/xbuild`. Then it runs `go mod tidy` and
`go build` with the `go` command on `PATH`. The runner that osapi gives the
builder sets the flags of a release: `CGO_ENABLED=0`, `GOFIPS140` and the
version. `GOOS` and `GOARCH` of the environment select the platform. `--dir`
keeps the source of a build that failed.

The binary builds from the version of the osapi that runs xbuild. Its gohai is
the newest that osapi or an extension requires. The command refuses with no
`--with` and with no `go` command. It also refuses on a development build of
osapi, whose version `go get` cannot fetch, and says to give
`--with github.com/osapi-io/osapi=<dir>` for a checkout.

xbuild runs the generators of osapi on each osapi extension into a copy, and
refuses an extension whose committed generated files are different. The author
runs the generators in the extension module
([What an author writes](#what-an-author-writes)).

The module of osapi does not have the build of the UI, because `ui/dist/` is not
in git. Thus each release of osapi publishes the built UI as an asset, in its
checksum file. Then xbuild downloads the asset of its own version, checks it
against that file, and embeds it. A build from a checkout,
`--with github.com/osapi-io/osapi=<dir>`, has no asset. It embeds the `ui/dist`
of the checkout: run `just react-build` there first. With no `ui/dist`, the
binary has no UI, and the command says so. The command prints the path, the
SHA-256, each `--with`, and whether the binary has the UI. `--json` prints the
same as an object.

### The builder is gohai's

The builder is the public package `pkg/gohai/xbuild` of gohai. Its options
include the module of the program and its `main.go`. osapi uses it from a
release of gohai. The author of a gohai extension tests it with `gohai xbuild`,
then gives the same `--with` to `osapi xbuild`. One builder gives the two
commands the same forms, the same refusals and the same rule for a `replace`. A
copy in osapi would become different. The cost is a public package of gohai that
builds binaries and reads no fact.

## The public packages

Go refuses an import of `internal/` from a different module. An osapi extension
imports the DSL, and its generated code imports what the generated code of a
built-in imports. Thus each of these packages moves from `internal/` to `pkg/`,
whole, with no wrapper (osapi-io/osapi#1319):

- the behavior DSL, the chain DSL and the endpoint DSL
- the host API of a provider, and the test kits with the fake host
- the packages that generated code imports: the dispatch, the route server, the
  command and reference packages of the CLI, and the job types
- areas, the validation rules, patterns, `secret.Value` and the vault interface
- the rescue, the privileged calls, `atomicfile` and `initsys`
- the settings, the DSL and guide registries, and the permission declarations
- the built-in behaviors, so that an extension behavior can require one, such as
  `managedfile`, with the typed `Requires` and `Call` of a built-in chain

A package that no extension and no generated code imports stays in `internal/`.
The packages keep their names, as the package rules of the
[constitution](../../CONSTITUTION.md#a-go-package-is-one-thing) say.

The public packages are not stable until the initial version of osapi is
complete. Each release of osapi can break an extension until then. After that,
the extension packages are the first part that the rule of backward
compatibility covers. The owner decided this on 25 December 2026.

## What an author writes

- A name `<vendor>.<name>`, as gohai does. Each name that a name makes keeps the
  vendor: the route, the command, the permission, the area and the Go names.
- A behavior or an endpoint group, with the same DSL as a built-in. A behavior
  can be a chain of built-in behaviors. `Register` runs in `init`. Two
  registrations of one name stop the process at its start, with an error that
  names the two packages. A built-in has the same check.
- The privileges of each method, as a built-in declares them. A missing
  declaration fails validation.
- The tests, with the test kit: `Check(t, …)` fails the test with each problem,
  and `Problems(…)` returns them. The built-in test kit gets the same names.

The extension module runs the generators of osapi with
`go tool osapi extension generate`, and commits what they write. Its CI fails
when the generated files are stale, as the CI of osapi does for a built-in. Thus
the author runs the generated tests before a build.

## The commands

`osapi extension` has the verbs of the
[command line](../../ARCHITECTURE.md#the-command-line-of-gohai-and-osapi), as
`gohai extension` has them after step 1 of
[The order of the build](#the-order-of-the-build). `generate` is only in osapi,
because a gohai extension generates nothing. Each command takes `--json`.

| Command                                                                              | Does                                                                                              |
| ------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------- |
| `osapi extension create --name <vendor>.<name> --kind behavior\|endpoint\|collector` | Writes a module: the definition, its tests, a `tool` directive that pins osapi, and a CI workflow |
| `osapi extension list`                                                               | Each extension that the binary has: the osapi parts and the gohai collectors, each with its kind  |
| `osapi extension get --name <name>`                                                  | One extension: its kind, its module and version, its privileges                                   |
| `osapi extension spec get`                                                           | The rules of an extension, from one declaration                                                   |
| `osapi extension validate`                                                           | Checks each extension in the binary against those rules                                           |
| `osapi extension generate`                                                           | Runs the generators of osapi in the extension module                                              |
| `osapi xbuild --with <module>`                                                       | Builds an osapi binary with each module                                                           |

`osapi agent extension` mounts the commands of gohai from
`cmd.NewExtensionCommand`, as `osapi agent collector` does: `list`, `get`,
`spec get`, `validate` and `create`. They show and check the gohai extensions of
the binary that runs them, and read the persistent `--json` of osapi.

`osapi version` names each extension, its kind, its module and its version, in
the table and in `extensions` of `--json`. `gohai version` does the same after
step 1.

## What a part gets

| Part                             | How                                                                                                                                                                                                                          |
| -------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Route, command, permission, area | The generated code of the extension, registered in `init`                                                                                                                                                                    |
| API spec                         | The controller joins the fragment of each registered group at its start, so the served spec has the extension                                                                                                                |
| Docs                             | `osapi extension get` and `spec get`, and the generated pages of the module                                                                                                                                                  |
| SDK                              | A typed client in the extension module, generated on the transport of `pkg/sdk/client`                                                                                                                                       |
| UI                               | The catalog describes each behavior, endpoint group and collector. The UI shows a behavior as it shows a built-in, an endpoint group on one generic page from its spec, and the fact of a collector on the page of the agent |
| Audit and spans                  | From the DSL, as for a built-in                                                                                                                                                                                              |
| SELinux and AppArmor policy      | `osapi install` makes the policy from each behavior and each collector in the binary. Its list of collectors takes the gohai extensions too: today it has only the built-ins of gohai                                        |

## What an endpoint group uses

A built-in endpoint group gets its dependencies from the controller. An
extension group runs with the credentials of the controller. Thus it gets a
fixed public set, through public interfaces, and nothing more:

- the job client
- a KV bucket of its own
- the audit writer
- tracing

An extension group gets no connection to NATS and no access to the PKI.

## The fact in the agent

The agent collects each extension that `gohai.Extensions` gives, with the
built-in `factCollectors` (`internal/agent/facts.go`). It names each one in
`gohai.WithCollectors`, also one with `collector.OptIn()`, because the build
selected it. `factsFromGohai` decodes `Facts.JSON()`, which has the fact of each
extension under its name. It puts the value of each `Name()` of an extension in
`facts` of `job.FactsRegistration`. It does not use `Facts.Fact`, because that
takes a `collector.Key`, and the `collector.Extension` that `gohai.Extensions`
gives has only its name:

```json
{ "architecture": "x86_64", "facts": { "acme.raid": { "disks": 2 } } }
```

`facts` already goes through the facts bucket to `AgentInfo`, the API and the
SDK. Two parts change: the agent fills `facts`, and `@fact.custom.<name>` gives
a value that is not a string as compact JSON. Today `lookupFact` gives
`fmt.Sprintf("%v", val)`, such as `map[disks:2]`.

A failed built-in collector keeps the last facts. A failed extension does not
stop the built-in facts. Its name is not in `facts`, and the agent logs a
warning with the name and the error. The agent also leaves out a fact over 64
KiB, with the same warning. `writeFacts` puts all the facts of a host in one
entry of the facts bucket. A large fact would take that entry over the NATS
payload limit of 1 MiB. Then each write would fail, and the facts of the host
would go away after the TTL of 5m. `gohai.New` refuses an extension that breaks
a rule of registration, such as two extensions with one name. The agent stops
its start with that error. The agent runs gohai as the user `osapi`
([Least privilege](least-privilege.md)). Thus an extension with
`collector.Privileged` gives the fact of a run that is not root.

## What each client shows

The fact is JSON under its name. The catalog gives the fields of each gohai
extension, from its fact type, as `gohai extension get` does. The clients show
it in these places:

| Client    | What it shows                                                                                                       |
| --------- | ------------------------------------------------------------------------------------------------------------------- |
| API       | `facts` of `GET /api/agent/{hostname}`, an object with each name                                                    |
| SDK       | `Facts map[string]any` of `AgentService.Get`. A caller that has the type of the fact decodes the value into it.     |
| CLI       | `facts` in `osapi client agent get --json`                                                                          |
| UI        | The page of the agent, with the fields that the catalog gives                                                       |
| Reference | `@fact.custom.acme.raid` gives the fact as compact JSON. A template reads `index .Facts.facts "acme.raid" "disks"`. |

## Put the build on the hosts

Each host of a fleet runs the same extended binary. `osapi xbuild` builds the
binary for each platform of the fleet. `binaries` of the cluster file names the
build for each platform of the hosts:

```yaml
binaries: { linux/amd64: ./dist/osapi-linux-amd64, linux/arm64: ./dist/osapi-linux-arm64 }
```

[`osapi cluster apply`](reconcilers.md#osapi-cluster-apply) copies the path of
each platform to its hosts, also for the platform of this computer. It uploads
the binary for the upgrades of the reconciler. For a platform with no path,
`apply` uses the binary that runs it on the platform of this computer. When that
binary has extensions, `apply` refuses each other platform with no path, and
does not download a release. Its error names `binaries`. `apply` checks no
attestation of a path, and only the release workflow signs a binary
([The check of osapi cluster apply](install.md#the-check-of-osapi-cluster-apply)).
Thus the row of a custom build says `not a verified release`.

Four checks change for a custom build:

- It reports the version of the osapi module in its build info, as
  `gohai xbuild` finds its own gohai version. It also reports the extensions of
  `osapi version`. Without this, it reports `devel`, which is no release.
- A build from a directory has no release version. Its build info gives `v0.0.0`
  and a `Replace` for the osapi module, so it reports `devel`. When the binary
  that runs `apply` has no release version, `apply` refuses each other platform
  of the hosts with no path.
- The rule `install_object` refuses an object whose main package is not osapi
  ([The binary of an upgrade](install.md#the-binary-of-an-upgrade)). It also
  accepts the main package `osapi.invalid/xbuild`, when the build info has the
  module `github.com/osapi-io/osapi`.
- Each agent reports its extensions in its heartbeat. The controller sends a job
  of an extension only to an agent that has it. For a target with no such agent,
  it refuses the job with an error that names the extension.

## The trust

The code of an extension runs in the process that has it, as the user of that
process. A behavior or a gohai extension runs in the agent, as the user `osapi`.
It has the NATS credentials and the capabilities of the agent, so it can read
and send what the agent can. The root broker runs only the privileged calls that
the behavior declares. An endpoint group runs in the controller, with the set of
[What an endpoint group uses](#what-an-endpoint-group-uses). The trust is that
of each Go dependency. The person who builds the binary selects it, and `go.sum`
and the checksum database find a changed public module. For a module of
`GOPRIVATE`, the trust is in the git server.

xbuild does not check the rules of gohai, such as a read only through `src`. The
test of the extension checks them with `extensiontest.Check`, and
`osapi agent extension validate` checks them in the build.
`osapi extension validate` checks the rules of the osapi parts. A fact goes to
the facts bucket, the API and the UI with no redaction. Thus an extension must
not put a secret in its fact.

## Audit and spans

`osapi xbuild` changes no host and no store of osapi, so it writes no audit
entry. It makes a span `xbuild.build` with each `--with`. A child span
`xbuild.go` has each run of the go command, with its subcommand. osapi gives the
builder a runner that makes them.

A behavior or an endpoint group of an extension writes the audit entries and
makes the spans of its DSL, as a built-in does. The fact of an extension is part
of each run of `agent-facts`: its span `reconciler.reconcile`, and the `kv.put`
of the facts. A failed extension, or a fact over 64 KiB, is an event on that
span, with its name and its error. The agent writes no audit entry, because an
agent host keeps no audit log. The copy and the upload of the build have the
entries and the spans of `osapi cluster apply`.

## What a user learns without the source

osapi installs a `write-an-extension` skill, as gohai does, with the same
outline. The `osapi` skill names `osapi extension list --json`,
`osapi agent extension list --json` and `osapi xbuild`. A skill never names a
file of osapi. The tests that fail when no skill names a command group cover
`osapi extension` too.

The guide `operate/add-a-gohai-extension.md` of the docs site is "Add a gohai
extension to osapi". It tells only the osapi part: `osapi xbuild`,
`osapi agent extension validate`, `binaries` with `osapi cluster apply`, and
`osapi client agent get --json`. For the extension, it links three parts of
gohai `docs/extensions.md`, and does not repeat what they teach:

- [the page](https://github.com/osapi-io/gohai/blob/main/docs/extensions.md),
  which writes and tests an extension
- [Start an extension](https://github.com/osapi-io/gohai/blob/main/docs/extensions.md#start-an-extension),
  for `gohai extension create`
- [Build a gohai binary with it](https://github.com/osapi-io/gohai/blob/main/docs/extensions.md#build-a-gohai-binary-with-it),
  for `gohai xbuild`

The page `features/node/system-facts.md` links it. The `osapi-operations` skill
names `osapi xbuild` and `osapi agent extension` in `references/components.md`,
with their `--json` use.

gohai `docs/extensions.md` says that osapi does not use extensions yet. After
the osapi release that has the guide, gohai replaces that paragraph with a short
link to the guide. The `pkg/gohai/xbuild` change does not change it, because
gohai releases that change first, before the guide exists.

## Later parts

- A vault type from an extension (osapi-io/osapi#1250).
- `osapi dsl behavior verify` for an extension behavior (osapi-io/osapi#2253 has
  it for the built-ins).

## The order of the build

1. The rules of
   [The command line of gohai and osapi](../../ARCHITECTURE.md#the-command-line-of-gohai-and-osapi),
   in gohai (osapi-io/gohai#874) and in osapi (osapi-io/osapi#2342).
   [Where gohai and osapi differ](#where-gohai-and-osapi-differ) lists the work.
2. gohai v1.28.0 in osapi, the facts of gohai extensions in the agent, the
   policy of their reads, and `osapi xbuild` with the UI asset
   (osapi-io/osapi#1930).
3. The public packages, with the test kit names (osapi-io/osapi#1319).
4. `osapi extension`, the behaviors and endpoint groups of an extension, and the
   checks of a fleet (osapi-io/osapi#2343).
5. The generic UI page of an endpoint group, and the fields of a fact
   (osapi-io/osapi#2344).
6. The `write-an-extension` skill and the tests of the skills
   (osapi-io/osapi#2345).

## Where gohai and osapi differ

A read-only audit of gohai at 2edef5fb and osapi at dfe38f29a0 found these
differences from the rules. gohai changes:

- Each command has its own `--json`. Thus in `osapi agent collector`, `-j` fails
  and an error is not JSON.
- A list is a bare array, `spec get` an array of sections, and `validate` an
  array of problems. The reader of the list of collectors in osapi changes in
  the same work.
- Each error exits 1, with no JSON error and no `help --json`. A required flag
  is checked by hand.
- `--with`, `--tool`, `--schema` and `--extension-schemas` take one value for
  each flag.
- `version` prints only JSON, with camelCase keys and no extensions.
- `extension init <vendor>.<name>` takes a position. Its pages are written by
  hand, and no test fails when a skill names no command group.
- No spec ends with a section of what is not built. The root, the two `spec`
  groups, `version`, and each `list` and `spec get` have no Long help. `collect`
  and `validate` put their examples in their Long help.

osapi changes:

- `skill install` has no `--check`. It writes its section in `CLAUDE.md` for
  claude and in `AGENTS.md` for codex, and `AGENTS.md` has no Skills table.
- The test kit has `Run(t, …)` to fail a test and `Check(…)` to return the
  problems, the opposite of gohai.
- A second registration of a name replaces the first, with no error at the
  start.
- `--out` and `--root` name directories.
- `version` names no extension.
- Only the specs of the behavior DSL and the endpoint DSL end with a section of
  what is not built. The specs of commands, reconcilers, chains and the SDK do
  not.

## Not decided

- How the dot of `<vendor>.<name>` maps in a route, a permission and a Go name.
  The builder selects one map for all of them.
- Whether an extension behavior is on the API by default, or only when the
  config turns it on.
- One meaning of the word `Privileged`: gohai uses it for a read that needs
  root, and osapi for a step that runs as root.
