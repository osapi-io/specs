# 0066. Each root call and each privileged step runs in a domain and a profile of osapi

- Date: 2026-12-30
- Status: accepted

## Context

[ADR 0042](0042-confined-calls.md) gives each call of the root broker its own
SELinux domain and AppArmor profile. Its consequences exempt `install` and
`package`, because they are equal to root by design. On osapi `main` at
`307cab84b2`, the code makes the exception wider:

- `Behavior.Confines` in `internal/behavior/confine.go` gives no domain to a
  call that is `RootEquivalent()` or that has `Writes("*")`. It also gives none
  to a call that relaxes `ProtectSystem` on the call or on its behavior.
- `securitypolicy.Units` in `internal/securitypolicy/confine.go` makes a unit
  only for a root call that `Confines` accepts. Thus no privileged step gets a
  domain. A privileged step needs root
  ([ADR 0039](0039-privileged-means-root.md)), and 17 behaviors have one.
- 14 behaviors declare `RootEquivalent()`: certificate, command,
  container/docker, container/image, directory, group, install, packages,
  service, sshkey, sysctl, updatepackages, user and managedfile. `file` writes
  through the steps of `managedfile` that are `RootEquivalent()`. `file`,
  `directory` and `packages` relax `ProtectSystem` on the behavior. Steps of
  `install` and `command` relax it on the step.
- On SELinux, the unit of such a call runs in `init_t`. The broker and the unit
  of each step run in `unconfined_service_t`. The `const` block of
  `brokerDomain` and `unitDomain` in `internal/securitypolicy/securitypolicy.go`
  has the two domains. On AppArmor, these units have no profile.

```sh
cd ~/git/osapi-io/osapi
rg -l 'RootEquivalent\(\)' -g '!*_test.go' internal/behaviors pkg/sdk/extension/behaviors | xargs -n1 dirname | sort -u
rg -l 'Privileged\(' -g '!*_test.go' internal/behaviors pkg/sdk/extension/behaviors | xargs -n1 dirname | sort -u
```

No ADR recorded the wider exception. Thus a review that compared the code with
ADR 0042 found an exception there, and passed the code.

## Decision

Each thing that the agent does runs under an SELinux domain and an AppArmor
profile of osapi, with no exception. This is each root call, each privileged
step, and each chain of behaviors, such as a write of `file` through the steps
of `managedfile`. The agent itself already runs in `osapi_agent_t`
([ADR 0014](0014-own-security-policy.md)). The generator writes each domain and
each profile from what the call or the step declares.

- A call or a step that is equal to root by design gets a broad domain, except
  the two steps of the trust domain below. The broad domain still denies the
  files of the trust of osapi:
  - the keys of the signer, of the controller and of the agent
  - the audit log
  - the config of the broker
  - the policy module of osapi
- The steps `install` and `uninstall` of the `install` behavior get a domain and
  a profile of their own, the trust domain. That domain is the only domain of a
  call or a step that can write the files of the trust. The install puts them on
  the host, and the uninstall removes them. The agent writes its own keys in
  `agent.pki.key_dir` in its own domain, `osapi_agent_t`, when it joins over
  NATS and when it renews them.
  - An upgrade of the agent through the controller runs the step `install`. The
    step loads the policy module with `semodule`, writes and loads the AppArmor
    profile, and writes the config and the keys of each component.
  - A `delete` of `install` runs the step `uninstall`. The step removes the
    policy module with `semodule -r` and the AppArmor profile with
    `apparmor_parser -R`. With `purge`, it also removes the config of the agent,
    the config of the broker, and the directories of the keys of each component.
  - When the agent removes itself, the transient unit `osapi-uninstall` of
    `systemd-run` runs the step `uninstall` later, outside the broker. That unit
    also runs in the trust domain.
- A program that has its own domain, such as `rpm` and `dnf`, `dpkg` and `apt`,
  or `docker`, runs through a transition to that domain. The deny list of osapi
  does not apply in that domain. `rpm_t`, a scriptlet in `rpm_script_t`, or a
  container of `container_runtime_t` with a bind mount of `/` can write the
  files of the trust. Thus the deny list is not a limit of `packages` or of
  `container/docker`.
- `file` and `directory` write only the paths of a write allowlist. The
  allowlist is the default of a cobra flag that is bound to viper
  ([ADR 0048](0048-defaults-in-flags.md)), and the generator writes the policy
  from it.
- The name of each domain and each profile has the name of its behavior. Thus a
  refusal names the behavior.

A call that is equal to root can change the trust of osapi. Only the kernel can
stop that, because the sandbox of the unit and the checks of the broker let the
call do what root does. The kernel does not stop the steps `install` and
`uninstall`, because the trust domain loads and removes the policy. Thus the
trust domain can also load a policy that removes the deny list of each other
domain. The limits of the two steps are the enabled list of the broker and
`AdminOnly` on `update` and `delete` of `install`. In the policy, the two steps
are the only calls or steps that write the files of the trust. The agent writes
only its own keys. Thus a review reads one rule for the two steps.

## Rejected alternatives

- The exception of ADR 0042 and of `Confines()`. It gives no domain to a call
  that is equal to root, because a domain gives it no new limit. That is not
  correct. A broad domain still denies the files of the trust of osapi. Each
  denial also has the label of the call.
- A broad domain for the steps of `install` that denies the files of the trust.
  The upgrade of the agent writes these files and the `delete` removes them, so
  the upgrade and the `delete` fail.
- `install` with no domain, as the one exception. The check that fails a call
  with no domain then needs a list of exceptions. `Confines()` is such a list,
  and it made the exception of ADR 0042 wider.
- The sandbox of the unit as the only limit of a call, as decided on 11 December
  2026 (osapi-io/osapi#2074). [ADR 0013](0013-call-unit-allowlist.md) records
  the allowlist of that sandbox. ADR 0042 rejected this option, because a domain
  is a second limit that the kernel enforces under the sandbox.

## Consequences

Each behavior and each step declares what it touches. That is the files that it
writes, the programs that it runs, its capabilities, and the services of D-Bus
and the sockets that it uses. `Confines()` and the list of units with no domain
go away. A check fails a behavior when the policy does not confine one of its
calls or steps. A new program with its own domain needs a transition in the
generator before a behavior can run it. The steps `install` and `uninstall`
declare the files of the trust that they write and remove, in place of the two
`Writes("*")` in `internal/behaviors/install/steps.go`. The step `uninstall`
starts the unit `osapi-uninstall` with `systemd-run` in the trust domain and its
profile.

[ADR 0069](0069-a-narrow-compare-step-reads-the-trust.md) amends this decision
for the step `plan` of `install`. A narrow step `compare` of `install` reads the
files of the trust for the plan, and the step `plan` stays broad.

The lab shows each behavior in enforcing mode, with SELinux on Fedora and
openSUSE, and with AppArmor on Ubuntu and Debian. Until this is built, the code
keeps the exception, and the pages that tell the exception link this ADR.

## Sources

- https://github.com/osapi-io/specs/pull/1022
- https://github.com/osapi-io/osapi/issues/2074
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/internal/behavior/confine.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/internal/securitypolicy/confine.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/internal/securitypolicy/securitypolicy.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/internal/behaviors/install/steps.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/internal/behaviors/install/linux.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/internal/behaviors/install/plan.go
- [ADR 0008](0008-root-broker.md), [ADR 0013](0013-call-unit-allowlist.md),
  [ADR 0014](0014-own-security-policy.md),
  [ADR 0039](0039-privileged-means-root.md), [ADR 0042](0042-confined-calls.md),
  [ADR 0048](0048-defaults-in-flags.md),
  [ADR 0069](0069-a-narrow-compare-step-reads-the-trust.md)
- [The policy of a call and of a step](../components/osapi/security-policy.md#the-policy-of-a-call-and-of-a-step)
