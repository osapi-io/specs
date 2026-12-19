# Reconcilers

A reconciler is a loop in the controller that makes the observed state of osapi
equal to a desired state. It reads the two and finds each difference. It fixes a
difference with ordinary work: a write to a bucket, or a job that runs a
behavior on an agent. The pattern of osapi is the same as the pattern of the
controllers of Kubernetes. The controller is the operator of osapi, as
`kube-controller-manager` is of Kubernetes. osapi-io/osapi#1956 is the design.

The framework, the reconciler DSL, `osapi client reconciler`,
[the Reconcilers page](ui.md#the-reconcilers-page) of the UI and nine
reconcilers are built. The reconcilers are `hostname`, `revocation`,
`conditions`, `stale-machine`, `controller-key`, `pending-confirm`, `nats-cert`,
`keycache` and `cluster`. The install of NATS and the controller on two hosts
(osapi-io/osapi#1991) is not built.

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

The framework is the package `internal/reconciler`. It runs in the controller
process.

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
  the time, done or the error, and the count of retries. It writes the status of
  the reconciler: the leader, the queue length and the last error. A runner also
  writes its status at each renew of a lease, every 5 seconds.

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
  controller ends, and waits for the reconcile that runs.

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
- The dev skill `build-a-reconciler` tells when a loop is a reconciler and when
  it is a request handler. It sends an agent to `spec get` and `validate`.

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
state is the spec that `osapi cluster apply --file` puts in a bucket of the
controller (osapi-io/osapi#1956). The spec names each host, its roles (`nats`,
`controller` and `agent`), its labels, the version of osapi, and the behaviors
of its enabled list. [osapi cluster apply](#osapi-cluster-apply) shows the file.

Cluster works only through an agent. A host with no agent has no path for a job,
and no key for a sealed secret. Thus a new host gets its first agent from
outside the controller. A person runs `sudo osapi install --agent` with the
agent join, or `osapi cluster apply` runs it over SSH. An external host is the
exception. It runs NATS and the controller itself, such as a Mac under launchd,
and Cluster skips it.

After that, the reconcile of a host reads what its agent reports. It fixes each
role that is missing and each version that is not the version of the spec. It
runs the `install` behavior on the agent of the host, as a job
([Through the controller](install.md#through-the-controller)). The controller
seals the credentials of NATS to the key of the agent of a new controller host.
This is the install on two hosts of osapi-io/osapi#1991.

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
config:
  agent:
    agent.max_jobs: "8"
  controller:
    controller.api.job_timeout: 5m
```

- `url` is where a person reaches the controller.
- `version` is the version of osapi on each host. It is the version that the
  binary of `osapi cluster apply` reports, and that each agent reports. A
  release has no `v`, such as `0.3.0`. A build of a branch has a Go
  pseudo-version, such as `v0.3.1-0.20261212000000-0123456789ab`.
- `binaries` names the binary of each platform in the object store, with its
  SHA-256. A platform with no entry gets no upgrade.
- Each host has its address, its machine ID, its roles, its labels and its
  enabled list. The machine ID connects the host to its agent.
- A host can be `external`: the host of NATS and the controller runs osapi
  itself, such as a Mac under launchd. It has no agent, no machine ID and no
  enabled list, and the reconciler skips it. The owner decided this on 12
  December 2026 (osapi-io/osapi#1956).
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
- Each host has a unique address. Each host that is not external has a unique
  machine ID of 32 hex digits.
- Each host that is not external has the role `agent`, because the reconciler
  works only through an agent. The roles are `nats`, `controller` and `agent`.
- An external host has the roles `nats` and `controller`, with no machine ID and
  no `enabled`. Then `config` has no keys of `controller` or `nats`, because
  nothing writes them there.
- One host has `controller` and one host has `nats`. The two roles can be on the
  same host.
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
- **Sources.** A change of the key `spec` puts the machine ID of each host with
  an agent in the queue. An admission, the key `accepted.<machine-id>` of the
  enrollment bucket, puts its machine ID in the queue. A resync runs each key
  each hour. The registry is not a source: an agent writes it at each heartbeat,
  each 10 seconds.
- **Mode and workers.** `leader`, with 4 workers. A job holds a worker up to the
  job timeout.
- **Permissions.** The principal `reconciler:cluster` has `install:write`, and
  nothing else.

The framework gets three additions for this reconciler:

- `reconciler.WatchKeys(bucket, pattern, keys)` is a watch that maps a changed
  key, with its value, to the keys that it puts in the queue. The key `spec`
  maps to the machine ID of each host with an agent, and `accepted.<id>` maps to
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
   An external host has no machine ID, so no key names it.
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

### Audit and spans

- The middleware of the API writes the entry of each request: `GetCluster` and
  `PutCluster`, with the user of the token. The body of a `PUT` is a form and
  not JSON. Thus its summary has only the content type and the size of the form,
  such as `[multipart/form-data, 436 bytes]`. It has no value of the spec
  ([Redaction](audit.md#redaction-is-a-denylist-and-that-is-the-thing-to-watch)).
- `Fix` writes the entry of each run of `install update`, with the principal
  `reconciler:cluster` and the machine ID as the target.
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
each host needs.

### The decisions of the owner

The owner decided these on 12 December 2026:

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
7. **A host that leaves the spec** keeps what it runs. A removal that the
   reconciler starts needs its own design.
8. **`cluster:read` goes to each role that has `reconciler:read`.** The spec has
   no secret.

### osapi cluster apply

osapi-io/osapi#2266 built the bootstrap over SSH, osapi-io/osapi#2269 the
binaries for another OS or CPU, and osapi-io/osapi#2267 the write of the spec.
`osapi cluster apply --file <file>` puts an agent on each host of the file that
has none, over SSH. Then it writes the spec to the controller. SSH is the path
only before a host has an agent. After that, the reconciler works through the
agent. The model is k0sctl.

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

The command runs on the computer of a person, in this order:

1. It validates the file before it connects to a host. One host has
   `controller`, and until osapi-io/osapi#1991 is built, it also has `nats`. No
   other host has `nats`, each host that is not external has `agent`, and no
   address is there two times. A key that the file does not know is refused.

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

9. It prints the URL, the admin token and the revision of the spec.

The spec has the URL, the version of this binary as it reports it, and the
binary of each platform. Each host has its address, its machine ID, its roles,
its labels and its enabled list. The enabled list is `install`, then the
`privileged` behaviors of the file. An external host has its roles, and no
machine ID and no enabled list. The spec has no `ssh` block, because the
controller does not connect to a host. It has no `config`
([Three parts that are not built](#three-parts-that-are-not-built)).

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
`osapi install` again with no join token. That is `osapi install --url` on the
host of the controller, and `osapi install --agent` with the labels of the file
on each other host. The install restarts each component whose binary changed. It
sets the labels and the tracing in the config file of the agent
([A second run](install.md#a-second-run)). The command reads the config of the
agent over SSH. An admission record has the hostname of an agent, not the
address of the file, so the controller cannot tell it. The second run writes the
spec again, and the reconciler upgrades and fixes each host through its agent. A
run also writes the labels in the config that the controller signs
([The labels in the signed config](#the-labels-in-the-signed-config)). For a new
build, it signs the NATS permissions again
([The NATS permissions of a new build](#the-nats-permissions-of-a-new-build)).

A host of the file can have `external`, with the absolute paths of its binary
and of the config of its controller. The paths are on the computer that runs
`apply`. Only the host of the controller can have `external`. The hub of the lab
is such a host. It is a Mac, where launchd runs NATS and the controller.
`osapi install` runs only on Linux with systemd.

```yaml
  - address: hub.example.com
    roles: [nats, controller]
    external: { binary: /opt/osapi/bin/osapi, config: /opt/osapi/hub.yaml }
```

`apply` installs nothing on an external host, and does not connect to it. It
runs the commands of that host on its own computer, with `sh -c`, with no SSH
and no `sudo`. It makes the admin token and each join token with that binary and
that config. It also reads the certificate of the API there. The host needs no
agent. In the spec, the host is `external: true`. The owner decided this in
osapi-io/osapi#1956.

Thus one `ssh` user of the file reaches each other host, such as `admin` on each
VM of the lab. `apply` reaches the URL of the controller from its own computer.
`localShell` is the shell of that computer. It gives the output and the exit
code of a command as a shell over SSH gives them. It runs `sh -c` through
`internal/exec`, so a command gets its timeout and its log. The log has the
command line and not the output, so it holds no token. A command of an external
host has no standard input.

`osapi cluster reset --file <file>` runs `sudo -n osapi uninstall --purge` over
SSH on each host. It does the agents first, and the host of the controller last.
It needs no controller. It skips a host with no osapi, and an external host,
with no connection. It prints whether it removed or skipped each host.

The flag is `--file`, because `-f` is `--osapi-file` of the root. `cluster` is a
root word of `command.RootGroups`, and `apply` and `reset` are in
`command.Actions` ([The CLI](cli.md)).

The command takes no other SSH library. `k0sproject/rig` gives more than the
command needs, and `x/crypto/ssh` already runs a command with a standard input.

The command writes no audit entry for its SSH steps, as `osapi install` writes
none. The controller of the first host does not run yet. Also, the command has
no connection to an audit log on the computer of the person. The controller
records each new host when its agent joins, in the entries of the admission. The
write of the spec goes through the API, with its audit entry. So does the `PUT`
of the config of an agent, with the version of the config. The update of the
NATS permissions writes its local entry, `natsauth.update`. Its user is the user
of the SSH connection ([The audit trail](audit.md)).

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
write an audit entry for each write.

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
restarts after a new build. A 4xx ends it at once.

The client of the controller is the SDK, with the URL of the file and the admin
token that `apply` makes. For an `https` URL, it trusts only one certificate.
The host of the controller reports its fingerprint with
`osapi pki cert get --name api --json` over SSH, which `known_hosts` checks. An
external host reports it on the computer that runs `apply`. Thus a self-signed
controller works, and the computer of the person needs no CA file. A different
certificate stops the run, and so does a 4xx.

#### The NATS permissions of a new build

NATS signs the permissions of each role at its first start, with the build of
that time. A later build can add a subject or a bucket to a role. That change
does not reach NATS by itself, and NATS refuses the new subject or bucket. Thus
on the host of the controller, `apply` signs them again for a new build. It uses
the same keys, so no agent joins again. The lab does the same for each build
(osapi-io/osapi-lab#94).

After the copy of the binary and before the install, `apply` reads `signed-with`
in `/var/lib/osapi/nats/pki/nats-auth`. When it names a different build, and
NATS has its keys there:

1. `sudo -n mktemp -d` makes a directory of root.
2. `osapi-nats`, which owns `nats-auth`, reads each key and `resolver.conf`.
   Root writes them into that directory, with mode 0600.
3. Root runs `osapi nats auth operator update --out <directory> --json` with the
   config of the controller. Thus the command writes its audit entry through the
   connection of the controller to NATS.
4. Root reads each file that the update names, and `osapi-nats` writes it into
   `nats-auth`.
5. Root removes the directory, also after an error.

The install then restarts NATS and the controller on the new binary, and copies
the new credentials of the controller. After the install, `osapi-nats` writes
the SHA-256 of the build to `signed-with`. A run that stops between the copy and
the install signs at its next run. Each read and write in `nats-auth` runs as
`osapi-nats`. A new host has no keys before its install, so `apply` only writes
`signed-with`. An external host signs itself, as the lab does.

#### Three parts that are not built

osapi-io/osapi#1955 builds these three parts. The design of
[the hub VM of the lab](../osapi-lab/README.md#on-the-hub) needs each one.

**The client config.** `apply` writes the config of the CLI, so that the next
`osapi client` command reaches the new controller. The file is `osapi.yaml` in
the directory of the cluster file:

```yaml
controller:
  client:
    url: https://ops.example.com
    tls: { fingerprint: "SHA256:<64 hex digits>" }
    security: { bearer_token: <the admin token> }
```

`fingerprint` is a new key. With it, the client trusts only the certificate that
has this fingerprint, and does not read the roots or `ca_file`. Thus a
self-signed controller needs no CA file on the computer of the person. The cost
is that a new certificate of the API needs a new run of `apply`.

`apply` already reads the fingerprint from the host of the controller, for its
own connection. The file has the mode 0600, because it has the admin token. A
file that is there keeps its other keys. The write is the span
`cluster.client.write`, with the path of the file and no token. It writes no
audit entry, as the SSH steps write none.

**The tracing in the Cluster spec.** Each install gets the `tracing` of the
file, but the spec does not have it. The reconciler writes each config from the
spec, so its first run removes the tracing. With this part, `apply` puts the
tracing in `config` of the spec, as the `telemetry.tracing` keys of each
component. The values are those that the install wrote. Thus the first reconcile
changes no file.

**A `config` in the cluster file.** It has the form of `config` in
[the Cluster spec](#the-cluster-spec), and `apply` puts it in the spec:

```yaml
config:
  nats:
    nats.server.metrics.enabled: false
  controller:
    controller.pki.delete_after: 24h
```

`apply` checks the keys with `clusterspec.KeyProblems`, as the route does,
before it connects to a host. It refuses a `telemetry.tracing` key when the file
also has `tracing`, so each value has one source.

The install of `apply` does not set these keys. A component gets them at the
first reconcile of its host. The install keeps a config of NATS or of the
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
join token to a host that has `/etc/osapi/agent.yaml`, and the install refuses a
config of the agent with no join string. Thus an agent gets its keys of `config`
only at the first reconcile.

The doc of `--file`, the reference of the config and the `osapi-operations`
skill name each part in the change that builds it.

#### What a user learns without the source

`osapi cluster apply` and `osapi cluster reset` are commands of the binary, so
`osapi help --json` lists them with their flags. The `osapi-operations` skill
names them in `references/components.md`, which tells how the components run
together or apart. The reference gives their `--json` use and links their docs
pages. The test of osapi-io/osapi#1473 fails a command group that no skill
names.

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

Some loops stay as they are, because they answer a request and keep no desired
state. These are the handlers of the enrollment request, the join, the renew,
the rotate and the auth callout. The heartbeat and the refresh of the health
metrics stay too. Each is a timer of one process, not a state of osapi.

## What this page does not cover

- A reconciler from an extension. The DSL makes it possible, but an extension
  has no way to add code to the controller yet (osapi-io/osapi#1928).
- Workflows: [Workflows](workflows.md) are ordered calls that a person starts. A
  reconciler starts itself.
