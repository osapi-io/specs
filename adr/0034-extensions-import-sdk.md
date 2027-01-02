# 0034. An extension imports only pkg/sdk

- Date: 2026-12-26
- Status: accepted

## Context

An extension module is outside osapi. Go refuses an import of `internal/` from a
different module. The DSLs of osapi, and the behaviors that other behaviors
require, were in `internal/`.

## Decision

An extension imports only `pkg/sdk`, and the internal packages of osapi stay
internal. The extension kit, `pkg/sdk/extension`, forwards to the internal DSLs.
The parts of an extension and the built-in parts use the kit in the same way.
The behaviors that others require move whole into the kit.

## Rejected alternatives

- Public copies of the internal packages. Each one would be an API that an
  extension depends on.

## Consequences

The kit is the API of an extension. From v0.4.0, a release keeps what the kit of
the last minor release gives
([ADR 0082](0082-each-release-is-compatible-with-the-last-minor.md)). The
built-in behaviors import the same paths as an extension.

## Sources

- https://github.com/osapi-io/osapi/issues/1319
- [The public packages](../components/osapi/extensions.md#the-public-packages)
- [The extension kit](../components/osapi/extension-kit.md)
