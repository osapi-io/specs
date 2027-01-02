# 0060. A reconciler declares its audit actions

- Date: 2026-12-30
- Status: superseded by [0085](0085-one-kind-definition.md)

## Context

The constitution has the rule: each change of state writes one audit entry, also
the work of a process on its own. On osapi `main` 47dee03055, `reconciler.Fix`
wrote the entry of each method that it ran. A reconciler that changed state in a
different way, through its deps, wrote an entry only when its author added one.
No check found a reconciler with no entry. A local command already declared
`Audits` or `NoAudit`, and `osapi dsl command validate` refused a command that
changed state and declared neither.

## Decision

A reconciler declares its entries as a command does.

- `Audits(actions...)` names each action that the reconciles write: each
  `<behavior>.<method>` that `Fix` runs, and each action that the deps write,
  such as `agent.delete` of `stale-machine`. `NoAudit(reason)` tells why the
  reconciles write none.
- `osapi dsl reconciler validate` and `osapi extension validate` refuse a
  reconciler that declares neither, that declares both, or that names an empty
  action. A reconciler with `Allows` runs `Fix`, so it declares `Audits`.
- `Fix` refuses a method whose action the reconciler does not name in `Audits`,
  as it refuses a permission that `Allows` does not have. The key ends with the
  error.
- The kit `pkg/sdk/extension/reconciler` has the two options. Thus a reconciler
  of an extension declares its entries too.
- `TestAuditsTested` in `internal/reconcilers/all` holds each action of `Audits`
  to a test that expects the entry.

## Rejected alternatives

- A store of the deps that writes an entry for each write. The deps also write
  the status, the lease and the queue of the reconciler. An entry for each of
  these fills the log with the work of the framework. Also, the entry has the
  name of the write, not the action of the change.
- Find the actions from the calls of `Fix` in the code. A reconciler that writes
  its entry through its deps calls no `Fix`, so the check does not see it.
- Only a review. A rule that only a review enforces stays true only until the
  reviewer is busy.

## Consequences

- `osapi dsl reconciler get` shows the actions of each reconciler, or the reason
  that it writes none.
- A new reconciler with no declaration fails `just test`, and so does an action
  that no test expects.

## Sources

- [Each change declares its entry](../components/osapi/audit.md#each-change-declares-its-entry)
- The rule of the constitution: Audit and telemetry are part of the design
