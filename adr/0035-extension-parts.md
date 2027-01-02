# 0035. An extension can add a reconciler, but not a group of commands

- Date: 2026-12-26
- Status: superseded by [0085](0085-one-kind-definition.md)

## Context

An extension of osapi could add a behavior, an endpoint group or a gohai
collector. A reconciler and a group of CLI commands were open.

## Decision

An extension can add a reconciler, as it adds a behavior, an endpoint group or a
gohai collector. A reconciler of an extension gets what a built-in gets. It
registers in `init`, a duplicate name stops the start, and it has `spec get` and
a row on the Reconcilers page. A group of CLI commands is not a part of an
extension, because behaviors and endpoint groups give their commands.

## Consequences

The DSL of the reconcilers and its registry are public, in the kit. An author
gets a command only through a behavior or an endpoint group.

## Sources

- https://github.com/osapi-io/osapi/issues/2349
- [Extensions](../components/osapi/extensions.md)
