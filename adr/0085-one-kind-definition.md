# 0085. One kind definition serves each kind, and the other extension parts are Go interfaces

- Date: 2027-01-01
- Status: accepted

## Context

osapi registers 7 DSLs, and migrations have one more. The endpoint kit and the
behavior kit duplicate each other file for file.
[Design](../CONSTITUTION.md#design) measures 18 of the 21 names of the endpoint
kit in the behavior kit, at osapi `1446e7975d`. 37 behaviors exist, and 1 can
plan. A reconciler, a sink, a vault type and a migration are each a DSL.

[ADR 0035](0035-extension-parts.md) lets an extension add a reconciler, as it
adds a behavior, an endpoint group or a gohai collector. A group of CLI commands
is not a part, because the behaviors and the endpoint groups give their
commands. [ADR 0060](0060-a-reconciler-declares-its-audit-actions.md) makes a
reconciler declare its audit actions, and `osapi dsl reconciler validate` checks
them.

## Decision

One kind definition replaces the behavior kit and the endpoint kit. A kind has a
`placement`: `host` or `controller`.

- Each kind has the verbs `list`, `get`, `plan`, `apply`, `delete` and `status`,
  and its named operations.
- A method of a kind binds to one function.
- Each validate rule is next to its domain.
- A reconciler, a sink, a vault type and a migration are Go interfaces with a
  registration and a row in the catalog. They are not DSLs.
- One `osapi dsl <kind>` front end serves each definition and each catalog row.
  Thus `osapi dsl vault` and `osapi dsl sink` stay, over the Go registrations.
- The API, the CLI, the SDK, the UI, the MCP tools, the skills, the docs and the
  MAC policy come from one catalog.

An extension adds kinds, reconcilers and Workflows. A group of CLI commands is
still not a part, because each kind gives its verbs. A reconciler declares its
audit actions on its Go registration. A check refuses a reconciler that declares
no action and no reason, as ADR 0060 decided.

## Rejected alternatives

- Keep a DSL for each part. Each DSL has its own generator, its own validate and
  its own tests. A change to one does not change the others.
- Keep the behavior kit and the endpoint kit apart. The two kits repeat each
  other file for file.

## Consequences

- One table test over the catalog replaces the generated route tests.
- Each object store has its own permission resource, and `validate` refuses a
  resource that two kinds use. The file store is the kind `Blob`.
- The pass-through `methods.go` and the Provider seam with one adapter go.
- The pages of the behaviors, the endpoints, the DSLs and the extension kit
  change with the phase that builds the kinds.

## Sources

- osapi-io/osapi#2526, section 6 (Kinds) and principle 7.
- The words of the owner, in
  [osapi-io/osapi#2526](https://github.com/osapi-io/osapi/issues/2526#issuecomment-8299503169):
  the file-store kind is `Blob`, with its own permission resource.
