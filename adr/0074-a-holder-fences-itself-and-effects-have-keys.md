# 0074. A lease holder fences itself, and each effect has an idempotency key

- Date: 2027-01-01
- Status: superseded by [0096](0096-generation-fence-and-epoch.md)

## Context

A lease of a reconciler can have two holders for a short time. On osapi `main`
at `cc519d7ac3`:

- A holder that pauses for 15 seconds, for example after `SIGSTOP`, gives two
  holders (`internal/reconciler/lease.go`).
- A reconcile gets no fencing token. A lost lease cancels the handlers and does
  not wait for them. A stop of the manager waits at most 5 seconds (`stopWait`
  in `internal/reconciler/manager.go`).
- The monotonic clock of Go does not advance while a host sleeps. Thus a timer
  of the old holder can fire after a different controller took the lease.
- The effects do not happen one time only. A new holder of `cluster` runs a host
  from its first step, and `Fix` sends its install job again with a second audit
  entry. `pending-confirm` and `conditions` can write their audit entry or their
  notification two times.
- A job is two writes: the record `jobs.<id>` and a notification on `JOBS`. A
  KVCreate succeeds again on a key that has a delete marker.

## Decision

A holder fences itself, and each effect has an idempotency key
([ADR 0072](0072-an-assigner-gives-the-slices.md) has the leases).

- A renewal that finds a CAS conflict, or a different holder, cancels the
  handlers of the slice at once. A holder renews at the revision that its own
  last write returned, so only the write of a different controller makes a
  conflict.
- When no renewal got an answer for 10 seconds, the holder cancels the handlers.
  That is 5 seconds before another controller can take the lease.
- The fencing token is the revision of the write that took the lease. The holder
  gets it from the answer of that write. A record that one slice writes keeps
  the token of its writer. A CAS does not replace a record with a higher token.
- A record that many slices write, such as the rollout record, is a CAS with no
  token.
- Each effect has an idempotency key, from the reconciler, the key and the
  generation of the desired record.
- A marker keeps the token of its writer and a done state. A holder with a
  higher or the same token completes a marker that is not done.
- After the KVCreate of its marker, a holder reads the current generation of the
  desired record. When its own generation is lower, it does no effect. Each
  effect also carries its generation, and an agent refuses a job of a lower
  generation than one that it ran.
- The ID of a job comes from its idempotency key. When the job record is there,
  the holder sends the notification again with the same `Nats-Msg-Id`.
- An agent makes a start marker for each job and host with KVCreate, with its
  process. It skips a job whose marker its own process wrote. For a marker of an
  earlier process with no answer, it writes a failed answer.

The reason is that a lease alone cannot end the work of the old holder at once,
and a stream publish cannot check a lease.

## Rejected alternatives

- Effects that happen one time through the fence only. A publish to a stream and
  an audit write cannot check the revision of a lease.
- A fence on a timer only. After a host wakes, its timer has not fired, but a
  different controller has the lease.

## Consequences

- An overlap of two holders gives one install job for each host.
- After the duplicate window, two cases can add a second audit entry. The two
  cases are a holder that stopped after the effect and before its done state,
  and a holder that paused before the effect. The reader of the audit log drops
  a second entry with the same ID.
- A notification has its idempotency key, so its receiver can drop a second one.
- The reconciler deletes each marker with the record of its generation.
- A test pauses a holder past the expiry, and shows no second effect.
- Phase 4 of
  [the build order](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/high-availability.md#the-build-order)
  changes the page of the reconcilers and the job client.

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- https://github.com/osapi-io/specs/pull/1068
- [High availability](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/high-availability.md#the-fence-and-the-effects-that-happen-one-time)
