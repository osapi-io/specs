# 0097. One audit writer records only the changes

- Date: 2027-01-01
- Status: accepted

## Context

Reads fill the audit stream, so the entries of the writes age out in days at the
size of a fleet (TELEMETRY-2). The entry of a broadcast to about 3,000 hosts is
larger than a NATS message (TELEMETRY-1). The API, the loops, the job client,
the admission and the local commands each write audit entries in their own way
(TELEMETRY-3).

[ADR 0059](0059-a-write-waits-for-its-audit-entry.md) makes a write wait for its
audit entry. The controller keeps an entry that the store did not take in
memory, and refuses each write with 503 until the store takes it. A read keeps
its queue. [ADR 0080](0080-a-cluster-run-keeps-its-own-audit-entry.md) lets a
run of `osapi cluster` give its entry to the controller, with the user and the
time that the run gives.

## Decision

One writer in `internal/audit` writes each audit entry, for each writer of
osapi. It has a durable spool, so a write does not wait for the store.

- The writer records only changes. A read is a metric and a span.
- An entry is bounded. The entry of a job names the job, and counts the hosts by
  result.
- `max_age` is the limit of the stream. A condition shows when the byte cap
  drops an entry that is younger than `max_age`.
- Nothing turns the audit off with no sign.
- The server sets the user and the time of each entry.
- Work on an agent host has its entries.
- Each kind of actor has one form.

A local run of `osapi apply` still keeps its own entry, and gives it later when
the controller does not answer, as ADR 0080 decided.

## Rejected alternatives

- A write that waits for the store, with a hold in memory (ADR 0059). A
  permanent error of the store then stops each write of the API.
- Audit the reads. They fill the stream, and the entries of the changes age out.
- The user and the time that a local run gives (ADR 0080). A caller can then
  write any user and any time into the audit log.

## Consequences

- The loop runner, the garbage collector, the rollout, the schedule, the lease
  and the snapshot each name their entries in their design.
- The audit log answers "who changed what, and when" for the time of `max_age`.

## Sources

- osapi-io/osapi#2526, section 10 (Telemetry and audit).
