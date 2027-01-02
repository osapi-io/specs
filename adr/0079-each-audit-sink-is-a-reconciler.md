# 0079. Each audit sink is a reconciler with a durable consumer

- Date: 2026-12-29
- Status: superseded by [0086](0086-one-loop-runner.md)

## Context

An audit sink is an extension kind ([ADR 0057](0057-audit-sinks.md)). A slow
sink must not block the main log. The first build of the sinks had a runner that
was not a reconciler. Thus the Reconcilers page did not show it
([ADR 0027](0027-loops-are-reconcilers.md)). The runner also measured only its
failures and its backlog, not what it sent.

These facts limit the design:

- The audit stream has the retention `limits` with `DiscardOld`
  (`bus.AuditStream`). A consumer never holds an entry in the stream, and the
  writer never waits for a reader.
- The middleware writes each entry through a queue of 1024 entries. When the
  queue is full, it drops an entry after a wait of 1 second
  ([The write outlives the request](../components/osapi/audit.md#the-write-outlives-the-request)).
  A sink in that path makes a slow sink the cause of a lost entry.
- A cluster has more than one controller. Each controller writes the entries of
  its own requests to the one stream.
- nats-server v2.15.4 has priority groups on a pull consumer. With the policy
  `pinned_client`, NATS gives the messages to one client of the group. When that
  client sends no pull for `priority_timeout`, NATS pins a different client.
  Only a pull of the pinned client starts that time again. A mark of a message
  as in progress does not.

## Decision

Each sink has a durable pull consumer of the audit stream, `sink-<name>`, with
the priority policy `pinned_client`. Each controller runs the delivery of each
sink on that consumer. NATS gives the entries of a sink to one controller at a
time. The consumer keeps the position of the sink, so a different controller
continues from it. At most one batch is on its way, so delivery is at least
once, in the order of the stream sequence. A sink that is down or slow only
grows its backlog. The retention of the stream bounds the backlog.

Each sink is a reconciler of the controller, `audit-sink-<name>`, in the mode
`each`. The runner makes it from the sink. Thus the Reconcilers page and
`osapi client reconciler` show each sink with its last run, its last error and
its retries.

## Rejected alternatives

- A sink writer beside the store, in the middleware. A slow sink fills the queue
  of 1024 entries, and the middleware drops entries of the log. Each controller
  sends only the entries of its own requests, and a restart loses the entries in
  memory.
- One consumer for each controller, or an ordered consumer with the position in
  a KV bucket. With one consumer for each controller, each controller sends each
  entry. The KV position needs a lock between the controllers that osapi writes
  itself.
- A shared consumer with no pinned client. Two controllers pull at the same
  time, and a later batch can get to the sink before an earlier one.
- A nak with a delay of a batch that failed. NATS gives the entries of the batch
  again one by one, in more than one pull. With the ack policy `all`, the ack of
  a later pull acks an entry that the sink did not take. A unit test found this.
- A reconciler in mode `leader`, or a delivery in each reconcile. A lease is a
  second lock beside the pin of the consumer. A delivery in each reconcile adds
  the wait of a tick before each batch, and writes a result for each batch.
- A runner of the sinks beside the reconcilers. The Reconcilers page does not
  show it, against ADR 0027.
- A default for `start`. A sink is an item of a list, and an item has no flag
  that can give the default ([ADR 0048](0048-defaults-in-flags.md)). A person
  chooses between a copy of the log that the stream keeps and only new entries.
- The retention `interest` or `work queue` on the audit stream. The stream keeps
  each entry for a sink that is down with no limit, or removes from the log an
  entry that a sink took.

## Consequences

- Each sink costs one consumer of the audit stream, one reconciler, and one pull
  from each controller each `controller.audit.wait`.
- When a controller stops, a different controller continues the delivery after
  three times `controller.audit.timeout`, 30 seconds by default.
- A receiver gets an entry more than once after a failure, and drops it by its
  `id`. A gap in `seq` is an entry that the stream removed first, or that the
  filter of the sink left out.
- The make and the delete of the consumer of a sink write `audit_sink.create`
  and `audit_sink.delete`.
- `GET /api/audit/sinks` gives each sink with its reconciler, and the Audit page
  links each sink to its page on the Reconcilers page.

## Sources

- [The delivery](../components/osapi/audit.md#the-delivery)
- [Each sink is a reconciler](../components/osapi/audit.md#each-sink-is-a-reconciler)
- [ADR 0052](0052-shared-any-consumer.md), the shared consumer of `_any`
