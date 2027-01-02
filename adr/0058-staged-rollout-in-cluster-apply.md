# 0058. A rollout of the Cluster spec runs in batches, from a plan that apply fixes

- Date: 2026-12-29
- Status: superseded by [0075](0075-control-hosts-that-stay-update-each-one.md)

## Context

`osapi cluster apply` changes each host of the cluster file at the same time. A
second run copies the new build to each host over SSH. Then the Cluster
reconciler writes the new config on each host, four hosts at a time. Thus a bad
build or a bad key gets to each host before a person sees one host with it. The
review of swamp gave the shape of a staged rollout. It has canary batches such
as `[1, "25%", "100%"]`, a budget of failures, and approval gates on the plan
and after the canary. Its plan is fixed at the start, with a rule for an offline
host. Its resume retries only the failed and the held hosts.

## Decision

The `rollout` block of the cluster file stages a rollout in
`osapi cluster apply`, and the Cluster reconciler runs it.

- `apply` makes the plan when it writes the spec, and the spec keeps it: the
  machine IDs of the hosts of each batch. The plan has each host with only the
  role `agent` and no `remove`, in the order of the file. A host that joins
  later waits for the next `apply`.
- `apply` does not update a host of the plan over SSH. It installs a new host,
  and it updates the hosts of NATS and of the controller first, as before.
- The reconciler starts a batch when each host of the batch before it has an
  end, and each gate of the batch is open. A host ends as `done`, `failed` or
  `held`. It is `held` when its agent is not in the registry for one minute
  after its batch starts. A held host is not a failure.
- The rollout stops when its failed hosts are more than `max_failures`, or when
  an admin denies a gate. No new host starts then.
- A gate of the kind `approval` is a pending approval, as Admission and the
  approval of an extension are. An admin approves or denies it in the CLI or the
  UI, and the API audits each decision.
- `osapi client cluster rollout resume` puts each failed and each held host of
  the stored plan back in its batch. It puts a denied gate back to pending.

The answers for later work:

- Other strategies, such as batches by label, by zone, or a canary by name. A
  batch is an item of a typed list. Its strategy is a field of the item, and
  `size` is the first. A new strategy adds a field, and `apply` makes the same
  plan of machine IDs from it. The reconciler reads only the plan.
- Other gates. A gate is an interface of the reconciler, with one method: is the
  gate open for its batch. `approval` is the first kind. The next kind waits for
  a condition of the hosts, such as no host `Degraded` for a time. Its time is a
  field of the gate. A new kind is a new type of the interface, with no change
  to the batches.
- Its own health and UI. The rollout is a thing with its own route and its own
  page. The page has each batch, each host and its state, each gate, and the
  failures against `max_failures`. The health check `rollout` is `waiting` while
  a gate is pending and `error` when the rollout stopped. The Reconcilers page
  shows the `cluster` reconciler that runs it. The page of that reconciler and
  the page of each host of the plan link to the page of the rollout.
- A loop as the others. The Cluster reconciler runs it, with no new process. A
  record of the rollout, in the `cluster` bucket, holds the state of each host
  and each gate. The reconciler writes an audit entry for each start of a
  rollout, a batch and a gate, each held host, a stop and an end.
- Telemetry. Each step of a host is a span `cluster.rollout.step`, and each
  start of a batch a span `cluster.rollout.batch`. The gauge
  `osapi_cluster_rollout_hosts` has the hosts of the rollout in each state:
  `waiting`, `running`, `done`, `failed` and `held`.

The rollout is in `apply` and the reconciler, not in osapi-orchestrator. The
reconciler already makes each host agree with the spec, and the orchestrator
runs the plans of a person, which keep no desired state.

## Rejected alternatives

- A rollout in osapi-orchestrator. It would be a second path that changes the
  hosts of the cluster, beside the reconciler.
- A plan that the reconciler makes again at each step. A host that joins or
  comes back in the middle of a rollout would change the batches of the hosts
  that wait.
- A held host that fails the batch. An offline host would stop a rollout that
  changed nothing on it.
- A default rollout of one batch of `100%` for a file with no block. It is a
  value in the code that no flag shows ([ADR 0048](0048-defaults-in-flags.md)).
  A file with no `rollout` changes each host at the same time, as before.

## Consequences

The resync of each hour still runs `install update` on each `done` host
([ADR 0077](0077-the-cluster-spec-is-desired-state.md)). It does not run on a
host that waits for its batch, or that is failed or held. A new host gets the
build from the install over SSH before its batch, because the reconciler needs
its agent. The labels of a host are not staged: they are in the config that the
controller signs, not on the host.

## Sources

- [The rollout](../components/osapi/reconcilers.md#the-rollout)
- [The rollout page](../components/osapi/ui.md#the-rollout-page)
