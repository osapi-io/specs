# 0087. Declared host state is an object with a selector, apart from workflows

- Date: 2027-01-01
- Status: accepted

## Context

osapi writes host state to the hosts that a call names. A write reaches the
members of a label at that time. A new host with the label does not get the
write. Drift shows only for files. The brief of osapi-io/osapi#2526 asked for
workflows that a reconciler runs. One proposal let a workflow also converge
state.

[ADR 0012](0012-systemd-timers.md) makes a schedule on one host a systemd timer.
It does not decide where work for the whole fleet runs.

## Decision

Declared state is apart from workflows.

- Each host-state object and each Unit has a selector. The state reconciler
  keeps the object in place on each host that the selector names, through the
  one rollout. The status shows the drift.
- An Allocation is one record for each object or Workflow on each Host. It tells
  why a host is in its state.
- Each host kind names its identity key, such as the path of a file or the name
  of a package. The state reconciler refuses a second claim on one key on a
  host, with a `Conflict` condition on the two objects.
- There is no order between objects. A Unit that names a file or a package
  waits, with a condition, until they are Ready on that host.

A Workflow is a procedure. It runs one time, on a schedule or on dispatch. It
does not converge state. A timer on one host stays a systemd timer, as ADR 0012
decided.

## Rejected alternatives

- A workflow in a converge mode, which runs again to keep state in place. It
  then has no selector, no Allocation and no drift, and it is a second way to
  declare state.
- Workflows with no desired state, as swamp has them. A new host then gets
  nothing until somebody runs a workflow again.

## Consequences

- Use case 3 works: a new host with the label gets each object of the label.
- Kubernetes keeps the same line: a DaemonSet holds state, and a Job runs a
  procedure.
- A selector is labels, pools or a CEL expression on facts.

## Sources

- osapi-io/osapi#2526, Decision 12 and section 8.
