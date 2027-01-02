# 0078. The Cluster spec is desired state in its own bucket, by machine ID

- Date: 2026-12-12
- Status: superseded by [0083](0083-each-stored-thing-is-an-object.md)

## Context

[ADR 0022](0022-cluster-spec.md) decided the store, the identity and the trust
of the Cluster spec, and one `config` for the whole cluster.
[ADR 0049](0049-cluster-file-takes-each-key.md) supersedes it, so that the
cluster file takes each config key, for the cluster and for a host. The other
decisions of ADR 0022 do not change.

## Decision

The other decisions of ADR 0022 stay:

- The spec is in its own bucket, `cluster`. The spec is desired state. The
  `reconcile` bucket holds the leases and the status of the runtime.
- A host is known by its machine ID, which `osapi cluster apply` reads over SSH.
  An address can change, and a host can have more than one.
- `osapi cluster apply` enables `install` on each host of the file. A host in
  the file is a host that the cluster manages.
- The labels of a host are in its line of the spec.
- A write names the revision that it read, and a different revision is a 409.
- Each reconcile runs `install update`, with a new pass each hour.
- `cluster:read` goes to each role that has `reconciler:read`, because the spec
  has no secret.

## Consequences

A second writer does not replace a change in silence. One rule finds each
difference on a host, and the audit log has an entry for each host each hour. A
host that leaves the cluster obeys
[ADR 0073](0073-nats-and-the-controllers-are-two-layers.md).

## Sources

- https://github.com/osapi-io/osapi/issues/1956
- [ADR 0022](0022-cluster-spec.md)
- [The rules of the spec](../components/osapi/reconcilers.md#the-rules-of-the-spec)
