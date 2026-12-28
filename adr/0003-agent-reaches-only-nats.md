# 0003. An agent needs to reach only NATS

- Date: 2026-11-25
- Status: accepted

## Context

An agent must reach NATS to take a job. At many sites NATS is the only thing
that it can reach. Examples are a NATS leaf node in the site, an edge cluster,
and a NATS port that a firewall lets through. An agent that must also reach the
API of the controller needs a second route. That route breaks a join with no
person at such a site.

## Decision

An agent needs to reach NATS, and nothing else. The join, the config, the jobs
and the renewal of the credentials of an agent all go over NATS. The join string
carries the minimum that a first contact needs.

## Rejected alternatives

- An agent that also calls the API of the controller, for its join or its
  config. Each site then needs a route to the controller.

## Consequences

The config of an agent comes over the NATS connection that the join made. The
join over HTTPS stays, for a site where the API is the route that the agent has.
The two transports send the same signed request and get the same answer.
[ADR 0004](0004-nats-settings-from-join.md) follows from this decision.

## Sources

- [Why NATS is the transport](../components/osapi/agent-join.md#why-nats-is-the-transport)
