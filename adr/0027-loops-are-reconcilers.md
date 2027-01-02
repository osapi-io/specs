# 0027. Each background loop is a reconciler

- Date: 2026-12-19
- Status: superseded by [0086](0086-one-loop-runner.md)

## Context

Each process of osapi has loops that run in the background. Examples are the
heartbeat, the follow of the key of the controller, and the read of the config
of an agent. Each loop had its own way to start, to log, to trace and to show
its errors.

## Decision

Each background loop of osapi is a reconciler, so there is one way to run, see,
log and trace a loop. A loop of a process has the mode `each`.

## Consequences

Each loop gets the logs, the spans and the timeline of the framework of the
reconcilers. A new loop is a reconciler from its first change.

## Sources

- https://github.com/osapi-io/osapi/issues/1956#issuecomment-7451008096
- [The loops of each process](../components/osapi/reconcilers.md#the-loops-of-each-process)
