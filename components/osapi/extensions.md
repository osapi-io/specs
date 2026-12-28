# Extensions

This page is a design. osapi-io/osapi#1064 tracks it. When a part is built, its
text moves to the page of its subject, and this page loses it.

An extension is Go code from outside osapi that a custom osapi binary compiles
in. It is one part with its own name. The part is a behavior, an endpoint group,
a reconciler or a [gohai extension](../gohai/README.md#extensions). A gohai
extension is a collector whose fact the agent keeps next to its built-in facts.
One gohai extension is one collector in the same way. A module can hold more
than one extension. Each part has what a built-in part has. That is a route, a
command, a permission, an API spec, a page in the docs and an SDK method. It is
also audit entries, spans, and a place in the UI.

A team that wants its behavior in osapi itself sends a pull request. The
behavior is then a built-in. An extension is for a behavior that stays with the
team.

[osapi xbuild](xbuild.md) compiles extensions in, and gives the build to the
hosts.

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

## The generators in xbuild

[osapi xbuild](xbuild.md) builds a binary with gohai extensions. For an osapi
extension, it also runs the generators of osapi into a copy of the extension. It
refuses an extension whose committed generated files are different. The author
runs the generators in the extension module
([What an author writes](#what-an-author-writes)).

## The public packages

The owner decided on 26 December 2026 that an extension imports only `pkg/sdk`,
and that the internal packages of osapi stay internal. The parts of an extension
and the built-in parts are written on [the extension kit](extension-kit.md),
`pkg/sdk/extension`, in the same way. The generated code calls the runtime of
the generated code
([The runtime of the generated code](extension-kit.md#the-runtime-of-the-generated-code)).
`osapi extension generate` runs the generators on an extension module
([The generators of an extension](extension-kit.md#the-generators-of-an-extension)).
The behaviors of osapi that others require, such as `managedfile`, are in the
kit. Thus an extension requires and calls one with its types
([The behaviors of the kit](extension-kit.md#the-behaviors-of-the-kit)).

## What an author writes

- A name `<vendor>.<name>`, as gohai does
  ([A name with a dot](extension-kit.md#a-name-with-a-dot)). Each name that a
  name makes keeps the vendor: the route, the command, the permission and the Go
  names. The area is one of the areas of osapi.
- A behavior, an endpoint group or a reconciler, on the kit, as a built-in is
  written. A behavior can require a behavior of a different extension
  ([A behavior that a behavior requires](extension-kit.md#a-behavior-that-a-behavior-requires)).
  A behavior requires and calls a behavior of the kit with its types
  ([The behaviors of the kit](extension-kit.md#the-behaviors-of-the-kit)).
  `Register` runs in `init`. Two registrations of one name stop the process at
  its start, with an error that names the two packages.
- The privileges of each method, as a built-in declares them. A missing
  declaration fails validation.
- The tests, with `extensiontest.Check(t, …)` and `extensiontest.Problems(…)`
  ([The test kit](extension-kit.md#the-test-kit)).

The extension module runs the generators of osapi with
`go tool osapi extension generate`, and commits what they write
([The generators of an extension](extension-kit.md#the-generators-of-an-extension)).
The generated code of a part is in `<package>/gen/`, the same layout as a
built-in. It is the endpoint group of a behavior, its spec, its routes, its
decoders, its commands, and the tests of the routes and the commands. A package
of the module imports each gen package and each reconciler, and
`osapi xbuild --with` names it. Its CI fails when the generated files are stale,
as the CI of osapi does for a built-in. Thus the author runs the generated tests
before a build.

## The commands

`osapi extension` has the verbs of the
[command line](../../ARCHITECTURE.md#the-command-line-of-gohai-and-osapi), as
`gohai extension` has them. `generate` is only in osapi, because a gohai
extension generates nothing. Each command takes `--json`.

| Command                                                                                          | Does                                                                                              |
| ------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------- |
| `osapi extension create --name <vendor>.<name> --kind behavior\|endpoint\|reconciler\|collector` | Writes a module: the definition, its tests, a `tool` directive that pins osapi, and a CI workflow |
| `osapi extension list`                                                                           | Each extension that the binary has: the gohai collectors and the osapi parts, each with its kind  |
| `osapi extension get --name <name>`                                                              | One extension: its kind, its module and version, `privileged`, and the fact of a collector        |
| `osapi extension spec get`                                                                       | The parts of an extension, its name, the steps, the checks, and what is not built                 |
| `osapi extension validate`                                                                       | Checks each extension in the binary with the rules of its kind                                    |
| `osapi extension generate`                                                                       | Runs the generators of osapi in the extension module                                              |
| `osapi client extension list`                                                                    | The extensions of the fleet, from the API ([Where an extension shows](#where-an-extension-shows)) |

`osapi extension` is one group for each kind. `list` gives the gohai collectors
and the osapi parts in one list, with the item of
[Where an extension shows](#where-an-extension-shows). A part of osapi of an
extension is a behavior, a group or a reconciler whose name has a dot. Its
module is the module of the package that registered it, from the build
information of the binary. `validate` checks each part with the rules of
`osapi dsl behavior|endpoint|reconciler validate`, and each collector with the
rules of `gohai extension validate`.

`get` gives `privileged`: whether the extension needs the privileges of root. A
behavior needs them when it reaches root, and a collector when a read needs
root. The word has this one meaning in gohai and in osapi.

`create` writes a module with one part, which `go test ./...` passes after
`go tool osapi extension generate`. The module requires the version of the osapi
that runs `create`. A development build has no version that `go get` can fetch,
so `create` takes `--osapi-path` or `--osapi-version`. For a collector,
`gohai extension create` writes the module, which pins gohai.
`just extension-generate-check` of osapi writes a module of each kind of osapi
with `create`, generates and tests it, and builds it with `osapi xbuild`.

`create` and `generate` write no audit entry, because they change no host and no
store of osapi. Each is a root span, `extension.create` or `extension.generate`,
with a span `extension.go` for each run of the go command.

`osapi version` lists the same items as `osapi extension list`
([The version of a build](xbuild.md#the-version-of-a-build)).

## What a part gets

| Part                             | How                                                                                                                                                                                                                          |
| -------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Route, command, permission, area | The generated code of the extension, registered in `init`                                                                                                                                                                    |
| API spec                         | The controller joins the fragment of each registered group at its start, so the served spec has the extension                                                                                                                |
| Docs                             | `osapi extension get` and `spec get`, and the generated pages of the module                                                                                                                                                  |
| SDK                              | A typed client in the extension module, generated on the transport of `pkg/sdk/client`                                                                                                                                       |
| UI                               | The catalog describes each behavior, endpoint group and collector. The UI shows a behavior as it shows a built-in, an endpoint group on one generic page from its spec, and the fact of a collector on the page of the agent |
| Audit and spans                  | From the DSL, as for a built-in                                                                                                                                                                                              |

## What an endpoint group uses

A built-in endpoint group gets its dependencies from the controller. An
extension group runs with the credentials of the controller. Thus it gets a
fixed public set, through public interfaces, and nothing more:

- the job client
- a KV bucket of its own
- the audit writer
- tracing

An extension group gets no connection to NATS and no access to the PKI.

## Where an extension shows

The owner decided on 26 December 2026 where an extension shows
(osapi-io/osapi#2343, osapi-io/osapi#2344). Each place uses one item type, the
item of `gohai extension list`. The kind is `collector` for a gohai extension,
and `behavior`, `endpoint` or `reconciler` for an osapi part:

```json
{
  "name": "acme.raid",
  "kind": "collector",
  "module": "github.com/acme/gohai-raid",
  "module_version": "v1.2.0"
}
```

`osapi extension list` gives these items for the binary. The agent in the API
and in the SDK, `osapi client agent get` and the UI give them for a host. The
agent has `extensions`, with each kind in one list, and `gohai_version`. The
gohai items and the version come from `_gohai` in the facts of gohai v1.33.0
(osapi-io/gohai#891). There is one list, because a second list for gohai has the
same items.

The controller also reports its extensions, because the endpoint groups and the
reconcilers run there. Its registry entry has them, `osapi client health status`
prints them, and its row of the dashboard shows them.

One endpoint of the API gives the extensions of the fleet. Each extension has
its kind, its source and each version that the fleet has. The source is the
vendor of its name and its module. Each version lists the hosts that have it.

The API also gives a flag on each agent whose set of extensions is different
from the set of the controller. The controller is the reference, because it
serves the catalog and sends the jobs of an extension. The flag lists each
difference with the set of the controller:

- an extension that the agent does not have
- an extension that only the agent has
- an extension at a different module version

Thus a person also sees a difference that a platform causes, such as an
extension that registers only on Linux under a controller on macOS. The API
calculates the versions and the flag. The UI and the CLI only show them, so the
two show the same data.

The UI shows the extensions in these places:

- Fleet > Extensions is a page next to Agents. It shows the response of the
  endpoint of the fleet. Each row links to its hosts, and to the parts of the
  extension in the catalog.
- The page of an agent shows the extensions of the host in one table, with a
  kind column. The gohai collectors and the osapi parts are in the same table.
- The list of agents shows the flag of an agent whose set is different from the
  set of the controller.
- The row of the controller on the dashboard shows its extensions.
- The Behaviors page, the Reconcilers page and the page of an extension endpoint
  group show a tag on each part of an extension. The tag has the vendor and the
  `module@version` of the extension, such as
  `acme github.com/acme/osapi-backup@v0.4.0`. A built-in has no tag.

The CLI shows the same API data in the same places. With `--json`, each command
gives the same items:

| Command                                                | What it shows of the extensions                                                                 |
| ------------------------------------------------------ | ----------------------------------------------------------------------------------------------- |
| `osapi client agent get`                               | A `Gohai version` line, and an Extensions table with a DIFFERS column for each difference       |
| `osapi client agent list`                              | An EXTENSIONS column: the count, and `differs` when the agent has the flag                      |
| `osapi client health status`                           | The extensions of the controller, on its row                                                    |
| `osapi client extension list`                          | Each extension: its name, its kind, its source as vendor and module, each version and its hosts |
| `osapi dsl behavior list`, `osapi dsl reconciler list` | A SOURCE column: `built-in`, or the vendor and the `module@version` of the extension            |

`osapi client agent get` shows the extensions of a host in this form:

```text
Gohai version:  v1.33.0

Extensions:
  NAME         KIND       MODULE                        MODULE VERSION  DIFFERS
  acme.raid    collector  github.com/acme/gohai-raid    v1.2.0
  acme.backup  behavior   github.com/acme/osapi-backup  v0.4.0          the controller has v0.5.0
  acme.tape    collector  github.com/acme/gohai-tape    v0.1.0          only on this agent
  acme.disk    behavior   github.com/acme/osapi-disk                    only on the controller
```

The page of the agent also shows the fact of a gohai extension, with its fields.
The catalog gives the fields from the fact type of the extension, as
`gohai extension get` does. The agent, the API, the SDK, the CLI, the references
and the templates have the fact ([Facts](providers.md#facts)).

## Put the build on the hosts

[Put the build on the hosts](xbuild.md#put-the-build-on-the-hosts) tells how a
build of xbuild gets to the hosts. Two checks of a fleet are not built:

- A build from a checkout has no release version. When such a binary runs
  `apply`, `apply` refuses each other platform of the hosts with no path.
- Each agent reports its `extensions` in its heartbeat
  ([Where an extension shows](#where-an-extension-shows)). The controller sends
  a job of an extension only to an agent that has it. For a target with no such
  agent, it refuses the job with an error that names the extension
  (osapi-io/osapi#2343).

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

A behavior of an extension is on the API, as a built-in is. The owner decided
this on 27 December 2026 (osapi-io/osapi#2343). `osapi xbuild --with` is the
choice to have the behavior, so a second choice in the config adds nothing. A
privileged step of the behavior still needs the list of the privileged behaviors
that the agent enables, as a built-in does.

`osapi extension validate` checks the rules of the osapi parts. A fact goes to
the facts bucket, the API and the UI with no redaction. Thus an extension must
not put a secret in its fact.

## Audit and spans

A behavior or an endpoint group of an extension writes the audit entries and
makes the spans of its DSL, as a built-in does.

## What a user learns without the source

The `osapi` and `osapi-operations` skills name `osapi extension` and each of its
verbs, with its `--json` use, and link the page of each. A skill never names a
file of osapi. The tests that fail when no skill names a command group cover
`osapi extension` too.

These parts are not built:

- osapi installs a `write-an-extension` skill, as gohai does, with the same
  outline (osapi-io/osapi#2345).
- The skills name `osapi client extension list`, with its `--json` use.

gohai `docs/extensions.md` says that osapi does not use extensions yet. After
the osapi release that has the guide, gohai replaces that paragraph with a short
link to the guide. The `pkg/gohai/xbuild` change does not change it, because
gohai releases that change first, before the guide exists.

## Later parts

- A vault type from an extension (osapi-io/osapi#1250).
- `osapi dsl behavior verify` for an extension behavior (osapi-io/osapi#2253 has
  it for the built-ins).

## The order of the build

1. The public packages, with the test kit (osapi-io/osapi#1319).
2. The checks of a fleet, and the
   [fixed public set](#what-an-endpoint-group-uses) of an endpoint group
   (osapi-io/osapi#2343). The checks are the extensions of each agent and of the
   controller, the endpoint of the fleet, and the jobs of an extension. The
   agent needs gohai v1.33.0, which has `_gohai` (osapi-io/gohai#891).
3. The generic UI page of an endpoint group, the fields of a fact, Fleet >
   Extensions and the other places where an extension shows
   (osapi-io/osapi#2344).
4. The `write-an-extension` skill and the tests of the skills
   (osapi-io/osapi#2345).

## Where gohai and osapi differ

gohai keeps the rules of
[The command line of gohai and osapi](../../ARCHITECTURE.md#the-command-line-of-gohai-and-osapi)
(osapi-io/gohai#874). osapi keeps them (osapi-io/osapi#2342), with one
difference:

- The row Skills comes with the order of the build: the `write-an-extension`
  skill comes with osapi-io/osapi#2345.
