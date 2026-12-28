# 0042. Each privileged call gets its own SELinux domain and AppArmor profile

- Date: 2026-12-27
- Status: accepted

## Context

A privileged call runs as `init_t` on an SELinux host, and with no AppArmor
profile. Only the sandbox of its systemd unit limits it
([ADR 0013](0013-call-unit-allowlist.md)). The policy of osapi covers the agent,
not the calls of the broker ([ADR 0014](0014-own-security-policy.md)).

## Decision

Each call of the root broker gets its own SELinux domain and AppArmor profile.
The generator of the policy writes them from what the call declares: the files
that it writes, the programs that it runs and its capabilities. Each call is
shown in enforcing mode on the four distributions of the lab.

## Rejected alternatives

- The sandbox of the unit as the only limit of a call, as decided on 11 December
  2026 (osapi-io/osapi#2074). A domain is a second limit, which the kernel
  enforces under the sandbox.

## Consequences

A call declares the files that it writes. `install` and `package` are equal to
root by design, so a domain gives them no new limit. A program such as `dnf` or
`docker` needs a change of domain.

## Sources

- https://github.com/osapi-io/osapi/issues/1064#issuecomment-8160311749
- https://github.com/osapi-io/osapi/issues/2074
- [What this page does not cover](../components/osapi/security-policy.md#what-this-page-does-not-cover)
