# Reconcilers

A reconciler is a loop in the controller that makes the observed state of osapi
equal to a desired state. It reads the two and finds each difference. It fixes a
difference with ordinary work: a write to a bucket, or a job that runs a
behavior on an agent. osapi has the same pattern as the controllers of
Kubernetes. The controller is the operator of osapi, as
`kube-controller-manager` is of Kubernetes. This page is the design of
osapi-io/osapi#1956. Nothing of it is built yet.

## Why a framework

The controller runs these eight loops that keep a state, each one written by
hand. Each loop starts from `newController` in
`internal/controller/controller.go`. Each one has its own way to watch, to retry
and to stop:

| Loop                  | Package                            | Watches                          |
| --------------------- | ---------------------------------- | -------------------------------- |
| Condition watcher     | `internal/controller/notify`       | the registry bucket              |
| Stale machine cleanup | `internal/controller/admission`    | a timer of 1 minute              |
| NATS user revocation  | `internal/natsrevoke`              | a timer, and `natsrevoked.>`     |
| Controller key        | `internal/controller/keyrotation`  | a timer of 10 seconds            |
| NATS certificate      | `internal/controller/certrotation` | a timer of 10 seconds            |
| Pending confirm       | `internal/job/client`              | `responses.>` in the jobs bucket |
| Hostname follow       | `internal/job/client`              | `agents.>` in the registry       |
| Enrollment watcher    | `internal/controller/admission`    | the enrollment bucket            |

These faults are common to them:

- `background` logs the error of a loop that stops, and starts nothing again.
  The pending confirm and the hostname follow do not watch again when the watch
  closes.
- No loop has a leader. Each loop runs in each controller process, and two
  controllers do the same work two times. Only a few writes have a guard: the
  audit of a rolled-back job, and the state of the NATS certificate, which
  `KVCreate` makes one time.
- A person cannot see a loop. No command lists the loops or tells what each one
  did last.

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
- **Two holders.** A holder that stalls for more than 15 seconds can run for a
  short time beside the next holder. Thus each fix must be safe to run two
  times. A behavior is: its check finds that the change is done, and makes no
  change.
- **Status.** After each reconcile, the framework writes the result of the key:
  the time, done or the error, and the count of retries. It writes the status of
  the reconciler: the leader, the queue length and the last error.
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

Each command has a permission, as the other commands of `osapi client` have. The
UI has a Reconcilers page with the same status and the same three actions.

## Cluster, the first new reconciler

Cluster owns the hosts of an osapi install, and what each host runs. Its desired
state is a `cluster.yaml` that `osapi cluster apply -f` puts in a bucket. The
file names each host, its roles (`nats`, `controller` and `agent`), its labels,
the version of osapi, and the behaviors of its enabled list. The format is part
of osapi-io/osapi#1955.

Cluster works only through an agent. A host with no agent has no path for a job,
and no key for a sealed secret. Thus a new host gets its first agent from
outside the controller: `sudo osapi install --agent` with the agent join, which
a person runs, or which `osapi cluster apply` runs over SSH
(osapi-io/osapi#1955).

After that, the reconcile of a host reads what its agent reports, and fixes each
role that is missing. Today the `install` behavior is `behavior.Local`: it has
no route and no job, and runs as root in the process of a command. The agent is
not root. Thus osapi-io/osapi#1954 makes the role steps of `install` a served
behavior that the agent runs through the privileged broker, as the other root
steps run. The controller sends the credentials of NATS to a new controller
host. It seals them to the key of its agent, as it seals the secrets of a job
([Secrets](secrets.md)). This is the install on two hosts of
osapi-io/osapi#1991.

An upgrade of the agent restarts the agent that runs the job, so the result of
the job can be lost. The reconcile does not depend on that result. The upgrade
job replaces the binary and starts the restart after it answers. The next
reconcile of the host reads the version that the new agent reports, and finds
the difference fixed or not.

`osapi install` is the Cluster reconciler too. On the first host no controller
runs. Thus `sudo osapi install` runs the reconcile of its own host one time, in
its own process, with the desired state from its flags. Then the controller
adopts the host, and reconciles it as each other host. This is how
[Install osapi on a host](install.md) will change. Kubernetes has the same
split: `kubeadm init` makes the first control plane, and the controllers manage
it after that.

## Which loops move

Each loop moves in its own change, after the framework and Cluster:

| Loop                  | Becomes                                                                                                                                                                                                                                               |
| --------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Condition watcher     | a reconciler of each agent's conditions. The time of the last notification goes in the status, not in memory, so a new leader does not send each notification again                                                                                   |
| Stale machine cleanup | a reconciler of each machine, with a requeue at its deadline. It runs only when `pki.delete_after` is above zero, as today                                                                                                                            |
| NATS user revocation  | a reconciler of the revocation list in `each` mode, with one key, `tick`, each minute. Only a controller with the account JWT file can send, so a leader could send nothing. One send has the whole list, so the server gets it again after a restart |
| Controller key        | a reconciler of the key state, with a resync of 10 seconds                                                                                                                                                                                            |
| NATS certificate      | a reconciler of the certificate state, with the same resync                                                                                                                                                                                           |
| Pending confirm       | a reconciler of each pending response. The request path puts the key in the queue and does not confirm it itself, so one controller confirms each response                                                                                            |
| Hostname follow       | a reconciler of each agent's registration                                                                                                                                                                                                             |
| Enrollment watcher    | a reconciler in `each` mode, because each controller keeps the agent keys in memory (`SetAgentKeyStore`)                                                                                                                                              |

Some loops stay as they are, because they answer a request and keep no desired
state. These are the handlers of the enrollment request, the join, the renew,
the rotate and the auth callout. The heartbeat and the refresh of the health
metrics stay too. Each is a timer of one process, not a state of osapi.

## What this page does not cover

- The format of `cluster.yaml`: osapi-io/osapi#1955.
- A reconciler from an extension. The DSL makes it possible, but an extension
  has no way to add code to the controller yet (osapi-io/osapi#1928).
- Workflows: [Workflows](workflows.md) are ordered calls that a person starts. A
  reconciler starts itself.
