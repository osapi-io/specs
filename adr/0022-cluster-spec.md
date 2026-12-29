# 0022. The Cluster spec is desired state in its own bucket, by machine ID

- Date: 2026-12-12
- Status: superseded by [0049](0049-cluster-file-takes-each-key.md)

## Context

`osapi cluster apply` writes a Cluster spec from a cluster file, and the Cluster
reconciler makes each host agree with it. The design had to tell where the spec
is and how a host is known. It also had to tell what a host of the file trusts,
and how osapi finds two writers and a drift.

## Decision

- The spec is in its own bucket, `cluster`. The spec is desired state. The
  `reconcile` bucket holds the leases and the status of the runtime.
- A host is known by its machine ID, which `osapi cluster apply` reads over SSH.
  An address can change, and a host can have more than one.
- `osapi cluster apply` enables `install` on each host of the file. A host in
  the file is a host that the cluster manages.
- `config` is one set of keys for each component in the whole cluster. The
  labels of a host are in its line of the spec.
- A write names the revision that it read, and a different revision is a 409.
- Each reconcile runs `install update`, with a new pass each hour.
- `cluster:read` goes to each role that has `reconciler:read`, because the spec
  has no secret.

## Consequences

A second writer does not replace a change in silence. One rule finds each
difference on a host, and the audit log has an entry for each host each hour. A
host that leaves the cluster obeys [ADR 0025](0025-hosts-and-roles-stay.md).

## Sources

- https://github.com/osapi-io/osapi/issues/1956
- [The Cluster spec](../components/osapi/reconcilers.md#the-cluster-spec)
