# gohai

gohai collects system facts. It is an SDK first, which you import at
`pkg/gohai`. It also ships a CLI over the same collectors. The entry point of
the CLI is `main.go`, and its commands are under `cmd/`. The first sentence of
its README calls it SDK first. Thus its consumers are programs, not people. A
program that depends on a shape with no documentation breaks without a signal
when the shape changes.

Each fact is one collector package under `pkg/gohai/collectors/`, and each
collector has one category. `ls pkg/gohai/collectors` lists them.

## Where it sits

gohai is the read layer of osapi. What osapi detects or reads on a host comes
from gohai. A read that osapi needs and gohai lacks goes into gohai.
[How they fit together](../../ARCHITECTURE.md) has the decision and where the
move is now. For the family of a host, osapi imports gohai, and its other reads
follow.

One more connection exists, and no `go.mod` records it. The build of gohai gets
the `go`, `just` and `md` modules from `osapi-justfiles` with a shallow
`git clone`. Thus a change there gets to the next CI run of gohai.

## Read about it

| Subject                                        | What it answers                                                                                     |
| ---------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| [How a collector gathers facts](collectors.md) | The sources a collector reads through, what it reads, what a field is called, and `gohai collector` |

## The package layout

The library is `pkg/gohai`, an SDK with only the parts that a caller uses. Its
private support is in `pkg/gohai/internal/`, which a program outside gohai
cannot import. The CLI is a consumer of the library. The top-level `internal/`
holds only code of the CLI, and no program calls the CLI.

| Package                    | Public | What it has                                                                            |
| -------------------------- | ------ | -------------------------------------------------------------------------------------- |
| `pkg/gohai`                | yes    | `New`, `Facts` and the options                                                         |
| `pkg/gohai/collector`      | yes    | The collector contract, its errors, `Family`, and `New[T]`, which makes each collector |
| `pkg/gohai/collectors/...` | yes    | One package for each built-in collector: its typed `Info`, and its `Key`               |
| `pkg/gohai/source`         | yes    | The sources that a collector reads through                                             |
| `pkg/gohai/sourcetest`     | yes    | The fake host of a collector test, with no testify and no gomock in its API            |
| `pkg/gohai/extensiontest`  | yes    | `Check`, which checks an extension against its rules in its own test                   |
| `pkg/gohai/validate`       | yes    | The embedded JSON Schema of the facts, the schemas of extensions, and `JSON`           |
| `pkg/gohai/ocsf`           | yes    | The conversion of the facts to OCSF                                                    |
| `pkg/gohai/xbuild`         | yes    | `Build`, which builds a binary of a program with extensions compiled in                |
| `pkg/gohai/internal/...`   | no     | The engine, the source wiring, the mocks, the generators, and the shared code          |
| `cmd`                      | no     | The CLI commands                                                                       |
| `internal/...`             | no     | The CLI: its output, the catalogs, the specs and rules, and the skills                 |

No public signature has a type of a library outside the standard library, avfs
and gohai. Thus a change of `santhosh-tekuri/jsonschema` or of gomock is not a
change of the SDK.

## The collector contract (`pkg/gohai/collector`)

`collector.New` makes each collector: each built-in, and each extension. It
takes the name, the category and the function that reads the fact. Options give
the rest. It returns a `*collector.Of[T]`, which is the collector and the typed
key of its fact. Each built-in package exports it with the name `Key`:

```go
var Key = collector.New(
    "dmi",
    collector.CategoryHardware,
    collect,
    collector.OptIn(),
    collector.Privileged(needs, without, collector.StatusOK),
)

func collect(
    ctx context.Context,
    src source.Sources,
    prior collector.FactReader,
) (*Info, error)
```

The author writes a function that returns a `*Info`. The compiler refuses a
function that returns a different type. A built-in gives `src` to the variant of
its family, which `collect` selects. `Key.NewWith(src)` builds the collector on
the host of `src`. That is a `collector.Collector`, the interface that the
registry runs. It has six methods, and nothing more:

```go
type Collector interface {
    Name() string
    Category() Category
    DefaultEnabled() bool
    Dependencies() []string
    Privilege() Privilege
    Collect(ctx context.Context, prior FactReader) (any, error)
}
```

`Collect` returns the fact as an `any`, because Go has no generic method on an
interface. Thus the registry holds each fact as an `any`. The type is checked at
the boundaries: the collect function returns a `*Info`, and `Key.From` gives a
`*Info` back. A program that runs one collector with no `gohai.New`, such as
osapi, uses `Key.Collect(ctx, src, prior)`, which gives the `*Info` with no type
assertion. The collector of `Key.NewWith` runs through it, so the two cannot
differ.

What `Collect` returns sets the status of the collector in the facts. The status
is in `_status` of the output, and in `Facts.Status`:

| `Collect` returns        | Status        |
| ------------------------ | ------------- |
| the fact and no error    | `ok`          |
| nil and no error         | `absent`      |
| nil and `ErrUnsupported` | `unsupported` |
| nil and an error         | `failed`      |
| the fact and an error    | `partial`     |

`absent` means that the host has nothing to report. `unsupported` means that the
platform has nothing to read, such as the macOS variant of a Linux-only
collector. Neither is an error of the run, and neither goes into `_errors`. A
`partial` collector keeps what it read before the error, and its error goes into
`_errors`. Thus one failed read does not remove the other facts of a collector.
`StatusOf` in `collector.go` makes this decision, and `Absent` tells a source
that is not on the host from a read that failed.

Two more parts keep the status correct. The collector that `New` makes changes a
nil `*Info` to an untyped nil. A typed nil `*Info` in an `any` is not nil, so
without this change the output has a `null` fact. `Cancelled` in `collector.go`
tells a read that stopped because the run was cancelled or ran out of time. Then
the collector gives no fact, also when earlier reads worked, because the run did
not finish.

`collector.OptIn()` keeps a collector off until a caller asks for it: its
`DefaultEnabled` is false. A default run has 21 of the 65 collectors, and the
`DEFAULT` column of `gohai collector list` names them. The large and privileged
collectors are off, such as ssh host keys, the full package inventory and the
full service list. Each cloud collector, and many hardware and Linux collectors,
are off too. A collector that is off still runs when a selected collector
depends on it, such as `dmi` for `ec2`. No default collector depends on a
collector that is off, so a default run has 21 statuses. A consumer who expects
a collector that is off gets nothing and no error.

The category is one of ten values. Constants close the set. A convention does
not.

```
system  hardware  network  cloud  virtualization
security  software  users  linux  misc
```

One or more collectors use each of the ten. To add an eleventh, add a constant.
Do not give a new string.

### Dependencies between collectors

`collector.DependsOn(dmi.Key)` declares what must run first. It takes keys, not
names, so the compiler checks each dependency. A cycle of package variables is
an initialization cycle, which the compiler refuses too. The option keeps the
name of each key, which the registry uses. The collect function reads the fact
of a dependency from `prior` with the same key. `dmi.Key.From(prior)` is a
`*dmi.Info`, and the compiler checks the type. A key of the wrong collector does
not compile, and no read uses a string. `From` gives nil when `prior` has no
fact of the collector.

`prior` is a `collector.FactReader`, as `*gohai.Facts` is. Thus a test gives a
collector the facts of its dependencies as `&gohai.Facts{DMI: &dmi.Info{}}`.
`From` gives an error only for a fact that is not a `*T`, or for JSON that does
not decode as a `T`. The prior of a run holds the `*T` that each collect
function returned.

`prior` has each declared collector that returned a fact, with the status `ok`
or `partial`. A declared collector that is `absent` or `unsupported` is not in
`prior`, and the dependent runs without it. A declared collector that `failed`
stops the dependent: it does not run, its error wraps `ErrDependencyFailed`, and
its status is `failed`. Thus the dependents of that dependent do not run either.

`prior` has each collector that finished before this one started. Thus it
**can** also have collectors that you did not declare. An undeclared collector
is in `prior` only when it finished first, and that can change from one run to
the next. Declare what you read.

## The registry (`pkg/gohai/internal/registry/registry.go`)

The registry is the engine of `pkg/gohai`, and only `pkg/gohai` uses it. It has
seven exported functions, and nothing more.

```
NewRegistry  Register  Get  Names  NamesInCategory  SelectedWith  Run
```

`Names` and `NamesInCategory` return sorted names. `Register` refuses an empty
name and a duplicate name. `Run` gives each collector the facts of the
collectors that finished, by name, as its `prior`.

`Run` takes `Hooks`, with three optional callbacks. `OnError` gets the error of
each collector that failed or was partial. `OnComplete` gets the time of each
collector. `OnStatus` gets the status and the error of each collector that ran,
or that a failed dependency stopped. A collector that panics gives a
`*collector.PanicError`, which has the stack. Thus one collector does not stop
the process that runs gohai.

The registry adds the declared dependencies of each requested collector
(`expandWithDeps`). It starts a collector when each of its dependencies has
finished. It does not wait for a level of collectors to finish. Thus a dependent
does not wait for a slow collector that it does not need. Collectors with no
path between them run at the same time.

`topoLevels` finds a dependency cycle and the collectors with no dependency,
which start first. It does not set when the other collectors start.

The order comes from `Dependencies`. It never comes from the order of
registration or of the request. Thus a caller cannot put work in order with the
order of a list. After a context is cancelled, no collector starts, and `Run`
returns the facts that finished with the error of the context.

The `Facts` struct in `pkg/gohai/facts.go` is the one list of the collectors.
`pkg/gohai/internal/gen` reads it and writes `pkg/gohai/builtins.gen.go`, which
holds the registration of each collector package and the cases of `Facts.set`.
It also writes `internal/catalog/builtins.gen.go`, the same list for the CLI,
which cannot import `pkg/gohai/internal`. Thus a registration, a `Facts` field
and a `set` case cannot disagree. To add a collector, add its field to `Facts`
and run `just generate`. Do not edit `builtins.gen.go`, because the next
`go generate` writes over it.

`registerBuiltins` returns the error of a collector that does not register, and
`gohai.New` returns it. `TestBuiltinCollectors` in `pkg/gohai` checks the lists
that the generator does not write. It fails when a collector has no `Facts`
field that `Facts.set` fills, or when a field of `Facts` has no collector.
Likewise it fails when a collector has no schema property or no page under
`docs/collectors`. It also fails when a source field of a collector does not get
the source that the caller gave.

## The SDK API (`pkg/gohai`)

A program uses `New` with options such as `WithCollectors` and `WithSources`,
then `Collect`, which returns `Facts`. `Facts` has a typed field for each
collector, `Gohai` (`_gohai`), `Errors` (`_errors`), `Status` (`_status`) and,
with `WithTimings`, `Timings`.

`New` returns an error when the caller disables a collector that a selected
collector depends on, directly or through a different dependency. The registry
adds each dependency to a run, so without this error the disabled collector
runs. The error names the two collectors, and tells the caller to enable the
first or to disable the second too. Thus
`gohai collect --no-collector.machine_id` fails, because the default `shard`
depends on `machine_id`.

`Facts.Err(name)` returns the error value of a collector, and `Errors` has its
text. `Err` is not nil for each collector with the status `failed` or `partial`.
For a collector that panicked, or whose dependency panicked, the error is a
`*collector.PanicError`, with the stack. Use `errors.As` to get it. `Facts` that
a caller reads back from JSON have only `Errors`, so `Err` is nil for them. When
the context is cancelled, `Collect` returns the error and the `Facts` of the
collectors that finished.

`New` takes one option type, and each option has a meaning for it.
`WithCategory` takes `collector.Category` values.

The description of each collector is not in the SDK. `internal/catalog` has it.
`Specs`, `Spec`, `Field` and `Reads` give its fields, how a caller builds it and
what it reads on each platform. `Registry` gives the sorted names and the
categories, for the flags of the CLI. A program gets the same output from the
command, which it mounts with `cmd.NewCollectorCommand(path)`.

`internal/spec` holds what each command group tells an author or an agent, as
`internal/guide` of osapi does. The collector group and the extension group each
declare two things one time: a `Spec` and `Checks`. The `Spec` has the terms of
what the group describes. `Checks` has each rule with its fix. `spec get` prints
the `Spec`, and the help and the problems of `validate` read the `Checks`. Thus
the rules come from the binary, not from a page or a skill.

Each collector package exports its `Info` and its `Key`, which `collector.New`
made. Its variants, such as `linux` and `darwin`, are not exported. A test
builds each variant with `Key.NewWith` and the family of its OS.

## Extensions

An extension is a collector in a Go module outside gohai, such as `acme.raid`.
Use an extension for a fact that only one program needs. A fact that each host
has is a built-in collector in gohai.

An extension is Go code that a binary compiles in. Go cannot load a module into
a binary that runs. Thus there are two ways to get an extension into a binary:

- A program imports the module of the extension.
- `gohai xbuild --with <package>[@<version>|=<dir>]` builds a gohai binary with
  it, as `xcaddy` builds Caddy. It writes a `main.go` that runs the `main` of
  gohai, an `extensions.go` that blank-imports each package, and a `go.mod`.
  Then it runs the `go` command on `PATH`: `go mod tidy` and `go build`. A
  `--with` of the gohai module sets the gohai that the binary builds from.
  `go get` cannot fetch the version of a development or snapshot build of gohai,
  so that build needs a `--with` of a checkout of gohai. A `replace` in the
  `go.mod` of an extension does nothing, because Go reads `replace` only in the
  main module. `--dir` keeps the source of a build that failed.

A design ([Extensions in osapi](../osapi/extensions.md)) has osapi use them:
`osapi xbuild` builds an osapi binary with them, and its agent keeps each fact.
The two commands use one builder, `pkg/gohai/xbuild`. Its options include the
module of the program and its `main.go`.

Nothing loads at run time, so gohai needs no plugin protocol, no signature and
no allowlist. An extension is trusted as each Go dependency is: by the person
who adds it to the build, and by `go.sum` and the checksum database.

### Write and register it

`collector.New(name, category, collect, opts...)` makes an extension, an
`*Of[T]`. `collect` is a `func(ctx, src source.Sources, prior) (*T, error)`.
Thus `T`, the type of the fact, comes from the function. The compiler refuses a
function that returns another type. Each exported field of `T` has a `json` tag
and a `doc` tag, such as `json:"disks" doc:"The number of disks in the array."`.
`gohai extension get` reads the fields by reflection in a built binary, and a
binary has no comments. Thus the doc is a tag and not a comment. A built-in
field has no `doc` tag: the page of its collector describes it. The function
reads the host only through `src`. gohai sets no field of the extension by
reflection. `collector.OptIn()` and `collector.DependsOn(...)` change its
default and its dependencies. The option `collector.ContentReads(...)` gives
what the extension reads only on a host with content. The option
`collector.Network(what)` gives what it reads over the network. The policy of
the osapi agent comes from these reads
([The reads of a host with content](collectors.md#the-reads-of-a-host-with-content)).

The `init` of the package of the extension calls `gohai.Register(ext)`. Then
each `gohai.New` of the binary has the extension, and the CLI lists, collects
and validates it. `Register` is the one global state of gohai, as `sql.Register`
is the one of `database/sql`. An import that registers is how a binary gets a
module that no code names. `Register` runs in `init`, so it returns no error,
and gohai code does not panic.

`gohai.New` checks each registered extension, and returns the error. For a nil
extension, and for two registered extensions with one name, the error names
`gohai.Register` as its cause. An example is two modules that use one name.
`gohai.WithExtension(ext)` adds an extension to one `Gohai` only. An extension
that both register adds one time.

The name is in lower case and has one dot. A built-in name has no dot, so the
two cannot meet.

`gohai.New` refuses a nil extension, a name of another form, and a category that
is not a `collector.Category` constant. It also refuses a nil collect function,
and a name that is already registered. It also refuses a dependency that is not
registered, a dependency on the extension itself, and a dependency cycle. Thus
`Collect` does not find these errors after it started, and it does not lose the
facts of the other collectors. The `Extension` interface has an unexported
method, so only an `Of` that `New` made is one.

### Read its fact

A caller reads the fact typed, through the extension:
`info, err := raid.From(facts)`. `From` gives nil and no error when the facts
have no fact of the extension. It gives an error when the fact does not decode
as a `T`. `From` reads by a `collector.Key`, and only `New` makes a key. Thus no
caller reads the fact of an extension by a string. `From` also reads facts that
come back from JSON.

`From` reads a built-in fact the same way: `dmi.Key.From(facts)` is the
`*dmi.Info` of `facts.DMI`. `Facts` keeps the fact of an extension as JSON. Thus
`From` gives a copy of the fact of an extension, after a JSON round trip. This
is also true in the process that ran it. A field with the tag `json:"-"` comes
back empty, and a `time.Time` loses its monotonic clock reading.

`From` decodes as `encoding/json` does. A field of the JSON that `T` does not
have is ignored. A field of `T` that the JSON does not have stays zero. Thus an
extension with a different `T` over the same name reads that fact with no error,
and gets zero values. The guard is the name: `gohai.New` refuses two extensions
with one name, so a run has one `T` for each name.

A program that has only the extensions of `gohai.Extensions`, and not their
types, reads each fact typed with `Decode`. Each `collector.Extension` has it.
`e.Decode(data)` decodes the JSON of the fact with the code of `From`. It gives
the `*T` in an `any`. The agent of osapi reads the fact of each extension of its
build with it. Thus it does not decode into `FactType()` with its own code.

The built-ins keep their typed fields of `Facts`. The JSON of `Facts` has the
fact of an extension at the top level, under its name, next to the built-ins. A
fact that does not encode is the error of its extension, with the status
`failed`. When a caller decodes a second document into the same `Facts`, it has
only the extension facts of that document.

### Learn it and check it

Extensions describe themselves as the collectors do, with the four commands of a
part that describes itself, each with `--json`. A binary that has the extension
runs them:

| Command                                         | What it does                                                                              |
| ----------------------------------------------- | ----------------------------------------------------------------------------------------- |
| `gohai extension list`                          | Lists the extensions of the binary: kind, module and module version                       |
| `gohai extension get --name <name>`             | Shows the fact type, each field with its type and doc, and what it reads on each platform |
| `gohai extension spec get`                      | Prints each part of an extension                                                          |
| `gohai extension validate [--schema]`           | Checks each extension and each schema file, prints each fix, and exits 1                  |
| `gohai extension create --name <vendor>.<name>` | Writes a module, and runs `go mod tidy` and `go tool gohai skill install`                 |

The rules of an extension are `extensiontest.Rules`, and
`extensiontest.Problems` applies them. They are the checks of `gohai.New`, and
four more. The extension says what it needs privilege for. Each read of
`collector.ContentReads` has a form that a policy can allow. The fact is a
struct that has a JSON Schema. Each exported field, also in an embedded or a
nested struct, has a json tag that is not `json:"-"`. The reason is that `From`
gives the fact after a JSON round trip. Each field that `gohai extension get`
lists has a `doc` tag that is not empty. A program that lists the fields, such
as osapi with its fact keys, then has a description of each field from gohai.
`gohai collector validate` applies the same rule to each built-in collector.

Two rules are about the code of the extension, and
`extensiontest.SourceProblems` checks them. The first rule is that the code has
no `panic` and no helper that panics. The second rule is that the code has no
read of the host around `src`. Examples are a file read of `os`, `os/exec`, a
client of `net/http`, a lookup of `net` or `time.Now`. It loads the code with
`go/packages` and resolves each name with `go/types`. Thus a parameter called
`time` is not a problem, and a dot import of `os` is.

The rules are in the public `extensiontest` package so that the test of an
extension checks them too. `extensiontest.Check(t, ext)` fails the test with the
fix of each rule that the extension breaks. `go test` runs a test in the
directory of its package. `Check` reads the code of that package, and of each
package of the same module that it or its tests import. It gives the file and
line of each problem.

`go list` picks the files. Thus a file that a build constraint leaves out, a
package `main`, a test file and generated code are not read. Thus `go test`
fails on a `panic` also when the module changes its lint config. Package `gohai`
keeps only `Register`, `Extensions`, `BuiltinNames` and `ExtensionModules` for
extensions, so the SDK that runs facts stays small. `internal/spec` gives the
CLI the same rules. `cmd.NewExtensionCommand(path)` is exported, as
`cmd.NewCollectorCommand` is.

The binary has its skills. `gohai skill list|get|install` serves them, as
`osapi skill` serves the skills of osapi. `install` writes them into a
repository for Claude Code or Codex, and the gohai section of `AGENTS.md`
between markers. For Claude Code, it also writes a section in `CLAUDE.md` that
imports `AGENTS.md`, unless `CLAUDE.md` already imports it. The section names
the commands, the skills and the gate, and copies no rule. It has no version,
because `go.mod` has it. `install --check` changes no file, lists each managed
file that is not current, and exits 1 when there is one. The `gohai` skill
teaches the reads, and the `gohai-extension` skill teaches an extension. Each
skill sends the agent to the commands, and copies no rule.

The name of each skill starts with `gohai`, because `osapi skill install` writes
its skills into the same directory. A skill of gohai with the same name as a
skill of osapi replaces that skill, and nothing tells the user. A row of
`TestCatalog` in `internal/skills` fails when the name of a skill does not start
with `gohai`.

### Start a module

`gohai extension create --name <vendor>.<name>` writes a module that an agent
can work on. Then `go test ./...` passes with no change. The `go.mod` of the
module has gohai as a tool, so `go tool gohai` runs the gohai that the module
requires. The rules, the skills and `xbuild` then agree with `go.mod`, and no
gohai on `PATH` is necessary. To upgrade gohai, a person changes its version in
`go.mod`.

The files come from `internal/skeleton/template/`. It is a directory of files
that [gosod](https://github.com/leaanthony/gosod) renders with Go
`text/template`. The data are the name, the module, the package and the Go name
of the extension. They also have the gohai version, or a `replace` for a
checkout. The Go files of the template end in `.tmpl`, so the gohai module does
not build them.

Each file has one of three owners:

| Owner   | Files                                                                                       | What create does                                             |
| ------- | ------------------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| author  | `go.mod`, the extension and its test                                                        | Writes them. Refuses, and writes nothing, when one is there. |
| seeded  | `README.md`, `AGENTS.md`, `.golangci.yml`, `.gitignore`, a CI workflow, a Dependabot config | Writes each one that is not there. Keeps the others.         |
| managed | The skills, and the gohai sections of `AGENTS.md` and `CLAUDE.md`                           | `go tool gohai skill install` writes them.                   |

Thus create also works in a repository that has its own `README.md` or
`AGENTS.md`. After it writes the files, create runs `go mod tidy` and
`go tool gohai skill install --tool claude --tool codex` in the module. Thus the
gohai of `go.mod` writes the managed files. The CI workflow of the module runs
`go test ./...`, golangci-lint and `go tool gohai skill install --check`.
`TestCreateBuildsAndTests` in gohai runs create with the `go` command. Then it
runs the commands that a person runs next and each step of the CI workflow, with
no change to the module.

create refuses a name whose Go package does not build or cannot be imported.
Such a name is a keyword, a name that Go declares, `main` and `init`, and a name
that the code of the template already has. The CI workflow of the template pins
its actions and golangci-lint. `TestTemplatePinsAgree` wants them to be the pins
of gohai, and Dependabot bumps the actions of the template with those of gohai.

### Its schema

The embedded schema of `pkg/gohai/validate` has no extensions. It accepts each
value under a key of the form `<vendor>.<name>`. A binary that has an extension
checks its fact with `gohai validate`, against the schema of the extension.

A binary that does not have the extension compiled in can check its fact only
from a schema file. `validate.WriteExtensionSchema` writes the schema of `T` to
`<vendor>.<name>.schema.json`. `gohai validate --schema <path>` reads those
files, from a file or a directory, and you can give the flag more than one time.
`validate.WithExtensionSchemas` gives `validate.JSON` the same check.

With an extension in the binary, the flag or the option, each extension fact
must agree with the schema that has its name. An extension fact with no schema
is an error. The error names the file that the fact needs. When `_gohai` of the
document lists the extension, it also names its module and module version:
`acme.raid: no extension schema: acme.raid.schema.json of github.com/acme/gohai-raid v1.2.0`.
Without them, an extension fact passes with each value.

## The command line

The CLI keeps the rules of
[The command line of gohai and osapi](../../ARCHITECTURE.md#the-command-line-of-gohai-and-osapi),
and osapi is their model. The root has a persistent `-j, --json`.
`cmd.NewCollectorCommand(path)` and `cmd.NewExtensionCommand(path)` read the
`json` flag of the root that mounts them, and declare no `json` flag of their
own. Thus a program that mounts them gives them its own `-j`. osapi does this
with gohai v1.29.0 (osapi-io/osapi#2350). A command that fails exits 1, or 2 for
an error in how it ran, such as a missing required flag. With `--json`, it
writes `{"error", "reason"}` to stderr. `gohai help <command> --json` gives the
flags of a command, and for the root the contract of the errors and the exit
codes. A group refuses a word that it does not know.

The JSON of each verb is the JSON of the rules. The number of what a `validate`
checked is `collectors`, `extensions` or `facts`. `extension create` prints
`{"name", "dir", "files", "next"}`.

`gohai validate --json` checks a document of facts. The subject of a problem is
`fact`, the JSON pointer of the value that breaks the schema, such as
`/cpu/cores`. The fact of an extension fails with a `validate.ExtensionError`,
which has the name of the extension. Thus the CLI does not parse a message.

`extension create`, `xbuild` and `skill install` write files, and print a `Next`
section with the steps to run next. `--json` has them as `next`.

`gohai version` prints a table. With `--json`, it prints the keys of
`osapi version` and `extensions`. An item of `extensions` is an item of
`gohai extension list`. It has the name, the kind `collector`, the module of the
package of the extension, and the version of that module. They come from the
build information. A module of a directory has the version `(devel)`.
`gohai.ExtensionModules` gives these items, and `gohai.Version` gives the
version. A release links its version into
`pkg/gohai/internal/buildinfo.Version`, such as `v1.32.0`. Each other build has
the version of the module `github.com/osapi-io/gohai` in its build information.
That module is the main module of `go install`. It is a dependency of a program
that imports gohai, such as osapi or a binary of `xbuild`. The version is
`devel` when the build information has none, such as for `go run` in a checkout.
Thus the version of a library and of a binary has one form.

`cmd/docgen` writes a page for each command and each spec under
`docs/reference/`, from the binary. `just docs-gen-check` fails when a page is
stale. Each skill links the page of each command that it names, with a URL of
GitHub. `TestSkillsTeachEachGroup` fails when no skill names a command group.
`TestSkillsLinkTheirCommands` fails when a skill does not link the page of a
command that it names. `TestSkillsPointAtNoSource` fails when a skill names a
file of the repository.

## Output

The collectors give facts as Go values. `FromFacts` in `pkg/gohai/ocsf` changes
them to an OCSF form. It converts what gohai already collected. It is not a
second collection path.

`pkg/gohai/validate/gohai.schema.json` describes the fact output, with `_gohai`,
`_errors`, `_status` and `_timings`. `pkg/gohai/internal/schemagen` writes it
from `gohai.Facts`. Thus the next run removes a change that you make by hand.

`_gohai` tells which gohai collected the facts, and which extensions it had.
`Collect` sets it in each `Facts`. Thus a stored document of facts tells its
reader which schemas it needs. These are the schema of that version of gohai,
and the `<vendor>.<name>.schema.json` of each extension at its module version.
From it, osapi can show the gohai and the extensions of each host. The OCSF
event of `FromFacts` has the version in `metadata.product.version`.

```json
"_gohai": {
  "version": "v1.32.0",
  "extensions": [
    {
      "name": "acme.raid",
      "kind": "collector",
      "module": "github.com/acme/gohai-raid",
      "module_version": "v1.2.0"
    }
  ]
}
```

`version` is what `gohai version` prints, and each item of `extensions` is an
item of `gohai extension list`, in its order. The list has each extension of the
`Gohai`, also one that gave no fact. It is `[]` when there is no extension.

## Counting collectors

There are two numbers. Each one is correct for a different question.

**64 implemented.** `ls -d pkg/gohai/collectors/*/ | wc -l`.

**67 in the catalog.** These are the 64 implemented rows, each with a link to a
page. Three entries are deliberately not implemented: `rackspace`, `softlayer`
and `eucalyptus`. They have no link, a tombstone marker and no package.

```sh
grep -cE '^\| (\[|[a-z])' docs/collectors/README.md   # 67, both kinds of row
grep -c '^| \[' docs/collectors/README.md             # 64, the linked ones
```

That pair is in a code block, not in a table. A command with a regex alternation
cannot stay correct in a markdown table cell. The table writes a pipe as a
backslash and a pipe, and so does the alternation. Thus nothing can tell them
apart after that.

The move out of the table was not sufficient alone. The second command kept the
escape of the table and read `'^\| \['`. Basic grep reads `\|` as the
alternation operator, not as a pipe. Thus the pattern means "an empty string or
a bracket", each line matches, and it returned 180, not the count of the linked
rows. The fix is a pipe without the escape. A code block needs no escape, and
the two conventions use the same two characters for opposite meanings.

A reader who compares `ls` with the catalog, and knows only one of the numbers,
thinks that something is broken. Nothing is broken. The catalog gives the two
numbers and what each counts. It did not do this until gohai#201.

## What is in the repository

Each collector is a package under `pkg/gohai/collectors/`, with its variants for
each family and its public test suite.

## Known limitations

There are three.

**An undeclared dependency works only some of the time.** `prior` **can** have
collectors that a collector did not declare. A read of one of those works only
when that collector finished first. Which collector finishes first can change
from one run to the next, and nothing warns about it. Declare what you read.

**A default run has 21 of the 64 collectors, and says nothing about the
others.** `DefaultEnabled` returns false for the other 43. Examples are ssh host
keys, the full package inventory, the full service list and each cloud
collector. A consumer who expects one of those in a default run gets no value
and no error. Those collectors did not run, so they have no status.

**`pkg/gohai/validate/gohai.schema.json` is generated.** The next run of
`pkg/gohai/internal/schemagen` removes a change that you make by hand.

## Not covered here

What each collector reads. There are 64, and the catalog lists what each
returns. [Its own document](collectors.md) has the rule that all 64 obey. This
page does not describe the 64 instances.

Each flag of the CLI. `docs/reference/` in gohai has a page for each command.

The OCSF field mapping in `schemas/field-mapping.md`.

The test conventions of gohai. They are in its own `CONTRIBUTING.md`.

______________________________________________________________________

Written from the gohai repository.
