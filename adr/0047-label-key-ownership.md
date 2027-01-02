# 0047. Each label key of a host has one owner

- Date: 2026-12-28
- Status: superseded by [0084](0084-a-host-is-one-object.md)

## Context

For a host in the cluster file, `osapi cluster apply` writes the labels of the
file into the signed config of the agent. When the labels of the config are not
the labels of the file, it replaces all of them. This includes each label that a
person set with `osapi client agent config update`. Thus a label that a person
set on such a host went away at the next apply, and nothing told the person.

## Decision

Each label key of a host has one owner, and the stored Cluster spec is the
record of the owner. A key that the spec declares for a host belongs to the
cluster file. Each other key belongs to the person who set it with
`agent config update --labels`.

- `osapi cluster apply` writes only the keys of the spec. It removes a key only
  when the previous stored spec declared it for that host and the new spec does
  not.
- `agent config update --labels` refuses a key that the stored spec declares for
  the host, and names the cluster file. It sets or removes each other key.
- For a host that is not in the spec, each key belongs to a person, as before.

## Rejected alternatives

- The file owns each label of its hosts. A label that a person sets goes away in
  silence.
- `agent config update` only for the hosts outside the file. A person cannot add
  a label to a host of the file without an edit of the file.

## Consequences

The API shows the owner of each label, the file or a person. Thus the CLI and
the UI show the same
([Output comes from the output type](../components/osapi/cli.md#output-comes-from-the-output-type)).
A change of a label writes an audit entry and spans, as each change of a config
does.

## Sources

- [The labels in the signed config](../components/osapi/reconcilers.md#the-labels-in-the-signed-config)
