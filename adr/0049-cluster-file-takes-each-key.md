# 0049. The cluster file takes each config key, for the cluster and for a host

- Date: 2026-12-29
- Status: accepted

## Context

`config` of the cluster file sets the keys of each component that apply at a
start ([ADR 0019](0019-config-from-cluster-spec.md)). It is one set for the
whole cluster ([ADR 0022](0022-cluster-spec.md)), and each value is text. On
osapi `main`, the config has 208 keys:

| Keys | What `config` does with them                                                                        |
| ---: | --------------------------------------------------------------------------------------------------- |
|   95 | takes them                                                                                          |
|   97 | refuses them on purpose, because a new value can cut a host from the cluster                        |
|   13 | refuses them, because each holds a list or a map                                                    |
|    3 | cannot take them, because no component has them: `crypto.suite`, `debug` and `behaviors.sysctl.dir` |

A host cannot have a value of its own. The route checks each key alone, with the
`validate` tag of the key. Thus `apply` does not run the checks of
`config.Validate` that compare two keys, such as the check that
`controller.api.tls.cert_file` and `controller.api.tls.key_file` are set
together. Only the install on the host runs them.

## Decision

The cluster file takes each config key as its type: a number, a boolean, a text,
a list or a map. `config` at the top of the file is for the whole cluster. Each
host can have its own `config`, and a key of the host replaces the same key of
the cluster for that host.

```yaml
config:
  agent:
    agent.max_jobs: 8
    agent.facts.disabled: [docker]
hosts:
  - address: 192.0.2.11
    roles: [agent]
    config:
      agent:
        agent.max_jobs: 16
```

- A component takes each key that its config file can have. This includes
  `crypto.suite`, `debug` and the keys of `behaviors`.
- The keys that can cut a host from the cluster stay refused, for the cluster
  and for a host. `hostKeys` of `internal/clusterspec` stays the one list.
- The check is the check of the config files of osapi. For each host and each
  component, osapi builds the config from the defaults, then `config` of the
  cluster, then `config` of the host. Then it runs `config.Validate`.
- `osapi cluster validate --file <file>` runs the check and changes nothing.
  Each problem has its host, its component, its rule, its key, its message and
  its fix, in text and in `--json`.
- `osapi cluster apply` runs the same check first. When the check finds a
  problem, `apply` changes no host.

Hosts with different hardware need different values, and a list is a value as a
number is. One check for the two kinds of file gives one set of rules.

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

## Rejected alternatives

- One `config` for the whole cluster, as ADR 0022 has it. Two hosts with
  different hardware cannot get different values.
- Each value as text, with no list and no map. 13 keys stay out of the file, and
  each reader must parse the text again.
- A check of each key alone, as the route does now. A rule that compares two
  keys fails only at the install on the host.

## Consequences

This ADR supersedes ADR 0022. The set of the whole cluster stays, and the set of
a host replaces its keys for that host. ADR 0019 stays: the file on the host is
the one source that a component reads at its start.

A second writer does not replace a change in silence. One rule finds each
difference on a host, and the audit log has an entry for each host each hour. A
host that leaves the cluster obeys [ADR 0025](0025-hosts-and-roles-stay.md).

The spec keeps typed values, so the route, the install and the SDK take a list
and a map. The install on the host checks the file again, with the keys that the
host keeps. The output of `cluster validate` has the shape of
`osapi config validate` ([ADR 0032](0032-gohai-osapi-consistent.md)), and a
reference of the skill names it with its `--json`. `cluster validate` reads only
the file and changes no state, so it writes no audit entry. It makes the root
span `cluster.validate`, and in `apply` the check is a child span of
`cluster.apply` with the same name. The span has the count of problems, and no
value of a key.

## Sources

- https://github.com/osapi-io/osapi/issues/1956
- [The Cluster spec](../components/osapi/reconcilers.md#the-cluster-spec)
- [The route](../components/osapi/reconcilers.md#the-route)
- [The config from the cluster](../components/osapi/configuration.md#the-config-from-the-cluster)
