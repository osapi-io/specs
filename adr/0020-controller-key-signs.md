# 0020. The key of the controller signs what an agent trusts

- Date: 2026-12-11
- Status: superseded by [0094](0094-a-root-key-signs-members-and-policy.md)

## Context

An agent must know that a record of a rotation of the NATS certificate comes
from the controller. NATS can have the auth type `none`, static users, or an
operator. A check that holds with only one auth type leaves the others open.

## Decision

The signature of the key of the controller is the check. It holds with each
`auth.type` of NATS, also `none`, and each agent already checks it. On 12
December 2026 the config of an agent got the same check. The controller signs
each config with a domain prefix, the machine ID and a version that only goes
up.

## Rejected alternatives

- The nkey of the NATS user of the controller. Static users and `none` have no
  nkey.
- The authorization of NATS: a request in the `reconcile` bucket, which no agent
  can write. With `none`, each client can write it.

## Consequences

An agent applies a config only when three things are true. A key of the
controller signed it, it names the machine of the agent, and its version is
higher than the last one. After a switch of its key, the controller signs each
stored config again.

## Sources

- [Who trusts whom](../components/osapi/agent-join.md#who-trusts-whom)
- [The config from the cluster](../components/osapi/configuration.md#the-config-from-the-cluster)
