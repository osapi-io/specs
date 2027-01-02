# 0090. One rollout has a disruption budget, and apply rolls the control hosts

- Date: 2027-01-01
- Status: accepted

## Context

Ordered work across hosts is built four ways today. Only the osapi version has a
rollout, and it has no rollback. An earlier decision ran a rollout of the
Cluster spec in batches. In the earlier design of high availability, the control
hosts that stay update each control host through the Cluster reconciler, one at
a time. A controller asks for a hand-off of its slice before its own update.

An earlier decision made each later host join as an agent. The Cluster
reconciler then runs the `install` behavior on that agent, also for a control
host.

In the design of osapi-io/osapi#2526, a person with the root key runs
`osapi apply` for each change of version. The apply signs the digests of the
build.

## Decision

osapi has one rollout. It has batches, a canary batch, a health gate, an
automatic revert and a disruption budget. The health gate has a minimum healthy
time, a health deadline and a progress deadline. The disruption budget is the
largest number of hosts of a label group that can be down at one time. Rollouts,
reboots and Workflows obey it.

The rollout is one module. The host reconciler and the state reconciler use it,
and a canned Workflow can call it.

`osapi apply` updates the control hosts over SSH, one at a time. The next host
starts when two gates pass: the member is live again, and NATS `Healthz` reports
each stream as current. The host reconciler rolls only the agent hosts. It runs
the install through the agent of each agent host. SSH is for this and for the
bootstrap, in parallel with a bound.

## Rejected alternatives

- The control hosts that stay update each control host. It needs a hand-off of
  leases, and a slice map that an assigner writes. The person runs `apply` for
  the signature anyway.
- The install of a control host through its agent. The controllers that run on a
  control host then update it.
- A rollout for each kind. Each then has its own gates and its own revert.

## Consequences

- Use case 5 works for each kind: a canary, a failed gate and an automatic
  revert.
- kubeadm and the servers of Nomad upgrade in the same way: one at a time, with
  a gate on health.
- An upgrade of the control plane needs SSH from the computer of the person.

## Sources

- osapi-io/osapi#2526, sections 8 and 9 (Changes to control hosts).
