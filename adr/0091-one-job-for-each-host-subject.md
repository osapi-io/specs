# 0091. The controller sends one job to each host, on the subject of that host

- Date: 2027-01-01
- Status: accepted

## Context

[ADR 0052](0052-shared-any-consumer.md) gives the agents one shared consumer of
`_any` for each kind. Each agent also has one consumer, with filters for `_all`,
its host subject and each prefix of its labels.
[ADR 0053](0053-job-index-in-memory.md) keeps an index of the jobs in the memory
of each controller, fed by two watches.

A broadcast to many hosts breaks at scale (BUGS-1, BUGS-3). A redelivery of a
running job starts it again (JOBS-2). The job timeout stops long root calls
(JOBS-1). 20,000 consumers with 3 replicas take about 38 minutes to make
(BUGS-7).

## Decision

The controller resolves a selector to machine IDs. It sends one job to each
host, on `host.<machine ID>`. For "any host", the controller selects one host.

- The job queue module owns the job protocol. That is the envelope, the
  signature, the KV layout, the dedupe, the keepalive, the ack, term or nak, the
  timeout and the error map. The controller sends a call to a selector. The
  agent takes jobs and gives each one to a handler.
- A job carries one signed deadline and a start deadline. The other clocks come
  from them.
- The `JOBS` stream has no `MaxMsgs`.
- The consumer of an agent has 1 replica. The agent keeps the last sequence that
  it acked and a done set of job IDs in its key in `control`. When its consumer
  is gone for one expiry, the agent makes it again from that sequence plus 1.
- A job record is `jobs.<machine ID>.<job>`. The fleet read module, fed by a
  watch, replaces the index of jobs and the other caches.

## Rejected alternatives

- A shared `_any` consumer and label subjects (ADR 0052). A label change then
  changes the filters of a consumer. An agent that cannot run a job of `_any`
  gives it back, and NATS gives it to the next agent.
- One message on `_all` for a broadcast. The controller publishes fewer
  messages. But each agent then reads a subject that other hosts share, and its
  scope cannot be only its own subjects.
- An index of the jobs in the memory of each controller, fed by two watches (ADR
  0053). It is one of three caches of the fleet. The fleet read module replaces
  the three with one watch.

## Consequences

- A broadcast to 10,000 hosts is 10,000 publishes, and each result has its own
  key. No key has two writers.
- The done set keeps a job ID until the start deadline of the job. After that,
  the agent refuses the job anyway. Thus a reboot never runs twice when a
  consumer is made again.
- The `validation` package variables and hooks become the module of the
  selectors.

## Sources

- osapi-io/osapi#2526, sections 8 and 9 (Layer 1: NATS).
