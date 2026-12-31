# 0069. A narrow step compare of install reads the trust for the plan

- Date: 2026-12-30
- Status: accepted

## Context

[ADR 0066](0066-each-root-call-and-step-is-confined.md) gives each call and each
step a domain and a profile of osapi. A broad domain denies the files of the
trust. Only the steps `install` and `uninstall` of install get the trust domain.

The step `plan` of install runs each program, so its unit is broad. The plan
compares the files of the trust that the install would write with the files on
the host:

- the directories of the keys and of the store of NATS
- the copy of the public key of the controller for NATS
- the copies of the credentials of NATS in `nats-auth` of the controller
- `account.jwt` of NATS, which NATS signs again when the binary gives a role
  other permissions

A broad domain cannot read these files. In the lab, `install get` of the
controller failed with permission denied on AppArmor. On SELinux, the plan could
not read the status of the key directory of NATS. Thus the plan did not show
steps that the install does.

A first fix gave the step `plan` a kind of its own, the trust reader. Its domain
is a broad domain that also reads `osapi_secret_file`. Its profile is a broad
profile that denies only a write of the files of the trust. That unit runs each
program and reads each key of the host.

## Decision

This decision amends ADR 0066 for the step `plan` of install. The step `compare`
of install is narrow. It is the only unit other than `install` and `uninstall`
that reads the files of the trust. It reads each file of the trust that the plan
needs. It runs no program, writes nothing, and connects to no other host. It
gives only the state of each file:

- `same`: the host has the file as the install would write it
- `differs`: the host has the file, but not as the install would write it
- `absent`: the host does not have the file

No content and no digest of a file goes out of the step. Its domain is
`osapi_step_install_compare_t`, a narrow domain that also reads
`osapi_secret_file`. Its profile is `osapi-step-install-compare`, a narrow
profile that denies only a write of the files of the trust.

The agent runs the step `compare`, and then the step `plan` with the states that
`compare` gave. The step `plan` stays broad and reads no file of the trust. Thus
the plan stays exact, and the domain of the plan, which runs each program,
cannot read a key.

## Rejected alternatives

- The trust reader as built. Its domain runs each program and reads each secret.
  A program that the plan runs can then read the keys and send them to a
  different host.
- The plan reads only the metadata of the files of the trust: the status, the
  mode and the owner. The plan then cannot compare the content of a copy, such
  as the credentials in `nats-auth` of the controller, and the plan is not
  exact.

## Consequences

The step `plan` is a broad unit, as ADR 0066 says. The read of the trust is in
one narrow unit, and a review reads it with the two steps of the trust domain.
`securitypolicy` names the step `compare` of install as the only unit that reads
the trust, as it names the two steps of the trust domain. When the plan needs a
new file of the trust, the step `compare` must give its state first.

`install get` runs two steps through the broker. Each step has its span
`privileged.step` and its record of the broker. The record of `compare` has only
its components. `osapi install` makes its plan as root outside the broker. That
plan reads the files of the trust in its own process, as the install does.

## Sources

- https://github.com/osapi-io/specs/pull/1028
- https://github.com/osapi-io/osapi/pull/2442
- [ADR 0066](0066-each-root-call-and-step-is-confined.md)
- [The plan of install](../components/osapi/security-policy.md#the-plan-of-install)
