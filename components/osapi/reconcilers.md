# Reconcilers

A reconciler is a loop in the controller that makes the observed state of osapi
equal to a desired state. It reads the two and finds each difference. It fixes a
difference with ordinary work: a write to a bucket, or a job that runs a
behavior on an agent. osapi has the same pattern as the controllers of
Kubernetes. The controller is the operator of osapi, as
`kube-controller-manager` is of Kubernetes. This page is the design of
osapi-io/osapi#1956. Nothing of it is built yet.

## Why a framework

The controller runs these seven loops that keep a state, each one written by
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

These faults are common to them:

- `background` logs the error of a loop that stops, and starts nothing again.
  The pending confirm and the hostname follow do not watch again when the watch
  closes.
- No loop has a lock. Each loop runs in each controller process. Two controllers
  do the same work two times. Only the audit of a rolled-back job has a guard: a
  key that only one controller can make.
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
- **Leader.** Whether only one controller runs it. The default is yes.

Reconcile is level-triggered, as in Kubernetes. It does not act on the content
of an event. It reads the current state each time. Thus a lost event, a second
event or a restart does not give a wrong result. The next reconcile of the key
fixes it.

A fix that changes a host is a job. Reconcile calls `dispatch.Run` with a
behavior, as the API does. Thus each fix has the checks of its behavior, its
chain record and its audit entry.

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
- **The lock.** A reconciler with a leader runs only in the controller that
  holds its lease. The lease is a key in the state bucket, which the holder
  updates each 5 seconds and which expires after 15. Another controller takes
  the lease when it expires.
- **Status.** After each reconcile, the framework writes the result of the key:
  the time, done or the error, and the count of retries. It writes the status of
  the reconciler in the state bucket: the leader, the queue length and the last
  error.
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

`osapi client reconciler list` and `get --name <name>` show the status of each
reconciler from the state bucket. The UI shows the same status.

## Cluster, the first new reconciler

Cluster owns the hosts of an osapi install, and what each host runs. Its desired
state is a `cluster.yaml` that `osapi cluster apply -f` puts in a bucket. The
file names each host, its roles (`nats`, `controller` and `agent`), its labels,
the version of osapi, and the behaviors of its enabled list. The format is part
of osapi-io/osapi#1955.

The reconcile of a host reads what the agent of the host reports. It runs the
`install` behavior on the agent for a missing role. It runs the `uninstall`
behavior for a removed host, and an upgrade for a binary of a different version.
The controller sends the credentials of NATS to a new controller host. It seals
them to the key of the agent of that host, as it seals the secrets of a job
([Secrets](secrets.md)). This is the install on two hosts of
osapi-io/osapi#1991.

`osapi install` is the Cluster reconciler too. On the first host no controller
runs. Thus `sudo osapi install` runs the reconcile of its own host one time, in
its own process, with the desired state from its flags. Then the controller
adopts the host, and reconciles it as each other host. This is how
[Install osapi on a host](install.md) will change. Kubernetes has the same
split: `kubeadm init` makes the first control plane, and the controllers manage
it after that.

## Which loops move

Each loop moves in its own change, after the framework and Cluster:

| Loop                  | Becomes                                                      |
| --------------------- | ------------------------------------------------------------ |
| Condition watcher     | a reconciler of each agent's conditions                      |
| Stale machine cleanup | a reconciler of each machine, with a requeue at its deadline |
| NATS user revocation  | a reconciler of the revocation list                          |
| Controller key        | a reconciler of the key state, with a resync of 10 seconds   |
| NATS certificate      | a reconciler of the certificate state, with the same resync  |
| Pending confirm       | a reconciler of each pending response                        |
| Hostname follow       | a reconciler of each agent's registration                    |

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
