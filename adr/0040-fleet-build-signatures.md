# 0040. The fleet signs its own builds

- Date: 2026-12-27
- Status: superseded by [0094](0094-a-root-key-signs-members-and-policy.md)

## Context

A build of `osapi xbuild` has no release, so it has no attestation of the
release workflow ([ADR 0026](0026-release-attestations.md)). Thus a host could
not tell a build of its own fleet from each other binary.

## Decision

Each controller keeps a build key, as it keeps the controller key. It signs a
build for a person with `build:sign`. `osapi xbuild --sign` sends the SHA-256 of
the binary and its list of extensions, each module with its version and its
`h1:` hash. The private key never leaves the controller. Three paths put a
binary on a host: `osapi cluster apply`, `osapi install` and an upgrade of an
agent. Each takes a release whose attestation verifies, or a build that a key of
the fleet signed. They refuse each other binary, and `--allow-unsigned` takes a
development build. A controller makes its build key at its first start, so the
fleet needs no step before its first signed build.

## Rejected alternatives

- A step that a person runs to make the first key. A fleet that skips the step
  cannot install its own build.

## Consequences

A signature proves that a person with `build:sign` built this binary with these
versions of its extensions. It is separate from the provenance of a release. It
does not vouch for the code of an extension, and it does not protect against a
controller that an attacker controls. The UI and the CLI show "release vX" or
"built by this fleet, key N" beside the version of each host.

## Sources

- https://github.com/osapi-io/osapi/issues/2343#issuecomment-8134205899
- [The builds of the fleet](../components/osapi/build-signatures.md)
