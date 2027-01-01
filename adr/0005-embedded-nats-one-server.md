# 0005. The embedded NATS server stays one server

- Date: 2026-11-27
- Status: superseded by [0072](0072-nats-and-the-controllers-are-two-layers.md)

## Context

osapi embeds a NATS server for a small install. A cluster of NATS servers
continues to run the jobs when one server stops. To make the embedded server a
cluster, osapi must manage the routes, the replicas and the recovery of the
cluster.

## Decision

The embedded server is one server, and osapi does not make it a cluster. When
the jobs must continue after a server stops, an admin runs a NATS cluster. The
controller and the agents connect to it.

## Rejected alternatives

- A cluster of embedded servers that osapi manages. It gives a second server
  with no second product. But osapi then owns the operation of a NATS cluster.

## Consequences

The embedded server refuses a cluster. On 12 December 2026, the lab got a mode
with a cluster of three servers, and the embedded server stayed its default.
`just int` runs in each mode, so the single server stays tested.

## Sources

- [The embedded server refuses a cluster](../components/osapi/transport.md#the-embedded-server-refuses-a-cluster)
- https://github.com/osapi-io/osapi-lab/issues/166#issuecomment-7657931741
