# 0010. Each call to a host names its target

- Date: 2026-12-06
- Status: accepted

## Context

A write command with no `--target` went to `_all`, which is each host of the
fleet. One forgotten flag changed each host.

## Decision

Each endpoint that runs on hosts requires a target, also a read, with no
default. The API, the SDK and the CLI refuse a call to a host that has no
target. `--target _all` is the fan-out, and the caller sets it. The endpoints of
the controller, such as the agents, the jobs and the audit log, have no target.

## Consequences

Each example and each page gives `--target`. A command with no `--target` never
goes to the whole fleet.

## Sources

- https://github.com/osapi-io/osapi/issues/1786#issuecomment-7474131081
- [The behaviors](../components/osapi/behaviors.md)
