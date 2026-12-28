# 0004. The controller does not push NATS settings

- Date: 2026-11-27
- Status: accepted

## Context

The join gives an agent its first NATS settings, and the renewal gives it new
credentials. The agent reads its config over that NATS connection
([ADR 0003](0003-agent-reaches-only-nats.md)). A config that changes the NATS
server must come over the connection that it replaces. If the new settings do
not operate, the agent loses the controller, and cannot get a correction.

## Decision

The NATS settings of an agent come only from the join and its renewal. The
config that the controller keeps for an agent has no NATS settings. The Cluster
reconciler does not change them in the file of a component.

## Rejected alternatives

- NATS settings in the config of an agent, with a return to the old settings
  when the new ones fail. The agent must then close its connection, start its
  consumers again and keep the work in flight. A failure leaves a host that
  nobody can manage.

## Consequences

A new name of NATS needs a new join of each agent. A DNS name for NATS, in
`controller.join.urls`, lets a person move NATS with no new join. A new host
with the same name, and a new certificate, do not need a new join.

## Sources

- https://github.com/osapi-io/osapi/issues/1524
- [The config of the agent](../components/osapi/agent-join.md#the-config-of-the-agent)
