# 0077. Each job is sealed to each recipient, and an agent is known by its key

- Date: 2027-01-01
- Status: superseded by [0092](0092-nats-in-operator-mode-only.md)

## Context

[ADR 0076](0076-an-agent-is-known-by-its-key-on-each-auth-type.md) made the
admitted key of a machine its identity on each NATS auth type. It sealed a job
to one host to its agent, and each broadcast one time with a fleet key. The
fleet key was to make a broadcast to many agents smaller.

A measurement at osapi `cc519d7ac3`, on an Apple M1 Pro, gives these costs of a
broadcast to 10,000 agents with one controller:

- The seals of the job key to each agent take about 1.1 s. Their entries are
  about 16 MB. A job with secret values has two seals for each agent, about 2.2
  s and 32 MB.
- The answers are about 270 MB: the signatures and the seals of about four
  records of each agent. A fleet key does not change them.

The benchmark and its command are on the page
([A whole job is sealed](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/agent-identity.md#a-whole-job-is-sealed)).

## Decision

The admitted key of a machine is its identity on each auth type. The NATS user
is not. The design has six parts:

1. The agent signs each record that it writes, with its admitted key and a
   sequence number. Each reader ignores a record that the admitted key of that
   machine did not sign, and health shows it as a problem.
2. The controller seals each whole job to each recipient: to each target agent
   and to each controller. Each job has a new job key, and the sealed keys of
   each recipient are one entry. Each agent seals each answer to the
   controllers: to the keyring of
   [ADR 0071](0071-controllers-trust-a-keyring.md), or to the one controller
   key.
3. NATS keeps each agent to its own keys, consumers and job subjects where each
   agent has its own NATS user. These are osapi's NATS, `creds`, the callout,
   and a user or an nkey for each agent.
4. The join with the token operates over NATS on each type, with the user that
   the agent has. The join string pins the controller key or the keyring.
   `apply` writes the pin in the config of each agent too, so an enrollment with
   no join string is pinned ([ADR 0070](0070-cluster-apply-is-the-contract.md)).
5. A removal operates in osapi on each type. osapi seals nothing to the machine
   and accepts no write of it. It sends again each job of `_any` that the
   machine took with no valid answer. The controller also cuts the NATS user
   where the type lets it.
6. On a NATS with `user_pass` or `nkey` that osapi does not own, the cluster
   file selects the agent users. The default is a user for each agent, and the
   other choice is one shared user. `apply` prints the server entries of each
   agent user, and health shows a shared user.

The signatures and the seals stay in the hybrid suite. The build measures the
size of the answers of each job type. It sets the size of the bucket of the
jobs, and the TTL of the answers of a broadcast, from that measurement. Health
shows the use of that bucket.

The reason: the identity then does not depend on what the NATS administrator
gives osapi, so `apply` gives one result on each type. A seal to each recipient
stops a removed machine at once, for each new job.

## Rejected alternatives

- A fleet key for each broadcast, as in ADR 0076. It saves the seals, about 16
  MB and 1.1 s for each broadcast to 10,000 agents, of about 280 MB in all. A
  removed machine can then still read each broadcast until the rotation reaches
  the other agents. Each admitted agent can also read a job to a label that it
  does not have. Each rotation also goes through the signer, which runs one
  request at a time. The rotation, its versions, its switch and its health are
  more to build.
- Signing only. Each record then verifies, but each agent can still read each
  job and each answer. On a shared user and on `none`, nothing else keeps the
  content of a job from a different agent.
- The NATS user as the identity. Only some types give a user for each agent. A
  shared user, `none` and the callout do not name one machine. The NATS
  administrator, not osapi, controls the user, so osapi cannot make it agree
  with the admission.

## Consequences

- One model holds for each auth type. A shared user and `none` still keep the
  content of a job and of an answer from a different agent. On those types, one
  agent can still delete or take a job of a different agent, and health says so.
- A removed machine opens no new job. A job to a label reaches only the agents
  with the label.
- Each record has a signature of 3,374 bytes, which it stores as about 4,500
  characters. A broadcast to 10,000 agents stores about 280 MB, so a large fleet
  needs a larger bucket of the jobs. The sealed keys go in entries, not in the
  job record, so a job has no limit of about 450 agents.
- Each key of a machine names its machine ID in lower case, not its hostname.
  Thus a NATS permission can name it. On a host whose machine ID has upper case,
  such as macOS, each key of the machine changes.
- A job of `_any` can run two times when an operator removes a machine during
  the job.
- With a user for each agent on a server that osapi does not own, the NATS
  administrator adds an entry for each agent.
- osapi-io/osapi#2298 builds it as its own phase, after phase 0. That phase
  comes before the join to a NATS that osapi does not own, and before the phases
  of several controllers.

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- https://github.com/osapi-io/specs/pull/1075
- [Agent identity](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/agent-identity.md#the-identity-on-each-nats-auth-type)
- [Agent join](../components/osapi/agent-join.md#what-each-nats-setup-needs)
