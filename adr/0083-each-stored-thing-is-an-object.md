# 0083. Each stored thing is an object with metadata, a spec and a status

- Date: 2027-01-01
- Status: accepted

## Context

osapi has 13 stores. Each subsystem brought its own record shape. There are 24
job status values, 7 outcome sets, 8 state sets, 3 condition shapes and 4 event
shapes. The hostname is in 4 places. Desired state has 7 forms. A fix in one
shape does not fix the others (osapi-io/osapi#2526, section 3).

[ADR 0078](0078-the-cluster-spec-is-desired-state.md) keeps the Cluster spec as
desired state in its own bucket, `cluster`. The leases and the runtime status
are in the `reconcile` bucket. Each other subsystem keeps its own records.

## Decision

Each stored thing is an object. An object has metadata, a spec and a status. A
subsystem adds fields, not a shape.

- The metadata has the name, the labels, the `uid`, the `generation` and the
  `revision`. Each change of the spec adds 1 to the generation.
- The status has `observedGeneration` and conditions of one shape.
- The key of an object is `<kind>.<name>`. The `spec` and the `status` stores
  are apart, so the scope of an agent can write status and not spec.
- Each key that an agent writes starts with its machine ID, because a NATS
  permission is a key prefix.
- A write is a compare-and-swap on the revision. There are no field managers.
- An owner reference links an object to its owner. One garbage collector deletes
  what an owner leaves behind. Only the delete of a Host and of a Workflow has a
  finalizer.
- A watch is a list, then the stream of changes from a revision.
- The timeline has one event shape. osapi has one state set, one condition shape
  and one retry policy.

The 13 stores become 11, each with one purpose. The KV stores are `spec`,
`status`, `facts`, `control`, `secrets`, `jobs` and `timeline`. The others are
the file object store and the streams `JOBS`, `AUDIT` and `DLQ`. ADR 0078 keeps
desired state apart from status, the machine ID as the name of a host, and the
compare-and-swap on the revision. These parts stay.

## Rejected alternatives

- The `cluster` and `reconcile` buckets of ADR 0078, and a bucket for each
  subsystem. Each subsystem then keeps its own shape of status and event.
- Field managers, as Kubernetes has them. They let two writers own parts of one
  spec. Their cost is larger than their use, because one writer owns each object
  here.

## Consequences

- One generic API, CLI and UI page serves each kind, because each kind has the
  same shape.
- The facts are large and change often. Thus they have their own store, and the
  status of a Host has only their digest.
- A direct write to an item that a declared object manages on a host is refused,
  unless the write is forced. The timeline records a forced write.
- The tests use one JetStream harness in the process, with the stores of a role,
  in place of scripted KV expectations.
- The pages of the stores change with the phase that builds this model.

## Sources

- osapi-io/osapi#2526, section 5 (The object model) and principle 1.
