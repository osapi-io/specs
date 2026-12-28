# 0031. No backward compatibility until the initial version is complete

- Date: 2026-12-25
- Status: accepted

## Context

Nobody but the owner uses osapi, its SDK, its CLI or its API. Since 23 November
2026, a change that made something old or inconsistent changed it everywhere,
with no code for old callers. The docs gave that rule with no end, so it read as
a rule for good.

## Decision

While the initial version is built, a change that makes something old or
inconsistent changes it or deletes it everywhere, in the same change. There is
no deprecated flag, no field for old callers and no note about compatibility.
When the owner says that the initial version is complete, a rule that keeps
backward compatibility replaces this rule in each repository.

## Consequences

Each release of osapi can break an extension until then. After that, the
extension kit is the first part that the rule of backward compatibility covers.
A minor release of gohai can change its API
([ADR 0033](0033-gohai-stays-v1.md)).

## Sources

- https://github.com/osapi-io/specs/pull/938
- [AGENTS.md](../AGENTS.md)
- [The extension kit](../components/osapi/extension-kit.md)
