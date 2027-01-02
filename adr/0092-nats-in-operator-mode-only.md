# 0092. NATS runs in operator mode only, and each agent has a scope of its own keys

- Date: 2027-01-01
- Status: accepted

## Context

osapi supports 7 NATS setups and 5 join paths. The NATS permissions of the agent
role are wider than one host (JOBS-4, JOBS-5).

The earlier design of high availability made NATS and the controllers two layers
that the admin selects apart. It supports a NATS that osapi does not own with
`user_pass` or `nkey`, and no apply adds or removes a NATS server. Another
decision made the key of a machine its identity on each auth type. The agent
signs each record, and the controller seals each job to each recipient.

## Decision

osapi runs NATS in operator mode only.

- A NATS that osapi does not own trusts the operator of osapi as a second
  trusted operator. Or its admin adds the signing keys of osapi to an account.
  `apply` prints the steps. A NATS that is not in operator mode is refused.
- Each agent has a scope of its own subjects and keys, by machine ID.
- The JWTs of an agent are short, and the agent renews them. Thus a removal is a
  renewal that stops.
- The scoped signing keys of the account are in the account JWT, which only the
  operator key signs. They change only through `apply`.

The two layers stay, and the admin selects each one apart. The NATS layer
changes: `apply` moves one server to three through a snapshot, and replaces a
dead server.

The signatures of today stay. The agent signs its registration, its job
responses, and its join, renewal and rotation requests. The target adds no
signature on each other record, and no seal of each whole job. Only the values
of secrets are sealed.

## Rejected alternatives

- Each auth type. Per-agent scopes, short JWTs and the templates of signing keys
  exist only in operator mode. Each other type needs its own identity phases.
- A seal of each job and a signature on each record. A scope by machine ID keeps
  a hacked agent out of the keys of other hosts, with less code.
- One NATS server of osapi, and a cluster that the admin runs. Then osapi does
  not install high availability of NATS, and each admin builds the same cluster.
- The controller and NATS only on the hosts of the first apply, and no apply
  that adds or removes a NATS server. A fleet then cannot add a controller, and
  a dead server needs a person.
- One layer: several controllers only with a NATS cluster. A fleet that accepts
  one NATS host then cannot survive the loss of a controller host.

## Consequences

- CI and the lab run operator mode and the token join as the default path.
- At its join, an agent gets a shared renew user, which can only publish the
  renew subject. An agent key signs each renew request, and the answer is a JWT
  bound to the nkey of the agent. Thus no host joins again after a removal.
- A forced removal of a member closes the connections that its key signed.

## Sources

- osapi-io/osapi#2526, Decision 1, and sections 9 and 11.
