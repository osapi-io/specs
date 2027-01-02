# 0019. The config of a component comes from the Cluster spec

- Date: 2026-12-11
- Status: superseded by [0098](0098-one-verb-set-over-one-manifest-format.md)

## Context

A host needs only a join string and the file that the install writes. The rest
of the config of a component must come from the cluster. The rule of 6 December
2026 (osapi-io/osapi#1946) was that each component reads each key from a bucket
and watches it.

## Decision

The config comes from the Cluster spec in two ways. For a key that applies at a
start, the Cluster reconciler writes the config file of each component through
the install, and restarts what changed. The file stays the one source that a
component reads at its start. For a key that applies at once, the controller
keeps a signed config for each agent in the `reconcile` bucket. The agent reads
it every 10 seconds. `osapi client agent config update` writes these keys.

## Rejected alternatives

- Each component watches each key in a bucket. A component validates its config
  one time, at its start, and the NATS server cannot read a bucket before it
  starts.

## Consequences

An edit of a file that the reconciler manages goes away at the next reconcile,
so an edit goes in the spec. The reconciler does not change the NATS settings
([ADR 0004](0004-nats-settings-from-join.md)).

## Sources

- https://github.com/osapi-io/osapi/issues/1953
- [The config from the cluster](../components/osapi/configuration.md#the-config-from-the-cluster)
