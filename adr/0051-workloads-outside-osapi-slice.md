# 0051. The limits of osapi never cover a workload

- Date: 2026-12-29
- Status: superseded by [0062](0062-workload-limits-name-no-runtime.md)

## Context

osapi deploys workloads on a host: a service, a schedule and a container. A
service and a schedule are units with the name `osapi-<name>`, as the units of
osapi are ([Services](../components/osapi/built-in-behaviors.md#services),
[Schedules](../components/osapi/built-in-behaviors.md#schedules)).
[ADR 0050](0050-component-resource-limits.md) puts the components in
`osapi.slice`, with caps that the lab measures for osapi. A workload in that
slice shares the caps of the agent. A large workload can then stop the agent,
and the host has no management.

## Decision

A workload that osapi deploys runs outside `osapi.slice`, with its own limits.

- A service has the limits that its own unit file gives.
- A schedule takes the same map as a component, `resources.systemd`. osapi
  writes its directives in the service of the schedule.
- A container of the `docker` behavior takes the same map. The behavior maps it
  to the resource fields of the `HostConfig` of Docker, which the flags of
  `docker create` set. It refuses a directive that has no field there.
- An install changes only the units of osapi: the units of the components and
  the two slices. It does not change a unit that a behavior deployed, also when
  its name starts with `osapi-`.
- A call or a step of the broker is not a workload, also when it runs a command
  of `osapi client node command exec`. It is work of osapi that ends with its
  job, so it runs in `osapi-work.slice` with the caps of osapi.

The caps of osapi come from measurements of osapi, and osapi cannot know what a
workload needs.

## Rejected alternatives

- Workloads in `osapi.slice` or in `osapi-work.slice`. They share the caps of
  osapi, and a large workload slows or stops the agent.
- One slice of osapi for all workloads, with default caps. A default cap is a
  guess about a workload, and a cap that is too low stops it.

## Consequences

A unit that a behavior deploys never names `osapi.slice`, or a child of it, in
`Slice=`. A limit of a workload is input of its behavior. Thus its write has the
audit entry and the spans of that behavior, and the help and the skill of the
behavior name the map. A schedule stays a systemd timer
([ADR 0012](0012-systemd-timers.md)), and its service gets the directives.

## Sources

- [Services](../components/osapi/built-in-behaviors.md#services)
- [Schedules](../components/osapi/built-in-behaviors.md#schedules)
- [Containers](../components/osapi/built-in-behaviors.md#containers)
