# 0064. A long command shows its steps in one live view

- Date: 2026-12-30
- Status: accepted

## Context

`osapi cluster apply` checks the file, verifies and copies the binaries, and
installs each host over SSH. Then it waits for each agent, and runs the batches
and the gates of a rollout. On `main` at osapi `91d0e7e32b`, it printed nothing
while it ran. At its end it printed one summary, with one row for each host:
1000 rows for 1000 hosts. A person could not reattach to a rollout that waits at
a gate. Its `--json` was one document at the end.

## Decision

A long command shows its steps in one live view, `cli.Live`, and has no printer
of its own. The first users are `osapi cluster apply`, with `--wait` and the
rollout, and `osapi cluster status --watch`, which shows the wait of `apply`
again.

- On a terminal with color, the view is a board that it draws again in place at
  each event. Off a terminal, with `NO_COLOR`, and on a terminal that is too
  small, it prints one plain line for each event.
- With `--json`, the command prints one JSON object on its own line for each
  event, then its result on the last line.
- The output at the end counts the hosts in each state, and lists only the hosts
  that need attention. `--json` has each host.
- The view writes no span and no audit entry. Its events are the steps, which
  already have them.

One view for each long command makes each one look the same, and a script reads
one event stream.

## Rejected alternatives

- A library of terminal views, such as Bubble Tea. It is a new dependency, and
  it takes the terminal, so a log line and a prompt of SSH break it.
- A spinner or a bar that draws on a timer. The timer is a value in the code
  that no flag shows ([ADR 0048](0048-defaults-in-flags.md)), and a step that
  does not change draws nothing new.
- A flag that selects the form. `NO_COLOR` and a pipe already give the plain
  lines, and `--json` the events.
- `--watch` on `osapi client cluster rollout get`. A generated command of the
  API has no watch, and the view needs the results of the reconciler too.

## Consequences

A script that reads the `--json` of `apply` reads its last line, such as with
`tail -n 1`. A new long command sends its phases and its hosts to `cli.Live`.
`osapi cluster status` is a read of the API in the group `cluster`, because it
shows the wait of `apply` again ([ADR 0065](0065-cluster-also-uses-the-api.md)).
A person with a screen reader sets `NO_COLOR`.

## Sources

- [The live view of a long command](../components/osapi/cli.md#the-live-view-of-a-long-command)
- [osapi cluster status](../components/osapi/reconcilers.md#osapi-cluster-status)
