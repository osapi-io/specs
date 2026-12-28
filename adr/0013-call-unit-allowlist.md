# 0013. An allowlist of /etc limits each call of the broker

- Date: 2026-12-06
- Status: accepted

## Context

The broker runs a call in a unit with uid 0 and a small bounding set. A process
with uid 0 still reads each file that root owns and that has the read bit of its
owner, with no capability. A deny list of the secrets of `/etc` missed files
that held secrets.

## Decision

The unit of a call that is not `RootEquivalent()` gets an allowlist of `/etc`.
`/etc` is an empty tmpfs (`TemporaryFileSystem=`), and the unit binds into it
only the files that the call reads (`BindReadOnlyPaths=`) and writes
(`BindPaths=`). The allowlist is the one design on each host. On an SELinux or
AppArmor host, the policy of osapi lets systemd make the binds
([ADR 0014](0014-own-security-policy.md)).

## Rejected alternatives

- A deny list of the trees that hold secrets. A new file with a secret is open
  until somebody adds it to the list.

## Consequences

A behavior declares each path under `/etc` that its call reads.
`behavior validate` and `just int` show each call on each Linux family. The lab
found that on Fedora and openSUSE each call unit failed on its binds until the
SELinux module of osapi came.

## Sources

- https://github.com/osapi-io/osapi/issues/1960#issuecomment-7473745346
- https://github.com/osapi-io/osapi/issues/1960#issuecomment-7488873451
- [The sandbox of a call](../components/osapi/root-broker.md#the-sandbox-of-a-call)
