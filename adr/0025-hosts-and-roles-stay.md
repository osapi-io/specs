# 0025. A host leaves only on request, and the roles do not move

- Date: 2026-12-19
- Status: superseded by [0072](0072-nats-and-the-controllers-are-two-layers.md)

## Context

A cluster file can lose the line of a host by an error of an edit. On 12 and 13
December 2026, a design let the controller and NATS move to a different host
later (osapi-io/specs#887). The move had to stop the role on the old host and
pass its credentials to the new one.

## Decision

A host leaves the cluster only with `remove: true` in the cluster file. A host
whose line is gone keeps what it runs. The first `osapi cluster apply` can put
`nats` on one host and `controller` on a different host. It has SSH to the two,
so it passes the credentials between them then. After that, the controller and
NATS do not move. `apply` and the route refuse such a change, and the error says
so.

## Rejected alternatives

- A host leaves when its line is gone. An error in an edit then removes a host.
- A move of the controller or NATS after the first apply (osapi-io/specs#887,
  closed with no merge). A smaller design took its place.
- The Cluster reconciler puts NATS and the controller on a host that joined as
  an agent (the design of 8 December 2026). The controller seals the NATS
  credentials to that agent. The first `apply` has SSH to the two hosts, so it
  passes the credentials with no seal.

## Consequences

`install update` removes no role. A change that moves `controller` or `nats` is
refused, not done in part.

## Sources

- https://github.com/osapi-io/osapi/issues/1991#issuecomment-7872593566
- https://github.com/osapi-io/osapi/issues/1991#issuecomment-7880497691
- https://github.com/osapi-io/osapi/issues/1991#issuecomment-7508498196
- [A host that leaves the cluster](../components/osapi/reconcilers.md#a-host-that-leaves-the-cluster)
