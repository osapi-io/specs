# 0070. osapi cluster apply is the contract of each shape that osapi supports

- Date: 2027-01-01
- Status: superseded by [0098](0098-one-verb-set-over-one-manifest-format.md)

## Context

`osapi cluster apply` puts an agent on each host of the cluster file over SSH.
Then it writes the Cluster spec, and the Cluster reconciler installs through the
agent of each host ([ADR 0017](0017-roles-through-reconciler.md)). The config of
each component comes from the spec
([ADR 0019](0019-config-from-cluster-spec.md)). The file takes each key of the
config that cannot cut a host from the cluster
([ADR 0049](0049-cluster-file-takes-each-key.md)).

The design of high availability (osapi-io/osapi#2298) asked, for each shape,
whether `apply` does a step or a person does it. On osapi `main`, `apply` cannot
reach these shapes:

- Several controllers, or several NATS servers. `Hosts.Problem` of
  `internal/cli/commands/cluster/file.go` refuses them:
  `2 hosts have the role controller: give it to one`.
- A NATS that osapi does not install, such as
  [a NATS cluster that an admin runs](../components/osapi/transport.md#a-nats-cluster-that-an-admin-runs)
  ([ADR 0005](0005-embedded-nats-one-server.md)). One host of the file has the
  role `nats`, and `config` refuses `nats.server.auth.*`, `agent.nats.*` and
  `controller.nats.*`.
- A FIPS 140-3 mode other than the default. A process reads `GODEBUG=fips140` at
  its start ([ADR 0028](0028-one-fips-binary.md)), and the file has no key for
  it.

Each `apply` also installs again over SSH on each host that has an agent. A host
with `remove` gets no connection. A host of a rollout plan gets no copy and no
install ([ADR 0058](0058-staged-rollout-in-cluster-apply.md)).

## Decision

`osapi cluster apply` is the contract of each shape that osapi supports. It
operates as Kubernetes does. It moves the system to the desired state, and the
data of the file controls each step.

- Each option that osapi supports is a key of the cluster file and of the
  Cluster spec. A reconciler makes each host agree with it. Examples are:
  - a NATS that osapi does not install, and its auth type
  - the FIPS mode
  - several controllers
  - the join and the identity of an agent under each NATS auth type
- Each shape has the same result. Each agent joins, the controller identifies
  the machine of each agent, and a person can revoke one agent alone
  ([Admission](../components/osapi/admission.md)).
- Only the bootstrap runs as steps with no desired state: the first install over
  SSH, and the copy of each secret to its host. After that, a change goes
  through the spec.
- `apply` refuses a change only when no reconciler and no SSH step can do it.
  The refusal gives the exact steps for a person, such as a change on a NATS
  that osapi does not install.
- A shape is not supported until `apply` can reach it.

A person gives data, and osapi does the steps. Thus each shape operates the same
way, and the spec records each option.

## Rejected alternatives

- A supported option that a person makes by hand, outside `apply`. The spec does
  not record it, so a new host does not get it. The next reconcile also replaces
  an edit of a file that the reconciler manages (ADR 0019).
- A refusal of a difficult change that `apply` can do with SSH and the inputs of
  a person. An example is a file that each agent needs. Then a person does the
  steps by hand, with the problems of the first alternative.

## Consequences

One change adds a new option: a key of the file and of the spec, its check in
`osapi cluster validate`, and its reconciler. The shapes of osapi-io/osapi#2298
become keys of the file, each with a reconciler. A page or a skill names a shape
as supported only when `apply` reaches it.

A NATS cluster that an admin runs stays outside osapi (ADR 0005). It becomes a
supported shape when a key of the file connects the controller and the agents to
it.

`config` still refuses a key that can cut a host from the cluster (ADR 0049). An
option of that kind gets a key of its own, and its reconciler keeps each agent
joined. The NATS settings of an agent still come only from its join and its
renewal ([ADR 0004](0004-nats-settings-from-join.md)).

The rule of ADR 0058 for the control hosts stays with one controller or one NATS
server ([ADR 0075](0075-control-hosts-that-stay-update-each-one.md)). Then
`apply` still updates the hosts of NATS and of the controller first over SSH,
because the reconciler runs in the new controller. Only `apply` carries the NATS
credentials of a new build.

An accepted ADR can refuse a change, and that refusal stays. Such a change is
not a shape that osapi supports. After a person does the steps of a refusal, the
next `apply` continues. Each new reconciler declares its audit actions
([ADR 0060](0060-a-reconciler-declares-its-audit-actions.md)).

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- https://github.com/osapi-io/specs/pull/1071
- [osapi cluster apply](../components/osapi/reconcilers.md#osapi-cluster-apply)
