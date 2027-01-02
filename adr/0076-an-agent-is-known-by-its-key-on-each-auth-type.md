# 0076. An agent is known by its key on each NATS auth type

- Date: 2027-01-01
- Status: superseded by [0077](0077-each-job-is-sealed-to-each-recipient.md)

## Context

osapi connects to NATS with one of five auth types: `none`, `user_pass`, `nkey`,
`creds` (operator mode, which osapi's own NATS uses) and the auth callout. The
NATS user of an agent is different for each type. It can be no user, one user
that each agent shares, a user for each agent, or a decision of the callout.
`osapi cluster apply` must give the same result on each type: agents that are
joined, known and removable ([ADR 0070](0070-cluster-apply-is-the-contract.md)).

On osapi `main` at `cc519d7ac3`:

- The agent signs its answers and its registration. It does not sign its status
  events, facts, timeline, pending and file state, or its enrollment request.
  The registration has no sequence number.
- The controller seals only the secret values of a job. The rest of the job and
  each answer are plain text.
- Each agent has the same NATS role (`bus.RolePermissions`). Only the inbox is
  for one user. Thus each agent can read and write the keys, the consumers and
  the job subjects of each other agent. This is also true with a user for each
  agent.
- Only the role `join` can send the join request. An nkey server has no join.
- A revoked agent on a shared user can still take a job of `_any`.

## Decision

The admitted key of a machine is its identity on each auth type. The NATS user
is not. The design has six parts:

1. The agent signs each record that it writes, with its admitted key and a
   sequence number. Each reader ignores a record that the admitted key of that
   machine did not sign, and health shows it as a problem.
2. The controller seals the whole job. A job to one host has a job key, which
   the controller seals to the agent. A broadcast, to `_all`, `_any` or a label,
   is sealed one time with the fleet key. Each admitted agent gets the fleet
   key, sealed to its own key, and the fleet key rotates at each removal. Each
   agent seals each answer to the controllers: to the keyring of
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

The reason: the identity then does not depend on what the NATS administrator
gives osapi, so `apply` gives one result on each type.

## Rejected alternatives

- Signing only. Each record then verifies, but each agent can still read each
  job and each answer. On a shared user and on `none`, nothing else keeps the
  content of a job from a different agent.
- A job key sealed to each recipient of a broadcast. For 10,000 agents, each
  broadcast then has 10,000 seals, about 1.1 s, and 10,000 entries, about 16 MB.
  The answers of such a broadcast store about 270 MB with either choice. The
  fleet key seals one key for each agent only at a rotation.
- The NATS user as the identity. Only some types give a user for each agent. A
  shared user, `none` and the callout do not name one machine. The NATS
  administrator, not osapi, controls the user, so osapi cannot make it agree
  with the admission.

## Consequences

- One model holds for each auth type. A shared user and `none` still keep the
  content of a job and of an answer from a different agent. On those types, one
  agent can still delete or take a job of a different agent, and health says so.
- Each record has a signature of 3,374 bytes, which it stores as about 4,500
  characters. The answers of a broadcast to 10,000 agents store about 270 MB, so
  a large fleet needs a larger bucket of the jobs. A sealed key goes in its own
  entry, not in the job record, so a job has no limit of about 450 agents.
- A removed machine can read each broadcast until the rotation of the fleet key
  reaches the other agents. It can also read each broadcast of the old version
  that is still in the bucket. An admitted agent can read a job to a label that
  it does not have, but not its secret values.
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
- [Agent identity](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/agent-identity.md#the-identity-on-each-nats-auth-type)
- [Agent join](../components/osapi/agent-join.md#what-each-nats-setup-needs)
