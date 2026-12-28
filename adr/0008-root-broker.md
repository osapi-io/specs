# 0008. A root broker runs each root operation

- Date: 2026-12-05
- Status: accepted

## Context

The agent got root through sudo rules. A sudo rule matches a command line. It
cannot check the typed input of a call, and it cannot limit the files that the
program reads or the capabilities that it gets. An agent that an attacker
controls can do each thing that its sudo rules permit.

## Decision

A root broker replaces sudo. systemd starts it on a socket, with one instance
for each connection. It takes a request only from the user of the agent. It
compares each request exactly with the declaration of the behavior. Then it runs
the request in a transient unit, with only the paths and the capabilities of
that behavior. The unit of the agent has `NoNewPrivileges=yes`, an empty
bounding set and no sudo rule.

## Rejected alternatives

- Sudo rules that osapi generates from the declarations of the behaviors. A sudo
  rule cannot put one call in a sandbox.
- A system D-Bus service with polkit rules, so that no root process of osapi
  runs. A study for osapi-io/osapi#1972 compared it with the broker. Only four
  operations of about twenty have a polkit rule as narrow as the broker. polkit
  is also not on each image.

## Consequences

Nothing gets root outside the broker. Each root operation of a behavior is a
declared call or a privileged step, and `osapi dsl behavior validate` checks it.
An admin enables the privileged behaviors of each host. The broker talks to
systemd over D-Bus.

## Sources

- https://github.com/osapi-io/osapi/issues/1907#issuecomment-7444913594
- [The root broker](../components/osapi/root-broker.md)
- [D-Bus and polkit](../components/osapi/dbus-and-polkit.md#the-decision)
