# Observability

`internal/telemetry` has four separate subsystems. Each answers a different
question.

| Subsystem | Answers                                      |
| --------- | -------------------------------------------- |
| `tracing` | where did this request go                    |
| `metrics` | what is the state of this process, over time |
| `process` | is this process healthy right now            |
| `httplog` | what did the HTTP layer see                  |

## Tracing carries across the queue

`InitTracer` configures OpenTelemetry with an OTLP exporter. For development, it
uses a stdout exporter. The controller, the agents and the NATS server each
start a tracer from `telemetry.tracing`, as the services `osapi-controller`,
`osapi-agent` and `osapi-nats`. NATS stops its tracer after its components, and
also when they cannot start, so the spans of a start that fails are sent
(osapi-io/osapi#2218).

Propagation is the important part. `ExtractTraceContext` and
`ExtractTraceContextFromHeader` get a trace context from an incoming request.
Work gets to a host through the queue, not through a call. Thus that context
must go **with the job**, not down a stack. If a trace stops at the API, it
shows a request that queued something, and nothing after it.

### The span tree of a request

Each request that sends a job makes this tree. A broadcast has one `job.process`
for each agent:

```text
osapi-controller  GET /api/...                        otelecho, the root
├─ job.publish                                        kind producer
│  ├─ kv.put                                          the job
│  └─ nats.publish                                    nats-client, producer
│     └─ osapi-agent  nats.process                    nats-client, one for each agent
│        └─ job.process
│           ├─ kv.get, kv.put                         the job, the status, the answer
│           ├─ behavior.<name>.<method>               a behavior only
│           ├─ exec <program>                         each command
│           ├─ privileged.call | privileged.step      each request to the broker
│           │  └─ privileged.serve                    from the times of the broker
│           │     └─ privileged.unit                  the transient unit
│           └─ file.write                             each file that changes
├─ job.collect                                        the wait for the answers
│  └─ kv.watch                                        nats-client
├─ response.encode                                    the answer as JSON
└─ response.write                                     the answer to the client
```

The controller starts the trace, and gives it back in the `traceresponse` header
of each response (W3C Trace Context level 2). The SDK gives it as
`Response.TraceID()`. The CLI gives the SDK a transport, `cli.TraceTransport`,
that keeps the trace of each answer. Thus each command prints the trace of its
request, and no command has code for it. The trace is at the end of the summary
line, after the job ID. A command with no summary line, such as `agent list` or
`health status`, prints it as its last line. A command that fails prints it
under its error, where a person looks next. Before osapi-io/osapi#1033 only the
summary line printed it, so those commands and each failure had none. The
`/api/health` routes have no trace, because the controller does not trace the
polls of the dashboard and of the probes. `GET /api/health/timeline` has one,
because a person asks for it. Thus the trace flows through the system that the
CLI already talks to. The machine of the CLI needs no access to the tracing
backend, which a company network often does not allow.

The request span names the caller. `Authenticate` in
`internal/controller/api/middleware.go` sets `enduser.id`, the subject of the
token, and `osapi.auth.roles`, its roles, after the token validates. The routes
and `/mcp` both authenticate through it, so the two paths cannot differ. The
span never has the token, and a request that fails to authenticate has neither
attribute.

A CLI with a tracing exporter opens a span for the command, and the trace starts
there. A CLI without an exporter sends no trace context. If it sent the context
of a span that it never exports, each trace would show a parent that never
arrives.

`job.process` is under `job.publish`, not under the request. The context that
goes with the job is the context of `nats.publish`, a child of `job.publish`.
That span sent the message. nats-client continues it in `nats.process` on the
agent, and gives the handler that context.

`job.collect` is a sibling of `job.publish`. Thus the time of the request is the
time to publish, then the time to collect, then the time to encode. The agents
are under the publish.

Two spans follow the handler. `response.encode` is the encode of the answer as
JSON, from the moment the handler has its answer to the status line.
`response.write` is the write of the body, from the status line to the last
write, with `http.response.body.size`. `response.encode` has
`osapi.response.items`, the length of a list, of the `items` or the `results` of
an answer, or 1 for one object, and `http.response.header.content-type`. For a
broadcast to many hosts, the encode can be a large part of the request. In the
lab, the encode took 37ms of 75ms for a 148 KB package list.

The write waits on the network, so it is a separate span. The first version had
one span to the last write, and a slow moment of the network showed as 4.7s of
"encode".

The code that oapi-codegen generates encodes after every middleware has
returned, so no middleware can open a span around it.
`internal/telemetry/respspan` times both from three marks instead:

- `ScopeMiddleware`, which each domain uses, marks when the handler returns
- echo's `Response.Before` gives the status line, which goes out after the
  encode
- `Response.After` gives the last write

The spans are made after the fact, with those times. A behavior marks before its
own `c.JSON`. The first mark wins: a behavior runs inside `ScopeMiddleware`,
which would mark again after the behavior wrote its answer. A response that
osapi writes without the mark, such as a 401, has no spans, and no span ends
before it starts.

A store or a client operation that makes more than one call has its own span,
from `internal/telemetry/opspan`, and its calls are its children. Outside a
trace, such as a health probe, `opspan` opens no span, as nats-client does for a
call. Each run of a background loop, such as a heartbeat or a refresh of the
health metrics, is a trace of its own. Its root span is `reconciler.reconcile`,
with the name and the process of the loop
([The audit and the spans of the loops](reconcilers.md#the-audit-and-the-spans-of-the-loops)).
A request that sends no job has one of these spans instead of `job.publish`:

| Span                                                                    | From                            | DETAIL                                    |
| ----------------------------------------------------------------------- | ------------------------------- | ----------------------------------------- |
| `job.list`                                                              | the job client                  | the count, `jobs=2`                       |
| `job.get`, `job.retry`, `job.delete`                                    | the job client                  | the job ID                                |
| `job.summary`                                                           | the job client                  |                                           |
| `job.failed`                                                            | the job client                  |                                           |
| `job.index`                                                             | the job client                  | the count, `osapi.job.indexed`            |
| `agent.list`, `agent.get`, `agent.timeline`                             | the job client                  | the count, or the agent                   |
| `loop.list`, `component.list`                                           | the job client                  | the count, `loops=4`                      |
| `admission.list`, `.get`, `.admit`, `.reject`, `.revoke`, `.delete`     | `internal/controller/admission` | the count, or the machine                 |
| `audit.get`, `audit.scan`                                               | `internal/audit`                | the count, or the entry                   |
| `timeline.list`                                                         | the `timeline` endpoint group   | the count, `events=12`                    |
| `reconciler.list`, `reconciler.results`                                 | `internal/reconciler`           | the count, `reconcilers=3` or `results=4` |
| `reconciler.get`, `.timeline`, `component.timeline`, `agent.config.get` | the reconciler, the job client  |                                           |
| `traces.read`                                                           | `internal/telemetry/traces`     | the trace ID                              |

Without them, `trace get` showed `GET /api/job` with only the two response
spans, because it leaves out the NATS calls. The trace did not tell what the
time of the request was for (osapi-io/osapi#866). `traces.read` is the HTTP call
to Jaeger, which no other span showed. An operation of one call, such as a file
`info`, has no span of its own: the span of its NATS call is enough. An
`agent.get` for a hostname, not a machine ID, has an `agent.list` under it,
because it scans the registry.

A span that reads one agent names its host. `agent.timeline`, `agent.config.get`
and each admission span that reads or changes a record have
`osapi.agent.hostname` beside the machine ID. The admission spans take the
hostname from the record that they read. Thus a trace of `GET /api/agent` says
which host each read was for. A `GET /api/audit` reads the whole log to count
the entries, so it puts its filters on the span of the request, above the
`audit.scan`. The attributes are `osapi.audit.writes`, `osapi.audit.user`,
`osapi.audit.operation`, `osapi.audit.status` and `osapi.audit.target`.

The controller takes DETAIL from two tables, `opCounts` and `opDetail` in
`internal/controller/endpoints/telemetry/tree.go`. `trace get` and the Traces
page show what it answers. Each had a copy of the rules, `internal/cli/trace.go`
and `trace-tree.ts`, until osapi-io/osapi#904.

`trace get` and the Traces page show what ran each span in the `ON` column. This
is the role of the service that made it: `controller`, `agent` or `cli`. A blank
cell had stood for the controller, and a reader had to know that. DETAIL names
each value as `key=value`, so a value says what it is: `host=debian-1` on a
`job.process`, `target=_all`, `agents=3`, `op=` and `target=` of a job. A failed
span leads with `error=`, and a value with a space is quoted, as in logfmt.
`--json` gives each span's whole `attributes` map instead.

The clocks of the hosts do not agree. Each host syncs to its own NTP server, and
on the lab the hub and the VMs were up to 30 ms apart. A span cannot start
before the span that caused it. Thus an agent's `job.process` that starts before
the controller's `job.publish` shows that the clock of the agent's host is
behind. The Traces page drew its bar to the left of its cause, and the trace was
longer than the request.

`tree` now moves such a span, and the spans under it, forward to the start of
its parent. It moves only a span of a different service from its parent, because
spans of one process share a clock. The answer gives the move as `clock_skew` on
the span, against the parent that the tree shows. The Traces page shows it in
amber beside the name. Jaeger's clock skew adjuster does the same for a child
that lasts longer than its parent, as a job lasts longer than its publish.
Better NTP makes the skew smaller, but it does not remove it: a span such as
`exec hostname` lasts about 1 ms.

`trace get` shows the size on `response.write`. The request span has the size
too, from otelecho, but its DETAIL stays the status. On `job.publish`, DETAIL is
the operation and the target that the caller gave, such as
`behavior.sysctl.get to debian-1`.

The NATS subject names one host by its machine ID, such as
`osapi.jobs.query.host.d530664e…`. Thus a renamed host still gets its jobs. The
subject stays in `messaging.destination.name`. A trace from before shows the
subject.

These choices are deliberate:

- **The agent span names the host.** `job.process` has `osapi.agent.hostname`,
  `osapi.agent.machine_id` and `host.arch`. The agent resolved them before the
  job, so a span looks up nothing. The resource of a span has only
  `service.name` and `service.version`. A tracer resource detector would look up
  the host again, and on a controller the host does not tell anything.

- **A skipped host is not an error.** Its `job.process` has `job.status`
  `skipped` and a `job.skipped` event. A timed-out agent is an event on
  `job.collect`, and is not an error of the request. Another failed job has the
  error status.

- **A read that finds nothing is not an error.** Its `job.process` has
  `job.status` `failed`, a `job.not_found` event with the message, and no error
  status. Its `behavior.<name>.<method>` span has `osapi.behavior.outcome`
  `error`, a `behavior.not_found` event with the message in
  `osapi.behavior.error`, and no error status. The answer is that the item is
  not on the host. A write or an action on an item that is not there has the
  error status on both spans. The change did not happen
  ([The status not_found](job-system.md#the-status-not_found),
  osapi-io/osapi#2209).

- **A fact that the agent leaves out is an event.** The fact of a gohai
  extension is part of each run of `agent-facts`. That run has the span
  `reconciler.reconcile`, and the `kv.put` of the facts. A failed extension, or
  a fact over 64 KiB, is a `facts.extension_left_out` event on that span. The
  event has the name of the extension in `osapi.extension`, its status in
  `osapi.status` and its error in `osapi.error`. The agent writes no audit
  entry, because an agent host keeps no audit log
  ([The facts of gohai extensions](providers.md#the-facts-of-gohai-extensions)).

- **A command span has no arguments.** An argument can hold a secret. The span
  has the program in `process.executable.name` and the exit code in
  `process.exit.code`.

- **Each call to NATS is a span, from nats-client.** osapi calls NATS only
  through nats-client, which makes a span for each call inside a trace. A call
  outside a trace, such as the setup of a stream at a start, makes no span.
  [The transport](../../ARCHITECTURE.md#the-transport) has the rule.

- **A first-start write has a root span and an audit entry**. A start of NATS,
  of the controller or of an agent makes certificates, keys and credentials. No
  request starts it, so no trace holds the work. Each write runs in a root span
  that names the file, and it writes one audit entry
  ([Changes with no request](audit.md#changes-with-no-request)):

  | Span                                                | Process            | Write                                                     |
  | --------------------------------------------------- | ------------------ | --------------------------------------------------------- |
  | `nats.operator.create`, `nats.operator.update`      | `osapi-nats`       | the operator and the credentials, or the revocation files |
  | `nats.tls_cert.create`, `nats.jetstream_key.create` | `osapi-nats`       | the certificate and the JetStream key                     |
  | `controller.api_cert.create`                        | `osapi-controller` | the self-signed certificate of the API                    |
  | `metrics.cert.create`                               | each process       | the certificate of a metrics server                       |
  | `audit.pending`                                     | NATS, controller   | the entries that wait, sent when the audit stream exists  |

  A span has `osapi.path`, and `audit.pending` has `osapi.audit.count`. No span
  has a key or a credential, and a test checks it.

- **A file write has no content.** `file.write`, from `internal/atomicfile`, has
  `file.path`, `file.mode` and `file.size`. A caller writes only a file whose
  content differs, so the span is a change.

- **The health endpoints and the files of the UI have no spans.** A probe and
  the UI call them each few seconds. Their traces hide the traces of the jobs.
  `GET /api/health/timeline` is the exception
  ([The timeline of a controller and of NATS](#the-timeline-of-a-controller-and-of-nats)).

Two tests hold the tree at the one place where it crosses a process: the headers
of the NATS message. The test in `internal/job/client` checks that:

- `job.publish` and `job.collect` are under the request
- the context that goes with the job is under `job.publish`, with the watch for
  the answers under `job.collect`

The test also checks that each read span is under the request, with its NATS
calls under it. It checks that a read span has the error status when the call
fails. The test in `internal/agent` gives the handler the context that
nats-client reads from the headers. It checks that `job.process` is a child of
it, with the host and the status.

### Reading a trace through the controller

`osapi client telemetry trace get --id <trace>` and the Traces page of the UI
show the span tree of a trace. They ask the controller, at
`GET /api/telemetry/trace/{id}`, with `trace:read`. The controller answers the
summary of the trace and its spans as a tree. Each span has ON, STATUS, DETAIL,
the span as the backend has it, and its children.

Without the query parameter `all`, it leaves out the NATS calls, moves the spans
under them up, and counts them. `--all` and the check box of the Traces page
send it. The controller asks the tracing backend. Thus the machine of the CLI
needs no access to the backend, as with the trace ID.

A token with a target scope gets a trace only when each `osapi.target` that its
spans record is in the scope. It gets 404 for a different trace.
[Permissions](permissions.md#a-tokens-target-scope) has the rule.

OpenTelemetry has no standard API to read a trace. The controller reads the
query API of Jaeger, `/api/v3/traces/{id}`, which answers OTLP JSON, at
`telemetry.tracing.url`. For Jaeger, that is the same address where a person
opens the UI, so one setting is enough. `internal/telemetry/traces` holds the
reader, and a different backend, for example Tempo, is a second reader beside
it. Without the setting, the route answers 503 and names the setting.

The backend gets the spans a few seconds after the request. The controller
answers 404 for a trace that it does not have yet, and the message says to try
again.

The CLI shows a span under its parent, with the host of the `job.process` above
it. STATUS is the job status on a `job.process`, `changed` or `unchanged` on a
behavior write, and `ok` or `error` on the other spans. DETAIL is the error of a
failed span, or what the span acted on: the inputs that a behavior records, a
file or a subject.

On a span with `http.response.status_code`, the request span, STATUS comes from
the code. A code of 500 or more is `error`. A code of 400 to 499 is the code and
its words, such as `404 not found`. A lower code gives `ok`, or `error` when the
span has an error status. The request span of a 404 has no error status, because
only the span under it failed. Thus the root of a refused request showed `ok`.
The controller builds the tree, so the CLI, the UI and the SDK show the same
status. `StatusTones` in `internal/cli/theme.go` makes each 4xx code a warning.
The catalog serves the tones to the UI, so the CLI and the UI color the code the
same.

The NATS calls are the bookkeeping of the job queue. They are most of the spans:
34 of the 42 of a package list on three hosts. The CLI leaves them out by
default and counts them, and a span under one moves up to the span above it.
Thus the tree shows the work: the request, each agent, each behavior, command
and file change.

`--all` shows the NATS calls. DETAIL says what each key is for, from the shape
of the key: `status: started`, `response`, `file record`, `registration`,
`drain flag`. The raw key stays in `--json` and in the backend. The UI shows the
same tree with a timing bar, and a check box for the NATS calls.

`NewTraceHandler` wraps `slog`, so that a log line has its trace and span IDs.
This connects a log to a trace without a separate correlation ID. For the same
reason, an audit entry has `trace_id`. Thus you can join three records of the
same request.

## Metrics run on their own port

The metrics port is `controller.metrics.port`, 9090 by default. It is separate
from the API port, 8080. Thus a scrape does not go through the authenticated
API, and a scraper needs no token. The tradeoff: the metrics port has no
authentication. Put it behind a firewall. Do not expose it. A metrics server can
serve HTTPS with its `tls` block ([TLS](configuration.md#tls)), which encrypts a
scrape but does not authenticate it. Its address in health starts with
`https://` then.

Three metrics are about liveness:

| Metric                        | Is                                              |
| ----------------------------- | ----------------------------------------------- |
| `osapi_component_up`          | whether a component reports itself healthy      |
| `osapi_subsystem_up`          | the same, one level down, per `SubsystemStatus` |
| `osapi_heartbeat_age_seconds` | how long since an agent last checked in         |

Six metrics count jobs:

| Metric                         | Recorded by | Is                                                                         |
| ------------------------------ | ----------- | -------------------------------------------------------------------------- |
| `osapi_jobs_created_total`     | controller  | each job that the controller published, one per target                     |
| `osapi_jobs_cut_total`         | controller  | each job that an agent cut at its stop, by `operation`, at its audit entry |
| `osapi_jobs_processed_total`   | agent       | each job that the agent finished, by `status`                              |
| `osapi_jobs_redelivered_total` | agent       | each message of a job that NATS gave the agent again, such as a cut job    |
| `osapi_jobs_active`            | agent       | the jobs that the agent runs now                                           |
| `osapi_job_duration_seconds`   | agent       | how long each job ran on the agent, as a histogram                         |

Eight metrics of the controller measure what each sink of the audit log sends,
by sink and by type. They start with `osapi_audit_sink_`
([The telemetry of a sink](audit.md#the-telemetry-of-a-sink)).

Each component also records `osapi_nats_client_operation_duration_seconds`, from
nats-client, for each call to NATS: by operation and by bucket or stream, with
`error_type` on a failure. A key or a subject is never a label. Each connection
gets the meter provider of its component, so each metrics server shows the calls
of its own component.

The agent records the use of each systemd slice under the root of the cgroups,
such as `system.slice` and `osapi.slice`. It also records the pressure of the
host. Each is a gauge from the last facts of the agent. Thus a dashboard shows
the use next to the limits
([The limits of a host](install.md#the-limits-of-a-host)):

| Metric                      | Labels                                                                  | Is                                         |
| --------------------------- | ----------------------------------------------------------------------- | ------------------------------------------ |
| `osapi_slice_memory_bytes`  | `slice`, `kind`: `current` or `peak`                                    | the memory of the slice                    |
| `osapi_slice_tasks`         | `slice`                                                                 | the tasks of the slice now                 |
| `osapi_slice_cpu_seconds`   | `slice`                                                                 | the CPU time of the slice since it started |
| `osapi_slice_io_bytes`      | `slice`, `direction`: `read` or `write`                                 | the bytes of the slice on all disks        |
| `osapi_host_pressure_ratio` | `resource`: `cpu`, `memory` or `io`; `kind`: `some` or `full`; `window` | the PSI of the host, from 0 to 1           |

`window` is `avg10`, `avg60` or `avg300`. The tasks of a slice are its
`pids.current`. A host with no cgroups has none of these points.

The controller records the rollout of the Cluster spec, and the upgrade of each
host ([The rollout](reconcilers.md#the-rollout)):

| Metric                                    | Labels                           | Is                                                                |
| ----------------------------------------- | -------------------------------- | ----------------------------------------------------------------- |
| `osapi_cluster_rollout_hosts`             | `state`                          | a gauge of the hosts of the rollout in each state                 |
| `osapi_cluster_rollout_revision`          |                                  | a gauge of the revision of the spec of the rollout                |
| `osapi_cluster_rollout_batch`             |                                  | a gauge of the batch that runs or waits, from 1                   |
| `osapi_cluster_rollout_gate_wait_seconds` |                                  | a gauge of how long the pending gate waited, 0 with none          |
| `osapi_cluster_upgrades_total`            | `result`, `from`, `to`, `reason` | each upgrade of the binary of a host                              |
| `osapi_cluster_upgrade_host_seconds`      | `result`                         | a histogram of the time from the cordon to the new agent `Ready`  |
| `osapi_cluster_rollout_batch_seconds`     |                                  | a histogram of the time from the start of a batch to its last end |

`state` is `waiting`, `running`, `done`, `failed` or `held`. `result` is `done`,
`failed` or `held`, and `from` and `to` are versions of osapi. `from` is
`unknown` for a held host, because its agent is offline. `reason` tells where a
failed upgrade stopped: `quiet`, `install`, `restart`, `uncordon`, `ready` or
`version`. It is `agent` for a held host. A scrape reads the gauges from the
record. The reconciler records the count and the histograms. No label has a key,
a secret or a hostname.

No metric measures the queue depth: the jobs that the API queued and that no
agent has taken. If you need it now, read it from the job status events in
`job-queue`. Know about this gap before you plan a dashboard.

### Profiles of the NATS process

`nats.server.pprof.enabled`, or `osapi nats start --nats-server-pprof-enabled`,
serves the Go profiles of the NATS process at `/debug/pprof/`, on
`127.0.0.1:<nats.server.pprof.port>` only, 6060 by default. It is off by
default. The `ProfPort` of nats-server binds to `nats.server.host`, which is
`0.0.0.0` when NATS serves other hosts, so osapi does not use it. Each user of
the host can read the profiles. The listener changes nothing, so it writes no
audit entry. It makes no span, as the metrics server makes none.

```bash
curl -s http://127.0.0.1:6060/debug/pprof/heap > heap.pb.gz
go tool pprof -top heap.pb.gz
```

A heap profile of the NATS of `controller-1` in the lab, under `just int` on
five VMs, on 29 December 2026:

| When                    | Live heap | `heap_alloc` | RSS     | Copies of messages for consumers | Block buffers | Direct gets |
| ----------------------- | --------- | ------------ | ------- | -------------------------------- | ------------- | ----------- |
| idle, after a restart   | 278 MB    | 323 MB       | 624 MB  | 71 MB                            | 102 MB        | 16 MB       |
| 27 minutes of the suite | 768 MB    | 1518 MB      | 1741 MB | 410 MB                           | 193 MB        | 28 MB       |
| after a GC in the suite | 250 MB    | 455 MB       | 657 MB  | 50 MB                            | 93 MB         | 16 MB       |

The heap is the buffers of nats-server that the last three columns name. A GC
frees them, so the heap does not leak. With no `GOMEMLIMIT`, the GC lets the
heap grow to two times the live heap first. The consumers of `job-queue` use
most of the CPU of NATS: 61% of a CPU profile of 20 seconds in the suite.
`job-queue` had 136441 keys of 106 MB. The timeline, `health status` and
`job list` read a full list of its keys. Such a list delivers each key, and
nats-server copies each value to deliver its headers.

## A sub-component has an address and a URL

The health response lists the sub-components of each component under its
registry entry, as `components`, sorted by name. The heartbeat names them
`controller.api`, `agent.metrics` and `nats.server`. Under its component, a
sub-component is `api`, `metrics` or `server`. `osapi client health status`
prints each component with its sub-components under it, as a tree. The answer
had them in one map of the whole fleet, keyed `controller.api`. The CLI and the
UI each matched the prefix to find the component (osapi-io/osapi#904).

`GET /api/health/status?component=controller|nats|agent` answers the health
status with only the components of that type in the registry, each with its
sub-components. `osapi client health status --component nats` prints it. Before
osapi-io/osapi#1257, `controller status`, `nats status` and `agent status` were
three commands of three groups for the same data.

The controller also checks its connection to NATS and to KV for each answer.
These are in `checks`, each with its name, its status and, when it failed, its
error. The check `reconcilers` is there too
([The health of the loops](reconcilers.md#the-health-of-the-loops)).

The answer also has `attention`: each thing that needs a person, the worst
first. Each of these has a line with its `tone`, `kind`, `hostname`, `name` and
`text`:

- a check that is not `ok`
- a component that is not `Ready` or has a condition
- a sub-component that is not `ok`
- a certificate that expires in 30 days or less, or that expired

A token with a target scope gets the lines of its hosts only. Each component of
the registry answers `health`, the worst tone of its status, its conditions and
its sub-components. It answers `parts` too, the count of its sub-components that
are `ok`, such as `2/3`. The tones are `ok`, `warn` and `err`, as `cli.ToneOf`
gives them.

Three more parts of the answer have a `tone`:

| Field          | Has                                                                                                                                                                       |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `agents`       | `tone`: the worst tone of a line of an agent, else `warn` when fewer agents are `Ready` than admitted, else `ok`                                                          |
| `fips`         | `approved` counts the processes whose `fips_approved` is true, and `total` the processes that report a mode. `tone` is `warn` when `approved` is below `total`, else `ok` |
| `certificates` | `tone`, for a token with `pki:read`: `err` when a certificate expires in 30 days or less or expired, `warn` when the list cannot be read, else `ok`                       |

`fips` leaves out a host that asks to join, and is absent when no process
reports a mode. `osapi client health status` prints the lines, the counts of the
agents and these tones. The dashboard shows the lines as its Needs attention
list. Its Agents, Certificates and FIPS rows take these tones
([The dashboard](ui.md#the-dashboard)).

Each sub-component can have two endpoints:

| Field     | Is                                       | Comes from                |
| --------- | ---------------------------------------- | ------------------------- |
| `address` | the endpoint that the process listens on | the listen host and port  |
| `url`     | the location where a person opens it     | a `url` key in the config |

No code reads `address` to connect. A process connects through its own config:
the CLI uses `controller.client.url`, and the exporter uses
`telemetry.tracing.otlp_endpoint`. Thus `address` shows the bind address, and on
a host that listens on all interfaces it is `0.0.0.0`. A person cannot open that
address.

osapi does not calculate `url`. Only the operator knows the path from a person
to the process: a tailnet name, a reverse proxy or an SSH tunnel. Thus `url`
comes only from the config. When the key is empty, the response does not include
`url`. The output is the same as before.

osapi checks that each `url` is an absolute `http` or `https` URL with a host.
It checks this when it loads the config, with the `http_url` rule of the
validator. The port and the path are optional. `nats.server.url` is different. A
person reaches NATS with a client, not a browser. Thus it must start with
`nats://` or `tls://`. osapi does not send a request to a URL.

| Sub-component        | `address` from                         | `url` from                |
| -------------------- | -------------------------------------- | ------------------------- |
| `controller.api`     | `controller.api.host` and `.port`      | `controller.api.url`      |
| `controller.ui`      | `controller.api.host` and `.port`      | `controller.ui.url`       |
| `controller.metrics` | `controller.metrics.host` and `.port`  | `controller.metrics.url`  |
| `controller.tracing` | `telemetry.tracing.otlp_endpoint`      | `telemetry.tracing.url`   |
| `agent.metrics`      | `agent.metrics.host` and `.port`       | `agent.metrics.url`       |
| `nats.server`        | `nats.server.host` and `.port`         | `nats.server.url`         |
| `nats.metrics`       | `nats.server.metrics.host` and `.port` | `nats.server.metrics.url` |

Each listener that osapi starts has a `host` key for its bind address. The API
got `controller.api.host` with the `url` field. Before that, the API listened on
all interfaces, and the health response showed `0.0.0.0` as a fixed string. An
empty `controller.api.host` keeps that behavior. The UI uses the listener of the
API. Thus you cannot bind the UI to `127.0.0.1` and the API to all interfaces.
Set the two together.

Tracing is different from the other sub-components. It listens on nothing: it
sends spans to `otlp_endpoint`. Thus its `address` is that destination, as
`grpc://<otlp_endpoint>`, or `grpcs://` when `telemetry.tracing.tls.enabled` is
on, and only when the exporter is `otlp`. It is the one `address` that is not a
bind address. `telemetry.tracing.url` points to the trace viewer, for example
Jaeger. osapi does not run that viewer. The URL lets a person go from the health
output to the traces.

Each process sends its sub-components in its heartbeat, in
`job.SubComponentInfo`: the controller from `internal/controller/heartbeat.go`,
an agent and the NATS server from theirs. The health handler also gets the
sub-components of the controller from `internal/controller/handlers.go`, as
`health.SubComponentInfo`. An entry from the registry replaces an entry of the
same name, thus the heartbeat is the copy that a person sees. Both structs get
`url` with `omitempty`. An agent of an older version sends no `url`, and the
controller shows only its `address`.

`controller.pki` and `controller.heartbeat` have the state of their loops
([The health of the loops](reconcilers.md#the-health-of-the-loops)). With the
status `error`, a sub-component has the reason in `error`, such as the name of
the loop and its error.

Each registration has the build version of the component's binary, such as
`v0.2.1-0.20261119003517-f6bc5af55ceb`, which ends with the commit. `cmd` has it
from `appVersion()` and gives it to the agent (`SetVersion`), to the controller
(`controller.WithVersion`) and to the NATS server. The health status has it on
each registry entry as `version`. `health status` prints a VERSION column. The
dashboard shows it on each component row.

The top-level `version` of the health status is the controller's, which is also
the UI's: the controller serves the UI from its own binary. The controller and
the NATS server had a literal `0.1.0` (osapi-io/osapi#878).

Each registration also has the process metrics of the component itself, as
`process`: its CPU share, its RSS and its goroutine count. The process
conditions, such as memory pressure, come from them. gohai reads the process.
`Read` of its process collector, with the component's own PID, reads that one
process and not the others (osapi-io/gohai#305).

The CPU share is the difference of gohai's `cpu_seconds` between two heartbeats,
over the time between them. Thus a spike shows in the next heartbeat, and an
average since start does not hide it. The goroutine count comes from the Go
runtime (osapi-io/osapi#960). osapi-io/osapi#1680 adds the NATS server that the
process is on, as `nats`. It is not built yet, and
[the message bus](transport.md#the-server-that-each-process-is-on) has its
design.

An agent's row in the registry takes the agent's scheduling state from its
registration, as `agent list` does. A drained agent is `Draining` or `Cordoned`,
in amber. An agent with no state is `Ready`. The API always gives `state`.

The agent had a `status` field too, which was always `Ready`. It is removed. The
entry had the literal `Ready`, so `health status` showed a drained agent as
ready while `agent list` showed it as cordoned (osapi-io/osapi#879). The
controller and the NATS server have no scheduling state, and their `Ready` means
that they are registered.

`agent list` and the health status take an agent's state by one rule,
`job.EffectiveState`, from the state the agent reported and its drain flag. A
drain that the agent has not applied yet is `Draining`, and it is `Cordoned`
only once the agent reports that its consumers stopped. `agent list` had said
`Cordoned` as soon as the flag was set, while the agent could still be running
jobs (osapi-io/osapi#884). The page of the agent in the UI waits for `Cordoned`
before it clears the feedback of a drain.

The `agents` count of the health status, the dashboard's Agents tile, follows
the same state. `ready` counts the agents whose state is `Ready`, and `total`
counts each registered agent. A drained agent is in `total` and not in `ready`.
The count had `ready` equal to `total`, so the tile said `3/3 ready` with an
agent cordoned.

`admitted` counts the machines whose admission record is `admitted`, from the
`admission.list` read of the enrollment bucket. It is the count that the fleet
must have, and `ready` is the count that it has. The tile shows
`ready/admitted`. A machine that stopped reporting leaves the registry, so it is
not in `total`, but it stays in `admitted` until
[delete_after](admission.md#machines-that-stop-reporting) deletes it. Thus the
tile shows `5/6` for a fleet with one host down, where `ready/total` showed
`5/5`. `osapi client health status` prints the three counts. A token with a
target scope gets no `agents` count, and thus no `admitted`
([Permissions](permissions.md#a-tokens-target-scope)). The health status keeps
its metrics in a cache for 15 seconds, `metricsCacheTTL`, and the
`health-metrics` loop refreshes it. Thus the span `admission.list` is in the
trace of a run of that loop. A request that finds a stale cache reads again with
no trace and no audit entry, because the controller does not trace or record
`/api/health`. A list that fails fails the stats of the agents, as a failed read
of the registry does.

The agent takes jobs only when it is `Ready`, with one set of consumers.
`startConsumers` at startup starts them only in `Ready`, because the loops start
first. The `agent-config` loop can find the drain flag and cordon the agent
before startup reaches the consumers. Starting consumers while a set runs does
nothing, and stopping them clears the set, so a drain always stops every
consumer it waits for.

Before osapi-io/osapi#876, an agent that started with its drain flag set took
jobs while cordoned. The undrain started a second set over the first. The next
drain waited for the first set forever, inside the heartbeat. Thus the agent
stopped heartbeating and dropped out of the registry, though the process ran.

A drain never holds a loop. It cancels the consumers, moves the agent to
`Draining` and returns, and a goroutine waits for the cancelled set and moves
the agent to `Cordoned`. Each set has its own wait group, so a drain waits only
for the set it cancelled.

When the consumers have not stopped after a minute, the agent logs a warning. It
also reports the `DrainStuck` condition, amber in the CLI and the UI. It goes on
heartbeating. An undrain that comes while the agent is still `Draining` applies
once the drain has finished.

An agent that cannot make or bind its job consumers reports the
`ConsumersUnavailable` condition and stays `Ready`. Refer to
[an agent without its consumers](job-system.md#an-agent-without-its-consumers).

`osapi client health status`, and the `status` command of `agent`, `controller`
and `nats`, print the components from their type, as each command does
([the CLI](cli.md#output-comes-from-the-output-type)). Each sub-component is a
row under its component, as a tree. The address and the URL are columns, so a
long URL is not cut. A column with no value in any row is left out:

```
Components (1):
  TYPE          HOSTNAME  STATUS  CONDITIONS  ADDRESS                URL
  controller    hub       Ready   -
  ├─ api                  ok      -           http://0.0.0.0:8080    http://hub.example.ts.net:8080/
  ├─ heartbeat            ok      -
  ├─ metrics              ok      -           http://127.0.0.1:9090
  └─ tracing              ok      -           grpc://127.0.0.1:4317  http://hub.example.ts.net:16686/
```

This replaced `displayComponentTable` in `cmd/`, which put the URL on a line of
its own under each row (osapi-io/osapi#904).

The dashboard has the same layout. `ComponentRow` in
`ui/src/components/domain/component-row.tsx` puts the URL on a line under the
row. An `http` or `https` URL is a link in the logo's cyan that opens in a new
tab, as the [UI colors](ui.md) say. A URL with a different scheme, such as
`tls://`, is text, because a browser cannot open it. The text has the same cyan,
so each URL of a card has one color.

## The timeline of a controller and of NATS

An agent has a timeline of its events. Each controller and each NATS server has
one too, and it is the history of the live status that `health status` shows.
The process writes the events of its own process to the state bucket, which has
no expiry, under `component.<type>.<host>.<event>.<unix nanoseconds>`. The
heartbeat of the process writes them, with `Heartbeat.Event`, each in a root
span `component.event` with `osapi.component.type` and `osapi.component.event`.
A write that fails is logged, and the process runs on.

| Event            | When                                         | Message                                             |
| ---------------- | -------------------------------------------- | --------------------------------------------------- |
| `started`        | the first registration that NATS takes       | `Started version <version>`                         |
| `stopped`        | the process stops                            | `Stopped`                                           |
| `health_changed` | a sub-component has a new status             | the name, the old and the new status, and the error |
| `lease_taken`    | a controller takes the lease of a reconciler | the reconciler                                      |
| `lease_lost`     | a controller loses that lease                | the reconciler                                      |
| `cert_rotated`   | the NATS server serves its next certificate  | the fingerprints of the two certificates            |

The controller and NATS read their config when they start. Thus a new config is
a `stopped` and a `started`. The timeline of the Cluster reconciler has each
apply of a config to a host
([A reconcile of a host](reconcilers.md#a-reconcile-of-a-host)). NATS may write
in the state bucket only its offer of the next certificate and its own events,
`component.nats.>`.

`GET /api/health/timeline` and `osapi client health timeline list` read the
events, newest first. The method has the permission `health:read`. It is a
[cursor list](api.md#a-list-is-items-and-total_items),
`.Pages("after", "next")`. `next` is the time of the last event of the page, in
unix nanoseconds. A page does not end between two events with the same time. The
inputs are in the query:

| Input       | Validator                               | Default    |
| ----------- | --------------------------------------- | ---------- |
| `component` | `omitempty,enum`, `types.ComponentType` | each type  |
| `host`      | `omitempty,min=1,max=255`               | each host  |
| `limit`     | `min=1,max=500`                         | 100        |
| `after`     | `omitempty,max=19`, digits              | the newest |

Each item has `time`, `component`, `host`, `event` and `message`. The events of
an agent are in its own timeline, so `component=agent` gives none. A token with
a target scope gets only the events of its hosts. The command ends in a verb, as
`agent facts list` does, so `TestCommandShape` accepts it.

The read has a trace and no audit entry. The audit middleware skips
`/api/health`. The `untraced` rule of the API skips `/api/health` too, but it
lets `GET /api/health/timeline` through, because a person asks for it. The
request has a span, and `component.timeline` and its KV reads are under it. The
liveness probe, the readiness probe and the status poll stay untraced. No event
has a secret: a message has a version, a name, a status and a fingerprint.

## Behaviors measure their own work

A [behavior](behaviors.md) gets telemetry, and you write no telemetry code.
`internal/behaviors/telemetry.go` wraps each method call. Thus osapi measures a
new behavior when you register it. Providers that are not behaviors yet record
none of this.

Each call opens a span with the name `behavior.<name>.<method>`, under the job
span of the agent. Thus a trace goes from the API request, through the queue, to
the method that did the work. The span has `osapi.behavior.name`, `.method`,
`.verb`, `.outcome` and `.changed`.

osapi adds two kinds of input field as `osapi.behavior.input.<field>`: the field
that the method names with `.Key`, and each field with the tag
`telemetry:"attr"`. It adds no other field, and never a field of type
`secret.Value`. Thus a password cannot get into a trace by accident. managedfile
tags `path`, because its methods have no `.Key`. Thus the span of a file write
that sysctl causes shows the file.

The same wrapper makes three metrics, through the meter provider of the agent:

| Metric                            | Is                                                   |
| --------------------------------- | ---------------------------------------------------- |
| `osapi_behavior_calls_total`      | calls, by behavior, method and outcome               |
| `osapi_behavior_duration_seconds` | how long each call took, by behavior and method      |
| `osapi_behavior_changes_total`    | writes that changed the host, by behavior and method |

`osapi dsl behavior get --name <name>` prints the span and metric names of a
behavior. It also prints which inputs osapi records.

## Conditions are a yes or no, not a number

`EvaluateProcessConditions` in `internal/agent/condition.go` returns three
booleans. Each has a reason string. A metric is a number over time. A condition
is an answer now. A fleet view needs that answer to show that a host is
degraded, so that an operator does not have to read a graph.

| Condition                 | True when                                 | Default                         |
| ------------------------- | ----------------------------------------- | ------------------------------- |
| `ConditionHighLoad`       | 1-minute load average > CPUs × multiplier | `high_load_multiplier: 2.0`     |
| `ConditionMemoryPressure` | memory used % over the threshold          | `memory_pressure_threshold: 90` |
| `ConditionDiskPressure`   | **any** mount over the threshold          | `disk_pressure_threshold: 90`   |

The three are under `agent.conditions` in `osapi.yaml`.

Each component sets `LimitsNear` while it is near a cap of its unit
([The limits of a host](install.md#the-limits-of-a-host)). The reason names each
cap and each pressure, with its numbers:

| True when                                                                                                       | Key, and its default                      |
| --------------------------------------------------------------------------------------------------------------- | ----------------------------------------- |
| the RSS of the process is at the percent or more of `MemoryHigh` or `MemoryMax` of its unit, as systemd reads   | `<component>.resources.near_percent: 90`  |
| for the agent, the PSI `some` of the last 60 seconds of the CPU, the memory or the IO is at the percent or more | `agent.conditions.pressure_threshold: 20` |

A value of 0 turns the check off. The check uses the RSS, not `memory.current`
of the unit. `memory.current` counts the page cache, which the kernel takes back
first. Thus NATS with its file store is near `MemoryHigh` at most times. The PSI
is of the host, because gohai reads no PSI of a unit. `LimitsDiffer` is the
other condition of the limits. Health and the page of the agent show the two.
The controller sets `AuditSinkBehind` on its own registration. It is true while
a sink of the audit log has `controller.audit.behind` entries or more to send
([A sink that falls behind](audit.md#a-sink-that-falls-behind)). It also sets
`AuditBehind` while an entry of a write waits for the audit log
([The write outlives the request](audit.md#the-write-outlives-the-request)). It
sets `VaultUnreachable` while a vault does not answer the read of its health in
`controller.secrets.timeout`
([The health of a vault](vaults.md#the-health-of-a-vault)). Other conditions of
the agent have no threshold, such as `FactsIncomplete`. It names each gohai
extension whose fact the last facts do not have in full
([The facts of gohai extensions](providers.md#the-facts-of-gohai-extensions)).
Two details can surprise you:

- The high-load condition changes with the CPU count. It is not absolute. A 2.0
  multiplier means load 8 on a four-core machine, and load 64 on a 32-core
  machine.
- Disk pressure examines each mount. It becomes true on the first mount that is
  over the threshold. Thus a full `/boot` degrades the host.

Each condition has the numbers that made it true, for example
`"load 9.12, threshold 8.00 for 4 CPUs"`. Thus an operator does not have to find
the numbers to decide if the condition is important.

**The API gives only the conditions that are true.** `agent list` and
`agent get` leave out a condition that is false. A condition in the answer has
no `status` field. The health status gives the same set, as a list of names, and
the reason of each in `reasons`. The agent's registration keeps all three, with
the time of each change. The notifier reads them from there, and thus it sees
when a condition becomes false. The UI, the CLI and the health registry each
removed the false conditions by themselves (osapi-io/osapi#904).

## Where this connects

[The audit trail](audit.md) has the `trace_id` on an audit entry, and how it
joins to a log line.

The published site has the health endpoints that an orchestrator polls. They are
separate from these metrics, and an operator looks for them there.

[Configuration](configuration.md) has `telemetry` as a config section.

______________________________________________________________________

Written from `internal/telemetry/`.
