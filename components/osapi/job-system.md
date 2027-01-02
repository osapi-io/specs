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

The definition holds:

- the job's ID
- its created time
- its NATS subject
- the target that the request gave (`_all`, a hostname or a label)
- its operation
- `expected`, the hostnames of the agents that a broadcast or a label target
  expects

The job client lists the agents before it stores the definition, so the signed
definition has `expected`. `job.ExpectedAgentHostnames` gives the list, the same
snapshot that the collect waits for. Each path that stores a broadcast or a
label target sets it. These paths are `publishAndCollect`, `publish` for a run
that does not wait, and `CreateJob` for a retry. A target of one host or `_any`
has no list and expects one host.

When the list of the agents fails, the job client stores the definition with no
`expected`, and the collect waits for the full timeout.

The job list and `osapi client job get` show the target from it, not the one
host that answered. A job stored before targets were kept has none, and the API
gives the host that answered. A token with a target scope sees only the jobs
whose stored target is in its scope. The index of the jobs has the target of
each job. Thus a list for a scoped token counts and pages the jobs with no read,
as an unscoped list does ([The index of the jobs](#the-index-of-the-jobs)).
[Permissions](permissions.md#a-tokens-target-scope) has the rule.

The answer of `GET /api/job/{id}` has the responses and the agent states as
lists sorted by hostname, each with its hostname. It has the operation as its
`type` and its `data`. The controller writes the definition inside a signed
envelope. Each reader of the definition, the list, the detail and a retry
included, takes the envelope's payload. It checks the signature with the
controller's key first, and then that the signed ID is the ID of the job that it
reads. A reader that parsed the envelope as the definition would find no created
time and no operation.

### A secret in the definition is sealed

Built in osapi-io/osapi#1247. The design of the agent identity seals the whole
job. It puts the sealed keys of each recipient in an entry of its own
([A whole job is sealed](agent-identity.md#a-whole-job-is-sealed)). The job
client seals each `secret.Value` of the data before it stores the definition
(`request` in `internal/job/client`, `internal/secret/seal`):

1. It makes a new random 256-bit job key. It encrypts each secret value that is
   not empty with the key, with AES-256-GCM and a new random nonce. The suite ID
   and the job ID are the additional data, so a value that somebody copies to a
   different job does not open. The data has each value as the string
   `sealed:<base64>`, in the field of the value. Thus the data has the same
   shape, and `secret.Value` reads it as a string.
2. It seals the job key to the public key of each agent that the target can
   reach. The seal is HPKE in the suite of that key
   ([How a value gets to the agent](secrets.md#how-a-value-gets-to-the-agent)).
   `job.Recipients` gives the agents. For `_all` or `_any`, it is each agent
   that takes jobs. For a label, it is each such agent whose signed registration
   has the label ([The labels that count](agent-join.md#the-labels-that-count)).
   For one host, it is the agent of that host. The admission store gives the
   public key of each agent. An agent with no key gets no sealed key.
3. The operation has `sealed_keys`, a map from machine ID to the sealed job key.
   The signed envelope covers it, so an agent knows that the controller sealed
   the job.

The job key is the only part that has one copy for each agent. Thus a large
value goes in the job one time, also to `_all`. JetStream, the job KV and the
audit log never see the value.

Each algorithm is a FIPS 140-3 approved algorithm from the Go standard library,
and the seal has one construction (osapi-io/osapi#1382). The osapi docs page of
secrets has the wire format. Each GCM nonce is random, from
`cipher.NewGCMWithRandomNonce`, because FIPS 140-3 only mode refuses a nonce
that the caller selects.

The agent opens its own job key with its encryption key when it takes the job
(`openJob` in `internal/agent`). The dispatch of a behavior decodes the input
into the type of the method, opens each `secret.Value` with `secret.Map`, and
gives the provider the input. The values live only in that call. A job with no
key for the agent fails with `seal.ErrNotSealedToAgent`, "the job was not sealed
to this agent", and does not run. Such an agent joined after the controller
queued the job, or has no encryption key. A retry keeps the sealed keys of the
job, so it reaches only the same agents.

PKI is always on (osapi-io/osapi#1307), so the controller has the encryption key
of each admitted agent. A job client with no agent keys, such as the one of an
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

## The job list

`GET /api/job` and `osapi client job list` list the jobs, newest first, with
`total_items` and `status_counts`. Each item has two counts of hosts, and the
answer of `GET /api/job/{id}` has them too:

| Field            | Is                                                                                      |
| ---------------- | --------------------------------------------------------------------------------------- |
| `hosts_expected` | the length of `expected`, or 1 for a target of one host or `_any`                       |
| `hosts_done`     | the hosts of `agent_states` with a final status, rank 4 or more in `job.StatusPriority` |

A broadcast with no `expected` takes the count of the hosts in `agent_states` as
`hosts_expected`. Thus the list does not show `3/0` for such a job.

A host that the controller stopped waiting for has no final status. Thus a job
with a `timeout` row shows `2/3`. The CLI prints the two counts as the columns
`DONE` and `EXPECTED`. The index of the jobs counts them for the list, and a get
counts them from the events of its job. The Jobs page and the page of a job show
them as one count, Done, such as `2/3` ([The Jobs page](ui.md#the-jobs-page)).
The API leaves out a count of 0, so the UI reads a missing count as 0.

The target of a job is a name that the caller gave, and it can be a machine ID.
`target_host` is then the hostname of the machine, when osapi knows it. The
controller reads the names from the admission records and from the registry.
[The audit entry](audit.md#what-an-entry-holds) has the same rule for
`hostname`.

The `operation` of a job has `words` next to its `type`. The words are the type
without `behavior.`, with a middle dot between the parts. An example is
`sysctl · update` for `behavior.sysctl.update`. `job list` prints the words, and
the Jobs page shows the same text.

`writes=true` (`--writes`) lists only the jobs that change a host, the jobs on
the modify queue. `queueOf` finds the queue from the stored subject, as a retry
does. It reads `job.JobsModifyPrefix`, which is `<namespace>.jobs.modify` when
`nats.server.namespace` is set. Without `writes`, the list has each job. The
index of the jobs has the subject of each job, so the filter reads nothing more.
It drops a job before the list counts and pages the jobs, as the target scope
does. Thus `total_items` and `status_counts` count only the jobs that match. The
input is a boolean, so the route refuses a value that is not `true` or `false`
with 400 and `invalid_request`. The `job.list` span has the attribute
`job.writes`. The request is a read, so its audit entry is the entry of each
`GET`, with no summary.

A client that polls the pending changes of each host sends a broadcast job for
each read. Thus such reads fill the list, and `writes=true` leaves them out. The
Writes tab of the Jobs page sends `writes=true`, so the reads of the pending
changes do not fill it ([The Jobs page](ui.md#the-jobs-page)).

The tests of the job client check the two counts. The cases are a host that
answered, a host that timed out, a label target, and a broadcast with no
`expected`. They check that `publish`, `CreateJob` and `publishAndCollect` store
`expected` for a broadcast. They also check that `writes` leaves out a read,
with a namespace and without one, and that the counts include only the writes.
The test of the endpoint refuses `writes=maybe`. The CLI page of `job list`
comes from the endpoint, with the flag and the two columns. The
`job list --writes --json` use goes in `references/fleet.md` of the
`osapi-operations` skill.

### The index of the jobs

Each controller keeps an index of the jobs in its memory. These read it:

- the job list and its counts of each status
- `osapi client health status`
- the failed jobs of the timeline
- the removal of the oldest jobs from a full store

No request lists the keys of `job-queue`. The store has keys for each host of
each job ([ADR 0053](../../adr/0053-job-index-in-memory.md)).

Two watches of `job-queue` fill the index, one of `jobs.>` and one of
`status.>`. Each watch gives the index each key one time, when the store writes
it. The responses are not in the index. For each job, the index keeps:

- the revision of the record, which is the order of the jobs, newest first
- the time at which the store wrote the record
- the created time, the target, the subject and the type of the operation, from
  the record after its signature verifies
- the count of the hostnames in `expected`
- the status of each host with the highest rank in `job.StatusPriority`
- the time of the newest event, the newest error and the newest host that
  answered

The status of a job comes from the status of each host, through `jobStatusOf`,
as for a get. A page of the list reads the record of each of its jobs. It takes
the status, the two counts of hosts, `updated_at`, `error` and `hostname` from
the index. An item of the list has no `agent_states`, `timeline`, `responses` or
`result`. Only `GET /api/job/{id}` reads the events and the responses of its one
job, with the keys `status.<id>.>` and `responses.<id>.>`.

| Read                                | What it reads of the store                      |
| ----------------------------------- | ----------------------------------------------- |
| a page of `job list`                | the record of each job of the page              |
| `status_counts` and `health status` | no key; the dead letters are one `StreamInfo`   |
| the failed jobs of the timeline     | no key                                          |
| `job get`                           | the record, `status.<id>.>`, `responses.<id>.>` |
| the removal from a full store       | the newest entry of `jobs.>` and of `status.>`  |

At the start of a controller, each watch gives each key that the store has. A
read waits until each watch gave its last key. That is the entry with no entry
after it, whose `Delta` is 0, or one second with no entry, for a store with no
job. The store removes a key at its TTL with no event. Thus at each read, the
index takes out a job whose record is older than the `MaxAge` of `KV_<bucket>`.
A record that goes, at a delete of the job, takes its job out.

The agents write each event to a new key, so a broadcast to many hosts changes
no key that two writers share.

The `job-index` reconciler, in mode `each`, runs each 10 seconds. It starts the
two watches when they do not run. After one of them ends, it starts them again
on an empty index. A read starts them too, when no run did yet. Each run is a
`job.index` span with `osapi.job.indexed`, the count of the jobs in the index.
The index changes no state, so it writes no audit entry.

`just scale-test` in osapi measures the reads of the store with simulated
agents. `just scale-test 1000 100` sends 100 jobs to `_all` on 1000 agents. Then
it reads the timeline, the job list and health status. The ADR has the results.

## Routing and targeting

An operation goes to a dot-notation subject under one of two prefixes:
`jobs.query` for reads, `jobs.modify` for writes. The split lets a consumer
subscribe to one class of work, and not filter out the other.

**The prefix has a namespace. It is not a literal.** `internal/job/subjects.go`
makes the two from a base that a deployment can change. Thus do not hardcode
`jobs.query`.

A target resolves in five ways.

| Target           | Means                                      |
| ---------------- | ------------------------------------------ |
| a hostname       | that one host                              |
| a machine ID     | that one machine, whatever it calls itself |
| `_all`           | a broadcast to each host                   |
| `_any`           | one host, the first agent that can run it  |
| a label selector | every host matching                        |

`job.ExpectedAgentHostnames` decides which agents must answer a broadcast. Thus
a broadcast can report a host that did not answer. It does not return fewer rows
without a signal.

`GET /api/agent?target=` and `osapi client agent list --target` list the agents
that a job to the target reaches, by `job.Recipients`. A label such as
`group:web` takes the agents with `group=web.dev` too. A drained or a cordoned
agent is in the list, because its consumer stays and it gets the job after its
undrain. A job to `_any` goes to a different agent. A pending agent is not in
the list. An agent that the Cluster reconciler cordoned for its upgrade, with
the drain flag `upgrade`, keeps its consumers. It skips each job that an API
token made, with the status `skipped` and the error
`the host is cordoned for its upgrade`. It runs each job of the system, which no
token made, such as the `install update`
([A reconcile of a host](reconcilers.md#a-reconcile-of-a-host)). The Plans page
asks this list for the hosts of each target of its steps, except `_any`, and
matches no label itself ([Plans](ui.md#plans)). Thus it finds `group=web.dev`
for `group:web`.

The target of each method of a behavior of an extension has the rule
`has_extension=<vendor>.<name>`. The behavior generator writes it for a name
with a dot. The controller checks it with a lookup, as it checks `one_host`.
Each agent that `job.Recipients` gives for the target has the extension at the
module version of the controller. A drained or a cordoned agent counts too. The
controller is the reference, because its catalog and its routes are of that
version. Else the request is a 400 on the target, for one host and for a
broadcast. The error names each such agent and the version that it has. A
controller that does not have the extension refuses its job too. The lookup is
the span `validate.has_extension`, and the registration of each agent signs the
version of each extension
([Where an extension shows](extensions.md#where-an-extension-shows)).

### The consumers of an agent

Each agent pulls its jobs from two durable consumers of the jobs stream for each
kind, `query` and `modify` (`jobConsumers` in `internal/agent/consumer.go`):

| Consumer                     | Filter subjects                                                                    | Pulled by  |
| ---------------------------- | ---------------------------------------------------------------------------------- | ---------- |
| `<name>_<kind>_any`          | `jobs.<kind>._any`                                                                 | each agent |
| `<name>_<kind>_<machine id>` | `jobs.<kind>._all`, `jobs.<kind>.host.<machine id>`, and each prefix of each label | its agent  |

`<name>` is `agent.consumer.name`, `jobs-agent` by default. A label prefix is a
subject such as `jobs.<kind>.label.group.web`. Thus the stream has two consumers
for each agent and two more, whatever the labels. NATS runs about five
goroutines for each consumer, so the number of consumers sets what a fleet costs
NATS ([ADR 0052](../../adr/0052-shared-any-consumer.md)).

Each agent has its own durable consumer, because a job to more than one agent
must also reach an agent that was away. A core NATS subscription gets only the
messages that come while the agent is connected. NATS deletes an ephemeral
consumer when its agent disconnects. The durable consumer keeps the jobs of
`_all`, of its machine ID and of its labels for its agent
([An idle consumer goes away](#an-idle-consumer-goes-away)).

One consumer of each agent could take the two kinds. Its filter subjects can
have the subjects of the two kinds, and the agent gets the kind of a job from
its subject. Then 1000 agents need 1002 consumers, not 2002. The agent keeps one
consumer for each kind, because each kind has its own limit. One consumer for
the two kinds puts reads and changes under one limit. When the jobs of one kind
use each place, a job of the other kind waits.

**`agent.max_jobs` is the limit of each kind.** The agent runs at most
`agent.max_jobs` reads and at most `agent.max_jobs` changes at the same time.
The two consumers of a kind share its places: its own consumer and the shared
one of `_any`. `startConsumer` gives the `Consume` of each one the same `Slots`
of nats-client. A `Consume` takes a place before each fetch. Thus an agent with
no free place of the kind pulls no job of `_any`, and a different agent gets it.
A `Consume` with shared places fetches one job at a time, and a fetch waits 5
seconds for a job, not 30. Thus a fetch that waits holds one place for a short
time, and the other consumer can take the rest. When no place is free, the
consumers that wait get the places in turn. With `agent.max_jobs` 1, a job can
wait 5 seconds for the fetch of the other consumer to end. An idle agent then
sends four fetches each 5 seconds, not each 30 seconds.

NATS gives a stream with no limit of its own a limit of 1000 consumers, also
when the account has no limit. Thus `nats.stream.max_consumers`, 25000 by
default, sets the limit of the jobs stream (`Setup` in `internal/bus/setup.go`).
A stream with 1000 consumers takes 499 agents, and the next agent reports
`ConsumersUnavailable`.

**A job to `_any` runs on one agent.** NATS gives each message of the shared
consumer to one of the agents that pull from it.

**The controller refuses a job to `_any` that no ready agent can run.** First,
the rule `valid_target` of the target reads the registry. A ready agent is not
drained, not cordoned and not pending. It can run the method when the behavior
has a provider on its platform, `os_info.family` of its registration, and the
method runs there. An agent whose platform is not known can run it. The rule
`has_extension` checks the extension of a behavior of an extension. When no
ready agent can run the method, the request is a 400 on the target. The error
names the method and the reasons, with a count of the agents for each reason:

```text
hostname: no ready agent runs install · get: 1 agent is draining; 9 agents are on darwin, where the method does not run (rule valid_target)
```

The check is the span `validate.any_agent`. A registry that cannot be read is a
refusal too, so that no job goes out without the check. The check is a rule of
the request of each method of a behavior, not a step of the dispatch. Thus the
CLI, the SDK and the Plans page get the same 400.

A ready agent can still give the job back. An agent can be drained after the
check, or have a binary without the behavior, which its registration does not
show. An agent that cannot run the job gives it back at once with a Nak. NATS
then gives it to the next agent, up to `agent.consumer.max_deliver` times. Such
an agent:

- is drained or cordoned
- has no processor for the category of the job
- has a binary without the behavior or the method of the job
- has no provider of the behavior on its platform, or the method runs only on a
  different platform

On a fleet where few agents can run the job, each delivery can go to an agent
that gives it back. When one agent in ten can run it, the five deliveries all
miss about 59% of the time (0.9⁵). Target such a job at a label or at a host.

`Takes` of `ProviderRegistry` and of `BehaviorProviders` makes the check. A
provider that failed to build takes the job, and the job fails with its error. A
job that the agent gives back writes no status event. Its `job.process` span has
the event `job.given_back` with `job.reason`, and no error status. A job that no
agent takes is a dead letter. The wait of the controller then ends with a
`timeout` row, as for a job that no agent consumes. In the lab,
`osapi client node hostname get --target _any` ran on one of six agents. Its job
has `hosts_expected` 1, `hosts_done` 1, one response and three timeline events.

The shared consumer holds one pull request of each agent that waits for a job.
NATS refuses a pull request past the `MaxWaiting` of a consumer, 512 by default,
and it does not change `MaxWaiting` on a consumer that exists. Thus
`agent.consumer.max_waiting`, 10000 by default, sets it on the shared consumer.
Keep it above the number of agents. The consumer keeps the highest value of the
agents, so agents with different values do not remove the consumer of each
other. To lower the value, set it on each agent, then delete the consumer.

**A change of the labels changes the filters.** The change restarts the
consumers, and the `CreateOrUpdate` of the restart sets the new filter subjects.
NATS keeps the position of the consumer. Thus a label that an agent gets while
it runs takes only the jobs that come after the change. `Start` applies the
controller's config of the agent before it starts the consumers, so the first
filters have the labels of that config. Without this step, the first filters
have only the labels of the file. The consumer then passes the jobs of the other
labels that came while the agent was away. A label that changed while the agent
was away takes the jobs of that label that came after the last fetch of the
agent.

**A broadcast still costs one result for each host.** One consumer does not
change the work of a job to `_all` or to a label. Each agent that it reaches
writes its status events and its response, and the controller collects one row
for each host.

The scale test of osapi measures what the consumers cost. It runs simulated
agents with three labels against one NATS server, with the consumer code of the
agent:

```sh
cd ~/git/osapi-io/osapi
just scale-test 1000
```

For 1000 agents, with a pause of 15 seconds before each job, on 29 December
2026:

| Measure                   | Value               |
| ------------------------- | ------------------- |
| consumers of the stream   | 2002, made in 2.2 s |
| heap of NATS              | about 46 MiB        |
| goroutines of NATS        | 10008               |
| a job to one host, p50    | 8 ms                |
| a job to `_any`, p50      | 12 ms, on one host  |
| a job to `_all`, p50, max | 620 ms, 8.2 s       |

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

The controller signs the ID and the subject of a job in its definition. Nothing
signs the notification or the key of the definition in the bucket. Thus the
agent compares the signed ID and the signed subject with those of the
notification. When one is different, it stops the message, and the operation
does not run. The `job.process` span of a job that the agent refuses has the job
ID, the host and the reason as its error.

A job whose record is gone stops at once. The store removes a record at
`nats.kv.ttl`, and `job delete` removes one. The agent terminates the message
with the reason `job record is gone`, and writes no status event. Thus the
message does not come again, and it does not become a dead letter. Each other
failure to read the job data can be temporary, such as a NATS that does not
answer. Thus the agent lets the bus deliver the message again.
`internal/agent/handler.go` makes that decision.

### Consumer defaults

`MaxDeliver` is 5 and `AckWait` is 2m. `agent start` declares them as the
defaults of `agent.consumer.max_deliver` and `agent.consumer.ack_wait`, in
`internal/cli/commands/agentcmd/defaults.go`. A deployment can change the two.
The `MaxWaiting` of the shared consumer of `_any` is 10000, the default of
`agent.consumer.max_waiting`
([The consumers of an agent](#the-consumers-of-an-agent)).

An operation that runs longer than `AckWait` is **not** delivered again during
the work, because the agent extends the deadline while the work runs. The
keepalive in `internal/agent/handler.go` does that.

A job runs for 15 minutes at most. That is longer than each limit of the work in
it, such as the ten minutes of a command. At 15 minutes the agent records the
job as failed, stops the keepalive, and takes the next job. A behavior that does
not obey its context, such as a read of a mount that hangs, keeps running in the
background. The agent logs it (osapi-io/osapi#1790).

### A job that used up its deliveries is a dead letter

A job that the bus delivered `MaxDeliver` times with no acknowledgement is a
dead letter. JetStream writes an advisory for it to the dead letter stream,
`<stream>-DLQ`. The advisory has the consumer and the count of the deliveries.
It also has the sequence of the message of the job in the jobs stream, and
nothing more. The message and the job go at `nats.kv.ttl`, one hour by default.
The advisory stays for `nats.dlq.max_age`, seven days by default. Thus the
controller keeps a record of the job of each dead letter while the job is in the
store ([ADR 0055](../../adr/0055-dead-letter-record.md)).

The `dead-letters` reconciler runs each 10 seconds in each controller, in mode
`each`. It reads the advisories of the dead letter stream after the last one
that it read. For an advisory with no record, it reads the job ID in the message
of the jobs stream, then the job. It writes the record to the reconcile bucket
under `deadletters.<seq>`, with a create, so two controllers write one record:

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "target": "_any",
  "operation": "behavior.hostname.update",
  "error": ""
}
```

The record has the type of the operation and not its data, so it has no secret.
The reconciler removes the record of an advisory that the stream does not have
any more. Each run is the span `job.deadletter.record`, with the count of the
records that it wrote. The reconciler changes no state that a person or an agent
set, and it copies what the job store has. Thus it writes no audit entry. A dead
letter whose job went before a controller read it has no record, as when no
controller ran for `nats.kv.ttl`.

`GET /api/job/deadletter` and `osapi client job deadletter list` list the dead
letters, newest first. The permission is `job:read`. The input is `limit`, 1 to
100 and 20 by default, and `offset`, as the job list has them. The answer has
`total_items`, the count of the dead letters that the list can return, and
`items`. Each item has the job ID, the operation, the target, `target_host` and
the error. They come from its record, or from its job when it has no record yet.
`job_status` is the status of the job while the store has it. The CLI prints the
operation too.

`GET /api/job/deadletter/{seq}` and
`osapi client job deadletter get --seq <seq>` read one dead letter, with the
same fields. The permission is `job:read`. A sequence that the stream does not
have is a 404. A dead letter whose target is not in the scope of the token is a
404 too.

The job client reads the stream from its last message back. It skips the newest
`offset` dead letters without reading their jobs. An advisory that does not
unmarshal, and a sequence that the stream does not have any more, are not in the
offset. A token with a target scope sees only the dead letters of the jobs whose
target is in its scope. The controller reads them all from the newest, and the
scope filter takes its page. Thus the total and the pages of such a token count
only its own dead letters. A dead letter with no record and no job has no
target, so such a token does not see it.

`GET /api/job/{id}` answers `dead_letter: true` when a dead letter carries the
job. `job retry` runs such a job again. The stream has no key by job, so the
read reads each dead letter. A completed job has no dead letter, and reads none.

### An idle consumer goes away

The consumer of an agent is durable, and its name has the machine ID of the
agent, such as `jobs-agent_query_<id>`. Each character of the ID that is not a
letter or a digit becomes `_`. The name of the shared consumer of `_any` has no
machine ID. `agent.consumer.inactive_threshold` sets the `InactiveThreshold` of
each, 24h by default. NATS removes a consumer that has no fetch for that time.
An agent that starts again in that time continues with the same consumer. The
shared consumer stays while one agent pulls from it.

Without a threshold, a host that gets a new machine ID, such as a rebuilt VM,
keeps its old consumers in `osapi-JOBS` with no end. They can reach a consumer
limit that the server or the account sets, and then no agent can make its
consumers.

The agent makes each consumer with `CreateOrUpdate` each time it starts. Thus a
consumer that had no threshold gets it at the next start of its agent. An old
consumer whose agent does not start again has no threshold. It stays until a
person removes it.

**A new consumer gets only the jobs that come after it.** The agent makes each
consumer with `DeliverNew`. Thus a new host or a new machine ID does not run the
jobs from before the consumer existed. The stream kept those jobs. A durable
consumer keeps its position. Thus an agent that starts again with the same
consumers gets the jobs that came while it was away. A start time on the agent
cannot do that, so the deliver policy is the start point (osapi-io/osapi#1169).

**Keep the threshold at or above `nats.kv.ttl`.** Then the consumer of an agent
that is away stays while the stream keeps a job for it. A consumer that NATS
removed is made again with `DeliverNew`, and the agent does not get the jobs
that came while it was away.

NATS does not change the deliver policy or the `MaxWaiting` of a consumer that
exists. When `CreateOrUpdateConsumer` fails, the job client looks at the
consumer that exists, with `ConsumerInfo` of nats-client. The client removes the
consumer with `ConsumerDelete` when:

- its deliver policy is different, such as a consumer that an earlier build made
  with `DeliverAll`
- its `MaxWaiting` is lower than the one that the agent sets

Then it makes the consumer again and logs a warning (osapi-io/osapi#2181). Thus
an upgraded agent gets its consumers with no person. When the `MaxWaiting` of
the consumer is higher, the client updates the consumer with that value and does
not remove it. In a test against a NATS server, 5000 after 10000 keeps the
consumer, and 20000 makes it again. To measure it again, run this in osapi:

```sh
go test ./internal/job/client/ -run 'TestConnectPublicTestSuite/TestConnect'
```

A drained agent does not fetch. Thus a drain that is longer than the threshold
removes the consumer of the agent, and the undrain makes it again.

### An agent without its consumers

When the agent cannot make or bind a consumer, it logs the error and reports the
`ConsumersUnavailable` condition. It tries again each 10 seconds. An example is
a stream that has its maximum number of consumers. The reason of the condition
gives the number of consumers that do not run and the error of one of them. The
condition clears when each consumer runs, or when a drain stops them.
`startConsumer` in `internal/agent/consumer.go` does this.

The scheduling state stays `Ready`. The state is the drain state that an
operator sets, and the controller reads it to decide which agents must answer a
broadcast. The condition is the signal that the agent is not ready. A broadcast
still waits for the agent. It shows a `timeout` row when the agent does not
answer. Thus the result does not lose the host without a signal.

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

### A request that does not wait

A request with `no_wait=true` stops after `job.publish`, and the API answers 202
with the job ID ([The API conventions](api.md#a-request-that-does-not-wait)).
The job client does not start `job.collect`, and `controller.api.job_timeout`
does not apply. The `pending-confirm` reconciler, not the wait, confirms a
pending change.

`osapi client job get --id <id>`, the job page of the UI and `Job.Get` of the
SDK read the result. No host gets a `timeout` row. The job stays `submitted` or
`processing` until the host answers. For one host, the API gives no 404, 409 or
400 for a refusal of the host. The job has the status of the host with its
cause: `not_found` for a 404, and `failed` for an `ErrInvalid` of the host.

Only the wait follows a rename with `followRename`. With `no_wait`, the
`hostname` reconciler follows it with `FollowHostname`, and its audit entry is
`agent.rename` by the agent.

`job get` drops a result that does not verify against the admitted key. It calls
`c.refused` for that result, as the wait does, one time for each host that has
no `refused` event. Thus the job reads `refused`, not `completed` with no
result.

The first refused result of a machine also writes the event `refused` on the
timeline of the agent, and the audit entry `agent.refuse`. A later refusal of
the machine shows only in the status of its job. The controller that refuses a
result makes the marker `refused.<machine ID>.<fingerprint>` in the reconcile
bucket with a KV create. The fingerprint is of the key that the controller
admitted for the machine. Only one create of a key succeeds. Thus one controller
writes the event and the entry, also when each controller refuses a result of
the machine (`refused` in `internal/job/client/signing.go`). A new admission or
a rotation gives the machine a new key, and thus a new marker. A create that
fails for a different reason writes no event and no entry. An event or an entry
that cannot be written deletes the marker. In each case the next refusal tries
again. Otherwise the marker stays in the bucket.

Each command of a behavior has `--no-wait`. With it, the command prints the job
ID. The SDK sends `no_wait` as it sends each optional parameter of a query.
`NoWait` is a field of the params of each method of a behavior, such as
`client.HostnameGetParams{NoWait: true}`. The SDK also has `Job.Wait(ctx, id)`,
which reads `Job.Get` each second until the job is final or `ctx` ends. The UI
and osapi-orchestrator do not send `no_wait`.

The audit entry has `response_code` 202 and the `job_id`, and no `steps`,
because the job client collects no response. The request span has
`osapi.no_wait` `true`. Its child `job.publish` is the parent of the
`job.process` span of the agent, as for each job. A test of `dispatch.Run` reads
the spans. A `servertest` case checks the 202 and `Location` against the spec.
The test of the audit middleware checks `response_code` 202 with the `job_id`.

The spec, `--help` and the page of each command show the `doc` of the field.
`references/behaviors.md` of the `osapi` skill names `--no-wait --json` and
links `features/platform/job-system.md` of the docs. `osapi sdk` lists `NoWait`
and `Job.Wait`, and the `osapi-sdk` skill teaches them from it.

## What a caller gets back

The result for each host has one of six statuses. The difference between them is
important.

| Status      | Means                                                  |
| ----------- | ------------------------------------------------------ |
| `ok`        | it ran and succeeded                                   |
| `failed`    | it ran and did not succeed                             |
| `skipped`   | it does not apply to that host's OS family             |
| `not_found` | a read found no item on the host: an answer            |
| `timeout`   | the controller stopped waiting; unknown whether it ran |
| `pending`   | it ran, and the controller has not confirmed it yet    |

The controller computes the status of a host from the events, not from the last
event. Each status has a rank in `job.StatusPriority` (`internal/job/types.go`).
The host takes the event of the highest rank:

- submitted 0
- acknowledged 1
- started 2
- `pending` 3
- failed, skipped and `not_found` 4
- completed and retried 5
- refused 6

A final result thus outranks `pending`, and a late `started` event never
replaces a result. The timeline of the job shows each event in the order that it
happened: a change that was rolled back shows `pending` and then `failed`.

`pkg/sdk/client/status.go` has them. `internal/job/client/client.go` makes the
timeout row. No agent reports it. That is why it cannot tell more.

A failure has a **machine-readable cause** next to its message. Thus a caller
uses the cause to decide, and does not parse prose. A cause that a reader does
not know is still a cause. Show it. Do not hide it.

### The status not_found

A read job ends in its own terminal status, `not_found`, when its provider
answers that the host does not have the item (osapi-io/osapi#2276). The job
list, the dashboard and osapi-orchestrator do not count a `not_found` job as a
failure, as they do not count a `skipped` job. The API still answers 404 for one
host. osapi-orchestrator has its part (osapi-io/osapi-orchestrator#219).

A read that found no item looked like a fault when it was a failed job. On 12
December 2026, 774 of 921 failed jobs on the lab were such reads. This counts
the `not_found` jobs, with the CLI config of the lab:

```sh
osapi client job list --status not_found --limit 1 --json | jq '.status_counts.not_found'
```

#### Which answers are not_found

A job is `not_found` when its method is a read and the error of its provider
wraps `provider.ErrNotFound` ([ADR 0023](../../adr/0023-not-found-reads.md)). A
read that finds no item gives an answer. A write or an action that finds no item
did not make the change that the caller asked for. Thus a workflow must stop on
it.

The agent finds the method of the job in the registry of its binary, by the
operation of the job, and reads its verb. Only the verb `read` gives
`not_found`. These reads end in `not_found`:

- a get or a list of an item that the host does not have, such as a service, a
  package or a sysctl entry
- `pending get` of a job with no pending change

These stay `failed`, with the cause `not_found` and the message, from
`classifyProviderError` in `internal/agent/handler.go`:

- a write or an action on an item that is not there, for example:
  - the restart of a service that osapi did not deploy
  - the update of an interface that the host does not have
- the signal of a process that is gone

A different cause, such as `not_managed` or `not_installed`, stays `failed`.
Thus a step of the orchestrator that writes on an item that is not there still
fails, and the step stops.

#### The status at each layer

This table is for a read. A write and an action keep `failed`.

| Layer                                  | Status of a read with no item  |
| -------------------------------------- | ------------------------------ |
| the event of a host (`AgentJobStatus`) | `not_found`, cause `not_found` |
| the row of a host (`RowStatus`)        | `not_found`                    |
| the job (`JobStatus`)                  | the table below                |
| the answer of the API for one host     | 404, reason `not_found`        |
| the answer of the API for a broadcast  | 200, a `not_found` row         |

The agent writes the status event `status.<id>.not_found.<host>.<ts>`. Thus the
job list and the dashboard count it from the names of the keys, with no read of
a response, as for `skipped`. `job.StatusPriority` gives it 4, the rank of
`failed` and `skipped`. The response keeps the cause `not_found` and the
message.

For one host, the job client makes a `not_found` response `job.ErrNotFound`, as
it does for a failed response with that cause. Thus `apierr.IsMissing` and
`sentinelFor` answer 404 for one host.

`jobStatusOf` in `internal/job/client/jobs.go` gives the status of a job by one
rule. `computeStatusFromEvents` and `computeStatusFromKeyNames` call it, and the
same rows test the two paths. The first row that matches the hosts gives the
status:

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
then (osapi-io/osapi#2278). Thus a broadcast `sysctl get` on 20 hosts, of which
5 have the key, is `completed`, and its answer has 15 rows `not_found`.

`osapi client job list --status not_found` gives these jobs, and the counts of
the list have `not_found`. A full job store removes a `not_found` job as a
finished job. The timeline of a job says "Not found on `<host>`", with the
message.

#### The dashboard and the colors

The `jobs` of `osapi client health status` has `not_found`, from the counts of
the job list (osapi-io/osapi#2277). The Failed jobs count of the dashboard
counts only `failed` ([The dashboard](ui.md#the-dashboard)). `StatusTones` and
`CountTones` give `not_found` the tone of `skipped`, amber. Thus the terminal
and each page of the UI show it in the same color
([The embedded UI](ui.md#color-one-palette-with-the-cli)).

#### osapi-orchestrator

osapi-orchestrator does not count a `not_found` host as a failure. A read step
of one host makes a 404 with the reason `not_found` a `not_found` host. A write
or an action step keeps that 404 as a failure. The page of
[osapi-orchestrator](../osapi-orchestrator/README.md#guards-ask-what-happened-predicates-ask-what-a-host-is)
has the rule.

#### The audit entry and the spans

No audit entry changes. The request of one host has the response code 404 and
its job ID, and the request of a broadcast has 200. The job keeps the status of
each host, and the audit entry has its chain.

| Span or metric                           | For a read with no item                                                               |
| ---------------------------------------- | ------------------------------------------------------------------------------------- |
| `job.process`                            | `job.status` `not_found`, the event `job.not_found` with the message, no error status |
| `behavior.<name>.<method>`               | the outcome `not_found`, an event, no error status                                    |
| `osapi_behavior_calls_total`             | `osapi_behavior_outcome="not_found"`                                                  |
| `osapi_jobs_processed_total`             | `status="not_found"`                                                                  |
| the server span of the API, for one host | 404, status not set                                                                   |

The label `status` of `osapi_jobs_processed_total` is the status of the
response: `completed`, `failed`, `skipped` or `not_found`. Thus a skipped job
counts as `skipped`. For each 4xx, echo-opentelemetry leaves the status of a
server span unset. Thus the 404 of the API is not an error.

`recordOutcome` in `internal/agent/span.go` keys on the status `not_found`, not
on the cause. Thus a write or an action that fails with the cause `not_found`
gets the error status, as each other failure does. A test of each row reads the
span and the metric of a read and of a write with the cause `not_found`.

#### What a user learns without the source

- The doc comments of `types.JobStatusNotFound`, `types.AgentJobStatusNotFound`
  and `types.RowStatusNotFound` tell the status. `osapi sdk` prints them, and
  the spec of the API has them in the enums of the rows and of the job list.
- Rule 4 of the `osapi` skill and its `references/behaviors.md` say that a
  `not_found` host is not a failure, as a `skipped` host is not. The `osapi-sdk`
  skill says it where it lists the statuses of a row.
- The docs pages `architecture/request-flow.md` and `concepts.md` list the
  status. `operate/troubleshoot.md` has a row for it.
  `operate/observe/distributed-tracing.md` tells the spans.

### The changed of a job

The `changed` of a job tells whether the job modified system state. `jobStatus`
in `internal/job/client/jobs.go` gives it from the responses of the hosts. A
host reports `changed` when its result has it. A read reports no `changed`.

| The responses                                     | The `changed` of the job |
| ------------------------------------------------- | ------------------------ |
| one response                                      | the `changed` of it      |
| more than one, and a host changed                 | `true`                   |
| more than one, and each host that reports did not | `false`                  |
| no response, or no host reports `changed`         | null                     |

The answer of job get always has `changed`, and each of its responses has it
too. The value is null when no host reported it. The SDK type is a `*bool`, so
null and `false` stay two different answers
([Types are values](sdk.md#types-are-values)). A job of the list has null,
because only job get reads the responses.

## Bucket lifetimes

One setting, `nats.kv.ttl`, goes to `job-queue`, to `job-responses` and to the
`max_age` of the jobs stream. Thus the definition, the status events, the
response and the message of a job expire together. The jobs stream has no
`max_age` of its own. A stream that keeps a message longer than its record gives
a message whose record is gone to an agent that comes back late. `bus.JobKV` and
`bus.ResponseKV` in `internal/bus/bus.go` read the same field, and `Setup` in
`internal/bus/setup.go` gives it to the stream. The stream also has
`nats.stream.max_msgs`, 10000 by default, and discards its oldest message at
that count.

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

1. It makes the marker `job-store-full` in the reconcile bucket with a KV
   create. A marker that is there is a removal that a different write asked for,
   also on a different controller.
2. It waits until the marker goes, for at most the timeout of the job client.
3. It writes again. A write that is still full fails with `job.ErrStoreFull`,
   also when a different write took the room.

The `job-evict` reconciler watches the marker. It runs only in the controller
that holds its lease, with one worker. Thus one controller removes jobs one time
for each marker, also when a write on each controller finds the store full. It
does these steps:

1. It reads the marker. When the marker is not there, it does nothing.
2. It removes the oldest finished jobs: a third of the jobs in the bucket, and
   at least one. A third takes a full bucket below the 80% at which health
   status warns. A finished job is completed, failed, partly failed or skipped
   on each host. A job that is submitted or processing stays. A finished job
   with a status event younger than the timeout of the job client stays too. Its
   status counts only the hosts that wrote an event. Thus a host of a broadcast
   that did not acknowledge it yet can still read it. The index of the jobs
   gives the jobs, oldest first, and the time of the newest event of each.
   Before it reads the index, the controller reads the newest record and the
   newest status event of `KV_<bucket>`. These are the last messages of
   `$KV.<bucket>.jobs.>` and of `$KV.<bucket>.status.>`. It waits until the
   index has the two, for at most the timeout of the job client. A watch gives
   an entry some time after the store writes it. Thus without the wait, the
   index can have no finished job when the bucket has one.
3. It deletes the marker. Each write that waits for it then writes again.

A removal writes the audit entry `job.evict`, of the actor `reconciler`. Its
user is `reconciler:job-evict`, its target is the bucket, and its summary has
the count of the removed jobs. Its code is 200, or 500 when a purge failed after
the removal of some jobs. It is in a span `job.evict`, under the span of the
reconcile, with `osapi.job.removed`. A run that removes no job writes no entry.
A removal that fails keeps the marker, and the reconciler runs it again after a
backoff.

To remove a job, the controller purges its record, its status events and its
responses from the bucket's stream, `KV_<bucket>`. A purge writes nothing. A
delete writes a message, which a full bucket refuses. Thus the controller's NATS
role may purge that stream. A purge also sends no event to a watch. Thus the
controller that removes the jobs takes them out of its own index. A different
controller counts them until the TTL of their records. Its list shows such a job
with the error of a record that cannot be read.

When no finished job is in the bucket, the write fails with `job.ErrStoreFull`.
It also fails when the marker stays for the timeout of the job client. Examples
are a fleet where no controller holds the lease, and a person who paused
`job-evict`. The API answers 503, with the reason `job_store_full`. The cause is
in the log of the controller.

`osapi client health status` shows the `max_bytes` of each bucket. Its
`job_store` check is an error at 80% of the limit, and the status is then
`degraded`. The check is not part of the readiness probe: a controller with a
store that is nearly full still takes jobs. The metrics `osapi_job_store_bytes`
and `osapi_job_store_max_bytes` give the size and the limit, for an alert.

The 512 MiB default holds approximately five times the jobs that filled 100 MiB
in one day of integration runs. It is not larger, because the sum of the stream
and bucket defaults is at most 2 GiB. The object store takes 1 GiB of it. A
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
   30 seconds by default. It returns the job ID and a collection with one row
   for each expected host. A host that does not answer in that time gets a
   `timeout` row, also when the job is for one host. A broadcast with no
   expected host and no answer gets one `timeout` row, which names the target.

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
