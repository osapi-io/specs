# 0084. A Host object is the one record of a machine, named by its machine ID

- Date: 2027-01-01
- Status: accepted

## Context

Six records describe one machine. They are the registry, the agent state, the
agent config, the admission record, the name records and the host block of the
Cluster spec. The labels of a host come from six sources.

[ADR 0015](0015-held-hostname.md) keeps a hostname with its machine while the
machine is offline. A host that a person installed again gets an error, and a
person deletes the old admission by hand.
[ADR 0046](0046-labels-from-join-and-controller.md) takes the labels from the
join and the controller. [ADR 0047](0047-label-key-ownership.md) gives each
label key one owner: the cluster file or a person.

## Decision

A Host object is the one record of a machine. Its name is the machine ID. The
hostname is a field of the Host.

- The spec has the labels, the pool, the roles, `drained` and the settings of
  the agent. It also has the osapi version and the components of the host, and
  the enabled list.
- The status has the digest of the facts, the conditions, the version, the
  fingerprint and a summary of the Allocations of the host.
- The labels come only from the spec of the Host.
- A new machine ID at an address that the cluster knows is a replacement.
  `osapi apply` completes the replacement in one run. The finalizer of the old
  Host revokes it and frees its name.

## Rejected alternatives

- Keep the six records and make them agree. Each change then writes up to six
  records, and a read joins them.
- The rule of ADR 0015: a held name and a manual delete. A replaced disk or a
  new install then needs a person, in a design where `apply` does each step.
- Labels from the join and the controller (ADR 0046), with an owner for each key
  (ADR 0047). There are two writers and a rule of ownership. One spec with one
  writer needs neither.

## Consequences

- A person drains a host with `spec.drained`. The word is "drain", as in the
  rest of osapi.
- `osapi get hosts` and `osapi describe host` read one object.
- The registry, the agent config, the admission record and the name records go,
  with their pages, in the phase that builds the Host.

## Sources

- osapi-io/osapi#2526, section 7 (The agent and the Host).
- The words of the owner, in
  [osapi-io/osapi#2526](https://github.com/osapi-io/osapi/issues/2526#issuecomment-8299503169):
  the Host field is `spec.drained`.
