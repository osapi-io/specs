# The extension kit

`pkg/sdk/extension` is the part of the SDK that the parts of osapi are written
on. Each built-in part uses it: a behavior, an endpoint group, a reconciler, a
sink type and a vault type. The same part of an extension uses it in the same
way. Thus one path serves each built-in and each extension
(osapi-io/osapi#1319).

```
pkg/sdk/extension/
  behavior/       the DSL of a behavior, and the Host of its provider
  endpoint/       the DSL of an endpoint group
  reconciler/     the DSL of a reconciler
  sink/           the DSL of a sink type of the audit log
  vault/          the DSL of a vault type, a backend of the secrets
  extensiontest/  the test kit: Check and Problems
  behaviors/      the behaviors that others require: managedfile, object and
                  netconfig
  runtime/        what the generated code calls, not an author
    extensiongen/ the main of the program of the generators
  spec.go         PackageSpec and NameSpec, the catalog of the kit
```

The kit is part of the SDK. Thus, from v0.4.0, a release keeps each name of the
kit of the last minor release. A name that a release removes or renames keeps
working, with a warning, for one minor release
([ADR 0082](../../adr/0082-each-release-is-compatible-with-the-last-minor.md)).

## The kit forwards to the internal DSLs

Each name of the kit is its own type, with its own doc comment. A name forwards
to the internal DSL: `behavior.Define` calls `internal/behavior.Define`. The
`Behavior` that it returns holds the internal definition in a field that is not
exported. The internal packages stay internal. Thus osapi can change them and
the kit stays the same.

An alias of an internal type is not in a package that an author calls. The
author sees the internal name in an alias, and the compatibility rule then
covers the internal type. The runtime of the generated code is the exception
([The runtime of the generated code](#the-runtime-of-the-generated-code)). An
author sees one alias, of a type that has no name. `reconciler.Step` is
`func(ctx context.Context) error`, in the kit and in `internal/reconciler`. Thus
the `Step` that the agent gives is the deps of a reconciler of the kit.

The kit imports `internal/`, as no other package of `pkg/` does. An extension is
compiled into osapi, and the kit registers its parts in the registries of osapi,
which are internal. `go-pkg-check` skips `pkg/sdk/extension` and checks each
other package of `pkg/`. The client and the types import nothing of `internal/`
([The Go SDK](sdk.md)).

The SDK generator, `internal/sdk/gen`, loads the kit with its types. It records
each type of an internal package that an exported declaration names. The type
can be in a parameter, a result, an exported field, an embedded type or an
exported method. Rule `internal` of `osapi sdk validate` fails on each one in a
package of the catalog, and `go test ./cmd/` runs it. Thus CI fails on an
internal name in the kit, before a review sees it
([The rules of the SDK](sdk.md#the-rules-of-the-sdk)).

## The runtime of the generated code

`pkg/sdk/extension/runtime/` is what the generated code calls. The generated
code of each built-in and of each extension calls it, so one path serves the
two. An author does not call it. Each package of the table re-exports the
internal package whose name it has. The generated code keeps the names that it
calls, such as `server.Serve` and `dispatch.Run`. `runtime/extensiongen` is not
a re-export: it is the main of the program of the generators
([The generators of an extension](#the-generators-of-an-extension)).

| Package       | Re-exports                                                                                                                           | The generated code that calls it                        |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------- |
| `server`      | `internal/controller/endpoint/server`                                                                                                | the routes and the decoders                             |
| `endpoint`    | `internal/controller/endpoint`                                                                                                       | the endpoint group of a behavior, and `endpoint.Lookup` |
| `dispatch`    | `internal/behavior/dispatch`, with `Lookup`, `RegisterGroup` and the errors of `internal/behavior`, and `WithList` of `internal/job` | the handlers of a behavior, and the init of its group   |
| `command`     | `internal/cli/command`, with the annotations of `internal/cli/reference` and `BindFlags` of `internal/config`                        | the commands                                            |
| `apicommand`  | `internal/controller/endpoint/command`                                                                                               | the command of a method of the API, and a typed step    |
| `servertest`  | `internal/behavior/dispatch/servertest`                                                                                              | the test of the routes                                  |
| `commandtest` | `internal/behavior/command/commandtest`                                                                                              | the test of the commands                                |

Two internal packages have the name `command`. The command layer keeps it, and
the runner of a command of the API is `apicommand`. The few names of
`internal/behavior` and `internal/job` are in `dispatch`, which the handlers and
the group of a behavior call. The names of `internal/cli/reference` and
`internal/config` are in `command`, which the commands call. Thus each package
is one kind of thing.

A type is an alias, because the controller, the router and the CLI find a value
by its type. A function that is not generic is a variable that holds the
function of osapi. A generic function forwards, such as `dispatch.Run`.
`servertest` and `commandtest` are packages of their own, so that a binary does
not link the code of the tests.

The runtime has no promise of compatibility, as `protoimpl` of protobuf has
none. An extension generates its code again with the osapi that it pins, so the
generated code and the runtime come from one release. The catalog does not list
the runtime, and rule `internal` does not check it. `extension.Runtime()` lists
its packages, each with its doc. The doc of each package says that it is for
generated code only. Rule `runtime` fails on a package under `runtime/` whose
doc does not say it. The runtime is the only part of the kit with an alias of an
internal type. It stays a re-export of `internal/`, because the compatibility
rule does not cover the runtime
([ADR 0063](../../adr/0063-the-sdk-boundary-is-rules.md),
[ADR 0082](../../adr/0082-each-release-is-compatible-with-the-last-minor.md)).

## The generators of an extension

`osapi extension generate` runs the generators of osapi on an extension module,
as `go generate` runs them on osapi. An author runs it in the module, as
`go tool osapi extension generate`, and commits what it writes.

A generator sees only the parts that its own program links. Thus the command
builds a program of the generators that links the module, with the builder of
[osapi xbuild](xbuild.md), and runs it. The main of the program calls
`extensiongen.Main` of `runtime/extensiongen`, named in the family of the
generators that it runs, such as `behaviorgen`. The program builds from the
osapi that the module requires: the version of its `require`, or the directory
of a `replace` with a directory. Thus the generated code and the runtime come
from one release.

The command runs two passes, as `go generate` of osapi runs
`internal/behavior/gen` and then `internal/behavior/gen/group`:

1. The first program links each package of the module that imports no gen
   package of the module. Its pass writes the gen package of each endpoint
   group, and the endpoint group of each behavior with the test of its routes.
   It also writes the typed steps.
2. The second program also links the gen packages that the first pass wrote. Its
   pass reads the endpoint group of each behavior. It writes the spec, the
   routes, the decoders, the commands and the test of the commands.

The passes run `behaviorgen` and `groupgen`, the same internal generators that
`go generate` of osapi runs. A pass stops on the mistakes that stop the start of
osapi. Two packages register one name, or a behavior requires a name that no
package registers.

The generated code of a part is in the `gen` directory of its package, as the
generated code of a built-in is in `internal/behaviors/<name>/gen/`. The command
also writes `gen/step` and the requirements of the module
([The typed steps](#the-typed-steps)), and nothing else. The registries and the
full spec of the API are only for osapi. A `gen` directory has only generated
files. The runtime is not in one, because its packages are written by hand.

A part cannot import its own gen package, because the gen package imports the
part. Thus a package of the module imports each gen package and each reconciler,
and `osapi xbuild --with` names that package:

```
acme/
  go.mod          tool github.com/osapi-io/osapi
  extension.go    imports greet/gen, hello/gen and tick
  gen/step/       step.go, the typed steps of acme.hello
  hello/          the behavior acme.hello
    gen/          group.go, api.go, decode.go, cli.go, api.yaml and their tests
  greet/          the endpoint group acme.greet
    gen/          api.go, decode.go, cli.go and api.yaml
  tick/           the reconciler acme.tick
```

Before the first run, the gen packages do not exist. `go mod tidy -e` writes the
requirements of the module anyway. A test of a part can import the gen package
of the part, such as a test of its routes. The builder of xbuild runs
`go mod tidy`, which loads the tests of each linked package. Thus the command
runs it with `-e`.

The pass of the parts writes the parts that the packages of the module register.
These are the behaviors, the endpoint groups, the reconcilers, the sink types,
the vault types and the migrations. The command refuses a module that registers
no part. A module with no behavior and no endpoint group has no generated code.
Then the command gives the parts and the step of `osapi xbuild`, and runs no
second pass.

`just extension-generate-check` of osapi runs on the module
`internal/cli/commands/extensioncmd/testdata/acme`. It generates the module, and
fails unless the run wrote only the files of `hello/gen/`, `greet/gen/` and
`gen/step/`. Then it runs `go vet` and `go test` on each package but `gen/step`.
It writes a module of each kind of osapi with `osapi extension create`, and
generates and tests each one. Then it builds a binary with the modules with
`osapi xbuild`, and validates the parts in the binary.

The run writes no audit entry, because it changes no host and no store of osapi.
It is a root span `extension.generate`, with a span `extension.go` for each run
of the go command and a span `extension.pass` for each pass.

### The typed steps

The first pass also writes `gen/step` of the module. It has a step of
osapi-orchestrator for each method of each behavior with an API. Each step has
the shape of a built-in step
([One constructor for each host step](../osapi-orchestrator/README.md#one-constructor-for-each-host-step)):

```go
func AcmeHelloGet(o *orchestrator.Orchestrator, target string, input hello.GetInput) *orchestrator.Step
```

The name is the Go name of the behavior and the name of the method. The input is
the input type of the method, and the row is the row type of the gen package of
the behavior. A read is `Read`. A write that `.Always` or `.Disrupts` marks is
`UnsafeWrite`, and each other write is `Write`. The step is
`<method>-<behavior>`, such as `get-acme.hello`. Its call makes the request type
of the gen package from the input, and sends it with `apicommand.Rows` and the
client of the plan. Thus the step sends the request that the route of the method
takes, and decodes the rows that it gives.

The step of a list also takes the params of the list, such as
`AcmeItemListParams`. They are `Limit`, and `Match` when the items have a field
that the match reads. The zero value of each leaves it out, so the route uses
its default.

One package has the steps of each behavior of the module, so a plan imports one
package for the module. The package is under a `gen` directory at the root of
the module, where no part is. No part imports it, and the package that
`osapi xbuild --with` names does not import it. Thus a binary of osapi does not
link osapi-orchestrator. `osapi extension create` refuses a part named `o`,
`target`, `input` or `params`, the parameters of a step.

`gen/step` imports osapi-orchestrator. Thus the command runs `go mod tidy` in
the module after the passes, on each run, and the module then requires
osapi-orchestrator. The tidy takes the latest release of osapi-orchestrator.
When that release requires a newer osapi, the module then requires that osapi
too, and the author generates the module again with it.

osapi does not build `gen/step`. `extension-generate-check` runs `go vet` and
`go test` on each other package of a module. The CI of osapi-orchestrator builds
the generated steps and runs them, with the osapi that it pins. Thus a change to
the SDK of osapi does not wait on a release of osapi-orchestrator. The
dependency stays from osapi-orchestrator to osapi
([Where it sits](../osapi-orchestrator/README.md#where-it-sits)).

## What each package has

`behavior` has each name that a built-in behavior uses:

- the DSL, the methods and the examples
- the chain: `Requires`, `Lookup`, `Require` and `Call`, with `Of`, `Under`,
  `UsesSteps` and `UsesCalls`
- the privileged steps: `Privileged`, `Escalate` and `PrivilegedArgs`
- the calls as root: `Root`, `RootOnPlatform` and `Method.RootCall`
- the rescue of a pending change: `Rescues`
- the `Host` of a provider

`endpoint` has each name that a built-in group uses. These include the options
of a group, such as `Doc`, `SubDoc` and `CommandLong`. They include the path and
the command of a method, such as `Sub`, `Action`, `Key`, `CommandSub` and
`NoCommand`. They also include the answers of a handler: `Errorf`, `Internal`
and `Answer`.

`reconciler` has each name that a built-in reconciler uses. `Watch` and
`WatchKeys` watch a bucket of osapi. `Fix` runs a method of a behavior as the
API runs it, with the permissions that `Allows` gives. `Audits` names the audit
actions that a reconciler writes, and `NoAudit` tells why it writes none.
`Ended` ends a key.

`sink` has each name that a built-in sink type uses. These are `Define` and
`Register`, and the `Entry` of a batch. They are also the `Env` that opens a
sink, and its `Sender`
([A sink type is an extension part](audit.md#a-sink-type-is-an-extension-part)).
`Define` forwards to `internal/audit/sink`, which keeps the registry of the
types. `osapi dsl sink spec get` prints each of these names with what it does
([The sink DSL](audit.md#the-sink-dsl)).

`vault` has each name that a built-in vault type uses. These are `Define`,
`Register`, the `Vault` interface, `Meta`, `ErrNotFound` and `Actor`. They are
also the `Env` that opens a vault, and its `Store`, which only a built-in type
gets
([A vault type is an extension part](vaults.md#a-vault-type-is-an-extension-part)).
`Define` forwards to `internal/secret/vault`, which keeps the registry of the
types. `osapi dsl vault spec get` prints each of these names with what it does
([The vault DSL](vaults.md#the-vault-dsl)).

The binary prints each name of its build, with its declaration and its doc:

```sh
osapi sdk get --name behavior --json
```

The area of a behavior or of a group is `types.Area`, a closed set of
`pkg/sdk/types`. An extension selects one of the areas of osapi
([Areas](endpoints.md#areas)).

## The Host of a provider

`behavior.Host` is the host of one agent, as the builder of a provider sees it.
`Platform` gives a builder of the kit a `Host`, which the kit makes from the
internal host of the agent:

```go
type Host struct {
	Platform  PlatformName
	Container bool
	Hostname  func() string
	MachineID func() string
	Logger    *slog.Logger
	FS        avfs.VFS
	Exec      Exec
	Settings  any
	Facts     func() *types.Facts
	Now       func() time.Time
	Resolver  source.Resolver
	Required  map[string]any
	Escalator Escalator
	Root      RootRunner
	Objects   Objects
	FileState FileState

	FileStateBucket string
	CommandEnabled  func() bool
	ListenICMP      func(network string) (net.PacketConn, error)
	BuildInfo       func(r io.ReaderAt) (*debug.BuildInfo, error)
}
```

`Exec` is the interface of the kit with the six methods of the internal one, and
`RunCmdFull` returns the `CmdResult` of the kit. `Escalator`, `RootRunner`,
`Objects` and `FileState` are interfaces of the kit with the methods of the
internal ones. Their methods name no internal type. Thus the value of the agent
is a value of the kit, with no adapter. `Require` reads `Required`, `Escalate`
calls `Escalator`, and `RunsCommands()` reads `CommandEnabled`. `Sources()`
gives the sources of gohai on the host, as the agent reads its facts. `Facts`
are the facts that the agent collected last, typed, as `*types.Facts` of
`pkg/sdk/types`, or nil before it collects them. Thus an extension reads them as
a built-in provider does. Each call gives a new deep copy. The agent and the
other methods read the facts at the same time. Thus a provider that changes the
facts changes only its copy, and does not race with them. `Settings[T](h)` reads
the settings that `Config` declares, and the config of osapi sets them under
`behaviors.<name>`.

A test of a provider gives the builder a `Host` with a filesystem in memory and
the mocks of `pkg/sdk/extension/behavior/mocks`. The mocks are `MockExec`,
`MockEscalator`, `MockRootRunner`, `MockObjects` and `MockFileState`. The
builder that `Platform` registers, and the step that `Privileged` registers,
take the internal host of the agent or a `Host`. Thus a test can build a
provider, or run a step with its checks, through the registered definition, with
a `Host` of its own.

## The test kit

`extensiontest.Check(t, b)` fails a test with each problem of the behavior `b`:

- each rule of the definition that `b` breaks, as `osapi dsl behavior validate`
  finds it
- each example and each refusal that does not hold on the fake host, on each
  platform of `b`
- a direct call of a method of a behavior that `b` requires

`extensiontest.Problems(b)` returns the first two as sentences. A behavior that
is not registered is one problem. The fake host is the host of the examples of
`internal/behavior/behaviortest`: a filesystem in memory, and a record of each
program that a provider runs. Each example says what the host has before, and
what the example changes.

`behavior.Provider(b, h)` builds the provider of `b` on `h` as `h` gives it. The
builder gets the settings and the required providers of `h`. Thus a test of a
provider gives mocks of the required ones. `behavior.Build(b, h)` builds it as
the agent does: with the settings of `b`, after the provider of each behavior
that `b` requires.

`extensiontest.ReadsThroughRunCmd(m)` makes each `RunReadCmd` of the mock `Exec`
`m` answer what its `RunCmd` answers. A provider reads a fact with gohai through
`h.Sources()`, which runs `RunReadCmd`. Thus a test sets only the `RunCmd` of
each program.

`extensiontest` is a package of its own, as `net/http/httptest` is. Thus a
binary does not link the code of the tests.

## A name with a dot

An extension names its part `<vendor>.<name>`, with one dot. A built-in name has
no dot, so the two cannot clash. The name rule of
`osapi dsl behavior|endpoint|reconciler validate` takes one dot between two
words of lowercase letters and digits. The name of a reconciler can also have a
hyphen after the dot. Each DSL refuses a vendor with the name of one of its
built-ins. The tests over the registered built-ins in `internal/behaviors/all`,
`internal/controller/endpoints/all` and `internal/reconcilers/all` fail on a
dot.

The dot stays in each name that can hold it, because a path segment names one
resource ([ADR 0038](../../adr/0038-dotted-names.md)). A dot is an unreserved
character of a URI (RFC 3986), and a route `/acme/hello` would make a level
`/acme` that no request can get:

| Name                        | For `acme.hello`                                                 |
| --------------------------- | ---------------------------------------------------------------- |
| Route of a behavior         | `/api/node/{hostname}/acme.hello`                                |
| Route of a group            | `/api/acme.hello`, after the prefix of the group                 |
| Permission                  | `acme.hello:read`, `acme.hello:write`                            |
| Command                     | `osapi client node acme.hello get`, `osapi client acme.hello`    |
| Setting                     | `behaviors.acme.hello.<key>`, `OSAPI_BEHAVIORS_ACME_HELLO_<KEY>` |
| Setting of a group          | `controller.endpoints.acme.hello.<key>`                          |
| Run name and step link      | `acme.hello.get`, `/behaviors/acme.hello#get`                    |
| Go name                     | `AcmeHello`, `acmeHelloGetCmd`, the operation `GetAcmeHelloList` |
| Key of the reconcile bucket | `status.acme_tick` of the reconciler `acme.tick`                 |

A Go name has no dot. `TypeName`, the operation ID of a group and the variables
of the CLI drop it and title each word. A job operation is the name of the
behavior, a dot and the method. A method name has no dot. Thus the agent,
`osapi client job retry` and the step link of the UI cut the operation at the
last dot. `behavior.SplitOperation` is the inverse of `Operation`.

A name that cannot hold a dot maps it to `_`, which no name has, so the map has
an inverse. A key of the reconcile bucket of NATS cuts at a dot, so the name of
a reconciler is one token there: `lease.acme_tick` and `status.acme_tick`. The
bucket name of NATS takes no dot either. An endpoint group of an extension has
no bucket of its own yet
([What an endpoint group uses](extensions.md#what-an-endpoint-group-uses)).

## The catalog

The kit is part of the SDK. Thus each of its names is in the catalog of
`osapi sdk`, as each type and each service is
([The SDK describes itself](sdk.md#the-sdk-describes-itself)).

- `extension.Packages()` is each package of the kit, with its doc, and each
  exported name with its kind, its declaration and its doc. The SDK generator
  writes it in `pkg/sdk/extension/packages.gen.go`.
- `osapi sdk list` has a row of kind `package` for each package.
- `osapi sdk get --name behavior` prints each name of the package. The import
  path is a name too.
- `osapi sdk spec get` has the section "Extension kit".
- `osapi sdk validate` fails a package or a name with no doc. It also fails a
  name that names an internal type, and a package of the kit in the wrong list
  ([The rules of the SDK](sdk.md#the-rules-of-the-sdk)).

The `osapi-sdk` skill names each package, and sends an agent to
`osapi sdk get --name <package> --json`. `TestSkillsTeachTheSDK` fails when the
skill does not name a package of `extension.Packages()`. `internal/dslcheck`
reviews each string in the API of the kit, as it reviews the internal DSLs.

## Registration

`Register` of each package forwards to `RegisterBy` of the internal registry,
with the package that called the kit. Thus the error of a second registration of
a name names the two packages of the author, not the kit.

The variable of a part of the kit has the type of the kit. Thus the code that
osapi generates for a built-in finds its definition by its name:

- the handler of each route of a behavior calls
  `dispatch.Run(ctx, d, dispatch.Lookup("timezone"), ...)` of `runtime/dispatch`
- the routes and the commands of an endpoint group take
  `endpoint.Lookup("cluster")` of `runtime/endpoint`

The agent gives a reconciler of the kit its step through the internal
definition, which it finds by the name of the reconciler.

A name that nothing registered is a mistake in the build, not a panic.
`dispatch.Run` answers an internal error. `server.Serve` and the `AddCommands`
of the CLI report it to wiring, which stops the start of the controller or of
the CLI.

## A behavior that a behavior requires

An extension cannot import an internal package of osapi, and an extension does
not have to import the package of a different extension. A behavior of the kit
is the exception: its package is in the kit
([The behaviors of the kit](#the-behaviors-of-the-kit)). Thus a behavior names a
behavior that it requires by its name, with `Lookup`, in a package variable:

```go
var Behavior = behavior.Register(behavior.Define(
	"acme.a", "The greeting of the host",
	behavior.Node,
	behavior.Requires(behavior.Lookup("acme.b")),
	behavior.UsesSteps(behavior.Lookup("acme.b"), "write"),
	behavior.Platform(behavior.PlatformLinux, newLinux),
	...
))
```

Go starts a package that does not import a different one in the order of their
import paths. Thus `github.com/acme/...` starts before
`github.com/osapi-io/osapi/...`, and the package of the name can register its
behavior after the lookup. `Lookup` gives a reference by the name. The start of
each binary of osapi resolves each reference, after each package registered its
behaviors. `wiring.Take` runs the check `behavior.Resolve`. The start stops with
each name that no package registers:

```text
behavior "acme.a" requires "acme.b", which no package of this binary registers: build the binary with the extension of "acme.b"
```

`extensiontest.Check` and `Problems` resolve the names first in the same way.
`Call`, `Build` and `Provider` find the registered behavior of a reference when
they run.

`TestExtensionChain` of the kit gives two behaviors of extensions, `acme.a`,
which requires `acme.b` and names it before `acme.b` registers. It shows that
the chain of a built-in holds for them:

- the record of the job has the call of `acme.b` under the call of `acme.a`
- the builder of `acme.a` gets the provider of `acme.b`
- `behavior.Granted` of `acme.a` has `acme.b`, and the steps that the broker
  grants have the step of `acme.b` that `UsesSteps` names, and no other
- the policy of the agent has what `acme.b` declares, with `behavior acme.b` as
  its source

`TestLookup` of the kit shows the start that stops when no package registers the
name.

## The behaviors of the kit

The behaviors that the built-ins of osapi require are in the kit, under
`pkg/sdk/extension/behaviors`: `managedfile`, `object` and `netconfig`.
`osapi dsl chain spec get` lists them under "Behaviors that others require".
Each package has the `Behavior`, its `Provider`, its methods and their types.
Thus a behavior of an extension requires and calls one with its types, as a
built-in does:

```go
var Behavior = behavior.Register(behavior.Define(
	"acme.hello", "The greeting of the host",
	behavior.Node,
	behavior.Requires(managedfile.Behavior),
	behavior.Options(managedfile.Steps(false, "/etc/acme/hello")...),
	...
))

func newLinux(h behavior.Host) (Provider, error) {
	files := behavior.Require[managedfile.Provider](h, managedfile.Behavior)
	...
	return &linux{files: managedfile.Through(files, h, "acme.hello")}, nil
}

result, err := behavior.Call(ctx, managedfile.Behavior, managedfile.Update, l.files,
	managedfile.UpdateInput{Path: "/etc/acme/hello", Content: text, Mode: "0644"})
```

`managedfile.Steps` declares the privileged steps that write the paths of the
behavior, and `Through` gives the provider that writes through them.

The three packages move whole
([ADR 0034](../../adr/0034-extensions-import-sdk.md)). The directory is
`behaviors`, as `internal/behaviors/<name>` is each behavior, because behaviors
and chains are the parts of osapi. The words are behavior and chain, not
"building block". The implementation of each behavior stays in the package of
its types, because `Steps` names its write step and `Through` takes its
provider. The built-in behaviors import the same path. Each declaration of the
three packages names only types of the kit. `NewDebian` and `Settle` of
managedfile take the `FileState` of the kit, and the checkpoint step of
netconfig is not exported. Thus `sdk-gen-check` finds no internal type in them.
The catalog lists each package, and `behavior-cover-check` holds each to 100%.

A behavior of osapi that is not in the kit, such as `user` or `service`, stays
internal. An extension names one with `Lookup`, and cannot call its methods.
"Not supported yet" of the chain spec says so. The sample of
`extension-generate-check` has a behavior that requires managedfile and calls
`managedfile.Update`.

## Audit and spans

Each part of the kit is the internal definition, so it writes the audit entries
and makes the spans of the internal DSL. The kit adds no path:

- A route of a behavior or of a group goes through the audit middleware of the
  controller, which writes one entry for each request. It goes through the spans
  of the endpoint server too.
- A method of a behavior makes the span of `dispatch.Run` on the controller and
  the spans of the job on the agent.
- A run of a reconciler makes the spans of the manager.
- A typed step sends the request of a route, so the request gets the audit entry
  and the spans of the route. The step is a task of the plan of
  osapi-orchestrator.

The tests of these paths pass with no change after each move of a built-in:
`internal/controller/audit_public_test.go`,
`internal/behavior/dispatch/dispatch_public_test.go`,
`internal/controller/endpoints/cluster/methods_public_test.go` and
`internal/reconciler/manager_public_test.go`. The routes, the commands and the
spec of a built-in do not change when it moves: `behavior-gen-check`,
`cli-docs-gen-check` and the golden file of `internal/apicontract` pass.

## The built-ins on the kit

Each built-in behavior, endpoint group and reconciler is written on the kit, and
each scaffold of `osapi dsl behavior|endpoint|reconciler create` writes on it.
The built-in sink types, `webhook`, `syslog` and `otlp` in `internal/sinks/`,
are written on `sink` of the kit. `osapi extension create --kind sink` writes on
it too. The built-in vault type `nats`, in `internal/secret/vault/natsvault/`,
is written on `vault` of the kit, and `osapi extension create --kind vault`
writes on it. The migrations of osapi, in
`internal/behaviors/install/migrations/`, are written on `migration` of the kit.
`osapi extension create --kind migration` writes on it too, with the migration
in the file of its number and its test beside it. The code of osapi finds each
part of the kit by its name ([Registration](#registration)).

The catalog group reads the internal registry of each group, and the install
behavior reads the internal registry of each behavior. Each is a part of osapi
that describes or installs osapi, not a part that an extension writes.

The policy of the agent reads what each behavior declares: `Runs`, `Writes` and
`ReadsFiles`
([The policy of the agent](security-policy.md#the-policy-of-the-agent)). The
tables of labels of `internal/securitypolicy` are by path and by program, not by
behavior. Their registration by an extension is osapi-io/osapi#2343.

## What this page does not cover

- `osapi extension`, the checks of a fleet and the kill switch
  ([Extensions](extensions.md)).
- A reconciler as a part of an extension (osapi-io/osapi#2349).

______________________________________________________________________

Written from `pkg/sdk/extension/`, `internal/sdk/gen/kitdoc.go` and
`internal/sdk/sdkspec/`.
