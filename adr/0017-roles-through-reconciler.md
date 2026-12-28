# 0017. A host joins as an agent, and the reconciler gives it its roles

- Date: 2026-12-08
- Status: accepted

## Context

A cluster can put NATS and the controller on different hosts. The controller of
such a host needs the NATS credentials. One design was a one-time handoff. The
embedded NATS server answers one request on a bootstrap subject, with a JWT that
expires in 10 minutes. It sends the files of the controller one time, then
refuses.

## Decision

The first host keeps `osapi install`. Each other host joins as an agent. The
Cluster spec places NATS and the controller, and the Cluster reconciler runs the
`install` behavior on the agent of that host, through the controller. The
controller seals each secret, such as its NATS credentials, to the key of the
target agent. The install through the controller came first, as the base.

## Rejected alternatives

- The one-time NATS handoff (osapi-io/specs#795, closed). It was a second path
  to install a role, next to the install that the controller already runs.

## Consequences

SSH is the path only before a host has an agent. After that, the reconciler does
each change through the agent, and the audit log has each change.

## Sources

- https://github.com/osapi-io/osapi/issues/1991#issuecomment-7508498196
- https://github.com/osapi-io/osapi/issues/1954#issuecomment-7508500913
- [Through the controller](../components/osapi/install.md#through-the-controller)
