# 0012. A schedule is a systemd timer

- Date: 2026-12-06
- Status: accepted

## Context

The `schedule` behavior wrote cron entries, but a host can have no cron daemon.
`--schedule` and `--user` were kept only in the record of osapi, so a list could
show a value that the host did not use.

## Decision

`schedule` writes an `osapi-<name>.timer` and its `osapi-<name>.service` through
the service behavior, which gets `.timer` as a third kind of unit. The schedule
is in the `OnCalendar` format of systemd, and the agent checks it with
`systemd-analyze calendar` before it writes. A schedule runs one command line,
with `User=`.

## Rejected alternatives

- Cron. Not each host has a cron daemon.

## Consequences

osapi has no cron code. `interval` and the script form are removed. To run a
script, deploy it with `file`, and schedule the command that runs it. A
`service` write refuses a unit that `schedule` owns.

## Sources

- https://github.com/osapi-io/osapi/issues/2004#issuecomment-7469831611
- https://github.com/osapi-io/osapi/issues/2004#issuecomment-7508974901
- [Schedules](../components/osapi/built-in-behaviors.md#schedules)
