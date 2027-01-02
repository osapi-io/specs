# 0088. A workflow is a kind of osapi, and osapi-orchestrator is archived

- Date: 2027-01-01
- Status: accepted

## Context

osapi-orchestrator is a Go library over the SDK of osapi. It describes ordered
work across a fleet, with typed steps, guards, retries and a result for each
host. It runs that work in the process of its caller. Only a Go developer can
write that work. The run stops when the process of the caller stops, and nothing
runs it on a schedule.

The connection between the two repositories is the only coordination rule of the
organization. A rename in `pkg/sdk/client` and the version update of the
orchestrator merge together. The generator of osapi also writes `gen/step` code
that only the orchestrator builds
([The SDK surface](../ARCHITECTURE.md#the-sdk-surface)).

The design of osapi-io/osapi#2526 adds a workflow reconciler to the controller.
It runs workflows one time, on a schedule and on dispatch. Thus osapi runs
ordered work itself, and the question is what happens to the orchestrator.

## Decision

A workflow is a kind of osapi, as a Host or a Unit is. A person writes a
Workflow as a YAML manifest, or in Go with the `Workflow` type that osapi
generates into its SDK, and applies it. The workflow reconciler of the
controller runs it. There is no separate builder and no other name.

The Workflow kind gets the typed results, the guards and the retries of
osapi-orchestrator. The organization archives osapi-orchestrator when the
Workflow kind ships, in the last phase of osapi-io/osapi#2526.

## Rejected alternatives

- Keep osapi-orchestrator as a thin Go wrapper over the Workflow kind. It is a
  second way to write the same workflow, with its own vocabulary, and the
  coordination rule of the SDK stays.
- Keep the library with a new name, such as `osapi-workflows`. A new name does
  not remove the second way. "Orchestrator" is also not a word of osapi.
- Run workflow files in the CLI of osapi, on the client side. A run stops when
  the process stops, and a schedule needs the controller.

## Consequences

- The Workflow kind is the one way to write ordered work. The API, the CLI, the
  UI, the MCP tools and the skills show it as they show each kind.
- A workflow runs in the controller, so it continues when the person closes the
  laptop. It gets the audit entries, the spans and the timeline of a reconciler.
- After the archive, no other repository imports `pkg/sdk/client` of osapi. The
  coordination rule of the SDK, the `gen/step` code and `HostStep` go, and
  `ARCHITECTURE.md` loses the orchestrator.
- The `Workflow` type of the SDK comes from the catalog of kinds, so a new step
  of a kind needs no code in the SDK.

## Sources

- osapi-io/osapi#2526, Decision 5 and section 8 (Controllers, jobs and
  workflows).
- osapi-io/osapi-orchestrator#151, which osapi-io/osapi#2526 took in.
