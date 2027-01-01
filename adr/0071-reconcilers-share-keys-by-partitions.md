# 0071. Reconcilers share their keys by partitions with rendezvous owners, and fence themselves

- Date: 2027-01-01
- Status: accepted

## Context

A reconciler in mode `leader` runs in the one controller that holds its lease.
On osapi `main` at `cc519d7ac3`:

- The modes are `leader` and `each` (`internal/reconciler/types.go`). No mode
  splits the keys of one reconciler between controllers. Thus each reconciler
  does its work on one controller, and a second controller only waits.
- The holder renews the lease each 5 seconds with a CAS. Another controller
  takes it after 15 seconds with no change (`internal/reconciler/lease.go`).
- A reconcile gets no fencing token, and a stop does not wait for the handlers
  that run. A holder that pauses for 15 seconds gives two holders.
- The effects do not happen one time only. A new holder of `cluster` runs a host
  from its first step, and `Fix` sends its install job again with a second audit
  entry. `pending-confirm` and `conditions` can write their audit entry or their
  notification two times.

## Decision

A reconciler with a key for each thing splits its keys into P partitions, by a
stable hash of the key. P is the flag `controller.reconcilers.partitions`, with
the default 32 ([ADR 0048](0048-defaults-in-flags.md)). A reconciler with one
key has P = 1. Each partition has its own lease, `lease.<name>.<p>`.

- The owner of a partition is its rendezvous owner among the live members. It is
  the live member with the highest `hash(id, reconciler, p)`.
- A controller takes only the leases of the partitions that it owns. It releases
  a lease that it does not own after the work of that partition ends. The lease,
  not the owner, decides who runs a partition.
- A holder cancels the handlers of a partition 10 seconds after its last renew
  that succeeded. That is 5 seconds before another controller can take the
  lease.
- The lease keeps the revision of the take as a fencing token. A write of a
  reconciler to its own record is a CAS, and does not write over a higher token.
- Each effect has an idempotency key, from the reconciler, the key and the
  generation of the desired record. A job, an audit entry, a confirm and a
  notification then happen one time.

The reason is the goal of osapi-io/osapi#2298: each controller does a share of
the work, and a new controller takes a share with no coordinator.

## Rejected alternatives

- One leader for each reconciler, as today. Each reconciler is then active and
  passive, and one reconciler cannot use more than one controller.
- A JetStream work queue of keys that the controllers share. It delivers each
  key at least once, but not one key at a time. A new event for a key can run on
  a second controller while the first still runs it. That needs a lock for each
  key, which is a lease again.
- Effects that happen one time through the fence only. A publish to a stream and
  an audit write cannot check the revision of a lease.

## Consequences

- When a member comes or goes, only its own partitions move, 1/N of them on
  average.
- With P = 32, the controllers renew 164 leases, with 33 writes each second in
  total.
- Each controller uses the same P, because a different P puts one key under two
  leases. A controller takes no partition lease while a live member reports a
  different P.
- The `rebalance` reconciler, in mode `each`, takes and releases the leases
  ([ADR 0027](0027-loops-are-reconcilers.md)).
- Phase 2 of
  [the build order](../components/osapi/high-availability.md#the-build-order)
  changes the page of the reconcilers. A test pauses a holder past the expiry,
  and shows no second effect.

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- [High availability](../components/osapi/high-availability.md#the-partitions-and-their-owners)
