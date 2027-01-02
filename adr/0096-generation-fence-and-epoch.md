# 0096. The agent fences each step by its generation, and each job by the epoch

- Date: 2027-01-01
- Status: accepted

## Context

[ADR 0074](0074-a-holder-fences-itself-and-effects-have-keys.md) makes a lease
holder fence itself, and gives each effect an idempotency key. The fencing token
is the revision of the write that took the lease. A record keeps the token of
its writer.

A fence on the side of the writer does not stop a write that is already on the
way. After a restore from a snapshot, the stores have jobs that somebody sent
before the loss.

## Decision

The agent is the fence.

- The agent keeps the highest generation that it applied for each object `uid`
  and step. It refuses a lower generation.
- The epoch comes before the generation. The epoch is the version of the member
  list that the root key signs. An agent refuses each job that a member signed
  under a lower epoch than its member list.
- `osapi apply` keeps the last version that it signed next to the cluster file.
  A restore ends with a new member list at a higher version. Thus a restore
  voids each restored job, the operations too.

A lease holder still fences itself ([ADR 0095](0095-leases-by-fair-share.md)).
The start marker of ADR 0074 stays, for an agent that stops during a run. An
object write stays a compare-and-swap.

## Rejected alternatives

- A fencing token in each record, and an idempotency key for each effect (ADR
  0074). Each writer must carry them, and a write that is on the way when the
  lease moves still lands.

## Consequences

- An operation has no generation. The done set of job IDs in the key of the
  agent keeps it from a second run
  ([ADR 0091](0091-one-job-for-each-host-subject.md)).
- The epoch exists from the phase that builds the Host, with one member on the
  list.

## Sources

- osapi-io/osapi#2526, section 9 (The fence).
