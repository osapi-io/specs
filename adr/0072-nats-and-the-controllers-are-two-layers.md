# 0072. NATS and the controllers are two layers of high availability, selected apart

- Date: 2027-01-01
- Status: accepted

## Context

osapi-io/osapi#2298 asks that the loss of one controller, or of one NATS server
of three, stops no work. Two ADRs keep one of each:

- [ADR 0005](0005-embedded-nats-one-server.md): the NATS server of osapi is one
  server. An admin who needs more runs a NATS cluster of their own.
- [ADR 0025](0025-hosts-and-roles-stay.md): the first `osapi cluster apply` puts
  `nats` and `controller` on their hosts, and after that they do not move. A
  host leaves only with `remove: true`.

On osapi `main` at `cc519d7ac3`, the code keeps one of each too. `Hosts.Problem`
in `internal/cli/commands/cluster/file.go` and the spec check in
`internal/clusterspec/check.go` refuse a count of controller or NATS hosts that
is not 1. `bus.ServerOptions` refuses a cluster, a route, a gateway or a leaf
node with `ErrCluster`.

## Decision

High availability has two layers, and the admin selects each one apart.

- The NATS layer: `osapi cluster apply` installs one NATS server, or a cluster
  of 3 or 5 servers with 3 replicas. It can also connect to a NATS cluster that
  an admin runs.
- The osapi layer: `apply` installs one or more controllers, each with its own
  signer, on any of those NATS layers.
- Several controllers on one NATS server survive the loss of a controller host,
  and let a rollout upgrade them one at a time. The NATS host is then still a
  single point, and health names each single point that is left.
- The routes of a NATS cluster use TLS with no CA of osapi. The trust is the
  bundle of the self-signed certificates of the servers.
- At the first apply, `apply` makes one operator and one system account. It puts
  the operator JWT and the system account on each NATS host over SSH. The
  operator's own key stays with the admin.
- After the first apply, no apply adds or removes a NATS server. A later apply
  adds a controller, which it admits to the keyring
  ([ADR 0070](0070-controllers-trust-a-keyring.md)). It also removes a
  controller with `remove: true`: it stops the controller, which then releases
  its leases.
- Each member has its own operator signing key, its own system user, and its own
  NATS user, which its own scoped key signs. When a controller joins or leaves,
  `apply` signs a new operator JWT with the operator's own key. It puts that JWT
  and a new `resolver.conf` on each NATS host over SSH.
- At a removal, a member that stays first signs the two account JWTs again. They
  have no key of the removed member, and they revoke its users. Then `apply`
  puts the new operator JWT on each NATS host.
- On a NATS cluster that an admin runs, the admin holds the operator. The steps
  of an admission and a removal there are not yet decided.
- A host still leaves the cluster only with `remove: true`. A host whose line is
  not in the cluster file keeps what it runs, as in ADR 0025.

The reason is that each layer has its own cost. A NATS cluster needs three hosts
and routes, and several controllers need only a second controller host.

## Rejected alternatives

- A CA of osapi that signs the certificate of each NATS server. The CA key is
  then one more key with a home, as a root key is in ADR 0070. A rotation of the
  CA also changes each server.
- The NATS server of osapi stays one server, and an admin runs a cluster (ADR
  0005). Then osapi does not install high availability of NATS, and each admin
  must build the same cluster.
- The controller runs only on the host of the first apply (ADR 0025). A fleet
  then cannot add a controller. A later apply has SSH to each host, so it can
  put a new operator JWT on each NATS host when a controller joins.
- One layer: several controllers only with a NATS cluster. A fleet that accepts
  one NATS host then cannot survive the loss of a controller host.
- A NATS server in the process of each controller. It puts the two in one
  failure domain, and an upgrade of one is an upgrade of the two.

## Consequences

- A fleet with three control hosts continues when one of them stops.
- The certificate of each NATS server has the client use too, because
  nats-server verifies the two sides of a route.
- With 3 replicas, a cluster of five also continues after the loss of one NATS
  server only, as a cluster of three does.
- A removal cuts each agent whose NATS user a key of the removed member signed.
  How those agents get a new JWT first is not yet decided.
- A rollout changes the control hosts one at a time. With a NATS cluster, it
  waits until the health of the NATS server that started again passes, with each
  stream and consumer current. The `nats-heartbeat` reconciler reports that
  health, because `osapi-nats` serves no monitor port.
- The lab needs three control VMs, and CI gets a job with three control hosts.
- Phase 3 of
  [the build order](../components/osapi/high-availability.md#the-build-order)
  changes the pages of the message bus, install and the reconcilers. This ADR
  supersedes ADR 0005 and ADR 0025.

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- https://github.com/osapi-io/specs/pull/1068
- [High availability](../components/osapi/high-availability.md#the-two-layers)
