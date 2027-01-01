# osapi-orchestrator

`osapi-orchestrator` describes ordered work across a fleet, and runs it. It is a
Go library over the SDK of [osapi](../osapi/README.md). It has one package at
`pkg/orchestrator`, and no binary. A consumer imports it, describes what must
occur, and calls `Run`.

```go
o := orchestrator.New(url, token)

install := o.PackageCreate("_all", osapi.PackageCreateInput{Name: "nginx"})
o.ServiceRestart("_all", "nginx").After(install).OnlyIfChanged()
o.HealthCheck().After(install)

report, err := o.Run(ctx)
```

Each operation returns a `*Step`. Guards and order attach to the step. Thus the
same vocabulary works on all 100 operations.

Each operation that targets hosts is one call of the SDK, with the same name and
parameters: `PackageCreate` calls `Package.Create`, and takes its
`PackageCreateInput`. A step's host results are the SDK's rows: one for each
host, or one for each item on each host for a list.

## What it adds over calling the SDK directly

It adds four things. Without them, the library has no reason to exist.

**Order.** `After` declares that one step comes after a different step. Thus the
engine uses the declaration for the order, not the order of the calls in the
code.

**Conditional execution.** A step can depend on the result of earlier work, or
on what a host is. These are different questions with different vocabularies,
below.

**Retry.** Put `Retry` on a step. The consumer does not need a loop.

**Results from many hosts.** One step that targets twenty machines returns
twenty results. Each one succeeded, failed, changed, was skipped, found no item,
or waits for the confirm of a change, independently.

## Guards ask what happened; predicates ask what a host is

There are two kinds of condition. What each one examines separates them. People
often confuse the two.

The code and `docs/features/guards.md` call all of these "guards". This page
separates them because the two kinds fail in different ways. The code does not
separate them.

**Guards** examine earlier work. There are eight:

```
OnlyIfChanged          OnlyIfFailed
OnlyIfAllChanged       OnlyIfAnyHostFailed
OnlyIfAnyHostSkipped   OnlyIfAllHostsFailed
OnlyIfAnyHostChanged   OnlyIfAllHostsChanged
```

The variants for each host exist because a step on twenty machines has twenty
results. The cases "any host failed" and "all hosts failed" need different next
steps.

A host failed when its `Status` is `failed` or `timeout`. It also failed when it
has an `Error` and its `Status` is not `skipped`, `not_found` or `pending`
(`HostFailed` in `internal/engine/bridge.go`). A skipped host with an error is
not a failure. A `not_found` host is not a failure either: it is a read that
found no item on the host. A `pending` host ran a change that can cut it off,
such as a DNS write, and waits for the controller to confirm it. Thus
`OnlyIfAnyHostFailed` does not start for them. A host that timed out did not
answer, so nobody knows if the operation ran there.

Only a read gives `not_found`, as in the job list of osapi
([The status not_found](../osapi/job-system.md#the-status-not_found)). Each host
step has a `StepKind`, which it gives to `HostStep`:

- `Read`: a get or a list
- `Write`: a write that the runner can retry
- `UnsafeWrite`: a write that the runner retries only with `RetryUnsafe`

osapi answers a read of one host that finds no item with a 404 of the reason
`not_found`, a `client.NotFoundError` of the SDK. The step makes it one host
result `not_found`. The target is its host, and the message of the 404 is its
error. The step does not fail.

A write or an action keeps that 404 as the error of the step, because it did not
make the change. A 404 of a different reason is an error of each step. The
renderer prints `not found:` and the error, in the color of `skipped`.

A broadcast step fails when one or more of its hosts fail. The step keeps the
result of each host, so that a guard on a later step can examine them. The error
names each host that failed.

A step can have more than one guard. The step runs only when each guard returns
true, and the first guard that returns false gives the skip reason. After a
dependency fails, the engine skips the step. The three failure guards are the
exception: `OnlyIfFailed`, `OnlyIfAnyHostFailed` and `OnlyIfAllHostsFailed`. A
step with one of them runs after a failed dependency, when each of its guards
returns true.

**Host predicates** examine the machine. There are ten. They get to a step
through `When` and `WhenFact`. The code counts these two methods as guards. This
page does not.

```
OS      Arch          MinMemory    MinCPU      HasLabel
Healthy FactEquals    HasCondition NoCondition MatchAll
```

```sh
grep -cE '^func \(s \*Step\) OnlyIf' pkg/orchestrator/step.go   # 8 guards
grep -cE '^func \(s \*Step\) When' pkg/orchestrator/step.go     # 2, the predicate route
grep -cE '^func \(s \*Step\) [A-Z]' pkg/orchestrator/step.go    # 16 methods on Step
grep -cE '^func [A-Z][A-Za-z]*\(' pkg/orchestrator/predicate.go  # 10 predicates
```

`MatchAll` joins predicates. `FactEquals` reads a fact that the agent collected.
Thus a step can depend on something that osapi found, not only on something that
the consumer already knew.

## The rest of the step vocabulary

`Named` gives a step a name, so that a guard and the report can refer to it. A
step without `Named` has an automatic name from its operation, such as
`get-hostname`, then `get-hostname-2`. An automatic name skips each name that a
step of the plan has. `Run` refuses a plan where two steps have the same name.

`Retry` sets the attempts. `RetryUnsafe` lets a step whose operation is not
idempotent run again. `OnError` and `ContinueOnError` decide if a failure stops
the plan, or if the engine records it and continues. A retry is separate from
the error strategy: a step can retry, and then continue the plan when its last
attempt fails. `WhenFact` takes the `AgentList` step and makes the step run
after it. `Step` has sixteen methods.

When a step fails, `Run` returns the report with the error. The steps that did
not run are in the report as skipped, with the reason `plan stopped`. The error
names each step that failed in its level. Only a plan that is not valid, such as
one with a cycle, gives no report.

## One constructor for each host step

`HostStep[In, P, Out]` in `pkg/orchestrator/ops.go` makes each step that targets
hosts. A built-in operation and a method of an extension use it in the same way:

```go
func (o *Orchestrator) HostnameUpdate(target string, input osapi.HostnameUpdateInput) *Step {
	return HostStep(o, "update-hostname", Write, target, input, o.Client().Hostname.Update)
}
```

The last argument is a `HostCall[In, P, Out]`. It has the signature of a method
of a service of the SDK:

```go
func(ctx context.Context, target string, input In, params P) (*osapi.Response[osapi.Collection[Out]], error)
```

`P` is the type of the optional parameters of the call, such as
`osapi.HostnameUpdateParams`. `HostStep` sends the zero value of `P`, so that
the call waits for the rows of its hosts. A `NoWait` call gives no rows to a
step.

`osapi extension generate` writes a step function for each method of a behavior
of an extension, in `gen/step` of the extension module
([The typed steps](../osapi/extension-kit.md#the-typed-steps)). Its call is a
`HostCall` with `struct{}` as `P`, and sends its request with `o.Client()`, the
client of the plan. Thus a step of an extension gets what a built-in step gets.
It has a kind and a host result for each row. A read gets the `not_found` rule,
and an unsafe write gets the retry rule. The step gets an automatic name, and it
uses the client, the transport and the token of the plan.

`HostCall` has no client parameter, so that a method value of the SDK is a
`HostCall` with no closure. The step gets the client when the plan is built. The
engine gives each task the same client when it runs (`Plan.Client` in
`internal/engine/plan.go`). Thus `Orchestrator.Client` is part of the contract.

A call with no input, such as `c.Hostname.Get`, becomes a `HostCall` through the
unexported `noInput`, with `struct{}{}` as the input. A call whose only input is
its params, such as `c.Docker.List`, becomes a `HostCall` through the unexported
`paramsInput`. The params of the operation are its input. Thus each list takes
the params of its SDK call, such as `Match` and `Limit`. A call that takes an
input and params, such as `c.UserSSHKey.List`, goes through the unexported
`withParams`. The two command steps use `rowStep`, which is `HostStep` with a
different mapping of a row: a non-zero exit code fails the host.

## Two layers, and a plan between them

`pkg/orchestrator` is the vocabulary that a consumer writes in.
`internal/engine` runs the work. A plan is the boundary: the public package
makes a plan, and the engine runs it.

```
pkg/orchestrator/     ops.go, step.go, predicate.go, result.go, orchestrator.go, …
internal/engine/      plan.go, task.go, runner.go, bridge.go, result.go
```

**`internal/engine` imports the SDK of osapi directly**, in `bridge.go`,
`plan.go`, `retryable.go` and `task.go`. Thus the engine uses the generated
types of osapi, not an abstraction. The word `internal` controls visibility. It
does not make the engine independent.

The public package has its own result types: `Result`, `TaskResult`,
`HostResult`, `TaskStatus` and `Report`. It converts them from and to the types
of the engine. No exported name has a type of the engine. A consumer cannot
import `internal/engine`, and the docs of the package do not show its fields.

## Where it sits

It depends on [osapi](../osapi/README.md). **Nothing in the organization depends
on it.** Thus it is the only component with an incoming Go connection and no
outgoing connection.

It pins a released tag of osapi. Thus an SDK change does not get here until
somebody updates the pin. A rename in osapi passes there and fails here at the
pin update.

The generator of osapi writes `gen/step` of an extension module, which imports
this repository. osapi does not build that code. This repository builds it and
runs it, with the osapi that it pins
([The typed steps](../osapi/extension-kit.md#the-typed-steps)). Thus a change to
`HostStep` changes the generator of osapi first. Then the pin update and the
change go here in one pull request.

Its build gets [osapi-justfiles](../osapi-justfiles/README.md) through a
justfile recipe, from `main`. No `go.mod` shows that connection.

[The architecture of the system](../../ARCHITECTURE.md) shows the full
organization.

## The contract

The contract is the exported API of `pkg/orchestrator`: 22 functions, 15 types
and 129 methods. 100 of the methods are the operations. Nothing under
`internal/` is part of the contract, **also the parts that import the SDK of
osapi.**

```sh
cd pkg/orchestrator
cat $(ls *.go | grep -v _test.go) | grep -cE '^func [A-Z]'   # 22 functions
cat $(ls *.go | grep -v _test.go) | grep -cE '^type [A-Z]'   # 15 types
cat $(ls *.go | grep -v _test.go) | grep -cE '^func \([a-z]+ \*?[A-Z][A-Za-z]*\) [A-Z]'   # 129 methods
```

The types of the SDK are part of the contract. An operation takes the input of
its SDK call. A predicate takes an `osapi.AgentInfo`, a `TaskFunc` gets the
`*osapi.Client`, and a `HostCall` returns the `osapi.Response` of the SDK. A
wrapper for each type would be a second copy of the SDK with the same changes.
Thus a change of an SDK type is a compile error at the pin update, here and in
the consumer.

A host result holds its row as JSON data, and `Decode` matches the JSON names of
the fields. Decode into the type of the SDK, because that type always has the
names that the row has. A test runs each host operation against a row with fixed
JSON names. Thus a renamed `hostname`, `status` or `changed` fails the test at
the pin update.

`New` makes the client of osapi. `WithClientOptions` gives it the options of the
SDK, such as the HTTP transport and the logger:

```go
o := orchestrator.New(url, token,
	orchestrator.WithClientOptions(osapi.WithHTTPTransport(transport)))
```

Each step and `Discover` use that one client. The transport is the place to
replace the controller in a test. `pkg/orchestrator` declares no exported
interface, because the client of osapi is a struct.

## Documentation coverage is exact, and nothing keeps it that way

There are 119 pages and 87 Go files. **100 operation pages map one to one to 100
operation methods.** No page is without a method, and no method is without a
page.

A check of the headings in the two directions found this. A comparison of the
totals is not sufficient: two totals of 100 do not show that they are the same
100\. To do the check again:

```sh
# every page has a method
for p in $(find docs/operations -name '*.md' -not -name 'README.md'); do
  grep -q "func (o \*Orchestrator) $(head -1 "$p" | sed 's/^# //')(" pkg/orchestrator/ops*.go || echo "NO METHOD: $p"
done
# every method has a page
for m in $(grep -ohE '^func \(o \*Orchestrator\) [A-Z][A-Za-z]*' pkg/orchestrator/ops.go pkg/orchestrator/ops_hosts.go | sed 's/.*) //'); do
  grep -rqx "# $m" docs/operations --include='*.md' || echo "NO PAGE: $m"
done
```

It is the only documentation set in the organization where the two agree.
**Nothing enforces it.** That is the limitation below.

## How big it is

There are 100 operation methods, and 119 documentation pages for 87 Go files.

To count them, do not match on `) *Step {`. Most signatures wrap, and that
pattern returns 2.

## Known limitations

**Nothing verifies the documentation mapping.** It is true now, and a person
checked it by hand. Somebody can add the 101st operation without a page, and no
gate reports it. Thus no mechanism protects the repository with the best
documentation coverage in the organization.

## Not covered here

What each of the 100 operations does. Each has its own page under
`docs/operations/`. The shape that they share is above.

What the SDK of osapi does. [The osapi page](../osapi/README.md) covers that.

The 14 feature pages, the `dist/` build output, and the contributor conventions
of the repository.

If eight guards and ten predicates are the correct eight and ten.

______________________________________________________________________

Written from `pkg/orchestrator/` and `internal/engine/`.
