# 0037. Behaviors and chains are the parts, not blocks

- Date: 2026-12-27
- Status: accepted

## Context

The kit had `pkg/sdk/extension/blocks/<name>` for the three behaviors that other
behaviors require, and the docs called them building blocks. osapi has no part
named block. Its parts are behaviors and chains.

## Decision

The three packages move to `pkg/sdk/extension/behaviors/<name>`, as
`internal/behaviors/<name>` holds each behavior. The term "building block" goes
from the code, the skills, the docs and specs. The words are behavior and chain,
such as "a behavior that others require".

## Consequences

An author learns one word for each part. A reviewer finds "block" used for a
behavior.

## Sources

- https://github.com/osapi-io/osapi/issues/1319#issuecomment-8131434007
- [The behaviors of the kit](../components/osapi/extension-kit.md#the-behaviors-of-the-kit)
