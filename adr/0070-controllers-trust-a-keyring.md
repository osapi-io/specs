# 0070. The controllers trust a keyring of their own keys

- Date: 2027-01-01
- Status: accepted

## Context

osapi-io/osapi#2298 asks for controllers that all serve the API and reconcile at
the same time. Each controller has its own keys, so a second controller fails on
the fleet. On osapi `main` at `cc519d7ac3`:

- The signer of each controller makes its own controller key, build key and
  vault keys ([ADR 0044](0044-key-signer.md)). `osapi pki key create` refuses to
  import a key.
- An agent verifies a job against the current, the previous and the next key of
  one controller (`VerifyWithGrace` in `internal/pki/rotation.go`). It refuses a
  job that a second controller signed.
- The NATS process trusts one `controller.pub` (`internal/config/trust.go`).
- An API token is an HS256 JWT. Without `controller.api.security.signing_keys`,
  each controller makes its own key, so a token from one fails on another.
- The `nats` vault encrypts with one AES-256-GCM key in the signer of one host.
- Each controller already has its own build key, in a list in NATS.

## Decision

Each controller keeps its own keys in its own signer, and no key leaves its
host. The fleet trusts the keyring: a record in NATS with the public keys of
each member controller. A controller becomes a member as an agent joins: an
admin or `osapi cluster apply` admits it, then a member adds its entry. A member
signs each version with a key of the version before it, and the first version
has the key of the first controller.

- An agent verifies a job against each controller key of the keyring. Each
  controller rotates its own key in its own entry.
- An API token is an EdDSA JWT, and the controller that issues it signs it. Each
  controller verifies it against the keyring. HS256 goes.
- The keyring is the set of the trusted build keys.
- Each secret of the `nats` vault has its own data key. The data key is wrapped
  to the X25519 public key of each member, as `age` does for each recipient.
- osapi's NATS account lists the signing keys of each member.

The reason is the signer rule: a key stays on one host, so the loss of a host is
the loss of its keys only.

## Rejected alternatives

- One set of keys that the install copies to each controller. A key is then on
  many hosts, a rotation must reach each host, and the rule of ADR 0044 breaks.
- One signing service that each controller calls. It is one point of failure
  again.

## Consequences

- A new controller is an admission and a new version of the keyring, not a copy
  of keys.
- A member that an attacker holds can add a key to the keyring. A controller key
  already has that trust, because it signs each job.
- Each version of the keyring is its own key, made with KVCreate. An agent that
  missed a version verifies each version after its own, in order. Thus a removed
  member cannot sign a version that an agent takes.
- The admission of a member wraps each data key for it. The removal of a member
  encrypts each value again under a new data key.
- An admin's NATS server with the auth callout in config mode names one issuer
  key. Thus that mode serves one controller.
- Phase 1 of
  [the build order](../components/osapi/high-availability.md#the-build-order)
  changes the pages of agent identity, the signer, vaults, the builds of the
  fleet and the message bus. HS256 tokens get no period of compatibility
  ([ADR 0031](0031-no-backward-compatibility.md)).

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- [High availability](../components/osapi/high-availability.md#the-keyring)
