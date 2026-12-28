# 0045. The name of a skill starts with the name of its binary

- Date: 2026-12-28
- Status: accepted

## Context

`gohai skill install` and `osapi skill install` write their skills into the same
directory. A skill of one binary with the name of a skill of the other replaces
it, and nothing tells the user. Each binary has a skill that writes an
extension.

## Decision

The name of a skill starts with the name of the binary that installs it, such as
`osapi-extension` and `gohai-extension`. Thus the skills of two binaries never
collide in one directory.

## Consequences

`TestNamesStartWithOsapi` fails a skill of `osapi skill install` whose name does
not start with `osapi`. The dev skills of osapi, which `skill install` does not
write, keep their names, such as `build-a-behavior`.

## Sources

- https://github.com/osapi-io/osapi/issues/1064#issuecomment-8160311749
- https://github.com/osapi-io/specs/pull/987
- [Where the skill lives](../components/osapi/agent-skills.md#where-the-skill-lives)
