# 0032. gohai and osapi keep one set of command line rules

- Date: 2026-12-25
- Status: accepted

## Context

gohai and osapi have one author. A person or an agent that knows one binary
expects the same flags, the same shapes and the same commands in the other. The
two binaries were different in their flags, the shape of a list, and the
commands of an extension.

## Decision

The two binaries keep one set of rules. The set covers the words, `--name`,
`--json`, the shape of a list and of a validation, the errors, the version and
the help. It also covers `spec get`, the extensions with `<vendor>.<name>` and
`xbuild --with`, and the skills. The command line and the disclosure follow
osapi. The extensions follow gohai. Each binary keeps its own palette of colors.

## Consequences

A change to one of these rules changes the two binaries in the same work.
`ARCHITECTURE.md` has the table of the rules.

## Sources

- https://github.com/osapi-io/specs/pull/941
- [The command line of gohai and osapi](../ARCHITECTURE.md#the-command-line-of-gohai-and-osapi)
