# The event list

The event list tells what happened on the fleet. It has the joins, the admission
decisions, the drains and the changes of a condition. It also has the failed
jobs, the reconcile errors, and the rotations of a certificate or a key.
`GET /api/event` and `osapi client event list` answer it, and
[the Events page](ui.md#the-events-page) of the UI shows it.

The list has no store of its own. At each request, the controller reads it from
four records that osapi already keeps. A new stream needs a writer at each place
that changes state, and each of these records already has that writer.

## Where an event comes from

| Kind         | Record                                                    | Events                                              | Host                      |
| ------------ | --------------------------------------------------------- | --------------------------------------------------- | ------------------------- |
| `agent`      | the timeline of each agent, `timeline.>` in `agent-state` | each event of a timeline                            | the hostname of the event |
| `job`        | the job store, `job-queue`                                | a job whose status is `failed` or `partial_failure` | the target of the job     |
| `reconciler` | the results of the reconcilers, in `reconcile`            | a key whose last outcome is `error` or `ended`      | the host that ran it      |
| `system`     | the audit log                                             | an entry that no request made                       | none                      |

The `agent` events are the timeline that the page of an agent shows. The agent
writes most of them: `started`, `stopped`, `cordoned`, `config_applied`, a
condition, and a change of its address, its OS or its labels. The controller
writes `hostname_changed`, `enrollment_requested`, `admitted`, `rejected`,
`revoked`, `deleted` and `refused`.

A drain is two events. The controller writes `drain` with the message
`Drain initiated via API` when the request comes. The agent writes `drain` with
`Drain initiated` when it stops taking jobs. An undrain is two events too:
`Undrain initiated via API` and `Resumed accepting jobs`.

The `system` events are the
[changes with no request](audit.md#changes-with-no-request), the entries with an
`actor`. Examples are a certificate or a key that a process makes or rotates,
and a new signature of the NATS credentials. A join with a join token and a
delete of a machine that stopped reporting are `system` events too. A delete of
a machine is in two records, so it is two events: `deleted` of the agent, and
`agent.delete` of the system.

## An event

One page of `GET /api/event?kind=agent&host=web-01&limit=1`:

```json
{
  "items": [
    {
      "time": "2026-12-20T20:31:05.123456789Z",
      "kind": "agent",
      "host": "web-01",
      "reason": "drain",
      "message": "Drain initiated",
      "object": "4c1f9e2a7b3d4e5f8a9b0c1d2e3f4a5b"
    }
  ],
  "next": "1797798665123456789"
}
```

| Field     | `agent`               | `job`                       | `reconciler`           | `system`                          |
| --------- | --------------------- | --------------------------- | ---------------------- | --------------------------------- |
| `time`    | the time of the event | `updated_at` of the job     | the time of the result | the time of the entry             |
| `reason`  | the event             | the status                  | the outcome            | the action, such as `cert.switch` |
| `message` | the message           | the operation and the error | the key and the error  | the user and the target           |
| `object`  | the machine ID        | the job ID                  | the reconciler         | the ID of the entry               |

`time` has `render:"age"`, so the CLI prints the column `AGE`, and the UI shows
an age. `reason` has `render:"status"`, so `failed`, `error` and `ended` are red
in the terminal and on the page. `object` is what the Events page links
([The Events page](ui.md#the-events-page)).

## The API

The `event` endpoint group, in `internal/controller/endpoints/event`, has one
method. The CLI command, the spec, the SDK service and the CLI page come from
it.

| Route            | CLI                       | Operation   | Permission   |
| ---------------- | ------------------------- | ----------- | ------------ |
| `GET /api/event` | `osapi client event list` | `GetEvents` | `agent:read` |

| Input   | Validator                                     | Default          |
| ------- | --------------------------------------------- | ---------------- |
| `kind`  | `omitempty,oneof=agent job reconciler system` | each kind        |
| `host`  | `omitempty,min=1,max=255`                     | each host        |
| `limit` | `omitempty,min=1,max=500`                     | 100              |
| `after` | `omitempty,max=20`, with `pattern:"^[0-9]*$"` | the newest event |

Each input is in the query. Each validator is a standard tag, so the input needs
no new rule. `host` has the rule of the hostname filters of `agent` and `pki`,
and `after` has the cursor rule of `audit export`. The validator refuses a bad
value with 400 and `invalid_request`, with the error on its field. A host that
no agent has is not an error, because the list tells the past.

It is a [cursor list](api.md#a-list-is-items-and-total_items),
`.Pages("after", "next")`: `items`, newest first, and `next`. `next` is the time
of the last event of the page, in unix nanoseconds, as the key of a timeline has
it. The next request sends it as `after`. A page holds the events older than
`after`. A page does not end between two events with the same time, so it can
hold more than `limit` events. On the last page, `next` is empty.

The command reads each page until `next` is empty, as
`osapi client audit export` does, and prints each page when it reads it. With
`--json`, each page is one JSON document. Thus
`osapi client event list --kind agent --host web-01 --json` prints each event of
`web-01` that the records keep, in documents of 100 events. `--limit` sets the
size of a page. Each page reads the four records again from the newest entry,
and skips the entries newer than `after`. The UI reads one page, and Older reads
the next ([The Events page](ui.md#the-events-page)).

### Each kind needs the permission of its record

The method has `.Permission(types.PermAgentRead)`, so the `agent` events need
the permission of the agents. Each other kind needs the read permission of its
record: `job:read`, `reconciler:read` and `audit:read`. The list leaves out a
kind that the token cannot read. A request with `kind` of such a kind gets 403,
`forbidden`, and the error names the permission. Thus the list shows only what
the token can read on another page, and osapi gets no new permission.

| Role                             | Sees                         |
| -------------------------------- | ---------------------------- |
| `admin`                          | each kind                    |
| `operator`, `automation`, `read` | `agent`, `job`, `reconciler` |
| `observer`                       | `agent`                      |
| `auditor`                        | no list: no `agent:read`     |

A token with a target scope sees an event only when `authtoken.Sees` accepts its
host ([Permissions](permissions.md#a-tokens-target-scope)). A `system` event has
no host, so a scoped token does not see it.

### What a request reads

A request with no `kind` reads the four records:

- `agent`: the keys of `timeline.>`. The key of an event has its time,
  `timeline.<machine ID>.<event>.<unix nanoseconds>`. Thus the controller reads
  the value of a key only when the key can be on the page. A host filter reads
  values, newest first, until the page is full, because a key has the machine ID
  and not the hostname.
- `job`: the `failed` and `partial_failure` jobs, newest first, as
  `job list --status` reads them, until a job is older than the page.
- `reconciler`: the results of each reconciler, through `Manager.Results`, which
  reads each result of the `reconcile` bucket.
- `system`: `Scan` of the audit log, newest first, until it has one entry more
  than the page. An entry with an actor has no subject of its own. Thus the scan
  can read the whole log, as a filter of the audit list does
  ([Filters read the whole log](audit.md#filters-read-the-whole-log)).

A read that fails fails the request, with its error. A list without one of its
records looks complete, and it is not.

Each record keeps its events for its own time:

| Kind         | Kept                                                                   |
| ------------ | ---------------------------------------------------------------------- |
| `agent`      | always: `agent-state` has no TTL, and nothing deletes a timeline event |
| `job`        | `nats.kv.ttl` of the job store, one hour by default                    |
| `reconciler` | while the key exists                                                   |
| `system`     | the retention of the audit stream                                      |

Thus a failed job leaves the list after one hour by default, and a drain stays.
The key list of the timelines grows with the age of the fleet, and the `agent`
read grows with it.

### Audit and spans

The request is a `GET`. The audit middleware writes one entry for it, with no
summary, as for each read
([audit](audit.md#a-read-is-recorded-and-not-summarised)). The list changes no
state, so it writes no other entry.

The handler starts `event.list` under the span of the request, with the
attributes `osapi.event.kind` and `osapi.event.count`. `opCounts` gets the row
`osapi.event.count` to `events`, so the trace tree shows the count as
`events=12`. The reads are its children, each with the span of its method:
`agent.timeline` with no machine ID, `job.list` for each status,
`reconciler.results`, and `audit.scan`
([Observability](observability.md#the-span-tree-of-a-request)).

No entry, span or event has a secret. The message of a `job` event has the type
of the operation, not its data. A `system` entry has no key or credential, and
`audittest.Leaks` checks it.

### Tests

- The definition has a `Fails` case for each rule of the input. A kind that is
  not in the list, a limit of 0 or 501, and a host of 256 characters fail. An
  `after` that is not a number, or that has 21 digits, fails too. The endpoint
  DSL runs each case.
- The tests of the handler use the mocks of the four reads. They check the order
  of the events, and that a page does not end between two events with the same
  time. They also check `next` and `after`, the filters, a kind that the token
  cannot read, a scoped token, and a read that fails.
- The test of the manager checks that `Results` gives each result of each
  reconciler, and its span.
- `internal/apicontract` records the route.
- `TestRefusals` of the integration suite sends `kind=pod`, and the lab shows
  the field error in the CLI.
- In the lab, a drain of a host is an `agent` event in the CLI and on the Events
  page.

## What a user learns

`osapi client event list` and its page in the docs come from the endpoint group.
The `osapi-operations` skill names the command in `references/fleet.md`, with
its `--json` use, and links its page. The SDK gets the `Event` service from the
spec. `osapi sdk` lists it, and the `osapi-sdk` skill names it. The test of the
skills fails on a command group or a service that no skill names
(osapi-io/osapi#1473).

## What this page does not cover

- A push of events. The Events page reads the list again each 10 seconds.
- A store of events. When a record must keep its events longer, its own TTL or
  retention changes.
- The timeline of one job: `osapi client job get` and the page of the job.
