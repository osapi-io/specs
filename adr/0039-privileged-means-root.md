# 0039. Privileged means that it needs root

- Date: 2026-12-27
- Status: accepted

## Context

gohai and osapi both use the word privileged, for a collector, a step and a
behavior. An author who writes an extension for each binary reads the word in
each glossary.

## Decision

`Privileged` has one meaning in gohai and in osapi: it needs the privileges of
root. The glossary of each binary states it, and nothing is renamed.

## Consequences

`osapi extension spec get` and the spec of a gohai extension give the same
meaning. A new use of the word obeys it.

## Sources

- https://github.com/osapi-io/osapi/issues/2343#issuecomment-8129728610
- [What a user learns without the source](../components/osapi/extensions.md#what-a-user-learns-without-the-source)
