# 0094. A root key of a person signs the member list and the policy, and a dangerous operation carries the signature of its requester

- Date: 2027-01-01
- Status: accepted

## Context

Each agent trusts the controller. A hacked controller can send each job to each
host. [ADR 0020](0020-controller-key-signs.md) makes the key of the controller
the check of what an agent trusts.
[ADR 0071](0071-controllers-trust-a-keyring.md) makes the controllers trust a
keyring of their own keys. [ADR 0040](0040-fleet-build-signatures.md) lets the
fleet sign its own builds with a build key.
[ADR 0043](0043-extension-approval.md) makes an admin approve each extension
before the fleet signs a build. Each of these keys is on a controller.

## Decision

A root key, which a person keeps offline, is the root of trust. It signs two
things: the member list, and the policy in the spec of the Cluster. It does not
sign each write of a spec.

- The member list has a version, and an agent refuses a lower one. Each member
  has an identity key on the list. The identity key signs the working keys of
  the member, which rotate with no person.
- A recovery key, which the agent pins at its join, can only sign a new root
  key.
- The policy gives, for each label, the kinds, the methods and the operations
  that it allows. It also has the enabled list, the digests of the builds and
  the digests of the extension modules. An agent refuses work that the policy
  does not allow.
- A dangerous operation carries the signature of the person who asks for it. The
  dangerous operations are exec, shell, a write of a user or a password, reboot
  and a read of a secret. The CLI signs with the key of the person, the UI with
  a passkey, and the SDK takes a signer. An MCP client cannot sign, so an AI
  agent asks a person through an Approval.

## Rejected alternatives

- The key of the controller as the root of trust (ADR 0020, ADR 0071). A hacked
  controller then signs what it wants.
- A build key on the fleet and an approval of each extension (ADR 0040, ADR
  0043). The digests in the signed policy do the same job, and a hacked
  controller cannot change them.

## Consequences

- A hacked controller cannot get past the policy, because the agent enforces it.
  It can still stop the work, and read the facts, the job data and the secrets.
- The vault key is wrapped only to the members on the current list. A removal
  makes a new vault key and encrypts each value again.
- A pinned digest needs a reproducible release. `osapi xbuild` prints the
  digests of its build.
- API tokens are EdDSA JWTs. The HS256 shared secret goes.
- A v0.4 agent pinned no root key. The controller key that it trusts signs one
  hand-off of the root key, so no host joins again.

## Sources

- osapi-io/osapi#2526, sections 9 (Keys in HA) and 11 (Identity and security),
  and principle 9.
