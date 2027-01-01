# 0070. osapi cluster apply is the contract of each shape that osapi supports

- Date: 2027-01-01
- Status: accepted

## Context

`osapi cluster apply` puts an agent on each host of the cluster file over SSH.
Then it writes the Cluster spec, and the Cluster reconciler installs through the
agent of each host ([ADR 0017](0017-roles-through-reconciler.md)). The config of
each component comes from the spec
([ADR 0019](0019-config-from-cluster-spec.md)), and the file takes each key of
the config ([ADR 0049](0049-cluster-file-takes-each-key.md)).

The design of high availability (osapi-io/osapi#2298) asked, case by case,
whether `apply` does a step or a person does it. On osapi `main`, `apply` cannot
reach these shapes:

- Several controllers, or several NATS servers. `Hosts.Problem` of
  `internal/cli/commands/cluster/file.go` refuses them:
  `2 hosts have the role controller: give it to one`.
- A NATS that osapi does not install. One host of the file has the role `nats`,
  and `config` refuses `nats.server.auth.*`, `agent.nats.*` and
  `controller.nats.*`.
- A FIPS 140-3 mode other than the default. A process reads `GODEBUG=fips140` at
  its start, and the file has no key for it.

## Decision

`osapi cluster apply` is the contract of each shape that osapi supports. It
operates as Kubernetes does. It moves the system to the desired state, and the
data of the file controls each step.

- Each option that osapi supports is a key of the cluster file and of the
  Cluster spec. A reconciler makes each host agree with it. Examples are a NATS
  that osapi does not install, its auth type, the FIPS mode and several
  controllers. The join and the identity of an agent under each NATS auth type
  are options too.
- Each shape has the same result. Each agent joins, the controller identifies
  the machine of each agent, and a person can revoke one agent alone
  ([Admission](../components/osapi/admission.md)).
- Only the bootstrap runs as steps with no desired state: the first install over
  SSH, and the copy of each secret to its host. After that, a change goes
  through the spec.
- `apply` refuses a case only when no reconciler and no SSH step can do it. The
  refusal gives the exact steps for a person, such as a change on a NATS that
  osapi does not own.
- A shape is not supported until `apply` can reach it.

A person gives data, and osapi does the steps. Thus each shape operates the same
way, and the spec records each option.

## Rejected alternatives

- A supported option that a person makes by hand, outside `apply`. The spec does
  not record it, so a new host does not get it. An edit of a file that the
  reconciler manages is also lost at the next reconcile (ADR 0019).
- A refusal of a difficult case that `apply` can do with SSH and the inputs of a
  person. An example is a file that each agent needs. Then a person does the
  steps by hand, with the problems of the first alternative.

## Consequences

A new option comes in one change: a key of the file and of the spec, its check
in `osapi cluster validate`, and its reconciler. The cases of
osapi-io/osapi#2298 become keys of the file, each with a reconciler. A page or a
skill names a shape as supported only when `apply` reaches it.

`config` still refuses a key that can cut a host from the cluster (ADR 0049). An
option of that kind gets a key of its own, and its reconciler keeps each agent
joined. The NATS settings of an agent still come only from its join
([ADR 0004](0004-nats-settings-from-join.md)).

An accepted ADR can refuse a change, and that refusal stays. Such a change is
not a shape that osapi supports. After a person does the steps of a refusal, the
next `apply` continues. Each new reconciler declares its audit actions
([ADR 0060](0060-a-reconciler-declares-its-audit-actions.md)).

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- [osapi cluster apply](../components/osapi/reconcilers.md#osapi-cluster-apply)
