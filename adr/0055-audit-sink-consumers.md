# 0055. Each audit sink reads the audit stream through a durable consumer of its own

- Date: 2026-12-29
- Status: accepted

## Context

The audit log of osapi is pull-only. Each entry goes to the audit stream, and a
reader asks for it: `GET /api/audit`, the export, or the UI. A SIEM or a log
server must poll the export to keep a copy. The owner's queue of 28 December
2026 asks for push sinks: a webhook and a syslog server. A slow sink must not
block the main log.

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

Each sink of `controller.audit.sinks` has a durable pull consumer of the audit
stream, `sink-<name>`, with the priority policy `pinned_client`. Each controller
runs a delivery loop for each sink on that consumer. NATS gives the entries of a
sink to one controller at a time. The consumer keeps the position of the sink,
so a different controller continues from it.

- At most one batch of `controller.audit.batch` entries is on its way
  (`max_ack_pending`). The controller sends the next batch only after the sink
  took the one before it. Thus delivery is at least once, in the order of the
  stream sequence.
- A delivery that fails stays with the controller. It is tried again after
  `controller.audit.retry_min`, then after twice as long each time, up to
  `controller.audit.retry_max`. At each try, and at least once in each
  `controller.audit.timeout` of the wait, the controller marks the batch as in
  progress and pulls once. The mark keeps the batch with the controller, and the
  pull keeps the pin. Thus NATS gives no entry to a different controller. The
  entries of that pull come after the batch and join it, up to
  `controller.audit.batch` entries.
- The ack wait is two times `controller.audit.timeout`, and `priority_timeout`
  is three times it. When the controller that holds a batch stops, NATS gives
  the batch again before it pins a different controller. That controller sends
  the batch first, then the entries after it.
- A sink that is down or slow only grows its backlog. The retention of the
  stream bounds the backlog. An entry that the stream removes is lost for each
  sink that did not get it.
- A new sink starts at the oldest entry that the stream keeps. The controller
  deletes the consumer of a sink that the config no longer names.

The writer of the log stays as it is, and the stream is the only queue. NATS
keeps the position of each sink, and it decides which controller sends.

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
- A `priority_timeout` longer than `retry_max`, with no pull during the wait. A
  controller that retries then sends no pull for as long as the sink is down,
  not only for one wait. Also, a controller that stops keeps the sink for that
  time.
- A reconciler in mode `leader`. Its lease is a second lock beside the pin of
  the consumer, and its tick adds a wait before each delivery.
- The retention `interest` or `work queue` on the audit stream. The stream keeps
  each entry for a sink that is down with no limit, or removes from the log an
  entry that a sink took.

## Consequences

- Each sink costs one consumer of the audit stream, and one pull from each
  controller each `controller.audit.wait`. The controller that retries a batch
  also pulls once in each `controller.audit.timeout` of its wait.
- When a controller stops, a different controller continues the delivery after
  three times `controller.audit.timeout`, 30 seconds by default.
- The config of the audit stream does not change.
- A receiver gets an entry more than once after a failure, and drops it by its
  `id`. A gap in `seq` is an entry that the stream removed first.
- A delivery writes no audit entry, because each entry of a delivery would be a
  new entry to deliver. A span and two metrics record each delivery. The make
  and the delete of the consumer of a sink write `audit_sink.create` and
  `audit_sink.delete`.
- The controller sets `AuditSinkBehind` while a sink has
  `controller.audit.behind` entries or more to send.
- `GET /api/audit/sinks` gives the position, the backlog and the last error of
  each sink. `osapi client audit sink list` and the audit page of the UI show
  them.

## Sources

- [Sinks](../components/osapi/audit.md#sinks-push-the-log-out)
- [ADR 0052](0052-shared-any-consumer.md), the shared consumer of `_any`
