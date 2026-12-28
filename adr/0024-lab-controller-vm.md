# 0024. The lab runs NATS and the controller in a Linux VM

- Date: 2026-12-12
- Status: accepted

## Context

The hub of the lab is a Mac. NATS and the controller ran on it as launchd jobs.
`osapi install` installs services only on Linux with systemd. Thus the lab did
not install NATS and the controller as a customer does.

## Decision

NATS and the controller run in a Linux VM on the hub, `controller-1`. osapi
installs them there as it does at a customer. The Mac runs only Tart, the VMs
and Jaeger. The new hub started empty, and the old data stayed on the Mac.

## Consequences

The launchd jobs of NATS and the controller, and the firewall entry of osapi on
the Mac, are removed. Each run of the lab tests the install of the two roles on
Linux.

## Sources

- https://github.com/osapi-io/osapi-lab/issues/159#issuecomment-7660505600
- [Each component as its own user](../components/osapi-lab/README.md#each-component-as-its-own-user)
