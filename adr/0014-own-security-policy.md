# 0014. osapi ships its own SELinux and AppArmor policy

- Date: 2026-12-06
- Status: accepted

## Context

Fedora, RHEL and openSUSE enforce SELinux, and Debian and Ubuntu enforce
AppArmor. On the SELinux hosts, each unit of the broker failed on the binds of
its allowlist ([ADR 0013](0013-call-unit-allowlist.md)). A behavior already
declares its root calls, the paths that it writes and its capabilities.

## Decision

osapi confines itself with its own policy on each Linux family. The module of
each distribution stays on. One generator writes the SELinux module and the
AppArmor profile from the declarations of the behaviors and the collectors.
Nobody writes a rule by hand. The first part lets systemd make the binds of a
unit of the broker. Then the policy of the agent limits what the agent reads and
runs. It was in complain mode first. Since osapi-io/osapi#2079, the two policies
enforce.

## Rejected alternatives

- A host with SELinux or AppArmor turned off for osapi. It removes a limit of
  the kernel from the process that manages the host.

## Consequences

A new or changed behavior changes the policy in the same pull request, and
`behavior-gen-check` fails when they do not agree. The policy covers the agent.
Each root call and step of the broker has its own domain too
([ADR 0066](0066-each-root-call-and-step-is-confined.md)).

## Sources

- https://github.com/osapi-io/osapi/issues/2011
- https://github.com/osapi-io/osapi/issues/2011#issuecomment-7492016269
- [The security policy of the agent](../components/osapi/security-policy.md)
