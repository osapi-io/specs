# 0071. Reconcilers share their keys by partitions with rendezvous owners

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
- In mode `leader`, the holder is the one writer of `status.<name>` and of the
  ring `timeline.<name>.<slot>` (`internal/reconciler/manager.go`).
- The `controller-heartbeat` reconciler writes the registration of a controller
  each 10 seconds, with a deadline of 10 seconds.

## Decision

A reconciler with a key for each thing splits its keys into P partitions, by a
stable hash of the key. P is the flag `controller.reconcilers.partitions`, with
the default 32 ([ADR 0048](0048-defaults-in-flags.md)). A reconciler with one
key, or with a sweep of each key, has P = 1.

- Each partition has its own lease, `lease.<name>.<p>`, its own status and its
  own timeline ring.
- The owner of a partition is its rendezvous owner: the live member that runs
  its reconciler, with the highest `hash(id, reconciler, p)`.
- A member is live when its registration changed in the last 15 seconds. The
  registration changes each 5 seconds.
- A controller takes only the leases of the partitions that it owns. The lease,
  not the owner, decides who runs a partition.
- A controller cancels the handlers of a partition that it does not own, and
  releases the lease at most 5 seconds later.
- The registration reports the count of the lease steps that succeeded. A member
  whose count did not change in 15 seconds is not in the rendezvous set.

The reason is the goal of osapi-io/osapi#2298: each controller does a share of
the work, and a new controller gets a share with no coordinator.

## Rejected alternatives

- One leader for each reconciler, as today. Each reconciler is then active and
  passive, and one reconciler cannot use more than one controller.
- A JetStream work queue of keys that the controllers share. It delivers each
  key at least once, but not one key at a time. A new event for a key can run on
  a second controller while the first still runs it. That needs a lock for each
  key, which is a lease again.

## Consequences

- When a member joins or leaves, 1/N of the partitions move on average.
- With P = 32, the controllers renew 164 leases, with 33 writes each second in
  total.
- Each controller uses the same P, because a different P puts one key under two
  leases. A controller takes no partition lease while a live member reports a
  different P.
- The hosts of one rollout are in many partitions, so the controllers share the
  rollout record with a CAS.
- Two holders of one partition for a short time are still possible. The fence
  and the idempotency keys of
  [ADR 0073](0073-a-holder-fences-itself-and-effects-have-keys.md) make that
  safe.
- The `rebalance` reconciler, in mode `each`, takes and releases the leases
  ([ADR 0027](0027-loops-are-reconcilers.md)).
- Phase 2 of
  [the build order](../components/osapi/high-availability.md#the-build-order)
  changes the page of the reconcilers.

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- [High availability](../components/osapi/high-availability.md#the-partitions-and-their-owners)
