# 0072. An assigner gives the slices of each reconciler to the controllers

- Date: 2027-01-01
- Status: superseded by [0095](0095-leases-by-fair-share.md)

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

A reconciler with a key for each thing splits its keys into slices, by a stable
hash of the key. One reconciler, `assigner`, with one lease, gives each slice to
one controller. It writes the slice map as one versioned CAS record in NATS.
Each controller runs only the slices that the map gives it.

- The map has the count of slices. The count comes from
  `controller.reconcilers.slices` in the cluster spec, with the default 32 of
  its flag ([ADR 0048](0048-defaults-in-flags.md)). Thus each member uses one
  count, and a failover of `assigner` keeps it. The spec check refuses the key
  in the config of one host.
- The assigner reads the live members and the reconcilers that each one runs. A
  member that does not run a reconciler gets none of its slices.
- A member is live when its registration changed in the last 15 seconds, by the
  monotonic clock of the assigner. The registration changes each 5 seconds.
- The NATS disconnect advisory of the system account is a hint. The assigner
  waits 2 seconds, then collects the CONNZ answer of each server. It removes a
  member when each server answered with no connection of it. It also removes a
  member whose registration did not change in the last 15 seconds.
- Each slice has its own lease, `lease.<name>.<slice>`, its own status and its
  own timeline ring. The lease is the safety, not the map.
- Each controller tries to take the lease of `assigner`, outside the map. A new
  holder counts each member of the map as live for 15 seconds.
- A controller cancels the handlers of a slice that the map removes from it, and
  releases the lease at most 5 seconds later. A clean stop releases each lease
  at once.

The reason is that one place decides. The map then shows in the UI and the CLI.
Each member uses the same count, and no member gets a slice that it cannot run.

## Rejected alternatives

- A rendezvous hash with no assigner. Each member computes the owners, so each
  member must agree on the live members, the count and the reconcilers of each
  member. A member with a different view runs a different set of slices.
- No slices: one controller for each reconciler, as today. Each reconciler is
  then active and passive, and one reconciler cannot use more than one
  controller.
- A JetStream work queue of keys that the controllers share. It delivers each
  key at least once, but not one key at a time. That needs a lock for each key,
  which is a lease again.

## Consequences

- With a count of 32, the controllers renew 165 leases, with 33 writes each
  second in total.
- When the holder of `assigner` stops, the map stays valid. The work of a
  crashed member continues after about 30 seconds, and after about 45 seconds
  when it also held `assigner`.
- A change of the count is two maps, so one key never has two leases.
- The hosts of one rollout are in many slices, so the controllers share the
  rollout record with a CAS.
- Two holders of one slice for a short time are still possible. The fence and
  the idempotency keys of
  [ADR 0074](0074-a-holder-fences-itself-and-effects-have-keys.md) make that
  safe.
- The `slice-follow` reconciler, in mode `each`, takes and releases the leases
  ([ADR 0027](0027-loops-are-reconcilers.md)).
- Phase 4 of
  [the build order](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/high-availability.md#the-build-order)
  changes the page of the reconcilers.

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- https://github.com/osapi-io/specs/pull/1068
- [High availability](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/high-availability.md#the-slices-and-the-assigner)
