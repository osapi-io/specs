# Providers

A provider is the layer that does the work on a host. It runs **in the agent
process**, not in the controller. That is why an API request becomes a queued
job and not a function call.

[Behaviors](behaviors.md) replace providers, one domain at a time. sysctl is the
first. What this page says about results, idempotency and drift applies to the
two.

Each provider implements one set of operations for its domain. When a domain is
a collection of resources, the set is list, get, create, update and delete. Each
method takes a context first.

## What an operation returns

An operation returns three things: the identity of the resource, **if anything
changed**, and an error for each resource that had an error.

The error of a resource is *in* the result. It does not replace the result. Thus
one failed host does not hide the others. A broadcast to twenty machines where
one fails returns twenty rows, and nineteen are useful.

With `changed`, a caller can do conditional work. `changed` also lets osapi
express the idempotency rule below.

## The idempotency rule

The bus delivers at least one time, so an operation can run two times. These
three results make that safe:

| Operation                             | Outcome                 |
| ------------------------------------- | ----------------------- |
| create a resource that already exists | no change, **no error** |
| delete a resource that is absent      | no change, **no error** |
| update a resource that is absent      | **error**               |

The difference is deliberate. Create and delete describe a necessary end state,
and the end state is already true. Update describes a change to something, and
there is nothing to change.

## The not-found rule

A get, an update or an action on an item that is not on the host returns
`ErrNotFound`, wrapped with `%w`. Examples are a package that is not installed,
a user, a unit, a container and a PID. A delete of an item that is not there
returns no change and no error, as the idempotency rule says.

**A command that says "not found" gave an answer. It did not fail.**

Many commands tell that an item is absent with an exit code or with output that
does not look like an error. Read that answer, and return `ErrNotFound`. Do not
return the exit status:

| Command              | For an absent item                               |
| -------------------- | ------------------------------------------------ |
| `dpkg-query -W`      | exits 1, and prints `no packages found matching` |
| `systemctl show`     | exits 0, with `LoadState=not-found`              |
| `systemctl start`    | exits 5                                          |
| `userdel`, `usermod` | exit 6                                           |

A raw exit status tells the user only that something failed. On 19 November
2026, `package get` on a host without nginx answered `exit status 1`. On that
day, `systemctl show` made an `inactive` service from a unit that did not exist.

**The sentinel is how the API knows.** The agent names the cause of a failure as
a code (`classifyProviderError`): `not_found`, `not_managed`, `not_installed`,
`invalid` or `unsupported`. The code goes in the stored response, and the job
client makes it `job.ErrNotFound` again. Then a handler answers 404
(`apierr.IsMissing`). An error that does not wrap a sentinel becomes a 500.
Until 19 November 2026 the stored response did not keep the code, so each
missing item answered 500.

## osapi owns the state, so drift gets overwritten

A change to a managed resource outside osapi is drift. The next operation writes
over it. osapi defines how the resource must look, and an edit by hand does not
change that.

To write over drift, the provider must see it. The provider cannot see it in its
own record. The record says what osapi wrote last, and drift makes exactly that
untrue. Thus the provider reads the resource to decide:

- It calculates the hash of the file on disk and compares it with the content to
  deploy.
- It reads the real uid and gid of the file, not the owner that the record
  names.

The provider writes the record, but does not read it to decide. The record is
for status, staleness and audit.

If you do this in the opposite way, it does not look like a bug. It looks like
an operation that succeeds and reports no change, on the one host that needed
the change.

Two results are easy to miss:

- A name that the host does not know fails the operation. It does not pass
  without a signal. The provider finds the requested owner and group on the host
  first. It accepts a numeric id as it is. A container image with no `passwd`
  entry needs that.
- If a platform cannot answer the question, the provider applies the work. It
  does not assume. If it cannot read the ownership, the `chown` runs.

This is the one location where the filesystem abstraction is not sufficient. To
read the uid and gid of a file, you need the stat structure, and the abstraction
does not have it. Thus that read goes to the operating system through a seam
that a test can replace. The abstraction cannot answer the question, and the
resource must answer it.

## Unsupported is not failure, and not no-change

If the OS family of the host does not support an operation, the operation
returns the shared **unsupported outcome**. The agent records it as `skipped`.

That is a third answer. It is different from `ok` with no change, and from
`failed`. A caller can tell these three apart:

- "this does not apply here"
- "this applies and did nothing"
- "this broke"

If you confuse the first two, the fleet report starts to give false data.

`internal/provider/errors.go` declares it. `internal/agent/handler.go` changes
it into the skip.

## The four implementation patterns

A new provider is one of these four. When you know which one you write, you know
what it must do.

**A direct provider runs commands.** `internal/provider/node/power` is the
example. Nothing else is between them. The provider must handle its own
arguments.

**A provider that gives file writes to the file deployer.** It gets change
tracking, idempotency and template rendering from the deployer. `schedule`,
`service`, `certificate` and `user` work this way. If a provider writes a file
and does not use the deployer, it must have a reason.

**A provider that manages its own configuration files.** It marks them with a
reserved filename prefix. Thus you can tell a managed file from a file that a
person wrote by hand. `sysctl` is the example. Only the prefix prevents it from
writing over the work of an operator.

**A provider that calls an external API.** It has no platform variants. It
checks availability when osapi makes it, not on the first use. No provider does
this now: `internal/provider/container`, which called the Docker Engine API, was
deleted when the container behaviors replaced it (osapi-io/osapi#994).

## Platform selection happens outside the provider

A provider does not decide if it applies. gohai's `family.Detect` selects by OS
family. The `InContainer` of gohai's virtualization collector selects by whether
the process is in a container. It finds docker, podman, lxc, nspawn and the
others of Ohai's cascade, not only `/.dockerenv`. `agent.Setup` in
`internal/agent/setup.go` reads them one time, and the methods of `hostEnv` in
`internal/agent/providers.go` select the provider.

**A read is not selected by family.** gohai reads the host on every Linux
family. Thus an operation that only reads, such as disk usage, memory, load or
the process list, comes from gohai on each of them. Fedora, RHEL and Arch get
the same reads as Debian. The family selects only an operation that changes the
host, such as a package or a service.

Sometimes gohai does not have a read that an operation needs. When the read is a
fact about the host, it goes into gohai first. The process list's CPU and memory
shares did (osapi-io/osapi#960). The live state of a service that a domain
manages, such as NTP sync or package updates, stays in that domain's provider.
It is next to the writes of the provider. It also runs on each family
(osapi-io/osapi#964).

**A family that a domain does not implement has a stub. It is not missing.**
Thus the selection always finds something, and that thing returns the
unsupported outcome. A missing platform is a compile-time gap, not a runtime
nil.

## Facts

**gohai collects the facts, not the providers.** `writeFacts` in
`internal/agent/facts.go` makes one gohai call. It names the kernel, hostname,
cpu, init, package_mgr, network, virtualization, cgroup and block_device
collectors. The call also has each gohai extension of the binary. It changes the
result into `types.Facts` and writes it to the facts bucket. The limits of the
host also need the cgroups and the IO scheduler of each disk. Thus they go into
the registration of the agent too
([The limits of a host](install.md#the-limits-of-a-host)). A new fact is a new
gohai collector, or a new field of one. It is never a method of a provider
(osapi-io/osapi#962). When gohai does not have a read, the change goes into
gohai first, as the process shares did (osapi-io/osapi#960).

**A behavior's provider reads the facts from its host, as `h.Facts`.** It
returns the typed `*types.Facts` of `pkg/sdk/types`, never a map decoded from
JSON. An extension gets the same type through the kit
([The extension kit](extension-kit.md)), as a copy. This is the only path for
the facts to a provider. `buildRegistry` in `internal/agent/setup.go` sets
`h.Facts` when it makes the host of the behaviors. The registry is made before
the agent. Thus `h.Facts` reads the agent at each call, and returns the facts
that the agent collected last. Before the agent collects the facts, `h.Facts`
returns nil. A provider does not embed a facts holder, and the registry does not
inject facts. The fake host of `behaviortest` gives no facts, as
[the host a provider gets](behaviors.md#the-host-a-provider-gets) tells
(osapi-io/osapi#1138).

### The facts of gohai extensions

A gohai extension is a collector of a module outside gohai that the binary
compiles in ([Extensions](extensions.md)). `factNames` names each extension of
`gohai.Extensions` in `gohai.WithCollectors`, also one with `collector.OptIn()`,
because the build selected it. `extensionFacts` decodes the JSON of the facts,
which has the fact of each extension under its name, and puts each one in
`facts` of `types.Facts`. It does not use `Facts.Fact`, because that takes a
`collector.Key`, and the `collector.Extension` that `gohai.Extensions` gives has
only its name:

```json
{ "architecture": "x86_64", "facts": { "acme.raid": { "disks": ["sda", "sdb"] } } }
```

A failed built-in collector keeps the last facts. A failed extension does not
stop the built-in facts. Its name is not in `facts`, and the agent logs a
warning with the name, the status and the error. The agent also leaves out a
fact over 64 KiB. `writeFacts` puts all the facts of a host in one entry of the
facts bucket. A large fact would take that entry over the NATS payload limit of
1 MiB. Then each write would fail, and the facts of the host would go away after
the TTL of 5m.

The `FactsIncomplete` condition of the agent names each extension that the last
facts do not have in full. It gives the status of each, `failed`, `partial` or
`too large`, and its error. The agent runs gohai as the user `osapi`
([Privileges](privileges.md)). Thus an extension with `collector.Privileged`
gives the fact of a run that is not root, which is often partial.

`agent.facts.disabled` lists the collectors that the agent does not name to
gohai. Each is a built-in fact collector or an extension, such as one that is
slow on a host. The agent refuses to start when the list names another
collector, so a typo does not pass in silence. It also refuses to start when
`gohai.New` refuses a registered extension, such as two with one name. An
extension with the name of a built-in fact key stops the start too.

The `osapi-operations` skill names `osapi extension` with its `--json` use. The
guide `operate/add-a-gohai-extension.md` of the docs site tells how to add a
gohai extension to osapi, and the skill links it.

### The keys of the facts

An input refers to a fact as `@fact.<key>`, and a template reads it as
`{{ .Fact "<key>" }}`. Each fact has a key: a built-in key of `internal/facts`,
or a key of a gohai extension of the binary.

A built-in key names the hostname of the agent, or a field of `types.Facts`
other than `facts`. It is in lowercase words with no underscore: a noun, and a
qualifier of the noun after a dot. Thus `arch` names `architecture`,
`interface.primary` names `primary_interface`, and `cpu.count` names
`cpu_count`. `facts.BuiltInKeys` gives each key with the JSON name of its field,
its Go type and its description. A test fails when a field of `types.Facts` has
no key, so a new fact gets a key in the same change.

The cgroup facts have two keys, each of one value: `cgroup.version`, `v1`, `v2`
or `hybrid`, and `systemd.version`, such as `255`. A host with no cgroups, such
as macOS, has neither. The controllers, the IO scheduler of each disk, the use
of each slice and the pressure are not keys. They are in the registration of the
agent for the limits of the host
([The limits of a host](install.md#the-limits-of-a-host)). The use and the
pressure change at each read, as the load of the host does.

An extension has `<vendor>.<name>` for the whole fact. Each field has
`<vendor>.<name>.<field>`, with the JSON name of the field, such as
`acme.raid.disks`. `facts.ExtensionKeys` makes them one time, with the Go type
of each field. It reads the type of the fact that `gohai.Extensions` gives, as
`osapi extension get` does.

A key gives the value with its Go type. `facts.Typed` reads the field of a
built-in key from `types.Facts`: an `int` for `cpu.count`, and a list of
`types.NetworkInterface` for `interfaces`. `Decode` of an extension decodes its
fact from `facts` into the type of the fact, as its `From` does. `.Fact` of a
template gives this value. Thus `eq (.Fact "cpu.count") 4` is true, and
`{{ range .Fact "interfaces" }}{{ .Name }}{{ end }}` reads each interface.

A template reads a field by its Go name, such as `.IPv4`. A listing shows the
JSON name, `ipv4`. Thus `GET /api/agent/facts` gives the fields of a list or an
object fact. Each JSON name has the name that a template reads, such as
`"ipv4": ".IPv4"`. `osapi client agent facts list`, the fact picker of the UI
and `behavior spec get` show them. When a template reads a JSON name, the
template rule names the field in its place.

An `@fact.<key>` reference takes only a scalar key: a string, a number or a
bool. The reference is text in a string input, and a list or an object is not
one value there. `facts.ReferenceProblem` says why a key cannot be a reference:
it is not a fact key, or it is a list or an object. Its fix is a key of one
value, such as `interface.primary`, or `.Fact` in the text of a template. These
rules use it before the API queues the job:

- `ip_or_fact`, `interface_name` and `alphanum_or_fact`, for a value that is all
  a reference
- `fact_refs`, for text with references in it, such as the arguments and the
  command line of `command`
- the template rule, for the text of a template

The agent refuses one too, when `facts.Resolve` resolves a reference to the text
of its value. `GET /api/agent/facts` gives `reference` for each key, true when
`facts.ReferenceProblem` passes it, so a client does not work out the rule
again. `osapi client agent facts list` shows it in a column. The fact picker of
the UI offers only those keys, and shows a list or an object with the reason.
Nothing fills `facts` under other names, so osapi has no `custom.` key.

| Client   | The fact of an extension                                                                                                                                                                                                                                          |
| -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| API      | `facts` of `GET /api/agent/{hostname}`. `GET /api/agent/facts` lists each key with its type, its description and its fields.                                                                                                                                      |
| SDK      | `Facts map[string]any` of `AgentService.Get`. A caller that has the type of the fact decodes the value into it.                                                                                                                                                   |
| CLI      | `facts` in `osapi client agent get --json`, and each key in `osapi client agent facts list`. The text of `agent get` has one line for each dotted key, such as `acme.raid.disks: 2`.                                                                              |
| UI       | The fact picker lists each key with its type. The page of the agent shows each field of the fact with its type when the catalog has the fields, and else one line for each dotted key ([Agents and the page of an agent](ui.md#agents-and-the-page-of-an-agent)). |
| Template | `{{ .Fact "acme.raid.disks" }}`, with the key of the reference, as `{{ .Fact "interface.primary" }}` reads a built-in fact                                                                                                                                        |

## Three rules about the boundary

Each of these rules was broken somewhere first, and each has an advisory.

### Validation on the request path does not discharge the provider's

The **provider** validates each value that becomes a filesystem path, a filename
or a command argument, before it uses it.

The request path validated the value one time, at that time. Work that runs from
storage is a second caller. It comes later, and the rules can be new since osapi
stored the value. GHSA-7fjw-v3g9-326g was the cost of that error.

### A secret never appears in a command's arguments

Treat arguments as logged and public, because they are. They are in the process
table, and `internal/exec/exec.go` logs them.

A secret goes to a command through stdin, with the variant in `internal/exec`
for that purpose. GHSA-6gc6-px2x-q95j is the advisory.

### A caller's value is never parsed as an option

If a value starts with a dash and gets to a command without a guard, it becomes
a flag. The provider must make sure that this cannot occur.

## What a provider goes through, not around

**Filesystem access goes through the virtual filesystem abstraction.** It never
uses the standard library directly, and never a replacement. Thus you can test a
provider in memory, and with injected failures.

**Commands go through the shared exec manager.** A provider does not start them
directly.

**The deployer does not write a file in place.** A configuration file with only
part of its content is worse than no write. Thus the deployer writes a new file
and moves it.

## How an error reads

The error of a provider gets to a job result, the audit log and the screen of a
CLI user. Thus its words are an interface, not only a debugging aid.

The shape is **`<domain> <verb>: what went wrong`**.

```
sysctl create: key must not be empty
schedule delete: not managed by osapi
file deploy: execute template: no such template
```

With that order, you can sort and grep errors. It reads the same when the error
is alone, and when three callers above it wrap it.

Do not do these two things. The code already has both.

**An error does not say that it failed.** A caller almost always wraps
`failed to execute template`. Thus the reader sees "deploy schedule entry:
failed to execute template: ...". The words "failed to" add nothing to the
context. Name the attempted operation, and let the wrap give the rest.

**An error names the operation, not the command.** `chpasswd failed` shows the
implementation in a message that a CLI user reads. It becomes untrue when the
implementation changes. `user set password` stays true.

The five sentinels are the exception. They stay exactly as they are, because
callers compare them with `errors.Is`. Nobody reads them:

```go
ErrUnsupported  = errors.New("operation not supported on this OS family")
ErrNotFound     = errors.New("not found")
ErrNotManaged   = errors.New("not managed by osapi")
ErrNotInstalled = errors.New("not installed")
ErrInvalid      = errors.New("invalid input")
```

On each path that has a cause, wrap with `%w`. This is necessary. If an error
loses its cause, a caller cannot match it, and the sentinels exist for that
match.

## What a provider does not touch

A provider does not use the bus, the job store, the audit log or the HTTP layer.
It gets a request and returns a result. How the request arrived is not its
concern.

Thus you can test a provider without other services. You can also read one alone
and understand it.

## What its tests owe

Tests have these obligations. They make the coverage gate possible to pass.

Test each platform variant alone, also the variant that the test machine is not.
A suite on a Fedora host does not run a Debian implementation. Thus each variant
has its own file.

Test the idempotency rules as results, not as code paths. Create on a resource
that exists asserts no change and no error. Delete on a resource that is not
there asserts the same. Update on a resource that is not there asserts the
error.

Test the unsupported outcome where a platform declares it. If a provider returns
a plain error in its place, a skip becomes a failure in the fleet report.

Test filesystem operations in memory and with injected failures. The abstraction
exists for this.

## Where this connects

[The job system](job-system.md) tells how work gets to a provider. It also tells
what occurs when the same job comes two times, and what the four result statuses
mean.

[Behaviors](behaviors.md) tells what a contributor writes for a new behavior,
and what osapi generates from its definition.

______________________________________________________________________

Written from `internal/provider/`.
