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
  and `Problems(…)` returns them. The built-in test kit has the same names.

The extension module runs the generators of osapi with
`go tool osapi extension generate`, and commits what they write. Its CI fails
when the generated files are stale, as the CI of osapi does for a built-in. Thus
the author runs the generated tests before a build.

## The commands

`osapi extension` has the verbs of the
[command line](../../ARCHITECTURE.md#the-command-line-of-gohai-and-osapi), as
`gohai extension` has them. `generate` is only in osapi, because a gohai
extension generates nothing. Each command takes `--json`.

| Command                                                                              | Does                                                                                              |
| ------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------- |
| `osapi extension create --name <vendor>.<name> --kind behavior\|endpoint\|collector` | Writes a module: the definition, its tests, a `tool` directive that pins osapi, and a CI workflow |
| `osapi extension list`                                                               | Each extension that the binary has: the osapi parts and the gohai collectors, each with its kind  |
| `osapi extension get --name <name>`                                                  | One extension: its kind, its module and version, its privileges                                   |
| `osapi extension spec get`                                                           | The rules of an extension, from one declaration                                                   |
| `osapi extension validate`                                                           | Checks each extension in the binary against those rules                                           |
| `osapi extension generate`                                                           | Runs the generators of osapi in the extension module                                              |

`osapi agent extension` shows and checks the gohai extensions of the binary
([The command line](cli.md)).

`osapi version` names each osapi extension, as it names each gohai extension
([The version of a build](xbuild.md#the-version-of-a-build)).

## What a part gets

| Part                             | How                                                                                                                                                                                                                                                                          |
| -------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Route, command, permission, area | The generated code of the extension, registered in `init`                                                                                                                                                                                                                    |
| API spec                         | The controller joins the fragment of each registered group at its start, so the served spec has the extension                                                                                                                                                                |
| Docs                             | `osapi extension get` and `spec get`, and the generated pages of the module                                                                                                                                                                                                  |
| SDK                              | A typed client in the extension module, generated on the transport of `pkg/sdk/client`                                                                                                                                                                                       |
| UI                               | The catalog describes each behavior, endpoint group and collector. The UI shows a behavior as it shows a built-in, an endpoint group on one generic page from its spec, and the fact of a collector on the page of the agent                                                 |
| Audit and spans                  | From the DSL, as for a built-in                                                                                                                                                                                                                                              |
| SELinux and AppArmor policy      | `osapi install` makes the policy from each behavior and each collector in the binary, the gohai extensions too ([Least privilege](least-privilege.md)). The reads that a gohai extension declares for a real host come with the first gohai release after osapi-io/gohai#876 |

## What an endpoint group uses

A built-in endpoint group gets its dependencies from the controller. An
extension group runs with the credentials of the controller. Thus it gets a
fixed public set, through public interfaces, and nothing more:

- the job client
- a KV bucket of its own
- the audit writer
- tracing

An extension group gets no connection to NATS and no access to the PKI.

## The fact on the page of the agent

The UI shows the fact of a gohai extension on the page of the agent, with its
fields (osapi-io/osapi#2344). The catalog gives the fields from the fact type of
the extension, as `gohai extension get` does. The agent, the API, the SDK, the
CLI, the references and the templates have the fact
([Facts](providers.md#facts)).

## Put the build on the hosts

[Put the build on the hosts](xbuild.md#put-the-build-on-the-hosts) tells how a
build of xbuild gets to the hosts. Two checks of a fleet are not built:

- A build from a checkout has no release version. When such a binary runs
  `apply`, `apply` refuses each other platform of the hosts with no path.
- Each agent reports its extensions in its heartbeat. The controller sends a job
  of an extension only to an agent that has it. For a target with no such agent,
  it refuses the job with an error that names the extension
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

`osapi extension validate` checks the rules of the osapi parts. A fact goes to
the facts bucket, the API and the UI with no redaction. Thus an extension must
not put a secret in its fact.

## Audit and spans

A behavior or an endpoint group of an extension writes the audit entries and
makes the spans of its DSL, as a built-in does.

## What a user learns without the source

These parts are not built:

- osapi installs a `write-an-extension` skill, as gohai does, with the same
  outline (osapi-io/osapi#2345).
- The `osapi` skill names `osapi extension list --json`. A skill never names a
  file of osapi. The tests that fail when no skill names a command group cover
  `osapi extension` too.

gohai `docs/extensions.md` says that osapi does not use extensions yet. After
the osapi release that has the guide, gohai replaces that paragraph with a short
link to the guide. The `pkg/gohai/xbuild` change does not change it, because
gohai releases that change first, before the guide exists.

## Later parts

- A vault type from an extension (osapi-io/osapi#1250).
- `osapi dsl behavior verify` for an extension behavior (osapi-io/osapi#2253 has
  it for the built-ins).

## The order of the build

1. The policy of the reads that a gohai extension declares for a real host
   (osapi-io/osapi#1930), with the gohai release that has osapi-io/gohai#876.
2. The public packages, with the test kit (osapi-io/osapi#1319).
3. `osapi extension`, the behaviors and endpoint groups of an extension, and the
   checks of a fleet (osapi-io/osapi#2343).
4. The generic UI page of an endpoint group, and the fields of a fact
   (osapi-io/osapi#2344).
5. The `write-an-extension` skill and the tests of the skills
   (osapi-io/osapi#2345).

## Where gohai and osapi differ

gohai keeps the rules of
[The command line of gohai and osapi](../../ARCHITECTURE.md#the-command-line-of-gohai-and-osapi)
(osapi-io/gohai#874). osapi keeps them (osapi-io/osapi#2342), with one
difference:

- The rows Extensions and Skills come with the order of the build. The
  `extension` group comes with osapi-io/osapi#2343, and the `write-an-extension`
  skill with osapi-io/osapi#2345.

## Not decided

- How the dot of `<vendor>.<name>` maps in a route, a permission and a Go name.
  The builder selects one map for all of them.
- Whether an extension behavior is on the API by default, or only when the
  config turns it on.
- One meaning of the word `Privileged`: gohai uses it for a read that needs
  root, and osapi for a step that runs as root.
