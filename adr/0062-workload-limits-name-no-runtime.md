# 0062. The limits of a workload name no runtime

- Date: 2026-12-29
- Status: superseded by [0089](0089-a-unit-carries-what-systemd-does.md)

## Context

[ADR 0051](0051-workloads-outside-osapi-slice.md) puts each workload that osapi
deploys outside `osapi.slice`, with its own limits. It gives a schedule and a
container the map of a component, `resources.systemd`. A map of the directives
of systemd names one runtime. A container of docker has no unit, so docker must
map each directive to a field of its `HostConfig`. A runtime that osapi can add
later, such as podman, containerd or launchd, has no directives of systemd. Thus
each such runtime maps the directives of a different runtime, or adds a map of
its own and a new input.

The DSL makes the flags of the CLI, the API, the SDK and the form of the UI from
the input type of a method. A typed field gets a flag, a schema with its rule,
and a refusal of its own.

## Decision

The limits of a workload are one struct, `types.Limits` of the SDK. It names no
runtime, and each provider maps it:

| Field                | systemd                       | docker create                            |
| -------------------- | ----------------------------- | ---------------------------------------- |
| `memory`             | `MemoryMax=`                  | `--memory`                               |
| `memory_reservation` | `MemoryLow=`                  | `--memory-reservation`                   |
| `cpus`               | `CPUQuota=`, 100% for one CPU | `--cpus`                                 |
| `cpu_weight`         | `CPUWeight=`                  | `--cpu-shares`, weight × 1024 / 100      |
| `tasks`              | `TasksMax=`                   | `--pids-limit`                           |
| `io_weight`          | `IOWeight=`                   | `--blkio-weight`, weight × 5, 10 to 1000 |

Thus a new runtime adds a mapping and no new input. A behavior of an extension
takes the same struct from the SDK, so its workloads have the same limits.

The rest of ADR 0051 stays. A workload runs outside `osapi.slice`. A service has
the limits that its own unit file gives. An install changes only the units of
osapi. A call or a step of the broker is not a workload, and runs in
`osapi-work.slice`. A unit that a behavior deploys never names `osapi.slice`, or
a slice whose name starts with `osapi-`, in `Slice=`. The caps of osapi come
from measurements of osapi, and osapi cannot know what a workload needs.

## Rejected alternatives

- The map of a component, `resources.systemd`, for a workload (ADR 0051). It
  names systemd. A runtime with no systemd then maps the directives of a
  different runtime, and the CLI has no flag for each limit.
- A map for each runtime, such as `resources.docker`. The caller must then know
  the runtime of the host, and each new runtime is a new input.

## Consequences

The CLI has a flag for each field, such as `--limits-memory`, because its
generator makes a flag for each field of a struct of flags. A size is a count of
bytes with K, M, G or T. It has no percent of the memory, because docker takes
no percent. The weights of docker are of cgroup v1, so a weight converts as
systemd converts it on cgroup v1. The read of each workload shows its limits. A
schedule reads them from its record, a service from its unit file, and a
container from `docker inspect`, through gohai. An OOM kill of a container, or
of a unit such as a service, is an `oom_killed` event in the timeline of its
host. The agent reads `Result=oom-kill` of a unit through gohai. It reads
`State.OOMKilled` of a container as root, through the read step `containers` of
docker. It compares each runtime on its own. A write of limits has the audit
entry and the span of its behavior. Each field that it gives is an attribute of
the span. A component keeps the map of
[ADR 0050](0050-component-resource-limits.md), because a component is a unit of
osapi on systemd, with directives that the lab measures.

## Sources

- [The limits of a workload](../components/osapi/built-in-behaviors.md#the-limits-of-a-workload)
- [ADR 0051](0051-workloads-outside-osapi-slice.md)
