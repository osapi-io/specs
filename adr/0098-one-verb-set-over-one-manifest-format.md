# 0098. One verb set works on one manifest format, and osapi apply is the contract

- Date: 2027-01-01
- Status: accepted

## Context

osapi has 285 CLI commands with 46 verbs, 181 API routes and 261 config keys.
Desired state has 7 forms. [ADR 0065](0065-cluster-also-uses-the-api.md) puts
each command that uses the API under `client`, with `<resource> <verb>`.
[ADR 0019](0019-config-from-cluster-spec.md) takes the config from the Cluster
spec, with a signed config for each agent.
[ADR 0049](0049-cluster-file-takes-each-key.md) lets the cluster file take each
config key. [ADR 0070](0070-cluster-apply-is-the-contract.md) makes
`osapi cluster apply` the contract of each shape that osapi supports.

## Decision

One manifest format declares each object: `kind: Cluster`, `Host`, `Unit`,
`Workflow` and the other kinds. It replaces the cluster file, the stored spec,
the signed agent config and the labels of a token.

The API is `/api/v1/<kind>[/<name>][/status|/plan|/timeline]`, with watch, and
an operation is a subresource. The CLI has the verbs of kubectl and nomad:

```text
osapi get <kind> [name]        osapi apply -f <file>     osapi plan -f <file>
osapi describe <kind> <name>   osapi delete <kind> <name>
osapi timeline [<kind> <name>] osapi logs <unit|job>     osapi exec <host> -- ...
osapi run <operation> ...      osapi approve|deny <name> osapi rollout status|undo
osapi snapshot save|restore    osapi install|uninstall|reset        (local admin)
```

`osapi apply -f` is the contract of ADR 0070. Each option that osapi supports
works through it. When the cluster is not up, it installs over SSH, from the SSH
config of the client. `osapi.yaml` is a bootstrap file of about 30 keys. Each
default is a flag default bound to viper
([ADR 0048](0048-defaults-in-flags.md)).

## Rejected alternatives

- The place of a command tells where it runs (ADR 0065). It gives 285 commands,
  and one resource has different verbs in different groups.
- Each config key in the cluster file and the Cluster spec (ADR 0019, ADR 0049).
  It gives a second form of the config of each host.

## Consequences

- About 55 commands replace 285. A person meets one binary, one cluster file,
  one keys directory, and SSH for the first install.
- `osapi cluster apply` and the other old forms stay one minor release as
  deprecated aliases. `--selector` names the hosts, and `--target` stays one
  minor release as its deprecated alias.
- The supported NATS shapes narrow to operator mode
  ([ADR 0092](0092-nats-in-operator-mode-only.md)).
- The check of ADR 0048 also finds durations in the code.

## Sources

- osapi-io/osapi#2526, sections 2a and 12 (The surface).
- The words of the owner, in
  [osapi-io/osapi#2526](https://github.com/osapi-io/osapi/issues/2526#issuecomment-8299503169):
  `selector` is the one word for a set of hosts.
