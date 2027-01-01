# 0072. osapi cluster apply installs a NATS cluster and several controllers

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

`osapi cluster apply` installs 1, 3 or 5 NATS servers and one or more
controllers. The recommended shape is three control hosts, each with `nats` and
`controller`.

- Each server is the NATS server of osapi, with routes to the others. `apply`
  sets `nats.replicas` to the lower of 3 and the count of servers.
- At the first apply, `apply` makes one operator and one system account. It puts
  the operator JWT and the system account on each NATS host over SSH. The
  operator's own key stays with the admin. Each server keeps its own JetStream
  key and TLS key.
- The routes use TLS with no CA of osapi. Each server keeps its self-signed
  certificate, and the trust is the bundle of the certificates of the servers.
- The NATS servers do not change after the first apply. A later apply adds a
  controller, which it admits to the keyring
  ([ADR 0070](0070-controllers-trust-a-keyring.md)). It also removes a
  controller with `remove: true`: it stops the controller, which then releases
  its leases. A member that stays signs the account JWT again with no key of the
  removed member. Then `apply` puts the new operator JWT on each NATS host.
- Each member has its own operator signing key and its own system user. When a
  controller joins or leaves, `apply` signs a new operator JWT with the
  operator's own key. It puts that JWT on each NATS host over SSH.
- A host still leaves the cluster only with `remove: true`. A host whose line is
  not in the cluster file keeps what it runs, as in ADR 0025.

The reason is the goal of osapi-io/osapi#2298: high availability is a thing that
osapi installs, not a thing that each admin builds.

## Rejected alternatives

- The NATS server of osapi stays one server, and an admin runs a cluster, as ADR
  0005 decided. When that one server stops, each controller stops its work.
  osapi does not install high availability, and each admin must build the same
  cluster.
- The controller runs only on the host of the first apply (ADR 0025). A fleet
  then cannot add a controller. A later apply has SSH to each host, so it can
  put a new operator JWT on each NATS host when a controller joins.
- A NATS server in the process of each controller. It puts the two in one
  failure domain, and an upgrade of one is an upgrade of the two.

## Consequences

- A fleet with three control hosts continues when one of them stops.
- The certificate of each NATS server has the client use too, because
  nats-server verifies the two sides of a route.
- A rollout changes the control hosts one at a time. Before the next host, it
  waits until `/healthz` of the NATS server that started again passes, with each
  stream and consumer current.
- The lab needs three control VMs, and CI gets a job with three control hosts.
- Phase 3 of
  [the build order](../components/osapi/high-availability.md#the-build-order)
  changes the pages of the message bus, install and the reconcilers. This ADR
  supersedes ADR 0005 and ADR 0025.

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- [High availability](../components/osapi/high-availability.md#the-nats-cluster-that-apply-installs)
