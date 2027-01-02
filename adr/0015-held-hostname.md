# 0015. A name stays with its machine while the machine is offline

- Date: 2026-12-06
- Status: superseded by [0084](0084-a-host-is-one-object.md)

## Context

The controller sends a job and its sealed secrets to a hostname. The check of a
new name read the registry of the agents that are online. Thus the name of an
admitted machine that was offline was free, and a different machine could take
it.

## Decision

The controller refuses a hostname that an admitted machine holds, online or
offline. The check reads the admitted records, not the registry. The same
machine ID keeps its name. A host that a person installed again gets an error
that names `osapi client admission delete --machine-id` with the ID of the old
machine.

## Rejected alternatives

- A check of the agents that are online. A name that a different machine takes
  while its machine is down gets the jobs and the secrets of that name.

## Consequences

A person deletes the admission record of the old machine before a new install
takes its name. A join, an admit and a rename make the same check.

## Sources

- https://github.com/osapi-io/osapi/issues/2033#issuecomment-7474130322
- [A name is for one machine](../components/osapi/agent-identity.md#a-name-is-for-one-machine)
