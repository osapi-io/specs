# 0017. A later host joins as an agent, and the reconciler installs through it

- Date: 2026-12-08
- Status: superseded by [0090](0090-one-rollout-with-a-budget.md)

## Context

A cluster has more than one host. The first host has no controller. Each other
host needs osapi with its roles and its version, and each later change of them.
One design was a one-time handoff. The embedded NATS server answers one request
on a bootstrap subject, with a JWT that expires in 10 minutes. It sends the
files of the controller one time, then refuses.

## Decision

The first host keeps `osapi install`. Each other host joins as an agent. The
Cluster reconciler runs the `install` behavior on the agent of the host, as a
job through the controller. The install through the controller came first, as
the base of the reconciler.

## Rejected alternatives

- The one-time NATS handoff (osapi-io/specs#795, closed). It was a second path
  to install a role, next to the install that the controller already runs.

## Consequences

The reconciler cannot change a host that has no agent. A new host gets its first
agent from `sudo osapi install --agent` with the agent join, or from
`osapi cluster apply` over SSH. The first `osapi cluster apply` puts NATS and
the controller on their hosts, and they do not move after that
([ADR 0025](0025-hosts-and-roles-stay.md)).

## Sources

- https://github.com/osapi-io/osapi/issues/1991#issuecomment-7508498196
- https://github.com/osapi-io/osapi/issues/1954#issuecomment-7508500913
- [Through the controller](../components/osapi/install.md#through-the-controller)
- [Cluster, the first new reconciler](../components/osapi/reconcilers.md#cluster-the-first-new-reconciler)
