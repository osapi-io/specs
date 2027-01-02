# 0086. One loop runner runs each loop, and a reconciler converges one kind

- Date: 2027-01-01
- Status: accepted

## Context

osapi has 31 built-in loops, and one more for each audit sink. 9 of them
converge a declared state. The loops have two framework shapes, `reconciler.New`
and `reconciler.NewSteps`. They have two status shapes. 18 directories hold only
a `RunStep` definition, and 17 of them have no test.

[ADR 0027](0027-loops-are-reconcilers.md) makes each background loop a
reconciler, so that there is one way to run, see, log and trace a loop.
[ADR 0079](0079-each-audit-sink-is-a-reconciler.md) makes each audit sink a
reconciler, `audit-sink-<name>`, on a durable consumer of the audit stream.

## Decision

One loop runner runs each loop of a process. It gives each loop one status
shape, spans, four metric instruments, restart, wake and pause. The metrics are
the runs, the errors, the duration and the depth of the queue.

A reconciler is a loop that converges one kind by key. A cache, a heartbeat, a
report and a handler of requests are loops, not reconcilers. Each loop that
writes shared state takes a lease.

- The step directories become one table of loops for each process.
- The subscription keepers, the sinks with them, become one `services` loop with
  one key for each subject. A sink keeps its durable consumer with
  `pinned_client`, as ADR 0079 decided.
- The caches become the fleet read module, which a watch feeds.
- The four cleanups after a deleted machine become the garbage collector.

A reconciler gets these from the framework: its lease and its slice, the fence,
the retry policy, pause, wake and run-now. It also gets the status and
conditions, the timeline, the metrics, a span for each pass and its audit actor.
Thus a reconciler of an extension and a built-in reconciler operate in the same
way.

## Rejected alternatives

- Each loop is a reconciler (ADR 0027). The word then names a cache and a
  controller of state together, and a cache gets the fields of a controller.
- Keep a reconciler for each sink (ADR 0079). Each sink then adds a loop with
  its own lease.

## Consequences

- The reconcilers are host, state, workflow, schedule, job, rotation, garbage
  collector and member. The word "controller" names only the process.
- A dependency is typed at construction. A feature that is off is an adapter,
  not a nil.
- The page of the reconcilers changes with the phase that builds the runner.

## Sources

- osapi-io/osapi#2526, section 8 (Controllers, jobs and workflows).
- The words of the owner, in
  [osapi-io/osapi#2526](https://github.com/osapi-io/osapi/issues/2526#issuecomment-8299503169):
  controller is the process, and a reconciler is a loop that converges a kind. A
  loop is each background task.
