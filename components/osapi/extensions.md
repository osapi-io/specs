# Extensions

This page is a design. osapi-io/osapi#1064 tracks it. When a part is built, its
text moves to the page of its subject, and this page loses it.

An extension is Go code from outside osapi that a custom osapi binary compiles
in. It is one part with its own name. The part is a behavior, an endpoint group,
a reconciler, a sink type of the audit log or a vault type. It can also be a
migration of a release or a [gohai extension](../gohai/README.md#extensions).
The decisions are in [ADR 0035](../../adr/0035-extension-parts.md),
[ADR 0057](../../adr/0057-audit-sinks.md) and
[ADR 0061](../../adr/0061-vault-types-are-an-extension-kind.md). A gohai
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

An extension imports only `pkg/sdk`, and the internal packages of osapi stay
internal ([ADR 0034](../../adr/0034-extensions-import-sdk.md)). The parts of an
extension and the built-in parts are written on
[the extension kit](extension-kit.md), `pkg/sdk/extension`, in the same way. The
generated code calls the runtime of the generated code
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
- A behavior, an endpoint group, a reconciler, a sink type or a vault type, on
  the kit, as a built-in is written. A behavior can require a behavior of a
  different extension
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

| Command                                                                                                                  | Does                                                                                              |
| ------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------- |
| `osapi extension create --name <vendor>.<name> --kind behavior\|endpoint\|reconciler\|sink\|vault\|migration\|collector` | Writes a module: the definition, its tests, a `tool` directive that pins osapi, and a CI workflow |
| `osapi extension list`                                                                                                   | Each extension that the binary has: the gohai collectors and the osapi parts, each with its kind  |
| `osapi extension get --name <name>`                                                                                      | One extension: its kind, its module and version, `privileged`, and the fact of a collector        |
| `osapi extension spec get`                                                                                               | The parts of an extension, its name, the steps, the checks, and what is not built                 |
| `osapi extension validate`                                                                                               | Checks each extension in the binary with the rules of its kind                                    |
| `osapi extension generate`                                                                                               | Runs the generators of osapi in the extension module                                              |
| `osapi client extension list`                                                                                            | The extensions of the fleet, from the API ([Where an extension shows](#where-an-extension-shows)) |
| `osapi client extension disable --name <vendor>.<name> --reason <text>`                                                  | Puts the extension on the deny list of the fleet ([The kill switch](#the-kill-switch))            |
| `osapi client extension enable --name <vendor>.<name>`                                                                   | Takes the entry of the extension off the deny list                                                |
| `osapi client extension approval list [--state pending]`                                                                 | The approval list ([The approval of an extension](#the-approval-of-an-extension))                 |
| `osapi client extension approval get --id <id>`                                                                          | One entry, with the declared powers of each extension of its module                               |
| `osapi client extension approval approve --id <id>`                                                                      | Approves a pending module: the controller signs a build with it                                   |
| `osapi client extension approval deny --id <id> --reason <text>`                                                         | Denies a pending module: the fleet disables its extensions at the version                         |

`osapi extension` is one group for each kind. `list` gives the gohai collectors
and the osapi parts in one list, with the item of
[Where an extension shows](#where-an-extension-shows). A part of osapi of an
extension has a name with a dot. It is a behavior, a group, a reconciler, a sink
type or a vault type. Its module is the module of the package that registered
it, from the build information of the binary. `validate` checks each part with
the rules of `osapi dsl behavior|endpoint|reconciler validate`, and each
collector with the rules of `gohai extension validate`. A sink type has its own
rules. It has a name with a dot, a sentence of what it does and a function that
opens it. Each field of its config struct has a `mapstructure` name and a `doc`
tag
([A sink type is an extension part](audit.md#a-sink-type-is-an-extension-part)).
A vault type has the same rules, with a sentence that names its backend
([A vault type is an extension part](vaults.md#a-vault-type-is-an-extension-part)).
A migration has the rules of `osapi dsl migration validate`. Its `get` gives
`privileged`, the units that it stops and the files that it reads and writes. It
also gives its capabilities, its SELinux domain and its AppArmor profile
([The migrations of a release](install.md#the-migrations-of-a-release)).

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
| SDK                              | No service of the SDK. `gen/step` of the module has a typed step of osapi-orchestrator for each method of a behavior, on the transport of `pkg/sdk/client` ([The typed steps](extension-kit.md#the-typed-steps))             |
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

Each place uses one item type, `types.Extension` of `pkg/sdk/types`
([ADR 0036](../../adr/0036-extension-module-identity.md)). Its first four fields
are the item of `gohai extension list`. The kind is `collector` for a gohai
extension, and `behavior`, `endpoint`, `reconciler`, `sink` or `vault` for an
osapi part:

```json
{
  "name": "acme.backup",
  "kind": "behavior",
  "module": "github.com/acme/osapi-backup",
  "module_version": "v0.4.0",
  "sum": "h1:2Fm3W0E0IlqmEbmNHhv5k6sMFqlpdT6rH4uW+wgRyMs=",
  "sum_status": "verified"
}
```

`internal/extensions.List` makes the items of a binary. First it gives the gohai
collectors from `gohai.ExtensionModules`. Then it gives each behavior, endpoint
group, reconciler, sink type and vault type of the registries whose name has a
dot. `sum` is the `go.sum` hash of the module from the build information of the
binary. A module that a `replace` points to a directory has no hash.

`sum_status` says what the Go checksum database says of the hash. The API
computes it, and `osapi extension list` and `osapi version` compute it in the
CLI:

| Status     | Means                                                                  |
| ---------- | ---------------------------------------------------------------------- |
| `verified` | the public log of `sum.golang.org` has the hash for the module version |
| `private`  | the log does not have the hash, or the controller cannot reach the log |
| `devel`    | the module has no hash                                                 |

A module that `GONOSUMDB` names, or `GOPRIVATE` when `GONOSUMDB` is empty, is
`private` with no lookup, and with `GOSUMDB=off` each module is. Thus the path
of a private module does not leave the process. Each lookup is the span
`extension.sum.lookup`. An answer of the log stays in the cache of the process
for one hour, and a lookup that failed stays for five minutes. Thus a controller
with no access to the internet does not wait at each request. The lookup trusts
the TLS of the log, and does not check the proof of inclusion of the record.

Each agent and the controller put their items, with no status, and
`gohai_version` in their registry entry at each heartbeat. The signature of an
agent covers the name, the module version and the hash of each extension,
because the routing of a job reads them. The agent in the API and in the SDK has
`gohai_version` and `extensions`, with each kind in one list. There is one list,
because a second list for gohai has the same items.

The API compares the list of each agent with the list of the controller that
answers. The controller is the reference, because it serves the catalog and
sends the jobs of an extension. It compares the two whole lists, each kind:

- an extension that the agent has at the version of the controller does not
  differ
- an extension that only the agent has is `only on this agent`
- an extension at another module version names the version of the controller,
  such as `the controller has v0.5.0`
- an extension that only the controller has comes last, with its kind and its
  module and no version, as `only on the controller`

`differs` of each row has the words. `extensions_differ` of the agent is true
when one row differs. `extension_count` is the count of the extensions of the
agent, then `differs`, such as `3 differs`. Thus a person also sees a difference
that a platform causes, such as an extension that registers only on Linux under
a controller on macOS. The API calculates the versions, the words and the flag.
The UI and the CLI only show them, so the two show the same data.

The controller also reports its extensions, because its endpoint groups and its
reconcilers run there. Each controller of the registry has them in
`osapi client health status`, on its row.

`GET /api/extension` gives the extensions of the fleet, with `extension:read`.
It has one item for each module version of each extension, by name and then by
version. An item has the fields of the item above, `vendor`, the name before the
dot, `hosts`, the agents at the version, and `controllers`. With the module, the
vendor is the source of the extension. A token with a target scope gets only the
agents of its hosts, and no controller.

The CLI shows the same API data. With `--json`, each command gives the same
items:

| Command                       | What it shows of the extensions                                                             |
| ----------------------------- | ------------------------------------------------------------------------------------------- |
| `osapi client agent get`      | A `Gohai version` line, and the extension list with a DIFFERS and a DISABLED column         |
| `osapi client agent list`     | An EXTENSIONS column: the count, and `differs` when the agent has the flag                  |
| `osapi client health status`  | The extensions of each controller, on its row                                               |
| `osapi client extension list` | One row for each version of each extension: its source, its hash, its hosts and its entry   |
| `osapi client catalog get`    | Each endpoint group of an extension with its spec, and each gohai extension with its fields |

`osapi client agent get` shows the extensions of a host in this form:

```text
Gohai version:  v1.33.0

Extension list (4):
  NAME         KIND       MODULE                        MODULE VERSION  SUM STATUS  DIFFERS                    DISABLED
  acme.raid    collector  github.com/acme/gohai-raid    v1.2.0          verified
  acme.backup  behavior   github.com/acme/osapi-backup  v0.4.0          private     the controller has v0.5.0  v0.4.0 alice 2026-01-15 09:00:00 it deletes the wrong backups
  acme.tape    collector  github.com/acme/gohai-tape    v0.1.0          devel       only on this agent
  acme.disk    behavior   github.com/acme/osapi-disk                                only on the controller
```

The UI shows the same API data
([The embedded UI](ui.md#the-extensions-of-the-fleet)). Fleet > Extensions has
the fleet. The page of an agent has the extensions and the build of the host,
and the fact of each gohai extension with its fields. The list of agents has the
flag, and the dashboard has the extensions of the controller. Each endpoint
group of an extension has one page.

A behavior, an endpoint group and a reconciler of an extension have `source`:
the vendor and the `module@version`, such as
`acme github.com/acme/osapi-backup@v0.4.0`, from `extensions.Sources`. A
built-in has none. The catalog gives it for each behavior and each group, and
`GET /api/reconcilers` for each reconciler. `osapi dsl behavior list`,
`osapi dsl reconciler list` and `osapi client reconciler list` show it in a
SOURCE column, with `built-in` for a built-in. The UI shows it as a tag beside
the name.

The agent, the API, the SDK, the CLI, the UI, the references and the templates
have the fact of a gohai extension ([Facts](providers.md#facts)).

## The kill switch

A person can disable an extension in the fleet
([ADR 0041](../../adr/0041-extension-kill-switch.md)):

```bash
osapi client extension disable --name acme.backup --reason "it deletes the wrong backups"
osapi client extension disable --name acme.backup --version v0.4.0 --reason "a bug"
osapi client extension enable --name acme.backup --version v0.4.0
```

`POST /api/extension/{name}/disable` puts an entry on the deny list, with the
subject of the token as `by`, the time as `at`, and the reason. An entry with no
version disables each version, and an entry of one version replaces the entry of
that version. `POST /api/extension/{name}/enable` takes the entry of the version
off the list, and an entry that the list does not have is a 404. The two need
`extension:write`, which only the admin role has. The name is `<vendor>.<name>`,
so a built-in cannot be disabled.

The deny list is the denied side of the
[approval list](#the-approval-of-an-extension), the key `extension-approvals` of
the reconcile bucket. An entry of the switch is a `denied` entry of the list
with no module. It has the name of the extension, the version or none,
`decided_by`, `decided_at` and `reason`. A disable writes it in place of the
entry of the same name and version. An enable takes each denied entry that names
the extension at the version off the list. That is the entry of the switch, and
the denied entry of a module with the extension. The decision of a module covers
the whole module. `ExtensionDenials` of the job client gives each extension of
each denied entry, at the version of the entry. Thus the agents, the routes, the
reconcilers and the sign route follow a denied module as they follow the switch.
Only the controller writes the bucket, and the agent role reads that key and the
configs of the agents, and no other key of it. A change reads the list and
writes it over the revision that it read, so two changes at the same time do not
lose one. The list is not signed: the permissions of NATS keep each other writer
out.

An entry disables an extension at the module version of the binary that reads
it:

- The endpoint server refuses each route of an extension at the version of the
  controller with a 409 and the reason `conflict`. The error says who disabled
  it, when, why, and the command that turns it on. The handler does not run. A
  route of a behavior of an extension is a route of its group. Thus the server
  refuses it too, and each MCP tool that calls it. A list that does not read is
  a 503: the route does not run an extension that was not checked.
- A retry of a job of a disabled behavior is a 409 of the job group.
- The reconciler manager does not run the handler of a reconciler of a disabled
  extension. Each key has the outcome `requeue` with the reason, and runs again
  after the wait of a pending fix. Thus an enable resumes it.
- Each agent reads the list at its start, before its first job and its first
  facts, and then with its config, every 10 seconds. It runs no extension until
  a read of the list works. It does not run a job of a behavior of a disabled
  extension, and the collection of the facts skips a disabled gohai collector. A
  read that fails keeps the last list.

`osapi client agent get`, `osapi client extension list` and
`osapi client health status` show the entry. Each extension that it disables has
`disabled`, with `by`, `at` and `reason`.

The API audits each disable and each enable, with the body of the request. The
job client writes the list in the spans `extension.disable` and
`extension.enable`, and reads it in `extension.denied.get`. The reason is not a
secret.

The switch stops osapi from calling the extension. The code of a disabled
extension is still in each binary, and its `init` runs at the start of the
process. Thus it is not a defence against a malicious extension: build a binary
without it, and put that binary on the hosts. The controller does not sign a
build that has it at a disabled version
([The signature](build-signatures.md#the-signature)).

## The approval of an extension

The controller signs a build only when an admin approved each of its extensions.
A signature shows who built a binary, but not what its extensions do
([ADR 0043](../../adr/0043-extension-approval.md)). Admission admits an agent in
the same way. The controller keeps one approval list, the key
`extension-approvals` of the reconcile bucket. An entry of a module is a module
of an extension at one version with its `go.sum` hash:

```json
{
  "id": "3f2a9c1d0b7e4a56",
  "state": "pending",
  "module": "github.com/acme/osapi-backup",
  "module_version": "v0.5.0",
  "sum": "h1:Lr5Eq0M7Yf4rT3m6bQ2s8uV1wX9yZ0aB4cD6eF8gH1i=",
  "parts": [
    {
      "name": "acme.backup",
      "kind": "behavior",
      "module": "github.com/acme/osapi-backup",
      "powers": {
        "reads_files": ["/etc/backup.conf"],
        "runs_as_root": ["mount"],
        "capabilities": ["CAP_SYS_ADMIN"],
        "relaxes": ["PrivateDevices"],
        "privileged_steps": ["snapshot"],
        "root_equivalent": ["snapshot"],
        "confined": [
          "mount: osapi_call_acme_backup_mount_t, osapi-call-acme.backup-mount"
        ],
        "routes": ["POST /api/node/{hostname}/acme.backup/run"],
        "permissions": ["acme.backup:execute"]
      }
    }
  ],
  "requested_by": "alice",
  "requested_at": "2026-01-15T08:00:00Z"
}
```

| State      | Means                                                          | Next              |
| ---------- | -------------------------------------------------------------- | ----------------- |
| `pending`  | A signature of a build asked for the module. Nobody decided.   | approve or deny   |
| `approved` | An admin approved it. The controller signs a build with it.    | disable           |
| `denied`   | An admin denied it, or a person disabled an extension with it. | enable, then sign |

The ID is the start of the SHA-256 of the module, the version and the hash. Thus
a second signature of the same module finds its entry. A new version, or a new
hash of the version, is a new entry. The sign route makes a pending entry
([The signature](build-signatures.md#the-signature)). It has `parts` of the
request: each extension of the module with its declared powers.
`osapi extension get` gives the powers of a part. These are the files that it
reads and writes, and the programs that it runs as the agent and as root. They
are also the capabilities of its root calls and steps. `relaxes` are the
settings of the sandbox that the behavior, a root call or a step turns off. The
powers are also the groups that the agent joins for it, and its privileged
steps. `root_equivalent` are its root calls and steps that no check makes safe:
a call by its program and a step by its name. `confined` are each of its root
calls and steps. Each has the SELinux domain and the AppArmor profile that the
policy makes from its declarations
([The policy of a call and of a step](security-policy.md#the-policy-of-a-call-and-of-a-step)).
A call of a program with an SELinux domain of its own, such as `dnf`, keeps that
domain. The root calls, the steps and the groups include those that the part
gets from the behaviors that it requires. These are each read step, and each
step and call that it names with `UsesSteps` and `UsesCalls`. Such a step has
the name of its owner, such as `managedfile/write`, the root-equivalent `write`
step of `managedfile`. `relaxes` include the settings that a required behavior
turns off for the steps and the calls that it grants. The root broker runs them
with these settings. The powers also have the route and the permission of each
method. For a migration, they have the units that it stops and the files that it
reads and writes
([The migrations of a release](install.md#the-migrations-of-a-release)). The
`sends_audit_log` names each sink type of the part. A sink of such a type sends
each entry of the audit log off the controller
([The sink DSL](audit.md#the-sink-dsl)). The last, `stores_secrets`, names each
vault type of the part with the sentence that names its backend. A vault of such
a type stores and reads the secrets of the fleet in that backend
([A vault type is an extension part](vaults.md#a-vault-type-is-an-extension-part)).
`osapi xbuild` keeps them in the build information of the binary
([The command](xbuild.md#the-command)).

The routes are of the extension group, in the shape of Admission:

| Route                                       | CLI                                       | Permission          |
| ------------------------------------------- | ----------------------------------------- | ------------------- |
| `GET /api/extension/approval[?state=]`      | `osapi client extension approval list`    | `extension:read`    |
| `GET /api/extension/approval/{id}`          | `osapi client extension approval get`     | `extension:read`    |
| `POST /api/extension/approval/{id}/approve` | `osapi client extension approval approve` | `extension:approve` |
| `POST /api/extension/approval/{id}/deny`    | `osapi client extension approval deny`    | `extension:approve` |

`list` answers `total_items`, `state_counts` of each state of the whole list,
and `items`: pending first, then approved, then denied, each by module and
version. `get` prints a section for each extension, with its powers. `approve`
and `deny` decide on a pending entry only, and answer 204. An ID with no pending
entry is a 404 that names the command that lists the pending ones. `deny` takes
a reason, up to 1024 characters. `extension:approve` is a permission of its own,
apart from `extension:write` of the kill switch, as `admission:write` is apart
from `agent:write`. Only the admin role has it.

With `controller.extensions.separate_approver` on, the controller refuses an
approval by the subject in `requested_by` of the entry. The rule
`separate_approver` of the ID of `approve` gives a 400 that names the requester
and the setting. A deny by the requester is not refused, because it signs
nothing. An entry with no `requested_by` is not refused. The setting is off by
default, because a fleet with one admin cannot then sign a build with an
extension. A fleet with more than one admin turns it on.

An approval covers the module at the version with the hash, and the powers that
the request declared. It does not cover the code. On a host, the
[policy of the agent](security-policy.md) and the root broker hold the code of a
part to its declarations. A relaxed setting, such as `ProtectSystem`, or a
root-equivalent call or step lets the code do more than its files and programs.
An endpoint or a reconciler runs in the controller, where no policy of the agent
holds it. A module with no hash has no approval, so a build of it needs
`--allow-unsigned`. A module that a `replace` points to a directory has no hash.
A denial puts the module on the deny list, and `osapi client extension enable`
takes it off. The next signature then asks again. An approved module that a
person must stop is disabled with the kill switch.

The UI shows the pending entries above Fleet > Extensions, with Approve and
Deny, and the whole list, pending and decided, on its tab Approvals. The
dashboard counts the pending entries, and its count opens the tab
([The extensions of the fleet](ui.md#the-extensions-of-the-fleet)).

The API audits each approve and each deny, with the body. The audit log reads
them as `Approved extension approval <id>` and `Denied extension approval <id>`.
A refused approval is an entry with the status 400, and the check of the setting
is the span `validate.separate_approver`. The job client reads the list in the
span `extension.approval.list`, with `osapi.extension.approval.count`. It writes
the pending entries in `extension.approval.request`, with
`osapi.extension.module`, and a decision in `extension.approval.decide`, with
`osapi.extension.approval.id` and `osapi.extension.approval.state`. No span and
no entry has a key.

One key holds the list, so the most that NATS takes in one message limits it.
The agents read the key, and follow its denied side.

## Put the build on the hosts

[Put the build on the hosts](xbuild.md#put-the-build-on-the-hosts) tells how a
build of xbuild gets to the hosts. A build from a checkout has no release
version. When such a binary runs `apply`, `apply` refuses each other platform of
the hosts with no path.

`osapi xbuild --sign` and `osapi cluster apply` ask the controller to sign each
build. The request has the module of each extension and its declared powers. An
agent installs only a release or a build that a key of the fleet signed
([The builds of the fleet](build-signatures.md)). A module that no admin
approved stops the signature with the ID of its request. After the approval, the
person runs the same command again.

The controller sends a job of an extension only to the agents that have the
extension at its own module version
([Routing and targeting](job-system.md#routing-and-targeting)). A target with an
agent that does not have it is a 400 that names each such agent.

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

A behavior of an extension is on the API, as a built-in is
(osapi-io/osapi#2343). `osapi xbuild --with` is the choice to have the behavior,
so a second choice in the config adds nothing. A privileged step of the behavior
still needs the list of the privileged behaviors that the agent enables, as a
built-in does.

`osapi extension validate` checks the rules of the osapi parts. A fact goes to
the facts bucket, the API and the UI with no redaction. Thus an extension must
not put a secret in its fact.

## Audit and spans

A behavior or an endpoint group of an extension writes the audit entries and
makes the spans of its DSL, as a built-in does. A sink type of an extension gets
the spans and the metrics of each delivery, as a built-in type does
([The telemetry of a sink](audit.md#the-telemetry-of-a-sink)). A vault type of
an extension gets the same audit, spans and health as `nats`
([Vaults](vaults.md#the-audit-and-the-spans-of-a-vault)).

## What a user learns without the source

The `osapi` and `osapi-operations` skills name `osapi extension` and each of its
verbs, with its `--json` use, and link the page of each. A skill never names a
file of osapi. The tests that fail when no skill names a command group cover
`osapi extension` too.

The `osapi-operations` skill names `osapi client extension list`, `disable` and
`enable`, and each command of `osapi client extension approval`, with their
`--json` use, in `references/fleet.md`. It says what an approval covers and what
it does not. The `osapi` skill says that the target of a behavior of an
extension needs the extension on each host. `osapi extension spec get` is the
glossary of an extension. It says that `privileged` means the privileges of root
in gohai and in osapi, so the word has one meaning in the two binaries. It also
has the checks of a fleet.

The `osapi-extension` skill has the steps of an extension, from its module to
the fleet
([The skill that writes an extension](agent-skills.md#the-skill-that-writes-an-extension)).
The approval of the module is one of the steps. The guide
`operate/add-a-behavior-extension.md` of the docs site has them for a behavior.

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
2. The [fixed public set](#what-an-endpoint-group-uses) of an endpoint group
   (osapi-io/osapi#1064). The checks of a fleet are built (osapi-io/osapi#2343).
