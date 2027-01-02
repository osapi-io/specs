# The audit trail

osapi records each request to an authenticated endpoint. It records who made the
request, what the request asked for, what came back, and which job it made. It
also records each change that no request makes, such as a first start, and each
install and removal of a cluster. `audit:read` is an admin-only
[permission](permissions.md). Only `admin` and `auditor` have it. Thus these two
roles can see these records, and the other roles cannot.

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
`key.create`. A migration that an install runs writes `install.migrate`, with
its name as the target. From `osapi install` and `osapi cluster apply`, it has
the actor `local`. `POST /api/audit/local` takes the entries of
`osapi cluster apply`, with `cluster.apply` and `cluster.reset`. Through the
controller, the controller writes it from the answer of `install update`, with
the actor of the job. Which host keeps which entry is in
[The migrations of a release](install.md#the-migrations-of-a-release).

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

The `stale-machine` reconciler also frees the record of a name that no admitted
machine has
([A name is for one machine](agent-identity.md#a-name-is-for-one-machine)). Each
free writes `agent.name.free`, of the actor `reconciler` and the user
`reconciler:stale-machine`. Its target is the machine ID that the record gave,
and its summary is `name=<the name>`. A free that fails writes no entry, because
it changed nothing.

### An install and a removal

`osapi cluster apply` and `osapi cluster reset` run on the computer of a person,
not on a host of the cluster. At the start of a first apply, no controller runs.
Thus a run keeps its own entry, of the actor `local`. It keeps it in
`osapi-cluster.audit` in the directory of the cluster file, with the mode 0600.
That is the directory of
[the config of the CLI](reconcilers.md#the-config-of-the-cli), which `apply`
writes. Thus a user that is not root can write the file, also when the osapi
config file is in `/etc/osapi`:

| Action          | The run keeps it                                                                               | Summary                                                         |
| --------------- | ---------------------------------------------------------------------------------------------- | --------------------------------------------------------------- |
| `cluster.apply` | at the end of each run, with the code 200 or 500                                               | the machine, the version, the hosts, and the error of a failure |
| `cluster.reset` | before it removes a host, with the code 200, and again with 500 when the reset of a host fails | the machine, the version, the hosts, and the error of a failure |

The target is the URL of the cluster. The user is the user of the operating
system that ran the command, from `audit.LocalUser`. When the controller
answers, the run gives it each kept entry of its URL with
`POST /api/audit/local`. Then it removes the entry from the file. It does this
at the end of an apply, before a reset removes a host, and after the reset of a
host fails. The reset removes the agents before the host of the controller, so
the controller answers after the reset of an agent fails. An entry that the
controller does not take stays in the file, and the next run that reaches the
controller gives it
([ADR 0079](../../adr/0079-a-cluster-run-keeps-its-own-audit-entry.md)). A run
has the root span `cluster.apply` or `cluster.reset`, with a `cluster.ssh` span
for each command. The file has a `file.write` span for each write and a
`file.remove` span when it is removed. `POST /api/audit/local` has the span of
its request.

`POST /api/audit/local` writes the entry as the run gives it, with its ID. An ID
that the log has is not written again, so a second send of an entry writes
nothing. The method is admin-only, `audit:write`, and has no command. It takes
the actions `cluster.apply`, `cluster.reset` and `install.migrate`. The
middleware writes the entry of the request too, with the subject of the token,
such as `osapi-cluster-apply`. The two entries have one trace.

`osapi uninstall` writes `osapi.uninstall`, of the actor `local`, before it
stops a unit. It writes the entry with the config of the controller of the host,
as `osapi install` writes `natsauth.copy`. The target is the hostname, and the
summary has `purge`. When the removal fails, it writes a second
`osapi.uninstall` with the code 500 and the error. The entry goes before the
change, because a change that succeeds removes the log. On a host with no
controller, the entry is a warning in the log, because the host has no audit
log. `--purge` removes the store of NATS, and the audit log with it. Thus a sink
gets the entry of an uninstall only when it sends it before NATS stops.

## Each change declares its entry

Each part of osapi that changes state declares the entry that it writes, and a
check fails a part that declares none:

- A route: the middleware writes the entry of each request, but `/api/health`,
  `/metrics` and `/mcp`.
- A local command: `.Audits(actions...)` or `.NoAudit(reason)`
  ([The command DSL](commands.md)). `osapi dsl command validate` refuses a
  method that changes something and declares neither.
- A reconciler: `Audits(actions...)` names the actions that its reconciles
  write. `NoAudit(reason)` tells why it writes none, such as a heartbeat that
  only reports a state. Each reconciler declares one of the two.
  `osapi dsl reconciler validate` and `osapi extension validate` refuse a
  reconciler that declares neither, that declares both, or that names an empty
  action. A reconciler with `Allows` runs `Fix`, so it declares `Audits`. The
  kit `pkg/sdk/extension/reconciler` has the two options, so a reconciler of an
  extension declares its entries too. A reconciler can write through its deps,
  and a check of the calls of `Fix` does not see that write
  ([ADR 0060](../../adr/0060-a-reconciler-declares-its-audit-actions.md)).

`Fix` writes the action `<behavior>.<method>`, such as `install.update`. It
refuses an action that `Audits` of its reconciler does not name, as it refuses a
permission that `Allows` does not have. A reconciler that writes its entries
without `Fix`, such as `stale-machine` with `agent.delete`, names them in
`Audits` too. Thus `osapi dsl reconciler get` shows what each reconciler writes.

Three tests find a change with no entry:

- `TestEachWriteIsAudited` in `internal/controller` sends a request to each
  route of the API spec with a method that is not `GET` or `HEAD`. The request
  goes through the handlers of the controller and the audit middleware. It has
  an admin token and a body with a secret, and the store is in memory. Each
  request must give one entry, with the subject of the token, the method, the
  path and a result, and with no secret.
- `TestAuditsTested` in `internal/cli/commands/all` holds each action of
  `.Audits` of a command to a test in the package of its handler that expects
  the entry.
- `TestAuditsTested` in `internal/reconcilers/all` holds each action of `Audits`
  of a reconciler to a test of the repository that names it. The reconcilers
  name the work of a process on its own, such as the enrollment, the controller
  key and the join.

Thus `just test` fails on a new route with no entry. It also fails on a new
command or reconciler with no declaration, or with an action that no test
expects.

## A read is recorded and not summarised

osapi fills `request_summary` only for `POST`, `PUT`, `PATCH` and `DELETE`. A
`GET` makes an entry with no summary.

This is deliberate. The body of a read has nothing useful to keep. But there is
an effect to know. **osapi records who read the audit log. It does not record
what that person searched for.** The same is true for each other query. If you
need that information, the entry does not have it.

## Redaction is a denylist, and that is the thing to watch

The middleware does not read a body that is not JSON. Its summary is the content
type and the `Content-Length`, such as
`[application/octet-stream, 67108864 bytes]`. When the length is not known, it
is only the type. Thus a streamed upload goes to its handler unread, and the
entry has none of its content. `Summarize` parses a JSON body, and goes through
the maps and slices of the body recursively. If the lowercase name of a field is
on this list, it replaces the value with `[redacted]`:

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

## Sinks push the log out

A sink gets each entry from the controller, with no request. Its type sends the
entries to a receiver, such as the collector of a SIEM. osapi has three types.
An extension can add more
([A sink type is an extension part](#a-sink-type-is-an-extension-part)):

| Type      | Sends                                                                         |
| --------- | ----------------------------------------------------------------------------- |
| `webhook` | each batch as one JSON document, in a `POST` to an HTTPS URL, with its HMAC   |
| `syslog`  | each entry as one RFC 5424 message, over TCP or TLS                           |
| `otlp`    | each entry as one OTLP log record, over HTTP or gRPC, to an OTLP log receiver |

The sinks are in `controller.audit.sinks`. Each sink has a name, a type, where
it starts, an optional filter, and the config block of its type:

```yaml
controller:
  audit:
    sinks:
      - name: siem
        type: webhook
        start: new
        config:
          url: https://siem.example.com/osapi
          secret: secret://default/audit-webhook
      - name: logs
        type: syslog
        start: all
        actions: [agent., jointoken., PutNode]
        config:
          address: syslog.example.com:6514
          tls:
            enabled: true
            ca_file: /etc/osapi/syslog-ca.pem
      - name: otel
        type: otlp
        start: new
        config:
          url: https://otel.example.com:4318/v1/logs
          protocol: http
          headers:
            authorization: secret://default/otlp-token
    batch: 100 # the most entries in one delivery
    wait: 1s # the wait of one pull for a new entry
    timeout: 10s # the longest time of one delivery
    retry_min: 1s # the wait after the first failure
    retry_max: 5m # the longest wait after a failure
    behind: 1000 # the backlog that sets AuditSinkBehind
```

The values under the list are the defaults of the flags of
`osapi controller start` ([ADR 0048](../../adr/0048-defaults-in-flags.md)). A
sink is an item of a list, which has no flag. Thus `start` has no default, and a
person chooses it.

`osapi config validate` and `osapi cluster validate` check each sink:

- Its name is unique, and is lower case letters, digits and hyphens. The name
  also names the consumer and the reconciler of the sink.
- The audit stream, `nats.audit.stream`, is set.
- The type is a type of the build. The message names the types that there are.
- `start` is `new` or `all`.
- Each item of `actions` is a prefix of letters, digits, `.`, `_` and `-`, once.
- The config block has only the keys of the struct of the type. It passes the
  rules of each key and the check of the type.
- Each reference in the config block, `secret://<vault>/<key>`, names a vault of
  `controller.secrets.vaults`.

They also refuse a `wait`, `timeout` or `retry_min` of 0, and a `retry_max`
below `retry_min`. A retry with no wait sends to a failing sink with no pause.

A secret of a sink, such as the key of a webhook or a header of OTLP, is a
reference to a vault. The check refuses a value that is not a reference, so the
config file has no secret. The controller reads the value through the signer,
which holds the keys of the vaults ([The signer](signer.md)), for each batch.
Thus a new value takes effect at the next batch.

### Where a sink starts, and what it gets

`start: new` gives the entries that come after the controller makes the consumer
of the sink. `start: all` gives each entry that the audit stream still keeps,
from the oldest. The consumer keeps the start that it was made with. Thus a
change of `start` changes nothing for a sink that has a consumer. To start a
sink again, rename it: the controller deletes the old consumer and makes a new
one.

`actions` is a list of prefixes. A sink with a list gets only an entry whose
action starts with one of them. The action of an entry is its `action`, such as
`agent.admit`, or for a request through the API its `operation_id`, such as
`PutNodeHostname`. A sink with no list gets each entry. The controller acks an
entry that the filter leaves out with its batch, so the position of the sink
moves past it.

### The delivery

Each sink has a durable pull consumer of the audit stream, `sink-<name>`, with
the priority policy `pinned_client`. The consumer keeps the position of the
sink. Each controller pulls from it, and NATS gives the entries to one
controller at a time. When that controller sends no pull for three times
`timeout`, NATS gives them to a different controller, which continues from the
position. Thus an entry goes to a sink once, except after a failure
([ADR 0078](../../adr/0078-each-audit-sink-is-a-reconciler.md)).

At most one batch is on its way (`max_ack_pending` is `batch`). The controller
acks a batch only after the sink took it, and pulls the next batch only after
the ack. Thus a sink gets each entry at least once, in the order of the stream.
A delivery that fails stays with the controller. It is tried again after
`retry_min`, then after twice as long each time, up to `retry_max`. At each try,
and at least once in each `timeout` of the wait, the controller marks the batch
as in progress and pulls once. The mark keeps the batch with the controller, and
the pull keeps the pin, because NATS moves the pin only when no pull comes. The
entries of that pull come after the batch and join it, up to `batch` entries.

The ack wait of a batch is two times `timeout`. Thus when a controller stops,
NATS gives its batch again before it pins the next controller. That controller
sends the batch before the entries after it. At each start, the controller makes
or updates the consumer of each sink. It deletes the consumer of each sink that
the config no longer names.

The writer of the log does not change, and it never waits for a sink. A sink
that is down or slow only grows its backlog: the entries of the stream that its
consumer did not ack. The limits of the stream, `nats.audit.max_age` and
`nats.audit.max_bytes`, bound the backlog. An entry that the stream removes is
lost for each sink that did not get it.

### Each sink is a reconciler

Each sink is a reconciler of the controller, `audit-sink-<name>`, in the mode
`each` ([The loops of each process](reconcilers.md#the-loops-of-each-process)).
The runner of the sinks makes it from the sink when the controller starts. Each
10 seconds, it does these steps:

1. It reads the consumer of the sink. When the consumer is gone, it makes it
   again, with the entry `audit_sink.create`.
2. It starts the delivery of the sink in this controller, one time.
3. It reports the error of the last try of a delivery in this controller, or no
   error. The error names the entries and the count of tries.

Thus `osapi client reconciler get --name audit-sink-siem` shows each sink with
its last run, its last error and its retries. The Reconcilers page shows the
same, as for each other loop. A pause of the reconciler has no meaning, because
the delivery continues, so the reconciler has `NoPause()`. Only the controller
that holds the pin delivers, so only that controller reports an error of a
delivery.

### A sink that falls behind

The controller sets the condition `AuditSinkBehind` on its registration while a
sink has `behind` entries or more in its backlog. The reason names each such
sink, such as `siem has 1500 entries to send, over 1000`.

### What a sink type gets

Each entry is the entry that the stream keeps, with `seq`, its sequence in the
stream. A gap in `seq` is an entry that the stream removed before the sink got
it, or an entry that the filter left out. A receiver drops an entry that it got
again by its `id`.

A webhook posts each batch as one JSON document, oldest first:

```json
{
  "entries": [
    {
      "id": "0b6f4a54-3c1d-4b7e-9d8a-2f1e6c5b4a39",
      "timestamp": "2026-12-29T10:00:00Z",
      "user": "ops@example.com",
      "method": "POST",
      "path": "/api/node/hostname",
      "response_code": 200,
      "seq": 1287
    }
  ]
}
```

The header `X-Osapi-Signature` is `sha256=`, then the HMAC-SHA256 of the body
with the secret, in hex. An answer of 2xx takes the batch. Each other answer
fails the delivery. The webhook does not follow a redirect, because the body and
its signature would go to a different URL. Its config block has `url`, `secret`
and `tls`. The URL is `https://`, with no user.

A syslog sink sends each entry as one RFC 5424 message over TCP, or over TLS
with `tls.enabled`. Each message has its length before it (octet counting, RFC
6587). The facility is `log audit` (13) and the severity is `informational` (6).
The time is the time of the entry, and the host is the host of the controller.
The app is `osapi`, the message ID is `audit` and the message is the entry:

```text
<110>1 2026-12-29T10:00:00.000000Z controller-01 osapi - audit - {"id":"0b6f4a54-...","seq":1287}
```

Syslog has no answer. Thus a batch that the TCP connection takes is delivered.
Its config block has `address`, `host:port`, and `tls`.

An OTLP sink sends each batch as one `ExportLogsServiceRequest`. ELK, Loki,
Splunk and Datadog take it at their OTLP intake, or through an OpenTelemetry
Collector. Its config block has these keys:

| Key        | Is                                                                                          |
| ---------- | ------------------------------------------------------------------------------------------- |
| `url`      | the `https://` URL of the receiver: the path of the logs for `http`, and no path for `grpc` |
| `protocol` | `http`, protobuf in a `POST`, or `grpc`, the `Export` call of the logs service              |
| `headers`  | the headers of each request, each value a reference to a vault                              |
| `tls`      | the TLS of the connection, as of each TLS client of osapi                                   |

Each entry is one log record. The body is the entry as JSON, the time is the
time of the entry, and the severity is `INFO`. The attributes are
`osapi.audit.seq` and `osapi.audit.action`, the action of the filter. The
resource has `service.name` `osapi-controller` and `host.name`, the host of the
controller. An answer of 2xx, or a gRPC `OK`, takes the batch. A partial success
takes the batch too, because the receiver rejects the same records again on each
try.

### A sink type is an extension part

A sink type is a part of the [extension kit](extension-kit.md), as a behavior or
a reconciler is. `pkg/sdk/extension/sink` has it:

```go
var Sink = sink.Register(sink.Define(
	"acme.relay", "Posts each batch to the relay of Acme",
	check, // func(cfg Config) error, or nil
	open,  // func(cfg Config, env sink.Env) (sink.Sender, error)
))
```

`Config` is the struct of the config block of the type. Each field has a
`mapstructure` name, a `doc` tag and its `validate` rules. The check gives each
problem that the struct rules cannot give, joined with `errors.Join`. `open`
makes the sender of one sink, from its config block, and does not connect. Its
`Env` has the name of the sink, the host of the controller, and `Secret`, which
reads a reference for each batch. `Secret` reads only a reference that the
config block of the sink names, at any depth, and refuses each other reference.
Thus the type of an extension cannot read the other secrets of the controller.
The `Sender` has the destination of the sink, which the status shows, and
`Send(ctx, batch)`. `Send` returns an error when the receiver did not take the
batch, and the controller tries the batch again.

The name of a built-in type has no dot. The name of the type of an extension is
`<vendor>.<name>` ([A name with a dot](extension-kit.md#a-name-with-a-dot)).
`osapi extension create --kind sink` writes a module with a sink type and its
test. The registry and the internal DSL are in `internal/audit/sink`, and the
built-in types are in `internal/sinks/`.

### The sink DSL

The sink DSL has each part of [The parts that each DSL shares](dsls.md). Thus a
person or an agent learns a sink type from the binary, as for a reconciler:

- `osapi dsl sink list` shows each sink type of the build, built-in or of an
  extension, with what it does.
- `osapi dsl sink get --name <type>` shows each key of the config block of the
  type. A key has its name, its type, whether it is required, its default, its
  `validate` rules and its `doc` tag. The command reads the struct of the type,
  as the settings registry reads a key of the config.
- `osapi dsl sink spec get` prints each term of the DSL, from `sink.Spec` in
  `internal/audit/sink`. The terms are `Define`, the config struct, the check
  and `open`. They are also the `Env` with `Secret` and the references that it
  reads, the `Sender`, and `Send` with its error.
- `osapi dsl sink validate` checks each type with the rules of a definition,
  from `sink.Checks`. A rule refuses, for example, a field of the config struct
  with no `doc` tag.
- The dev skill `build-a-sink` tells when a receiver needs a sink type of its
  own. It sends an agent to `spec get` and `validate`.

The DSL has no `create`, because `osapi extension create --kind sink` writes a
sink type in a module. A sink type has no methods and serves no route, so the
DSL has no `method get` and no `openapi get`. The sink part of
`osapi extension spec get` points to `osapi dsl sink spec get`. Also,
`osapi extension get` of a sink type points to `osapi dsl sink get`.

A sink type of an extension sends the audit log off the controller. Thus
`osapi extension get` of the type gives the power `sends_audit_log`, with the
name of the type. The approval of its module shows the power to the admin
([The approval of an extension](extensions.md#the-approval-of-an-extension)).

### The status of each sink

`GET /api/audit/sinks` and `osapi client audit sink list` give each sink with
these fields. The audit page of the UI shows the same fields, and links the
reconciler of each sink to its page.

| Field          | Is                                                               |
| -------------- | ---------------------------------------------------------------- |
| `name`, `type` | the sink                                                         |
| `destination`  | where the sink sends, from its type, with no secret and no query |
| `reconciler`   | the reconciler of the sink, `audit-sink-<name>`                  |
| `position`     | the `seq` of the last entry that the sink took                   |
| `backlog`      | the entries that the sink did not take yet                       |
| `delivered_at` | the time of the last delivery that the sink took                 |
| `error`        | the error of the last delivery that failed                       |
| `error_at`     | the time of that error                                           |

The position and the backlog come from the consumer. The controller that
delivers writes the last three to `audit_sink.<name>` in the state bucket. Thus
each controller answers the same status. When the state bucket does not read,
the list fails, and a delivery writes no status, so the last delivery and the
last error stay. `audit:read` is the permission, as for each other read of the
log.

### The telemetry of a sink

Each try of a delivery is a root span, `audit.sink.deliver`, with these
attributes: `osapi.audit.sink`, `osapi.audit.sink.type`, `osapi.audit.entries`,
`osapi.audit.first_seq`, `osapi.audit.last_seq`, `osapi.audit.attempt` and
`osapi.audit.sink.result`, `delivered` or `failed`. A batch that the filter
leaves empty sends nothing and has no span.

The metrics of the controller have the labels `osapi_audit_sink` and
`osapi_audit_sink_type`:

| Metric                                             | Is                                                                |
| -------------------------------------------------- | ----------------------------------------------------------------- |
| `osapi_audit_sink_entries_total`                   | the entries that the sink took                                    |
| `osapi_audit_sink_bytes_total`                     | the bytes of those entries, as JSON                               |
| `osapi_audit_sink_batches_total`                   | the batches that the sink took                                    |
| `osapi_audit_sink_failures_total`                  | each try of a delivery that failed                                |
| `osapi_audit_sink_retries_total`                   | each try of a batch after its first try                           |
| `osapi_audit_sink_delivery_seconds`                | the time of each try, as a histogram                              |
| `osapi_audit_sink_backlog`                         | the entries that the sink did not take yet                        |
| `osapi_audit_sink_last_delivery_timestamp_seconds` | the time of the last delivery that the sink took, in Unix seconds |

The bytes are of the entries as the sink type gets them, so the count is the
same for each type. A span attribute and a metric label have no secret and no
content of an entry, and a test checks it.

### Audit and spans

A delivery writes no audit entry. It changes no state of osapi, and each entry
of a delivery would be a new entry for the sink to send. The make of the
consumer of a sink writes `audit_sink.create`, and its delete writes
`audit_sink.delete`. Each has the actor `system`, the user `controller` and the
name of the sink as its target. The summary has the type and the destination.
Each run of the reconciler of a sink is a span `reconciler.reconcile`. No span,
log, status or entry has a secret or the query of a URL, and a test checks it.

## The write outlives the request

Each write of an entry to the store uses `context.Background()`, not the context
of the request, with a limit of `controller.audit.store_timeout`, 5 seconds by
default. Without it, a client that disconnects during a request cancels its own
audit entry, and so does a request that times out. **A request that fails is the
one that you most need a record of.**

A write is a request with a method that is not `GET` or `HEAD`. A call of an MCP
tool is a request of the API through the same middleware, so a tool that changes
something is a write. The middleware writes the entry of a write itself, after
the handler, and waits for the store. Thus the client gets its answer after the
store took the entry.

When the store does not take the entry of a write in
`controller.audit.store_timeout`, the controller keeps the entry in memory. It
tries the entry again after each `controller.audit.store_timeout`, until the
store takes it. While an entry of a write waits, the controller refuses each
write. It answers 503 before the handler runs:
`the audit log is not available: the controller makes no change until it stores the entries that wait`.
Thus the controller makes no new change that has no entry. The handler of the
first write that failed made its change, so its client gets the answer of the
handler ([ADR 0059](../../adr/0059-a-write-waits-for-its-audit-entry.md)).

A write that the controller refuses changes nothing, and has no entry. The auth
of its route did not run, so the request has no subject.
`osapi_audit_refused_total` counts it. The entry of a read goes through a queue
of 1024 entries. One writer takes the entries from the queue and writes them to
the store. A write that fails is a warning in the log. When the queue is full, a
request waits 1 second for space. After that, osapi drops the entry and logs the
drop as an error. Thus a store that does not answer cannot stop the reads, and
the number of goroutines does not increase.

`Stop` of the API server writes the entries in the queue and the entries of
writes that wait, until its context ends. It logs each entry of a write that the
store did not take, with its ID, its user, its method and its path. A request
that ends while the server drains writes its own entry.

The controller sets the condition `AuditBehind` on its registration while an
entry of a write waits for the store. It also sets it while the last write to
the store failed. Its reason has the count of the entries that wait, and the
error. The Health page and `osapi client health` show it. The metrics of the
controller:

| Metric                      | Is                                                                      |
| --------------------------- | ----------------------------------------------------------------------- |
| `osapi_audit_writes_total`  | each write to the store, with `osapi_audit_result` `stored` or `failed` |
| `osapi_audit_write_seconds` | the time of each write to the store, as a histogram                     |
| `osapi_audit_dropped_total` | each entry that a full queue dropped                                    |
| `osapi_audit_refused_total` | each write that the controller refused with 503                         |
| `osapi_audit_waiting`       | the entries of writes that wait for the store                           |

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

[Observability](observability.md#conditions-are-a-yes-or-no-not-a-number) has
the conditions, `AuditBehind` and `AuditSinkBehind` among them.

[Reconcilers](reconcilers.md) has the reconciler DSL, with `Audits` and
`NoAudit`.

______________________________________________________________________

Written from `internal/audit/`, `internal/audit/sink/`, `internal/sinks/`,
`internal/controller/api/middleware_audit.go`, `internal/reconciler/` and
`internal/cli/commands/cluster/`.
