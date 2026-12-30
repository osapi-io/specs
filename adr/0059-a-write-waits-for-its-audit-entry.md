# 0059. A write waits for its audit entry, and a cluster run keeps its own entry

- Date: 2026-12-30
- Status: accepted

## Context

The constitution has the rule: each change of state writes one audit entry, also
a change that does not go through an API. Two gaps broke the rule on osapi
`main` 47dee03055.

The middleware of the API puts the entry of each request in a queue of 1024
entries. When the queue is full for 1 second, it drops the entry and logs
`audit queue full, entry dropped`. The lab dropped entries under `just int` on
five VMs. An entry that the middleware drops can be the entry of a change.

The handler makes the change before the middleware has the entry. The entry has
the status, the job ID and the steps, and the handler gives them.

`osapi cluster apply`, `osapi cluster reset` and `osapi uninstall` declared
`NoAudit`. `cluster apply` installs osapi over SSH before the controller of the
cluster runs. `cluster reset` and `uninstall` remove the controller that writes
the log. Thus the log did not tell who installed or removed a cluster.

## Decision

### A write waits for its entry

A write is a request with a method that is not `GET` or `HEAD`, on a path that
the middleware audits. A call of an MCP tool is a request of the API through the
same middleware, so a tool that changes something is a write.

- After the handler of a write, the middleware writes the entry to the store
  itself, and waits for the store up to `controller.audit.store_timeout`. The
  client gets its answer after the store took the entry.
- When the store does not take the entry in that time, the controller keeps the
  entry in memory. It writes the entry again after each `store_timeout`, until
  the store takes it.
- While an entry of a write waits, the controller refuses each write with 503
  before its handler runs. The error says that the audit log is not available.
  Thus the controller makes no new change that has no entry.
- A read keeps the queue. When the queue is full for 1 second, the entry of the
  read goes, and a metric counts it.
- The controller sets the condition `AuditBehind` while an entry of a write
  waits, or while the last write to the store failed. Metrics count the writes,
  the failures, the drops and the refusals, and measure the time of a write.

The handler made the change of the first write that failed. Thus its client gets
the answer of its handler, and the controller keeps its entry.

### A cluster run keeps its own entry

- `POST /api/audit/local` writes the entry of a change that `osapi cluster` made
  on the computer of a person. The entry has the actor `local`, and the user,
  the action, the target, the code, the summary and the ID that the run gives.
  The action is `cluster.apply` or `cluster.reset`. The method is admin-only,
  `audit:write`. The middleware writes the entry of the request too, with the
  subject of the token, and the two entries have one trace. A second send of an
  ID that the log has writes nothing.
- `osapi cluster apply` keeps the entry `cluster.apply` of each run in
  `osapi-cluster.audit`, in the directory of the config file of the CLI. The
  entry has the user of the operating system, the machine, the version of osapi,
  the hosts and the result. At the end of the run, the run gives each kept entry
  of its URL to the controller, and removes it from the file. When the
  controller does not answer, the entry stays in the file, and the next run that
  reaches the controller gives it.
- `osapi cluster reset` keeps and gives `cluster.reset` before it removes a
  host, with the code 200. When the reset of a host fails, the run keeps a
  second `cluster.reset` with the code 500 and the error. It gives that entry to
  the controller. The reset removes the agents before the host of the
  controller, so the controller answers after the reset of an agent fails. When
  it does not answer, the entry stays in the file.
- `osapi uninstall` writes `osapi.uninstall` before it stops a unit, with the
  config of the controller of the host, as `osapi install` writes
  `natsauth.copy`. When the removal fails, it writes a second `osapi.uninstall`
  with the code 500 and the error. When the controller stopped before the
  failure, that entry is a warning in the log.

The entry of a reset and of an uninstall goes before the change, because a
change that succeeds removes the log. The entry of a failure goes after the
change, because only then is the result known.

## Rejected alternatives

- Write the entry before the handler. The status, the job ID and the steps come
  from the handler. A second entry for the result doubles each write in the
  list, in its counts and in the timeline.
- Hold the answer of a write, and answer 503 when the store does not take its
  entry. The handler made the change, so a 503 tells the client that a change
  that occurred did not occur.
- Ask the store if it is up before each write. Each write gets one more round
  trip to NATS, and the store can stop after the question. The kept entry stops
  the writes at the first failure.
- A larger queue, or a longer wait. A store that does not answer fills each
  queue, and then the entry of a write goes.
- Keep the entry of a cluster run on a host of the cluster, in `audit.Pending`.
  A host of an agent has no audit log, and the person who ran the command is on
  a different computer.
- Write the entry of a reset or an uninstall only after the change, with its
  result. A change that succeeds removed the controller and its log, so the
  entry has no log to go to.
- Only the entry of the request of the run. The admin token of `cluster apply`
  has the subject `osapi-cluster-apply`, not the person who ran the run.

## Consequences

- While the store is down, the API refuses each change and answers each read.
  The Health page and `osapi client health` show `AuditBehind`.
- A write waits for one write to NATS before its answer.
- `controller.audit.store_timeout` is a flag of `osapi controller start`, 5s by
  default.
- `cluster apply`, `cluster reset` and `uninstall` declare their actions with
  `Audits`.
- After a reset of a cluster whose controller did not answer,
  `osapi-cluster.audit` keeps the entry. The file has no secret.

## Sources

- [The write outlives the request](../components/osapi/audit.md#the-write-outlives-the-request)
- [An install and a removal](../components/osapi/audit.md#an-install-and-a-removal)
- The rule of the constitution: Audit and telemetry are part of the design
