# 0065. The place of a command tells where it runs, and cluster also uses the API

- Date: 2026-12-30
- Status: superseded by [0098](0098-one-verb-set-over-one-manifest-format.md)

## Context

[ADR 0002](0002-cli-command-tree.md) puts each command that goes through the API
under `client`, and no other command uses the API. On osapi `main`,
`osapi cluster apply` does not obey it. It installs osapi on each host over SSH.
Then it writes the Cluster spec through the API, and reads
`GET /api/reconciler/cluster` until each host is done. `osapi cluster status`
reads the spec, the results of the reconciler and the rollout again, to show the
wait of `apply` ([ADR 0064](0064-a-long-command-shows-a-live-view.md)).

## Decision

The place of a command tells where it runs and what it touches. The words at the
root are a closed list in `command.RootGroups`, and `TestCommandShape` fails on
a different word. Each command that goes through the API is under `client`. Only
one other group uses the API: `cluster`. A command of `cluster` does the work of
a cluster file, over SSH and through the API, or shows the state of that work.
Under `client`, the words follow the path of the API. A command is
`<resource> <verb>`.

`cluster` uses the API because the work of a cluster file is one command.
`apply` installs over SSH, then writes the spec and waits for the hosts.

## Rejected alternatives

- Each command that uses the API under `client`, with no exception, as ADR 0002
  says. Then `apply` stops after the install, and a person runs a second command
  to write the spec and to wait for the hosts.
- `osapi cluster status` under `client`. The words under `client` follow the
  path of the API, and no path gives the state of each host at the revision of
  the spec. The command joins three reads, as the wait of `apply` does.
- Aliases for the old names. An alias gives one command two names, and the old
  names obeyed no rule.

## Consequences

A reader who knows the rule finds a command with no search. A command that uses
the API, and does not do the work of a cluster file, goes under `client`. A
different group that uses the API is a new ADR. A new word at the root is a
decision, and `cli.md` lists it. A move of a command changes the docs, the
skills, the integration tests and the UI in the same change.

## Sources

- https://github.com/osapi-io/osapi/issues/1239
- https://github.com/osapi-io/specs/pull/1020
- [Where a command goes](../components/osapi/cli.md#where-a-command-goes)
