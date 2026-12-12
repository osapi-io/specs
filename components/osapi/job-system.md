# The job system

osapi queues work for a managed host. It does not call the host. The controller
runs nothing itself. It writes a job, announces it and waits. An agent takes the
job, runs a provider, and writes a response back.

All of the difficult parts of the system come from that split:

- at-least-once delivery
- the idempotency that the providers must have
- two independent timeouts
- a result for each host, not one answer

```
REST API → job client → NATS → agent → provider
                ↓                  ↓
            job-queue         job-responses
```

## A job is stored before it is announced

The definition goes to the `job-queue` bucket under `jobs.{job-id}` first. Only
after that does a notification go out. **The notification has the identity of
the job, not its content.** An agent that gets one reads the definition. Thus
nothing on the wire must be trusted or kept in sync.

The definition holds the job's ID, its created time, its NATS subject, the
target that the request gave (`_all`, a hostname or a label) and its operation.
The job list and `osapi client job get` show the target from it, not the one
host that answered. A job stored before targets were kept has none, and the API
gives the host that answered. A token with a target scope sees only the jobs
whose stored target is in its scope. Thus a list for a scoped token reads the
definition of each job before it counts and pages them, and an unscoped list
reads only its page. [Permissions](permissions.md#a-tokens-target-scope) has the
rule. The answer of `GET /api/job/{id}` has the responses and the agent states
as lists sorted by hostname, each with its hostname, and the operation as its
`type` and its `data`. The controller writes the definition inside a signed
envelope. Each reader of the definition, the list, the detail and a retry
included, takes the envelope's payload and checks its signature with the
controller's key first. A reader that parsed the envelope as the definition
would find no created time and no operation.

### A secret in the definition is sealed

Built in osapi-io/osapi#1247. The job client seals each `secret.Value` of the
data before it stores the definition (`request` in `internal/job/client`,
`internal/secret/seal`):

1. It makes a new random 256-bit job key, and encrypts each secret value that is
   not empty with it, with AES-256-GCM and a new random nonce. The job ID is the
   additional data, so a value that somebody copies to a different job does not
   open. The data has each value as the string `sealed:<base64>`, in the field
   of the value. Thus the data has the same shape, and `secret.Value` reads it
   as a string.
2. It makes a new P-256 key for the job, and seals the job key to the P-256 key
   of each agent that the target can reach. The key-encryption key is
   HKDF-SHA256 of the ECDH secret, and AES-256-GCM encrypts the job key with it.
   `job.Recipients` gives the agents: each agent that takes jobs for `_all`,
   `_any` or a label, and the agent of one host. The admission store gives the
   P-256 key of each agent. An agent with no key gets no sealed key.
3. The operation has `sealed_keys`, a map from machine ID to the sealed job key,
   and `sealed_from`, the public P-256 key that sealed them. The signed envelope
   covers them, so an agent knows that the controller sealed the job.

The job key is the only part that has one copy for each agent. Thus a large
value goes in the job one time, also to `_all`. JetStream, the job KV and the
audit log never see the value.

Each algorithm is a FIPS 140-3 approved algorithm from the Go standard library,
and the seal has one construction (osapi-io/osapi#1382). The osapi docs page of
secrets has the wire format. Each GCM nonce is random, from
`cipher.NewGCMWithRandomNonce`, because FIPS 140-3 only mode refuses a nonce
that the caller selects.

The agent opens its own job key with its P-256 key when it takes the job
(`openJob` in `internal/agent`). The dispatch of a behavior decodes the input
into the type of the method, opens each `secret.Value` with `secret.Map`, and
gives the provider the input. The values live only in that call. A job with no
key for the agent fails with `seal.ErrNotSealedToAgent`, "the job was not sealed
to this agent", and does not run. Such an agent joined after the controller
queued the job, or has no P-256 key. A retry keeps the sealed keys of the job,
so it reaches only the same agents.

PKI is always on (osapi-io/osapi#1307), so the controller has the P-256 key of
each admitted agent. A job client with no agent keys, such as the one of an
agent, refuses a job with a secret with `client.ErrNoAgentKeys`. Thus no secret
goes in a job as plain text.

osapi records the status as **events that it only adds**. It does not change a
field. Thus the history of a job stays after the job. Later, a reader can see
that something was queued, started and failed, in that order.

`internal/config/nats.go` declares a **separate bucket** for results,
`job-responses`. The agent does not write to it: `WriteJobResponse` puts each
result in `job-queue` under `responses.{job-id}.{host}.{time}`. Thus
`job-responses` stays empty, and its TTL limits nothing. osapi-io/osapi#1095
decides whether to remove the bucket or to write the results to it.

## Routing and targeting

An operation goes to a dot-notation subject under one of two prefixes:
`jobs.query` for reads, `jobs.modify` for writes. The split lets a consumer
subscribe to one class of work, and not filter out the other.

**The prefix has a namespace. It is not a literal.** `internal/job/subjects.go`
makes the two from a base that a deployment can change. Thus do not hardcode
`jobs.query`.

A target resolves in four ways.

| Target           | Means                                      |
| ---------------- | ------------------------------------------ |
| a hostname       | that one host                              |
| a machine ID     | that one machine, whatever it calls itself |
| `_all`, `_any`   | a broadcast                                |
| a label selector | every host matching                        |

`job.ExpectedAgentHostnames` decides which agents must answer a broadcast. Thus
a broadcast can report a host that did not answer. It does not return fewer rows
without a signal.

## Delivery is at-least-once, and the agent owes idempotency

The bus can deliver the same job two times. Nothing prevents it. Thus **the
agent checks before it runs the job**. `HasJobResponse` asks if osapi already
recorded a response for that job. If it did, the agent acknowledges the message
and runs nothing again.

Four operations make this important in practice, because nobody can make them
safe to do again:

- `command.exec`
- `command.shell`
- `power.reboot`
- `power.shutdown`

A change that can cut the host off from NATS, such as a netplan change, is the
exception. The agent acknowledges its message before the change, so NATS does
not send it again at reconnect. Its first result is `pending`, and a confirm job
from the controller or the rescue on the host writes the final result. A job can
thus have two results for one host. The job shows the last one.
[Pending changes](pending-changes.md) has the steps.

**A job that ran is complete.** The agent acknowledges after it records a
response, for success and for failure. Thus a new delivery does not try a failed
operation again. A failure is a result, not a reason to try again.

### When the response cannot be written

The operation already ran. If the agent does not acknowledge the message, the
bus delivers it again, and the operation runs a second time. That is worse than
the loss of the record. Thus the agent tries to record the failure, and
acknowledges the message in all cases.

### Which failures terminate a message

A malformed payload, a subject that the agent cannot parse, and a failed
signature stop the message immediately. None of them can succeed on a second
try.

A failure to read the job data can be temporary. Thus the agent lets the bus
deliver the message again. `internal/agent/handler.go` makes that decision.

### Consumer defaults

`MaxDeliver` is 5 and `AckWait` is 2m. `agent start` declares them as the
defaults of `agent.consumer.max_deliver` and `agent.consumer.ack_wait`, in
`internal/cli/commands/agentcmd/defaults.go`. A deployment can change the two.

An operation that runs longer than `AckWait` is **not** delivered again during
the work, because the agent extends the deadline while the work runs. The
keepalive in `internal/agent/handler.go` does that.

A job runs for 15 minutes at most, which is longer than each limit of the work
in it, such as the ten minutes of a command. At 15 minutes the agent records the
job as failed, stops the keepalive, and takes the next job. A behavior that does
not obey its context, such as a read of a mount that hangs, keeps running in the
background, and the agent logs it (osapi-io/osapi#1790).

### An idle consumer goes away

Each consumer of an agent is durable, and its name has the machine ID of the
agent: `query_direct_<id>`, `modify_label_group_web_<hash>_<id>`. An agent has
six or more. The name of a label consumer has the label subject, such as
`group.web`, with `_` in place of each character that is not a letter or a
digit. `<hash>` is the first 8 hex digits of the SHA-256 of the subject. Thus
two labels that give the same text, such as `group: web.dev` and
`group: web-dev`, get different consumers. With one name, the `CreateOrUpdate`
of one label replaces the filter of the other.
`agent.consumer.inactive_threshold` sets the `InactiveThreshold` of each, 24h by
default. NATS removes a consumer that has no fetch for that time. An agent that
starts again in that time continues with the same consumers.

Without a threshold, a host that gets a new machine ID, such as a rebuilt VM,
keeps its old consumers in `osapi-JOBS` with no end. They can reach a consumer
limit that the server or the account sets, and then no agent can make its
consumers.

The agent makes each consumer with `CreateOrUpdate` each time it starts. Thus a
consumer that had no threshold gets it at the next start of its agent. An old
consumer whose agent does not start again has no threshold. It stays until a
person removes it.

**A new consumer gets only the jobs that come after it.** The agent makes each
consumer with `DeliverNew`. Thus a new host, a new machine ID or a new label
does not run the jobs that the stream kept from before the consumer existed. A
durable consumer keeps its position. Thus an agent that starts again with the
same consumers gets the jobs that came while it was away. A start time on the
agent cannot do that, so the deliver policy is the start point
(osapi-io/osapi#1169).

**Keep the threshold at or above `nats.stream.max_age`.** Then the consumer of
an agent that is away stays while the stream keeps a job for it. A consumer that
NATS removed is made again with `DeliverNew`, and the agent does not get the
jobs that came while it was away.

NATS does not change the deliver policy of a consumer that exists. When
`CreateOrUpdateConsumer` fails, the job client looks at the consumer that
exists, with `ConsumerInfo` of nats-client. If its deliver policy is different,
such as a consumer that an earlier build made with `DeliverAll`, the client
removes the consumer with `ConsumerDelete`, makes it again and logs a warning
(osapi-io/osapi#2181). Thus an upgraded agent gets its consumers with no person.

A drained agent does not fetch. Thus a drain that is longer than the threshold
removes the consumers of the agent, and the undrain makes them again.

### An agent without its consumers

When the agent cannot make or bind a consumer, for example when the stream has
its maximum number of consumers, it logs the error, reports the
`ConsumersUnavailable` condition, and tries again each 10 seconds. The reason of
the condition gives the number of consumers that do not run and the error of one
of them. The condition clears when each consumer runs, or when a drain stops
them. `startConsumer` in `internal/agent/consumer.go` does this.

The scheduling state stays `Ready`. The state is the drain state that an
operator sets, and the controller reads it to decide which agents must answer a
broadcast. The condition is the signal that the agent is not ready. A broadcast
still waits for the agent and shows a `timeout` row when it does not answer, so
the result does not lose the host without a signal.

## Three limits, bounding different things

Operators misunderstand this part most often.

| Clock                        | Default       | Bounds                                                 |
| ---------------------------- | ------------- | ------------------------------------------------------ |
| `controller.api.job_timeout` | `30s`         | how long the controller waits for an answer            |
| the agent's command deadline | per operation | how long the work may run                              |
| `DefaultCommandTimeout`      | `10m`         | the **ceiling** on any command, applied to all of them |

**Know the difference between the first two.** The controller stops its wait a
long time before the work must stop. Thus "timed out" means that the controller
stopped. It does not tell if the operation ran or still runs.

The ten minutes is a maximum, not a fallback. `internal/exec` always wraps the
context of each command in it. Thus a caller can ask for less time, but not for
more. Refer to [running commands](exec.md).

If you cancel the API request, a running operation does not stop. `job delete`
removes the queue entry, not the process. An operation stops for one of three
reasons:

- its own deadline
- the ten-minute maximum
- the agent stops

## What a caller gets back

The result for each host has one of five statuses. The difference between them
is important.

| Status    | Means                                                  |
| --------- | ------------------------------------------------------ |
| `ok`      | it ran and succeeded                                   |
| `failed`  | it ran and did not succeed                             |
| `skipped` | it does not apply to that host's OS family             |
| `timeout` | the controller stopped waiting; unknown whether it ran |
| `pending` | it ran, and the controller has not confirmed it yet    |

The controller computes the status of a host from the events, not from the last
event. Each status has a rank in `job.StatusPriority` (`internal/job/types.go`),
and the host takes the event of the highest rank: submitted 0, acknowledged 1,
started 2, `pending` 3, failed and skipped 4, completed and retried 5, refused
6\. A final result thus outranks `pending`, and a late `started` event never
replaces a result. The timeline of the job shows each event in the order that it
happened: a change that was rolled back shows `pending` and then `failed`.

`pkg/sdk/client/status.go` has them. `internal/job/client/client.go` makes the
timeout row. No agent reports it. That is why it cannot tell more.

A failure has a **machine-readable cause** next to its message. Thus a caller
uses the cause to decide, and does not parse prose. A cause that a reader does
not know is still a cause. Show it. Do not hide it.

### The status not_found

This is the design of osapi-io/osapi#2209. Nobody built it yet. A read job ends
in its own terminal status, `not_found`, when its provider answers that the host
does not have the item. The job list, the dashboard and osapi-orchestrator do
not count a `not_found` job as a failure, as they do not count a `skipped` job.
The API still answers 404 for one host.

Now such an answer is a failed job with the cause `not_found`, and it looks like
a fault. On 12 December 2026, 774 of 921 failed jobs on the lab were reads that
found nothing. This counts them again, with the CLI config of the lab:

```sh
total=$(osapi client job list --status failed --limit 1 --json | jq '.status_counts.failed')
for o in $(seq 0 100 "$total"); do
  osapi client job list --status failed --limit 100 --offset "$o" --json \
    | jq '[.items[] | select((.operation.type // "") | test("\\.(get|list)$"))
        | select((.error // "") | test("not found$|no pending change"))] | length'
done | paste -sd+ - | bc
```

#### Which answers are not_found

A job is `not_found` when its method is a read and the error of its provider
wraps `provider.ErrNotFound`. `classifyProviderError` makes that error the cause
`not_found` now. The owner decided this on 12 December 2026. A read that finds
no item gives an answer. A write or an action that finds no item did not make
the change that the caller asked for. Thus a workflow must stop on it.

The agent finds the method of the job in the registry of its binary, by the
operation of the job, and reads its verb. Only the verb `read` gives
`not_found`. These reads end in `not_found`:

- a get or a list of an item that the host does not have, such as a service, a
  package or a sysctl entry
- `pending get` of a job with no pending change

These stay `failed`, with the cause `not_found` and the message:

- a write or an action on an item that is not there, for example:
  - the restart of a service that osapi did not deploy
  - the update of an interface that the host does not have
- the signal of a process that is gone. The integration tests that make such
  jobs go with osapi-io/osapi#2210.

A different cause, such as `not_managed` or `not_installed`, stays `failed`.
Thus a step of the orchestrator that writes on an item that is not there still
fails, and the step stops.

#### The status at each layer

This table is for a read. A write and an action do not change.

| Layer                                  | Now                           | After                          |
| -------------------------------------- | ----------------------------- | ------------------------------ |
| the event of a host (`AgentJobStatus`) | `failed`, cause `not_found`   | `not_found`, cause `not_found` |
| the row of a host (`RowStatus`)        | `failed`                      | `not_found`                    |
| the job (`JobStatus`)                  | `failed` or `partial_failure` | the table below                |
| the answer of the API for one host     | 404, reason `not_found`       | 404, reason `not_found`        |
| the answer of the API for a broadcast  | 200, a `failed` row           | 200, a `not_found` row         |

The agent writes the status event `status.<id>.not_found.<host>.<ts>`. Thus the
job list and the dashboard count it from the names of the keys, with no read of
a response, as for `skipped`. `job.StatusPriority` gives it 4, the rank of
`failed` and `skipped`. The response keeps the cause `not_found` and the
message.

For one host, the job client makes a `not_found` response `job.ErrNotFound`, as
it does now for a failed response with that cause. Thus `apierr.IsMissing` and
`sentinelFor` do not change. The route still answers 404 for one host.

`computeStatusFromEvents` and `computeStatusFromKeyNames` give the status of the
job by one rule, as they do for `skipped`. The first row that matches the hosts
gives the status:

| The hosts                                                    | The job           |
| ------------------------------------------------------------ | ----------------- |
| no host has an event                                         | `submitted`       |
| one or more `acknowledged` or `started`                      | `processing`      |
| one or more `failed` or `refused`, and one or more completed | `partial_failure` |
| one or more `pending`                                        | `processing`      |
| one or more `failed` or `refused`, and no completed          | `failed`          |
| one or more completed, and the rest `skipped` or `not_found` | `completed`       |
| one or more `not_found`, and the rest `skipped`              | `not_found`       |
| each `skipped`                                               | `skipped`         |

`submitted` and `processing` are not final. A `pending` host can still change
its result, by the confirm or by the rescue, so its job is `processing` until
then. Now the two copies of the rule do not agree on a `pending` host
(osapi-io/osapi#2278). `job list` gives `completed` for one host completed and
one `pending`, and `job get` gives `submitted`.

Thus a broadcast `sysctl get` on 20 hosts, of which 5 have the key, is
`completed`, and its answer has 15 rows `not_found`. Now each of the two has its
own copy of the rule. The build moves the rule into one function that the two
call.

`osapi client job list --status not_found` gives these jobs, and the counts of
the list have `not_found`. A full job store removes a `not_found` job as a
finished job. The timeline of a job says "Not found on `<host>`", with the
message.

#### The dashboard and the colors

The `jobs` of `osapi client health status` gets `not_found`. The card Failed
jobs of the dashboard counts only `failed`. Its detail adds the count of
`not_found`, and the count links to `/admin/jobs?status=not_found`.
`StatusTones` and `CountTones` give `not_found` the tone of `skipped`, amber.
Thus the terminal and each page of the UI show it in the same color
([The embedded UI](ui.md#color-one-palette-with-the-cli)).

#### osapi-orchestrator

`HostFailed` gives false for `not_found`, as for `skipped`. A `not_found` host
comes only from a read.

A read step of the orchestrator, a get or a list, can get a 404 of one host. The
404 has the reason `not_found`, as a `client.NotFoundError` of the SDK. It
becomes one host result with the status `not_found`, not an error of the step. A
write or an action step keeps that 404 as a failure. osapi answers 404 for a
write on an item that is not there too.

Each step that reads says so when it is made, so the bridge knows the kind of
the step. Thus the rule of the orchestrator and the rule of the job list are the
same. The renderer prints `not found:` and the error. The change uses the string
and the `Reason` of `APIError`, which SDK v0.3.0 has, so it does not wait for a
release of osapi.

#### The audit entry and the spans

No audit entry changes. The request of one host has the response code 404 and
its job ID, and the request of a broadcast has 200. The job keeps the status of
each host, and the audit entry has its chain.

| Span or metric                           | Now                                                                                   | After                                                                                             |
| ---------------------------------------- | ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| `job.process`                            | `job.status` `failed`, an event, no error status, after round 7 (osapi-io/osapi#1900) | for a read, `job.status` `not_found`, the event `job.not_found` with the message, no error status |
| `behavior.<name>.<method>`               | the error status, and the outcome `error`                                             | for a read, the outcome `not_found`, an event, no error status                                    |
| `osapi_behavior_calls_total`             | `osapi_behavior_outcome="error"`                                                      | for a read, `osapi_behavior_outcome="not_found"`                                                  |
| `osapi_jobs_processed_total`             | `status="failed"`                                                                     | for a read, `status="not_found"`                                                                  |
| the server span of the API, for one host | 404, status not set                                                                   | no change                                                                                         |

The label `status` of `osapi_jobs_processed_total` becomes the status of the
response: `completed`, `failed`, `skipped` or `not_found`. Now a skipped job
counts as `completed`. echo-opentelemetry leaves the status of a server span
unset for each 4xx, so the 404 of the API is not an error now.

Round 7 keys on the cause, so it takes the error status from each failed job
with the cause `not_found`. The build keys `recordOutcome` on the status
`not_found` in its place. Thus a write or an action that fails with the cause
`not_found` gets the error status again, as each other failure does. A test of
each row reads the span and the metric of a read and of a write with the cause
`not_found`.

#### What a user learns without the source

- The doc comments of `types.JobStatusNotFound`, `types.AgentJobStatusNotFound`
  and `types.RowStatusNotFound` tell the status. `osapi sdk` prints them, and
  the spec of the API has them in the enums of the rows and of the job list.
- Rule 4 of the `osapi` skill and its `references/behaviors.md` say that a
  `not_found` host is not a failure, as a `skipped` host is not. The `osapi-sdk`
  skill says it where it lists the statuses of a row.
- The docs pages `architecture/request-flow.md` and `concepts.md` list the
  status. `operate/troubleshoot.md` gets a row for it.
  `operate/observe/distributed-tracing.md` tells the spans.

#### Order of work

1. osapi: the status `not_found` of a read in the agent, the job client, the
   rows, the SDK, the spec and the CLI. The same change has the spans, the
   metrics, the skills, the docs pages and this page.
2. osapi: the count of `not_found` in the health status and on the dashboard,
   after the first change merges.
3. osapi-orchestrator: `HostFailed` and the 404 of one host. It does not wait
   for osapi.

## Bucket lifetimes

One setting, `nats.kv.ttl`, goes to `job-queue` and to `job-responses`. Thus the
definition, the status events and the response of a job expire together. Only a
setting for each bucket can make them different, and there is none. `bus.JobKV`
and `bus.ResponseKV` in `internal/bus/bus.go` read the same field.

`osapi nats setup`, or the server that osapi runs, sets the TTL of the buckets
from the config of the server. A connection of the agent or the controller does
not change it (osapi-io/osapi#1096). Thus the TTL of the server decides how long
a job stays.

The default is one hour, from `nats start`. Until osapi-io/osapi#1387 only the
shipped `osapi.yaml` set it. A file without the key, such as `osapi.dev.yaml`,
got no expiry.

```sh
osapi config get --key nats.kv.ttl   # 1h, source default
```

`job-queue` has definitions and status events. `job-responses` has results.
`agent-facts` has what an agent collects on its own schedule, not as an answer
to a job.

## A full job store

`nats.kv.max_bytes` limits `job-queue`. The default is 512 MiB. A KV bucket that
is full refuses each new write. It does not remove old messages to make room.
Without the steps below, a full bucket refuses each job until the TTL removes
old jobs.

When a write of a job's record gets `maximum bytes exceeded`, the job client
(`putJob` in `internal/job/client/store.go`) does these steps:

1. It writes again, under a lock. A different write can have made room first.
2. It removes the oldest finished jobs: a third of the jobs in the bucket, and
   at least one. A third takes a full bucket below the 80% at which health
   status warns. A finished job is completed, failed, partly failed or skipped
   on each host. A job that is submitted or processing stays. A finished job
   with a status event younger than the timeout of the job client stays too. Its
   status counts only the hosts that wrote an event. Thus a host of a broadcast
   that did not acknowledge it yet can still read it. The time of an event is
   the last token of its key, so the client reads nothing more.
3. It writes again.

To remove a job, the client purges its record, its status events and its
responses from the bucket's stream, `KV_<bucket>`. A purge writes nothing. A
delete writes a marker, which a full bucket refuses. Thus the controller's NATS
role may purge that stream.

When no finished job is in the bucket, the write fails with `job.ErrStoreFull`.
The API answers 503, with the reason `job_store_full`. The cause is in the log
of the controller.

`osapi client health status` shows the `max_bytes` of each bucket. Its
`job_store` check is an error at 80% of the limit, and the status is then
`degraded`. The check is not part of the readiness probe: a controller with a
store that is nearly full still takes jobs. The metrics `osapi_job_store_bytes`
and `osapi_job_store_max_bytes` give the size and the limit, for an alert.

The 512 MiB default holds approximately five times the jobs that filled 100 MiB
in one day of integration runs. It is not larger, because the sum of the stream
and bucket defaults is at most 2 GiB, and the object store takes 1 GiB of it. A
fleet that makes more jobs before the TTL removes them sets a larger
`nats.kv.max_bytes`, or a shorter `nats.kv.ttl`.

## One request, end to end

This example sets a sysctl value on twenty hosts. A trace is more useful than a
list of the parts.

1. **The CLI or the SDK** calls the endpoint with `_all` as the hostname, or
   with a label selector.
2. **The handler** validates the input against the OpenAPI specification, and
   gives the work to the job client. It does not touch the operating system, and
   it does not know what a sysctl is.
3. **The job client** writes the definition to `jobs.{job-id}`, then announces
   it. `ExpectedAgentHostnames` decides which agents must answer the broadcast.
   It uses only verified registrations.
4. **Each agent** gets a notification with the identity of the job. It reads the
   definition, and checks `HasJobResponse`. If it answered this job before, it
   acknowledges and stops.
5. **The sysctl provider** runs on the host. It manages its own configuration
   files with a reserved filename prefix. Thus it does not overwrite a file that
   an operator wrote by hand. It validates the key itself. It does not trust the
   validation of the request path.
6. **The result** has the resource, if anything changed, and an error for each
   resource. The agent writes a status event and the result to `job-responses`.
   While the work runs, the keepalive extends the ack deadline.
7. **The controller** collects results for `controller.api.job_timeout` or less,
   30 seconds by default. It returns a collection with one row for each expected
   host.

### Why a row might not say `ok`

`skipped` means that the OS family of the host does not implement sysctl in the
way that this provider does. Thus the provider returned the unsupported result.
On a mixed fleet, this is normal, not a fault.

`failed` means that it ran on that host and did not succeed. The
machine-readable cause next to the message tells why.

`timeout` means that the **controller** stopped its wait. It tells nothing about
the host. The work can be complete. It can still run under the 10-minute
maximum. It can also not have started. A cancel of the request does not stop it.

**A missing row** is easy to miss. Nineteen rows for twenty machines means that
an agent was not in the expected set, because its registration is not verified.
That is not a timeout, because nothing expected it. Refer to
[agent identity](agent-identity.md).

## Where this connects

[Providers](providers.md) tells what a provider must return, and what makes an
operation idempotent.

[Agent identity](agent-identity.md) tells about response signatures, and how the
controller knows that an answer came from the agent that it addressed.

[Behaviors](behaviors.md#how-a-behavior-is-served) tells how the generated
handler of a method queues its job, on one host or on each host of the target.

______________________________________________________________________

Written from `internal/job/`, `internal/agent/` and `cmd/root.go`.
