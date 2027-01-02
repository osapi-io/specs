# The principles of osapi

This page is the frame of each design of osapi. It tells what osapi is, the use
cases that a design serves, and the rules that each design keeps. Read it before
you design or change a part of osapi. [Design](../../CONSTITUTION.md#design) in
the constitution has the rules that apply to each repository.

## What osapi is

osapi is a system controller for a Linux fleet. It is not a container
orchestrator. Its control plane holds three things: the desired state of each
host, the workloads of the hosts and the one-time operations on them.

osapi takes a mechanism from Kubernetes, Nomad or swamp when the mechanism fits
a system controller. It does not copy a mechanism only because one of these
tools has it.

## systemd is the runtime

systemd is the core runtime of each host. When osapi gives a workload a limit, a
sandbox, a timer or a credential, it sets a property of the unit. Then systemd
applies it: the CPU sets and the CPU weights, the memory, the IO, the QoS and
the sandbox. The code of osapi does not write cgroups or namespaces.

A limit of a workload names no runtime
([ADR 0062](../../adr/0062-workload-limits-name-no-runtime.md)), and each
workload runs outside `osapi.slice`
([ADR 0051](../../adr/0051-workloads-outside-osapi-slice.md)).

A container runs only as a systemd unit. The `docker` behavior is the one
exception today. It runs a container through the Docker CLI, with no unit.

## The fleet and the attackers

A design works on a fleet of up to 10,000 hosts.

osapi manages only Linux hosts. The agent refuses to start on a host that is not
Linux ([osapi](README.md)). A design adds no provider for a different operating
system.

A design tells what each of these four attackers can do to it, and what stops
each one:

- a hacked agent: code that runs as the user of the agent on one host
- a network attacker, who can read and change the traffic between the hosts
- a bad job or a bad behavior, which does harm to a host by error or by intent
- a hacked controller

Today each agent trusts the controller. Thus a design that limits a hacked
controller adds a new control.
[Who the design protects against](privileges.md#who-the-design-protects-against)
tells what the agent and the root broker promise to a job sender and to a hacked
agent.

## The use cases

A design names the use cases that it serves from this list, and its integration
tests cover them ([Integration tests](integration-tests.md)).

01. Install a fleet from one cluster file: one host or many, with or without
    high availability.
02. Add, remove and replace a host. Drain a host.
03. Declare the config of the hosts that have a label, and see the drift.
04. Run a system service with limits on CPU, memory and IO, with its secrets and
    with a health check.
05. Apply a change in batches, with a canary first, and roll it back.
06. Run an operation on a set of hosts, and see the result of each host.
07. Schedule work that occurs again, at a calendar time or at an interval.
08. Upgrade osapi on the fleet with no outage.
09. Continue after the loss of a controller or of a NATS server. Restore the
    fleet after a total loss.
10. Rotate the keys and the certificates.
11. Add the kind, the controller, the workflow or the API of a team, through an
    extension.
12. Tell who changed what, and when. Tell why a host is in its state.
13. An AI agent does each of these through the same API, CLI and skills as a
    person.

## The rules that stay

Each design keeps these rules. Each rule has its page or its ADR.

- Each release is compatible with the last minor release. A form that a change
  removes or renames continues to work, with a warning, for one minor release. A
  controller works with the agents of the last minor release. Stored state moves
  only through a migration
  ([ADR 0082](../../adr/0082-each-release-is-compatible-with-the-last-minor.md)).
- `osapi cluster apply` is the contract. Each option that osapi supports works
  through it. It refuses only a change that no reconciler and no SSH step can
  do, and then it gives the steps for a person
  ([ADR 0070](../../adr/0070-cluster-apply-is-the-contract.md)).
- Each default is the default of a cobra flag, and the flag binds to its key in
  viper. The code has no other default
  ([ADR 0048](../../adr/0048-defaults-in-flags.md)).
- The CLI and the UI show the same data. The API computes each value that a
  person reads ([The CLI](cli.md#output-comes-from-the-output-type)).
- The list of what happened is the timeline, in the UI, the CLI, the API and the
  docs. An entry of the timeline is an event ([The timeline](timeline.md)).
- Each action of the agent is confined. Each root call, each privileged step and
  each chain runs under an SELinux domain and an AppArmor profile of osapi
  ([ADR 0066](../../adr/0066-each-root-call-and-step-is-confined.md)).
- The audit entry and the spans are part of each design
  ([Audit and telemetry](../../CONSTITUTION.md#audit-and-telemetry-are-part-of-the-design)).
- gohai and osapi keep the same rules for the command line, the disclosure, the
  extensions and the skills
  ([The command line of gohai and osapi](../../ARCHITECTURE.md#the-command-line-of-gohai-and-osapi)).
- No new feature starts before the owner agrees to the plan of the whole system
  ([osapi-io/osapi#2526](https://github.com/osapi-io/osapi/issues/2526)).

## What this page does not cover

The target design of the whole system. The plan of osapi-io/osapi#2526 makes it,
and the owner decides it.

How each part operates. The pages that [osapi](README.md) links tell that.
