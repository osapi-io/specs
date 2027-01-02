# The timeline

The timeline tells what happened on the fleet, or to one thing. It has the
joins, the admission decisions, the drains and the changes of a condition. It
also has the failed jobs and the reconcile errors. It has the rotations of a
certificate or a key, and the requests of people that changed a thing.
`GET /api/timeline` and `osapi client timeline list` answer it. The UI reads it
in the Timeline tab of an agent, a machine, a job, a reconciler, a certificate
and a key of a vault. The Changes list of the controller and of NATS reads it
too ([The timeline](ui.md#the-timeline)).

One word, timeline, names this list in the UI, the CLI, the API and the docs.
Simplified Technical English uses one word for one thing. One entry of the
timeline is an event. A new endpoint is `/…/timeline`, a new command is
`… timeline`, and a tab is Timeline.

The timeline has no store of its own. At each request, the controller reads it
from four records that osapi already keeps, and merges them, newest first. A new
stream needs a writer at each place that changes state, and each of these
records already has that writer.

## Where an event comes from

| Kind         | Record                                                    | Events                                              | Host                      |
| ------------ | --------------------------------------------------------- | --------------------------------------------------- | ------------------------- |
| `agent`      | the timeline of each agent, `timeline.>` in `agent-state` | each event of a timeline                            | the hostname of the event |
| `job`        | the job store, `job-queue`                                | a job whose status is `failed` or `partial_failure` | the target of the job     |
| `reconciler` | the results of the reconcilers, in `reconcile`            | a key whose last outcome is `error` or `ended`      | the host that ran it      |
| `audit`      | the audit log                                             | an entry that no request made                       | none                      |

The `agent` events are the timeline that the page of an agent shows, and that
`osapi client agent get` prints. The agent writes most of them: `started`,
`stopped`, `cordoned`, `config_applied`, `condition_started` and
`condition_cleared`. It also writes a change of its address, its OS or its
labels: `address_changed`, `os_changed` and `labels_changed`. It writes
`oom_killed` for each workload that the kernel stopped for memory
([The limits of a workload](built-in-behaviors.md#the-limits-of-a-workload)).
The controller writes `hostname_changed`, `enrollment_requested`, `admitted`,
`rejected`, `revoked`, `deleted` and `refused`.

A drain is three events. The controller writes `drain` with the message
`drain requested` when the request comes. The agent writes `drain` with
`Drain initiated` when it stops taking jobs, and `cordoned` with
`All jobs completed` when the last job ends. An undrain is two events: the
controller writes `undrain` with `undrain requested`, and the agent writes
`undrain` with `Resumed accepting jobs`.

The `audit` events are the entries of the audit log. The timeline of the fleet
has the [changes with no request](audit.md#changes-with-no-request), the entries
with an `actor`. Examples are a certificate or a key that a process makes or
rotates, and a new signature of the NATS credentials. A join with a join token
and a delete of a machine that stopped reporting are `audit` events too. A
delete of a machine is in two records, so it is two events: `deleted` of the
agent, and `agent.delete` of the audit log.

### Who made an event

Each `agent` event has an `actor`, its `kind` and its `name`, and its message
says only what happened, such as `admitted` or `rejected: unknown host`. The
code that writes the event sets the actor. `internal/job` declares the kinds one
time. `audit.Actor` uses the same words for the same actors. Thus the timeline
and the audit log give one kind to one actor
([Changes with no request](audit.md#changes-with-no-request)).

| Kind         | Name                                                          |
| ------------ | ------------------------------------------------------------- |
| `user`       | the subject of the token of the API request                   |
| `join-token` | the ID of the join token, not its secret                      |
| `system`     | what acted: `auto_admit`, `delete_after` or `controller`      |
| `reconciler` | the principal of the reconciler, such as `reconciler:cluster` |
| `agent`      | the machine ID of the agent that reported the change          |

A person makes `admitted`, `rejected`, `revoked`, `deleted`, `drain` and
`undrain`, and a rename of a host through osapi. A join token makes `admitted`
for a join, and `auto_admit` makes it for an automatic admission. `delete_after`
or a reconciler makes `deleted`. The controller makes `refused`. The agent makes
its own events, `enrollment_requested`, and `hostname_changed` when it reports a
new hostname.

`osapi client agent get` prints the actor in the column `BY`, and
`GET /api/agent/{hostname}` has it as `actor` on each item of `timeline`. Each
event of the timeline of the fleet has an `actor` of the same shape. The other
kinds name it as follows:

| Kind         | Actor                                                                                                                              |
| ------------ | ---------------------------------------------------------------------------------------------------------------------------------- |
| `job`        | `agent`, with the hostname that answered; `system` and `controller` for the events that the controller writes, such as `submitted` |
| `reconciler` | `reconciler`, with the principal of the reconciler                                                                                 |
| `audit`      | `user`, with the subject of the token, for a request; the actor and the user of the entry for a change with no request             |

The Timeline tab in the UI shows `by <kind> <name>` after the message, as the
`BY` column prints it. A join token reads `by join-token t1`, and a person reads
`by user ops@example.com`. It names who made an event one time. The Timeline of
an agent card shows it too.

## The timeline of one thing

The controller merges the events of a thing with each change of it in the audit
log, also a request of a person. The merge is one list with one cursor. Seven
filters make the list the timeline of one thing:

| Filter        | The thing                            | Its events                   | Each change of it in the audit log                                                                                                                   |
| ------------- | ------------------------------------ | ---------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| `agent`       | a hostname                           | the events of its agent      | each write on `/api/agent/<hostname>` and on `/api/agent/config/<hostname>`                                                                          |
| `machine`     | a machine ID                         | the events of its agent      | each entry whose target is the machine ID, and each write on `/api/admission/<machine ID>`                                                           |
| `job`         | a job ID                             | each status event of the job | the request that made it, by its `job_id`, and each write on `/api/job/<id>`                                                                         |
| `reconciler`  | a reconciler name                    | each result of its timeline  | each write on `/api/reconciler/<name>`, and each change by `reconciler:<name>`                                                                       |
| `certificate` | a certificate name                   | none                         | each entry whose target is the name; for `nats`, also each request to `/api/pki/nats`                                                                |
| `component`   | `controller` or `nats`               | none                         | each request to `/api/pki/key` for the controller or `/api/pki/nats` for NATS, and each `cert.` or `key.` action on one of its keys and certificates |
| `secret`      | a key of a vault, as `<vault>/<key>` | none                         | each write on `/api/secret/<vault>/<key>`, and the `POST /api/secret/<vault>` whose request names the key                                            |

The name of a key or a certificate of a process starts with the name of the
process, such as `controller-metrics`. Two names are different: the controller
has `api`, and NATS has `jetstream`. A key of a vault has its name in the
request that makes it, not in the path. Thus `secret` reads `request_summary` of
each `POST` to the vault.

Each filter that is set narrows the list. A record is read only when it has
events of each filter that is set. Thus `job` reads the job store and the audit
log, and not the timelines of the agents. `component` and `secret` read only the
audit log. A change is a write: a `GET` is not in the list. An entry of a
request has the words of the request. Its reason is the result of the audit
list: `ok`, `refused` for 401 and 403, `rejected` for another 4xx, or `failed`
for a 5xx.

A job that the store dropped after its TTL has no status event, and its audit
entries stay in its timeline. A token that does not see the target of the job
gets no status event of it.

## An event

One page of `GET /api/timeline?kind=agent&host=web-01&limit=1`:

```json
{
  "items": [
    {
      "time": "2026-12-20T20:31:05.123456789Z",
      "kind": "agent",
      "host": "web-01",
      "reason": "drain",
      "message": "Drain initiated",
      "actor": { "kind": "agent", "name": "4c1f9e2a7b3d4e5f8a9b0c1d2e3f4a5b" },
      "object": "4c1f9e2a7b3d4e5f8a9b0c1d2e3f4a5b"
    }
  ],
  "next": "1797798665123456789"
}
```

| Field     | `agent`               | `job`                                                           | `reconciler`           | `audit`                                                                                                                               |
| --------- | --------------------- | --------------------------------------------------------------- | ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| `time`    | the time of the event | `updated_at` of the job, or the time of its event               | the time of the result | the time of the entry                                                                                                                 |
| `reason`  | the event             | the status                                                      | the outcome            | the action of a change with no request; for a request `ok`, `refused` for 401 and 403, `rejected` for another 4xx, `failed` for a 5xx |
| `message` | the message           | the operation and the error, or the message of its status event | the key and the error  | the words of the entry; for a change with no request, then its target                                                                 |
| `object`  | the machine ID        | the job ID                                                      | the reconciler         | the ID of the entry                                                                                                                   |

`time` has `render:"age"`, so the CLI prints the column `AGE`. `reason` has
`render:"status"`, so `failed`, `error` and `ended` are red in the terminal.
`actor` has the label `By`. `object` names the thing of the event, and the table
leaves it out.

`host` is a hostname. The target of a job can be a machine ID. The key of a
result of a reconciler can end with one, such as `agents.<machine ID>`. The
controller reads the hostnames from the admission records and the registry, as
the audit, job and reconciler groups do. Thus the `host` of an event is the
hostname of a machine ID that osapi knows. The key in the message of a result
has the hostname in place of the machine ID at its end, as `key_name` has it. A
machine ID that osapi does not know stays as it is. `--host` takes a hostname or
a machine ID. The target scope of a token checks the host as the record has it.

An event of a reconciler whose key ends with a machine ID that osapi knows also
has `agent`, the hostname of that machine. The UI links the event to the page of
that agent. The table of the CLI leaves `agent` out, because the message has the
hostname.

## The API

The `timeline` endpoint group, in `internal/controller/endpoints/timeline`, has
one method. The CLI command, the spec, the SDK service and the CLI page come
from it.

| Route               | CLI                          | Operation     | Permission      |
| ------------------- | ---------------------------- | ------------- | --------------- |
| `GET /api/timeline` | `osapi client timeline list` | `GetTimeline` | `timeline:read` |

| Input         | Validator                                                    | Default          |
| ------------- | ------------------------------------------------------------ | ---------------- |
| `kind`        | `omitempty,enum`, of `types.EventKind`                       | each kind        |
| `host`        | `omitempty,min=1,max=255`                                    | each host        |
| `agent`       | `omitempty,min=1,max=255`                                    | no thing         |
| `machine`     | `omitempty,min=1,max=64`                                     | no thing         |
| `job`         | `omitempty,uuid`                                             | no thing         |
| `reconciler`  | `omitempty,min=1,max=64`                                     | no thing         |
| `certificate` | `omitempty,min=1,max=255`                                    | no thing         |
| `component`   | `omitempty,enum`, of `types.ComponentType`                   | no thing         |
| `secret`      | `omitempty,max=193`, with `pattern:"^([^/]+/[^/]+)?$"`       | no thing         |
| `limit`       | `min=1,max=500`                                              | 100              |
| `after`       | `omitempty,max=41`, with `pattern:"^([0-9]+([.][0-9]+)?)?$"` | the newest event |

Each input is in the query. `kind` is a `types.EventKind`, and `enum` is the
rule of a type that has a list of values, so the input needs no new rule. `host`
and `agent` have the rule of the hostname filters of `agent` and `pki`. The
validator refuses a bad value with 400 and `invalid_request`, with the error on
its field. A host that no agent has is not an error, because the timeline tells
the past.

It is a [cursor list](api.md#a-list-is-items-and-total_items),
`.Pages("after", "next")`: `items`, newest first, and `next`. `next` is the time
of the last event of the page, in unix nanoseconds, as the key of a timeline has
it. When the page read the audit log, `next` also has a dot and a sequence of
the audit log, such as `1797798665123456789.48213`. The next request sends
`next` as `after`. A page holds the events older than the time of `after`. A
page does not end between two events with the same time, so it can hold more
than `limit` events. On the last page, `next` is empty.

The sequence is the sequence of the newest audit entry that the page read and
left out, plus one. When the page has each audit entry that it read, it is the
sequence of the oldest entry that the read got. When the read got no entry, it
is the sequence of `after`. The audit read of the next page starts below the
sequence. Thus a page does not read the newer entries of the log again. An
export of the audit log pages in the same way
([An export reads one page](audit.md#an-export-reads-one-page)). The log can get
an entry between the reads of two pages, with a time older than `after`. As in
an export, that entry is on no later page. The time alone cannot start the read.
The time of a request entry is the start of the request, and the stream keeps
the entry at the end of the request. Thus the log is not in the order of time.

The command reads each page until `next` is empty, as
`osapi client audit export` does, and prints each page when it reads it. With
`--json`, each page is one JSON document. Thus
`osapi client timeline list --kind agent --host web-01 --json` prints each event
of `web-01` that the records keep, in documents of 100 events. `--limit` sets
the size of a page. `--agent`, `--machine`, `--job`, `--reconciler`,
`--certificate`, `--component` and `--secret` set the filters of one thing. Each
page reads the `agent`, `job` and `reconciler` records again from the newest
entry, and skips the entries newer than `after`.

### Each kind needs the permission of its record

The list needs `timeline:read`, the read permission of its group, and each kind
needs the read permission of its record: `agent:read`, `job:read`,
`reconciler:read` and `audit:read`. The timeline leaves out a kind that the
token cannot read. A request with `kind` of such a kind gets 403, `forbidden`,
and the error names the permission. Thus the timeline shows only what the token
can read on another page. The list once needed `agent:read` and no
`timeline:read`. Thus a role without it, such as `auditor`, could not read the
timeline of a job, which needs only `job:read` and `audit:read`.

| Role                             | Sees                         |
| -------------------------------- | ---------------------------- |
| `admin`                          | each kind                    |
| `operator`, `automation`, `read` | `agent`, `job`, `reconciler` |
| `observer`                       | `agent`                      |
| `auditor`                        | `job`, `audit`               |

A token with a target scope sees an event only when `authtoken.Sees` accepts its
host ([Permissions](permissions.md#a-tokens-target-scope)). An `audit` event has
no host, so a scoped token does not see it. A scoped token thus gets no change
of the audit log in the timeline of a thing.

### What a request reads

A request with no `kind` and no thing reads the four records:

- `agent`: the keys of `timeline.>`. The key of an event has its time,
  `timeline.<machine ID>.<event>.<unix nanoseconds>`. Thus the controller reads
  the value of a key only when the key can be on the page. A host, an agent or a
  machine filter reads values, newest first, until the page is full. A key has
  the machine ID and not the hostname.
- `job`: each `failed` and `partial_failure` job older than `after`, at the time
  of its newest event, newest first, through `FailedJobs` of the job client. The
  [index of the jobs](job-system.md#the-index-of-the-jobs) gives them, so the
  read reads no key of the job store, and it stops when the page is full. The
  filter `job` reads only that job, and gives each event of its timeline.
- `reconciler`: the results of each reconciler, through `Manager.Results`, which
  reads each result of the `reconcile` bucket. The filter `reconciler` reads the
  timeline of that reconciler, through `Manager.Timeline`. A reconciler that the
  controller does not have gives no event.
- `audit`: `Scan` of the audit log, newest first, below the sequence of `after`,
  until the page is full. The timeline of the fleet keeps the entries with an
  actor. The timeline of a thing keeps the writes of the thing. An entry with an
  actor has no subject of its own. Thus the scan of one page can read the whole
  log, as the audit list does
  ([The list reads the whole log](audit.md#the-list-reads-the-whole-log)). The
  scans of all the pages read the log one time. On the lab, the log had about
  88,000 entries. Each page of `kind=audit` took about 150 ms, and the 84 pages
  took 8.6 s. `time osapi client timeline list --kind audit --json > /dev/null`
  measures it again.

A read that fails fails the request, with its error. A timeline without one of
its records looks complete, and it is not.

Each record keeps its events for its own time:

| Kind         | Kept                                                                   |
| ------------ | ---------------------------------------------------------------------- |
| `agent`      | always: `agent-state` has no TTL, and nothing deletes a timeline event |
| `job`        | `nats.kv.ttl` of the job store, one hour by default                    |
| `reconciler` | while the key exists                                                   |
| `audit`      | the retention of the audit stream                                      |

Thus a failed job leaves the timeline of the fleet after one hour by default,
and a drain stays. The key list of the timelines grows with the age of the
fleet, and the `agent` read grows with it.

### Audit and spans

The request is a `GET`. The audit middleware writes one entry for it, with no
summary, as for each read
([audit](audit.md#a-read-is-recorded-and-not-summarised)). The timeline changes
no state, so it writes no other entry.

The handler starts `timeline.list` under the span of the request, with the
attributes `osapi.timeline.kind` and `osapi.timeline.count`. `opCounts` has the
row `osapi.timeline.count` to `events`, so the trace tree shows the count as
`events=12`. The reads are its children, each with the span of its method. These
are `agent.timeline` with no machine ID, `job.failed` or `job.get` for one job,
`reconciler.results` or `reconciler.timeline` for one reconciler, and
`audit.scan`. [Observability](observability.md#the-span-tree-of-a-request) has
the span tree.

No entry, span or event has a secret. The message of a `job` event has the type
of the operation, not its data. An `audit` entry has no key or credential
([Changes with no request](audit.md#changes-with-no-request)).

### Tests

- The definition has a `Fails` case for each rule of the input. A kind that is
  not in the list fails. A limit of -1 or 501 fails. A host of 256 characters
  fails. An agent of 256 characters, a machine of 65, a reconciler of 65 and a
  certificate of 256 fail. A job that is not a UUID fails. A component that is
  not a type of component fails. A secret with no key, or of more than 193
  characters, fails. An `after` that is not a number, an `after` with no
  sequence after its dot, and an `after` of 42 characters fail. The endpoint DSL
  runs each case.

## What a user learns

`osapi client timeline list` and its page in the docs come from the endpoint
group. The `osapi-operations` skill names the command in `references/fleet.md`,
with its `--json` use, and links its page. The SDK gets the `Timeline` service
from the spec. `osapi sdk` lists it, and the `osapi-sdk` skill names it. The
test of the skills fails on a command group or a service that no skill names
(osapi-io/osapi#1473).

## What this page does not cover

- A push of events. The CLI reads the timeline when it runs.
- A store of events. When a record must keep its events longer, its own TTL or
  retention changes.
- The events that a controller or a NATS server writes. They are not one of the
  four records
  ([The timeline of a controller and of NATS](observability.md#the-timeline-of-a-controller-and-of-nats)).
  `component` gives only the changes of its keys and certificates in the audit
  log.
- The route of the results of one reconciler,
  `GET /api/reconciler/{name}/timeline`, which the filter `reconciler` reads
  ([The timeline of a reconciler](reconcilers.md#the-timeline-of-a-reconciler)).
- The status events of one job in full: `osapi client job get` and the page of
  the job.
