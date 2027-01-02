# 0073. NATS and the controllers are two layers of high availability, selected apart

- Date: 2027-01-01
- Status: superseded by [0092](0092-nats-in-operator-mode-only.md)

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

- The NATS layer: `osapi cluster apply` installs one NATS server, or a cluster.
  A cluster is 3 servers with 3 replicas, or 5 servers with 5 replicas. `apply`
  can also connect to a NATS that osapi does not own, one server or a cluster,
  with the `nats` block of the cluster file. Thus the shapes of NATS are two
  paths: NATS that `apply` installs, and NATS that it does not own.
- The osapi layer: `apply` installs one or more controllers, each with its own
  signer, on any of those NATS layers.
- Several controllers on one NATS server survive the loss of a controller host,
  and let a rollout upgrade them one at a time. The NATS host is then still a
  single point, and health names each single point that remains.
- The routes of a NATS cluster use TLS with no CA of osapi. The trust is the
  bundle of the self-signed certificates of the servers.
- At the first apply, `apply` makes one operator and one system account. It puts
  the operator JWT and the system account on each NATS host over SSH. The
  operator's own key stays with the admin.
- After the first apply, no apply adds or removes a NATS server. A later apply
  adds a controller, which it admits to the keyring
  ([ADR 0071](0071-controllers-trust-a-keyring.md)). It also removes a
  controller with `remove: true`: it stops the controller, which then releases
  its leases.
- Each member has its own operator signing key, its own system user, and its own
  NATS user, which its own scoped key signs. When a controller joins or leaves,
  `apply` signs a new operator JWT with the operator's own key. It puts that JWT
  and a new `resolver.conf` on each NATS host over SSH.
- At an addition, `apply` reads the public keys of the new controller over SSH,
  and puts the new operator JWT on each NATS host. A member signs the account
  JWT of osapi with the four scoped keys of the new controller. `apply` then
  writes `resolver.conf` on each NATS host, and the new controller connects.
- At a removal, a member that stays first signs the two account JWTs again. They
  have no key of the removed member, and they revoke its users. Then `apply`
  puts the new operator JWT on each NATS host.
- On a NATS that osapi does not own, the admin holds the operator. `apply`
  refuses an addition or a removal of a controller there. It prints the exact
  changes of the accounts and the keys for the admin, and continues when the
  servers serve them.
- A removal first moves the agents whose NATS user the removed member signed.
  They renew through a member that stays, and the removal waits for them. A
  forced removal, for a controller that an attacker holds, disconnects them at
  once, and they join again.
- On a NATS that osapi does not own, `apply` refuses a NATS that asks each
  client for a certificate, because a joined agent has none. With `user_pass` or
  `nkey`, it offers a user for each agent, the default, or the one shared user,
  which health marks. NATS there disconnects a removed agent at once with an
  operator signing key of the admin. With none, it disconnects the agent when
  its JWT expires. With `user_pass` or `nkey`, it never disconnects the agent.
  Each controller after the first there gets its own keys, and `apply` prints
  the steps of the admin for it.
- With one controller or one NATS server, `apply` updates the control hosts
  first over SSH. With several controllers and a NATS cluster, the control hosts
  that stay update each control host through the reconciler
  ([ADR 0075](0075-control-hosts-that-stay-update-each-one.md)).
- A host still leaves the cluster only with `remove: true`. A host whose line is
  not in the cluster file keeps what it runs, as in ADR 0025.

The reason is that each layer has its own cost. A NATS cluster needs three hosts
and routes, and several controllers need only a second controller host.

## Rejected alternatives

- A CA of osapi that signs the certificate of each NATS server. The CA key is
  then one more key with a home, as a root key is in ADR 0071. A rotation of the
  CA also changes each server.
- The NATS server of osapi stays one server, and an admin runs a cluster (ADR
  0005). Then osapi does not install high availability of NATS, and each admin
  must build the same cluster.
- The controller runs only on the host of the first apply (ADR 0025). A fleet
  then cannot add a controller. A later apply has SSH to each host, so it can
  put a new operator JWT on each NATS host when a controller joins.
- Five servers with 3 replicas. They use less disk, but they continue after the
  loss of one server only, as three servers do.
- One layer: several controllers only with a NATS cluster. A fleet that accepts
  one NATS host then cannot survive the loss of a controller host.
- A NATS server in the process of each controller. It puts the two in one
  failure domain, and an upgrade of one is an upgrade of the two.

## Consequences

- A fleet with three control hosts continues when one of them stops.
- The certificate of each NATS server has the client use too, because
  nats-server verifies the two sides of a route.
- Three servers with 3 replicas continue after the loss of one server, and are
  the recommended shape. Five servers with 5 replicas continue after the loss of
  two, and put each stream on each server, so they use more disk.
- A removal takes as long as the renewal of each agent that the removed member
  signed.
- A rollout changes the control hosts one at a time. With a NATS cluster, it
  waits until the health of the NATS server that started again passes, with each
  stream and consumer current. The `nats-heartbeat` reconciler reports that
  health, because `osapi-nats` serves no monitor port.
- The lab gets a cluster with three control VMs of 4 GB, and CI gets a job with
  three control hosts.
- Phase 5 of
  [the build order](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/high-availability.md#the-build-order)
  changes the pages of the message bus, install and the reconcilers. This ADR
  supersedes ADR 0005 and ADR 0025.

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- https://github.com/osapi-io/specs/pull/1068
- [High availability](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/high-availability.md#the-two-layers)
