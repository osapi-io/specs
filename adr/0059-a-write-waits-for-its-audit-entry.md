# 0059. A write waits for its audit entry

- Date: 2026-12-30
- Status: superseded by [0097](0097-one-audit-writer-records-only-changes.md)

## Context

The constitution has the rule: each change of state writes one audit entry. A
gap broke the rule on osapi `main` 47dee03055.

The middleware of the API puts the entry of each request in a queue of 1024
entries. When the queue is full for 1 second, it drops the entry and logs
`audit queue full, entry dropped`. The lab dropped entries under `just int` on
five VMs. An entry that the middleware drops can be the entry of a change.

The handler makes the change before the middleware has the entry. The entry has
the status, the job ID and the steps, and the handler gives them.

## Decision

A write is a request with a method that is not `GET` or `HEAD`, on a path that
the middleware audits. A call of an MCP tool is a request of the API through the
same middleware, so a tool that changes something is a write.

- After the handler of a write, the middleware writes the entry to the store
  itself, and waits for the store up to `controller.audit.store_timeout`. The
  client gets its answer after the store took the entry.
- When the store does not take the entry in that time, the controller keeps the
  entry in memory. It writes the entry again after each `store_timeout`, until
  the store takes it.
- While an entry of a write waits, the controller refuses each write with 503
  before its handler runs. Thus the controller makes no new change that has no
  entry.
- A read keeps the queue. When the queue is full for 1 second, the entry of the
  read goes, and a metric counts it.

The handler made the change of the first write that failed. Thus its client gets
the answer of its handler, and the controller keeps its entry.

## Rejected alternatives

- Write the entry before the handler. The status, the job ID and the steps come
  from the handler. A second entry for the result doubles each write in the
  list, in its counts and in the timeline.
- Hold the answer of a write, and answer 503 when the store does not take its
  entry. The handler made the change, so a 503 tells the client that a change
  that occurred did not occur.
- Ask the store if it is up before each write. Each write gets one more round
  trip to NATS, and the store can stop after the question. The kept entry stops
  the writes at the first failure.
- A larger queue, or a longer wait. A store that does not answer fills each
  queue, and then the entry of a write goes.

## Consequences

- While the store is down, the API refuses each change and answers each read.
  The Health page and `osapi client health` show `AuditBehind`.
- A write waits for one write to NATS before its answer.
- `controller.audit.store_timeout` is a flag of `osapi controller start`, 5s by
  default.
- [ADR 0080](0080-a-cluster-run-keeps-its-own-audit-entry.md) has the entry of a
  change that does not go through the API.

## Sources

- [The write outlives the request](../components/osapi/audit.md#the-write-outlives-the-request)
- The rule of the constitution: Audit and telemetry are part of the design
