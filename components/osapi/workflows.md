# Workflows

This page is the design of workflows and of declared state in the target of
[osapi-io/osapi#2526](https://github.com/osapi-io/osapi/issues/2526). Nobody
built it yet. The phase R4 builds declared state, and the phase R6 builds
workflows and schedules. When a part is built, its text moves to the page of its
subject, and this page loses it.

A workflow is a procedure: an ordered set of steps that runs one time, on a
schedule or on dispatch. Declared state is not a workflow. An object with a
selector declares state, and the state reconciler keeps it in place
([ADR 0087](../../adr/0087-declared-state-has-a-selector.md)). Kubernetes keeps
the same line: a DaemonSet holds state, and a Job runs a procedure.

## Declared state

Each host-state object and each Unit has a selector. The selector is labels,
pools or a CEL expression on facts:

```yaml
kind: File
metadata:
  name: motd
spec:
  selector: {tier: front}   # the hosts that the object applies to
  # the fields of the File kind
```

The state reconciler keeps each object in place on each host that its selector
names. It uses the one rollout, with its batches and its disruption budget
([ADR 0090](../../adr/0090-one-rollout-with-a-budget.md)). A new host with the
label gets the object. The status of the object shows the drift.

- Allocations. An Allocation is one record for each object or Workflow on each
  Host. It tells why a host is in its state.
- One claim for each item. Each host kind names its identity key: the path of a
  file, or the name of a package or of a unit. The state reconciler refuses a
  second claim on the same key on a host. The two objects get a `Conflict`
  condition, as Puppet refuses a duplicate declaration.
- No order between objects. A Unit that names a file or a package waits, with a
  condition, until they are Ready on that host.
- A direct write is refused. A write to an item that a declared object manages
  is refused, unless it is forced. The timeline records a forced write.

## A workflow

A Workflow is a graph of steps. A step is a method of a kind, an operation or a
nested Workflow.

- A step has typed outputs. A later step reads them through a CEL expression.
- `dependsOn` names a step and its result: succeeded, failed or completed. Thus
  the error handling and the cleanup are declared, not coded.
- `forEach` runs a step for each item of a list.
- An approval gate suspends a run until a person approves it.
- An assertion has a severity. It reports drift, and the run continues.

The outputs of each run are versioned data with a lifetime. CEL reads the
outputs of the last run, as `data.latest` of swamp does.

```yaml
kind: Workflow
metadata:
  name: web-tuning
spec:
  selector: {role: web}
  steps:
    - id: forwarding
      run: sysctl.apply
      with: {key: net.ipv4.ip_forward, value: "1"}
    - id: restart
      run: service.restart
      with: {name: nginx}
      dependsOn: {forwarding: succeeded}
      when: steps.forwarding.outputs.changed   # CEL
```

The design step of R6 fixes the names of the fields. The shape above is the
design: a selector, steps with typed outputs, `dependsOn` and CEL.

### The modes

| Mode       | A run starts                                                                                           |
| ---------- | ------------------------------------------------------------------------------------------------------ |
| `run`      | one time, when a person applies it                                                                     |
| `schedule` | at the times of a cron expression in the controller, with a time zone, no overlap and a start deadline |
| `dispatch` | on demand, with inputs                                                                                 |

The schedule reconciler starts the runs of each scheduled Workflow. A timer on
one host stays a systemd timer ([ADR 0012](../../adr/0012-systemd-timers.md)). A
Workflow schedule is for work across the fleet.

## Where a run runs

The workflow reconciler of the controller runs each run. The state of a run is
in the store, so a run continues after a restart of a controller, or on a
different controller. A run does not stop when the person closes the laptop.

Each step is a call through the job queue module, with its permission, its audit
entry and its spans, as each other call has. Each step obeys the disruption
budget. A dangerous step, such as exec or reboot, needs the signature of its
requester. An AI agent asks a person for it through an Approval
([ADR 0094](../../adr/0094-a-root-key-signs-members-and-policy.md)).

A step that is a method of a host kind reports `changed`. A second run of the
same Workflow reports `changed: false` on each host, because each write is
idempotent. A `changed: true` on a later run is drift.

## A workflow is a kind

A workflow is a kind like any other
([ADR 0088](../../adr/0088-a-workflow-is-a-kind.md)). A person writes it as a
YAML manifest, or in Go with the `Workflow` type that osapi generates into its
SDK. Then the person applies it. There is no separate builder and no other name.

- The Workflow kind gets the typed results, the guards and the retries of
  osapi-orchestrator. The organization archives osapi-orchestrator in R6.
- The rollout is one module, which the host and state reconcilers use. A canned
  Workflow can call it.
- The canned Workflows are built in. An extension can ship Workflows.
- The four ways that osapi builds ordered work today become one (REPOS-1).

## What a user sees

The Workflow kind has the verbs of each kind: `osapi get workflows`,
`osapi describe workflow <name>`, `osapi apply -f` and `osapi timeline`. The UI
keeps its own page for Workflows. The skills come from the catalog of the
binary, so the `osapi` and `osapi-sdk` skills teach the Workflow kind.

## Audit and spans

| Audit entry        | When                                                        |
| ------------------ | ----------------------------------------------------------- |
| `workflow.apply`   | a person or an AI agent applies a Workflow, through the API |
| `workflow.run`     | the workflow reconciler starts a run, and when the run ends |
| `approval.approve` | a person approves an approval gate or a dangerous step      |
| `approval.deny`    | a person denies it                                          |

Each step writes the audit entry of its call. The actor of a scheduled run is
the schedule reconciler.

| Span            | Around                                          |
| --------------- | ----------------------------------------------- |
| `workflow.run`  | each run, from its start to its result          |
| `workflow.step` | each step of a run                              |
| `schedule.tick` | each check of the schedule reconciler for a run |

No value of a secret is an attribute of a span or a field of an audit entry. A
step names a secret, never a value, and the output shows `***`.

## What this page does not cover

The syntax of the fields, and the identity that a scheduled run uses for its
calls. The design step of R6 decides them, in osapi-io/osapi#2526.

A registry of Workflows with trust. It is not part of this refactor.
