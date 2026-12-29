# 0055. A start of osapi refuses a key that osapi does not have

- Date: 2026-12-29
- Status: accepted

## Context

`osapi config validate` refuses a key of a config file that osapi does not have,
such as a misspelled key, with the rule `key` (osapi-io/osapi#2243). A start of
the agent, of the controller and of the NATS server logged a warning for such a
key and continued. The reason was an upgrade to a release that drops a key. Each
agent with the key in its file would stay down, and osapi could not reach it to
correct the file.

A key that osapi does not have does nothing. A misspelled `agent.max_job` gives
the default of `agent.max_jobs` in silence, and the warning is only in the log
of the start. The cluster file already refuses a field that it does not have.

## Decision

Each start, and each command that reads the config, refuses a key of its file
that osapi does not have. The error has the rule `key` and the name of the key.
This applies to `osapi.yaml`, `controller.yaml` and `nats.yaml`. The install
refuses such a key in a config from the Cluster spec. A value that the operator
wrote and that osapi does not read is an error, not a warning.

The managed install writes each file of a host of the Cluster spec again. The
file gets the keys of the spec and the keys that the host keeps. It keeps only
the keys of osapi. Thus after an upgrade, the file of a host of the spec has
only keys of its release, and the agent starts.

## Rejected alternatives

- A warning at the start, as before. The value that the operator wanted does not
  apply, and nothing fails.
- A list of the keys that each release removed, which a start accepts. osapi
  keeps no backward compatibility
  ([ADR 0031](0031-no-backward-compatibility.md)).

## Consequences

`osapi config validate` and a start give the same problem for a key. A host that
is not in the Cluster spec gets no new file from a reconcile. After an upgrade
that drops a key, its operator removes the key from the file, as
`osapi config validate` names it.

## Sources

- [Validation happens before the process starts](../components/osapi/configuration.md#validation-happens-before-the-process-starts)
- [The config from the cluster](../components/osapi/configuration.md#the-config-from-the-cluster)
