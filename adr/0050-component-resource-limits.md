# 0050. systemd and cgroups limit the resources of each component

- Date: 2026-12-28
- Status: accepted

## Context

The units of osapi have no resource directive. In the lab, NATS held 850 MB of
Go heap on a VM with 2 GB, with no `GOMEMLIMIT`. Under the integration suite,
the kernel stopped it because the VM had no free memory (OOM). The settings of
NATS do not cap its heap:

- `max_memory_store` of JetStream caps only the streams with memory storage. The
  streams of osapi use file storage.
- NATS keeps up to 64 MB in memory for each slow connection by default
  (`max_pending`). osapi has no key for it.

gohai v1.34.0 reads the facts that a limit needs
([What gohai reads](../components/gohai/collectors.md#what-gohai-reads)):

- the cgroup version and the controllers
- the version of systemd
- the IO scheduler of each disk
- the pressure stall information (PSI), and the use of each slice

RHEL 8 has systemd 239 ([ADR 0018](0018-systemd-239.md)), and it uses cgroup v1
by default. `IOWeight` has an effect only with the BFQ scheduler or with
`io.cost`.

## Decision

systemd limits the resources of each component of osapi through cgroups.

- The agent, the controller and NATS each have one map key,
  `<component>.resources.systemd`. Each entry of the map is a directive of
  systemd and its value, such as `MemoryHigh` or `CPUWeight`. The broker reads
  no config ([The root broker](../components/osapi/root-broker.md)), so its map
  is a key of the agent, `agent.broker.resources.systemd`.
- The map takes only the resource directives of systemd, from an allowlist. It
  refuses each other directive, such as `ExecStart` or `User`, because that
  directive changes what the unit runs or its sandbox.
- When the map sets `MemoryHigh`, the install sets `GOMEMLIMIT` of the service
  to a percent of it. Thus the garbage collector of Go frees memory before the
  kernel slows the process.
- osapi shows each directive that has no effect on a host, from the facts of
  gohai.

Each Linux family of osapi has systemd, and a cgroup limit applies to each
process of a unit.
[The resource limits of the units](../components/osapi/install.md#the-resource-limits-of-the-units)
has the slices, the check of each value and the defaults.
[The journal](../components/osapi/install.md#the-journal) has the limits of the
disk.

## Rejected alternatives

- A key for each directive, such as `nats.resources.memory_high`. Each new
  directive needs a new key and a new build.
- A map with no allowlist. A directive such as `CapabilityBoundingSet` changes
  the sandbox of the unit.
- A default cap of the IOPS. The correct cap depends on the disk, and an
  incorrect cap slows each write of NATS.
- Project quotas on `/var/lib/osapi` (rejected on 28 December 2026). They need a
  file system with project quotas and a mount option. Both change the host, not
  a unit of osapi.
- `max_memory_store` as the memory cap of NATS. It caps only the streams with
  memory storage.
- `MemoryHigh` with no `GOMEMLIMIT`. The garbage collector of Go does not read
  the cgroup, so the heap grows until the kernel slows the process.

## Consequences

The install writes the slices of osapi and the directives of its units. Each
write is a step of `install`, with the audit entry and the spans of the install.
A directive that systemd 239 does not have needs a path that 239 takes, or osapi
shows that it has no effect there. The API computes the list of the directives
with no effect. Thus the CLI and the UI show the same list
([Output comes from the output type](../components/osapi/cli.md#output-comes-from-the-output-type)).
The work that builds each limit measures its default in the lab, with the PSI
and the use of each slice from gohai. A host with no systemd, such as a macOS
host, gets none of these limits.

## Sources

- [What gohai reads](../components/gohai/collectors.md#what-gohai-reads)
- [The units of NATS and the controller](../components/osapi/install.md#the-units-of-nats-and-the-controller)
- [The root broker](../components/osapi/root-broker.md)
