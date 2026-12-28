# 0006. gohai does not read the environment of a process

- Date: 2026-11-28
- Status: accepted

## Context

The `process` collector of gohai reads the processes of a host, such as the
command, the user, the threads and the open files. The environment of a process
often holds tokens and passwords. A fact goes to each caller of gohai. osapi
keeps the facts in NATS, and shows them in the CLI and the UI.

## Decision

The `process` collector never reports the environment variables of a process.

## Consequences

A caller that needs a variable of a process reads it itself. The `docker`
collector gives only the names of the environment variables of a container,
never their values, for the same reason.

## Sources

- https://github.com/osapi-io/gohai/issues/704#issuecomment-7234798388
- [What gohai reads](../components/gohai/collectors.md#what-gohai-reads)
