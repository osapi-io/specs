# 0071. The controllers trust a keyring of their own keys

- Date: 2027-01-01
- Status: superseded by [0094](0094-a-root-key-signs-members-and-policy.md)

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
- A controller signs the JWTs of NATS users with three scoped signing keys, and
  osapi's account JWT with one operator signing key. Each controller connects
  with the one static `controller.creds`.
- Each controller already has its own build key, in a list in NATS.

## Decision

Each controller keeps its own keys in its own signer, and no key leaves its
host. The fleet trusts the keyring: a chain of signed versions in NATS with the
public keys of each member controller. A controller joins the keyring as an
agent joins the fleet: an admin or `osapi cluster apply` admits it, then a
member adds its entry.

- The first version has the key of the first controller. The `current`
  controller key of a member of version N signs version N+1.
- Each version is its own key, and its KVCreate is its only write. No controller
  deletes a version, and a reader refuses a version key with a second entry.
- An agent verifies a job against each controller key of the keyring. Each
  controller rotates its own key in its own entry.
- An API token is an EdDSA JWT, and the controller that issues it signs it. Each
  controller verifies it against the keyring. Phase 3 removes HS256.
- The keyring is the set of the trusted build keys.
- The vault wraps the data key of each secret to the public key of each member,
  as `age` does for each recipient. The wrap is the seal of the suite `hybrid`
  of today: HPKE MLKEM768-P256, then AES-256-GCM. The FIPS build approves it
  ([ADR 0028](0028-one-fips-binary.md)).
- The keys of each member are of that suite. Each signature is Ed25519 and
  ML-DSA-65.
- osapi's account JWT lists the four scoped signing keys of each member, and the
  operator JWT lists the operator signing key of each member. The account JWT is
  one record in NATS, which a member changes with a CAS.

The reason is the signer rule: a key stays on one host, so the loss of a host is
the loss of its keys only.

## Rejected alternatives

- A root key that certifies each controller. The home of the root key makes one
  controller special, or it makes the addition of a controller a manual step.
  The removal of a controller also needs a list of revoked certificates.
- Shared keys: one set of keys that the install copies to each controller. A
  rotation must reach each host, and a removal rotates the keys on each host. A
  signature also does not tell which controller signed.
- An external KMS. It is a new dependency, and an outage of the KMS stops each
  signature of the fleet.

## Consequences

- In each model, a controller that an attacker holds can sign until a removal.
  Thus the keyring gives a clean removal and a signature that names its
  controller. It does not make the damage of one controller smaller.
- A new controller is an admission and a new version of the keyring, not a copy
  of keys.
- A member that an attacker holds can add a key to the keyring. A controller key
  already has that trust, because it signs each job.
- An agent that missed a version verifies each version after its own, in order.
  A member that stays removes the NATS access of a removed member before the
  version that removes it. Thus a removed member cannot sign a version that an
  agent accepts.
- The admission of a member wraps each data key for it. The removal of a member
  encrypts each value again under a new data key, and the admin rotates each
  secret.
- An admin's NATS server with the auth callout in config mode names one issuer
  key. Thus that mode serves one controller.
- Phase 3 of
  [the build order](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/high-availability.md#the-build-order)
  changes the pages of agent identity, the signer, vaults, the builds of the
  fleet and the message bus. HS256 tokens and
  `controller.api.security.signing_keys` keep working, with a warning, for one
  minor release
  ([ADR 0082](0082-each-release-is-compatible-with-the-last-minor.md)).

## Sources

- https://github.com/osapi-io/osapi/issues/2298
- https://github.com/osapi-io/specs/pull/1068
- [High availability](https://github.com/osapi-io/specs/blob/048fe87a/components/osapi/high-availability.md#the-keyring)
