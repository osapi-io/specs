# 0016. The lab installs osapi with osapi

- Date: 2026-12-06
- Status: accepted

## Context

The lab installed NATS, the controller and the agents with Ansible roles. Thus a
run of the lab did not test the install and the orchestration of osapi itself.

## Decision

The lab installs and runs osapi with `osapi install` and `osapi cluster apply`.
The VMs and the images stay outside osapi, because osapi manages hosts, not the
hypervisor. On 12 December 2026 the scope became smaller: the two commands
replace only the roles that install NATS, the controller and the agents. Ansible
stays for the images, the VMs, the lock and the MCP server.

## Consequences

Each run of the lab also tests the install of osapi. A failure of the install
shows in the lab before a person installs osapi.

## Sources

- https://github.com/osapi-io/osapi-lab/issues/126
- https://github.com/osapi-io/osapi-lab/issues/126#issuecomment-7659515430
- [osapi-lab](../components/osapi-lab/README.md)
