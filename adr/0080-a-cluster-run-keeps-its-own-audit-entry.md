# 0080. A cluster run keeps its own audit entry

- Date: 2026-12-30
- Status: superseded by [0097](0097-one-audit-writer-records-only-changes.md)

## Context

The constitution has the rule: each change of state writes one audit entry, also
a change that does not go through an API. A gap broke the rule on osapi `main`
47dee03055.

`osapi cluster apply`, `osapi cluster reset` and `osapi uninstall` declared
`NoAudit`. `cluster apply` installs osapi over SSH before the controller of the
cluster runs. `cluster reset` and `uninstall` remove the controller that writes
the log. Thus the log did not tell who installed or removed a cluster.

## Decision

- `POST /api/audit/local` writes the entry of a change that `osapi cluster` made
  on the computer of a person. The entry has the actor `local`, and the user,
  the action, the target, the code, the summary and the ID that the run gives.
  The method is admin-only, `audit:write`. The middleware writes the entry of
  the request too, with the subject of the token, and the two entries have one
  trace.
- `osapi cluster apply` and `osapi cluster reset` keep the entry of each run in
  `osapi-cluster.audit`, in the directory of the config file of the CLI. The run
  gives each kept entry to the controller, and removes it from the file. When
  the controller does not answer, the entry stays in the file, and the next run
  that reaches the controller gives it.
- `osapi uninstall` writes `osapi.uninstall` before it stops a unit, with the
  config of the controller of the host, as `osapi install` writes
  `natsauth.copy`.

The entry of a reset and of an uninstall goes before the change, because a
change that succeeds removes the log. The entry of a failure goes after the
change, because only then is the result known.

## Rejected alternatives

- Keep the entry of a cluster run on a host of the cluster, in `audit.Pending`.
  A host of an agent has no audit log, and the person who ran the command is on
  a different computer.
- Write the entry of a reset or an uninstall only after the change, with its
  result. A change that succeeds removed the controller and its log, so the
  entry has no log to go to.
- Only the entry of the request of the run. The admin token of `cluster apply`
  has the subject `osapi-cluster-apply`, not the person who ran the run.

## Consequences

- `cluster apply`, `cluster reset` and `uninstall` declare their actions with
  `Audits`.
- After a reset of a cluster whose controller did not answer,
  `osapi-cluster.audit` keeps the entry. The file has no secret.

## Sources

- [An install and a removal](../components/osapi/audit.md#an-install-and-a-removal)
- The rule of the constitution: Audit and telemetry are part of the design
