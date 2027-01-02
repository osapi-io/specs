# 0075. A rollout runs in batches, and with high availability the control hosts that stay update each one

- Date: 2027-01-01
- Status: superseded by [0090](0090-one-rollout-with-a-budget.md)

## Context

[ADR 0058](0058-staged-rollout-in-cluster-apply.md) stages a rollout of the
Cluster spec in batches, from a plan that `osapi cluster apply` fixes. It also
keeps one rule of the control hosts: `apply` updates the hosts of NATS and of
the controller first, over SSH. The reconciler runs in the new controller, and
only `apply` carries the NATS credentials of a new build
([ADR 0070](0070-cluster-apply-is-the-contract.md)).

[ADR 0073](0073-nats-and-the-controllers-are-two-layers.md) gives several
controllers on a NATS cluster. Then the control hosts that stay can update one
control host while the others serve. k0s updates its controllers in that way,
with its autopilot.

## Decision

A rollout of the Cluster spec runs in batches, from a plan that `apply` fixes,
as ADR 0058 decided. Its batches, its gates, its held hosts, its resume, its
audit entries and its spans do not change.

- With one controller or one NATS server, `apply` updates the control hosts
  first, over SSH, as ADR 0058 decided. A single control host that is broken
  cannot repair itself.
- With several controllers and a NATS cluster, the control hosts that stay
  update each control host through the Cluster reconciler, one at a time. The
  reconciler waits for the registration of the controller and for the health of
  the NATS server before the next host. A controller does not update its own
  host. It asks for a hand-off, and the assigner gives that slice to a member on
  a different host.
- When a new build changes the NATS credentials, `apply` still writes them on
  each NATS host over SSH first. Only `apply` has the operator's own key.

The reason is that a set of control hosts can update one of its members, and a
single control host cannot update itself.

## Rejected alternatives

- `apply` updates each control host over SSH, also with high availability, as
  ADR 0058 decided. The update then needs SSH to each control host at each
  upgrade, and it does not use the control hosts that serve.
- The reconciler updates each control host, also with one controller or one NATS
  server. A single control host that is broken then cannot repair itself.

## Consequences

- This ADR supersedes ADR 0058, and restates its decision.
- Phase 5 of
  [the build order](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/high-availability.md#the-build-order)
  builds the update of the control hosts through the reconciler.

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- https://github.com/osapi-io/specs/pull/1068
- [High availability](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/high-availability.md#the-rollout-of-the-control-hosts)
