# Reconcilers

A reconciler is a loop that makes the observed state of osapi equal to a desired
state. It reads the two and finds each difference. It fixes a difference with
ordinary work: a write to a bucket, or a job that runs a behavior on an agent.
The pattern of osapi is the same as the pattern of the controllers of
Kubernetes. The controller is the operator of osapi, as
`kube-controller-manager` is of Kubernetes. osapi-io/osapi#1956 is the design.

The framework, the reconciler DSL, `osapi client reconciler`,
[the Reconcilers page](ui.md#the-reconcilers-page) of the UI and the reconcilers
are built. `osapi dsl reconciler list` prints each reconciler and its process.

## Why a framework

Each loop of osapi that keeps a state is a reconciler. A loop that is written by
hand has its own way to watch, to retry and to stop. It has these faults:

- When it stops with an error, nothing starts it again.
- It has no leader. It runs in each controller process, and two controllers do
  the same work two times.
- A person cannot see it. No command lists it or tells what it did last.

The framework gives each reconciler the same queue, retry, lock, status and
tests. A new reconciler then has only its own logic.

## A reconciler

A reconciler is a Go definition in `internal/reconcilers/<name>/`, which
`reconciler.Register` adds to the registry, as `behavior.Register` does for a
behavior. A second definition with a name that is registered stops the start,
with an error that names the two packages. A definition has these parts:

- **Name and kind.** The kind is the thing that it owns, such as `Cluster` or
  `MachineRevocation`.
- **Sources.** What starts a reconcile: a key pattern in a bucket, a subject, or
  an interval. Each event becomes a key in the queue, not the event itself.
- **Reconcile.** A function that gets one key. It reads the desired state and
  the observed state again, and fixes the difference. It returns done, a requeue
  after a time, or an error.
- **Mode.** `leader`: only the controller that holds the lease runs it. This is
  the default. `each`: each controller runs it, for a cache that each process
  keeps in memory.
- **Process.** Where it runs: `controller`, `agent` or `nats`. The default is
  `controller`. [The loops of each process](#the-loops-of-each-process) tells
  what is different in an agent and in the NATS server.
- **Workers.** The number of keys that it reconciles at the same time. A
  definition with no `Workers` gets the key `reconcilers.workers` of its
  process, 1 by default.
- **Audits or NoAudit.** `Audits` names the actions that its reconciles write to
  the audit log, such as `install.update`. `NoAudit` tells why it writes none,
  such as a heartbeat that only reports a state. Each definition has one of the
  two
  ([Each change declares its entry](audit.md#each-change-declares-its-entry)).

Reconcile is level-triggered, as in Kubernetes. It does not act on the content
of an event. It reads the current state each time. Thus a lost event, a second
event or a restart does not give a wrong result. The next reconcile of the key
fixes it.

A fix that changes a host is a job. Reconcile calls `reconciler.Fix` with a
behavior, a method, a target and an input. `dispatch.Run` alone is not
sufficient. The API adds the permission check, the input validation and the
audit entry in its route and its middleware, not in `Run`. Thus `Fix` does these
three steps itself:

- It validates the input with the `validate` tags of the behavior, with the
  target of the fix. Thus a rule with a
  [lookup](behaviors.md#a-check-of-a-request-is-a-rule-of-its-field), such as
  `free_hostname`, reads the hosts of that target. When a rule cannot read what
  it needs, the key runs again with the backoff.
- It checks the permission of the reconciler. Each reconciler has its own
  service principal, `reconciler:<name>`, with only the permissions that its
  definition declares. It also refuses a method whose action,
  `<behavior>.<method>`, the `Audits` of the definition does not name. A refusal
  ends the key, with the error in its status.
- It writes an audit entry with that principal, the target and the result, as
  the middleware does for a person.

`Fix` sorts the errors of `Run`. `ErrInvalid`, `ErrNotFound` and `ErrNotManaged`
end the key, with the error in its status. The key runs again when its desired
state changes. `endpoint.Internal`, `job.ErrStoreFull` and a timeout requeue the
key with the backoff. A `pending` result is a change that the agent confirms
later. The key requeues until the pending confirm finishes, and is done only
then.

A job waits for the answer of the agent, up to the job timeout. Thus a slow
agent holds one worker of the reconciler. A reconciler with many keys, such as
Cluster, declares more workers.

## The framework

The framework is the package `internal/reconciler`. Each reconciler is written
on `pkg/sdk/extension/reconciler`, the reconciler package of the
[extension kit](extension-kit.md), as the reconciler of an extension is. This
section tells how the framework runs in the controller.

- **The queue.** One queue for each reconciler, with each key one time. A key
  that is in the queue or that runs does not go in again. Thus a burst of events
  for one key is one reconcile.

- **Retry.** An error requeues the key with a backoff, from 1 second to 5
  minutes. A requeue after a time requeues it at that time. A resync puts each
  key in the queue again at an interval. A definition declares it with `Resync`,
  or gets the key `reconcilers.resync` of its process, 10 minutes by default.
  Thus a missed event does not stay missed. `Resync` is zero, for no resync, or
  one minute or more. The key is one minute or more, and the config check
  refuses a shorter value with the rule `min_duration=1m`.

- **The lease.** A reconciler in `leader` mode runs only in the controller that
  holds its lease. The lease is a key with the ID of the holder and a count. The
  holder adds one to the count each 5 seconds, with `KVUpdate` at the revision
  that it read. Another controller watches the key. When the value does not
  change for 15 seconds of its own monotonic clock, it takes the lease with
  `KVUpdate` at that revision. This is the method of a Kubernetes `Lease`. It
  needs no TTL on the key, and it does not compare the clocks of two hosts. A
  holder that cannot renew stops its reconciles at once.

- **A key that is gone.** The result of a key ends with the key. After a
  reconcile ends with no error, the manager reads the key in each watched
  bucket. When it is in none, the manager forgets the key and removes its
  result, so the resync does not run it again. The rule is the same for a key
  with a delete marker and for a key whose TTL ended, which leaves no marker. A
  read that fails keeps the key. A tick and a key that the map of a source gave
  are not keys of a bucket, so they keep their results. A person can run a key
  that no bucket can hold, such as a key with a space. Each run of it fails, so
  it ends with no result, and the backoff and the next start do not run it
  again.

  The handler still runs for the key, and it can answer a gone key with a
  requeue. The next reconcile of that key writes no result while the key is gone
  (osapi-io/osapi#2227).

  A key can also go while no controller runs the reconciler. Thus the start of a
  reconciler also runs the key of each stored result. The audit entry and the
  span of a change stay after its result. The term `Watch` of
  `osapi dsl reconciler spec get` tells the rule.

- **Two holders.** A holder that stalls for more than 15 seconds can run for a
  short time beside the next holder. Thus each fix must be safe to run two
  times. A behavior is: its check finds that the change is done, and makes no
  change.

- **The span.** Each reconcile is a root span, `reconciler.reconcile`, with the
  attributes `osapi.reconciler.name`, `osapi.reconciler.process` and
  `osapi.reconciler.key`. A watch, a timer or a resync starts a reconcile, not a
  request, so no span is its parent. The span ends with the error of the
  reconcile. It also tells what the run did. `osapi.reconciler.outcome` is
  `done`, `requeue`, `error` or `ended`. `osapi.reconciler.revision` is the
  revision of the desired state that the handler read, and
  `osapi.reconciler.retries` is the count of retries. A run that the lease or a
  stop cut short has no outcome, because it writes no result. The spans of its
  reads, its writes and its jobs are its children. Each control method of the
  manager has its own span under the span of the request: `reconciler.list`,
  `reconciler.get`, `reconciler.timeline`, `reconciler.pause` and
  `reconciler.run`. `reconciler.list` has `osapi.reconciler.count`, and the
  others have `osapi.reconciler.name`. The manager has `reconciler.results` too,
  which has `osapi.reconciler.results`, the count of the results that it
  returns. `pause` adds `osapi.reconciler.paused`, and `run` adds
  `osapi.reconciler.key`. A resume is a `reconciler.pause` span with
  `osapi.reconciler.paused` false. Each span ends with the error of its method.

- **Status.** After each reconcile, the framework writes the result of the key:
  the time, done or the error, and the count of retries. The result also has the
  `note` that a handler can set in its `Result`, such as `pending removal`. The
  handler can also set `revision`, the revision of the desired state that it
  read. Only the Cluster reconciler sets it, to that of the spec. The framework
  also writes the status of the reconciler: the leader, the queue length, the
  keys, `ready` and the last error. `ready` is the count of the keys whose last
  outcome is `done`, so it is never more than `keys`. A key that waits in a
  `requeue` is not ready. A tick is not a key, so a loop that only ticks has
  `keys` and `ready` 0. A runner also writes its status at each renew of a
  lease, every 5 seconds.

  `ready` and `keys` are the desired and the current count of a reconciler, as
  the UI shows them: `6/6`. The runner counts `ready` from the results that it
  writes, so the list reads no result. `osapi client reconciler list` prints the
  column `READY`. A test of the manager checks `ready` after a done key, an
  error key and a requeue. The field adds no read and no write, so its audit
  entry and its spans are those of the list.

  A reconciler has an error while the last outcome of one of its keys is `error`
  or `ended`. The last error is that of the first such key, by name, so a key
  that is done does not hide it. A pending fix is a `requeue` and not an error.

  The status of each reconciler, in `reconciler list` and `reconciler get`, has
  two more fields. `status` is `paused` when a person paused the reconciler,
  else `error` when its last error is set, else `healthy`
  (`types.ReconcilerState` of the SDK). `runs_on` says where the reconciler
  runs, in words. `reconciler list` also answers `status_counts`, the count of
  the reconcilers of each status.

  A reconciler in mode `leader` runs in the controller that holds its lease.
  `runs_on` is then `the controller that holds the lease: controller-01`. It
  ends with `none` when no controller holds the lease. A reconciler in mode
  `each` runs in each controller, each agent or each NATS server. `runs_on` then
  names the first three hosts and counts the others, such as
  `each agent: web-01, web-02, web-03 and 2 more`. It is `each agent: none yet`
  before a host reports the reconciler.

  The CLI prints these fields. The UI prints them too, and the chips of its list
  count `status_counts` ([The Reconcilers page](ui.md#the-reconcilers-page)).

  A result in `reconciler get` and in the timeline of a reconciler has
  `key_name`. It is the key with the hostname in place of the machine ID at its
  end, such as `agents.web-01`. The field is absent when the end of the key is
  not a machine ID that osapi knows. The controller reads the names from the
  admission records and from the registry. The name that an agent reports wins.

- **Status in mode `each`.** Each controller writes its own status and results,
  under its host: `status.<name>.<host>` and `result.<name>.<host>.<key>`. Each
  one names the controller. `reconciler list` merges the status of each
  controller. It gives the sum of the queues, the most keys, the smallest
  `ready`, the last run and the first error, with its host. Thus `ready` equals
  `keys` only when each controller is done with each key. `reconciler get` shows
  each controller, and the result of each key in each controller.

  A status that the NATS server stored more than 15 seconds before the newest
  one is of a controller that stopped. The two commands leave it out. The
  commands use the times of the server, so they do not compare the clocks of two
  hosts.

- **The bucket.** The leases, the status, the results and the timeline go in a
  new bucket, `reconcile`, that only the controller role can write. They do not
  go in the state bucket, because each agent can write that bucket. An agent
  that can write a lease can stop each reconciler.

- **Stop.** A process that stops calls `Manager.Stop`, which waits up to 5
  seconds for the reconciles that run
  ([A heartbeat does not wait](#a-heartbeat-does-not-wait)).

The reconcilers talk only through NATS and the buckets. Thus they can move to an
`osapi operator` process later, with no change to a reconciler.

### The timeline of a reconciler

The result of a key replaces the last one, so a page of a reconciler could not
show when a key started to fail. Thus each reconciler of the controller also
keeps its last 200 results, of each key, in the `reconcile` bucket.

The timeline is a ring of slots. The key is `timeline.<name>.<slot>`, with a
slot of three digits, `000` to `199`. In mode `each` the key has the host before
the slot, so each controller keeps its own 200. The runner writes each result in
the next slot, over the oldest result when the ring is full. Thus the timeline
does not grow, and a write over a slot leaves no delete marker. A key that no
bucket can hold has no result, so it has no slot. A write that fails is logged,
and the reconcile goes on.

A new holder of the lease reads the slots when it starts, and writes after the
newest stored result. It does not write over a recent result. A read that fails
starts at the first slot. A loop of an agent or of NATS keeps no timeline in the
bucket. Its timeline is its last result on each host that reports it.

`GET /api/reconciler/{name}/timeline` and
`osapi client reconciler timeline list --name <name>` read it, newest first. The
method has the permission of the group, `reconciler:read`. It is a
[cursor list](api.md#a-list-is-items-and-total_items),
`.Pages("after", "next")`. `next` is the time of the last result of the page, in
unix nanoseconds. A page does not end between two results with the same time.
The inputs are in the query:

| Input     | Validator                                   | Default      |
| --------- | ------------------------------------------- | ------------ |
| `key`     | `omitempty,max=1024`                        | each key     |
| `outcome` | `omitempty,enum`, `types.ReconcilerOutcome` | each outcome |
| `limit`   | `min=1,max=500`                             | 100          |
| `after`   | `omitempty,max=19`, digits only             | the newest   |

Each item is the result of one reconcile, as `reconciler get` shows it. It has
the key, the host, the outcome, the note, the revision, the error, the retries
and the time. A name that no reconciler has is a 404. The command ends in a
verb, as `agent facts list` does, so `TestCommandShape` accepts it.

The request is a `GET`, so its audit entry is the entry of each read. The read
starts a `reconciler.timeline` span under the span of the request. The timeline
adds no write that a person makes. The pause, the resume and the run of a person
stay in the audit log
([The audit and the spans of the loops](#the-audit-and-the-spans-of-the-loops)).

## The reconciler DSL

A reconciler is another DSL, with each part of
[The parts that each DSL shares](dsls.md). Thus a person or an agent learns it
from the binary, as for a behavior:

- `osapi dsl reconciler list` shows each reconciler, its kind and its sources.
- `osapi dsl reconciler get --name <name>` prints one reconciler: its kind, its
  sources, its leader setting and its resync.
- `osapi dsl reconciler spec get` prints each term of the DSL, from `guide.Spec`
  in `internal/reconciler/spec.go`.
- `osapi dsl reconciler validate` checks each rule, from `guide.Checks`. A rule
  refuses, for example, a reconciler with no source, or a fix that is not a
  behavior.
- `osapi dsl reconciler create --name <name>` writes the scaffold: the
  definition, a test with the fake controller, and the registration.
- The dev skill `build-a-reconciler` tells which process, source and mode a loop
  gets, and how a [request handler](#the-request-handlers) keeps its
  subscription. It sends an agent to `spec get` and `validate`.

A person manages the reconcilers that run with `osapi client reconciler`:

- `list` and `get --name <name>` show the status of each reconciler: its leader,
  its queue, its last error, and the result of each key.
- `pause --name <name>` and `resume --name <name>` stop and start one reconciler
  in each controller. A paused reconciler keeps its queue. Use it to fix a host
  by hand while the reconciler does not change it back.
- `run --name <name> [--key <key>]` puts one key, or each key, in the queue now.
  It does not wait for the resync.

Each command has a permission, as the other commands of `osapi client` have.
[The Reconcilers page](ui.md#the-reconcilers-page) of the UI shows the same
status and has the same three actions (osapi-io/osapi#2109).

## Cluster, the first new reconciler

Cluster owns the hosts of an osapi install, and what each host runs. Its desired
state is the spec that `osapi cluster apply` puts in a bucket of the controller
(osapi-io/osapi#1956). The spec names each host, its roles (`nats`, `controller`
and `agent`), its labels, the version of osapi, and the behaviors of its enabled
list. [osapi cluster apply](#osapi-cluster-apply) shows the file.

Cluster works only through an agent. A host with no agent has no path for a job,
and no key for a sealed secret. Thus a new host gets its first agent from
outside the controller. A person runs `sudo osapi install --agent` with the
agent join, or `osapi cluster apply` runs it over SSH.

After that, the reconcile of a host reads what its agent reports. It fixes each
role that is missing and each version that is not the version of the spec. It
runs the `install` behavior on the agent of the host, as a job
([Through the controller](install.md#through-the-controller)). NATS and the
controller stay on the hosts that the first `apply` gave them
([NATS and the controller on two hosts](#nats-and-the-controller-on-two-hosts)).

An upgrade of the agent restarts the agent that runs the job, so the result of
the job can be lost. The reconcile does not depend on that result. The next
reconcile of the host reads the version that the new agent reports, and finds
the difference fixed or not.

`osapi install` is the Cluster reconciler too. On the first host no controller
runs. Thus `sudo osapi install` runs the reconcile of its own host one time, in
its own process, with the desired state from its flags. Then the controller
adopts the host, and reconciles it as each other host. This is how
[Install osapi on a host](install.md) will change. Kubernetes has the same
split: `kubeadm init` makes the first control plane, and the controllers manage
it after that.

### The Cluster spec

The Cluster spec is the desired state of each host. `osapi cluster apply` makes
it from the cluster file, with no `ssh` block. A person can also write it with
`osapi client cluster update`.

```yaml
url: https://ops.example.com
version: v0.3.0
binaries:
  - platform: linux/arm64
    object: osapi-v0.3.0-linux-arm64
    sha256: 9f2c4e7a1b8d3f6e0c5a9b2d7e4f1a8c3b6d9e2f5a8c1b4d7e0f3a6b9c2d5e8f
hosts:
  - address: 192.0.2.10
    machine_id: eccbc87e4b5ce2fe28308fd9f2a7baf3
    roles: [nats, controller, agent]
  - address: 192.0.2.11
    machine_id: d530664edc1c431eb5ef1e9dfd6617a5
    roles: [agent]
    labels: { group: web }
    enabled: [package, service]
    config:
      agent:
        agent.max_jobs: 16
  - address: 192.0.2.12
    machine_id: 6e0bd0b1c7a04d0e9b7f3c2a5d8e1f46
    roles: [agent]
    remove: true
config:
  agent:
    agent.max_jobs: 8
    agent.facts.disabled: [docker]
  controller:
    controller.api.job_timeout: 5m
rollout:
  max_failures: 0
  batches:
    - gates: [{ kind: approval }]
      hosts: [d530664edc1c431eb5ef1e9dfd6617a5]
```

- `url` is where a person reaches the controller.
- `version` is the version of osapi on each host. It is the version that the
  binary of `osapi cluster apply` reports, and that each agent reports. A
  release has its `v`, such as `v0.3.0`. A build of a branch has a Go
  pseudo-version, such as `v0.3.1-0.20261212000000-0123456789ab`.
- `binaries` names the binary of each platform in the object store, with its
  SHA-256. A platform with no entry gets no upgrade.
- Each host has its address, its machine ID, its roles, its labels and its
  enabled list. The machine ID connects the host to its agent.
- `remove` takes a host out of the cluster
  ([A host that leaves the cluster](#a-host-that-leaves-the-cluster)).
- `config` has the keys of each component that apply at a start, each with the
  type of its key, a list or a map too. The `config` of a host replaces the same
  keys of the cluster for that host
  ([ADR 0049](../../adr/0049-cluster-file-takes-each-key.md)).
  [The config from the cluster](configuration.md#the-config-from-the-cluster)
  tells how a file gets them.
- `rollout` is the plan of a staged rollout: the gates and the machine IDs of
  each batch, and the failures that it allows ([The rollout](#the-rollout)). A
  spec with no `rollout` changes each host at the same time.

The types are in `internal/clusterspec`, with the check of each rule, the store
of the spec and the store of the record of its rollout.

### The route

The Cluster kind is an endpoint group, `cluster`, in
`internal/controller/endpoints/cluster/`:

| Route                 | Permission      | Gives                                                         |
| --------------------- | --------------- | ------------------------------------------------------------- |
| `GET /api/cluster`    | `cluster:read`  | the spec and its revision, or revision 0 and no spec for none |
| `PUT /api/cluster`    | `cluster:write` | the new revision; admin only, as `install`                    |
| `DELETE /api/cluster` | `cluster:write` | nothing; admin only                                           |

The commands are `osapi client cluster get`, `update` and `delete`. The SDK has
them as `client.Cluster.Get`, `Update` and `Delete`. The group also has the
routes of the rollout ([Gates and resume](#gates-and-resume)).

A `PUT` is a form with two fields: the spec as a file of YAML or JSON, and the
revision that the writer read. The revision is 0 when there is no spec. Thus
`osapi client cluster update --file cluster.yaml --revision 3` takes the file
that a person writes. The flags of a command cannot carry a nested object. A
different revision is 409, so two writers do not lose a change in silence. NATS
reports a stale revision as code 10071, or as 10164 on a replicated bucket. The
route answers 409 for each. The answer is the new revision.

A `DELETE` takes the revision that the caller read, 1 or more. A different
revision, or no spec, is 409. It removes nothing from a host: each host keeps
osapi and its config, and the reconciler no longer changes it. The result of
each host goes at the next resync. The next write names revision 0. To take
osapi off a host, use [`remove`](#a-host-that-leaves-the-cluster).

The route reads the file, and answers 400 with each rule that the spec breaks:

- The file has no field that the spec does not have.
- `url` is a URL.
- `version` has 1 to 128 characters.
- Each platform of `binaries` is `linux/amd64` or `linux/arm64`, one time. Each
  entry has an object name and a SHA-256 of 64 hex digits.
- Each host has a unique address, and a unique machine ID of 32 hex digits.
- Each host has the role `agent`, because the reconciler works only through an
  agent. The roles are `nats`, `controller` and `agent`.
- One host has `nats` and one host has `controller`, the same host or two hosts.
- A host with `remove` has only the role `agent`. The controller and NATS do the
  removal, so their hosts cannot go.
- The host with `nats` is the host on which NATS runs, and the host with
  `controller` is the host of the controller that answers. Neither role moves.
  NATS holds the state of osapi, the spec included, and a new NATS server has
  none of it. The rule is `cluster_servers` on the field `hosts`
  ([A check of a request is a rule of its field](behaviors.md#a-check-of-a-request-is-a-rule-of-its-field)).
  It compares the machine IDs. That of NATS is `machine_id`, a new field in the
  registration of the NATS server. After a person restored the store of NATS on
  a new machine, the spec has the machine ID of that machine, and the rule
  passes. `osapi cluster apply` reads that ID over SSH. A person who uses
  `osapi client cluster update` writes it. With the two roles on two hosts, the
  rule also refuses a new address of the host with `nats`. The handler reads the
  registry before the rule, in the span `validate.cluster_servers`. While the
  registry has no NATS server, the handler answers 503.
- Each host has at most 5 labels, as an agent has.
- Each machine ID of a batch of `rollout` is a host of the spec with only the
  role `agent` and no `remove`. It is in one batch only. A batch has at most 4
  gates, each kind one time. `max_failures` is 0 to 1000.
- Each name of `enabled` is a behavior that a host can enable with
  `osapi agent privileged enable`.
- Each key of `config` is a key that the config file of its component can have,
  in the cluster and in a host. This includes `crypto.suite`, `debug` and the
  keys of `behaviors` for the agent
  ([ADR 0049](../../adr/0049-cluster-file-takes-each-key.md)).
- The value of a key has the type of the key, and obeys the `validate` tag of
  the key. `osapi config validate` uses the same rules.
- For each component of each host that stays, the route builds the config. It
  starts from the defaults, then `config` of the cluster, then `config` of the
  host. Then it runs `config.Validate`. Thus a rule that compares two keys, such
  as `controller.api.tls.cert_file` with `controller.api.tls.key_file`, fails
  before a host gets the file. The rule `file` is of the file on the host, so
  only the install on the host checks it. `clusterspec.HostProblems` is the
  check of the route, of `osapi cluster validate` and of `osapi cluster apply`.
- The `config` of a host has only the components that the host runs. Config of
  NATS on a host with only the role `agent` has no effect, so the check refuses
  it with the rule `spec`.
- A key with a secret holds only a reference, `secret://<vault>/<key>`. Only
  `controller.client.security.bearer_token` takes one, because a component
  resolves a reference only there. The route refuses each other key with a
  secret.
- `config` has no key whose new value cuts a host from the cluster, because no
  later job could correct that host. The `config` of a host has the same rule.
  `hostKeys` of `internal/clusterspec` has the one list, and the refusal gives
  the reason of the key. The install keeps the value in the file of the host.
  The keys are:
  - the NATS connection of a component, which the join wrote: `agent.nats`,
    `controller.nats`, `nats.server.auth`, and the key files and `scoped` of
    `controller.join` (osapi-io/osapi#1524)
  - `agent.hostname`, the name of one host
  - where a component has its keys and its store: each `key_dir`,
    `nats.server.store_dir` and `nats.server.jetstream.key_file`
  - where a host reaches NATS and the controller: the host, the port, the URL
    and the TLS of `nats.server`, and `controller.api.port`
  - the names, the storage and the replicas of the streams and the buckets

The route checks a reference as a reference. The start of the component resolves
it, and checks the value against the rule of its key, as it does today.

### The bucket

The spec is the key `spec` of a new bucket, `cluster`. The config key
`nats.cluster.bucket` names it. With no bucket, the route answers 503, and the
controller does not run the Cluster reconciler. Only the controller role can
write it, and the agent role cannot read it. The bucket keeps 10 revisions of
the spec, so a person can read the spec before a change. The controller makes it
at its start, as it makes `reconcile`. Its replicas default to `nats.replicas`,
as for each bucket of osapi.

### A reconcile of a host

The Cluster reconciler is in `internal/reconcilers/cluster/`. Its fix is
`install update` through the controller (osapi-io/osapi#2264). Its definition
has these parts:

- **Name and kind.** `cluster`, of the kind `Cluster`.
- **Key.** The bare machine ID of a host of the spec. Each source maps its key
  to that form.
- **Sources.** A change of the key `spec` puts the machine ID of each host in
  the queue. An admission, the key `accepted.<machine-id>` of the enrollment
  bucket, puts its machine ID in the queue. The key `rollout` is the record of
  the rollout. A change of it puts in the queue the hosts whose turn it can be
  ([A reconcile of a host of the plan](#a-reconcile-of-a-host-of-the-plan)). A
  resync runs each key each hour. The registry is not a source: an agent writes
  it at each heartbeat, each 10 seconds.
- **Mode and workers.** `leader`, with 4 workers. A job holds a worker up to the
  job timeout.
- **Permissions.** The principal `reconciler:cluster` has `install:write`, and
  nothing else. The delete of an admission record is a call in the controller,
  as the `stale-machine` reconciler makes it.

The framework gets three additions for this reconciler:

- `reconciler.WatchKeys(bucket, pattern, keys)` is a watch that maps a changed
  key, with its value, to the keys that it puts in the queue. The key `spec`
  maps to the machine ID of each host of the spec, and `accepted.<id>` maps to
  `<id>`. A delete maps with no value.
- `reconciler.Buckets()` gets `cluster`, so `Validate` takes a watch of it.
  `osapi dsl reconciler list` and `get` show a mapped watch as mapped.
- A key of a source that names no mapping is the changed key. A key that a map
  gave is not a key of a bucket. Thus the framework never forgets it, and the
  handler decides. A handler returns `Result{Forget: true}` for such a key when
  the desired state no longer names it.

A reconcile of a key does these steps:

1. It reads the spec. With no spec, or a machine ID that is not in the spec, the
   key goes. The handler returns `Result{Forget: true}`, and the framework
   removes the key and its result. The reconcile removes nothing from the host.
   A host with `remove` takes the steps of
   [A host that leaves the cluster](#a-host-that-leaves-the-cluster) in place of
   the next steps.
2. It finds the admitted agent with that machine ID in the registry. A host with
   no admitted agent requeues after one minute, because `osapi cluster apply`
   installs it. A host of a plan takes the steps of
   [A reconcile of a host of the plan](#a-reconcile-of-a-host-of-the-plan) in
   place of this step and the next.
3. It calls `reconciler.Fix` with `install update` on the agent of the host. The
   input has the roles, the binary path `/usr/local/bin/osapi`, the URL for the
   controller, and the enabled list. It has no labels
   ([The labels in the signed config](#the-labels-in-the-signed-config)). The
   reconciler adds `install` to that list, because a list without it refuses the
   next reconcile. The input also has the binary of the agent's platform, as its
   object and its SHA-256, and `allow_unsigned` of the spec. A host with only
   one of `nats` and `controller` gets
   [no binary](#nats-and-the-controller-on-two-hosts). The input also has
   `managed`, and the keys of the config of each component of the host
   ([The config from the cluster](configuration.md#the-config-from-the-cluster)).
4. It ends the key as `Fix` sorts the result. `osapi cluster apply` enables
   `install` on each host, and each reconcile keeps it in the enabled list. A
   host where `install` is not enabled, such as after a person disabled it,
   refuses the job. Its result has the refusal.

An update that replaces the binary of the agent quiets the host first. Such an
update has a binary that the agent does not report. The agent also reports
`running_jobs`, the count of the jobs that it runs. The reconcile then does
these steps:

1. It cordons the host: it writes the drain flag of the agent with the value
   `upgrade`, with the audit entry `cluster.cordon`. A cordon keeps the
   consumers of the agent, so the stream keeps two consumers for each agent
   ([ADR 0052](../../adr/0052-shared-any-consumer.md)). The agent skips each job
   that an API token made, with the error
   `the host is cordoned for its upgrade`. It gives back each job of `_any`, so
   that a different agent runs it. It runs each job of the system, which no
   token made, such as the `install update`.
2. It reads the agent in the registry each second, until the agent is
   `Cordoned`: the jobs that ran before the cordon ended. It waits up to
   `controller.cluster.quiet_timeout`, 5 minutes by default. A wait that ends
   first is not an error. The stop of the old agent waits for the jobs that
   still run ([The binary of an upgrade](install.md#the-binary-of-an-upgrade)).
3. It runs `install update`. The agent takes it in its cordon.
4. It waits for the new process of the agent, as for each update that restarts
   the agent. The wait goes on while the old process reports a job that runs.
5. It deletes the flag, with the audit entry `cluster.uncordon`, and reads the
   registry each second, up to one minute, until the new agent is `Ready`.

The install of the new build runs the pending migrations of the host
([ADR 0068](../../adr/0068-install-runs-the-migrations-of-a-release.md)). The
reconcile writes no audit entry of a migration. The job client writes each entry
from the answer of the install update
([The migrations of a release](install.md#the-migrations-of-a-release)).

A failed update deletes the flag too. A host that a person drained before the
upgrade keeps the drain. `Cordon` writes the flag only when the host has none,
and reads a flag `upgrade` that is there as its own cordon. `Uncordon` deletes
only the value `upgrade`, and the entry `cluster.uncordon` is written only when
it deletes one. A stop of the controller, a lost lease or a failed `Uncordon`
can leave the flag after the binary changed. When an update does not replace the
binary, and the agent is `Draining` or `Cordoned`, the reconcile first takes
back such a flag. This occurs at the resync of the host, or at the resume of a
failed host. An agent of an earlier build does not report `running_jobs`, and
reads each value of the flag as a drain, which stops its consumers. Thus the
reconciler does not cordon it, and its update runs as before.

An update that restarts the agent of the host has `osapi-agent` in `restarted`
of its result. The agent restarts some seconds after the answer of its job, and
until then the registry has the old process, `Ready`. Thus the reconcile then
reads the agent in the registry each second. It waits up to one minute after the
last read in which the old process reports a job that runs. The stop of the old
process waits for its jobs, up to `agent.shutdown_timeout`, and its heartbeat
goes on until then. The wait stops when the start time of the agent is not the
one from before the update. Only then is the host done, so a person who waits
for the reconciler gets the `Ready` of the new process. A new process that does
not come in a minute is an error of the key:
`the agent did not start again in 1m0s`.

Each reconcile runs `install update`. The input has the binary also when the
agent reports the version of the spec. A job of an earlier spec can still run on
the host, and put its binary there. The behavior compares the host with the
input, and changes only what differs. It gets the object only when the binary of
the host has a different SHA-256
([The binary of an upgrade](install.md#the-binary-of-an-upgrade)). The
reconciler keeps no copy of the observed state, and the next resync fixes a
change by hand. A run that changes nothing is a job with `changed` false. The
platform of an agent comes from the architecture that it reports: `x86_64` or
`amd64` is `linux/amd64`, and `aarch64` or `arm64` is `linux/arm64`.

The spec can be older than the controller. `osapi cluster apply` installs the
host of the controller first, and writes the spec of the new build at its end.
In between, the new controller has the spec of the earlier build. Thus the
reconciler compares the spec with the binary of the controller. When that binary
came after the spec, and the spec does not name its SHA-256, the input has no
binary. The result then has the note
`no upgrade: the controller is newer than the spec`. A new spec that upgrades
the hosts with no `apply` comes after the binary, so it still upgrades them.

`osapi client reconciler get --name cluster` shows the result of each host.
`osapi client cluster rollout get` shows the state of each host of a rollout,
and [`osapi cluster status`](#osapi-cluster-status) shows both.

### A host that leaves the cluster

A host leaves the cluster only with `remove: true` on its line:

```yaml
hosts:
  - { address: 192.0.2.12, roles: [agent], remove: true }
```

A line that goes, with no `remove`, changes nothing on the host. The controller
cannot know if the person wants the removal, or if the file is wrong. An
uninstall also removes the agent, which is the only path to the host without
SSH. Thus an error in the file cannot remove a host.

The reconcile of a host with `remove` does these steps:

1. It reads the admission record of the machine ID. With no admitted record, the
   key is done, with the note `removed`. A person can then delete the line.
2. It finds the agent in the registry. When the agent is not there, the key runs
   again after one minute, with the note `pending removal`. Thus a host that
   does not answer waits for its removal until it answers.
3. It calls `reconciler.Fix` with `install delete` on the agent. The input has
   each component and `purge`, as `osapi uninstall --purge` has. Thus the
   configs and the state of osapi go too.
4. When the job is done, it deletes the admission record. The host has no access
   from that time, because the delete also revokes the NATS user of the agent
   ([Revocation](agent-join.md#revocation)). The key is done, with the note
   `removed`.

The broker cannot remove its own units while it runs the step, because the stop
of its service stops the step
([Through the controller](install.md#through-the-controller)). Thus the
uninstall starts after the answer of the job, and the admission record goes
before the uninstall ends. An uninstall that then fails leaves files on a host
with no access. `sudo osapi uninstall --purge` on that host removes them.

A host stays at `pending removal` when it never answers again, or when the
answer of its job is lost. It also stays there when the delete of its admission
record fails after the job. `osapi client admission delete` then removes its
access, and the next reconcile shows `removed`. With
`controller.pki.delete_after` set, the `stale-machine` reconciler does the same.

To add the host again, a person deletes `remove: true` from the line, and
`machine_id` too when the line has it. The next `osapi cluster apply` installs
it over SSH, as a new host. Before that install, `apply` writes the stored spec
without `remove` for the host. Else the reconciler finds the new admission and
the old `remove: true`, and removes the host again.

### The rollout

The `rollout` block of the cluster file changes the hosts in batches, not each
host at the same time
([ADR 0058](../../adr/0058-staged-rollout-in-cluster-apply.md)):

```yaml
rollout:
  max_failures: 1
  batches:
    - size: 1
      gates: [{ kind: approval }]
    - size: 25%
      gates: [{ kind: approval }]
    - size: 100%
```

- `batches` has 1 to 64 items. `size` of an item is a count of hosts, 1 to 1000.
  It can also be a percent of the hosts of the plan, `1%` to `100%`, rounded up.
  The last item repeats, with its gates, until each host has a batch. An item
  that gets no host makes no batch. `size` is the strategy of an item. A later
  strategy, such as a label or a list of names, is another field of the item.
- `gates` of an item open its batch: at most 4, each kind one time. `approval`
  is the one kind. A gate of the first batch is the approval of the plan, and a
  gate of the second batch is the approval after the canary.
- `max_failures` is the count of failed hosts that the rollout allows, 0 to
  1000\. The block must have it, because a value that the file does not give is a
  value in the code ([ADR 0048](../../adr/0048-defaults-in-flags.md)).

`osapi cluster validate` checks the block with the rule `cluster`, and
`osapi cluster apply` checks it before it connects to a host.

#### The plan

`apply` makes the plan when it writes the spec. The hosts of the plan are the
hosts of the file with only the role `agent` and no `remove`, in the order of
the file. The spec keeps the plan as `rollout`: the gates and the machine IDs of
each batch ([The Cluster spec](#the-cluster-spec)). A file with no `rollout`,
and a file with no host for a plan, write no plan. The reconciler then changes
each host at the same time.

A second run of the same file and the same hosts makes the same plan. Thus
`apply` writes no new revision and starts no rollout
([osapi cluster apply](#osapi-cluster-apply), step 8). Each new revision of a
spec with a plan starts a new rollout from its first batch.

`apply` does not copy the build to a host of the plan that has an agent, and
does not run its install over SSH. The host is `planned` in the output, and the
reconciler gives it the build and the config in its batch. `apply` still
installs a host with no agent over SSH, because the reconciler works only
through an agent. Such a host gets the build before its batch, and its config in
its batch. The hosts of NATS and of the controller are not in the plan. `apply`
updates them first over SSH, because the reconciler runs in the new controller,
and only `apply` carries the NATS credentials of a new build. The reconciler
gives them their config at once. Their install restarts NATS and the controller
at once. Each agent then loses its connection. Its acks and its writes to KV
fail until it connects again. osapi has no high availability of NATS and of the
controller yet (osapi-io/osapi#2298). The live view says that the install of
such a host restarts them at once. A host with `remove` is not in the plan, and
leaves at once.

A host with only the role `agent` that is not in the plan waits for the next
`apply`. Its note is
`not in the plan: the next osapi cluster apply gives it a batch`. Such a host
comes from `osapi client cluster update`.

#### The record of a rollout

The state of a rollout is the key `rollout` of the `cluster` bucket. Only the
controller writes it. It has the revision of the spec of its plan and the start
of each batch. It also has the state of each gate and the end of each host. A
host that upgrades has its run in `runs`. The run has its step, the version of
its agent before, the version of the spec, and its start. It also has `ledger`,
the count of the rows of the ledger of its host at the start. Its end takes the
versions, the start and the `ledger` of its run. The first reconcile of a host
at a new revision with a plan writes a new record in place of the old one. Each
write names the revision of the record that it read, so two workers, or two
holders of the lease, do not lose a change.

`GET /api/cluster/rollout` gives the rollout, with the state of each part from
the record and the plan. The CLI and the UI print these states, and do not make
them:

| A host    | When                                                                         |
| --------- | ---------------------------------------------------------------------------- |
| `waiting` | its batch did not start                                                      |
| `running` | its batch started, and its update has no end                                 |
| `done`    | its update ended with no error                                               |
| `failed`  | its update ended with an error, which the host keeps                         |
| `held`    | the registry had no admitted agent for it one minute after its batch started |

| A gate     | When                                         |
| ---------- | -------------------------------------------- |
| `waiting`  | the rollout did not get to its batch         |
| `pending`  | its batch is next, and it waits for an admin |
| `approved` | an admin approved it                         |
| `denied`   | an admin denied it, with a reason            |

| The rollout | When                                                                     |
| ----------- | ------------------------------------------------------------------------ |
| `none`      | the spec has no plan                                                     |
| `running`   | a batch runs                                                             |
| `waiting`   | a gate of the next batch is pending                                      |
| `stopped`   | the failed hosts are more than `max_failures`, or an admin denied a gate |
| `done`      | each host of each batch has an end                                       |

The answer also has `failures`, the count of failed hosts, and `max_failures`.
`gate` is the ID of the pending gate, and `state_counts` is the count of the
hosts in each state. `resumable` is true when a host is `failed` or `held`, or a
gate is denied. A batch has its number, its state, its start, its gates and its
hosts. A done batch also has `ended`, the end of its last host. A host has its
machine ID, its address and the hostname of its agent in the registry. It also
has its state, its error and the time of its end. A host that upgrades has
`from` and `to`, the versions of osapi, and `started`. While it runs, it has
`step`:

| A step    | When                                                          |
| --------- | ------------------------------------------------------------- |
| `quiet`   | the host is cordoned, and waits for the jobs that run on it   |
| `sent`    | the `install update` is sent                                  |
| `restart` | the update answered, and the reconciler waits for a new agent |

In the step `quiet`, `jobs` is the count of the jobs that its agent runs, from
the registry. A host that upgrades, or did, has `migrations`, the migrations of
its upgrade. A host whose agent is not in the registry has no `migrations`, as
it has no hostname. Each one is a migration of the build of the controller that
the first `ledger` rows of the ledger of the host did not run. The whole ledger
that the agent sends gives its state: `ran`, `failed` with `why`, or `pending`
with `why`. An example of `why` is
`waits for 0005 move-audit-log, which failed`. The controller runs the build of
the spec after `apply` installs it. A migration that only a different build has
is not in the list.

Also when no rollout runs, `osapi client cluster migration list` gives the state
of each migration of the build of the controller on each host. `get` gives what
one migration changes on each host where it did not run
([The migrations of a release](install.md#the-migrations-of-a-release)).

#### A reconcile of a host of the plan

A reconcile of a host of the plan does these steps:

1. With no record of the revision of the spec, it writes one.
2. A host that is `failed` or `held` ends the key, with its error. It does not
   run again until a resume or a new revision. A `done` host runs
   `install update`, as at each resync.
3. When the rollout stopped, the host waits, with the note
   `the rollout stopped`.
4. When its batch did not start, the host can start it only when each host of
   each batch before it has an end. The host checks each gate of its batch, in
   order. An `approval` gate that has no decision becomes `pending`, and the
   host waits with the note `waits for the approval of gate <id>`. When each
   gate is open, the host writes the start of its batch. Else it waits, with the
   note `waits for batch <n>`.
5. In a batch that started, a host with no admitted agent in the registry waits
   up to one minute after the start of the batch. Then it is `held`. Else it
   runs `install update`, as in [A reconcile of a host](#a-reconcile-of-a-host).
   An update that replaces the binary writes each step of the host in the
   record. A step that does not write stops no update, and the span of the write
   has the error. An error makes the host `failed`, and ends the key. A success
   makes it `done`.

A host that waits requeues after one hour. Thus
`osapi client reconciler get --name cluster` shows it as `requeue` with its
note, and `ready` does not count it. A change of the record puts two sets of
hosts in the queue. These are each host with no end of each batch that started,
and each host of the next batch. Thus a batch starts at the end of the batch
before it, or at an approval, with no poll.

A gate is the interface `Gate` of `internal/reconcilers/cluster`. Its method
`Open` tells whether the gate lets its batch start. An `approval` gate is open
when an admin approved it. A new kind of gate is a new type of `Gate`, with no
change to the batches.

#### Gates and resume

The routes are in the endpoint group `cluster`, in the shape of
[the approval of an extension](extensions.md#the-approval-of-an-extension):

| Route                                         | CLI                                    | Permission      |
| --------------------------------------------- | -------------------------------------- | --------------- |
| `GET /api/cluster/rollout`                    | `osapi client cluster rollout get`     | `cluster:read`  |
| `POST /api/cluster/rollout/{id}/approve`      | `osapi client cluster rollout approve` | `cluster:write` |
| `POST /api/cluster/rollout/{id}/deny`         | `osapi client cluster rollout deny`    | `cluster:write` |
| `POST /api/cluster/rollout/{revision}/resume` | `osapi client cluster rollout resume`  | `cluster:write` |

The ID of a gate is the revision of the spec and the number of its batch, such
as `7-2`. `approve` and `deny` decide on a pending gate only, and answer 204. An
ID with no pending gate is a 404 that names `osapi client cluster rollout get`.
`deny` takes a reason, 1 to 1024 characters. A gate keeps who decided, when, and
the reason. Only the admin role has `cluster:write`, as for the write of the
spec.

`resume` takes the revision of the rollout that the caller read, in its path. It
puts each `failed` and each `held` host back in its batch, and each denied gate
back to `pending`, and answers 204. A different revision, no rollout, and a
rollout with nothing to resume are 409. A batch that started stays started. Thus
a host of an earlier batch and a host of a later batch can run again at the same
time.

#### Audit, spans and metrics of a rollout

- The middleware of the API writes the entry of each request:
  `GetClusterRollout`, `ApproveClusterGate`, `DenyClusterGate` and
  `ResumeClusterRollout`, with the user of the token.
- The reconciler writes the entries of the rollout, with the actor `reconciler`
  and the user `reconciler:cluster`. `cluster.rollout.start` and
  `cluster.rollout.done` have the revision. `cluster.rollout.batch` and
  `cluster.rollout.gate` have the ID of the batch. `cluster.rollout.hold` has
  the machine ID, and `cluster.rollout.stop` has the revision and the count of
  failures. `Fix` writes the entry of the `install update` of each host, as
  before. The cordon of an upgrade writes `cluster.cordon` and
  `cluster.uncordon`, with the machine ID, for each host, also with no plan. The
  job client writes `install.migrate` for each migration in the answer of the
  install update of an upgrade.
- Each reconcile of a host of the plan opens the span `cluster.rollout.step`. It
  has `osapi.cluster.revision`, `osapi.cluster.batch` and
  `osapi.agent.machine_id`. It also has `osapi.cluster.rollout.state`, the state
  of the host after the step. The start of a batch is the span
  `cluster.rollout.batch`, with `osapi.cluster.batch`, `osapi.cluster.hosts` and
  `osapi.cluster.started`. A check of a gate is the span `cluster.rollout.gate`,
  with `osapi.cluster.gate`, `osapi.cluster.gate.kind` and
  `osapi.cluster.gate.state`. The store opens `cluster.rollout.get` and
  `cluster.rollout.update`, with `osapi.cluster.revision`. Under the span of the
  request, a decision is the span `cluster.rollout.decide`, with
  `osapi.cluster.gate` and `osapi.cluster.gate.state`. A resume is the span
  `cluster.rollout.resume`, with `osapi.cluster.revision` and
  `osapi.cluster.hosts`. A host that failed or is held has
  `osapi.cluster.reason` on `cluster.rollout.step`: where its upgrade stopped.
- The cordon of an upgrade is the span `cluster.quiet`, with
  `osapi.agent.machine_id`. `osapi.cluster.cordon.own` is whether the cordon is
  its own. `osapi.cluster.quiet.done` is whether the jobs ended in
  `controller.cluster.quiet_timeout`. The wait for the new agent is the span
  `cluster.restart`, with `osapi.agent.machine_id` and `osapi.agent.version`,
  the version of the new agent. It has a link to the trace of the first
  heartbeat of the new agent: the registration has its W3C `traceparent` in
  `trace`.
- The controller records the gauge `osapi_cluster_rollout_hosts`, with the label
  `state`: the hosts of the rollout of the stored spec in each state. A scrape
  reads the record. It also records the revision, the batch that runs or waits,
  and how long the pending gate waited. A count and two histograms measure the
  upgrades
  ([Metrics run on their own port](observability.md#metrics-run-on-their-own-port)).
- The health check `rollout` of `GET /api/health/status` is `ok` with no
  rollout, or while a rollout runs or is done. It is `waiting` while a gate is
  pending, and the overall status stays `ok`, as for a pause. It is `error` when
  the rollout stopped, and the overall status is `degraded`. Its text has the
  revision, the gate and the count of failures.
- No span has the value of a config key or the reason of a denial. The API
  audits the body of a deny, as for an extension.

The UI has a page for the rollout ([The rollout page](ui.md#the-rollout-page)).

### Audit and spans

- The middleware of the API writes the entry of each request: `GetCluster`,
  `PutCluster` and `DeleteCluster`, with the user of the token. The body of a
  `PUT` is a form and not JSON. Thus the middleware does not read it. Its
  summary has only the content type and the `Content-Length` of the form, such
  as `[multipart/form-data, 436 bytes]`. It has no value of the spec
  ([Redaction](audit.md#redaction-is-a-denylist-and-that-is-the-thing-to-watch)).
- `Fix` writes the entry of each run of `install update` and `install delete`,
  with the principal `reconciler:cluster` and the machine ID as the target.
- The delete of an admission record writes the entry `agent.delete`, as the
  delete by `delete_after` does, with the principal `reconciler:cluster`. A
  delete that fails writes the entry too, with the error. Its span is
  `admission.delete`.
- The store opens the span `cluster.get`, `cluster.update` or `cluster.delete`
  under the span of the request. Each has `osapi.cluster.revision`, and
  `cluster.update` also has `osapi.cluster.hosts`, the count of hosts.
- Each reconcile is a root span, `reconciler.reconcile`, with the key. The job
  of `install update` and its steps are its children.
- No span has the value of a config key. A span names a count or a revision
  only.

### What a user learns about the Cluster kind

`osapi client cluster get`, `update` and `delete` come from the definition of
the endpoint group. Their CLI pages and API pages come from the same definition.
The SDK catalog, `osapi sdk`, lists the `Cluster` service.
`osapi dsl reconciler get --name cluster` prints the sources and the permissions
of the reconciler. The `osapi-operations` skill names the commands in
`references/components.md`, with their `--json` use. It also names
`osapi client reconciler get --name cluster`, and the enable of `install` that
each host needs. The same reference tells how to remove a host with the keys
`remove` and `machine_id`, and what the notes `pending removal` and `removed`
say. For a host that never answers again, it names
`osapi client admission delete`. It names `osapi cluster validate --file`, with
its `--json` use. It names `osapi client cluster rollout get`, `approve`, `deny`
and `resume`, with their `--json` use. It tells the `rollout` block of the file,
and the states of a host, a gate and a rollout.

### The rules of the spec

[ADR 0078](../../adr/0078-the-cluster-spec-is-desired-state.md),
[ADR 0049](../../adr/0049-cluster-file-takes-each-key.md) and
[ADR 0073](../../adr/0073-nats-and-the-controllers-are-two-layers.md) have the
reasons for these rules:

1. **The store of the spec** is a new bucket, `cluster`. The spec is desired
   state, and `reconcile` holds the leases and the status of the runtime.
2. **The identity of a host** is the machine ID, which `osapi cluster apply`
   reads over SSH. An address can change, and a host can have more than one.
3. **The trust of `install`**: `osapi cluster apply` enables `install` on each
   host of the file. A host in the file is a host that the cluster manages.
4. **The scope of `config`** is one set of keys for each component in the whole
   cluster. The `config` of a host replaces keys of it for that host. The labels
   of a host are already in the spec. Each value has the type of its key.
5. **A write names the revision that it read**, and a different revision is 409.
   Thus a second writer does not replace a change in silence.
6. **Each reconcile runs `install update`**, with a resync each hour. One rule
   finds each difference, and the audit log has an entry for each host each
   hour.
7. **A host leaves the cluster** only with `remove: true`. A host whose line is
   gone keeps what it runs
   ([A host that leaves the cluster](#a-host-that-leaves-the-cluster)).
8. **`cluster:read` goes to each role that has `reconciler:read`.** The spec has
   no secret.
9. **A rollout runs in batches** from a plan that `apply` fixes, with a budget
   of failures and approval gates
   ([ADR 0058](../../adr/0058-staged-rollout-in-cluster-apply.md)).

### osapi cluster apply

The bootstrap over SSH is from osapi-io/osapi#2266, and the binaries for another
OS or CPU are from osapi-io/osapi#2269. The write of the spec is from
osapi-io/osapi#2267. The config of the CLI and the `config` of the file are from
osapi-io/osapi#1955.

`osapi cluster apply` puts an agent on each host of its cluster file that has
none, over SSH. It also runs the install again over SSH on each host that has an
agent. Of these, a host of a `rollout` plan ([The plan](#the-plan)) and a host
with `remove: true` ([The hosts that leave](#the-hosts-that-leave)) get no
install. Then it writes the spec to the controller. The reconciler works through
the agent. The model is k0sctl.

`apply` is the contract of each shape that osapi supports. Thus each option of
such a shape becomes a key of the file, and the spec records it for each new
host ([ADR 0070](../../adr/0070-cluster-apply-is-the-contract.md)). The file
does not yet take some of these options. Examples are:

- several controllers (osapi-io/osapi#2298)
- a NATS that osapi does not install
- a FIPS mode other than `on`

`--file` names the cluster file. With no `--file`, `apply` reads
`osapi-cluster.yaml` in the directory of the osapi config file, which `-f` or
`OSAPI_OSAPIFILE` names. A new cluster has no config file yet. Thus `apply` runs
on the defaults and the environment when the file that `-f` names is not there
(`config.LoadOptional`). Each other command refuses a `-f` file that is not
there, because the path can have a typo.

```yaml
url: https://ops.example.com
ssh:
  user: ubuntu
  key: ~/.ssh/id_ed25519
  jump: { address: 192.0.2.1 }
tracing: { otlp_endpoint: 192.0.2.5:4317, url: http://192.0.2.5:16686 }
binaries: { linux/arm64: ./dist/osapi-linux-arm64 }
hosts:
  - { address: 192.0.2.10, roles: [nats, controller, agent] }
  - { address: 192.0.2.11, roles: [agent], labels: { group: web }, privileged: [sysctl] }
```

A file with no `url` gets `https://<address>:8080`. The address is that of the
host with `controller`, with no port of SSH, and the port is the default of
`controller.api.port`. The scheme is `https`, because an `http` URL turns off
the TLS of the API, and the admin token goes to that URL.

The command runs on the computer of a person, in this order:

1. It validates the file before it connects to a host. One host has `nats` and
   one host has `controller`, the same host or two hosts. Also, each host has
   `agent`, and no address is there two times. A key that the file does not know
   is refused. It also checks the
   [`config` of the file](#the-config-in-the-cluster-file), and that it can
   write [the config of the CLI](#the-config-of-the-cli).

2. It connects to each host before it changes one, and refuses
   [a role that moves](#nats-and-the-controller-on-two-hosts). It uses
   `golang.org/x/crypto/ssh`, which osapi already has in `go.mod`, through the
   package `internal/sshexec`. The key of each host must be in
   `~/.ssh/known_hosts`, because the session carries a join string and an admin
   token. The user is root, or has sudo with no password: the command runs
   `sudo -n`, and a prompt fails it.

3. It copies osapi to each host, as root, from the standard input of the
   session, when the SHA-256 differs. It compares the SHA-256 of the binary that
   the host gets with `sha256sum /usr/local/bin/osapi` on the host. It copies on
   a difference, or when the host has no binary. The platform comes from
   `uname -sm` on each host. A host of a different OS or CPU gets the path of
   `binaries` for its platform, `linux/amd64` or `linux/arm64`. With no path, it
   gets the binary of the release of this build. A binary with extensions, which
   [osapi xbuild](xbuild.md) built, has no release. Thus `apply` refuses such a
   platform, and downloads nothing. The error names the extensions and
   `binaries`. The controller of the config of the CLI can answer at the start
   of the run. Then it signs the binary before the copy. The run copies the
   signature beside the binary as `/usr/local/bin/osapi.sig`, also on a host
   that has the binary, and `osapi install` checks it. When that controller does
   not answer, the run refuses a build for a host that has osapi, before the
   copy ([The builds of the fleet](build-signatures.md#osapi-cluster-apply)).
   With a `rollout`, a host of the plan that has an agent gets no copy, and no
   install in the next steps ([The plan](#the-plan)).

4. On the host with `nats` and `controller`, it runs
   `sudo osapi install --url <url>`. For two hosts, it does the steps of
   [NATS and the controller on two hosts](#nats-and-the-controller-on-two-hosts).
   Then, on the host with `controller`, it makes an admin token, unless
   [the config of the CLI](#the-config-of-the-cli) has one that it can keep. It
   also makes a join token with one use for each other host that has no agent,
   with the `labels` of that host.

5. On each other host, it runs `sudo osapi install --agent --join -`. The join
   string goes on the standard input of the session. It never goes in a file, an
   argument or a log.

   No install gets `--labels`. A host with `privileged` behaviors gets
   `--privileged` with `install` first, then those behaviors, as the enabled
   list of the spec has them. Thus a second run gives the same list. This
   includes the install on the host of the controller. Each install also gets
   the `tracing` of the file: `otlp_endpoint` as `--tracing`, and the `tls`
   settings as `--tracing-tls`, `--tracing-server-name` and `--tracing-ca-file`.
   Thus NATS, the controller and each agent send their traces to that endpoint.
   With `tls` in the file, the install of NATS and of the controller also gets
   `--tls-credentials`
   ([The certificates of the API and NATS](#the-certificates-of-the-api-and-nats)).
   Each install runs with `--json`, and `apply` reads `changed` from its result.

6. On each host with an agent, it enables `install` with
   `sudo osapi agent privileged enable --name install`. Each run does this. Then
   it reads the machine ID of the agent with
   `sudo osapi pki key get --name agent --json`, which gives `machine_id`. The
   agent makes its key at its first start, so the command asks again until the
   wait ends.

7. It uploads the binary of each platform to the object store as
   `osapi-<version>-<os>-<arch>`, with the admin token. It asks the controller
   to sign each new binary: a release with its version, and a build of `xbuild`
   with its modules. The first run signs here, after the controller started.
   Each upgrade of the reconciler reads it there. A stored binary with the same
   SHA-256 needs no upload, and a stored binary of that name with a different
   content is replaced. The first upload waits for the controller, which starts
   after its install.

   Before the uploads, it removes each binary with a name of that form that it
   does not need. The Cluster spec on the controller does not name such a
   binary, and the run does not upload it. The reconciler gives a host only a
   binary of that spec. A job of an older spec that still runs can lose its
   object. Its install then fails before the copy, and the host keeps its
   binary. The next reconcile gives the host the binary of the stored spec. A
   file with another name stays, also a file that a person uploaded. Thus the
   store keeps the binaries of at most two builds. The output names each removed
   binary in `removed`. A binary that another run removed after the list answers
   the delete with 404, and counts as removed. The removal is in `apply` before
   the uploads, not in the reconciler after the upgrade. A full store refuses
   the upload before the reconciler can remove a binary. A full store answers an
   upload with 507 and the reason `insufficient_storage`, and `apply` stops at
   once with that error.

8. It writes the spec with `PUT /api/cluster`, through `Cluster.Update` of the
   SDK ([The route](#the-route)). First it reads the revision with
   `GET /api/cluster`. The revision is 0 when there is no spec. A 409 reads the
   revision again, and writes one more time. The read and the write wait for the
   controller, as the uploads do. When the spec of the controller is the spec of
   the file, `apply` writes nothing, and the output has the revision of the
   controller. A new revision of the same spec would make the reconciler run
   each host again. The comparison reads each spec as the Cluster spec reads it.
   Thus a field that is empty, or that the spec does not have, is not a
   difference.

9. It writes [the config of the CLI](#the-config-of-the-cli). Then it
   [waits for the hosts](#the-wait-for-the-hosts), and with `--wait` also for
   their agents. It prints the URL, the admin token, the revision of the spec
   and the path of that config.

Each step is a phase of the [live view](cli.md#the-live-view-of-a-long-command).
Step 1 is `check`, and step 2 is `connect`. Steps 3 to 5 are `install`, and
steps 6 to 9 are `spec`, up to the write of the config of the CLI. The wait is
`wait`, and the wait for the agents is `ready`. A host has an event when it
connects, when its install starts and ends, and when its state in a wait
changes. A phase that fails has the error of the run.

`osapi cluster apply --help` has a short summary, and the steps as a list with
the names of the phases. The safety notes are a short section of their own. The
notes are the verification of a release, the signatures of the fleet, the first
install, and `install` as root. Short paragraphs then give the hosts that leave,
a rollout, the live view and the exit codes. The generated page of the command
has the same text.

The spec has the URL, the version of this binary as it reports it, and the
binary of each platform. `--allow-unsigned` installs a development build. The
run signs nothing, and each install gets `--allow-unsigned`. The spec has
`allow_unsigned`, so the agents install the binaries with no signature. Each
host has its address, its machine ID, its roles, its labels and its enabled
list. The enabled list is `install`, then the `privileged` behaviors of the
file. The spec has no `ssh` block, because the controller does not connect to a
host. Its `config` has the keys of `config` and of `tracing` of the file
([The config in the cluster file](#the-config-in-the-cluster-file)).

Thus each host that the cluster manages has one root-equivalent behavior
enabled, also when the file gives it no `privileged` list. `install` writes the
units, the configs and the binaries of the services that root starts. It also
loads the SELinux module and the AppArmor profile
([The trust](install.md#the-trust)). The Cluster reconciler needs it to upgrade
and fix a host through its agent. The `privileged` list of a host names what its
agent can do as root beyond that
([Enabled behaviors](privileges.md#enabled-behaviors)).

The computer of the person often has a different OS or CPU from the host. Thus
`binaries` of the file maps `linux/amd64` or `linux/arm64` to a path. The
command takes the binary from the map, when the file has one. Else it downloads
the binary of the same release, and
[verifies who built it](install.md#the-check-of-osapi-cluster-apply). A release
thus needs no map, and a build of a branch still installs. The same binaries go
to the object store, for the upgrades that the reconciler makes
([The binary of an upgrade](install.md#the-binary-of-an-upgrade)).

The SHA-256 of a binary on this computer is the hash of the file. The SHA-256 of
a binary of the release comes from `checksums.txt` of the release. Thus a host
that has it needs no download past `checksums.txt`. A run reads or downloads
each binary, and `checksums.txt`, at most one time. Each download is a span
`cluster.download`, with its URL and its size.

`ssh.jump` names a jump host, as `ProxyJump` of OpenSSH does: its address, and a
user and a key. With no user or key, the jump host uses those of `ssh`. The
command then connects to each host through it, such as to the VMs behind a hub.
`sshexec.Dial` checks the key of each hop, and of the host, in the same
`known_hosts`. It refuses a hop whose key it does not know. An error of a
connection through a jump host names the jump host.

Each connection, to a host and to each jump host, offers the key of the file
first. Then it offers the keys of the SSH agent at `SSH_AUTH_SOCK`. Thus a host
does not stop at its `MaxAuthTries` on the keys of an agent. `ssh.key` is
optional: with no key, a connection offers only the keys of the agent. A key
with a passphrase needs the agent. With no agent, the run stops, and the error
says to add the key to an agent.

A second run updates a host that has the config of an agent, over SSH. It copies
the build of this run when the host has a different build. Then it runs
`osapi install` again with no join token. On a host with `nats` and
`controller`, that is `osapi install --url`. On each other host it is
`osapi install --agent`. With two hosts, NATS and the controller get
[the installs of the first run](#nats-and-the-controller-on-two-hosts). The
install restarts each component whose binary or config changed. It sets the
tracing in the config file of the agent
([A second run](install.md#a-second-run)). The command reads the config of the
agent over SSH. An admission record has the hostname of an agent, not the
address of the file, so the controller cannot tell it. The second run writes a
spec that differs, and the reconciler upgrades and fixes each host through its
agent. After the spec, a run writes the labels in the config that the controller
signs ([The labels in the signed config](#the-labels-in-the-signed-config)). On
a new build, NATS signs its permissions again
([The NATS permissions of a new build](#the-nats-permissions-of-a-new-build)).

The output counts the hosts in each state in `state_counts`, and lists in
`attention` each host with an error. `--json` also has each host with its state
in `hosts`. The states:

| State       | The host                                                                      |
| ----------- | ----------------------------------------------------------------------------- |
| `installed` | had no config of an agent, and the run installed osapi                        |
| `updated`   | had the config of an agent, and the run changed something on it               |
| `unchanged` | had the build, the configs, the units, the drop-ins and the labels of the run |
| `planned`   | has an agent and is in the plan: the reconciler updates it in its batch       |
| `leaving`   | has `remove: true`                                                            |

A host is `updated` when one of these is true:

- The run copied its binary.
- The run changed a drop-in, or started a unit again
  ([The certificates of the API and NATS](#the-certificates-of-the-api-and-nats)).
- Its install reports `changed`.
- The run wrote its labels in the signed config.
- It is the host of NATS on two hosts, and the install of NATS changed it.

Thus a second run of the same file and build gives `unchanged` for each host,
and writes no new revision of the spec.

`osapi cluster reset --file <file>` runs `sudo -n osapi uninstall --purge` over
SSH on each host. It does the agents first, then the controller, and NATS last.
It needs no controller. It skips a host with no osapi, and prints whether it
removed or skipped each host. After the purge it removes the drop-ins that
`apply` wrote
([The certificates of the API and NATS](#the-certificates-of-the-api-and-nats)).
The install did not write them, so its purge keeps them. `reset` has no default
file, because it purges each host of the file.

The flag is `--file`, because `-f` is `--osapi-file` of the root. `cluster` is a
root word of `command.RootGroups`, and `apply` and `reset` are in
`command.Actions` ([The CLI](cli.md)).

The command takes no other SSH library. `k0sproject/rig` gives more than the
command needs, and `x/crypto/ssh` already runs a command with a standard input.

The command writes no audit entry for its SSH steps, as `osapi install` writes
none. The controller of the first host does not run yet. Also, the command has
no connection to an audit log on the computer of the person. Thus the write of
the config of the CLI also has no entry. The controller records each new host
when its agent joins, in the entries of the admission. The write of the spec
goes through the API, with its audit entry. So do the removal of each binary,
and the `PUT` of the config of an agent, with the version of the config. NATS
writes the entry of its new permissions, `natsauth.update`, at its start
([The audit trail](audit.md)). With two hosts, there are
[two more entries](#nats-and-the-controller-on-two-hosts).

The command makes a root span `cluster.apply`, and `reset` makes
`cluster.reset`. The check of the file is the child span `cluster.validate`, and
`osapi cluster validate` makes it as its root span. It has the count of
problems, and no value of a key. `cluster validate` changes no state, so it
writes no audit entry. Each signature of a binary is a child span
`cluster.sign`, with `osapi.platform`, `osapi.sha256` and `osapi.build.key`, and
the controller audits its request. Each removal of a binary is a child span
`cluster.binary.delete`, with its name in `osapi.object`. The SSH connection to
each host is a child span `cluster.dial`. It has `osapi.host` and
`osapi.jump_hosts`, the addresses of the jump hosts. It also has
`osapi.ssh_agent`, true when the command uses the SSH agent. It is false when no
SSH agent is set, or when the SSH agent refuses to give its keys. For a refusal,
`osapi.ssh_agent_error` has the reason. Each command over SSH is a child span
`cluster.ssh`, with `osapi.host`, `osapi.command` and `osapi.exit_code`. No span
has the standard input or output. A test fails when the join string or the admin
token is an attribute. The write of the labels is a span `cluster.agent.labels`
for each host, with `osapi.host`, `osapi.agent` and `osapi.changed`. The SDK
carries the trace. The write of the spec is the child span `cluster.spec.write`,
with `osapi.cluster.revision`. When the spec of the controller is the same, it
has `osapi.changed` false, and no request writes the spec. The HTTP request of
the SDK is its child. The routes of the object store and of the Cluster spec
write an audit entry for each write and each delete. The write of the config of
the CLI is the child span `cluster.client.write`, with the path of the file in
`osapi.path`.

#### The wait for the hosts

A host gets its config only when the Cluster reconciler runs `install update` on
it. Thus `apply` reads `GET /api/reconciler/cluster` at each `--interval`, 2s by
default, until each host is at the revision of the spec that it wrote. The
result of a key has `revision`, which the handler sets to the revision that it
read. A host is at the revision when its result is `done` with that revision or
a later one. A host with `remove: true` can be gone, so `apply` does not wait
for it.

The wait ends with exit code 1 in these cases:

- No other host got to the revision in 5 minutes. Thus a large cluster gets the
  time that it needs, with 4 hosts at a time.
- Each late host is `ended` at that revision. The same spec gets the same
  refusal.
- The reconciler is paused. The message gives
  `osapi client reconciler resume --name cluster`.

`apply` still prints its output. Each late host has its reason in `error`: the
error of its result, or that the registry has no admitted agent for it. The
config of the CLI has the admin token already. A read that fails does not end
the wait, because the controller restarts when its own config changes.

With a plan, `apply` waits for each host that is not in the plan, as above. For
the hosts of the plan, it reads `GET /api/cluster/rollout` at each `--interval`
until the rollout is `done`, `waiting` or `stopped`. The output has `rollout`:
its revision, its state, the pending gate, the failures and `max_failures`. Its
`next` is the command that the rollout waits for: an approval of the gate, or a
resume of the failed and the held hosts. A `waiting` rollout ends the wait with
exit code 0. A `stopped` rollout ends it with exit code 1, and each failed host
has its error in `error`. A held host has its reason in `error`, and does not
fail the run. Five minutes with no new end of a host of the plan end the wait
with exit code 1, as above.

Each read gives the live view the state of each host that stays. A host that the
reconciler did not run at the revision is `waiting`. A host with a result at the
revision that is not done is `late`, with its reason, and an `ended` host is
`failed`. A host of the plan has its state in the rollout, with its upgrade. The
upgrade has its versions, its step, the jobs that its cordon waits for, and its
times. The read also gives the state of the rollout, its batch of its count of
batches, and the gate that waits. The batch has its start and its end.

The span is `cluster.wait`, with `osapi.cluster.revision` and
`osapi.cluster.late`, the count of late hosts. Each read has the audit entry of
its request. The doc of `apply` and the `osapi-operations` skill tell what to do
for a late host.

With `--wait`, `apply` then waits for the agents. It reads the hosts of the spec
one time. Then it reads the list of the agents at each `--interval`, as
`osapi client agent list` does. It stops when the agent of each host that stays
is `Ready`. It finds each agent by its machine ID. A host that the reconciler is
done with has the new process of its agent
([A reconcile of a host](#a-reconcile-of-a-host)). Thus the `Ready` of the old
process does not end the wait. A read that fails does not end the wait.

After `--wait-timeout`, 5m by default, `apply` ends with exit code 1, and prints
its output. Each late host has the reason in `error`:

```text
its agent is Cordoned, not Ready
the list of the agents has no agent with its machine ID
```

When no read gave the list, the reason has the error of the read. Each read
gives the live view `ready` for each agent that is `Ready`, and else `waiting`
with the reason. The span is `cluster.wait.ready`, with `osapi.timeout` and
`osapi.cluster.late`. Each read has the audit entry of its request.

#### osapi cluster status

`osapi cluster status` reads the Cluster spec from the controller of the config
of the CLI, as `osapi client` does. It prints the state of each host that stays,
at the revision of the spec: `done`, `waiting`, `running`, `late`, `failed` or
`held`. It reads them as [the wait for the hosts](#the-wait-for-the-hosts) does.
The output has the revision, `state_counts`, `attention` and `hosts`, as the
output of `apply` has them. A spec with a plan also has `rollout`, with `next`,
the command that the rollout waits for. A controller with no spec gives revision
0 and no host.

With `--watch`, it shows the live view of the wait of `apply` again, from the
same reads, at each `--interval` of `status`, 2s by default. Thus a person sees
a rollout again after `apply` ended at a gate. A gate that waits for an admin
does not end the watch, and the view continues when an admin approves it. The
watch has no stall of 5 minutes, because a gate can wait for hours. It ends when
each host is done, or the rollout is `done` or `stopped`. It exits 1 when the
rollout stopped. It also exits 1 when the reconciler cannot get a late host
done: each one is `ended`, or the reconciler is paused. A first read that fails
is the error. A later read that fails does not end the watch, because the
controller restarts when its own config changes.

The command is in `cluster`, beside `apply`, and not in `client`, because it
shows the wait of `apply` again with the same view
([ADR 0065](../../adr/0065-cluster-also-uses-the-api.md)). It changes nothing,
so it writes no audit entry: each request has its own entry on the controller.
Its root span is `cluster.status`, and the SDK carries the trace to each
request.

#### The hosts that leave

`apply` opens no SSH connection to a host with `remove: true`, because the host
can be gone. It needs only the machine ID, and takes it from the first of these
that has it:

1. `machine_id` of the line, which only a line with `remove: true` can have
2. the host with that address in the spec that the controller has
3. the agent whose name or interface address it is, as for
   [the labels](#the-labels-in-the-signed-config)

With no machine ID, `apply` stops before it writes the spec. The error names the
address and the two ways to continue. A person adds `machine_id` to the line, or
deletes the line and runs `osapi client admission delete`.

Before it writes the spec, `apply` compares the hosts of the old spec with the
file. It names each host that the file does not have and that the controller
still admits. It says that the host keeps osapi, and gives the line that removes
it:

```yaml
- { address: 192.0.2.12, machine_id: 6e0bd0b1c7a04d0e9b7f3c2a5d8e1f46, roles: [agent], remove: true }
```

The line has the machine ID, because the new spec does not have the host. Thus
it also works while the host is offline. With `--json`, these hosts are the list
`dropped`. They do not fail the run.

`osapi cluster reset` purges a host with `remove: true` as each other host. When
the connection to such a host fails, `reset` reports the host and continues with
the next one.

#### The labels in the signed config

The controller keeps a config for each agent and signs it. The labels of an
agent that count come from that config
([The config from the cluster](configuration.md#the-config-from-the-cluster)),
over the labels of its join token. Each label key of a host has one owner, and
the stored spec is the record of the owner
([ADR 0047](../../adr/0047-label-key-ownership.md)):

| Key                                                            | Owner            | Changes it                                  |
| -------------------------------------------------------------- | ---------------- | ------------------------------------------- |
| a key of `labels` of the host in the stored spec               | the cluster file | `osapi cluster apply`                       |
| each other key, and each key of a host that is not in the spec | a person         | `osapi client agent config update --labels` |

`PUT /api/agent/config/{hostname}` takes only the labels of a person. The
controller finds the host of the agent in the stored spec by its machine ID. It
writes the labels of that host in the spec, and the labels of the request. It
also writes `removed_labels`: each key of the join token in the admission record
that neither the spec nor the request has. Such a key does not count, and the
agent removes it from its labels and its job consumers. Thus a write by a person
keeps each key of the file. It removes each other key that the request does not
have, also a key of the join token. The rule `hand_labels` of the request
refuses a key that the stored spec declares for the host. The 400 names the key
and the cluster file, and the API audits the request with its status. Its check
is the span `validate.hand_labels`. `label_owners` of `GET /api/agent` and
`GET /api/agent/{hostname}` gives the owner of each label, `file` or `hand`
([The labels that count](agent-join.md#the-labels-that-count)).

`apply` writes the spec first, then the labels. For each host that had an agent,
it does these steps:

1. It reads the name of the agent over SSH, with `hostname`. Two hosts with one
   name stop the run.
2. It reads the agent with `GET /api/agent/{name}`. The agent must have the name
   or an address of its host. The name of the host is the hostname or the FQDN
   of the agent. Else an address of the host, or of its name, is an address of
   an interface of the agent.
3. It reads the config with `GET /api/agent/config/{name}`. It takes the labels
   that count, from step 2, and the labels of the config. It removes from them
   each key of the host in the earlier spec and in the new spec. The rest are
   the labels of a person, from the join token or from the config. `apply`
   writes them with `PUT` only when the labels that count are not these labels
   and the labels of the new spec. The controller then removes each other key of
   the join token. Thus a key that only the earlier spec declared goes away,
   also on a host that joined with it. A key that a person set stays. The write
   keeps the maximum of jobs, the log level and the interval of the facts.

A new host gets its labels on its join token, and its agent takes them at the
join. The host of the controller has no join token. Thus its agent gets the
labels at the next run, as each host that had an agent.

No install and no reconcile writes `agent.labels` in the config file of the
agent. A label of the file counts only as reported, but the agent applies it,
and filters its job consumer on it. Thus a label of the file that the spec no
longer has would get the jobs of a label that the controller does not count. The
signed config is the one place of the labels of a host of the spec. A change of
a label applies with no restart.

The agent applies the config at once, with no restart, also when its build is
the same. The read of the agent asks again up to 60 times, 2 seconds apart. It
does this while the controller does not answer or answers 5xx, as while NATS
restarts after a new build. It also does this for a 404. An agent that restarts
is not in the registry until it starts, such as after the reconcile of the
`apply` before. A different 4xx ends the read at once.

The client of the controller is the SDK, on the computer that runs `apply`. It
has the URL of the file and the admin token that `apply` makes or keeps. For an
`https` URL, it trusts only one certificate. The host of the controller reports
its fingerprint with `osapi pki cert get --name api --json` over SSH, which
`known_hosts` checks. Thus a self-signed controller works, and the computer of
the person needs no CA file. A different certificate stops the run, and so does
a 4xx other than that 404.

#### The NATS permissions of a new build

A new build can add a subject or a bucket to a role. NATS refuses it until it
has the permissions of that build. `apply` does not sign them. NATS signs them
again at its start on the new build, with the same keys, so no agent joins again
([What each NATS setup needs](agent-join.md#what-each-nats-setup-needs)).

The credentials of the controller change too. Thus the install restarts NATS
before the steps of the controller, and then copies the credentials
([The chain](install.md#the-chain)).

#### NATS and the controller on two hosts

```yaml
hosts:
  - { address: 192.0.2.10, roles: [nats, agent] }
  - { address: 192.0.2.11, roles: [controller, agent] }
```

Only the first `apply` can put the two roles on two hosts. Each host reaches
NATS at `tls://192.0.2.10:4222`, the address of that host in the file. `apply`
has SSH to the two hosts, so it carries between them what each one needs:

1. On the host with `nats`, it runs
   `sudo osapi install --nats --nats-url tls://192.0.2.10:4222`. NATS makes its
   keys, its credentials and its certificate at its first start.
2. It reads `nats.crt` and
   [the files that the controller takes](transport.md#what-the-controller-takes-from-nats)
   there. With no `nats-auth`, such as with static users, it stops. A
   certificate of the operator needs no copy
   ([The config in the cluster file](#the-config-in-the-cluster-file)).
3. On the host with `controller`, it runs `sudo osapi install --controller` with
   `--url`, the same `--nats-url`, and `--nats-auth -`. The files go on the
   standard input, as one JSON object. They are in no argument, no log and no
   file on the computer of the person. The install writes the credentials in
   `/var/lib/osapi/controller/nats-auth`, and the certificate as `nats-ca.pem`
   in `controller.pki.key_dir`. Then it installs the agent of that host.
4. When the `controller.pub` of NATS is not there, or differs from that of the
   controller, `apply` copies the file from the host of the controller. It reads
   the file in `signer.key_dir` as `osapi-signer`. NATS reads the file every 10
   seconds, also when it has a key, and takes a new key with no restart. Thus a
   NATS that missed a rotation of the key gets the key again.

The agent of the host with `nats` then joins as each other agent does. At the
end, the host of NATS has `nats-auth`, the key of its certificate, the JetStream
key and `controller.pub`. The host of the controller has the copies of step 3.
The other keys come at the first start of the controller. Its signer makes the
key pair of the controller, the build key and the vault key. The controller
makes the key of the API tokens. The controller trusts only `nats-ca.pem`, its
`ca_file`. NATS trusts the key in `controller.pub`
([Who trusts whom](agent-join.md#who-trusts-whom)).

A second run does the same steps, and also continues a run that stopped in the
middle. For a new build, step 1 restarts NATS, which signs
[its permissions](#the-nats-permissions-of-a-new-build) again. Step 3 then
carries the new credentials, and restarts the controller when they changed.
While a certificate rotates, step 2 also reads `nats.next.crt`, so `nats-ca.pem`
has the two.

A reconcile carries no credential. The config that it writes still names the
copies of step 3. It also keeps the URL of NATS
([The config from the cluster](configuration.md#the-config-from-the-cluster)). A
reconcile brings no new build to the two hosts, because only `apply` carries the
new credentials. When the version differs, the error of the key says to run
`osapi cluster apply`.

Neither role moves to a different host later, also when one host has the two.
The route refuses the change, and `apply` refuses it before it changes a host:

- Before it connects, it compares the addresses of the two roles with the stored
  spec, which it reads with [the config of the CLI](#the-config-of-the-cli).
  When it cannot read the spec, such as at the first run, it continues.
- After it connects, it looks for the keys of the two roles. The keys of NATS
  are in `nats.server.key_dir`. The key of the controller is in
  `signer.key_dir`. First it refuses a host with a key file from before
  [the suite](crypto.md#the-suite): `controller.key`, `agent.key` or
  `agent.ekey`. It refuses a key on a host that does not have the role in the
  file. It also refuses when only the controller has its key, or when NATS has a
  `controller.pub` and the controller has no key. `osapi uninstall` with no
  `--purge` keeps the keys, so the next `apply` starts the same cluster again.

The error names the host that has the role. It says that a different host needs
a new cluster: `osapi cluster reset` with the old file, then
`osapi cluster apply`. `reset` stops at a host that does not answer, and skips a
host with no osapi. Thus, when a host is gone, the error says to put the new
host in its place in the old file before the `reset`.

The error for a key file from before the suite names the host and the file. It
says that this build does not read the file. The cluster then needs a new
install: `osapi cluster reset` with the file, then `osapi cluster apply`. The
check comes first because such a controller has no `controller.skey`. Without
it, the error says that the controller is on a different host.

With the roles on two hosts, the host with `nats` keeps its address. The configs
of the two roles, the certificate of NATS and the join of each agent name it.
The error for a new address also says that it needs a new cluster. The host with
`controller` can get a new address, also when it has the two roles. Write that
address with `osapi client cluster update` before the `apply`.

Step 3 writes the local audit entry `natsauth.copy` when a file changed, with
the fingerprints of the credentials and the certificate. NATS writes
`controller_key.trust` when it takes the key of step 4. Each command is a span
`cluster.ssh`. A test fails when a span or an entry has a file of `nats-auth`.
The job `cluster` of `go-int.yml` runs `apply` over SSH on two containers with
systemd, one for each role, and then `reset`.

#### The config of the CLI

After the write of the spec, `apply` writes a config of the CLI. Thus the next
`osapi client` command reaches the new controller with `-f osapi.yaml`. The file
is `osapi.yaml` in the directory of the cluster file:

```yaml
controller:
  client:
    url: https://ops.example.com
    tls: { fingerprint: "SHA256:<64 hex digits>" }
    security: { bearer_token: <the admin token> }
```

The mode is 0600, because the file has the admin token. A file that is there
keeps its other keys and its comments, and gets the mode 0600 too.

`fingerprint` is the pin that `apply` uses for its own connection. With it, the
CLI trusts only that certificate ([TLS](configuration.md#tls)). The cost is that
a new certificate of the API needs a new run of `apply`. An `http` URL gets no
`fingerprint`.

A run keeps the token of this file, so that a file that a person applies each
day does not leave many tokens. It makes a new one, which lives for 3 months,
unless each of these is true:

- The file has the URL of the cluster file.
- The token is for an admin, for each permission and each host.
- The token lives for 30 days more.
- The controller accepts the token.

A run that cannot write the file loses its token. Thus `apply` stops before the
first connection in each of these cases:

- The file that is there does not parse, or one of the three keys cannot go in
  it.
- The user cannot write in the directory of the cluster file.
- The cluster file itself has the name `osapi.yaml`.
- The computer that runs `apply` has an agent, and the path is the config of
  that agent, `/etc/osapi/osapi.yaml`.

A first run can also install the agent of the computer that runs `apply`, with
the cluster file in `/etc/osapi`. The path is then the config of that agent.
`apply` leaves that config as it is, and its output has the token and no path.

#### The config in the cluster file

`config` in the cluster file has the form of `config` in
[the Cluster spec](#the-cluster-spec), and `apply` puts it in the spec:

```yaml
config:
  nats:
    nats.server.metrics.enabled: false
  controller:
    controller.pki.delete_after: 24h
  agent:
    agent.facts.disabled: [docker]
hosts:
  - address: 192.0.2.11
    roles: [agent]
    config:
      agent:
        agent.max_jobs: 16
```

`apply` runs the check of the route first, before it connects to a host
([The route](#the-route)). When the check finds a problem, `apply` changes no
host. `osapi cluster validate --file <file>` runs the same check and changes
nothing. Each problem has its host, its component, its rule, its key, its
message and its fix. The output is text or `--json`, in the shape of
`osapi config validate`, and the command exits 1 on a problem. A file that is
not a cluster file is one problem of the rule `cluster`. The check is the span
`cluster.validate`: the root span of `validate`, and a child of `cluster.apply`
in `apply`. It has the count of the problems, and no value of a key. `validate`
reads only the file and changes no state, so it writes no audit entry. Each run
of `apply` writes the spec from the file. Thus a key that only
`osapi client cluster update` set goes at the next `apply`.

The `tracing` of the file goes in `config` of the spec too, as the
`telemetry.tracing` keys of each component. The values are those that the
install wrote. `url` of `tracing` is where the controller reads the traces, so
`telemetry.tracing.url` goes only in the config of the controller. The
reconciler writes each config from the spec, so without these keys its first run
removes the tracing. `apply` refuses a `telemetry.tracing` key in `config` when
the file also has `tracing`, so each value has one source.

The install of `apply` does not set the keys of `config`. A component gets them
at the first reconcile of its host. The install keeps a config of NATS or of the
controller that is there. It adds no key to it, other than the TLS keys of
`--tls-credentials` ([A second run](install.md#a-second-run)). Thus a key that
NATS or the controller needs at its first start goes in `/etc/osapi/nats.yaml`
or `/etc/osapi/controller.yaml` before the first `apply`. That file also has
each key that the install writes. The key goes in `config` too, because the
reconciler writes the config from the spec.

`config` refuses each key of `nats.server.tls`, because the controller and the
agents trust the certificate that NATS had when they joined. A reconcile keeps
the keys of the file. A certificate of the operator goes in `tls` of the cluster
file
([The certificates of the API and NATS](#the-certificates-of-the-api-and-nats)).
Without `tls`, the keys go in the files of the hosts before the first `apply`.
`/etc/osapi/nats.yaml` has `nats.server.tls.cert_file` and
`nats.server.tls.key_file`, with a key that the user `osapi-nats` can read.
`/etc/osapi/controller.yaml` has `controller.nats.urls`, with a host that the
certificate names.

A new host has no config of the agent before the first `apply`. `apply` gives no
join token to a host that has `/etc/osapi/osapi.yaml`. The install refuses a
config of the agent with no join string and no NATS settings of its own
([A second run](install.md#a-second-run)). Thus an agent gets its keys of
`config` only at the first reconcile.

#### The certificates of the API and NATS

`tls` of the cluster file names the certificate and the key that the API and
NATS serve, in place of a self-signed certificate. The files are on the host of
each server: `api` on the host with `controller`, and `nats` on the host with
`nats`.

```yaml
tls:
  api: { cert_file: /etc/ssl/osapi/api.crt, key_file: /etc/ssl/osapi/api.key }
  nats: { cert_file: /etc/ssl/osapi/nats.crt, key_file: /etc/ssl/osapi/nats.key }
```

A server has the two files or neither. Each is an absolute path of at most 4096
characters. The path goes in a line of a systemd unit, so it has no line break,
no space and no `%`. `tls.api` needs an `https` URL, because an `http` URL turns
the TLS of the API off. When the file has `tls.api`, `config` cannot have a key
of `controller.api.tls`, so each value has one source. `apply` checks these
rules before it connects to a host.

Before the install, `apply` writes a drop-in of the unit of each server:

```ini
# /etc/systemd/system/osapi-controller.service.d/osapi-cluster.conf
# Written by osapi cluster apply: the TLS files of the cluster file.
[Service]
LoadCredential=api.crt:/etc/ssl/osapi/api.crt
LoadCredential=api.key:/etc/ssl/osapi/api.key
```

The drop-in of NATS is in `osapi-nats.service.d`, and loads `nats.crt` and
`nats.key`. The drop-in of the controller also loads those of NATS when NATS is
on its host. For each unit, systemd gives the user of the unit a copy of each
file in `/run/credentials/<unit>/`
([The units of NATS and the controller](install.md#the-units-of-nats-and-the-controller)).
`apply` writes a drop-in only when its content differs, and then runs
`systemctl daemon-reload`.

`apply` gives the install `--tls-credentials` with the servers, such as
`api,nats` ([The chain](install.md#the-chain)). With NATS on the host of the
controller, the config of the controller is:

```yaml
controller:
  api:
    tls:
      cert_file: /run/credentials/osapi-controller.service/api.crt
      key_file: /run/credentials/osapi-controller.service/api.key
  nats:
    urls: [tls://ops.example.com:4222]
nats:
  server:
    tls:
      cert_file: /run/credentials/osapi-controller.service/nats.crt
      key_file: /run/credentials/osapi-controller.service/nats.key
```

The controller reads the keys of NATS to know which certificate NATS serves. The
config of NATS has the same two keys, with the copies of `osapi-nats.service`.
Each key is in the first config, before NATS starts. Thus no join pins a
self-signed certificate.

The spec gets the keys of the API in the `config` of the controller, because the
reconciler writes that config from the spec. The keys of NATS stay in the files
of the hosts, because `config` refuses them. The certificate of NATS also names
the host that the agents dial, which is the host of `url`. With the two roles on
two hosts, the agents dial the address of the host with `nats`. For a CA that
the system does not trust, `/etc/osapi/controller.yaml` has
`controller.nats.tls.ca_file` before the first `apply`. `config` refuses that
key, and the reconciler keeps the key of the host.

A unit that runs starts again when a file of `tls` differs from the copy that
the unit loaded. `apply` compares each file with its copy in
`/run/credentials/<unit>/`, and runs `systemctl try-restart` on the unit after
the install. Thus the next run serves a renewed certificate. It also starts the
unit again after an earlier run that wrote the drop-in and stopped before the
restart. `osapi cluster reset` removes the two drop-ins, and the directory of
each when it is empty.

The write of a drop-in and each restart are commands over SSH, each a span
`cluster.ssh`. As with each SSH step of `apply`, they have no audit entry.

#### What a user learns without the source

`osapi cluster apply` and `osapi cluster reset` are commands of the binary, so
`osapi help --json` lists them with their flags. The doc of `--file` names each
key of the cluster file, and `osapi config list` has
`controller.client.tls.fingerprint`. The `osapi-operations` skill names them in
`references/components.md`, which tells how the components run together or
apart. The reference gives their `--json` use and links their docs pages. It
also shows a file with two hosts. It says that each host must reach port 4222 of
NATS, and that the two roles do not move. It says to use a DNS name for the host
with `nats` when the address of that host can change. It tells `tls` of the
file, the states `updated`, `unchanged` and `planned` of a host, and `--wait`
with its `--json` use. It tells the `rollout` block, and what to do when a
rollout waits at a gate or stopped. The test of osapi-io/osapi#1473 fails a
command group that no skill names.

## Which loops move

Each loop moves in its own change:

| Loop                  | Is                                                                                                                                                                                                                                                                                                                                                                                                               |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Condition watcher     | built: the `conditions` reconciler of each component in the registry, in the leader only, with an `Every(10m)` source. A record in the `reconcile` bucket keeps what it sent, so a new leader sends nothing again (osapi-io/osapi#2119)                                                                                                                                                                          |
| Stale machine cleanup | built: the `stale-machine` reconciler of each admitted machine, in the leader only, with a requeue at its deadline. It deletes no machine when `pki.delete_after` is not above zero ([Admission](admission.md#machines-that-stop-reporting), osapi-io/osapi#2120). It also frees the record of each name that no admitted machine has ([A name is for one machine](agent-identity.md#a-name-is-for-one-machine)) |
| NATS user revocation  | built: the `revocation` reconciler, in [Revocation](agent-join.md#revocation)                                                                                                                                                                                                                                                                                                                                    |
| Controller key        | built: the `controller-key` reconciler, in mode `each`, because the key files are on the host of each controller. Its one key, `tick`, comes from an `Every(10s)` source, because the resync of the framework is one minute at the least (osapi-io/osapi#2122)                                                                                                                                                   |
| NATS certificate      | built: the `nats-cert` reconciler, in the leader only. It watches the record and the offer of NATS in the state bucket, with an `Every(10s)` source for the grace period (osapi-io/osapi#2259). Each step is a span `nats_cert.step` with `osapi.nats_cert.switched` ([The rotation](agent-join.md#a-rotation-of-the-nats-servers-certificate), osapi-io/osapi#2123)                                             |
| Pending confirm       | built: the `pending-confirm` reconciler of the marker of each pending change, which the agent writes. It runs in the leader only, with 32 workers ([Pending changes](pending-changes.md#audit-and-spans), osapi-io/osapi#2124)                                                                                                                                                                                   |
| Job cut               | built: the `job-cut` reconciler of the marker `cut.<job>.<host>` of each job that an agent cut at its stop. It runs in the leader only, writes the audit entry `job.cut` with the actor `agent`, counts `osapi_jobs_cut_total`, and deletes the marker ([The binary of an upgrade](install.md#the-binary-of-an-upgrade), osapi-io/osapi#2459)                                                                    |
| Hostname follow       | built: the `hostname` reconciler, which renames the record of each admitted machine to the hostname of its signed registration                                                                                                                                                                                                                                                                                   |
| Job store eviction    | built: the `job-evict` reconciler of the marker `job-store-full` in the reconcile bucket, which a write of a job makes when the job store is full. It runs in the leader only, with one worker. It removes the oldest finished jobs, writes the audit entry `job.evict`, and deletes the marker ([A full job store](job-system.md#a-full-job-store))                                                             |
| Agent list cache      | built: the `agent-cache` reconciler, in mode `each`, because each controller keeps the list of the agents that the check of a target reads in memory. It watches `agents.>` in the registry, and drops the list when a registration has a different hostname, or goes ([A name is for one machine](agent-identity.md#a-name-is-for-one-machine))                                                                 |
| Key cache             | built: the `keycache` reconciler, in mode `each`, because each controller keeps the records of the admitted machines in memory. It watches `accepted.>` in the enrollment bucket, and drops the cached record of each machine whose record changes or goes. The next lookup reads the bucket again (osapi-io/osapi#2125)                                                                                         |

Thus each controller forgets the key of a removed agent, also when a different
controller removed it. A drop of a record that the cache had writes the audit
entry `agent.key.forget`, of the actor `reconciler`. Its user is
`reconciler:keycache`, and its target is the machine ID. It is in a span
`keycache.forget`, under the span of the reconcile. The cache is empty at the
start of a controller. Thus the first pass of the watch has nothing to drop, and
the start does not wait for it. `admission.Watcher.ForgetAgentKey` drops the
record, and reports whether the cache had it. A test runs two watchers on one
bucket: a removal and a rename on one reach the cache of the other.

The conditions reconciler sends a notification when a condition of a component
starts or ends, and when its heartbeat expires or comes back. Its record is
`conditions.<registry key>`: the name of the component, whether it sent that the
heartbeat expired, and when it sent each active condition. A notification that
the notifier does not send is not recorded, so the next reconcile sends it
again.

A key whose TTL ended leaves no event. Thus the tick lists `conditions.>` at the
start of each term and each 10 minutes after it, and reconciles each record. It
finds a heartbeat that expired while no controller led. It removes the record of
a component that is unreachable for 24 hours. It sends the conditions of agents,
controllers and NATS servers (osapi-io/osapi#2223).

### The loops of each process

Each background loop of osapi is a reconciler, so there is one way to run, see,
log and trace a loop ([ADR 0027](../../adr/0027-loops-are-reconcilers.md)).
These loops have the mode `each`:

| Reconciler                | Process      | Runs                                                 | Keeps                                                                        |
| ------------------------- | ------------ | ---------------------------------------------------- | ---------------------------------------------------------------------------- |
| `enrollment-requests`     | `controller` | each 10 seconds                                      | the subscription to the enrollment requests                                  |
| `join-requests`           | `controller` | each 10 seconds                                      | the subscription to the joins over NATS                                      |
| `renew-requests`          | `controller` | each 10 seconds, in operator mode                    | the subscription to the renewals of a NATS user                              |
| `rotate-requests`         | `controller` | each 10 seconds                                      | the subscription to the key rotations of agents                              |
| `auth-callout`            | `controller` | each 10 seconds, when the config has the callout     | the connection and the subscription of the auth callout                      |
| `health-metrics`          | `controller` | each 15 seconds                                      | the cache of the metrics that the health endpoint reads                      |
| `job-index`               | `controller` | each 10 seconds                                      | the watches of the job store that fill the index of the jobs                 |
| `dead-letters`            | `controller` | each 10 seconds                                      | the record of the job of each dead letter                                    |
| `controller-heartbeat`    | `controller` | each 10 seconds                                      | the registration of the controller                                           |
| `audit-sink-<name>`       | `controller` | each 10 seconds, one for each audit sink             | the consumer of the sink, and its delivery in this controller                |
| `nats-heartbeat`          | `nats`       | each 10 seconds                                      | the registration of the NATS server                                          |
| `nats-follow`             | `nats`       | at a change of the controller's key, each 10 seconds | the key of the controller that NATS trusts, and the certificate of NATS      |
| `controller-key-requests` | `nats`       | each 10 seconds                                      | the subscription to the key that a controller on a different host sends      |
| `agent-heartbeat`         | `agent`      | each 10 seconds                                      | the registration of the agent, and the time that it last reported            |
| `agent-follow`            | `agent`      | each 10 seconds                                      | the key of the controller and the certificate of NATS that the agent trusts  |
| `agent-config`            | `agent`      | each 10 seconds                                      | the drain state, the signed config, and the keys of the agent from its files |
| `agent-enroll`            | `agent`      | each 10 seconds, while the agent is pending          | the subscription to the answer of the enrollment, and the request            |
| `agent-facts`             | `agent`      | at the interval of the facts                         | the facts of the host                                                        |
| `agent-pending`           | `agent`      | each 5 seconds                                       | the report of each pending change and each rescue                            |
| `agent-renew`             | `agent`      | each minute, when the user has a JWT                 | the JWT of the NATS user of the agent                                        |

The runner of the audit sinks makes `audit-sink-<name>` from each sink of
`controller.audit.sinks`, with the internal DSL, when the controller starts. It
is not in the registry. Thus `osapi dsl reconciler list` does not show it, but
`osapi client reconciler list` does
([Each sink is a reconciler](audit.md#each-sink-is-a-reconciler)).

`agent-follow`, `agent-config` and `agent-enroll` are not part of the heartbeat,
so a slow read of NATS in one of them does not hold the registration. A loop
that changes what the registration has, such as the drain state, wakes
`agent-heartbeat`.

The first step of `controller-key` loads the record of the controller's key, and
tries it again after an error.

Some parts of a process are not loops, because they keep no state. Each lives as
long as a job, a request or the process:

- the job consumer of an agent
- the timer that extends the ack deadline of a job that runs
- the HTTP servers
- the queue of the audit writer

#### The request handlers

A request does not go through the queue. The queue holds keys and not messages,
and the sender of a request waits for a reply. The state that a handler keeps is
its subscription. Thus the framework needs no new source for a request.

The reconcile examines the subscription. When it is valid and NATS did not
refuse its subject, the key is done. Else the reconcile connects if necessary,
and subscribes again. An error is in the status of the reconciler, and the next
try is at most 10 seconds later. NATS gives each request to the handler at once,
also while a reconcile runs.

NATS refuses a subject when a new build adds it and nobody signed the
permissions again
([The NATS permissions of a new build](#the-nats-permissions-of-a-new-build)).
The subscription then still looks valid. The refusal arrives later, as an async
error of the connection. `Refusal` of `nats-client` gives the refusal of a
subject since its last subscribe, and the reconcile takes it as an error.

`agent-enroll` keeps its subscription in the same way. It subscribes before it
sends the request, so the answer finds the subscription.

#### The framework in an agent and in NATS

The manager in an agent or in the NATS server has no lease. It does not read or
write the bucket `reconcile`, because an agent that can write a lease can stop
each reconciler. `osapi dsl reconciler validate` refuses a reconciler of these
processes that has mode `leader` or a permission.

- **The status** of each loop is in the registration of its process, in the list
  `loops`. An entry has the name, the last run, the last error and the retries.
  The heartbeat writes the list. The controller takes the loops of an agent only
  from a verified registration. The signature of an agent covers only the fields
  that route a job, so `loops` goes in the signed bytes too. The registration of
  the NATS server has no signature, so its loops are only a report.
- **`osapi client reconciler list`** has one row for each loop, as for a
  reconciler in mode `each`. The row has the process, the last run, and the
  first error with its host. `get --name agent-facts` shows each host. The
  Reconcilers page of the UI shows the same.
- **`pause`, `resume` and `run`** operate only on a reconciler of the
  controller. For a loop of an agent or of NATS, the route answers 400 and names
  the process.
- **A new value** does not wait for the interval. `Manager.Wake` puts the key of
  a reconciler of the same process in the queue. It returns when a run that
  started after the call ends, or when the context of the caller ends. A job
  that renames a host calls it, and waits up to 2 seconds for the registration
  with the new name. Thus the next request finds the host.
- **An interval from the config** can change while the agent runs, but `Every`
  is fixed in the definition. Thus the handler of `agent-facts` returns
  `RequeueAfter` with the interval that the config has at that time. Its
  definition has `Resync(0)`, and the source `Once()`, which puts the key `tick`
  in the queue one time, at the start. A new interval wakes the loop.

#### A heartbeat does not wait

A late heartbeat shows a healthy host as unreachable. Thus a heartbeat does not
wait for other work of the framework:

- **A different loop.** Each reconciler has its own queue and its own worker.
- **A lease.** Mode `each` has none.
- **A pause.** The heartbeats, the request handlers, `controller-key` and each
  `audit-sink-<name>` have `reconciler.NoPause()`, and the route answers 400 to
  a pause. A controller that starts while `controller-key` is paused would not
  load the record of its key. A handler that is paused would continue to answer,
  so a pause of it has no meaning.
- **The backoff.** The source puts the key in the queue each 10 seconds, also
  when the key waits for its backoff. With a registry TTL of 30 seconds, one
  write that fails does not remove the registration.

When a process stops, it calls `Manager.Stop` first. This method ends the
context of each reconcile, and waits up to 5 seconds for those that run. Then
the process deletes its registration, so that no late heartbeat writes it again,
and closes its connection to NATS.

#### A run that does not return

While a key runs, a tick only marks it to run again. Thus a run that does not
return stops its loop with no error. Each loop of the table has a deadline in
its definition, `reconciler.Deadline`. It is 10 seconds for a loop that runs
each 10 seconds or more often, and one minute for the others.

The context of the handler ends at the deadline. A call to NATS then returns,
and the run ends with an error and the backoff. The runner keeps its own
context, because it puts no key in the queue again after that one ends. A read
of the host can ignore its context, such as a read of a mount that does not
answer. The framework writes the status outside the worker, so from the deadline
the status has an error with the start of the run. The loop continues when the
read returns.

Work that outlives a run does not use the context of the handler. `agent-config`
starts the wait for the jobs of a drain with the context of the agent, because a
job can take longer than the deadline.

A heartbeat that does not return writes no status. Its registration goes at the
end of the registry TTL, and the host shows as unreachable.

#### The health of the loops

The heartbeat of the controller gives the state of its parts. `controller.pki`
is the state of the five request handlers and of `controller-key`.
`controller.heartbeat` is the state of `controller-heartbeat`. Each is `ok`, or
`error` with the name of the loop that has an error. A subject that NATS refused
and a run that is past its deadline are errors. Thus Health shows a handler that
does not answer.

The `checks` of `GET /api/health/status` also have one check for all the
reconcilers, `reconcilers`. It comes from the list that
`osapi client reconciler list` prints, with the loops of the agents and of NATS.
Its status is `ok`, `paused` or `error`. Its text has the counts and the names,
such as `2 have an error: cluster, hostname; 1 paused: nats-cert`. A read of the
list that fails is an error too.

An error makes the overall status `degraded`, as each other check does. A pause
is a notice: a person chose it and a Resume undoes it, so the overall status
stays `ok`. A paused one with an error counts as an error. The readiness probe
does not read the check, because a controller whose reconciler has an error
still answers requests. The check does not give the text of an error, because
the auditor and observer roles have `health:read` and not `reconciler:read`. The
check `rollout` gives the state of the rollout of the Cluster spec
([Audit, spans and metrics of a rollout](#audit-spans-and-metrics-of-a-rollout)).

`health-metrics` reads the list with the metrics, so the check is up to 15
seconds old. The read is a `reconciler.list` span under the span of that run,
and it writes no audit entry. `osapi client health status` prints the check, and
the `osapi-operations` skill names `osapi client reconciler get` for an error.

#### The audit and the spans of the loops

Each run is a span `reconciler.reconcile`, as for each reconciler, with
`osapi.reconciler.process`. The answer to a request keeps its own span and its
own audit entry. `nats-follow` keeps its entries too. `health-metrics` and the
heartbeats write no entry, because each one only reports a state.

The loops of an agent write no entry, because an agent host keeps no audit log.
The controller writes `agent.nats.renew` when `renew-requests` answers
`agent-renew`. It also writes the entries of a drain and of a new config, when a
person asks for them. `agent-follow` keeps the span of each write of a key file.

`osapi dsl reconciler list` and `get` show the process of each reconciler. The
`osapi-operations` skill names `osapi client reconciler list` as the first
command for a loop that has an error.

## What this page does not cover

- A reconciler from an extension. The DSL makes it possible, but an extension
  has no way to add code to the controller yet (osapi-io/osapi#1928).
- Workflows: [Workflows](workflows.md) are ordered calls that a person starts. A
  reconciler starts itself.
