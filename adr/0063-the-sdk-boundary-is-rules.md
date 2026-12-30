# 0063. The boundary of the SDK is a set of rules

- Date: 2026-12-30
- Status: accepted

## Context

`pkg/sdk` is the public SDK of osapi. A type or a value can cross the API, the
CLI, the UI or the interface of an extension. Such a type has one definition, in
`pkg/sdk`. The issue osapi-io/osapi#1324 asked for a list of each such name
under `internal/`. It asked for an issue for each move, and for the list in the
page of the SDK.

A survey on main 2341b62bea found these:

- `osapi sdk list --json` has 9 packages of the kit, with 358 names. Two names
  are aliases, both of `pkg/sdk/types`.
- 103 of the 108 built-in behavior packages import the kit.
- The 8 packages under `pkg/sdk/extension/runtime/` hold about 80 aliases of
  `internal/` types. 14 of the 23 packages of the kit are not in the catalog.
- 29 `oneof=` tags list values by hand, 22 of them in
  `internal/config/types.go`.

## Decision

The inventory is a set of rules of `osapi sdk validate`, not a list on a page.
One change adds the rules and fixes what they find, with no issue for each move.
The rules are in
[The rules of the SDK](../components/osapi/sdk.md#the-rules-of-the-sdk).

The packages under `pkg/sdk/extension/runtime/` stay thin re-exports of
`internal/`. The doc of each package says that it is for generated code only.
They are the only place where an alias of an `internal/` type is permitted. A
move of their definitions into `pkg/sdk` waits for the promise of a stable API
of the kit.

## Rejected alternatives

- A list of the types in the page of the SDK, with an issue for each move. A
  list is correct only on the day that somebody writes it. The next name that
  somebody adds is not on it, and nothing fails.
- A move of the definitions of the runtime into `pkg/sdk` now. The runtime has
  no promise of compatibility, and the generated code and the runtime come from
  one release. A move gives each internal type a second definition. Or it moves
  the code of the controller, the CLI and the dispatch into `pkg/sdk`. No caller
  can see the difference.

## Consequences

A name that crosses the boundary fails CI when somebody adds it, because
`go test ./cmd/` runs the rules on the binary. The SDK generator records the
facts that the rules read and does not stop on a problem. When the kit gets a
promise of compatibility, the runtime must get its own types, or the promise
covers the internal types that it aliases.

## Sources

- osapi-io/osapi#1324, with the comment of 30 December 2026
- [The runtime of the generated code](../components/osapi/extension-kit.md#the-runtime-of-the-generated-code)
