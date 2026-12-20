# Reconcilers

A reconciler is a loop that makes the observed state of osapi equal to a desired
state. It reads the two and finds each difference. It fixes a difference with
ordinary work: a write to a bucket, or a job that runs a behavior on an agent.
The pattern of osapi is the same as the pattern of the controllers of
Kubernetes. The controller is the operator of osapi, as
`kube-controller-manager` is of Kubernetes. osapi-io/osapi#1956 is the design.

The framework, the reconciler DSL, `osapi client reconciler`,
[the Reconcilers page](ui.md#the-reconcilers-page) of the UI and nine
reconcilers are built. The reconcilers are `hostname`, `revocation`,
`conditions`, `stale-machine`, `controller-key`, `pending-confirm`, `nats-cert`,
`keycache` and `cluster`. These parts are not built:

- [the move of the controller](#the-move-of-the-controller) to a different host
  (osapi-io/osapi#1991)
- the `note` of a result
- [the removal of a host](#a-host-that-leaves-the-cluster)
- the process of a definition, and
  [the loops of each process](#the-loops-of-each-process) as reconcilers. The
  nine reconcilers run in the controller

## Why a framework

Each loop of the controller that keeps a state is a reconciler. A loop that is
written by hand, and that the controller starts with `background`, has its own
way to watch, to retry and to stop. It has these faults:

- `background` logs the error of a loop that stops, and starts nothing again.
- It has no leader. It runs in each controller process, and two controllers do
  the same work two times.
- A person cannot see it. No command lists it or tells what it did last.

The framework gives each reconciler the same queue, retry, lock, status and
tests. A new reconciler then has only its own logic.

## A reconciler

A reconciler is a Go definition in `internal/reconcilers/<name>/`, which
`reconciler.Register` adds to the registry, as `behavior.Register` does for a
behavior. A definition has these parts:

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
- **Workers.** The number of keys that it reconciles at the same time. The
  default is 1.

Reconcile is level-triggered, as in Kubernetes. It does not act on the content
of an event. It reads the current state each time. Thus a lost event, a second
event or a restart does not give a wrong result. The next reconcile of the key
fixes it.

A fix that changes a host is a job. Reconcile calls `reconciler.Fix` with a
behavior, a method, a target and an input. `dispatch.Run` alone is not
sufficient. The API adds the permission check, the input validation and the
audit entry in its route and its middleware, not in `Run`. Thus `Fix` does these
three steps itself:

- It validates the input with the `validate` tags of the behavior.
- It checks the permission of the reconciler. Each reconciler has its own
  service principal, `reconciler:<name>`, with only the permissions that its
  definition declares.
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

The framework is the package `internal/reconciler`. This section tells how it
runs in the controller.

- **The queue.** One queue for each reconciler, with each key one time. A key
  that is in the queue or that runs does not go in again. Thus a burst of events
  for one key is one reconcile.

- **Retry.** An error requeues the key with a backoff, from 1 second to 5
  minutes. A requeue after a time requeues it at that time. A resync puts each
  key in the queue again at an interval that the reconciler declares, such as 10
  minutes. Thus a missed event does not stay missed.

- **The lease.** A reconciler in `leader` mode runs only in the controller that
  holds its lease. The lease is a key with the ID of the holder and a count. The
  holder adds one to the count each 5 seconds, with `KVUpdate` at the revision
  that it read. Another controller watches the key. When the value does not
  change for 15 seconds of its own monotonic clock, it takes the lease with
  `KVUpdate` at that revision. This is the method of a Kubernetes `Lease`. It
  needs no TTL on the key, and it does not compare the clocks of two hosts. A
  holder that cannot renew stops its reconciles at once.

- **A key whose TTL ended.** Such a key leaves no delete marker, so the watch
  keeps it. After a reconcile of a known key ends with no error, the manager
  reads the key in each watched bucket. When it is in none, the manager forgets
  the key and removes its result, so the resync does not run it again. A read
  that fails keeps the key.

  The handler still runs for the key, and it can answer a gone key with a
  requeue. The next reconcile of that key writes no result while the key is
  gone. A key with a delete marker keeps its result, as a tick does
  (osapi-io/osapi#2227).

- **Two holders.** A holder that stalls for more than 15 seconds can run for a
  short time beside the next holder. Thus each fix must be safe to run two
  times. A behavior is: its check finds that the change is done, and makes no
  change.

- **The span.** Each reconcile is a root span, `reconciler.reconcile`, with the
  attributes `osapi.reconciler.name` and `osapi.reconciler.key`. A watch, a
  timer or a resync starts a reconcile, not a request, so no span is its parent.
  The span ends with the error of the reconcile. The spans of its reads, its
  writes and its jobs are its children. Each control method of the manager has
  its own span under the span of the request: `reconciler.list`,
  `reconciler.get`, `reconciler.pause` and `reconciler.run`. The last three have
  the attribute `osapi.reconciler.name`. `pause` adds `osapi.reconciler.paused`,
  and `run` adds `osapi.reconciler.key`. A resume is a `reconciler.pause` span
  with `osapi.reconciler.paused` false. Each span ends with the error of its
  method.

- **Status.** After each reconcile, the framework writes the result of the key:
  the time, done or the error, and the count of retries. The result also has the
  `note` that a handler can set in its `Result`, such as `pending removal`. It
  writes the status of the reconciler: the leader, the queue length and the last
  error. A runner also writes its status at each renew of a lease, every 5
  seconds.

- **Status in mode `each`.** Each controller writes its own status and results,
  under its host: `status.<name>.<host>` and `result.<name>.<host>.<key>`. Each
  one names the controller. `reconciler list` merges the status of each
  controller. It gives the sum of the queues, the most keys, the last run and
  the first error, with its host. `reconciler get` shows each controller, and
  the result of each key in each controller.

  A status that the NATS server stored more than 15 seconds before the newest
  one is of a controller that stopped. The two commands leave it out. The
  commands use the times of the server, so they do not compare the clocks of two
  hosts.

- **The bucket.** The leases and the status go in a new bucket, `reconcile`,
  that only the controller role can write. They do not go in the state bucket,
  because each agent can write that bucket. An agent that can write a lease can
  stop each reconciler.

- **Stop.** The framework stops each reconciler when the context of the
  controller ends. It does not wait for the reconcile that runs. The loops of
  each process need a stop that waits
  ([A heartbeat does not wait](#a-heartbeat-does-not-wait)).

The reconcilers talk only through NATS and the buckets. Thus they can move to an
`osapi operator` process later, with no change to a reconciler.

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
([Through the controller](install.md#through-the-controller)).
[The move of the controller](#the-move-of-the-controller) to a different host is
such a job too.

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
nats_url: tls://ops.example.com:4222
version: 0.3.0
binaries:
  - platform: linux/arm64
    object: osapi-0.3.0-linux-arm64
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
  - address: 192.0.2.12
    machine_id: 6e0bd0b1c7a04d0e9b7f3c2a5d8e1f46
    roles: [agent]
    remove: true
config:
  agent:
    agent.max_jobs: "8"
  controller:
    controller.api.job_timeout: 5m
```

- `url` is where a person reaches the controller.
- `nats_url` is where the agents and the controller reach NATS. The route sets
  it from the host of the first `url`, and keeps it in each later spec. It
  refuses a different value. This key is a part of
  [the move](#the-move-of-the-controller), which is not built.
- `version` is the version of osapi on each host. It is the version that the
  binary of `osapi cluster apply` reports, and that each agent reports. A
  release has no `v`, such as `0.3.0`. A build of a branch has a Go
  pseudo-version, such as `v0.3.1-0.20261212000000-0123456789ab`.
- `binaries` names the binary of each platform in the object store, with its
  SHA-256. A platform with no entry gets no upgrade.
- Each host has its address, its machine ID, its roles, its labels and its
  enabled list. The machine ID connects the host to its agent.
- `remove` takes a host out of the cluster
  ([A host that leaves the cluster](#a-host-that-leaves-the-cluster)).
- `config` has the keys of each component that apply at a start, each with its
  value as text. A key that holds a list or a map is not in the spec.
  [The config from the cluster](configuration.md#the-config-from-the-cluster)
  tells how a file gets them.

The types are in `internal/clusterspec`, with the check of each rule and the
store of the spec.

### The route

The Cluster kind is an endpoint group, `cluster`, in
`internal/controller/endpoints/cluster/`:

| Route              | Permission      | Gives                                                         |
| ------------------ | --------------- | ------------------------------------------------------------- |
| `GET /api/cluster` | `cluster:read`  | the spec and its revision, or revision 0 and no spec for none |
| `PUT /api/cluster` | `cluster:write` | the new revision; admin only, as `install`                    |

The commands are `osapi client cluster get` and `osapi client cluster update`.
The SDK has them as `client.Cluster.Get` and `client.Cluster.Update`.

A `PUT` is a form with two fields: the spec as a file of YAML or JSON, and the
revision that the writer read. The revision is 0 when there is no spec. Thus
`osapi client cluster update --file cluster.yaml --revision 3` takes the file
that a person writes. The flags of a command cannot carry a nested object. A
different revision is 409, so two writers do not lose a change in silence. NATS
reports a stale revision as code 10071, or as 10164 on a replicated bucket. The
route answers 409 for each. The answer is the new revision.

The route reads the file, and answers 400 with each rule that the spec breaks:

- The file has no field that the spec does not have.
- `url` is a URL.
- `version` has 1 to 128 characters.
- Each platform of `binaries` is `linux/amd64` or `linux/arm64`, one time. Each
  entry has an object name and a SHA-256 of 64 hex digits.
- Each host has a unique address, and a unique machine ID of 32 hex digits.
- Each host has the role `agent`, because the reconciler works only through an
  agent. The roles are `nats`, `controller` and `agent`.
- One host has `controller` and one host has `nats`. They are the same host
  until [a move](#the-move-of-the-controller) gives `controller` to a different
  one. [What a move refuses](#what-a-move-refuses) has the rules of such a spec.
- A host with `remove` has only the role `agent`. The controller and NATS do the
  removal, so their hosts cannot go.
- The host with `nats` is the host on which NATS runs. NATS holds the state of
  osapi, the spec included, and a new NATS server has none of it. The route
  compares the machine ID of the host with `machine_id`, a new field in the
  registration of the NATS server. After a person restored the store of NATS on
  a new machine, the spec has the machine ID of that machine, and the rule
  passes. `osapi cluster apply` reads that ID over SSH. A person who uses
  `osapi client cluster update` writes it. While the registry has no NATS
  server, the route answers 503.
- Each host has at most 5 labels, as an agent has.
- Each name of `enabled` is a behavior that a host can enable with
  `osapi agent privileged enable`.
- Each key of `config` is a key of its component: its first word is the
  component, `nats` or `telemetry`. A key that holds a list or a map is refused.
- The value of a key obeys the `validate` tag of the key, as a value of the type
  of the key. `osapi config validate` uses the same rules.
- A key with a secret holds only a reference, `secret://<vault>/<key>`. Only
  `controller.client.security.bearer_token` takes one, because a component
  resolves a reference only there. The route refuses each other key with a
  secret.
- `config` has no key of the NATS connection of a component: `agent.nats`,
  `controller.nats` and `nats.server.auth`. The join wrote them
  (osapi-io/osapi#1524).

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
  bucket, puts its machine ID in the queue. A resync runs each key each hour.
  The registry is not a source: an agent writes it at each heartbeat, each 10
  seconds.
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
   installs it.
3. It calls `reconciler.Fix` with `install update` on the agent of the host. The
   input has the roles, the binary path `/usr/local/bin/osapi`, the labels, the
   URL for the controller, and the enabled list. The reconciler adds `install`
   to that list, because a list without it refuses the next reconcile. When the
   version that the agent reports is not the version of the spec, the input also
   has the binary of the agent's platform. That binary is its object and its
   SHA-256. The input also has `managed`, and the keys of the config of each
   component of the host
   ([The config from the cluster](configuration.md#the-config-from-the-cluster)).
4. It ends the key as `Fix` sorts the result. `osapi cluster apply` enables
   `install` on each host, and each reconcile keeps it in the enabled list. A
   host where `install` is not enabled, such as after a person disabled it,
   refuses the job. Its result has the refusal.

Each reconcile runs `install update`. The input of `install` has no version, so
the reconciler compares the version itself, as text. The spec and the agent
report it in one form. When the versions differ, the input has the object and
the SHA-256 of the binary of the platform of the agent. The behavior compares
the rest of the host with the input, and changes only what differs. The
reconciler keeps no copy of the observed state, and the next resync fixes a
change by hand. A run that changes nothing is a job with `changed` false. The
platform of an agent comes from the architecture that it reports: `x86_64` or
`amd64` is `linux/amd64`, and `aarch64` or `arm64` is `linux/arm64`.

`osapi client reconciler get --name cluster` shows the result of each host. No
other route shows the state of a host.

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

### The move of the controller

The controller can move to a different host that has an agent. NATS stays on its
host, because it holds the state of osapi. The move is not built
(osapi-io/osapi#1991).

A person gives `controller` to the line of the other host, changes `url`, and
runs `osapi cluster apply`:

```yaml
url: https://192.0.2.11:8080                           # was https://ops.example.com
hosts:
  - { address: 192.0.2.10, roles: [nats, agent] }      # had controller too
  - { address: 192.0.2.11, roles: [controller, agent] }
```

The old controller works until the switch, which is one write. Then it answers
503 with the new `url`, and its host loses the role. No agent joins again, and
each API token stays valid. `apply` waits for the switch, and writes the new
`url` and the fingerprint of the new certificate in
[the config of the CLI](#the-config-of-the-cli). Each other client of the API
needs the two values. An `osapi://` join string from before the move names the
old controller, so a person makes it again.

The run changes only these two values. The move needs a new `url`, because the
two controllers run at the same time. The old name stays with NATS, because each
agent keeps the host of the first `url` from its join and reaches NATS there.
The spec has that address as `nats_url`.

#### The steps of a move

1. The Cluster reconciler of the old controller runs `install update` on the
   agent of the new host. The controller seals its own secrets to that agent:
   `nats_auth`, `vault_key` and `signing_key`. The input also has `nats_url`,
   `nats_ca` and a new field, `next_key`. Each install until the switch has
   these inputs, and replaces the copies on the host. A later install has only
   `nats_url`. `nats_ca` is the content of the `ca_file` with which the old
   controller trusts NATS. It is empty when that controller has none, and trusts
   the roots of the system.
2. With `next_key`, the install makes a key pair on the new host, as
   `controller.next.key` and `controller.next.pub`. It keeps a pair that is
   there. The result has the public key as `controller_key`, and the agent signs
   the result. The private key does not leave the host. On a host with NATS,
   this install does not wait for `controller.pub`, and does not give NATS the
   next key. NATS takes that key from the record.
3. The new controller starts, and waits.
4. The old controller signs the record of a rotation to that key, with the mark
   `move`. NATS and each agent take the next key from the record
   ([The rotation](agent-identity.md#the-rotation-of-the-controllers-key)). When
   a person installed the new host again, its new key replaces the next key of
   the record, and the grace period starts again. The record also has the
   [key ID](vaults.md#the-vault-key) of each vault key of the old controller.
   When these keys change, the old controller writes the record again.
5. The new controller signs the switch, because only its host has the private
   key. First it waits until NATS and each agent that a rotation waits for have
   the next key. The registration of the NATS server reports the key of the
   controller that it trusts, and its next key. It also waits until it has each
   vault key that the record names. Else it could not read the secrets, and step
   7 removes the key files of the old host. The end of the grace period ends
   only the wait for the agents. After the write, the new controller moves the
   key pair in place.
6. The old controller reads the switch in at most 10 seconds, and stops its
   work. The new controller then takes each lease.
7. The new controller reconciles the old host. With `managed`, `install update`
   removes the controller from a host whose roles do not have `controller`. Its
   config, its keys and its copies of the credentials go too. The files of NATS
   stay.

A controller does not reconcile its own host while the spec gives `controller`
to a different one. Thus it never removes itself. A reconcile reads the record
before each job. It sends no job when the key of its controller is in the list
[`moved`](#which-controller-works). Thus the old controller sends no job after
it can read the switch.

The installs after the switch need no secret. They find the copies of the
credentials of NATS on the host, and write the same keys of `controller.join` as
the installs before it. Thus the controller continues to renew the NATS users of
the agents.

The reconciler gives `nats_url` to the host with `nats` and to the host with
`controller`. The install writes it as `nats.server.url` and as
`controller.join.urls`, in place of the `url`. Thus a join string and the next
certificate of NATS continue to name the host of NATS. The new controller
connects to `nats_url`. The install writes `nats_ca` as `nats-ca.pem`, the
`ca_file` of the new controller:

- When NATS made its certificate, the file has that certificate.
- When NATS serves a `cert_file` of the operator, the file has the CA that the
  operator gave the old controller. With no such CA, there is no file, and the
  new controller trusts the roots of the system. Thus it connects again after
  the operator renews the certificate.

In a rotation of the certificate that NATS made, the `nats-cert` reconciler of
the new controller keeps `nats-ca.pem`. It adds the next certificate to the file
before it signs the switch. The switch waits for that write, also after the
grace period. Else the controller could not connect again, and it reads the
record only over that connection. When NATS serves the next certificate, the
file keeps only that one.

An agent keeps the last serial on its disk. The controller does not need this
for `nats-ca.pem`. It takes only a record that a key of the controller signed,
and whose serial is not lower than `certserial.nats`
([Who trusts whom](agent-join.md#who-trusts-whom)). Thus a restored store cannot
stop the write.

The host with `nats` also gets the new input `controller_pub`, the public key of
the controller that works. The install writes it as the `controller.pub` of
NATS, in place of a copy of the file on the host. NATS reads that file again at
each pass, not only while it has no key. Thus the next reconcile corrects the
key that NATS trusts, at most one hour later. NATS can have an old key when a
person restored its files from a backup. A repair over SSH on a host that the
controller left can also copy one.

#### Which controller works

The record of the rotation tells it. An agent can write `pki.controller`. Thus
the controllers keep the record in the key `controllerkey.record` of the
`reconcile` bucket, which no agent can write. `pki.controller` is a copy for
NATS and the agents. The `controller-key` reconciler writes the copy again when
it is absent or different. Each write of the record names the revision that the
controller read. Thus one of two writes at the same time fails.

At the first start of this build, `reconcile` has no record. The controller then
takes the one at `pki.controller` when its own key signed it. That record has
the previous key and the retired keys.

A controller reads the record before it loads or makes a key, and before it
takes a lease, a subscription or a request. When the next key on its host is the
current key of the record, a switch stopped after its write. The controller then
moves that key pair in place, or the one file that did not move. It makes no
`controller.key` while a next key is there, and
`osapi pki key create --name controller` refuses there. It does not work in two
cases:

- It has a next key and no key. This is the new controller before the switch.
- Its key is in the list `moved` of the record. The switch of a move adds the
  key of the old controller to that list, and nothing removes it.

In each other case it works, as in a cluster with no move. This includes a
controller in a container, one whose keys a person restored on a new machine,
and one beside a restored store of NATS.

A controller that does not work answers 503 to each request except those of
Health. The error says that it waits for the switch, or gives the `url` of the
controller that works. It rotates no key and no certificate, also not with
`osapi pki key rotate` on its host. It opens no vault and makes no vault key.
Thus its 503 can name each vault key that is not on its host. It keeps its
heartbeat and `controller-key`, which reads the record each 10 seconds. When the
answer changes, the process ends, and systemd starts it again. Thus a controller
never changes between the two while it runs.

For the seconds before the old controller reads the switch, agents take its jobs
too, because its key is the previous key. But the answer to a join has the key
of the controller. Thus a controller reads the record before each such answer,
and refuses after a switch.

#### A move that stops

A move that stops loses no data. The reconciler tries each step again, and each
step finds what is done.

| What stops it                                                    | Which controller works        | What ends it                                                                        |
| ---------------------------------------------------------------- | ----------------------------- | ----------------------------------------------------------------------------------- |
| The new host does not answer, or its install fails               | the old one                   | the next try, or [the way back](#the-way-back)                                      |
| The new controller does not start or does not reach NATS         | the old one                   | a fix on the new host, or the way back                                              |
| An agent does not have the next key                              | the old one                   | the agent answers, or `controller.pki.rotation_grace_period` ends                   |
| NATS does not have the next key                                  | the old one                   | NATS reads the record, or the way back                                              |
| The new host does not have a vault key                           | the old one                   | the next install, the key file on the new host, or the way back                     |
| A person paused the `cluster` or the `controller-key` reconciler | the old one                   | `osapi client reconciler resume`                                                    |
| `apply` stops, or its wait ends                                  | the old one, then the new one | the move continues, and the same `apply` waits again                                |
| The old controller stops before the switch                       | none                          | it starts again, or the new one switches when the record has its key                |
| The new controller stops after the switch                        | none                          | it starts again, or [the next `apply`](#a-run-that-moves-the-controller) repairs it |
| The old host does not answer after the switch                    | the new one                   | the host answers, and loses the role                                                |

`osapi client reconciler get --name cluster` shows the error of the install on
the new host. `osapi client pki key get` shows the next key, and NATS and each
agent that the switch waits for. The 503 of the new controller names each vault
key that the switch waits for. A key of `config` that names a file, such as a
certificate of the API, needs that file on the new host before the move. The key
file of a vault that is not the default one is such a file.

#### The way back

Change the two values back, and run `osapi cluster apply`.

Before the switch, the `PUT` of the spec ends the move. The route first signs
the record with no next key, and then writes the spec. NATS and the agents drop
the next key. The reconciler removes the controller from the new host when that
host answers.

When the switch occurs first, the write of the record fails, because it names an
older revision. The route then answers 503 with the `url` of the controller that
works. It stores no spec, so no host loses its controller.

The route holds one lock for its two writes. The reconciler takes the same lock
to read the spec and to give the record its next key. Thus the record has the
next key of a move only while the stored spec has that move. The reconciler
removes a controller only when its key cannot become the current key. When the
write of the spec fails, the move continues, and the record gets the next key
again.

After the switch, the same change is a move in the other direction, with a new
key.

#### What a move refuses

A spec moves the controller when it gives `controller` to a host that is not the
host of the controller that works. A controller compares the machine ID of its
host with the spec. A move runs while the stored spec has the host of the
controller that works, and gives `controller` to a different one.

A spec that gives `controller` to the host of the controller that works is not a
move, also when it has other changes. It ends a move that runs. Thus a person
can restore the keys of the controller on a new machine. The stored spec does
not have that machine, so no move runs, and the route takes the next spec with
the new machine ID.

The route or `apply` refuses these cases, in place of a mechanism for each:

| Case                                                                                                                             | Answer                                                                                  |
| -------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| `nats` and `controller` on two hosts in the first spec                                                                           | 400. `apply` stops before an install. Move the controller in a second run               |
| A move with a different change, such as a new build, a new host or `remove`                                                      | 400, with each difference. Make the change before the move or after it                  |
| A `url` with the same host as before, or with the host of `nats_url` while the roles are on two hosts                            | 400. Each controller needs its own address, and agents look for NATS at `nats_url`      |
| A move while the key of the controller or the certificate of NATS rotates                                                        | 409. Wait until the rotation ends, or [start it again](agent-join.md#when-a-step-fails) |
| While a move runs, such a rotation, a new vault key, or a different spec that does not end the move                              | 409, with the address of the new host                                                   |
| A move while NATS does not have the key of the controller that works                                                             | 409. `osapi client reconciler run --name cluster` gives NATS that key                   |
| A change of `config` that changes the NATS permissions of a role, such as the name of a bucket, while the roles are on two hosts | 400. Move the controller back to the host with `nats`, and make the change there        |
| NATS that is not in operator mode                                                                                                | 400, because osapi has no credentials for the new host                                  |
| A move by a controller whose host the stored spec does not have, such as one in a container                                      | 400, because the reconciler moves a controller only from a host of the spec             |

NATS signs its credentials again when the permissions of a role change. On one
host, the next install copies them to the controller. On two hosts, only
[`apply`](#the-nats-permissions-of-a-new-build) copies them. Until then, NATS
refuses the new bucket to the controller. Thus the route refuses such a change.

On the host of the old controller, `osapi pki key create` and
`osapi pki key rotate` refuse a new vault key in the same way. A rotation of a
vault key that started before the move continues. Its key file has the old key
and the new one until it ends, so the new host gets the two keys.

#### A controller host that is lost

The old controller does the first steps of a move. Thus the controller cannot
move away from a host that is lost. Its key is lost too, and no agent trusts a
different one. `apply` then changes nothing, and its error names the way out:

1. Delete the line of the lost host. Give `nats` and `controller` to one host.
2. Run `osapi cluster reset`, then `osapi cluster apply`.

Each agent joins again. The reset also removes the store of NATS, with the jobs,
the audit log and the secrets.

### Audit and spans

- The middleware of the API writes the entry of each request: `GetCluster` and
  `PutCluster`, with the user of the token. The body of a `PUT` is a form and
  not JSON. Thus its summary has only the content type and the size of the form,
  such as `[multipart/form-data, 436 bytes]`. It has no value of the spec
  ([Redaction](audit.md#redaction-is-a-denylist-and-that-is-the-thing-to-watch)).
- `Fix` writes the entry of each run of `install update` and `install delete`,
  with the principal `reconciler:cluster` and the machine ID as the target. The
  write of `controller_pub` is a step of that job, with its fingerprint.
- The delete of an admission record writes the entry `agent.delete`, as the
  delete by `delete_after` does, with the principal `reconciler:cluster`. Its
  span is `admission.delete`.
- The old controller of a move writes the entry `key.move` for the record with
  the next key, with the principal `reconciler:cluster`. The route writes
  `key.move.cancel` when a spec ends the move, with the user of the request. The
  new controller writes `key.rotate` at the switch, as in each rotation. Each
  entry has fingerprints and no key. A controller that writes `pki.controller`
  writes the entry `key.record.copy`.
- The span `controller_key.move` is a child of the reconcile, and
  `controller_key.move.cancel` is a child of the request. The span
  `controller_key.step` gets `osapi.controller_key.works`.
- Each write of `nats-ca.pem` by the `nats-cert` reconciler writes the entry
  `cert.trust`, with the principal `reconciler:nats-cert` and the target `nats`.
  It has the fingerprints of the certificates in the file. Its span is
  `nats_cert.trust`, a child of `nats_cert.step`.
- The store opens the span `cluster.get` or `cluster.update` under the span of
  the request. Each has `osapi.cluster.revision`, and `cluster.update` also has
  `osapi.cluster.hosts`, the count of hosts.
- Each reconcile is a root span, `reconciler.reconcile`, with the key. The job
  of `install update` and its steps are its children.
- No span has the value of a config key. A span names a count or a revision
  only.

### What a user learns about the Cluster kind

`osapi client cluster get` and `update` come from the definition of the endpoint
group. Their CLI pages and API pages come from the same definition. The SDK
catalog, `osapi sdk`, lists the `Cluster` service.
`osapi dsl reconciler get --name cluster` prints the sources and the permissions
of the reconciler. The `osapi-operations` skill names the commands in
`references/components.md`, with their `--json` use. It also names
`osapi client reconciler get --name cluster`, and the enable of `install` that
each host needs. The same reference tells how to remove a host with the keys
`remove` and `machine_id`, and what the notes `pending removal` and `removed`
say. For a host that never answers again, it names
`osapi client admission delete`. It also tells how to move the controller and
how to go back. It explains the 503 of a controller that does not work, and the
loss of the host of the controller.

### The decisions of the owner

The owner decided these on 12 December 2026, and number 7 on 19 December 2026:

1. **The store of the spec** is a new bucket, `cluster`. The spec is desired
   state, and `reconcile` holds the leases and the status of the runtime.
2. **The identity of a host** is the machine ID, which `osapi cluster apply`
   reads over SSH. An address can change, and a host can have more than one.
3. **The trust of `install`**: `osapi cluster apply` enables `install` on each
   host of the file. A host in the file is a host that the cluster manages.
4. **The scope of `config`** is one set of keys for each component in the whole
   cluster. The labels of a host are already in the spec.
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

### osapi cluster apply

The bootstrap over SSH is from osapi-io/osapi#2266, and the binaries for another
OS or CPU are from osapi-io/osapi#2269. The write of the spec is from
osapi-io/osapi#2267. The config of the CLI and the `config` of the file are from
osapi-io/osapi#1955. `osapi cluster apply` puts an agent on each host of its
cluster file that has none, over SSH. Then it writes the spec to the controller.
SSH is the path only before a host has an agent. After that, the reconciler
works through the agent. The model is k0sctl.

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
tracing: { otlp_endpoint: 192.0.2.5:4317 }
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

1. It validates the file before it connects to a host. One host has
   `controller`, and one host has `nats`. They are two hosts only after
   [a move](#a-run-that-moves-the-controller). Each host has `agent`, and no
   address is there two times. A key that the file does not know is refused. It
   also checks the [`config` of the file](#the-config-in-the-cluster-file), and
   that it can write [the config of the CLI](#the-config-of-the-cli).

2. It connects to each host with `golang.org/x/crypto/ssh`, which osapi already
   has in `go.mod`, through the package `internal/sshexec`. The key of each host
   must be in `~/.ssh/known_hosts`, because the session carries a join string
   and an admin token. The user is root, or has sudo with no password: the
   command runs `sudo -n`, and a prompt fails it.

3. It copies osapi to each host, as root, from the standard input of the
   session, when the SHA-256 differs. It compares the SHA-256 of the binary that
   the host gets with `sha256sum /usr/local/bin/osapi` on the host. It copies on
   a difference, or when the host has no binary. The platform comes from
   `uname -sm` on each host. A host of a different OS or CPU gets the path of
   `binaries` for its platform, `linux/amd64` or `linux/arm64`. With no path, it
   gets the binary of the release of this build.

4. On the host with `controller`, it runs `sudo osapi install --url <url>`.
   Then, in the same session, it makes the first admin token and a join token
   with one use for each other host.

5. On each other host, it runs `sudo osapi install --agent --join -`. The join
   string goes on the standard input of the session. It never goes in a file, an
   argument or a log.

   Each install of steps 4 and 5 gets the `labels` of its host as `--labels`,
   and its `privileged` behaviors as `--privileged`. This includes the install
   on the host of the controller. Each install also gets the `tracing` of the
   file: `otlp_endpoint` as `--tracing`, and the `tls` settings as
   `--tracing-tls`, `--tracing-server-name` and `--tracing-ca-file`. Thus NATS,
   the controller and each agent send their traces to that endpoint.

6. On each host with an agent, it enables `install` with
   `sudo osapi agent privileged enable --name install`. Each run does this,
   because an install with `--privileged` replaces the enabled list. Then it
   reads the machine ID of the agent with
   `sudo osapi pki key get --name agent --json`, which gives `machine_id`. The
   agent makes its key at its first start, so the command asks again until the
   wait ends.

7. It uploads the binary of each platform to the object store as
   `osapi-<version>-<os>-<arch>`, with the admin token. Each upgrade of the
   reconciler reads it there. A stored binary with the same SHA-256 needs no
   upload, and a stored binary of that name with a different content is
   replaced. The first upload waits for the controller, which starts after its
   install.

8. It writes the spec with `PUT /api/cluster`, through `Cluster.Update` of the
   SDK ([The route](#the-route)). First it reads the revision with
   `GET /api/cluster`. The revision is 0 when there is no spec. A 409 reads the
   revision again, and writes one more time. The read and the write wait for the
   controller, as the uploads do.

9. It writes [the config of the CLI](#the-config-of-the-cli). Then it prints the
   URL, the admin token, the revision of the spec and the path of that config.

The spec has the URL, the version of this binary as it reports it, and the
binary of each platform. Each host has its address, its machine ID, its roles,
its labels and its enabled list. The enabled list is `install`, then the
`privileged` behaviors of the file. The spec has no `ssh` block, because the
controller does not connect to a host. Its `config` has the keys of `config` and
of `tracing` of the file
([The config in the cluster file](#the-config-in-the-cluster-file)).

The computer of the person often has a different OS or CPU from the host. Thus
`binaries` of the file maps `linux/amd64` or `linux/arm64` to a path. The
command takes the binary from the map, when the file has one. Else it downloads
the binary of the same release, and checks it against the `checksums.txt` of the
release. The check finds a damaged download. It does not prove who made the
release. A release thus needs no map, and a build of a branch still installs.
The owner decided this on 11 December 2026. The same binaries go to the object
store, for the upgrades that the reconciler makes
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
`osapi install --agent`, with the labels of the file. `--url` also installs
NATS. Thus a host with `controller` and no `nats` gets `--agent`. `apply` then
restarts its controller on the new build
([The NATS permissions of a new build](#the-nats-permissions-of-a-new-build)),
and the reconciler updates its config and its unit. The install restarts each
component whose binary changed. It sets the labels and the tracing in the config
file of the agent ([A second run](install.md#a-second-run)). The command reads
the config of the agent over SSH. An admission record has the hostname of an
agent, not the address of the file, so the controller cannot tell it. The second
run writes the spec again, and the reconciler upgrades and fixes each host
through its agent. A run also writes the labels in the config that the
controller signs
([The labels in the signed config](#the-labels-in-the-signed-config)). For a new
build, it signs the NATS permissions again
([The NATS permissions of a new build](#the-nats-permissions-of-a-new-build)).

`osapi cluster reset --file <file>` runs `sudo -n osapi uninstall --purge` over
SSH on each host. It does the agents first, and the host of the controller last.
It needs no controller. It skips a host with no osapi, and prints whether it
removed or skipped each host. `reset` has no default file, because it purges
each host of the file.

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
goes through the API, with its audit entry. So does the `PUT` of the config of
an agent, with the version of the config. The update of the NATS permissions
writes its local entry, `natsauth.update`. Its user is the user of the SSH
connection ([The audit trail](audit.md)).

The command makes a root span `cluster.apply`, and `reset` makes
`cluster.reset`. The SSH connection to each host is a child span `cluster.dial`.
It has `osapi.host` and `osapi.jump_hosts`, the addresses of the jump hosts. It
also has `osapi.ssh_agent`, true when the command uses the SSH agent. It is
false when no SSH agent is set, or when the SSH agent refuses to give its keys.
For a refusal, `osapi.ssh_agent_error` has the reason. Each command over SSH is
a child span `cluster.ssh`, with `osapi.host`, `osapi.command` and
`osapi.exit_code`. No span has the standard input or output. A test fails when
the join string or the admin token is an attribute. The write of the labels is a
span `cluster.agent.labels` for each host, with `osapi.host`, `osapi.agent` and
`osapi.changed`. The SDK carries the trace. The write of the spec is the child
span `cluster.spec.write`, with `osapi.cluster.revision`. The HTTP request of
the SDK is its child. The routes of the object store and of the Cluster spec
write an audit entry for each write. The write of the config of the CLI is the
child span `cluster.client.write`, with the path of the file in `osapi.path`.
The wait for the switch of a move is the child span `cluster.move`, with
`osapi.host`.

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

#### A run that moves the controller

On a host with no controller, `osapi install --url` makes one with a new key,
which no agent trusts. Thus `apply` finds the controller that works before it
changes a host. It asks the one in
[the config of the CLI](#the-config-of-the-cli), and then the one at the `url`
of the file. The first one that works decides. For the second one, `apply` reads
the fingerprint over SSH.

When there is no such config, or the controller answers 401 to its token,
`apply` makes a token over SSH and asks again. A token gets 401 after it
expires, and after a reset. `apply` makes it on a host of the file that has the
unit of the controller. The two controllers of a move have the same signing key,
so the token is good for each.

The answer of `GET /api/cluster` gets a new field, `controller`. It is the
machine ID of the host of the controller that answers. The run is a move, in one
direction or the other, when the two statements are true:

- The stored spec has that host.
- The file or the stored spec gives `controller` to a different host.

Each other run is not a move. Before `osapi install --url`, it compares the
machine ID of the host with that of the controller that works. When they are
different, it stops.

A controller of a build with no move gives no `controller` in its answer. The
run is then not a move, and it compares no machine ID. It continues when the
host with `controller` in the file has the unit of the controller. The install
of that host then brings the new build. Else the run stops, and the error says
to install the new build before the move.

When no controller works, the run continues only in these cases, which `apply`
finds over SSH:

- The host with `nats` has no unit of NATS. This is a first run, also after a
  reset.
- The file gives the two roles to one host, and that host has the unit of the
  controller, or has no agent yet. No controller answers. The config of the CLI
  names the `url` of the file, or does not exist. `osapi install --url` then
  repairs the host.
- The file gives the two roles to two hosts, and the host with `controller` has
  the unit of the controller. One example is a build that does not start. The
  run copies the build of this run to each host, and
  [restarts NATS and the controller](#the-nats-permissions-of-a-new-build). It
  makes no controller. Then it asks the controllers again, and continues when
  one works.

In each other case, the run stops before it changes a host. For example, a host
with NATS and an agent but no controller lost its controller in a move. When a
controller answers that it does not work, the error gives the `url` that it
names. Else the error says to start the controller, or to put its `url` and its
fingerprint in the config of the CLI. When its host is lost, the error names
[the way out](#a-controller-host-that-is-lost).

A run that moves the controller makes no install over SSH. It does these steps:

1. It compares the file with the stored spec. Only `controller` and `url` can be
   different. It takes each machine ID from the stored spec, so it connects to
   no host. Thus the way back also operates when the new host does not answer.
2. It writes the spec, except when it is the stored one.
3. It waits for the controller at the `url` of the file, up to five minutes.
   When that `url` is new, `apply` first reads the fingerprint over SSH on the
   host of that controller. It tries again until the install made the
   certificate. The way back before the switch has no new `url`, so it makes no
   connection. The wait ends when that controller works and the record has no
   next key of a move. When the five minutes end first, the error names NATS,
   the agents or the vault keys that the switch waits for. It also names a
   reconciler of the move that a person paused.
4. It writes the config of the CLI with the new `url` and the new fingerprint.
   The token stays, except when this run made a new one.

When a different value is also different in step 1, the run stops and names each
difference. The error also names `osapi.yaml` and the `url` of the controller
that answered. Two cluster files in one directory share that config, so the
answer can be from a different cluster. There is one exception: the file gives
`controller` to the host of the controller that works. The run is then not a
move, and the write of its spec ends the move. For example, the file no longer
has the line of a new host that is lost.

`osapi client cluster update` with the same spec moves the controller too. The
person then changes the config of the CLI.

#### The labels in the signed config

The labels that an agent applies at once come from the config that the
controller keeps for it and signs
([The config from the cluster](configuration.md#the-config-from-the-cluster)).
Thus `apply` writes the labels there too. A new host gets them on its join
token, with `--labels`, and its agent takes them at the join.

For each host that had an agent, `apply` does these steps:

1. It reads the name of the agent over SSH, with `hostname`. Two hosts with one
   name stop the run.
2. It reads the agent with `GET /api/agent/{name}`. The agent must have the name
   or an address of its host. The name of the host is the hostname or the FQDN
   of the agent. Else an address of the host, or of its name, is an address of
   an interface of the agent.
3. It reads the config with `GET /api/agent/config/{name}`. It writes the config
   with `PUT` only when its labels are not those of the file. The write keeps
   the maximum of jobs, the log level and the interval of the facts.

The agent applies the config at once, with no restart, also when its build is
the same. The read of the agent asks again up to 60 times, 2 seconds apart. It
does this while the controller does not answer or answers 5xx, as while NATS
restarts after a new build. It also does this for a 404. An agent that restarts
is not in the registry until it starts, such as after the reconcile of the
`apply` before. A different 4xx ends the read at once.

The client of the controller is the SDK, on the computer that runs `apply`. It
has the URL of the file and the admin token that `apply` makes. For an `https`
URL, it trusts only one certificate. The host of the controller reports its
fingerprint with `osapi pki cert get --name api --json` over SSH, which
`known_hosts` checks. Thus a self-signed controller works, and the computer of
the person needs no CA file. A different certificate stops the run, and so does
a 4xx other than that 404.

#### The NATS permissions of a new build

NATS signs the permissions of each role at its first start, with the build of
that time. A later build can add a subject or a bucket to a role. That change
does not reach NATS by itself, and NATS refuses the new subject or bucket. Thus
on the host with `nats`, `apply` signs them again for a new build. It uses the
same keys, so no agent joins again. The lab does the same for each build
(osapi-io/osapi-lab#94).

After the copy of the binary and before the install, `apply` reads `signed-with`
in `/var/lib/osapi/nats/pki/nats-auth`. When it names a different build, and
NATS has its keys there:

1. `sudo -n mktemp -d` makes a directory of root.
2. `osapi-nats`, which owns `nats-auth`, reads each key and `resolver.conf`.
   Root writes them into that directory, with mode 0600.
3. Root runs `osapi nats auth operator update --out <directory> --json` with
   `/etc/osapi/nats.yaml`, which the host has also after
   [a move](#the-move-of-the-controller). The command writes its audit entry
   over a connection to NATS on that host, with the `controller.creds` of
   `nats-auth`. Until osapi-io/osapi#1991 is built, it uses the config of the
   controller.
4. Root reads each file that the update names, and `osapi-nats` writes it into
   `nats-auth`.
5. Root removes the directory, also after an error.

The install then restarts NATS and the controller on the new binary, and copies
the new credentials of the controller. No install does this when the two are on
two hosts. Then `apply` does these steps over SSH at each run, after the
installs and before the write of the spec:

1. It compares each copy on the host of the controller with the file in
   `nats-auth`, by the SHA-256. It writes each copy that is different. The copy
   gets the owner and the mode that the install gives it
   ([What the controller takes from NATS](least-privilege.md#what-the-controller-takes-from-nats)).
2. It restarts the unit of NATS, and then each unit of the controller on a host
   of the file. It does this when the run signed the permissions or wrote a
   copy, or when no controller works. NATS is first, because it makes the
   buckets of a new build at its start.

Thus a run with the same build also corrects old copies, such as after
`osapi client cluster update` upgraded the two.

After these steps, `osapi-nats` writes the SHA-256 of the build to
`signed-with`. A run that stops after the copy of the binary and before this
write signs at its next run. Each read and write in `nats-auth` runs as
`osapi-nats`. A new host has no keys before its install, so `apply` only writes
`signed-with`.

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
```

`apply` checks the keys with `clusterspec.KeyProblems`, as the route does,
before it connects to a host. Each run writes the spec from the file. Thus a key
that only `osapi client cluster update` set goes at the next `apply`.

The `tracing` of the file goes in `config` of the spec too, as the
`telemetry.tracing` keys of each component. The values are those that the
install wrote. The reconciler writes each config from the spec, so without these
keys its first run removes the tracing. `apply` refuses a `telemetry.tracing`
key in `config` when the file also has `tracing`, so each value has one source.

The install of `apply` does not set the keys of `config`. A component gets them
at the first reconcile of its host. The install keeps a config of NATS or of the
controller that is there, and adds no key to it
([A second run](install.md#a-second-run)). Thus a key that NATS or the
controller needs at its first start goes in `/etc/osapi/nats.yaml` or
`/etc/osapi/controller.yaml` before the first `apply`. That file also has each
key that the install writes. The key goes in `config` too, because the
reconciler writes the config from the spec.

A certificate of the operator for NATS is such a key, although NATS starts
without it. A cluster that gets it only from `config` stops at the first
reconcile. The controller and the agents trust the certificate that NATS made at
its first start, and refuse the next one. Before the first `apply`:

- `/etc/osapi/nats.yaml` has `nats.server.tls.cert_file` and
  `nats.server.tls.key_file`, as `config` has them. The user `osapi-nats` can
  read the key.
- `/etc/osapi/controller.yaml` has `controller.nats.urls`, with a host that the
  certificate names. The certificate also names the host of `url` in the cluster
  file, because the agents dial that host. For a CA that the system does not
  trust, this file has `controller.nats.tls.ca_file` too. `config` refuses these
  keys, and the reconciler keeps those of the host.

A new host has no config of the agent before the first `apply`. `apply` gives no
join token to a host that has `/etc/osapi/osapi.yaml`. The install refuses a
config of the agent with no join string and no NATS settings of its own
([A second run](install.md#a-second-run)). Thus an agent gets its keys of
`config` only at the first reconcile.

#### What a user learns without the source

`osapi cluster apply` and `osapi cluster reset` are commands of the binary, so
`osapi help --json` lists them with their flags. The doc of `--file` names each
key of the cluster file, and `osapi config list` has
`controller.client.tls.fingerprint`. The `osapi-operations` skill names them in
`references/components.md`, which tells how the components run together or
apart. The reference gives their `--json` use and links their docs pages. The
test of osapi-io/osapi#1473 fails a command group that no skill names.

## Which loops move

Each loop moves in its own change:

| Loop                  | Is                                                                                                                                                                                                                                                                                                                                                                   |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Condition watcher     | built: the `conditions` reconciler of each component in the registry, in the leader only, with an `Every(10m)` source. A record in the `reconcile` bucket keeps what it sent, so a new leader sends nothing again (osapi-io/osapi#2119)                                                                                                                              |
| Stale machine cleanup | built: the `stale-machine` reconciler of each admitted machine, in the leader only, with a requeue at its deadline. It deletes nothing when `pki.delete_after` is not above zero ([Admission](admission.md#machines-that-stop-reporting), osapi-io/osapi#2120)                                                                                                       |
| NATS user revocation  | built: the `revocation` reconciler, in [Revocation](agent-join.md#revocation)                                                                                                                                                                                                                                                                                        |
| Controller key        | built: the `controller-key` reconciler, in mode `each`, because the key files are on the host of each controller. Its one key, `tick`, comes from an `Every(10s)` source, because the resync of the framework is one minute at the least (osapi-io/osapi#2122)                                                                                                       |
| NATS certificate      | built: the `nats-cert` reconciler, in the leader only. It watches the record and the offer of NATS in the state bucket, with an `Every(10s)` source for the grace period (osapi-io/osapi#2259). Each step is a span `nats_cert.step` with `osapi.nats_cert.switched` ([The rotation](agent-join.md#a-rotation-of-the-nats-servers-certificate), osapi-io/osapi#2123) |
| Pending confirm       | built: the `pending-confirm` reconciler of the marker of each pending change, which the agent writes. It runs in the leader only, with 32 workers ([Pending changes](pending-changes.md#audit-and-spans), osapi-io/osapi#2124)                                                                                                                                       |
| Hostname follow       | built: the `hostname` reconciler, which renames the record of each admitted machine to the hostname of its signed registration                                                                                                                                                                                                                                       |
| Key cache             | built: the `keycache` reconciler, in mode `each`, because each controller keeps the records of the admitted machines in memory. It watches `accepted.>` in the enrollment bucket, and drops the cached record of each machine whose record changes or goes. The next lookup reads the bucket again (osapi-io/osapi#2125)                                             |

Thus each controller forgets the key of a removed agent, also when a different
controller removed it. A drop of a record that the cache had writes the audit
entry `agent.key.forget`, of the actor `reconciler`. Its user is
`reconciler:keycache`, and its target is the machine ID. It is in a span
`keycache.forget`, under the span of the reconcile. The cache is empty at the
start of a controller. Thus the first pass of the watch has nothing to drop, and
the start does not wait for it. The owner decided this on 12 December 2026.
`admission.Watcher.ForgetAgentKey` drops the record, and reports whether the
cache had it. A test runs two watchers on one bucket: a removal and a rename on
one reach the cache of the other.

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
log and trace a loop. The owner decided this on 19 December 2026. These loops
move to the framework, each in mode `each`:

| Reconciler                | Process      | Runs                                                 | Keeps                                                                        |
| ------------------------- | ------------ | ---------------------------------------------------- | ---------------------------------------------------------------------------- |
| `enrollment-requests`     | `controller` | each 10 seconds                                      | the subscription to the enrollment requests                                  |
| `join-requests`           | `controller` | each 10 seconds                                      | the subscription to the joins over NATS                                      |
| `renew-requests`          | `controller` | each 10 seconds, in operator mode                    | the subscription to the renewals of a NATS user                              |
| `rotate-requests`         | `controller` | each 10 seconds                                      | the subscription to the key rotations of agents                              |
| `auth-callout`            | `controller` | each 10 seconds, when the config has the callout     | the connection and the subscription of the auth callout                      |
| `health-metrics`          | `controller` | each 15 seconds                                      | the cache of the metrics that the health endpoint reads                      |
| `controller-heartbeat`    | `controller` | each 10 seconds                                      | the registration of the controller                                           |
| `nats-heartbeat`          | `nats`       | each 10 seconds                                      | the registration of the NATS server                                          |
| `nats-follow`             | `nats`       | at a change of the controller's key, each 10 seconds | the key of the controller that NATS trusts, and the certificate of NATS      |
| `controller-key-requests` | `nats`       | each 10 seconds                                      | the subscription to the key that a controller on a different host sends      |
| `agent-heartbeat`         | `agent`      | each 10 seconds                                      | the registration of the agent, and the time that it last reported            |
| `agent-follow`            | `agent`      | each 10 seconds                                      | the key of the controller and the certificate of NATS that the agent trusts  |
| `agent-config`            | `agent`      | each 10 seconds                                      | the drain state, the signed config, and the keys of the agent from its files |
| `agent-enroll`            | `agent`      | each 10 seconds, while the agent is pending          | the subscription to the answer of the enrollment, and the request            |
| `agent-facts`             | `agent`      | at the interval of the facts                         | the facts of the host                                                        |
| `agent-pending`           | `agent`      | each 5 seconds                                       | the report of each pending change and each rescue                            |
| `agent-renew`             | `agent`      | each minute                                          | the JWT of the NATS user of the agent                                        |

The heartbeat of the agent does the work of `agent-follow`, `agent-config` and
the request of `agent-enroll` today. Each one becomes a loop, so a slow read of
NATS in one of them does not hold the registration. A loop that changes what the
registration has, such as the drain state, wakes `agent-heartbeat`.

`background` starts the request handlers today. When a handler stops, it logs
the error and starts nothing again. `background` goes when these loops moved. It
also loads the record of the controller's key one time. That load becomes the
first step of the `controller-key` reconciler, which tries it again after an
error.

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
error of the connection, and `nats-client` only logs it. Thus `nats-client` gets
a method that gives the refusal of a subject since its last subscribe. The
reconcile takes a refusal as an error.

`controller-key-requests` and `agent-enroll` keep their subscriptions in the
same way. `agent-enroll` subscribes before it sends the request, so the answer
finds the subscription.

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
  definition has `Resync(0)`, and a new source, `Once()`, which puts the key
  `tick` in the queue one time, at the start. A new interval wakes the loop.

#### A heartbeat does not wait

A late heartbeat shows a healthy host as unreachable. Thus a heartbeat does not
wait for other work of the framework:

- **A different loop.** Each reconciler has its own queue and its own worker.
- **A lease.** Mode `each` has none.
- **A pause.** The heartbeats, the request handlers and `controller-key` have
  `reconciler.NoPause()`, and the route answers 400 to a pause. A controller
  that starts while `controller-key` is paused would not load the record of its
  key. A handler that is paused would continue to answer, so a pause of it has
  no meaning.
- **The backoff.** The source puts the key in the queue each 10 seconds, also
  when the key waits for its backoff. With a registry TTL of 30 seconds, one
  write that fails does not remove the registration.

When a process stops, it calls `Manager.Stop` first. This new method ends the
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
