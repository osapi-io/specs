# 0002. The place of a command tells where it runs

- Date: 2026-11-24
- Status: superseded by [0065](0065-cluster-also-uses-the-api.md)

## Context

The CLI had no rule for the place of a command. `token` and `init` were at the
root, `endpoint` was under `controller`, and the commands that write the docs
were under `cli`. A person or an agent had to search for a command.

## Decision

The place of a command tells where it runs and what it touches. The words at the
root are a closed list in `command.RootGroups`, and `TestCommandShape` fails on
a different word. Each command that goes through the API is under `client`, and
no other command uses the API. Under `client`, the words follow the path of the
API. A command is `<resource> <verb>`.

## Rejected alternatives

- Aliases for the old names. An alias gives one command two names, and the old
  names obeyed no rule.

## Consequences

A reader who knows the rule finds a command with no search. A new word at the
root is a decision, and `cli.md` lists it. A move of a command changes the docs,
the skills, the integration tests and the UI in the same change.

## Sources

- https://github.com/osapi-io/osapi/issues/1239
- [Where a command goes](../components/osapi/cli.md#where-a-command-goes)
