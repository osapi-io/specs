# 0009. Each component runs as its own user

- Date: 2026-12-05
- Status: accepted

## Context

A host can run the NATS server, the controller and the agent. Two programs with
one user can read the files of each other. The controller keeps its keys and the
vault key, NATS keeps its store and its credentials, and the agent keeps its
key. A bug in one component that runs as root, or as the user of a person, can
read the keys of the others.

## Decision

Each component runs as its own system user: `osapi-nats`, `osapi-controller` and
`osapi`. A host with the three components runs three services under three users.
The agent gets root only through the broker ([ADR 0008](0008-root-broker.md)).

## Consequences

The NATS server and the controller need no root, because each listens on a port
above 1024 and writes only its own files. The install makes the users and the
units. The names start with `osapi-`, because the package of the NATS server of
a distribution can make a user named `nats`.

## Sources

- https://github.com/osapi-io/osapi/issues/1907#issuecomment-7444913594
- [A user for each component](../components/osapi/install.md#a-user-for-each-component)
