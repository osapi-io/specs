# The audit trail

osapi records each request to an authenticated endpoint. It records who made the
request, what the request asked for, what came back, and which job it made. It
also records each change that no request makes, such as a first start.
`audit:read` is an admin-only [permission](permissions.md). Only `admin` and
`auditor` have it. Thus these two roles can see these records, and the other
roles cannot.

## What an entry holds

An entry has eighteen fields. The table below has seventeen rows, because
`method` and `path` describe one thing.

| Field             | Is                                                     |
| ----------------- | ------------------------------------------------------ |
| `id`              | the entry's own identifier                             |
| `timestamp`       | when the request was processed                         |
| `user`            | the authenticated subject, from the JWT `sub` claim    |
| `actor`           | the kind of who made a change that no request made     |
| `action`          | what that change did, such as `cert.create`            |
| `target`          | what that change changed                               |
| `roles`           | the roles the token carried                            |
| `targets`         | the target scope of the token, if it has one           |
| `method`, `path`  | the request                                            |
| `operation_id`    | the OpenAPI operation, where one is known              |
| `source_ip`       | the client                                             |
| `response_code`   | what came back                                         |
| `duration_ms`     | how long it took                                       |
| `trace_id`        | the OpenTelemetry trace, for correlation               |
| `job_id`          | the job the request created, if it created one         |
| `request_summary` | what the request asked for, with sensitive values gone |
| `steps`           | the step tree of the job, for each host                |

`job_id` joins an audit entry to the status timeline of a job. Thus you can
answer "who asked for this" and "what happened to it" together.

`steps` records the behavior chain of the job: the calls of other behaviors that
the method made on each host. The API also answers `chain`, the same steps on
one line for each host, which `osapi client audit get` prints. The store does
not keep `chain`. The endpoint makes it from `steps` with `client.FormatSteps`.

The API answers four more fields that the store does not keep. `what` is what
the entry did, in plain words. `Entry.Words` makes it from the method and the
path of a request, such as `Paused reconciler cluster` for
`POST /api/reconciler/cluster/pause`. For a change with no request, it uses the
`action`, such as `Made a certificate` for `cert.create`. A verb names the
change only at the end of the path of a `POST`. Thus a file with the name
`pause` is not a pause.

`hostname` is the hostname of the machine that the entry names by its machine
ID: the `user` of an agent, else the `target`. The controller reads the names
from the admission records and from the registry. The name that an agent reports
wins. The field is absent when osapi does not know the machine.

`actor` of a request is `user`, and its `user` is the subject of its token. The
store keeps no actor for a request, so the read answers it.

`result` is the result of the request in one word, from `response_code`. It is
`ok`, `refused` for 401 and 403, `rejected` for another 4xx, or `failed` for a
5xx. `Entry.Result` gives it, and `result_counts` of the list counts the same
words ([The list reads the whole log](#the-list-reads-the-whole-log)).
`audit list`, `audit export` and `audit get` answer it.
`osapi client audit list` prints the words, the actor and the result.

## Changes with no request

A change of state that no request makes has an entry too. Its `actor` is the
kind of who made it:

- `system`: a process on its own
- `agent`: an agent
- `join-token`: a join token
- `local`: a command on the host
- `reconciler`: a [reconciler](reconcilers.md) of the controller

Its `user` is the name of the actor, such as `nats` or `controller`. Its
`action` and `target` tell what changed. The `user` of a `local` entry is the
user of the operating system that ran the command. Under `sudo`,
`audit.LocalUser` gives `SUDO_USER` when the user is root. Thus an entry of a
command that `osapi cluster apply` runs over SSH names the user of the SSH
connection.

`system`, `agent`, `join-token` and `reconciler` are also the kinds of the actor
of an event in the timeline of an agent. `internal/job` declares them one time
([Who made an event](timeline.md#who-made-an-event)).

No entry has a key or a credential, and a test checks it. `audittest.Leaks`
finds each piece of 16 characters of each line of a key in an entry or in a
span.

A first start makes files with no request: the operator and the credentials of
NATS, the certificates, and the JetStream key. Each write has one entry of the
actor `system`:

| Process        | User         | Action                               | Target                           |
| -------------- | ------------ | ------------------------------------ | -------------------------------- |
| NATS           | `nats`       | `natsauth.create`, `natsauth.update` | the directory of the credentials |
| NATS           | `nats`       | `cert.create`, `key.create`          | the certificate, or `jetstream`  |
| the controller | `controller` | `cert.create`                        | `api`, or `controller-metrics`   |

NATS also writes entries of the actor `system` and the user `nats` after its
first start. It writes `natsauth.update` at a later start, when it signs the
account and the credentials again for its version
([What each NATS setup needs](agent-join.md#what-each-nats-setup-needs)). It
writes `controller_key.next.keep`, `controller_key.next.drop` and
`controller_key.switch` for the files of the controller's key that it follows.
It writes `controller_key.trust` when it takes a key from `controller.pub`. In a
rotation of its certificate, it writes `cert.create` of `nats.next.crt` and
`cert.switch` to it
([A rotation of the NATS server's certificate](agent-join.md#audit-and-spans)).
The two entries of the rotation of the certificate and `controller_key.trust`
have fingerprints, and `cert.switch` has the reason `trusted` or `grace`. The
other entries of the controller's key name only the file.

The target of `cert.create` is the name that `osapi pki cert list` shows. The
summary names the file. An agent host keeps no audit log, so the metrics
certificate of an agent has its span and no entry
([Observability](observability.md#tracing-carries-across-the-queue)).

The audit stream does not exist at the first start of NATS. Thus the process
keeps each entry in `audit.pending` before it writes the file, in
`nats.server.store_dir` for NATS and in `controller.pki.key_dir` for the
controller. After the write, it marks the entry written, or drops it when the
write failed and no earlier write marked it. It sends each marked entry when the
stream exists. This includes the entry of an earlier write of a file that a
later write changed, such as a certificate that rotates. A stop between the
write and the send loses no entry. A start that fails after the write sends its
entry at the next start. A stop can leave an entry between its write and its
mark. The next start sends that entry when its file holds the content of the
write, and drops it when not. In one process, each write and each send of the
pending entries runs alone. Thus a send never drops the entry of a write that is
in progress.

A file that does not parse goes to `audit.pending.bad`, with a warning in the
log. `audit.Pending` in `internal/audit` does this for each process
(osapi-io/osapi#2219, #2238).

A process can write the same file again after its first start, such as a key
that rotates. `Pending.Make` keys a first-start entry by its file alone.
`Pending.Rewrite` keys an entry by the file and by the fingerprint of the file
after the write. The fingerprint is `audit.Fingerprint`, the SHA-256 of the
content. Thus a second write of the same file keeps its own entry while the
first waits (osapi-io/osapi#2255).

A running process sends the entry right after its write, with `Send`. The next
start sends an entry that did not go. The follower of the controller's key in
NATS keys each write of a key file by the fingerprint of its PEM.

The switch of the controller to its next key writes `key.rotate`, of the actor
`system`, the user `controller` and the target `controller`. The summary has the
fingerprints of the previous key and the new key. The switch writes it after it
writes its record, and an entry that does not write is logged: the switch stays
done. The request that starts the rotation has its own entry, so the start
writes none (osapi-io/osapi#2224).

Each request of the controller to its signer writes `signer.<op>`, such as
`signer.sign`, of the actor `system` and the user `controller`. Its target is
the key, and its code is the result. A request that makes a key writes
`key.create`. A move of the keys at an upgrade writes the local entry
`signer.adopt` ([Audit and spans](signer.md#audit-and-spans)).

After a switch or a start, the controller signs the stored configs of the agents
again with its current key
([The config from the cluster](configuration.md#the-config-from-the-cluster)).
Each one writes `agent.config.sign`, of the actor `system` and the user
`controller`. Its target is the machine ID.

Two deletes of an admitted machine come from no request. `agent.delete` has the
actor `system` and the user `delete_after` for a machine that
[stopped reporting](admission.md#machines-that-stop-reporting). It has the actor
`reconciler` and the user `reconciler:cluster` for
[a host that leaves the cluster](reconcilers.md#a-host-that-leaves-the-cluster).
A delete that fails writes the entry too, with the code 500 and the error,
because it can have removed the key already.

## A read is recorded and not summarised

osapi fills `request_summary` only for `POST`, `PUT`, `PATCH` and `DELETE`. A
`GET` makes an entry with no summary.

This is deliberate. The body of a read has nothing useful to keep. But there is
an effect to know. **osapi records who read the audit log. It does not record
what that person searched for.** The same is true for each other query. If you
need that information, the entry does not have it.

## Redaction is a denylist, and that is the thing to watch

`Summarize` keeps only the content type and the size of a body that is not JSON,
such as `[multipart/form-data, 436 bytes]`. It parses a JSON body, and goes
through the maps and slices of the body recursively. If the lowercase name of a
field is on this list, it replaces the value with `[redacted]`:

```
password       password_hash    passwordhash  secret
token          bearer_token     private_key   privatekey
key_data       stdin            content       authorization
nats_keys      controller_keys  agent_keys
```

There are fifteen names.

`stdin` and `content` connect to other parts. [Running commands](exec.md) uses
`stdin` to keep a secret out of the arguments of a command. `content` is a file
body for the deployer. Without the list, osapi stores all of the two.

`nats_keys`, `controller_keys` and `agent_keys` are the maps of config keys of
the request of `install update`. osapi redacts each value in them. They do not
have the type `secret.Value`, because osapi resolves a `secret.Value`, and the
config keeps each reference as a reference.

A behavior adds to the list, and you do not edit the list. Also, osapi redacts
each input field of type `secret.Value`, of each behavior and each endpoint
group, by name. An example is `join` of `install`. The fixed list is for the
hand-written domains.

osapi also redacts the value of each secret key of the config, by the name of
the key, at each level of a JSON body. An example is
`controller.client.security.bearer_token`. The Cluster `PUT` does not get this
redaction, because its body is a form. Its summary has no value of the spec.

A `secret://` reference in a redacted field stays, so the entry shows which
secret the request used. [Secrets](dsls.md#secrets) describes this.

The `args` of command exec and the `command` of command shell can hold any text,
also a secret. Thus the summary keeps only their length and SHA-256, in the form
`(<length> bytes, sha256 <hex>)`. The two fields have the tag `audit:"digest"`,
as the `command` of a Docker container has. The summary finds the tagged fields
by the method and the route of the request, from `behavior.DigestFields()`. It
does not find them by the name, because the `command` of exec is the program,
which the summary keeps
([Command exec through the broker](built-in-behaviors.md#command-exec-through-the-broker)).

**osapi stores a field that is not on the list as it came.**

If a domain adds `api_key`, `passphrase`, `credentials` or `bearer` as a
`string`, osapi redacts none of them. Nothing in the build tells you. Give a
field with a secret the type `secret.Value`. The other direction has a guard.
`TestSecretsAreTyped` in `internal/dslcheck` fails on a `string` input field of
a DSL with a name on the list, unless its allowlist gives a reason.

**Nothing leaks now.**

The list covers each field with a secret in the request body of each domain:

- `password` is on the list.
- `content` is on the list.
- The `key` of `node/user` is an SSH *public* key.
- The `data` of `job` never gets to redaction. `Summarize` sees only a request
  body, and that field is in a response.
- The summary keeps only the length and the SHA-256 of the `args` of command
  exec and the `command` of command shell.

Thus, for each other field, this is a risk, not a defect. osapi-io/osapi#551
records it.

The match uses only the field name. osapi stores a secret in a field with the
name `value`. It also stores a secret that is joined into a string with a safe
name.

## Two limits, and they behave differently

**The middleware reads 64 KiB or less.** osapi **does not record** a request
body that is larger. The summary becomes
`[body over 65536 bytes, not recorded]`, and osapi keeps nothing of the request.

**A summary keeps 2048 bytes or less.** osapi parses and redacts a body under 64
KiB. Then it cuts the body to this size. A cut summary **says that it was cut**.
Thus a reader does not think that part of a request is all of it.

This difference is important when you read an entry. The first marker means that
the request was too large to examine. The second marker means that osapi
examined it and made it shorter. A file deploy of a large template gets the
first marker. Thus the audit trail records that the deploy occurred, and nothing
about the deployed file.

## Where entries go

`Store` is an interface with three methods: `Write`, `Get` and `Scan`. `Scan`
gives each entry below a stream sequence to a function, newest first, until the
function returns false. A sequence of 0 starts at the newest entry. It reads the
log one page at a time, so a read of the whole log holds one page in memory
(osapi#1795). The implementation is `StreamStore`. It uses a **NATS JetStream
stream**, not a KV bucket. An audit trail is a sequence that only grows at the
end, and a stream has that shape.

A read from the store has a five-second fetch timeout.

## The list reads the whole log

`GET /api/audit` and `osapi client audit list` take five filters:

- `writes` (each request but a GET, and each change with no request)
- `user`
- `operation` (text of the operation ID or of the path, in any case)
- `status`
- `target` (the exact `target` of an entry, such as the name of a certificate)

The `target` filter gives the timeline of one thing. The entries of a
certificate have its name in `target`, not in the path, so `operation` does not
find them. The timeline of a certificate uses it
([The timeline of one thing](timeline.md#the-timeline-of-one-thing)), and the
page of a certificate shows that timeline ([Certificates](ui.md#certificates)).

An entry is listed when it matches each filter that is set. The stream pages by
sequence, so it cannot skip the entries that do not match, and it cannot count
them. Thus each request reads the whole log with `Scan`, with a filter or with
none. It counts each entry that matches, and keeps only the entries of its page.
A token with a target scope is the same as a filter. The request counts and
pages only the entries of requests to a target in its scope.
[Permissions](permissions.md#a-tokens-target-scope) has the rule.

The span of the request has the five filters as attributes, above the
`audit.scan` that reads the log
([Observability](observability.md#the-span-tree-of-a-request)).

The answer has the counts of the entries that match:

| Field           | Counts                                                                                                                         |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `total_items`   | the entries that match each filter                                                                                             |
| `writes`        | the entries that change something, each request but a GET and each change with no request, that match each filter but `writes` |
| `reads`         | the GET requests that match each filter but `writes`                                                                           |
| `result_counts` | the entries that match each filter, by result: `ok`, `refused` for 401 and 403, `rejected` for another 4xx, `failed` for a 5xx |

`result_counts` always has the four keys, and its sum is `total_items`. `writes`
and `reads` leave out the `writes` filter, so a caller that lists only the
writes gets both numbers. With `writes` set, `total_items` and `result_counts`
have no read. `osapi client audit list` prints the three counts under the table.

The cost of the list grows with the size of the log, which the retention of the
stream limits. An index by subject, such as one subject for each method, would
let JetStream filter with no full read. Nothing needs it yet.

## An export reads one page

`GET /api/audit/export` and `osapi client audit export` give the log one page at
a time, newest first. The request takes `after` and `limit`. `limit` is 1000
when the request does not set it, and it cannot be more than 1000. The answer
has `items` and `next`, which is the stream sequence of the last entry of the
page. The next request sends `next` as its `after`. On the last page, `next` is
empty ([a cursor list](api.md#a-list-is-items-and-total_items)).

The endpoint calls `Scan` with `after` as the sequence. Thus a page starts below
the page before it, and does not read the newer entries again. `Scan` reads the
stream in chunks of 500 sequences, and the endpoint stops it after one entry
more than `limit`. That entry tells that the log continues. A page holds at most
`limit` entries, so an export of a large log does not hold all of the log in
memory (osapi-io/osapi#1861). A token with a target scope gets only the entries
in its scope. `Scan` reads the entries out of its scope too, and the endpoint
skips them. Thus a page of a token with a scope can read many more entries than
`limit`.

The command reads each page, with the `next` of a page as the `after` of the
page that follows. It prints each page when it reads it. With `--json`, each
page is one JSON document. The UI reads each page into one file.

## The write outlives the request

The middleware puts each entry in a queue of 1024 entries. One writer takes the
entries from the queue and writes them to the store. The writer uses
`context.Background()` with a limit of 5 seconds for each write, not the context
of the request.

This is deliberate. Without it, a client that disconnects during a request
cancels its own audit entry, and so does a request that times out. **A request
that fails is the one that you most need a record of.** osapi logs a write
failure and does not return it. Thus an audit failure never makes a successful
request fail.

When the queue is full, a request waits 1 second for space. After that, osapi
drops the entry and logs the drop as an error. Thus a store that does not answer
cannot stop the API, and the number of goroutines does not increase.

`Stop` of the API server writes the entries in the queue until its context ends.
A request that ends while the server drains writes its own entry.

The entry has the status that the client gets. A handler that returns an error
has not written its response yet, because the error handler of Echo runs after
the middleware. Thus the middleware records the status of the error: the code of
an `HTTPStatusCoder`, or 500. A handler that panics gets an entry with 500. The
middleware logs the panic and its stack at the error level, and answers 500 with
the message `internal error`. The answer has no text of the panic.

## One job ID per entry, the first one

`RecordJobID` writes into a context sink. The sink keeps the **first** job ID
that it gets:

```go
if sink.id == "" {
    sink.id = jobID
}
```

Almost all requests make one job, and osapi records it. If a request makes more
than one job, osapi records the first and loses the others. Thus the audit trail
cannot show all of the jobs that one call made.

## The steps come from the job client, at request time

The sink that keeps the job ID also keeps the steps. The job client calls
`RecordSteps` for each response that it collects: one host for a job to one
host, and each host for a broadcast. It calls it also when the job failed on the
host, because a response that failed has its steps. The sink keeps only the
steps of the job that it recorded. The middleware reads the steps after the
handler returns, and writes them in the entry.

A request with no job can have one step too. `audit.RecordStep` keeps it. The
write of an agent config is such a step, on the host of the agent. The `Target`
of the step has the version: `agent config.set version 7 (changed)`
([The config from the cluster](configuration.md#the-config-from-the-cluster)).
`FormatSteps` and the step label of the UI print the target after the method.

osapi records the steps at request time, and does not read them from the job
when an auditor reads the entry. An entry is append-only, and it stays for the
`max_age` of the audit stream. A job stays only for the TTL of the job bucket.
Thus a join at read time loses the chain when the job expires, and the chain of
an entry can change after the write.

The cost: a host that answers after the request returned is not in the entry.
That is a host that answers after the timeout, or after the controller stopped
the wait for a broadcast. The job has the steps of that host.

## Where this connects

[Permissions](permissions.md) has `audit:read`, and why only `admin` and
`auditor` have it.

[Running commands](exec.md) has the `stdin` field that redaction protects, and
why a secret goes there and not into an argument.

[The job system](job-system.md) has the job that `job_id` points to, and its
status events.

[Behaviors](behaviors.md#chains) has the step tree that `steps` records.

______________________________________________________________________

Written from `internal/audit/` and
`internal/controller/api/middleware_audit.go`.
