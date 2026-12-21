# Extensions

An extension is Go code from outside osapi that a custom osapi binary compiles
in. The first kind is a [gohai extension](../gohai/README.md#extensions), a
collector whose fact the agent keeps next to its built-in facts. Go cannot load
code into a binary that runs. Thus the owner decided on 20 December 2026 that
osapi compiles extensions in, as `gohai xbuild` and `xcaddy` do. The extensions
of behaviors and endpoints (osapi-io/osapi#1064) will use the same
`osapi xbuild` later, and this page does not design them.

## osapi xbuild

```bash
osapi xbuild --with github.com/acme/gohai-raid@v1.2.0 -o ./osapi
GOOS=linux GOARCH=arm64 osapi xbuild --with github.com/acme/gohai-raid=../gohai-raid \
  -o ./dist/osapi-linux-arm64
```

`--with` has the forms of `gohai xbuild`: `<package>` and `<package>@<version>`
from the module proxy, or `<package>=<dir>` from a directory that is not
published. For a private module, set `GOPRIVATE`, such as
`GOPRIVATE=github.com/acme/*`. The go command then gets the module from git,
with the credentials of git, and not through the proxy or the checksum database.

xbuild writes a `main.go` that runs the `main` of osapi, and an `extensions.go`
that blank-imports each package, whose `init` calls `gohai.Register`. It writes
a `go.mod` for the module `osapi.invalid/xbuild`. Then it runs `go mod tidy` and
`go build` with the `go` command on `PATH`. The runner that osapi gives the
builder sets `CGO_ENABLED=0`, as for a release, because the builder of gohai
sets no environment. `GOOS`, `GOARCH` and `GOFIPS140` of the environment select
the platform and the FIPS build. The output is one binary on this computer.
`--dir` keeps the source of a build that failed.

The binary builds from the version of the osapi that runs xbuild. Its gohai is
the newest that osapi or an extension requires. The command refuses with no
`--with` and with no `go` command. It also refuses on a development build of
osapi, whose version `go get` cannot fetch, and says to give
`--with github.com/osapi-io/osapi=<dir>` for a checkout.

The module of osapi does not have the build of the UI, because `ui/dist/` is not
in git. Thus the controller of a build from the proxy shows the page that says
that it has no UI. For the host of the controller, run `just react-build` in a
checkout, and give it as `--with github.com/osapi-io/osapi=<dir>`. The command
prints the path, the SHA-256, each `--with`, and whether the binary has the UI.
`--json` prints the same as an object.

### The builder is gohai's

The builder is the public package `pkg/gohai/xbuild` of gohai. Its options
include the module of the program and its `main.go`. osapi uses it from a
release of gohai. The author of an extension tests it with `gohai xbuild`, then
gives the same `--with` to `osapi xbuild`. One builder gives the two commands
the same forms, the same refusals and the same rule for a `replace`. A copy in
osapi would become different. The cost is a public package of gohai that builds
binaries and reads no fact.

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

The fact is plain JSON under its name. osapi does not know its type, so no
client has a typed screen for it. The text of the CLI and the UI do not show it.
These clients show it as JSON:

| Client    | What it shows                                                                                                       |
| --------- | ------------------------------------------------------------------------------------------------------------------- |
| API       | `facts` of `GET /api/agent/{hostname}`, an object with each name                                                    |
| SDK       | `Facts map[string]any` of `AgentService.Get`. A caller that has the type of the fact decodes the value into it.     |
| CLI       | `facts` in `osapi client agent get --json`                                                                          |
| Reference | `@fact.custom.acme.raid` gives the fact as compact JSON. A template reads `index .Facts.facts "acme.raid" "disks"`. |

`osapi agent extension` mounts the commands of gohai from
`cmd.NewExtensionCommand`, as `osapi agent collector` does: `list`, `get`,
`spec get`, `validate` and `init`. They show and check the extensions of the
binary that runs them.

## Put the build on the hosts

`binaries` of the cluster file names the build for each platform of the hosts:

```yaml
binaries: { linux/amd64: ./dist/osapi-linux-amd64, linux/arm64: ./dist/osapi-linux-arm64 }
```

[`osapi cluster apply`](reconcilers.md#osapi-cluster-apply) copies the path of
each platform to its hosts, also for the platform of this computer. It uploads
the binary for the upgrades of the reconciler. For a platform with no path,
`apply` uses the binary that runs it on the platform of this computer. On each
other platform, it uses the release of its version, which has no extension.
`apply` checks no attestation of a path, and only the release workflow signs a
binary
([The check of osapi cluster apply](install.md#the-check-of-osapi-cluster-apply)).
Thus the row of a custom build says `not a verified release`.

Three checks change for a custom build:

- It reports the version of the osapi module in its build info, as
  `gohai xbuild` finds its own gohai version. Without this, it reports `devel`,
  which is no release.
- A build from a directory has no release version. Its build info gives `v0.0.0`
  and a `Replace` for the osapi module, so it reports `devel`. When the binary
  that runs `apply` has no release version, `apply` refuses a platform of the
  hosts with no path. Its error names `binaries`.
- The rule `install_object` refuses an object whose main package is not osapi
  ([The binary of an upgrade](install.md#the-binary-of-an-upgrade)). It also
  accepts the main package `osapi.invalid/xbuild`, when the build info has the
  module `github.com/osapi-io/osapi`.

## The trust

The code of an extension runs in the agent process, as the user `osapi`. It has
the NATS credentials and the capabilities of the agent, so it can read and send
what the agent can. The root broker does not run it. The trust is that of each
Go dependency. The person who builds the binary selects it, and `go.sum` and the
checksum database find a changed public module. For a module of `GOPRIVATE`, the
trust is in the git server.

xbuild does not check the rules of gohai, such as a read only through `src`. The
test of the extension checks them with `extensiontest.Check`, and
`osapi agent extension validate` checks them in the build. A fact goes to the
facts bucket, the API and the UI with no redaction. Thus an extension must not
put a secret in its fact.

## Audit and spans

`osapi xbuild` changes no host and no store of osapi, so it writes no audit
entry. It makes a span `xbuild.build` with each `--with`. A child span
`xbuild.go` has each run of the go command, with its subcommand. osapi gives the
builder a runner that makes them.

The fact of an extension is part of each run of `agent-facts`: its span
`reconciler.reconcile`, and the `kv.put` of the facts. A failed extension, or a
fact over 64 KiB, is an event on that span, with its name and its error. The
agent writes no audit entry, because an agent host keeps no audit log. The copy
and the upload of the build have the entries and the spans of
`osapi cluster apply`.

## What a user learns without the source

The guide `operate/add-a-gohai-extension.md` of the docs site is "Add a gohai
extension to osapi". It tells only the osapi part: `osapi xbuild`,
`osapi agent extension validate`, `binaries` with `osapi cluster apply`, and
`osapi client agent get --json`. For the extension, it links three parts of
gohai `docs/extensions.md`, and does not repeat what they teach:

- [the page](https://github.com/osapi-io/gohai/blob/main/docs/extensions.md),
  which writes and tests an extension
- [Start an extension](https://github.com/osapi-io/gohai/blob/main/docs/extensions.md#start-an-extension),
  for `gohai extension init`
- [Build a gohai binary with it](https://github.com/osapi-io/gohai/blob/main/docs/extensions.md#build-a-gohai-binary-with-it),
  for `gohai xbuild`

The page `features/node/system-facts.md` links it. The `osapi-operations` skill
names `osapi xbuild` and `osapi agent extension` in `references/components.md`,
with their `--json` use.

gohai `docs/extensions.md` says that osapi does not use extensions yet. After
the osapi release that has the guide, gohai replaces that paragraph with a short
link to the guide. The `pkg/gohai/xbuild` change does not change it, because
gohai releases that change first, before the guide exists.
