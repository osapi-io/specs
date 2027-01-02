# 0089. A Unit carries what systemd does, and a container runs as a portable service or nspawn

- Date: 2027-01-01
- Status: accepted

## Context

systemd is the runtime of osapi. osapi writes no cgroup or namespace code. But a
service gets its limits as raw unit text today, and it has no secret and no
health. The `docker` behavior runs a container through the Docker CLI, with no
unit.

[ADR 0001](0001-containers-through-gohai.md) reads the containers of a host
through the `docker` collector of gohai.
[ADR 0062](0062-workload-limits-name-no-runtime.md) keeps the limits of a
workload in one struct that names no runtime, and maps it to systemd and to
`docker create`. [ADR 0018](0018-systemd-239.md) keeps systemd 239, for RHEL 8.

## Decision

The Unit kind carries what systemd does for a workload:

- the resources, with slices as the QoS tiers. They are `AllowedCPUs`,
  `CPUWeight` and `CPUQuota`. They are also `MemoryMin`, `MemoryLow`,
  `MemoryHigh` and `MemoryMax`, `IOWeight` and the IO limits, `TasksMax`, and
  the NUMA and OOM policy
- the sandbox: the properties that the confined calls use
- the credentials: the secrets of a vault, as systemd credentials
- the health: the state of the unit, and a check command if the Unit has one
- the reload triggers: restart, reload, a signal or nothing, when a file or a
  secret that the Unit names changes

A workload runs outside `osapi.slice`, as ADR 0062 kept from ADR 0051. A
container is a portable service or an nspawn machine, as a field of the Unit.
The `docker` and `image` behaviors go. osapi reads the facts of a host through
gohai, and it reads no Docker facts.

systemd 239 stays the minimum, as ADR 0018 decided. Each property of a Unit
names the systemd version that it needs, from the release notes of systemd. A
host with an older systemd refuses that property, with a condition.

## Rejected alternatives

- Keep Docker as a second runtime (ADR 0001, ADR 0062). It has its own limits,
  its own health and its own logs, outside systemd. One runtime is simpler.
- Raise the minimum to the newest property. RHEL 8 then goes, and a host that
  needs no new property gets nothing from the change.

## Consequences

- The limits of a workload are properties of its Unit. The mapping to
  `docker create` goes.
- `AllowedCPUs` needs systemd 244, `LoadCredential` needs 247 and `MemoryMin`
  needs 240. These come from the release notes, not from a host.
- The limits of the components of osapi stay as
  [ADR 0050](0050-component-resource-limits.md) decided. The install writes the
  units of the components before a controller runs, so their limits are keys of
  the config, not Units.

## Sources

- osapi-io/osapi#2526, Decisions 6 and 13, and section 6 (Kinds).
