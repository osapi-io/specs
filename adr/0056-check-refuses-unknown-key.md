# 0056. A check refuses a key that osapi does not have, and a start warns

- Date: 2026-12-29
- Status: accepted

## Context

A key of a config file that osapi does not have does nothing. A misspelled
`agent.max_job` gives the default of `agent.max_jobs` in silence.
`osapi config validate` refuses such a key with the rule `key`
(osapi-io/osapi#2243). A start of the agent, the controller, the NATS server and
the signer logs a warning for such a key and continues. Before this decision,
nothing refused such a key in a config from the Cluster spec.

One run of the install of an upgrade copies the new binary first. Then the
broker of the new build runs the rest of the install, and writes each config
with the keys of the new release. A host that is not in the Cluster spec keeps
the file that the release before wrote. So does a host where the rest of the
install fails, such as at a migration. A key that the new release dropped can be
in that file.

## Decision

Each check of a config refuses a key that osapi does not have, with the rule
`key` and the name of the key:

- `osapi config validate`
- `osapi cluster validate`, and `osapi cluster apply` before it connects to a
  host
- the install of a config from the Cluster spec

A start warns of such a key, with its name and the fix, and continues. The
managed install writes each file of a host of the Cluster spec again, with only
the keys of the release that runs the install. Thus the first reconcile after an
upgrade removes a key that the new release dropped.

## Rejected alternatives

- A start that refuses the key. An agent with a key that the new release dropped
  stays down, and no reconcile can reach it to write the file again.
- A warning at each check, as at a start. A check runs before a change, so a key
  that does nothing can stop the change there.
- A list of the keys that each release removed, which a start accepts. A key
  that a release removes or renames stays a key of osapi, with a warning, for
  one minor release
  ([ADR 0082](0082-each-release-is-compatible-with-the-last-minor.md)). After
  that release, osapi does not have the key.

## Consequences

`osapi config validate` and `osapi cluster validate` give the same problem for a
key. A start never stops for a key that its release does not have. The warning
is in its log, and `osapi config validate` names the key. A host that is not in
the Cluster spec keeps the key until its operator removes it.

## Sources

- https://github.com/osapi-io/osapi/issues/2243
- [Validation happens before the process starts](../components/osapi/configuration.md#validation-happens-before-the-process-starts)
- [The config from the cluster](../components/osapi/configuration.md#the-config-from-the-cluster)
